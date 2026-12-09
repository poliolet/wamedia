"""Bounded invented-schema experiments; no candidate, crypto or product backend."""
from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path
import plistlib
import sqlite3
import stat
import tempfile

MAX_BYTES = 50 * 1024 * 1024
MAX_FILES = 500
MAX_ROWS = 5000


class ProbeError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _job_path(path):
    path = Path(path).absolute()
    job = Path(os.environ['TMPDIR']).resolve()
    if not path.is_relative_to(job) or path != path.resolve():
        raise ProbeError('UNSAFE_PATH')
    return path


def _source(path):
    path = _job_path(path)
    # Only fixtures inside job TMPDIR with explicit synthetic provenance qualify.
    with _reader(path, 'Info.plist') as stream:
        if plistlib.load(stream).get('Synthetic') is not True:
            raise ProbeError('UNAUTHORIZED_SOURCE')
    return path


def _parts(relative):
    if not isinstance(relative, str) or '\x00' in relative or '\\' in relative:
        raise ProbeError('UNSAFE_PATH')
    parts = relative.split('/')
    if any(p in ('', '.', '..') for p in parts):
        raise ProbeError('UNSAFE_PATH')
    return parts


def _safe_path(root, relative):
    parts = _parts(relative)
    path = root
    for part in parts:
        path /= part
        if path.is_symlink():
            raise ProbeError('UNSAFE_PATH')
        if path.exists() and not (path.is_file() or path.is_dir()):
            raise ProbeError('UNSAFE_PATH')
    return path


@contextmanager
def _reader(root, relative):
    parts = _parts(relative)
    descriptors = []
    try:
        parent = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        descriptors.append(parent)
        for part in parts[:-1]:
            parent = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            descriptors.append(parent)
        fd = os.open(parts[-1], os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        with os.fdopen(fd, 'rb') as stream:
            metadata = os.fstat(stream.fileno())
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                raise ProbeError('UNSAFE_PATH')
            if metadata.st_size > MAX_BYTES:
                raise ProbeError('RESOURCE_LIMIT')
            yield stream
    except FileNotFoundError:
        raise ProbeError('MISSING') from None
    finally:
        for fd in reversed(descriptors):
            os.close(fd)


def snapshot(source):
    """Private synthetic stability evidence; no decoded rows or public hashes."""
    source = _job_path(source)
    records = {}
    total = 0
    for path in sorted(source.rglob('*')):
        name = path.relative_to(source).as_posix()
        if path.is_symlink():
            records[name] = ('symlink', os.readlink(path))
        elif path.is_dir():
            continue
        else:
            if not path.is_file():
                raise ProbeError('UNSAFE_PATH')
            with _reader(source, name) as stream:
                data = stream.read(MAX_BYTES+1)
                total += len(data)
                records[name] = (len(data), hashlib.sha256(data).hexdigest())
        if len(records) > MAX_FILES or total > MAX_BYTES:
            raise ProbeError('RESOURCE_LIMIT')
    return records


@contextmanager
def _database(path):
    path = _job_path(path)
    if not path.is_file() or path.is_symlink():
        raise ProbeError('UNSUPPORTED_SCHEMA')
    if any(Path(str(path)+suffix).exists() for suffix in ('-wal', '-shm', '-journal')):
        raise ProbeError('UNSUPPORTED_SCHEMA')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1', uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        yield db


def lookup(source, domain, relative):
    source = _source(source)
    _safe_path(source, relative)
    with _database(source/'Manifest.db') as db:
        columns = {row[1] for row in db.execute('PRAGMA table_info(Files)')}
        if not {'fileID', 'domain', 'relativePath'} <= columns:
            raise ProbeError('UNSUPPORTED_SCHEMA')
        rows = db.execute('SELECT fileID FROM Files WHERE domain=? AND relativePath=? LIMIT 2',
                          (domain, relative)).fetchall()
    if not rows:
        raise ProbeError('MISSING')
    if len(rows) != 1:
        raise ProbeError('AMBIGUOUS_REFERENCE')
    _safe_path(source, rows[0][0])
    return rows[0][0]


def _media_outcome(prefix, kind):
    if kind == 'thumbnail':
        return 'thumbnail_only'
    if prefix.startswith((b'\x89PNG\r\n\x1a\n', b'\xff\xd8\xff', b'GIF89a', b'GIF87a')):
        return 'available'
    return 'unsupported_media'


def inventory(database, source, observed=None):
    source = _source(source)
    with _database(database) as db:
        columns = {row[1] for row in db.execute('PRAGMA table_info(attachments)')}
        if not {'id', 'domain', 'relative_path', 'kind'} <= columns:
            raise ProbeError('UNSUPPORTED_SCHEMA')
        def authorizer(action, table, column, *_):
            if action == sqlite3.SQLITE_READ and table == 'attachments':
                if observed is not None:
                    observed.append(column)
                if column not in ('id', 'domain', 'relative_path', 'kind'):
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        db.set_authorizer(authorizer)
        rows = db.execute('SELECT id,domain,relative_path,kind FROM attachments ORDER BY id LIMIT ?',
                          (MAX_ROWS+1,)).fetchall()
        if len(rows) > MAX_ROWS:
            raise ProbeError('RESOURCE_LIMIT')
    outcomes = []
    for ident, domain, relative, kind in rows:
        try:
            _safe_path(source, relative)
            with _reader(source, relative) as stream:
                prefix = stream.read(16)
            outcome = _media_outcome(prefix, kind)
        except ProbeError as error:
            outcome = {'MISSING': 'missing', 'UNSAFE_PATH': 'unsafe_path'}.get(error.code)
            if outcome is None:
                raise
        except OSError:
            outcome = 'read_error'
        outcomes.append((ident, outcome))
    return outcomes


def probe_copy(source, domain, relative, destination, *, after_read=None, after_write=None):
    source = _source(source)
    destination = _job_path(destination)
    if destination.is_relative_to(source) or source.is_relative_to(destination):
        raise ProbeError('SOURCE_OUTPUT_OVERLAP')
    _safe_path(source, relative)
    before = snapshot(source)
    file_id = lookup(source, domain, relative)
    destination.mkdir(mode=0o700, exist_ok=True)
    final = destination/'synthetic.bin'
    if final.exists() or final.is_symlink():
        raise ProbeError('DESTINATION_EXISTS')
    try:
        with tempfile.TemporaryDirectory(prefix='probe-', dir=destination) as owned:
            staged = Path(owned)/'payload'
            expected = hashlib.sha256()
            size = 0
            with _reader(source, file_id) as incoming, staged.open('xb') as outgoing:
                while chunk := incoming.read(65536):
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise ProbeError('RESOURCE_LIMIT')
                    expected.update(chunk)
                    outgoing.write(chunk)
                outgoing.flush()
                os.fsync(outgoing.fileno())
                if after_read:
                    after_read(staged)
            if snapshot(source) != before:
                raise ProbeError('SOURCE_CHANGED')
            if after_write:
                after_write(staged)
            with staged.open('rb') as stream:
                data = stream.read(MAX_BYTES+1)
            if (hashlib.sha256(data).hexdigest(), len(data)) != (expected.hexdigest(), size):
                raise ProbeError('DESTINATION_MISMATCH')
            if snapshot(source) != before:
                raise ProbeError('SOURCE_CHANGED')
            # Atomic no-overwrite publication within the job-owned filesystem.
            try:
                os.link(staged, final, follow_symlinks=False)
            except FileExistsError:
                raise ProbeError('DESTINATION_EXISTS') from None
            return expected.hexdigest(), size
    except OSError:
        raise ProbeError('READ_ERROR') from None
