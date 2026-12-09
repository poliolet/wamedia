"""Only invented inputs; never imports either candidate package."""
import base64
import csv
import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
import zipfile


def runner():
    path = Path(__file__).resolve().parents[1] / 'tools/run_minimal_probe.py'
    spec = importlib.util.spec_from_file_location('minimal_runner', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def wheel(path, member, body=b'invented bytes', bad_record=False):
    digest = base64.urlsafe_b64encode(hashlib.sha256(body).digest()).decode().rstrip('=')
    record = 'fake-1.dist-info/RECORD'
    text = io.StringIO()
    csv.writer(text).writerows([[member, 'sha256=' + ('0'*43 if bad_record else digest), str(len(body))], [record, '', '']])
    with zipfile.ZipFile(path, 'w') as z:
        z.writestr(member, body)
        z.writestr(record, text.getvalue())
    return hashlib.sha256(path.read_bytes()).hexdigest()


class MinimalProbeTests(unittest.TestCase):
    def test_changed_wheel_is_rejected_before_unpack(self):
        m = runner()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'fake.whl'
            digest = wheel(p, 'fake/__init__.py')
            p.write_bytes(p.read_bytes()+b'changed')
            with self.assertRaises(ValueError):
                m.unpack_wheel(p, digest, Path(d)/'deps')
            self.assertFalse((Path(d)/'deps').exists())

    def test_record_mismatch_and_unsafe_members_rejected(self):
        m = runner()
        for member, bad in [('fake/__init__.py', True), ('../escape', False), ('evil.pth', False), ('/absolute', False)]:
            with self.subTest(member=member), tempfile.TemporaryDirectory() as d:
                p = Path(d)/'fake.whl'
                digest = wheel(p, member, bad_record=bad)
                with self.assertRaises(ValueError):
                    m.unpack_wheel(p, digest, Path(d)/'deps')
                self.assertFalse((Path(d)/'deps').exists())

    def test_known_bytes_required_not_child_success_claim(self):
        m = runner()
        original = b'invented original'
        with self.assertRaises(ValueError):
            m.verify_output(original, base64.b64encode(b'changed').decode())
        self.assertEqual(m.verify_output(original, base64.b64encode(original).decode()), len(original))

    def test_valid_record_extracts_only_verified_members(self):
        m = runner()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'fake.whl'
            digest = wheel(p, 'fake/__init__.py')
            m.unpack_wheel(p, digest, Path(d)/'deps')
            self.assertEqual((Path(d)/'deps/fake/__init__.py').read_bytes(), b'invented bytes')


if __name__ == '__main__':
    unittest.main()
