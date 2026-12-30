"""兼容性判据必须能发现撤掉入口、改变默认行为以及工程读数漂移。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.compare_versions import ROOT, compare, compare_usb_upgrade, read, snapshot, verify_samples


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

    def test_allow_only_registered_rules_and_their_exact_count(self):
        rules = read(ROOT / "rules/engineering.json")
        old = dict(self.original, knowledge=dict(rules=rules[:7]), **{"learn-demo":dict(rules=7)})
        new = dict(self.original, knowledge=dict(rules=rules), **{"learn-demo":dict(rules=12)})
        self.assertEqual(compare(old,new)["changed"], ["knowledge","learn-demo"])
        result = compare_usb_upgrade(old,new)
        self.assertEqual(result["raw_changed"], ["knowledge","learn-demo"])
        self.assertEqual(result["changed"], [])
        for idx in (0,-1):
            bad = list(rules)
            bad[idx] = dict(rules[idx], principle="篡改")
            self.assertEqual(compare_usb_upgrade(old,dict(new,knowledge=dict(rules=bad)))["changed"], ["knowledge"])
        for wrong in (13,12.0,False):
            changed = dict(new, **{"learn-demo":dict(rules=wrong)})
            self.assertEqual(compare_usb_upgrade(old,changed)["changed"], ["learn-demo"])
        self.assertEqual(compare_usb_upgrade(old,dict(new, reading={}))["changed"], ["reading"])
        with self.assertRaises(ValueError):
            compare_usb_upgrade(new,new)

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
