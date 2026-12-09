import json
from pathlib import Path
import tempfile
import unittest

import support
from wamedia_spike.redaction import shareable


class RedactionTests(unittest.TestCase):
    def test_every_shareable_report_scanned_and_injected_leaks_detected(self):
        from wamedia_spike.redaction import scan_reports
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root/'safe.md').write_text('Code SOURCE_CHANGED; assets 2; Python 3.12.15')
            self.assertEqual(scan_reports(root), {'files_scanned': 1, 'violations': 0})
            for name, trap in enumerate(('/Users/synthetic/a', '/home/synthetic/a',
                                         '+1-202-555-0199', 'SYNTHETIC_CAPTION_TRAP',
                                         'SYNTHETIC_MESSAGE_TRAP', 'SYNTHETIC_SECRET_TRAP',
                                         'SYNTHETIC_DEVICE_ID', 'SYNTHETIC_ROW_TRAP', 'a'*64)):
                (root/f'unsafe_{name}.json').write_text(json.dumps({'unexpected': trap}))
            result = scan_reports(root)
            self.assertEqual(result, {'files_scanned': 10, 'violations': 9})

    def test_structured_allowlist_drops_sensitive_classes_and_poisoned_values(self):
        traps = ['/Users/synthetic/private.png', '/home/synthetic/private.png',
                 '+1-202-555-0199', 'SYNTHETIC_DEVICE_ID', 'SYNTHETIC_CAPTION_TRAP',
                 'SYNTHETIC_MESSAGE_TRAP', 'a' * 64, 'password=SYNTHETIC_SECRET_TRAP',
                 "SELECT * FROM Files; ('SYNTHETIC_ROW_TRAP',)"]
        allowed = {'code': 'SOURCE_CHANGED', 'assets': 2, 'occurrences': 3,
                   'python_version': '3.12.15', 'sqlite_version': '3.53.1'}
        self.assertEqual(shareable(allowed), allowed)
        for trap in traps:
            for key in ('raw', 'code', 'assets', 'python_version', 'message', 'data'):
                with self.subTest(key=key, trap_class=traps.index(trap)):
                    value = shareable({key: trap, 'failed': 1, 'nested': {'raw': trap}})
                    self.assertEqual(value, {'failed': 1})
                    self.assertNotIn(trap, json.dumps(value))
        self.assertEqual(shareable({'assets': True, 'failed': -1, 'bytes': 1.5}), {})
        self.assertEqual(shareable({'python_version': '3.12.15\nSYNTHETIC_SECRET_TRAP'}), {})
