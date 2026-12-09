"""Packaging regressions use invented archives; no network or private media."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'macos'))
import portable_runtime as portable
sys.path.insert(0,str(ROOT/'preview'))
import confinement
import launcher


class PortableRuntimeTests(unittest.TestCase):
    def test_tampered_download_and_redirected_input_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);p=root/'archive';p.write_bytes(b'INVENTED')
            spec=dict(filename='archive',sha256=hashlib.sha256(b'INVENTED').hexdigest())
            self.assertEqual(portable.checked_input(root,spec),p)
            p.write_bytes(b'ALTERED')
            with self.assertRaises(ValueError):portable.checked_input(root,spec)
            p.unlink();(root/'elsewhere').write_bytes(b'INVENTED');p.symlink_to(root/'elsewhere')
            with self.assertRaises(ValueError):portable.checked_input(root,spec)

    def test_archive_traversal_rejected(self):
        for name in ('/tmp/escape','python/../../escape','python/../escape','python\\escape'):
            with self.assertRaises(ValueError):portable.safe_member(name)
        self.assertEqual(str(portable.safe_member('python/lib/os.py')),'python/lib/os.py')

    def test_portable_confinement_uses_only_selected_python_root(self):
        with patch.object(sys,'base_prefix','/private/tmp/invented.app/Contents/Resources/python'):
            result=confinement.profile(Path('/private/tmp/source'),Path('/private/tmp/work'),Path('/private/tmp/guard'))
        self.assertIn('/private/tmp/invented.app/Contents/Resources/python',result)
        self.assertNotIn('/opt/homebrew',result.split('(deny file-read*')[0])
        self.assertNotIn('allow network',result)

    def test_bundled_stdlib_tampering_and_redirect_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            resources=Path(d);runtime=resources/'runtime';(runtime/'locks').mkdir(parents=True)
            python=resources/'python';python.mkdir();module=python/'module.py';module.write_bytes(b'INVENTED')
            link=python/'alias';link.symlink_to('module.py')
            lock=dict(files={},python_sha256=hashlib.sha256(Path(sys.executable).resolve().read_bytes()).hexdigest(),
                      python_files={'module.py':hashlib.sha256(b'INVENTED').hexdigest()},python_links={'alias':'module.py'})
            (runtime/'locks/macos-preview-installed.json').write_text(json.dumps(lock))
            with patch.object(launcher,'ROOT',runtime):
                launcher.runtime_check()
                module.write_bytes(b'ALTERED')
                with self.assertRaisesRegex(RuntimeError,'BUNDLED_PYTHON_CHANGED'):launcher.runtime_check()
                module.write_bytes(b'INVENTED');link.unlink();link.symlink_to('/tmp')
                with self.assertRaisesRegex(RuntimeError,'BUNDLED_PYTHON_CHANGED'):launcher.runtime_check()


if __name__=='__main__':unittest.main()
