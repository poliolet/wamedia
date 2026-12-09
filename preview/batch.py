"""Complete bounded-memory inventory and durable, individually verified exports.

Only this module persists attachment paths for resumption, in the private local
catalog. Decrypted backup databases and file keys remain in disposable scratch.
"""
from contextlib import closing
import hashlib
import errno
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import uuid

from core import (ALLOWED, DOMAIN, MEDIA_HEADER_LIMIT, Session, Stop, fingerprint, media_kind,
                  padded_plaintext_size, regular, safe_relative)

PAGE_SIZE = 500
MAX_ASSET = 8 * 1024**3
RESERVE = 1024**3
EXTENSIONS = {'png','jpg','jpeg','gif','webp','heic','heif','avif','mp4','mov','m4v'}


def reference_pages(path, after=None):
    """Keyset pages over every occurrence, including null/missing media paths."""
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
        db.execute('PRAGMA trusted_schema=OFF');db.execute('PRAGMA query_only=ON')
        for table,required in ALLOWED.items():
            info=db.execute('PRAGMA table_info('+table+')').fetchall()
            if not required <= {r[1] for r in info} or [(r[1],r[2].upper()) for r in info if r[5]] != [('Z_PK','INTEGER')]:
                raise Stop('UNSUPPORTED_WHATSAPP_SCHEMA',4)
        def auth(op,table,column,database,trigger):
            if op==sqlite3.SQLITE_SELECT:return sqlite3.SQLITE_OK
            if op==sqlite3.SQLITE_READ and trigger is None and table in ALLOWED:
                if database=='main' and column in ALLOWED[table]:return sqlite3.SQLITE_OK
                if database is None and column=='':return sqlite3.SQLITE_OK
            return sqlite3.SQLITE_DENY
        db.set_authorizer(auth)
        while True:
            where='' if after is None else ' WHERE i.Z_PK>?'
            args=(PAGE_SIZE,) if after is None else (after,PAGE_SIZE)
            rows=db.execute('''SELECT i.Z_PK,m.Z_PK,c.Z_PK,i.ZMEDIALOCALPATH
                FROM ZWAMEDIAITEM i LEFT JOIN ZWAMESSAGE m ON i.ZMESSAGE=m.Z_PK
                LEFT JOIN ZWACHATSESSION c ON m.ZCHATSESSION=c.Z_PK'''+where+
                ' ORDER BY i.Z_PK LIMIT ?',args).fetchall()
            if not rows:return
            yield rows
            after=rows[-1][0]


def private_directory(path):
    if path.resolve()!=path or any(p.is_symlink() for p in (path,*path.parents)):
        raise Stop('UNSAFE_ARCHIVE_PATH',5)
    if not path.is_dir() or path.stat().st_uid!=os.getuid() or path.stat().st_mode&0o077:
        raise Stop('ARCHIVE_PERMISSIONS',5)


def output_path(root, relative):
    if not isinstance(relative,str) or not re.fullmatch(r'unknown-date/[0-9a-f]{64}\.(png|jpg|gif|webp|heic|avif|mov|mp4)',relative):
        raise Stop('UNSAFE_ARCHIVE_PATH',5)
    path=root/relative
    if path.resolve()!=path or any(p.is_symlink() for p in (path,*path.parents)):
        raise Stop('UNSAFE_ARCHIVE_PATH',5)
    return path


def sync_directory(path):
    fd=os.open(path,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)


def decrypted_digest(path,key):
    """Fresh bounded-memory CBC pass; no plaintext output or diagnostic text."""
    from Crypto.Cipher import AES
    from Crypto.Util.Padding import unpad
    cipher=AES.new(key,AES.MODE_CBC,iv=bytes(16))
    h=hashlib.sha256();size=0
    with path.open('rb') as stream:
        block=stream.read(1024**2)
        while block:
            following=stream.read(1024**2)
            try:
                plain=cipher.decrypt(block)
                if not following:plain=unpad(plain,16)
            except ValueError:raise Stop('MEDIA_PADDING_INVALID',6) from None
            size+=len(plain)
            if size>MAX_ASSET:raise Stop('PAYLOAD_LIMIT',7)
            h.update(plain);block=following
    return h.hexdigest(),size


