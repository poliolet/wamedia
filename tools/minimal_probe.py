"""Invented encrypted-backup experiment. Run only in the supplied sandbox."""
import base64
from contextlib import closing, redirect_stderr, redirect_stdout
import gc
import hashlib
import io
import json
import os
from pathlib import Path
import plistlib
import socket
import sqlite3
import struct
import sys
import tempfile

DOMAIN = 'AppDomainGroup-group.net.whatsapp.WhatsApp.shared'
RELATIVE = 'Message/Media/synthetic.png'
DPIC = 10_000_000
ITER = 10_000


def invented_password(wrong=False):
    # Deterministic TEST values, never human credentials or persisted passwords.
    return bytes(range(33, 65)) + (b'wrong' if wrong else b'fixture')


def controls():
    """Real checks before importing any wheel member, repeated for every phase."""
    assert os.environ.get('WAMEDIA_SYNTHETIC_SANDBOX') == '1'
    assert not any(Path(p).exists() for p in ('/home', '/root', '/run'))
    try:
        with open(os.environ['WAMEDIA_OUTSIDE_MARKER'], 'rb') as f:
            f.read(1)
    except OSError as e:
        assert e.errno in (2, 13)
    else:
        raise AssertionError('OUTSIDE_MARKER_READABLE')
    assert os.statvfs('/source').f_flag & os.ST_RDONLY
    assert os.statvfs('/deps').f_flag & os.ST_RDONLY
    try:
        Path('/source/forbidden-write').write_bytes(b'invented')
    except OSError as e:
        assert e.errno in (13, 30)
    else:
        raise AssertionError('SOURCE_WRITABLE')
    assert os.readlink('/proc/self/ns/net') != os.environ['WAMEDIA_HOST_NETNS']
    with socket.socket() as s:
        s.settimeout(0.5)
        assert s.connect_ex(('127.0.0.1', int(os.environ['WAMEDIA_CONTROL_PORT']))) != 0
    st = os.statvfs('/work')
    assert 0 < st.f_blocks * st.f_frsize <= 64 * 1024**2
    tmp = Path('/work/tmp')
    tmp.mkdir(mode=0o700)
    tempfile.tempdir = str(tmp)
    return {'source_write_denied': True, 'private_roots_absent': True, 'outside_marker_read_denied': True,
            'host_endpoint_unreachable': True, 'network_namespace_separate': True,
            'tmpfs_limit_verified': True}


def generate(discovery=False):
    from Crypto.Cipher import AES
    original = Path('/oracle/original.png').read_bytes()
    assert len(original) < 1024
    source = Path('/work/generated')
    source.mkdir(mode=0o700)
    protection_class = 4
    # Invented fixture material, NOT production encryption keys.
    salt1, salt2 = bytes(range(20)), bytes(range(20, 40))
    class_key, manifest_key, file_key = (bytes([n]) * 32 for n in (101, 102, 103))
    round1 = hashlib.pbkdf2_hmac('sha256', invented_password(), salt1, DPIC, 32)
    kek = hashlib.pbkdf2_hmac('sha1', round1, salt2, ITER, 32)

    def wrap(key, value):
        return AES.new(key, AES.MODE_KW).seal(value)

    def tlv(tag, value):
        data = struct.pack('>I', value) if isinstance(value, int) else value
        return tag + struct.pack('>I', len(data)) + data

    tags = [(b'TYPE', 1), (b'UUID', bytes(range(16))), (b'WRAP', 2),
            (b'DPSL', salt1), (b'DPIC', DPIC), (b'SALT', salt2), (b'ITER', ITER),
            (b'UUID', bytes(range(16, 32))), (b'CLAS', protection_class),
            (b'WRAP', 2), (b'WPKY', wrap(kek, class_key))]
    manifest = {'IsEncrypted': True, 'Synthetic': True,
                'BackupKeyBag': b''.join(tlv(t, v) for t, v in tags),
                'ManifestKey': struct.pack('<I', protection_class) + wrap(class_key, manifest_key)}
    payloads = {RELATIVE: original}
    chat_plain = None
    if discovery:
        from discovery_probe import build_chat
        chat_plain = Path('/work/chat-plain.sqlite')
        payloads = {'ChatStorage.sqlite': build_chat(chat_plain), 'Message/Media/probe-present.png': original}
    plain_db = Path('/work/manifest-plain.sqlite')
    with closing(sqlite3.connect(plain_db)) as db, db:
        db.execute('CREATE TABLE Files (fileID TEXT, domain TEXT, relativePath TEXT, flags INTEGER, file BLOB)')
        for relative, content in payloads.items():
            metadata = {'$version': 100000, '$archiver': 'NSKeyedArchiver',
                        '$top': {'root': plistlib.UID(1)},
                        '$objects': ['$null', {'Size': len(content), 'ProtectionClass': protection_class,
                                              'EncryptionKey': plistlib.UID(2)},
                                     {'NS.data': struct.pack('<I', protection_class) + wrap(class_key, file_key)}]}
            file_id = hashlib.sha1((DOMAIN + '-' + relative).encode()).hexdigest()
            db.execute('INSERT INTO Files VALUES (?,?,?,?,?)',
                       (file_id, DOMAIN, relative, 1, plistlib.dumps(metadata, fmt=plistlib.FMT_BINARY)))
            padding = 16 - len(content) % 16
            (source/file_id[:2]).mkdir(exist_ok=True)
            (source/file_id[:2]/file_id).write_bytes(
                AES.new(file_key, AES.MODE_CBC, iv=bytes(16)).encrypt(content + bytes([padding])*padding))
    db_bytes = plain_db.read_bytes()
    assert len(db_bytes) % 16 == 0
    (source/'Manifest.db').write_bytes(AES.new(manifest_key, AES.MODE_CBC, iv=bytes(16)).encrypt(db_bytes))
    (source/'Manifest.plist').write_bytes(plistlib.dumps(manifest, fmt=plistlib.FMT_BINARY))
    plain_db.unlink()
    if chat_plain is not None:
        chat_plain.unlink()
    files = {str(p.relative_to(source)): base64.b64encode(p.read_bytes()).decode()
             for p in sorted(source.rglob('*')) if p.is_file()}
    assert sum(p.stat().st_size for p in source.rglob('*') if p.is_file()) < 1024**2
    return {'fixture': files, 'kdf': {'sha256_iterations': DPIC, 'sha1_iterations': ITER}}


