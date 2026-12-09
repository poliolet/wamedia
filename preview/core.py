"""Bounded local preview: no message export, no source writes, no deletion guidance."""
from contextlib import closing, contextmanager
import hashlib
import os
from pathlib import Path, PurePosixPath
import plistlib
import sqlite3
import stat
import uuid

DOMAIN = 'AppDomainGroup-group.net.whatsapp.WhatsApp.shared'
MAX_DB = 512 * 1024**2
MAX_MANIFEST = 1024**3
MAX_MEDIA = 128 * 1024**2
MAX_REFERENCES = 100
MEDIA_HEADER_LIMIT = 64 * 1024
ALLOWED = {'ZWAMEDIAITEM': {'Z_PK', 'ZMESSAGE', 'ZMEDIALOCALPATH'},
           'ZWAMESSAGE': {'Z_PK', 'ZCHATSESSION'}, 'ZWACHATSESSION': {'Z_PK'}}

class Stop(Exception):
    def __init__(self, code, exit_code=6):
        self.code, self.exit_code = code, exit_code

def regular(path, root, limit):
    if not path.is_relative_to(root):
        raise Stop('UNSAFE_PATH', 5)
    cur = root
    for part in path.relative_to(root).parts:
        cur = cur/part
        if cur.is_symlink():
            raise Stop('UNSAFE_PATH', 5)
    st = path.stat()
    if not stat.S_ISREG(st.st_mode):
        raise Stop('SOURCE_FILE_TYPE_UNSUPPORTED', 7)
    if st.st_size > limit:
        raise Stop('SOURCE_FILE_SIZE_LIMIT', 7)
    return st

def fingerprint(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024**2), b''):
            h.update(block)
    st=path.stat()
    return (st.st_ino, st.st_size, st.st_mtime_ns, stat.S_IMODE(st.st_mode), h.hexdigest())

def preflight(source):
    evidence={}
    for name in ('Info.plist','Manifest.plist','Status.plist','Manifest.db'):
        p=source/name
        try:
            regular(p,source,MAX_MANIFEST if name=='Manifest.db' else 16*1024**2)
        except Stop as e:
            if name=='Manifest.db' and e.code=='SOURCE_FILE_SIZE_LIMIT':
                raise Stop('MANIFEST_EXCEEDS_1_GIB',7) from None
            raise
        evidence[p]=fingerprint(p)
    with (source/'Status.plist').open('rb') as f: status=plistlib.load(f)
    with (source/'Manifest.plist').open('rb') as f: manifest=plistlib.load(f)
    if status.get('SnapshotState') != 'finished': raise Stop('BACKUP_NOT_FINISHED',3)
    if manifest.get('IsEncrypted') is not True: raise Stop('ENCRYPTED_BACKUP_REQUIRED',4)
    if any((source/('Manifest.db'+s)).exists() for s in ('-wal','-shm','-journal')):
        raise Stop('MANIFEST_SIDECAR_UNSUPPORTED',4)
    return evidence

def safe_relative(raw):
    if not isinstance(raw,str) or not raw or '\x00' in raw or '\\' in raw:
        raise Stop('UNSAFE_MEDIA_PATH',5)
    p=PurePosixPath(raw)
    if p.is_absolute() or '..' in p.parts or str(p)!=raw:
        raise Stop('UNSAFE_MEDIA_PATH',5)
    if not raw.startswith('Media/') or len(p.parts)<2:
        raise Stop('UNSUPPORTED_MEDIA_PATH',4)
    return 'Message/'+raw

