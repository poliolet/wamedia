import ast
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

import support
from wamedia_spike.reuse import inspect_wheel


class ReuseContractTests(unittest.TestCase):
    def test_verified_artifacts_reveal_direct_reuse_gaps_without_importing(self):
        records = json.loads((support.ROOT/'.tools/wheelhouse-provenance.json').read_text())['artifacts']
        inspections = []
        for record in records:
            path = support.ROOT/'.tools/wheelhouse'/record['filename']
            inspection = inspect_wheel(path, record['sha256'], record['bytes'])
            inspections.append(inspection)
            self.assertEqual(inspection['version'], record['version'])
            self.assertTrue(inspection['licenses'])
            self.assertFalse(record['dependencies_acquired'])
            with self.assertRaisesRegex(ValueError, 'ARTIFACT_MISMATCH'):
                inspect_wheel(path, '0'*64, record['bytes'])
        upstream, comparator = inspections
        self.assertIn('pycryptodome >=3.20.0', upstream['requires_dist'])
        self.assertEqual(set(comparator['requires_dist'][:3]), {'jinja2', 'bleach', 'tqdm'})
        source = upstream['sources']['iphone_backup_decrypt/iphone_backup.py']
        tree = ast.parse(source)
        init = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == '__init__')
        self.assertEqual([a.arg for a in init.args.kwonlyargs], ['backup_directory', 'passphrase'])
        self.assertIn('LIMIT 1;', source)
        self.assertIn('AND domain LIKE ?', source)
        self.assertIn('def __del__', source)
        self.assertIn("open(out_filepath, 'wb')", upstream['sources']['iphone_backup_decrypt/utils.py'])
        exporter = comparator['sources']['Whatsapp_Chat_Exporter/ios_media_handler.py']
        self.assertIn('cleanup=False', exporter)
        self.assertIn('check_same_thread=False', exporter)
        self.assertIn('ZTEXT,', comparator['sources']['Whatsapp_Chat_Exporter/ios_handler.py'])
        self.assertIn('CC BY-SA 3.0', comparator['sources']['Whatsapp_Chat_Exporter/utility.py'])

    def test_untrusted_archive_member_cannot_escape_inspection(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'synthetic.whl'
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('../escape.py', 'SYNTHETIC_ONLY')
            raw = path.read_bytes()
            with self.assertRaisesRegex(ValueError, 'ARTIFACT_PATH'):
                inspect_wheel(path, hashlib.sha256(raw).hexdigest(), len(raw))
