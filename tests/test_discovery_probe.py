"""Independent invented SQLite fixtures; no candidate imports or personal input."""
from contextlib import closing
import importlib.util
from pathlib import Path
import sqlite3
import tempfile
import unittest

def module():
    spec = importlib.util.spec_from_file_location('discovery', Path(__file__).resolve().parents[1]/'tools/discovery_probe.py')
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m

def fixture(path, media_path='Media/renamed-by-test.png', unsupported=False, broken=False):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript('''
            CREATE TABLE ZWACHATSESSION (Z_PK INTEGER PRIMARY KEY, ZTITLE TEXT);
            CREATE TABLE ZWAMESSAGE (Z_PK INTEGER PRIMARY KEY, ZCHATSESSION INTEGER, ZTEXT TEXT);
            CREATE TABLE ZWAMEDIAITEM (Z_PK INTEGER PRIMARY KEY, ZMESSAGE INTEGER, ZMEDIALOCALPATH TEXT, ZMEDIAKEY TEXT);
            INSERT INTO ZWACHATSESSION VALUES (7, 'INVENTED_PRIVATE_TITLE');
            INSERT INTO ZWAMESSAGE VALUES (11, 7, 'INVENTED_PRIVATE_BODY');
            INSERT INTO ZWAMESSAGE VALUES (12, 7, 'INVENTED_PRIVATE_BODY');
        ''')
        db.execute('INSERT INTO ZWAMEDIAITEM VALUES (?,?,?,?)', (21, 999 if broken else 11, media_path, 'INVENTED_PRIVATE_KEY'))
        db.execute('INSERT INTO ZWAMEDIAITEM VALUES (22,12,?,?)', ('Media/absent.png','INVENTED_PRIVATE_KEY'))
        if unsupported:
            db.execute('ALTER TABLE ZWAMEDIAITEM RENAME COLUMN ZMEDIALOCALPATH TO UNKNOWN_PATH')

class DiscoveryTests(unittest.TestCase):
    def test_discovers_changed_paths_and_preserves_both_references(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'chat.sqlite'
            fixture(path)
            before=path.read_bytes()
            self.assertEqual(module().discover_attachments(path), [
                (21,11,7,'Message/Media/renamed-by-test.png'),
                (22,12,7,'Message/Media/absent.png')])
            self.assertEqual(path.read_bytes(),before)

    def test_unsafe_paths_block_instead_of_becoming_missing(self):
        for value in ('../escape','/absolute','Media/../escape','Media//file', 'Media/./file', 'Media\\escape', 'Media/\x00file'):
            with self.subTest(value=value), tempfile.TemporaryDirectory() as d:
                p=Path(d)/'chat.sqlite'; fixture(p,value)
                with self.assertRaises(ValueError): module().discover_attachments(p)

    def test_unsupported_and_broken_links_cannot_report_empty_success(self):
        for mode in ('unsupported','broken'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as d:
                p=Path(d)/'chat.sqlite'; fixture(p,**{mode:True})
                with self.assertRaises(ValueError): module().discover_attachments(p)

    def test_body_key_and_title_reads_are_denied(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'chat.sqlite'; fixture(p)
            db=module().open_chat(p)
            try:
                for sql in ('SELECT ZTEXT FROM ZWAMESSAGE', 'SELECT ZMEDIAKEY FROM ZWAMEDIAITEM', 'SELECT ZTITLE FROM ZWACHATSESSION'):
                    with self.subTest(sql=sql), self.assertRaises(sqlite3.DatabaseError): db.execute(sql).fetchall()
            finally: db.close()

if __name__=='__main__': unittest.main()
