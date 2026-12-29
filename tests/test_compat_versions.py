"""兼容性判据必须能发现撤掉入口、改变默认行为以及工程读数漂移。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.compare_versions import compare, snapshot, verify_samples


class CompareVersionsTest(unittest.TestCase):
    def setUp(self):
        self.original = {"cli": {"commands": ["indicator", "paths"], "strategy": "template"},
                         "reading": {"length": 15.961577, "over": False}}

    def test_additive_command(self):
        changed = {"commands": ["indicator", "indicator-plan", "paths"], "strategy": "template"}
        result = compare(self.original, dict(self.original, cli=changed))
        self.assertEqual(result, {"checked": 2, "added": ["indicator-plan"], "changed": []})

    def test_removed_command_or_new_default(self):
        for patch in ({"commands": ["indicator", "indicator-plan"]}, {"strategy": "learned"}):
            changed = dict(self.original["cli"], **patch)
            self.assertEqual(compare(self.original, dict(self.original, cli=changed))["changed"], ["cli"])

    def test_measurement_or_type_change(self):
        for patch in ({"length": 15.961578}, {"over": 0}):
            changed = dict(self.original["reading"], **patch)
            self.assertEqual(compare(self.original, dict(self.original, reading=changed))["changed"], ["reading"])

    def test_missing_case(self):
        self.assertEqual(compare(self.original, {"cli": self.original["cli"]})["changed"], ["reading"])

    def test_only_json_crlf_is_ignored_and_counted(self):
        with TemporaryDirectory() as folder:
            a, b = (Path(folder)/name for name in ("a", "b"))
            for root in (a, b):
                (root/"examples").mkdir(parents=True)
            one, two = (root/"examples/part.json" for root in (a, b))
            one.write_bytes(b'{"v":1.0}\r\n')
            two.write_bytes(b'{"v":1.0}\n')
            self.assertEqual(verify_samples(a, b), (1, ["examples/part.json"]))
            self.assertEqual(verify_samples(a, a), (1, []))
            for changed in [b'{"v":1}\n', b'{"v": 1.0}\n', b'{"v":1.0}\r', b'{"v":1.1}\n']:
                two.write_bytes(changed)
                with self.assertRaises(ValueError):
                    verify_samples(a, b)
            two.write_bytes(one.read_bytes())
            (a/"examples/board.bin").write_bytes(b"\r\n")
            with self.assertRaises(ValueError):
                verify_samples(a, b)
            (b/"examples/board.bin").write_bytes(b"\n")
            with self.assertRaises(ValueError):
                verify_samples(a, b)

    def test_changed_sample(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "examples" / "board.json"
            path.parent.mkdir()
            path.write_bytes(b"{}")
            before = snapshot(Path(folder))
            path.write_bytes(b"[]")
            self.assertNotEqual(before, snapshot(Path(folder)))
