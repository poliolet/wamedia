import hashlib
import io
import sqlite3
import unittest

import support
from wamedia_spike.catalog import migrate, record_occurrence


class CatalogTests(unittest.TestCase):
    def test_migration_identity_occurrences_and_verification_are_separate(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        migrate(db)
        migrate(db)
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertEqual(tables, {'schema_migrations', 'runs', 'sources', 'assets',
                                 'occurrences', 'export_plans', 'export_items',
                                 'destinations', 'copy_verifications'})
        self.assertEqual(db.execute('SELECT version FROM schema_migrations').fetchall(), [(1,)])
        for table in tables:
            columns = {r[1] for r in db.execute('PRAGMA table_info('+table+')')}
            self.assertFalse(columns & {'chat_name', 'contact_name', 'phone', 'message_text'})
            if table == 'assets':
                self.assertNotIn('caption', columns)
        data = b'SYNTHETIC_IDENTICAL_ASSET'
        for _ in range(2):
            for occurrence in ('occ_01', 'occ_02', 'occ_03'):
                record_occurrence(db, occurrence, 'source_a', io.BytesIO(data),
                                  caption='SYNTHETIC_CAPTION_TRAP')
        self.assertEqual(db.execute('SELECT count(*) FROM assets').fetchone()[0], 1)
        self.assertEqual(db.execute('SELECT count(*) FROM occurrences').fetchone()[0], 3)
        asset, digest, size, integrity = db.execute('SELECT id, sha256, size_bytes, integrity FROM assets').fetchone()
        self.assertEqual((digest, size, integrity), (hashlib.sha256(data).hexdigest(), len(data), 'hash_verified'))
        self.assertEqual(db.execute('SELECT DISTINCT asset_id, caption FROM occurrences').fetchall(), [(asset, None)])
        record_occurrence(db, 'occ_04', 'source_a', io.BytesIO(b'SYNTHETIC_DISTINCT'))
        record_occurrence(db, 'occ_05', 'source_a', None, outcome='missing')
        self.assertEqual(db.execute('SELECT count(*) FROM assets').fetchone()[0], 2)
        self.assertEqual(db.execute("SELECT asset_id FROM occurrences WHERE id='occ_05'").fetchone(), (None,))
        with self.assertRaises(ValueError):
            record_occurrence(db, 'occ_01', 'source_a', io.BytesIO(b'SYNTHETIC_CHANGED'))
        self.assertEqual(db.execute('SELECT count(*) FROM assets').fetchone()[0], 2)
        for outcome in ('not_a_state', 'hash_verified'):
            with self.assertRaises(ValueError):
                record_occurrence(db, 'occ_06', 'source_a', None, outcome=outcome)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE assets SET integrity='available'")
        db.execute("INSERT INTO destinations VALUES ('destination_a','independence_unknown')")
        db.execute('INSERT INTO copy_verifications VALUES (?,?,?,?,?,?,?,?,?,?)',
                   (asset, 'destination_a', digest, size, None, None, 'not_checked', None, 'synthetic.bin', None))
        self.assertEqual(db.execute('SELECT integrity FROM assets WHERE id=?', (asset,)).fetchone()[0], 'hash_verified')
        self.assertEqual(db.execute('SELECT status FROM copy_verifications').fetchone()[0], 'not_checked')
        self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
