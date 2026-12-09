"""Minimum in-memory synthetic catalog experiment, not an export engine."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import re
from uuid import uuid4

from .outcomes import INVENTORY


def migrate(db):
    db.execute('PRAGMA foreign_keys=ON')
    existing = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    if existing:
        if db.execute('SELECT version FROM schema_migrations').fetchall() != [(1,)]:
            raise ValueError('MIGRATION_UNSUPPORTED')
        return
    db.executescript((Path(__file__).parent/'migrations/001_initial.sql').read_text())


def _hash_stream(stream):
    digest, size = None, 0
    if stream is not None:
        hasher = hashlib.sha256()
        while chunk := stream.read(65536):
            size += len(chunk)
            if size > 50 * 1024 * 1024:
                raise ValueError('RESOURCE_LIMIT')
            hasher.update(chunk)
        digest = hasher.hexdigest()
    return digest, size


def record_occurrence(db, occurrence, source_ref, stream, *, outcome='available', caption=None):
    if outcome not in INVENTORY or not re.fullmatch(r'occ_\d+', occurrence):
        raise ValueError('OCCURRENCE_INVALID')
    if not re.fullmatch(r'source_[a-z]+', source_ref):
        raise ValueError('SOURCE_INVALID')
    if (outcome == 'available') != (stream is not None):
        raise ValueError('PAYLOAD_INVALID')
    digest, size = _hash_stream(stream)
    # Savepoint ensures a conflicting replay cannot leave an orphan asset.
    db.execute('SAVEPOINT occurrence_slice')
    try:
        db.execute('INSERT OR IGNORE INTO sources(id) VALUES (?)', (source_ref,))
        asset = None
        if digest is not None:
            row = db.execute('SELECT id FROM assets WHERE sha256=? AND size_bytes=?', (digest, size)).fetchone()
            asset = row[0] if row else uuid4().hex
            if not row:
                now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
                db.execute('INSERT INTO assets VALUES (?,?,?,?,?,?,?,?)',
                           (asset, digest, size, 'application/octet-stream', '', 'hash_verified', now, now))
        old = db.execute('SELECT asset_id,source_ref,outcome FROM occurrences WHERE id=?', (occurrence,)).fetchone()
        if old is not None and old != (asset, source_ref, outcome):
            raise ValueError('OCCURRENCE_CONFLICT')
        db.execute('INSERT OR IGNORE INTO occurrences(id,asset_id,source_ref,outcome) VALUES (?,?,?,?)',
                   (occurrence, asset, source_ref, outcome))
        db.execute('RELEASE occurrence_slice')
        return asset
    except BaseException:
        db.execute('ROLLBACK TO occurrence_slice')
        db.execute('RELEASE occurrence_slice')
        raise
