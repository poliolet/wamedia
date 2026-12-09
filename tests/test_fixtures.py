from contextlib import closing
import hashlib
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import zlib
import struct

import support
from wamedia_spike.fixtures import build, media_bytes, TRAPS


class FixtureTests(unittest.TestCase):
    def test_build_closes_sqlite_connections(self):
        connections = []
        connect = sqlite3.connect

        def tracked_connect(*args, **kwargs):
            db = connect(*args, **kwargs)
            connections.append(db)
            return db

        with tempfile.TemporaryDirectory() as temp:
            try:
                with patch('wamedia_spike.fixtures.sqlite3.connect', tracked_connect):
                    build(Path(temp)/'fixture')
                self.assertEqual(len(connections), 4)
                for index, db in enumerate(connections):
                    with self.subTest(connection=index):
                        with self.assertRaisesRegex(sqlite3.ProgrammingError, 'closed database'):
                            db.execute('SELECT 1')
            finally:
                for db in connections:
                    db.close()

    def test_deterministic_invented_fixture_set(self):
        with tempfile.TemporaryDirectory() as temp:
            a, b = Path(temp) / 'a', Path(temp) / 'b'
            build(a)
            build(b)
            def digest_tree(root):
                return {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                        for p in root.rglob('*') if p.is_file() and not p.is_symlink()}
            self.assertEqual(digest_tree(a), digest_tree(b))
            files = [p for p in a.rglob('*') if p.is_file()]
            self.assertLessEqual(len(files), 500)
            self.assertLessEqual(sum(p.stat().st_size for p in files), 50 * 1024 * 1024)
            self.assertEqual((a/'source/aa/same.png').read_bytes(), (a/'source/bb/same.png').read_bytes())
            self.assertNotEqual((a/'source/aa/same.png').read_bytes(), (a/'source/cc/same.png').read_bytes())
            self.assertTrue((a/'source/escape').is_symlink())
            db = sqlite3.connect(a/'source/media.sqlite')
            try:
                rows = db.execute('SELECT id, relative_path, kind FROM attachments').fetchall()
                self.assertEqual(len(rows), 12)
                self.assertEqual(sum(row[1] == 'aa/same.png' for row in rows), 2)
                self.assertIn(('occ_04', 'missing.png', 'original'), rows)
                self.assertEqual(db.execute('SELECT caption FROM attachments LIMIT 1').fetchone()[0], TRAPS['caption'])
            finally:
                db.close()
            for name, tables in [('empty.sqlite', ['attachments']), ('unsupported.sqlite', ['unknown_schema'])]:
                with closing(sqlite3.connect(a/name)) as db, db:
                    self.assertEqual([r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")], tables)
                    self.assertEqual(db.execute('SELECT count(*) FROM '+tables[0]).fetchone()[0], 0)
            with self.assertRaises(FileExistsError):
                build(a)
        media = media_bytes()
        png = media['png']
        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
        offset = 8
        while offset < len(png):
            size = struct.unpack('>I', png[offset:offset+4])[0]
            tag_data = png[offset+4:offset+8+size]
            self.assertEqual(zlib.crc32(tag_data), struct.unpack('>I', png[offset+8+size:offset+12+size])[0])
            if tag_data[:4] == b'IDAT':
                self.assertEqual(len(zlib.decompress(tag_data[4:])), 4)
            offset += size+12
        self.assertTrue(media['jpeg'].startswith(b'\xff\xd8'))
        self.assertTrue(media['jpeg'].endswith(b'\xff\xd9'))
        self.assertEqual(media['gif'][:6], b'GIF89a')
        self.assertEqual(media['gif'][-1:], b';')
        self.assertIn(b'SYNTHETIC_COPY_ONLY', media['video'])
