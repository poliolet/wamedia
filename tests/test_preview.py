"""Security/correctness regressions for the bounded native preview; invented inputs only."""
from contextlib import closing
import importlib.util
from pathlib import Path
import sqlite3
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import warnings

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
import core
import launcher
import install_local

class PreviewTests(unittest.TestCase):
    def test_large_chat_returns_bounded_explicit_sample_without_missing_paths(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder).resolve()/'invented.sqlite'
            with closing(sqlite3.connect(path)) as db:
                db.executescript('''CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY,ZMESSAGE INTEGER,ZMEDIALOCALPATH TEXT);
                    CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY,ZCHATSESSION INTEGER);
                    CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY);
                    INSERT INTO ZWAMESSAGE VALUES (1,1);INSERT INTO ZWACHATSESSION VALUES (1);''')
                db.executemany('INSERT INTO ZWAMEDIAITEM VALUES (?,1,?)',((i,'Media/invented.png') for i in range(1,10006)))
                db.executemany('INSERT INTO ZWAMEDIAITEM VALUES (?,1,?)',[(10006,None),(10007,'')]);db.commit()
            rows,more=core.references(path)
            self.assertTrue(more);self.assertEqual(len(rows),100)
            self.assertEqual([r[0] for r in rows],list(range(10005,9905,-1)))
            with closing(sqlite3.connect(path)) as db:
                db.execute('DELETE FROM ZWAMEDIAITEM WHERE Z_PK>100');db.commit()
            rows,more=core.references(path)
            self.assertFalse(more);self.assertEqual(len(rows),100)

    def test_chat_padding_length_rejects_bad_tails_and_bounds(self):
        with patch.object(sys,'path',[str(ROOT/'.tools/macos-deps'),*sys.path]):
            from Crypto.Cipher import AES
            from Crypto.Util.Padding import pad
        key=b'X'*32
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();path=root/'invented'
            for size in (0,1,15,16,17,4096):
                data=pad(b'A'*size,16)
                path.write_bytes(AES.new(key,AES.MODE_CBC,iv=bytes(16)).encrypt(data))
                self.assertEqual(core.padded_plaintext_size(path,root,key),size)
            for data in (b'A'*16,b'A'*15+b'\x00',b'A'*14+b'\x01\x02'):
                path.write_bytes(AES.new(key,AES.MODE_CBC,iv=bytes(16)).encrypt(data))
                with self.assertRaises(core.Stop) as got:core.padded_plaintext_size(path,root,key)
                self.assertEqual(got.exception.code,'CHAT_PADDING_INVALID')
            for data in (b'',b'A'*17):
                path.write_bytes(data)
                with self.assertRaises(core.Stop) as got:core.padded_plaintext_size(path,root,key)
                self.assertEqual(got.exception.code,'CHAT_CIPHERTEXT_LENGTH_INVALID')
            with path.open('wb') as stream:stream.truncate(core.MAX_DB+32)
            with self.assertRaises(core.Stop):core.padded_plaintext_size(path,root,key)

    def test_chat_integrity_rejects_truncation_extra_pages_and_corruption(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder).resolve()/'invented.sqlite'
            with closing(sqlite3.connect(path)) as db:
                db.execute('CREATE TABLE invented (x TEXT)');db.commit()
            good=path.read_bytes()
            core.check_chat_integrity(path)
            for bad in (good[:-512],good+bytes(4096),bytes(len(good)),good[:4096]+bytes(4096)):
                path.write_bytes(bad)
                with self.assertRaises(core.Stop) as got:core.check_chat_integrity(path)
                self.assertEqual(got.exception.code,'CHAT_INTEGRITY_FAILED')

    def test_large_manifest_accepted_without_broadening_other_file_limits(self):
        import plistlib
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            for name,data in [('Info.plist',{}),('Manifest.plist',{'IsEncrypted':True}),('Status.plist',{'SnapshotState':'finished'})]:
                (root/name).write_bytes(plistlib.dumps(data))
            manifest=root/'Manifest.db'
            with manifest.open('wb') as stream:stream.truncate(960*1024**2)
            with patch.object(core,'fingerprint',return_value=('invented',)):
                self.assertEqual(len(core.preflight(root)),4)
            with self.assertRaises(core.Stop):core.regular(manifest,root,core.MAX_DB)
            with manifest.open('wb') as stream:stream.truncate(1024**3+16)
            with patch.object(core,'fingerprint',return_value=('invented',)),self.assertRaises(core.Stop):core.preflight(root)

    @unittest.skipUnless(Path('/bin/zsh').exists(),'macOS launcher shell')
    def test_native_launcher_preserves_program_exit_code(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();entry=root/'invented program.py';entry.write_text('raise SystemExit(7)\n')
            command=root/'Launch.command';command.write_text(install_local.launcher_text(sys.executable,entry))
            result=subprocess.run(['/bin/zsh',str(command)],input='\n',text=True,capture_output=True)
            self.assertEqual(result.returncode,7);self.assertEqual(result.stderr,'')

    def test_installer_rejects_dangling_launcher_without_following_it(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder).resolve();base=home/'Library/Application Support/Wamedia Preview';base.mkdir(parents=True,mode=0o700)
            outside=home/'unowned';(base/'Launch Wamedia.command').symlink_to(outside)
            with patch.object(Path,'home',return_value=home),self.assertRaises(RuntimeError):install_local.main()
            self.assertFalse(outside.exists());self.assertFalse((base/'app').exists())

    def test_success_summary_requires_matching_process_exit(self):
        with self.assertRaises(RuntimeError):launcher.verified_exit({'exit_code':0,'exported':1},1)
        self.assertFalse(launcher.verified_exit({'exit_code':0,'exported':0},0))
        self.assertTrue(launcher.verified_exit({'exit_code':0,'exported':1},0))

    def test_nonterminal_password_never_calls_getpass(self):
        with patch.object(launcher.sys.stdin,'isatty',return_value=False), patch.object(launcher.getpass,'getpass') as prompt:
            with self.assertRaises(RuntimeError): launcher.password_prompt()
            prompt.assert_not_called()

    def test_echo_fallback_is_an_error(self):
        def fallback(*args): warnings.warn('invented terminal failure',launcher.getpass.GetPassWarning)
        with patch.object(launcher.sys.stdin,'isatty',return_value=True),patch.object(launcher.sys.stderr,'isatty',return_value=True),patch.object(launcher.getpass,'getpass',side_effect=fallback):
            with self.assertRaises(launcher.getpass.GetPassWarning): launcher.password_prompt()

    def test_private_storage_rejects_symlink_before_creating_jobs(self):
        with tempfile.TemporaryDirectory() as folder:
            home=Path(folder).resolve();other=home/'sync';other.mkdir();(home/'Library').symlink_to(other,target_is_directory=True)
            with self.assertRaises(RuntimeError):launcher.private_base(home)
            self.assertEqual(list(other.iterdir()),[])

    def test_source_file_symlink_and_escape_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();source=root/'source';source.mkdir();outside=root/'outside';outside.write_bytes(b'INVENTED')
            p=source/'linked';p.symlink_to(outside)
            for path in (p,outside):
                with self.subTest(path=path.name),self.assertRaises(core.Stop): core.regular(path,source,100)

    def test_path_validation_and_content_detection(self):
        for raw in ('../escape','/absolute','Media//a.png','Media/../a.png','Media/\x00a'):
            with self.subTest(raw=raw),self.assertRaises(core.Stop):core.safe_relative(raw)
        self.assertEqual(core.safe_relative('Media/renamed.png'),'Message/Media/renamed.png')
        self.assertIsNone(core.media_kind(b'not an image despite .png'))
        self.assertEqual(core.media_kind(b'\x89PNG\r\n\x1a\n'),'png')

    def test_incomplete_backup_blocks_before_candidate_import(self):
        import plistlib
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve()
            for name,data in [('Info.plist',{}),('Manifest.plist',{'IsEncrypted':True}),('Status.plist',{'SnapshotState':'in-progress'})]:
                (root/name).write_bytes(plistlib.dumps(data))
            (root/'Manifest.db').write_bytes(b'invented')
            with self.assertRaises(core.Stop) as got:core.preflight(root)
            self.assertEqual(got.exception.code,'BACKUP_NOT_FINISHED')

    def test_invalid_schema_cannot_report_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder).resolve()/'chat.sqlite'
            with closing(sqlite3.connect(path)) as db:db.execute('CREATE TABLE unrelated (x TEXT)')
            with self.assertRaises(core.Stop) as got:core.references(path)
            self.assertEqual(got.exception.code,'UNSUPPORTED_WHATSAPP_SCHEMA')

    def test_source_same_size_mutation_detected(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();p=root/'invented';p.write_bytes(b'abcd')
            s=object.__new__(core.Session);s.source=root;s.evidence={p:core.fingerprint(p)}
            p.write_bytes(b'wxyz')
            with self.assertRaises(core.Stop):s.stable()

if __name__=='__main__':unittest.main()
