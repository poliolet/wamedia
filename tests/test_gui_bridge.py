"""Message framing and archive selection boundaries for the native app broker."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('gui_bridge',ROOT/'preview/gui_bridge.py')
bridge=importlib.util.module_from_spec(spec);spec.loader.exec_module(bridge)


class GUIBridgeTests(unittest.TestCase):
    def test_chunked_and_coalesced_commands(self):
        frames=bridge.Lines(1024)
        self.assertEqual(frames.feed(b'{"operation":"pl'),[])
        self.assertEqual(frames.feed(b'an"}\n{"operation":"export"}\n'),[dict(operation='plan'),dict(operation='export')])

    def test_invalid_or_unbounded_commands_rejected(self):
        for value in (b'[]\n',b'null\n',b'X'*33,b'{"x":"'+b'X'*33+b'"}\n'):
            with self.assertRaises((ValueError,json.JSONDecodeError)):bridge.Lines(32).feed(value)

    def test_archive_cannot_escape_private_jobs(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder).resolve();jobs=root/'Jobs';jobs.mkdir();good=jobs/'batch-invented';good.mkdir()
            self.assertEqual(bridge.selected_archive(str(good),jobs),good)
            link=jobs/'batch-link';link.symlink_to(root,target_is_directory=True)
            for path in (root,link,jobs/'../Jobs/batch-invented',jobs/'not-a-batch'):
                with self.assertRaises(ValueError):bridge.selected_archive(str(path),jobs)


if __name__=='__main__':unittest.main()
