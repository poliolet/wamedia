"""Read-only diagnostic regressions with invented catalogs and headers."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'preview'))
import diagnose_mp4 as diagnostic
from confinement import profile


class DiagnosticTests(unittest.TestCase):
    def test_bounded_header_classification_and_redaction(self):
        data=(24).to_bytes(4,'big')+b'ftypiso6'+bytes(4)+b'isommp42'
        self.assertEqual(diagnostic.classify(data,len(data)),('ftyp','ftyp_at_start','iso6','isom,mp42'))
        prefix=(8).to_bytes(4,'big')+b'free'
        self.assertEqual(diagnostic.classify(prefix+data,len(prefix+data))[1],'ftyp_after_box')
        self.assertEqual(diagnostic.classify(data,12)[1],'invalid_box_length')
        self.assertEqual(diagnostic.classify(data[:16],len(data))[1],'ftyp_exceeds_prefix')
        self.assertEqual(diagnostic.classify(prefix*257+data,8*257+len(data))[1],'box_limit')
        secret=(20).to_bytes(4,'big')+b'ftypSECR'+bytes(4)+b'ET!!'
        result=diagnostic.classify(secret,len(secret))
        self.assertEqual(result[2:],('other','other'))
        self.assertNotIn('SECR',str(result))

    def test_catalog_error_has_stage_without_sql_or_path(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();catalog=root/'catalog.sqlite'
            with closing(sqlite3.connect(catalog)) as db:
                db.execute('CREATE TABLE invented (x)');db.commit()
            fd=os.open(root/'.lock',os.O_CREAT|os.O_RDWR,0o600)
            try:
                before=catalog.read_bytes()
                with self.assertRaises(diagnostic.Stop) as caught:
                    diagnostic.catalog_check(dict(archive=str(root),lock_fd=fd))
                self.assertEqual(caught.exception.code,'DIAG_CATALOG_PREFLIGHT_SQLITE_ERROR')
                self.assertEqual(catalog.read_bytes(),before)
            finally:os.close(fd)

    @unittest.skipUnless(sys.platform=='darwin','native Seatbelt regression')
    def test_sqlite_requires_parent_metadata_but_archive_remains_read_only(self):
        with tempfile.TemporaryDirectory(dir='/private/tmp') as folder:
            root=Path(folder);work=root/'work';guard=root/'guard';source=root/'source'
            for path in (work,guard,source):path.mkdir()
            archive=root/'separate-parent/archive';archive.mkdir(parents=True)
            catalog=archive/'catalog.sqlite'
            with closing(sqlite3.connect(catalog)) as db:
                db.execute('CREATE TABLE invented (x)');db.commit()
            script=root/'invented.py';script.write_text('')
            code="import sqlite3;from pathlib import Path;c=sqlite3.connect(Path("+repr(str(catalog))+").as_uri()+'?mode=ro',uri=True);assert c.execute('SELECT count(*) FROM invented').fetchone()==(0,)"
            old=profile(source,work,guard)+'(allow file-read* (subpath '+diagnostic.json.dumps(str(archive))+'))'
            new=diagnostic.diagnostic_policy(source,work,guard,archive,script)
            def run(policy,command):
                return subprocess.run(['/usr/bin/sandbox-exec','-p',policy,sys.executable,'-I','-S','-c',command],capture_output=True)
            before=catalog.read_bytes()
            self.assertNotEqual(run(old,code).returncode,0)
            self.assertEqual(run(new,code).returncode,0)
            self.assertNotEqual(run(new,"from pathlib import Path;Path("+repr(str(archive/'forbidden'))+").write_bytes(b'x')").returncode,0)
            sibling=archive.parent/'private-sibling';sibling.write_bytes(b'INVENTED')
            self.assertNotEqual(run(new,"from pathlib import Path;Path("+repr(str(sibling))+").read_bytes()").returncode,0)
            self.assertFalse((archive/'forbidden').exists());self.assertEqual(catalog.read_bytes(),before)

    def test_failed_preflight_never_prompts_for_password_or_retries(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);archive=root/'batch-invented';archive.mkdir()
            with patch.object(diagnostic,'runtime_check'),patch.object(diagnostic,'source_picker',return_value=root/'invented-source'),patch.object(diagnostic,'private_base',return_value=root),patch.object(diagnostic,'lock_archive',return_value=os.open('/dev/null',os.O_RDONLY)),patch('builtins.input',side_effect=['1','START']),patch.object(diagnostic,'password_prompt') as password,patch.object(diagnostic.subprocess,'Popen') as spawn,patch.object(diagnostic,'send'),patch.object(diagnostic,'child_result',side_effect=diagnostic.Stop('DIAG_CATALOG_PREFLIGHT_SQLITE_CANTOPEN',6)):
                spawn.return_value.poll.return_value=6
                with self.assertRaises(diagnostic.Stop):diagnostic.parent()
                password.assert_not_called();self.assertEqual(spawn.call_count,1)


if __name__=='__main__':unittest.main()