class BatchSession(Session):
    def __init__(self,source,scratch,password,archive,progress=lambda **kw:None):
        self.index=None
        self.archive=archive
        self.progress=progress
        private_directory(archive)
        super().__init__(source,scratch,password)
        try:
            # Scan the selected app domain once, instead of scanning a huge
            # manifest separately for every reference. Keys stay in scratch.
            self.index=sqlite3.connect(scratch/'manifest-selection.sqlite')
            self.index.execute('CREATE TABLE Files (fileID,relativePath,flags,file)')
            count=0
            with self.backup.manifest_db_cursor() as cur:
                cur.execute('SELECT fileID,relativePath,flags,file FROM Files WHERE domain=?',(DOMAIN,))
                while rows:=cur.fetchmany(PAGE_SIZE):
                    self.index.executemany('INSERT INTO Files VALUES (?,?,?,?)',rows)
                    count+=len(rows)
                    self.progress(stage='manifest_index',processed=count)
            self.index.execute('CREATE INDEX paths ON Files(relativePath)');self.index.commit()
        except BaseException:
            self.close();raise

    def record(self,relative,limit):
        rows=self.index.execute('SELECT fileID,flags,file FROM Files WHERE relativePath=?',(relative,)).fetchmany(2)
        if len(rows)>1:raise Stop('AMBIGUOUS_MANIFEST',5)
        if not rows:return None
        fid,flags,raw=rows[0]
        if flags!=1 or not isinstance(fid,str) or not re.fullmatch('[0-9a-f]{40}',fid):
            raise Stop('UNSAFE_MANIFEST_ENTRY',5)
        from iphone_backup_decrypt.utils import FilePlist
        record=FilePlist(raw)
        if type(record.filesize) is not int or not 0<=record.filesize<=limit:raise Stop('PAYLOAD_LIMIT',7)
        path=self.source/fid[:2]/fid
        # A dangling symlink is unsafe rather than silently missing.
        if path.is_symlink():raise Stop('UNSAFE_PATH',5)
        if not path.exists():return None
        regular(path,self.source,limit+16)
        return fid,record,path

    def lookup(self,relative,limit,track=False):
        record=self.record(relative,limit)
        if record is None:return None
        _,meta,path=record
        if track and path not in self.evidence:self.evidence[path]=fingerprint(path)
        return meta.filesize

    def meta(self,key):
        row=self.catalog.execute('SELECT value FROM archive_meta WHERE key=?',(key,)).fetchone()
        return None if row is None else row[0]

    def set_meta(self,key,value):
        self.catalog.execute('INSERT INTO archive_meta VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,str(value)))

    def open_catalog(self):
        signature=hashlib.sha256(json.dumps(sorted((str(p.relative_to(self.source)),v[1],v[-1]) for p,v in self.evidence.items())).encode()).hexdigest()
        path=self.archive/'catalog.sqlite'
        existing=path.exists()
        if path.is_symlink():raise Stop('UNSAFE_ARCHIVE_PATH',5)
        for suffix in ('-journal','-wal','-shm'):
            if Path(str(path)+suffix).is_symlink():raise Stop('UNSAFE_ARCHIVE_PATH',5)
        if existing:regular(path,self.archive,MAX_ASSET)
        self.catalog=sqlite3.connect(path)
        c=self.catalog
        c.execute('PRAGMA trusted_schema=OFF');c.execute('PRAGMA foreign_keys=ON')
        c.execute('PRAGMA synchronous=FULL')
        # A killed first initialization can leave an empty, rolled-back SQLite
        # file in this exclusively owned archive. Reinitialize only that case.
        if existing and c.execute("SELECT 1 FROM sqlite_master WHERE type='table' LIMIT 1").fetchone() is None:
            existing=False
        if existing:
            if c.execute('PRAGMA quick_check(1)').fetchall()!=[('ok',)]:raise Stop('CATALOG_INTEGRITY_FAILED',6)
            if c.execute('SELECT version FROM schema_migrations ORDER BY version').fetchall()!=[(1,),(2,),(3,)]:
                raise Stop('ARCHIVE_VERSION_UNSUPPORTED',4)
            if self.meta('source_signature')!=signature:raise Stop('RESUME_SOURCE_MISMATCH',6)
            if self.meta('format')!='batch-v1':raise Stop('ARCHIVE_VERSION_UNSUPPORTED',4)
        else:
            migrations=Path(__file__).resolve().parents[1]/'src/wamedia_spike/migrations'
            # One atomic initialization: an interruption never leaves a half schema.
            sql='\n'.join((migrations/name).read_text().replace('BEGIN;','').replace('COMMIT;','') for name in
                          ('001_initial.sql','002_preview_scope.sql','003_batch_archive.sql'))
            c.executescript('BEGIN;\n'+sql)
            run,source,dest,plan=(uuid.uuid4().hex for _ in range(4))
            c.execute('INSERT INTO runs VALUES (?,?)',(run,'inventorying'))
            c.execute('INSERT INTO sources VALUES (?,?)',(source,run))
            c.execute('INSERT INTO destinations VALUES (?,?)',(dest,'single_local_copy_only'))
            c.execute('INSERT INTO export_plans VALUES (?,?)',(plan,run))
            for k,v in dict(format='batch-v1',source_signature=signature,run=run,source=source,dest=dest,plan=plan,
                            inventory_complete='0',scope='all_whatsapp_media_references').items():self.set_meta(k,v)
            c.commit();sync_directory(self.archive)
        if c.execute('PRAGMA foreign_key_check').fetchone() is not None:raise Stop('CATALOG_INTEGRITY_FAILED',6)

    def inventory_all(self):
        with self.chat_database() as chat:
            self.open_catalog()
            self.verify_existing()
            if self.meta('inventory_complete')!='1':
                last=self.meta('last_ref')
                for page in reference_pages(chat,None if last is None else int(last)):
                    with self.catalog:
                        for ref,message,conversation,raw in page:
                            status,kind,size,relative='available','unknown',0,None
                            failure=None
                            if type(ref) is not int or ref<=0:
                                raise Stop('AMBIGUOUS_REFERENCE',5)
                            if any(type(v) is not int or v<=0 for v in (message,conversation)):
                                status='ambiguous_reference';failure='AMBIGUOUS_REFERENCE'
                            elif raw is None or raw=='':status='missing'
                            else:
                                try:
                                    relative=safe_relative(raw)
                                    kind=PurePosixPath(relative).suffix.lower().lstrip('.')
                                    if 'thumb' in PurePosixPath(relative).name.lower():status='thumbnail_only'
                                    elif kind not in EXTENSIONS:status='excluded_by_scope'
                                    else:
                                        found=self.lookup(relative,MAX_ASSET)
                                        if found is None:status='missing'
                                        else:size=found
                                except Stop as e:
                                    if e.code=='PAYLOAD_LIMIT':status='excluded_by_scope';failure='PAYLOAD_LIMIT'
                                    elif e.code=='UNSUPPORTED_MEDIA_PATH':status='unsupported_media';failure=e.code
                                    elif e.code=='UNSAFE_MEDIA_PATH':
                                        # Reject the reference, never normalize or resolve it.
                                        # One bad database value must not erase the page or
                                        # prevent independent safe references being inventoried.
                                        status='unsafe_path';failure=e.code;relative=None
                                    else:raise
                            occurrence=uuid.uuid4().hex
                            self.catalog.execute('INSERT INTO occurrences VALUES (?,NULL,?,NULL,NULL,?)',(occurrence,self.meta('source'),status))
                            self.catalog.execute('INSERT INTO archive_entries VALUES (?,?,?,?,?,?,?)',
                                (ref,occurrence,relative,kind,size,'pending' if status=='available' else 'skipped',failure))
                        self.set_meta('last_ref',page[-1][0])
                    self.progress(stage='inventory',**self.summary())
                self.stable()
                with self.catalog:
                    self.set_meta('inventory_complete','1')
                    self.catalog.execute('UPDATE runs SET status=?',('ready',))
        self.stable()
        return self.summary()

    def summary(self):
        phases=dict(self.catalog.execute('SELECT phase,count(*) FROM archive_entries GROUP BY phase'))
        outcomes=dict(self.catalog.execute('SELECT outcome,count(*) FROM occurrences GROUP BY outcome'))
        pending=phases.get('pending',0);failed=phases.get('failed',0);skipped=phases.get('skipped',0)
        complete=self.meta('inventory_complete')=='1'
        return dict(total=sum(phases.values()),verified=phases.get('verified',0),pending=pending,failed=failed,
                    skipped=skipped,outcomes=outcomes,inventory_complete=complete,
                    pending_bytes=self.catalog.execute("SELECT coalesce(sum(size_bytes),0) FROM archive_entries WHERE phase='pending'").fetchone()[0],
                    unique_assets=self.catalog.execute('SELECT count(*) FROM assets').fetchone()[0],
                    state='inventorying' if not complete else ('paused' if pending else ('partial' if failed or skipped else 'verified')),
                    second_copy_verified=False)

    def verify_existing(self):
        done=0
        for digest,size,expected,expected_size,reread,reread_size,status,relative in self.catalog.execute('''
            SELECT a.sha256,a.size_bytes,v.expected_sha256,v.expected_size,v.reread_sha256,v.reread_size,v.status,v.relative_path
            FROM assets a JOIN copy_verifications v ON a.id=v.asset_id'''):
            if not (digest==expected==reread and size==expected_size==reread_size and status=='verified'):
                raise Stop('ARCHIVE_VERIFICATION_FAILED',6)
            path=output_path(self.archive/'exports',relative)
            try:
                regular(path,self.archive/'exports',MAX_ASSET)
                actual=fingerprint(path)
            except OSError:raise Stop('ARCHIVE_VERIFICATION_FAILED',6) from None
            if actual[1]!=size or actual[-1]!=digest:raise Stop('ARCHIVE_VERIFICATION_FAILED',6)
            done+=1;self.progress(stage='verify_existing',processed=done)
        assets=self.catalog.execute('SELECT count(*) FROM assets').fetchone()[0]
        if done!=assets:raise Stop('ARCHIVE_VERIFICATION_FAILED',6)
        invalid=self.catalog.execute('''SELECT count(*) FROM archive_entries e JOIN occurrences o ON o.id=e.occurrence_id
            WHERE e.phase='verified' AND (o.asset_id IS NULL OR NOT EXISTS
              (SELECT 1 FROM copy_verifications v WHERE v.asset_id=o.asset_id AND v.status='verified'))''').fetchone()[0]
        if invalid:raise Stop('ARCHIVE_VERIFICATION_FAILED',6)

    def export_one(self,row):
        ref,occurrence,relative,kind,size=row
        if shutil.disk_usage(self.archive).free<size+RESERVE:raise Stop('NEED_MORE_DISK_SPACE',7)
        found=self.record(relative,MAX_ASSET)
        if found is None:raise Stop('SELECTED_MEDIA_MISSING',6)
        fid,meta,source=found
        if meta.filesize!=size:raise Stop('SOURCE_CHANGED',6)
        before=fingerprint(source)
        key=self.backup._keybag.unwrapKeyForClass(meta.protection_class,meta.encryption_key)
        try:
            actual=padded_plaintext_size(source,self.source,key,limit=MAX_ASSET)
        except Stop as e:raise Stop(e.code.replace('CHAT_','MEDIA_'),e.exit_code) from None
        if actual!=size:raise Stop('SIZE_MISMATCH',6)
        temporary=self.work/(uuid.uuid4().hex+'.partial')
        owned=False
        try:
            fd=os.open(temporary,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
            owned=True
            os.close(fd)
            self.backup._decrypt_file_to_disk(file_id=fid,key=key,file_plist=meta,output_filepath=str(temporary))
            regular(temporary,self.work,MAX_ASSET)
            copied=fingerprint(temporary)
            with temporary.open('rb') as stream:detected=media_kind(stream.read(MEDIA_HEADER_LIMIT))
            if detected is None:raise Stop('UNSUPPORTED_MEDIA_CONTENT',4)
            if copied[1]!=size:raise Stop('SIZE_MISMATCH',6)
            reference=decrypted_digest(source,key)
            if fingerprint(source)!=before:raise Stop('SOURCE_CHANGED',6)
            if reference!=(copied[-1],size):raise Stop('SOURCE_OUTPUT_MISMATCH',6)
            digest=copied[-1]
            target_relative='unknown-date/'+digest+'.'+detected
            target=output_path(self.archive/'exports',target_relative)
            target.parent.parent.mkdir(mode=0o700,exist_ok=True)
            private_directory(target.parent.parent)
            target.parent.mkdir(mode=0o700,exist_ok=True)
            private_directory(target.parent)
            with temporary.open('rb') as stream:os.fsync(stream.fileno())
            try:os.link(temporary,target)
            except FileExistsError:
                regular(target,self.archive/'exports',MAX_ASSET)
                previous=fingerprint(target)
                if previous[1]!=size or previous[-1]!=digest:raise Stop('DESTINATION_CONFLICT',5)
            final=fingerprint(target)
            if final[1]!=size or final[-1]!=digest:raise Stop('REREAD_MISMATCH',6)
            sync_directory(target.parent);sync_directory(target.parent.parent);sync_directory(self.archive)
            with self.catalog:
                existing=self.catalog.execute('SELECT id FROM assets WHERE sha256=? AND size_bytes=?',(digest,size)).fetchone()
                asset=existing[0] if existing else uuid.uuid4().hex
                if not existing:
                    self.catalog.execute("INSERT INTO assets VALUES (?,?,?,?,?,? ,datetime('now'),datetime('now'))",(asset,digest,size,detected,detected,'hash_verified'))
                    self.catalog.execute("INSERT INTO copy_verifications VALUES (?,?,?,?,?,?,?,datetime('now'),?,NULL)",
                        (asset,self.meta('dest'),digest,size,digest,size,'verified',target_relative))
                    self.catalog.execute('INSERT INTO export_items VALUES (?,?,?)',(self.meta('plan'),asset,'verified'))
                self.catalog.execute("UPDATE occurrences SET asset_id=?,outcome='available' WHERE id=?",(asset,occurrence))
                self.catalog.execute("UPDATE archive_entries SET phase='verified',failure_code=NULL WHERE ref_id=?",(ref,))
        except (Stop,OSError):
            try:unchanged=fingerprint(source)==before
            except OSError:unchanged=False
            if not unchanged:raise Stop('SOURCE_CHANGED',6) from None
            raise
        finally:
            del key
            if owned:temporary.unlink(missing_ok=True)

    def export_batch(self,limit=100,retry_failed=False):
        if type(limit) is not int or not 1<=limit<=1000:raise Stop('INVALID_BATCH_SIZE',2)
        if self.meta('inventory_complete')!='1':raise Stop('INVENTORY_INCOMPLETE',6)
        self.stable()
        if retry_failed:
            with self.catalog:self.catalog.execute("UPDATE archive_entries SET phase='pending' WHERE phase='failed'")
        before=self.summary();completed=0;failures=0
        rows=self.catalog.execute("SELECT ref_id,occurrence_id,relative_path,kind,size_bytes FROM archive_entries WHERE phase='pending' ORDER BY ref_id LIMIT ?",(limit,)).fetchall()
        for row in rows:
            try:self.export_one(row);completed+=1
            except Stop as e:
                if e.code in {'SOURCE_CHANGED','NEED_MORE_DISK_SPACE','DESTINATION_CONFLICT','UNSAFE_PATH','UNSAFE_ARCHIVE_PATH','UNSAFE_MANIFEST_ENTRY','AMBIGUOUS_MANIFEST','ARCHIVE_PERMISSIONS','SOURCE_FILE_TYPE_UNSUPPORTED'}:raise
                outcome='missing' if e.code=='SELECTED_MEDIA_MISSING' else ('unsupported_media' if e.code=='UNSUPPORTED_MEDIA_CONTENT' else 'read_error')
                with self.catalog:
                    self.catalog.execute("UPDATE archive_entries SET phase='failed',failure_code=? WHERE ref_id=?",(e.code,row[0]))
                    self.catalog.execute('UPDATE occurrences SET outcome=? WHERE id=?',(outcome,row[1]))
                failures+=1
            except OSError as e:
                if e.errno in (errno.ENOSPC,errno.EFBIG):raise Stop('DISK_RESOURCE_LIMIT',7) from None
                with self.catalog:
                    self.catalog.execute("UPDATE archive_entries SET phase='failed',failure_code='MEDIA_READ_WRITE_ERROR' WHERE ref_id=?",(row[0],))
                    self.catalog.execute("UPDATE occurrences SET outcome='read_error' WHERE id=?",(row[1],))
                failures+=1
            self.progress(stage='export',total=before['total'],verified=before['verified']+completed,
                          pending=before['pending']-completed-failures,failed=before['failed']+failures)
        self.stable()
        result=self.summary()
        with self.catalog:self.catalog.execute('UPDATE runs SET status=?',(result['state'],))
        return result

    def close(self):
        if self.index is not None:self.index.close();self.index=None
        super().close()
