"""Behavioral crash, integrity and large-file regressions; invented data only."""
from contextlib import closing, nullcontext
from pathlib import Path
import hashlib
import os
import sqlite3
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
sys.path.insert(0,str(ROOT/'.tools/macos-deps'))
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from iphone_backup_decrypt import utils
from batch import BatchSession, reference_pages, output_path, Stop, fingerprint
from batch_launcher import lock_archive,cleanup_scratch

class BatchTests(unittest.TestCase):
    def make_session(self,root,size=69):
        archive=root/'archive';archive.mkdir(mode=0o700)
        source=root/'source';source.mkdir(mode=0o700)
        scratch=archive/'tmp';scratch.mkdir(mode=0o700)
        path=source/'encrypted';key=b'K'*32;cipher=AES.new(key,AES.MODE_CBC,iv=bytes(16))
        digest=hashlib.sha256();remaining=size
        # First block is recognized as a PNG, subsequent bytes are invented.
        block=b'\x89PNG\r\n\x1a\n'+b'A'*(1024**2-8)
        with path.open('wb') as stream:
            while remaining>=len(block):
                stream.write(cipher.encrypt(block));digest.update(block);remaining-=len(block);block=b'A'*len(block)
            final=block[:remaining];digest.update(final);stream.write(cipher.encrypt(pad(final,16)))
        meta=SimpleNamespace(filesize=size,mtime=0,protection_class=4,encryption_key=b'INVENTED')
        s=object.__new__(BatchSession)
        s.source=source;s.work=scratch;s.archive=archive;s.evidence={path:fingerprint(path)}
        s.catalog=None;s.index=None;s.progress=lambda **kw:None
        s.record=lambda relative,limit:('0'*40,meta,path)
        def extract(**kwargs):
            utils.aes_decrypt_chunked(in_filename=str(path),out_filepath=kwargs['output_filepath'],key=key,file_plist=meta)
        s.backup=SimpleNamespace(_keybag=SimpleNamespace(unwrapKeyForClass=lambda *args:key),_decrypt_file_to_disk=extract,_temp_manifest_db_conn=None)
        s.open_catalog()
        occurrence='invented-occurrence'
        with s.catalog:
            s.set_meta('inventory_complete','1')
            s.catalog.execute('INSERT INTO occurrences VALUES (?,NULL,?,NULL,NULL,?)',(occurrence,s.meta('source'),'available'))
            s.catalog.execute('INSERT INTO archive_entries VALUES (?,?,?,?,?,?,NULL)',(1,occurrence,'Message/Media/invented.png','png',size,'pending'))
        return s,(1,occurrence,'Message/Media/invented.png','png',size),digest.hexdigest()

    def test_inventory_pages_include_null_paths_without_truncation(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder).resolve()/'chat.sqlite'
            with closing(sqlite3.connect(path)) as c:
                c.executescript('''CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY,ZMESSAGE INTEGER,ZMEDIALOCALPATH TEXT);
                    CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY,ZCHATSESSION INTEGER);
                    CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY);
                    INSERT INTO ZWAMESSAGE VALUES (1,1);INSERT INTO ZWACHATSESSION VALUES (1);''')
                c.executemany('INSERT INTO ZWAMEDIAITEM VALUES (?,1,?)',((i,None if i%2 else 'Media/invented.png') for i in range(1,1204)));c.commit()
            pages=list(reference_pages(path))
            self.assertEqual([len(p) for p in pages],[500,500,203])
            self.assertEqual([r[0] for p in pages for r in p],list(range(1,1204)))
            self.assertEqual(sum(len(p) for p in reference_pages(path,after=500)),703)

    def test_interrupted_inventory_resumes_committed_page_without_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();source=root/'source';source.mkdir();chat=source/'chat.sqlite'
            archive=root/'archive';archive.mkdir(mode=0o700)
            with closing(sqlite3.connect(chat)) as c:
                c.executescript('''CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY,ZMESSAGE INTEGER,ZMEDIALOCALPATH TEXT);
                    CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY,ZCHATSESSION INTEGER);
                    CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY);
                    INSERT INTO ZWAMESSAGE VALUES (1,1);INSERT INTO ZWACHATSESSION VALUES (1);''')
                c.executemany('INSERT INTO ZWAMEDIAITEM VALUES (?,1,?)',((i,None if i%2 else 'Media/invented.png') for i in range(1,1204)));c.commit()
            def session(progress):
                s=object.__new__(BatchSession);s.archive=archive;s.source=source;s.evidence={chat:fingerprint(chat)}
                s.catalog=None;s.index=None;s.backup=None;s.progress=progress
                s.chat_database=lambda:nullcontext(chat)
                s.lookup=lambda relative,limit:69
                return s
            def interrupt(**data):raise KeyboardInterrupt
            s=session(interrupt)
            try:
                with self.assertRaises(KeyboardInterrupt):s.inventory_all()
                self.assertEqual(s.summary()['total'],500)
                self.assertFalse(s.summary()['inventory_complete'])
            finally:s.close()
            s=session(lambda **kw:None)
            try:
                result=s.inventory_all()
                self.assertTrue(result['inventory_complete']);self.assertEqual(result['total'],1203)
                self.assertEqual(result['pending'],601);self.assertEqual(result['skipped'],602)
                self.assertEqual(s.catalog.execute('SELECT count(DISTINCT ref_id) FROM archive_entries').fetchone()[0],1203)
            finally:s.close()

    def test_unresolvable_reference_is_counted_but_never_exportable(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();archive=root/'archive';archive.mkdir(mode=0o700)
            source=root/'source';source.mkdir();chat=source/'chat.sqlite'
            with closing(sqlite3.connect(chat)) as c:
                c.executescript('''CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY,ZMESSAGE INTEGER,ZMEDIALOCALPATH TEXT);
                    CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY,ZCHATSESSION INTEGER);
                    CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY);
                    INSERT INTO ZWAMEDIAITEM VALUES (1,NULL,'Media/invented.png');''')
            s=object.__new__(BatchSession);s.archive=archive;s.source=source;s.evidence={chat:fingerprint(chat)}
            s.catalog=None;s.index=None;s.backup=None;s.progress=lambda **kw:None
            s.chat_database=lambda:nullcontext(chat)
            try:
                result=s.inventory_all()
                self.assertEqual(result['total'],1);self.assertEqual(result['pending'],0)
                self.assertEqual(result['outcomes'],{'ambiguous_reference':1})
                self.assertEqual(result['state'],'partial')
            finally:s.close()

    def test_unsafe_reference_values_are_never_resolved_exported_or_retried(self):
        rejected=['/private/tmp/INVENTED_PRIVATE.png','../Media/INVENTED_PRIVATE.png',
                  'Media/../INVENTED_PRIVATE.png','Media//INVENTED_PRIVATE.png',
                  './Media/INVENTED_PRIVATE.png','Media/./INVENTED_PRIVATE.png',
                  'Media/INVENTED_PRIVATE\\file.png','Media/INVENTED_PRIVATE\x00.png',
                  b'Media/INVENTED_PRIVATE.png']
        with tempfile.TemporaryDirectory() as folder:
            s,_,_=self.make_session(Path(folder).resolve());chat=s.source/'chat.sqlite'
            with closing(sqlite3.connect(chat)) as c:
                c.executescript('''CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY,ZMESSAGE INTEGER,ZMEDIALOCALPATH TEXT);
                    CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY,ZCHATSESSION INTEGER);
                    CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY);
                    INSERT INTO ZWAMESSAGE VALUES (1,1);INSERT INTO ZWACHATSESSION VALUES (1);''')
                values=['Media/invented.png',*rejected,'Media/invented.png']
                c.executemany('INSERT INTO ZWAMEDIAITEM VALUES (?,1,?)',enumerate(values,1));c.commit()
            s.evidence[chat]=fingerprint(chat);s.chat_database=lambda:nullcontext(chat)
            with s.catalog:
                s.catalog.execute('DELETE FROM archive_entries');s.catalog.execute('DELETE FROM occurrences')
                s.set_meta('inventory_complete','0')
            # Rebind the test-only catalog signature to include the invented chat.
            s.catalog.close();s.catalog=None
            (s.archive/'catalog.sqlite').unlink()
            lookup=s.lookup
            def only_safe(relative,limit):
                self.assertEqual(relative,'Message/Media/invented.png')
                return lookup(relative,limit)
            s.lookup=only_safe
            try:
                result=s.inventory_all()
                self.assertEqual(result['total'],len(values));self.assertEqual(result['pending'],2)
                self.assertEqual(result['outcomes'],{'available':2,'unsafe_path':len(rejected)})
                self.assertEqual(s.catalog.execute("SELECT relative_path,phase,failure_code FROM archive_entries WHERE phase='skipped'").fetchall(),
                                 [(None,'skipped','UNSAFE_MEDIA_PATH')]*len(rejected))
                result=s.export_batch(100,retry_failed=True)
                self.assertEqual(result['verified'],2);self.assertEqual(result['unique_assets'],1)
                self.assertEqual(result['state'],'partial');self.assertEqual(result['skipped'],len(rejected))
                s.catalog.close();s.catalog=None
                result=s.inventory_all()
                self.assertEqual(result['verified'],2);self.assertEqual(result['total'],len(values))
                with patch.object(s,'export_one',side_effect=AssertionError('UNSAFE_RETRY')):
                    result=s.export_batch(100,retry_failed=True)
                self.assertEqual(result['pending'],0);self.assertEqual(result['failed'],0)
            finally:s.close()

    def test_filesystem_and_manifest_safety_errors_still_stop_inventory(self):
        for code in ('UNSAFE_PATH','AMBIGUOUS_MANIFEST','UNSAFE_MANIFEST_ENTRY','SOURCE_CHANGED'):
            with self.subTest(code=code),tempfile.TemporaryDirectory() as folder:
                s,_,_=self.make_session(Path(folder).resolve())
                with s.catalog:s.set_meta('inventory_complete','0')
                s.catalog.close();s.catalog=None
                s.chat_database=lambda:nullcontext(s.source/'unused.sqlite')
                s.lookup=lambda *args:(_ for _ in ()).throw(Stop(code,5))
                try:
                    with patch('batch.reference_pages',return_value=iter([[(2,1,1,'Media/invented.png')]])):
                        with self.assertRaises(Stop) as got:s.inventory_all()
                    self.assertEqual(got.exception.code,code)
                    self.assertEqual(s.summary()['total'],1)
                    self.assertFalse(s.summary()['inventory_complete'])
                finally:s.close()

    def test_crash_after_atomic_link_adopts_only_identical_output(self):
        with tempfile.TemporaryDirectory() as folder:
            s,row,digest=self.make_session(Path(folder).resolve())
            link=os.link
            def crash(*args):link(*args);raise OSError('INVENTED_CRASH')
            try:
                with patch('batch.os.link',side_effect=crash),self.assertRaises(OSError):s.export_one(row)
                self.assertEqual(s.summary()['pending'],1)
                self.assertEqual(s.summary()['unique_assets'],0)
                s.export_one(row)
                self.assertEqual(s.summary()['verified'],1)
                self.assertEqual(s.summary()['unique_assets'],1)
                self.assertEqual(len(list((s.archive/'exports').rglob('*.png'))),1)
                s.verify_existing()
            finally:s.close()

    def test_foreign_output_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as folder:
            s,row,digest=self.make_session(Path(folder).resolve())
            target=s.archive/'exports/unknown-date'/(digest+'.png');target.parent.mkdir(parents=True,mode=0o700);target.parent.parent.chmod(0o700)
            target.write_bytes(b'FOREIGN')
            try:
                with self.assertRaises(Stop) as got:s.export_one(row)
                self.assertEqual(got.exception.code,'DESTINATION_CONFLICT')
                self.assertEqual(target.read_bytes(),b'FOREIGN')
                self.assertEqual(s.summary()['verified'],0)
            finally:s.close()

    def test_source_change_during_export_does_not_commit(self):
        with tempfile.TemporaryDirectory() as folder:
            s,row,digest=self.make_session(Path(folder).resolve());original=s.backup._decrypt_file_to_disk
            def mutate(**kw):
                original(**kw)
                path=s.source/'encrypted'
                data=bytearray(path.read_bytes());data[0]^=1;path.write_bytes(data)
            s.backup._decrypt_file_to_disk=mutate
            try:
                with self.assertRaises(Stop) as got:s.export_one(row)
                self.assertEqual(got.exception.code,'SOURCE_CHANGED')
                self.assertEqual(s.summary()['verified'],0)
            finally:s.close()

    def test_large_media_streams_beyond_previous_128_mib_limit(self):
        with tempfile.TemporaryDirectory() as folder:
            size=129*1024**2
            s,row,digest=self.make_session(Path(folder).resolve(),size)
            try:
                s.export_one(row);s.verify_existing()
                target=next((s.archive/'exports').rglob('*.png'))
                self.assertEqual(target.stat().st_size,size)
                self.assertEqual(fingerprint(target)[-1],digest)
            finally:s.close()

    def test_archive_lease_and_symlink_safety(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();archive=root/'archive';archive.mkdir(mode=0o700)
            (archive/'.batch-v1').write_bytes(b'wamedia-batch-v1\n')
            fd=lock_archive(archive)
            try:
                with self.assertRaises(RuntimeError):lock_archive(archive)
            finally:os.close(fd)
            outside=root/'outside';outside.mkdir();(outside/'keep').write_text('INVENTED')
            (archive/'tmp').symlink_to(outside,target_is_directory=True)
            with self.assertRaises(RuntimeError):cleanup_scratch(archive)
            self.assertEqual((outside/'keep').read_text(),'INVENTED')
            (archive/'exports').symlink_to(outside,target_is_directory=True)
            with self.assertRaises(Stop):output_path(archive/'exports','unknown-date/'+('a'*64)+'.png')

    def test_inherited_lease_survives_parent_descriptor_close(self):
        with tempfile.TemporaryDirectory() as folder:
            archive=Path(folder).resolve();archive.chmod(0o700)
            (archive/'.batch-v1').write_bytes(b'wamedia-batch-v1\n')
            fd=lock_archive(archive)
            child=subprocess.Popen([sys.executable,'-I','-c','import time;print("ready",flush=True);time.sleep(30)'],
                pass_fds=(fd,),stdout=subprocess.PIPE)
            os.close(fd)
            try:
                self.assertEqual(child.stdout.readline(),b'ready\n')
                with self.assertRaises(RuntimeError):lock_archive(archive)
            finally:child.kill();child.wait();child.stdout.close()
            fd=lock_archive(archive);os.close(fd)

    def test_insufficient_disk_space_keeps_pending(self):
        with tempfile.TemporaryDirectory() as folder:
            s,row,digest=self.make_session(Path(folder).resolve())
            try:
                with patch('batch.shutil.disk_usage',return_value=SimpleNamespace(free=0)),self.assertRaises(Stop) as got:s.export_batch(1)
                self.assertEqual(got.exception.code,'NEED_MORE_DISK_SPACE')
                self.assertEqual(s.summary()['pending'],1)
            finally:s.close()

    def test_individual_failure_is_recorded_and_explicit_retry_succeeds(self):
        with tempfile.TemporaryDirectory() as folder:
            s,row,digest=self.make_session(Path(folder).resolve())
            try:
                with patch.object(s,'export_one',side_effect=Stop('MEDIA_READ_WRITE_ERROR',6)):
                    result=s.export_batch(10)
                self.assertEqual(result['state'],'partial');self.assertEqual(result['failed'],1)
                self.assertEqual(s.catalog.execute('SELECT failure_code FROM archive_entries').fetchone()[0],'MEDIA_READ_WRITE_ERROR')
                result=s.export_batch(10,retry_failed=True)
                self.assertEqual(result['state'],'verified');self.assertEqual(result['failed'],0)
                self.assertEqual(result['verified'],1)
            finally:s.close()

    def test_gif_and_mp4_bytes_and_type_are_preserved(self):
        import base64
        gif=base64.b64decode('R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7')
        # Container signature fixture only, not a claim of playable MP4 encoding.
        mp4=b'\x00\x00\x00\x18ftypisom\x00\x00\x00\x00isommp42'+b'INVENTED_VIDEO_PAYLOAD'
        for kind,payload in [('gif',gif),('mp4',mp4)]:
            with self.subTest(kind=kind),tempfile.TemporaryDirectory() as folder:
                s,row,_=self.make_session(Path(folder).resolve())
                try:
                    _,meta,path=s.record('',0);meta.filesize=len(payload)
                    path.write_bytes(AES.new(b'K'*32,AES.MODE_CBC,iv=bytes(16)).encrypt(pad(payload,16)))
                    s.evidence={path:fingerprint(path)}
                    with s.catalog:s.catalog.execute('UPDATE archive_entries SET size_bytes=?',(len(payload),))
                    result=s.export_batch(1)
                    self.assertEqual(result['state'],'verified')
                    files=list((s.archive/'exports').rglob('*.'+kind))
                    self.assertEqual(len(files),1);self.assertEqual(files[0].read_bytes(),payload)
                finally:s.close()

if __name__=='__main__':unittest.main()