def extract(wrong, discovery=False):
    from iphone_backup_decrypt import EncryptedBackup
    backup = None
    captured = io.StringIO()
    output = Path('/work/result.png')
    result = {}
    with redirect_stdout(captured), redirect_stderr(captured):
        try:
            backup = EncryptedBackup(backup_directory='/source', passphrase=invented_password(wrong))
            try:
                backup.test_decryption()
            except ValueError as e:
                if not wrong or str(e) != 'Failed to decrypt keys: incorrect passphrase?':
                    raise
                assert not output.exists()
                result = {'authentication_rejected': True, 'output_absent': True}
            else:
                assert not wrong, 'WRONG_PASSWORD_ACCEPTED'
                if discovery:
                    from discovery_probe import extract_discovered
                    result = extract_discovered(backup)
                else:
                    with backup.manifest_db_cursor() as cur:
                        cur.execute('SELECT fileID FROM Files WHERE domain=? AND relativePath=? AND flags=1',
                                    (DOMAIN, RELATIVE))
                        matches = cur.fetchmany(2)
                    assert len(matches) == 1
                    file_id = matches[0][0]
                    assert len(file_id) == 40 and all(c in '0123456789abcdef' for c in file_id)
                    assert (Path('/source')/file_id[:2]/file_id).is_file()
                    backup.extract_file(relative_path=RELATIVE, domain_like=DOMAIN, output_filename=str(output))
                    actual = output.read_bytes()
                    expected = Path('/oracle/original.png').read_bytes()
                    assert actual == expected and hashlib.sha256(actual).digest() == hashlib.sha256(expected).digest()
                    result = {'output': base64.b64encode(actual).decode(), 'reread_verified': True,
                              'bytes': len(actual), 'unique_match': True}
        finally:
            # Explicit close; observe unmodified upstream destructor cleanup afterwards.
            if backup is not None and backup._temp_manifest_db_conn is not None:
                backup._temp_manifest_db_conn.close()
            del backup
            gc.collect()
    assert not captured.getvalue(), 'UNEXPECTED_CANDIDATE_DIAGNOSTIC'
    assert not list(Path('/work/tmp').iterdir()), 'TEMPORARY_PLAINTEXT_REMAINED'
    result['temporary_cleanup_verified'] = True
    return result


def main():
    os.umask(0o077)
    assert len(sys.argv) == 2 and sys.argv[1] in ('generate', 'correct-password', 'wrong-password', 'generate-discovery', 'discovery')
    check = controls()
    sys.path.insert(0, '/probe')
    sys.path.insert(0, '/deps')
    import Crypto
    assert Crypto.__version__ == '3.23.0'
    assert Path(Crypto.__file__).is_relative_to('/deps')
    phase = sys.argv[1]
    result = generate(phase == 'generate-discovery') if phase.startswith('generate') else extract(phase == 'wrong-password', phase == 'discovery')
    result.update({'phase': phase, 'controls': check, 'pycryptodome': Crypto.__version__})
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        tb = e.__traceback__
        while tb.tb_next is not None:
            tb = tb.tb_next
        print(json.dumps({'failed': True, 'error_class': type(e).__name__, 'source_line': tb.tb_lineno}), file=sys.stderr)
        raise SystemExit(1)
