"""复验启动器只读门槛，任何缺失证据均不得重建为成功。"""
import unittest
import tempfile
from pathlib import Path
from scripts.accept import checked_page


class RequireEvidence(unittest.TestCase):
    def test_absent(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            with self.assertRaises(FileNotFoundError):
                checked_page(root)
            self.assertEqual(list(root.iterdir()),[])

    def test_incomplete(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for invalid in ['null','{}','{"ok":true,"total":6,"passed":6,"external_calls":0}',
                            '{"ok":true,"tests":{"case01":{"passed":false}}}']:
                f=root/"summary.json"
                f.write_text(invalid,encoding="utf8")
                with self.assertRaises(ValueError):
                    checked_page(root)
                self.assertEqual(f.read_text(encoding="utf8"),invalid)
                self.assertFalse((root/"index.html").exists())
