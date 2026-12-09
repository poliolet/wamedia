"""Synthetic schema-model experiment, not a production WhatsApp adapter."""
import base64
from contextlib import closing
import hashlib
from pathlib import Path, PurePosixPath
import sqlite3

DOMAIN = 'AppDomainGroup-group.net.whatsapp.WhatsApp.shared'
MODEL = 'exporter-9537b4c-minimal-invented-v1'
ALLOWED = {
    'ZWAMEDIAITEM': {'Z_PK', 'ZMESSAGE', 'ZMEDIALOCALPATH'},
    'ZWAMESSAGE': {'Z_PK', 'ZCHATSESSION'},
    'ZWACHATSESSION': {'Z_PK'},
}


def build_chat(path):
    # All values invented; no identifiers/schema copied from a personal database.
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript('''
            CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY, ZTITLE TEXT);
            CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY, ZCHATSESSION INTEGER, ZTEXT TEXT);
            CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY, ZMESSAGE INTEGER, ZMEDIALOCALPATH TEXT, ZMEDIAKEY TEXT);
            INSERT INTO ZWACHATSESSION VALUES (1, 'INVENTED_PRIVATE_TITLE');
            INSERT INTO ZWAMESSAGE VALUES (1, 1, 'INVENTED_PRIVATE_BODY');
            INSERT INTO ZWAMESSAGE VALUES (2, 1, 'INVENTED_PRIVATE_BODY');
            INSERT INTO ZWAMEDIAITEM VALUES (1,1,'Media/probe-present.png','INVENTED_PRIVATE_KEY');
            INSERT INTO ZWAMEDIAITEM VALUES (2,2,'Media/probe-absent.png','INVENTED_PRIVATE_KEY');
        ''')
    return path.read_bytes()


def open_chat(path):
    # The generated standalone DB is closed before encryption; no WAL is expected.
    if any(Path(str(path)+suffix).exists() for suffix in ('-wal', '-shm', '-journal')):
        raise ValueError('UNSUPPORTED_DB_FAMILY')
    db = sqlite3.connect(path.resolve().as_uri()+'?mode=ro', uri=True)
    try:
        db.execute('PRAGMA trusted_schema=OFF')
        db.execute('PRAGMA query_only=ON')
        for table, required in ALLOWED.items():
            columns = {row[1] for row in db.execute('PRAGMA table_info('+table+')')}
            if not required <= columns:
                raise ValueError('UNSUPPORTED_SCHEMA')
        def authorize(action, table, column, database, trigger):
            if action == sqlite3.SQLITE_SELECT:
                return sqlite3.SQLITE_OK
            # SQLite can authorize a row-presence read with no column/database.
            if (action == sqlite3.SQLITE_READ and table in ALLOWED and column == ''
                    and database is None and trigger is None):
                return sqlite3.SQLITE_OK
            if (action == sqlite3.SQLITE_READ and database == 'main' and trigger is None
                    and column in ALLOWED.get(table, set())):
                return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        db.set_authorizer(authorize)
        return db
    except Exception:
        db.close()
        raise


def discover_attachments(path):
    with closing(open_chat(path)) as db:
        rows = db.execute('''SELECT i.Z_PK, m.Z_PK, c.Z_PK, i.ZMEDIALOCALPATH
            FROM ZWAMEDIAITEM AS i
            LEFT JOIN ZWAMESSAGE AS m ON i.ZMESSAGE=m.Z_PK
            LEFT JOIN ZWACHATSESSION AS c ON m.ZCHATSESSION=c.Z_PK
            ORDER BY i.Z_PK''').fetchmany(101)
    if len(rows) > 100:
        raise ValueError('REFERENCE_LIMIT')
    result = []
    seen = set()
    for item, message, chat, raw in rows:
        if any(type(v) is not int or v <= 0 for v in (item,message,chat)) or item in seen:
            raise ValueError('INVALID_REFERENCE_LINK')
        seen.add(item)
        if not isinstance(raw, str) or not raw or '\x00' in raw or '\\' in raw:
            raise ValueError('UNSAFE_MEDIA_PATH')
        relative = PurePosixPath(raw)
        if relative.is_absolute() or '..' in relative.parts or str(relative) != raw:
            raise ValueError('UNSAFE_MEDIA_PATH')
        if not raw.startswith('Media/') or len(relative.parts) < 2:
            raise ValueError('UNSUPPORTED_MEDIA_PATH')
        result.append((item, message, chat, 'Message/'+raw))
    return result


def manifest_lookup(backup, relative):
    with backup.manifest_db_cursor() as cur:
        cur.execute('SELECT fileID, flags FROM Files WHERE domain=? AND relativePath=?', (DOMAIN, relative))
        matches = cur.fetchmany(2)
    if len(matches) > 1:
        raise ValueError('AMBIGUOUS_MANIFEST')
    if not matches:
        return None
    fid, flags = matches[0]
    if flags != 1 or not isinstance(fid, str) or len(fid) != 40 or any(c not in '0123456789abcdef' for c in fid):
        raise ValueError('INVALID_MANIFEST_ENTRY')
    source = Path('/source')/fid[:2]/fid
    if source.is_symlink():
        raise ValueError('UNSAFE_PAYLOAD')
    if not source.exists():
        return None
    if not source.is_file():
        raise ValueError('INVALID_PAYLOAD')
    return fid


def extract_discovered(backup):
    if manifest_lookup(backup, 'ChatStorage.sqlite') is None:
        raise ValueError('MISSING_CHAT_DATABASE')
    chat_db = Path('/work/chat.sqlite')
    try:
        backup.extract_file(relative_path='ChatStorage.sqlite', domain_like=DOMAIN, output_filename=str(chat_db))
        references = discover_attachments(chat_db)
        records = []
        for item, message, chat, relative in references:
            record = {'attachment_id': item, 'message_id': message, 'chat_id': chat}
            if manifest_lookup(backup, relative) is None:
                record.update(status='missing', integrity='not_checked')
            else:
                # Output names are owned numeric IDs, never database-controlled paths.
                dest = Path('/work')/('attachment-'+str(item)+'.png')
                if dest.exists():
                    raise ValueError('OUTPUT_EXISTS')
                backup.extract_file(relative_path=relative, domain_like=DOMAIN, output_filename=str(dest))
                data = dest.read_bytes()
                oracle = Path('/oracle/original.png').read_bytes()
                if data != oracle or hashlib.sha256(data).digest() != hashlib.sha256(oracle).digest():
                    raise ValueError('OUTPUT_MISMATCH')
                record.update(status='available', integrity='hash_verified', output=base64.b64encode(data).decode())
            records.append(record)
        if len(records) != len(references):
            raise ValueError('UNRECONCILED_REFERENCES')
        return {'records': records, 'schema_model': MODEL, 'column_allowlist_enforced': True,
                'partial': any(r['status']=='missing' for r in records)}
    finally:
        if chat_db.exists():
            chat_db.unlink()
        if any(Path(str(chat_db)+s).exists() for s in ('', '-wal', '-shm', '-journal')):
            raise ValueError('CHAT_PLAINTEXT_REMAINED')
