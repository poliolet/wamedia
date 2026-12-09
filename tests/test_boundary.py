from contextlib import closing
import errno
import hashlib
import os
from pathlib import Path
import socket
import sqlite3
import tempfile
import unittest

import support
from wamedia_spike.fixtures import build
from wamedia_spike.boundary import ProbeError, inventory, lookup, probe_copy, snapshot

DOMAIN = 'AppDomain-synthetic.example'


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = build(self.root/'fixture')
        self.output = self.root/'output'
        self.output.mkdir(mode=0o700)

    def assert_code(self, code, action):
        with self.assertRaises(ProbeError) as error:
            action()
        self.assertEqual(error.exception.code, code)
        self.assertEqual(str(error.exception), code)

    def test_success_exact_domain_source_immutable_and_independent_reread(self):
        before = snapshot(self.source)
        self.assertEqual(lookup(self.source, DOMAIN, 'aa/same.png'), 'aa/same.png')
        self.assert_code('MISSING', lambda: lookup(self.source, DOMAIN+'%', 'aa/same.png'))
        result = probe_copy(self.source, DOMAIN, 'aa/same.png', self.output)
        data = (self.output/'synthetic.bin').read_bytes()
        self.assertEqual(result, (hashlib.sha256(data).hexdigest(), len(data)))
        self.assertEqual(snapshot(self.source), before)
        self.assertEqual(sorted(p.name for p in self.output.iterdir()), ['synthetic.bin'])

    def test_path_rejections_overlap_symlink_special_file_and_foreign_collision(self):
        for unsafe in ('../synthetic-outside-source', '/synthetic/absolute', 'aa/../aa/same.png',
                       'aa//same.png', 'aa/same.png\x00', 'escape', ''):
            with self.subTest(case=repr(unsafe)):
                self.assert_code('UNSAFE_PATH', lambda: probe_copy(self.source, DOMAIN, unsafe, self.output))
        for destination in (self.source, self.source/'aa', self.source.parent):
            self.assert_code('SOURCE_OUTPUT_OVERLAP', lambda: probe_copy(self.source, DOMAIN, 'aa/same.png', destination))
        (self.output/'synthetic.bin').write_bytes(b'SYNTHETIC_FOREIGN_FILE')
        self.assert_code('DESTINATION_EXISTS', lambda: probe_copy(self.source, DOMAIN, 'aa/same.png', self.output))
        self.assertEqual((self.output/'synthetic.bin').read_bytes(), b'SYNTHETIC_FOREIGN_FILE')
        with closing(sqlite3.connect(self.source/'Manifest.db')) as db, db:
            db.execute('INSERT INTO Files VALUES (?,?,?)', ('pipe', DOMAIN, 'pipe'))
        os.mkfifo(self.source/'pipe')
        self.assert_code('UNSAFE_PATH', lambda: probe_copy(self.source, DOMAIN, 'pipe', self.root/'new-output'))

    def test_ambiguity_missing_reference_and_cleanup(self):
        self.assert_code('MISSING', lambda: probe_copy(self.source, DOMAIN, 'missing.png', self.output))
        with closing(sqlite3.connect(self.source/'Manifest.db')) as db, db:
            db.execute('INSERT INTO Files VALUES (?,?,?)', ('bb/same.png', DOMAIN, 'aa/same.png'))
        self.assert_code('AMBIGUOUS_REFERENCE', lambda: probe_copy(self.source, DOMAIN, 'aa/same.png', self.output))
        self.assertEqual(list(self.output.iterdir()), [])

    def test_mutation_mismatch_error_and_cancellation_cleanup(self):
        def mutate(_):
            (self.source/'aa/same.png').write_bytes(b'SYNTHETIC_MUTATED')
        self.assert_code('SOURCE_CHANGED', lambda: probe_copy(self.source, DOMAIN, 'aa/same.png', self.output, after_read=mutate))
        self.assertEqual(list(self.output.iterdir()), [])
        def corrupt(path):
            path.write_bytes(b'SYNTHETIC_CORRUPTED')
        self.assert_code('DESTINATION_MISMATCH', lambda: probe_copy(self.source, DOMAIN, 'bb/same.png', self.output, after_write=corrupt))
        self.assertEqual(list(self.output.iterdir()), [])
        def cancel(_):
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            probe_copy(self.source, DOMAIN, 'bb/same.png', self.output, after_write=cancel)
        self.assertEqual(list(self.output.iterdir()), [])
        def fail(_):
            raise OSError('SYNTHETIC_BACKEND_ERROR')
        self.assert_code('READ_ERROR', lambda: probe_copy(self.source, DOMAIN, 'bb/same.png', self.output, after_write=fail))
        self.assertEqual(list(self.output.iterdir()), [])

    def test_inventory_allowlisted_columns_supported_empty_and_unsupported(self):
        observed = []
        before = snapshot(self.source)
        rows = inventory(self.source/'media.sqlite', self.source, observed)
        self.assertEqual(len(rows), 12)
        states = dict(rows)
        self.assertEqual(states['occ_04'], 'missing')
        self.assertEqual(states['occ_05'], 'thumbnail_only')
        self.assertEqual(states['occ_07'], 'available')
        self.assertEqual(states['occ_08'], 'unsupported_media')
        self.assertEqual(states['occ_09'], 'unsafe_path')
        self.assertEqual(states['occ_10'], 'unsafe_path')
        self.assertEqual(states['occ_12'], 'unsupported_media')  # copy-only video is not decoded media
        self.assertFalse(set(observed) & {'caption', 'message_text', 'phone'})
        self.assertEqual(inventory(self.source.parent/'empty.sqlite', self.source), [])
        self.assert_code('UNSUPPORTED_SCHEMA', lambda: inventory(self.source.parent/'unsupported.sqlite', self.source))
        self.assertEqual(snapshot(self.source), before)

    def test_readonly_source_os_and_sqlite_no_write_attempt(self):
        # Observed OS boundary on an invented file, never on real source data.
        target = self.source/'aa/same.png'
        target.chmod(0o400)
        self.addCleanup(target.chmod, 0o600)
        with self.assertRaises(PermissionError):
            with target.open('wb'):
                pass
        attempts = []
        import sys
        active = [True]
        def audit(event, args):
            if not active[0] or event != 'open' or not isinstance(args[0], (str, bytes)):
                return
            path = Path(os.fsdecode(args[0])).absolute()
            if path.is_relative_to(self.source):
                flags = args[2] or 0
                if flags & (os.O_WRONLY | os.O_RDWR | os.O_TRUNC | os.O_CREAT):
                    attempts.append('source_write')
                    raise PermissionError('SYNTHETIC_SOURCE_GUARD')
        sys.addaudithook(audit)
        try:
            probe_copy(self.source, DOMAIN, 'aa/same.png', self.output)
        finally:
            active[0] = False
        self.assertEqual(attempts, [])
        with closing(sqlite3.connect((self.source/'media.sqlite').as_uri()+'?mode=ro', uri=True)) as db, db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute('CREATE TABLE forbidden_write (x)')

    def test_network_denied_by_actual_sandbox(self):
        with self.assertRaises(OSError) as error:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as connection:
                connection.settimeout(0.25)
                connection.connect(('192.0.2.1', 9))
        self.assertIn(error.exception.errno, (errno.EPERM, errno.EACCES, errno.ENETUNREACH))