def media_kind(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n'): return 'png'
    if data.startswith(b'\xff\xd8\xff'): return 'jpg'
    if data[:6] in (b'GIF87a',b'GIF89a'): return 'gif'
    if data[:4]==b'RIFF' and data[8:12]==b'WEBP': return 'webp'
    if data[4:8]!=b'ftyp': return None
    length=int.from_bytes(data[:4],'big');header=8
    if length==1:
        if len(data)<16:return None
        length=int.from_bytes(data[8:16],'big');header=16
    # Read the complete declared brand list, never search arbitrary payload
    # bytes. Zero-size/unbounded, oversized and truncated ftyp are rejected.
    if not header+8<=length<=min(len(data),MEDIA_HEADER_LIMIT):return None
    if (length-header-8)%4:return None
    major=data[header:header+4]
    brands={major,*(data[i:i+4] for i in range(header+8,length,4))}
    # Known audio-only brands must not enter the photos/videos/GIF scope.
    if brands & {b'M4A ',b'M4B ',b'M4P ',b'F4A ',b'F4B '}:return None
    families=set()
    if brands & {b'heic',b'heix',b'hevc',b'hevx'}:families.add('heic')
    if brands & {b'avif',b'avis'}:families.add('avif')
    if b'qt  ' in brands:families.add('mov')
    if brands & {b'mp41',b'mp42',b'avc1',b'M4V '}:families.add('mp4')
    image_base=bool(brands & {b'mif1',b'msf1'})
    if len(families)>1 or (image_base and families & {'mov','mp4'}):return None
    if families:return families.pop()
    if image_base:return 'heic'
    # Preserve existing generic major-brand recognition, but do not infer MP4
    # from only a generic compatible isom brand on an unknown major format.
    return 'mp4' if major in {b'isom',b'iso2'} else None

def padded_plaintext_size(path, root, key, limit=MAX_DB):
    """Validate the complete final PKCS#7 block, independently of manifest Size.

    Only the last two encrypted blocks are needed. This is a format check, not
    authentication of CBC data. The pinned upstream still decrypts the file.
    """
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
    size=regular(path,root,limit+16).st_size
    if size<16 or size%16: raise Stop('CHAT_CIPHERTEXT_LENGTH_INVALID',6)
    with path.open('rb') as stream:
        stream.seek(max(0,size-32));tail=stream.read(32)
    iv=tail[:16] if size>=32 else bytes(16)
    try:
        last=unpad(AES.new(key,AES.MODE_CBC,iv=iv).decrypt(tail[-16:]),16)
    except ValueError:
        raise Stop('CHAT_PADDING_INVALID',6) from None
    actual=size-16+len(last)
    if actual>limit: raise Stop('PAYLOAD_LIMIT',7)
    return actual

def check_chat_integrity(path):
    # SQLite may read all pages, but no diagnostic containing page/record data
    # leaves this function. Never repair or checkpoint the original source.
    with path.open('rb') as stream:header=stream.read(100)
    if len(header)!=100 or header[:16]!=b'SQLite format 3\x00':
        raise Stop('CHAT_INTEGRITY_FAILED',6)
    page_size=int.from_bytes(header[16:18],'big')
    if page_size==1:page_size=65536
    size=path.stat().st_size
    if page_size<512 or page_size>65536 or page_size&(page_size-1) or size%page_size:
        raise Stop('CHAT_INTEGRITY_FAILED',6)
    pages=int.from_bytes(header[28:32],'big')
    if pages and header[24:28]==header[92:96] and pages*page_size!=size:
        raise Stop('CHAT_INTEGRITY_FAILED',6)
    try:
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
            db.execute('PRAGMA trusted_schema=OFF');db.execute('PRAGMA query_only=ON')
            if db.execute('PRAGMA quick_check(1)').fetchall()!=[('ok',)]:
                raise Stop('CHAT_INTEGRITY_FAILED',6)
    except sqlite3.Error:
        raise Stop('CHAT_INTEGRITY_FAILED',6) from None

def references(path):
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF'); db.execute('PRAGMA query_only=ON')
        for table, required in ALLOWED.items():
            if not required <= {r[1] for r in db.execute('PRAGMA table_info('+table+')')}:
                raise Stop('UNSUPPORTED_WHATSAPP_SCHEMA',4)
        def auth(op,table,column,database,trigger):
            if op==sqlite3.SQLITE_SELECT: return sqlite3.SQLITE_OK
            if op==sqlite3.SQLITE_READ and trigger is None and table in ALLOWED:
                if database=='main' and column in ALLOWED[table]: return sqlite3.SQLITE_OK
                if database is None and column=='': return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        db.set_authorizer(auth)
        rows=db.execute('''SELECT i.Z_PK,m.Z_PK,c.Z_PK,i.ZMEDIALOCALPATH
          FROM ZWAMEDIAITEM i LEFT JOIN ZWAMESSAGE m ON i.ZMESSAGE=m.Z_PK
          LEFT JOIN ZWACHATSESSION c ON m.ZCHATSESSION=c.Z_PK
          WHERE i.ZMEDIALOCALPATH IS NOT NULL AND i.ZMEDIALOCALPATH!=''
          ORDER BY i.Z_PK DESC LIMIT ?''',(MAX_REFERENCES+1,)).fetchmany(MAX_REFERENCES+1)
    return rows[:MAX_REFERENCES],len(rows)>MAX_REFERENCES

class Session:
    def __init__(self,source,work,password):
        self.source,self.work=source,work
        self.evidence=preflight(source)
        self.backup=None
        self.items=[]
        self.catalog=None
        self.chat_manifest_size_mismatch=False
        self.more_references=False
        from iphone_backup_decrypt import EncryptedBackup
        try:
            self.backup=EncryptedBackup(backup_directory=str(source),passphrase=password)
            self.backup.test_decryption()
            with self.backup.manifest_db_cursor() as cur:
                cur.execute('SELECT 1')
            # Upstream uses LIKE for domain selection. Our fixed domain has no
            # wildcards; make LIKE exact-case so it matches our validated row.
            conn=self.backup._temp_manifest_db_conn
            conn.execute('PRAGMA case_sensitive_like=ON')
            if conn.execute("SELECT 'a' LIKE 'A'").fetchone()[0]!=0:
                raise Stop('EXACT_DOMAIN_MATCH_UNAVAILABLE',4)
        except ValueError as e:
            self.close()
            if str(e)=='Failed to decrypt keys: incorrect passphrase?':
                raise Stop('KEY_UNLOCK_FAILED',5) from None
            raise Stop('BACKUP_FORMAT_UNSUPPORTED',4) from None
        except Exception:
            self.close(); raise

    def lookup(self,relative,limit,track=False):
        with self.backup.manifest_db_cursor() as cur:
            cur.execute('SELECT fileID,flags,file FROM Files WHERE domain=? AND relativePath=?',(DOMAIN,relative))
            rows=cur.fetchmany(2)
        if len(rows)>1: raise Stop('AMBIGUOUS_MANIFEST',5)
        if not rows: return None
        fid,flags,metadata=rows[0]
        if flags!=1 or not isinstance(fid,str) or len(fid)!=40 or any(c not in '0123456789abcdef' for c in fid):
            raise Stop('UNSAFE_MANIFEST_ENTRY',5)
        from iphone_backup_decrypt.utils import FilePlist
        size=FilePlist(metadata).filesize
        if type(size) is not int or size<0 or size>limit: raise Stop('PAYLOAD_LIMIT',7)
        p=self.source/fid[:2]/fid
        if not p.exists(): return None
        regular(p,self.source,limit+16)
        if track and p not in self.evidence: self.evidence[p]=fingerprint(p)
        return size

    @contextmanager
    def chat_database(self):
        # Preserve the complete SQLite family on private derivatives only.
        sidecars=[]
        for suffix in ('-wal','-shm','-journal'):
            with self.backup.manifest_db_cursor() as cur:
                cur.execute('SELECT 1 FROM Files WHERE domain=? AND relativePath=?',(DOMAIN,'ChatStorage.sqlite'+suffix))
                if cur.fetchone(): sidecars.append(suffix)
        if '-journal' in sidecars or ('-shm' in sidecars and '-wal' not in sidecars):
            raise Stop('CHAT_FAMILY_UNSUPPORTED',4)
        db_size=self.lookup('ChatStorage.sqlite',MAX_DB,track=True)
        if db_size is None: raise Stop('CHAT_DATABASE_MISSING',4)
        db=self.work/'chat.sqlite'
        try:
            # A live SQLite file's manifest Size can be stale. Determine its
            # exact padded length before upstream streaming extraction instead
            # of truncating/padding it to that metadata. Sidecar/media size
            # equality remains strict.
            from iphone_backup_decrypt.utils import FilePlist
            fid,metadata=self.backup._file_metadata_from_manifest('ChatStorage.sqlite',DOMAIN)
            record=FilePlist(metadata)
            key=self.backup._keybag.unwrapKeyForClass(record.protection_class,record.encryption_key)
            actual_size=padded_plaintext_size(self.source/fid[:2]/fid,self.source,key)
            del key
            self.backup.extract_file(relative_path='ChatStorage.sqlite',domain_like=DOMAIN,output_filename=str(db))
            if db.stat().st_size!=actual_size: raise Stop('CHAT_DECRYPTED_LENGTH_MISMATCH',6)
            if actual_size<512 or actual_size%512: raise Stop('CHAT_INTEGRITY_FAILED',6)
            self.chat_manifest_size_mismatch=actual_size!=db_size
            for suffix in sidecars:
                expected=self.lookup('ChatStorage.sqlite'+suffix,MAX_DB,track=True)
                if expected is None:raise Stop('CHAT_FAMILY_INCOMPLETE',6)
                target=Path(str(db)+suffix)
                self.backup.extract_file(relative_path='ChatStorage.sqlite'+suffix,domain_like=DOMAIN,output_filename=str(target))
                if target.stat().st_size!=expected:raise Stop('CHAT_SIDECAR_SIZE_MISMATCH',6)
            check_chat_integrity(db)
            yield db
        finally:
            for suffix in ('','-wal','-shm','-journal'):
                target=Path(str(db)+suffix)
                if target.exists():target.unlink()
    def inventory(self):
        with self.chat_database() as db:
            rows,self.more_references=references(db)
        seen=set()
        for raw_id,message,chat,raw in rows:
            item={'id':uuid.uuid4().hex,'ordinal':len(self.items)+1,'status':'available','size':0,'kind':'unknown','relative':None}
            if any(type(v) is not int or v<=0 for v in (raw_id,message,chat)) or raw_id in seen:
                raise Stop('AMBIGUOUS_REFERENCE',5)
            seen.add(raw_id)
            if raw is None or raw=='': item['status']='missing'
            else:
                try:
                    relative=safe_relative(raw)
                    item['relative']=relative
                    ext=PurePosixPath(relative).suffix.lower().lstrip('.')
                    if 'thumb' in PurePosixPath(relative).name.lower(): item['status']='thumbnail_only'
                    elif ext not in ('png','jpg','jpeg','gif','webp','heic','heif','avif','mp4','mov','m4v'):
                        item['status']='excluded_by_scope'
                    else:
                        # Inventory uses only manifest metadata, not media content.
                        size=self.lookup(relative,MAX_MEDIA)
                        item.update(size=size or 0,kind=ext)
                        if size is None: item['status']='missing'
                except Stop as e:
                    if e.code=='PAYLOAD_LIMIT': item['status']='excluded_by_scope'
                    else: raise
            self.items.append(item)
        self.stable()
        return [{k:v for k,v in i.items() if k!='relative'} for i in self.items]

    def stable(self):
        for p,before in self.evidence.items():
            regular(p,self.source,MAX_MANIFEST if p==self.source/'Manifest.db' else MAX_DB+16)
            if fingerprint(p)!=before: raise Stop('SOURCE_CHANGED',6)

    def export(self,ids):
        if not isinstance(ids,list) or not 1<=len(ids)<=5 or len(set(ids))!=len(ids): raise Stop('SELECTION_LIMIT',2)
        selected=[i for i in self.items if i['id'] in ids]
        if len(selected)!=len(ids) or any(i['status']!='available' for i in selected): raise Stop('INVALID_SELECTION',2)
        self.stable()
        out=self.work/'exports';out.mkdir(mode=0o700)
        catalog=self.work/'catalog.sqlite'
        from pathlib import Path as P
        migration=P(__file__).resolve().parents[1]/'src/wamedia_spike/migrations/001_initial.sql'
        self.catalog=sqlite3.connect(catalog)
        self.catalog.execute('PRAGMA foreign_keys=ON')
        self.catalog.executescript(migration.read_text())
        self.catalog.executescript(migration.with_name('002_preview_scope.sql').read_text())
        run=uuid.uuid4().hex;sourceid=uuid.uuid4().hex;destid=uuid.uuid4().hex;plan=uuid.uuid4().hex
        c=self.catalog
        c.execute('INSERT INTO runs VALUES (?,?)',(run,'running'))
        c.execute('INSERT INTO preview_inventory_scope VALUES (?,?,?,?,?)',
                  (run,MAX_REFERENCES,len(self.items),int(self.more_references),'highest_row_ids_with_nonempty_media_path'))
        c.execute('INSERT INTO sources VALUES (?,?)',(sourceid,run))
        c.execute('INSERT INTO destinations VALUES (?,?)',(destid,'single_local_copy_only'))
        c.execute('INSERT INTO export_plans VALUES (?,?)',(plan,run));c.commit()
        exported=0;unique={}
        for item in selected:
            if self.lookup(item['relative'],MAX_MEDIA,track=True) is None: raise Stop('SELECTED_MEDIA_MISSING',6)
            temporary=out/(item['id']+'.partial')
            if temporary.exists(): raise Stop('DESTINATION_EXISTS',5)
            self.backup.extract_file(relative_path=item['relative'],domain_like=DOMAIN,output_filename=str(temporary))
            st=regular(temporary,out,MAX_MEDIA)
            if st.st_size!=item['size']: raise Stop('SIZE_MISMATCH',6)
            with temporary.open('rb') as f: kind=media_kind(f.read(MEDIA_HEADER_LIMIT))
            if kind is None:
                temporary.unlink();raise Stop('UNSUPPORTED_MEDIA_CONTENT',4)
            digest=fingerprint(temporary)[-1]
            # Verify against a fresh decryption of the selected source using
            # upstream's separate in-memory API, then reread the final output.
            reference=self.backup.extract_file_as_bytes(relative_path=item['relative'],domain_like=DOMAIN)
            if len(reference)!=st.st_size or hashlib.sha256(reference).hexdigest()!=digest:
                raise Stop('SOURCE_OUTPUT_MISMATCH',6)
            del reference
            identity=(digest,st.st_size)
            if identity in unique:
                asset,relative=unique[identity];temporary.unlink()
            else:
                asset=uuid.uuid4().hex;relative='unknown-date/'+asset+'.'+kind
                final=out/relative;final.parent.mkdir(mode=0o700,exist_ok=True)
                with temporary.open('rb') as f: os.fsync(f.fileno())
                # Link creates a new destination or fails; it never overwrites a foreign file.
                os.link(temporary,final);temporary.unlink()
                if fingerprint(final)[-1]!=digest or final.stat().st_size!=st.st_size: raise Stop('REREAD_MISMATCH',6)
                c.execute("INSERT INTO assets VALUES (?,?,?,?,?,? ,datetime('now'),datetime('now'))",(asset,digest,st.st_size,kind,kind,'hash_verified'))
                c.execute('INSERT INTO export_items VALUES (?,?,?)',(plan,asset,'verified'))
                c.execute("INSERT INTO copy_verifications VALUES (?,?,?,?,?,?,?,datetime('now'),?,NULL)",(asset,destid,digest,st.st_size,digest,st.st_size,'verified',relative))
                unique[identity]=(asset,relative)
            c.execute('INSERT INTO occurrences VALUES (?,?,?,NULL,NULL,?)',(item['id'],asset,sourceid,'available'))
            c.commit();exported+=1
        self.stable()
        c.execute('UPDATE runs SET status=? WHERE id=?',('verified',run));c.commit()
        return {'selected':len(selected),'exported':exported,'unique_assets':len(unique),'second_copy_verified':False}

    def close(self):
        if self.catalog is not None: self.catalog.close();self.catalog=None
        if self.backup is not None:
            if self.backup._temp_manifest_db_conn is not None: self.backup._temp_manifest_db_conn.close()
            self.backup=None
