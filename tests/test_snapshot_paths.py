"""只用自建样板模拟交接。统计额外读取次数，不能用本次离线结果替代编辑器实测。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.agent.tasks import QUESTIONS
from src.eda.client import Refusal, load, manifest, save
from src.eda.flow import HOME
from src.inspection import project_pair
from src.inspection.pathnet import limits
from src.studio import eda
from src.studio.worker import execute


class SnapshotPaths(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.exe = self.root / "lceda-pro.exe"
        self.exe.touch()
        self.silent = lambda _: None
        prevent = patch("subprocess.run", side_effect=AssertionError("不能调用实机"))
        self.addCleanup(prevent.stop)
        self.system = prevent.start()

    def tearDown(self):
        self.system.assert_not_called()

    def sample(self, key, width=None):
        req = dict(op="revision-example", data=dict(example=key, min_width=width))
        return execute(req, self.root, self.silent)

    def read_side(self, side):
        target = self.root / (side + "-paths")
        self.assertTrue((target / "paths.html").is_file())
        view = load(target / "paths.json")
        return view, load(target / "measurement.json")["initial"]

    def endpoints(self, row):
        return [(p["ref"], p["pin"]) for p in row["endpoints"]]

    def test_precision(self):
        for width in (".00000001", "0.25400001", "999999.99999999"):
            self.assertEqual(limits(width=width)["width"], float(width))
        for arg in (dict(length=".1234567"), dict(width=".123456789"), dict(width="1e-8")):
            with self.assertRaises(Refusal):
                limits(**arg)

    def test_part_threshold(self):
        row = self.sample("part", ".25400001")
        self.assertEqual(row["path_pages"], dict(before=True, after=True))
        self.assertEqual(load(self.root / "revision.json")["narrow"], [7, 7])
        for side, label in (("before", "改前"), ("after", "改后")):
            view, result = self.read_side(side)
            self.assertTrue(view["title"].startswith(label + " · 教学样板"))
            self.assertEqual(view["limits"]["width"], .25400001)
            self.assertEqual(result["limits"], view["limits"])
            self.assertEqual((result["net"], result["minimum_mm"], result["over"]), ("LED_A", .254, ["width"]))
            self.assertEqual(self.endpoints(result), [("R1", "2"), ("D1", "1")])

    def test_equal_width(self):
        self.sample("part", ".25400000")
        self.assertEqual(load(self.root / "revision.json")["narrow"], [0, 0])
        for key in ("before", "after"):
            self.assertEqual(self.read_side(key)[1]["over"], [])

    def check_fault_pair(self, example, expects):
        self.sample(example)
        for side, kind in zip(("before", "after"), expects, strict=True):
            view, result = self.read_side(side)
            self.assertEqual((result["net"], result["kind"]), ("BUS_B", kind))
            self.assertEqual(view["drc"], 2 if kind == "missing" else 0)
            self.assertEqual(self.endpoints(result), [("J1", "2"), ("R3", "2")])
            self.assertIsNone(result["limits"]["width"])

    def test_fault(self):
        self.check_fault_pair("fault", ("missing", "unique"))

    def test_reverse(self):
        self.check_fault_pair("open", ("unique", "missing"))

    def test_move(self):
        self.sample("move")
        for side, expected in (("before", 8.636802), ("after", 3.048802)):
            result = self.read_side(side)[1]
            self.assertEqual((result["net"], result["length_mm"]), ("VDD33", expected))
            self.assertEqual(self.endpoints(result), [("U1", "24"), ("C1", "1")])

    def test_copper(self):
        self.sample("copper")
        for side in ("before", "after"):
            result = self.read_side(side)[1]
            self.assertEqual((result["net"], result["via_count"]), ("VCC", 1))
            self.assertEqual(self.endpoints(result), [("J1", "1"), ("U1", "8")])

    def test_existing_directory_is_not_trusted(self):
        blocked = self.root / "before-paths"
        blocked.mkdir()
        page = blocked / "paths.html"
        page.write_bytes(b"old")
        row = self.sample("fault")
        self.assertEqual(page.read_bytes(), b"old")
        self.assertTrue((self.root / "report.html").is_file())
        self.assertEqual(row["path_pages"], dict(before=False, after=True))
        self.assertIn("before", row["report_errors"])
        self.assertEqual(self.read_side("after")[1]["kind"], "unique")

    def test_pair_reads_exactly_twice(self):
        # 两份索引名字相同。角色必须来自选取顺序，不能从文件名推测。
        indexes = [self.root / label / "same.eprj3" for label in ("B", "A")]
        for index in indexes:
            index.parent.mkdir()
            index.touch()
        def fake_read(cli, index):
            key = ("F3", "repair")[indexes.index(index)]
            sample = load(HOME / "examples/case03" / (key + ".json"))
            verified = manifest(index.parent)
            save(cli.output / "source-hashes.json", dict(before=verified, after=verified))
            save(cli.output / "sch.json", sample["sch"])
            save(cli.output / "pcb.json", sample["board"])
        def client(folder, exe, progress):
            return SimpleNamespace(output=folder, check_closed=self.silent, prepare=lambda: None)
        req = dict(op="revision", approved=True, eda=self.exe, project=indexes[0], candidate=indexes[1])
        with patch("src.studio.revisions.DesktopClient", side_effect=client), \
                patch.object(project_pair, "inspect_copy", side_effect=fake_read) as read:
            row = execute(req, self.root, self.silent)
        self.assertEqual([c.args[1] for c in read.call_args_list], indexes)
        self.assertEqual(row["report_errors"], {})
        self.assertEqual(self.read_side("before")[0]["title"], "改前 · 本次只读快照 · B/same.eprj3")
        self.assertEqual(self.read_side("after")[0]["title"], "改后 · 本次只读快照 · A/same.eprj3")
        self.assertIn("同一网络", "".join(row["steps"]))

    def build(self, current="2", *, missing=False):
        def fake_layout(cli, source):
            fixture = load(HOME / "examples/case04" / (current + "mA.json"))
            save(cli.output / "re-sch.json", fixture["sch"])
            if not missing:
                save(cli.output / "re-pcb.json", fixture["board"])
            return dict(accepted=True, connected=3, drc=0, parts=3, pads=6, layers=2)
        req = dict(op="build", approved=True, eda=self.exe, projects=self.root,
                   data=dict(text=QUESTIONS["M05"].replace("2mA", current+"mA")))
        with patch.object(eda, "DesktopClient", side_effect=lambda p,*_:SimpleNamespace(output=p,prepare=lambda:None)), \
                patch.object(eda, "generate"), patch.object(eda, "layout", side_effect=fake_layout), \
                patch.object(eda, "editable") as handover, patch.object(eda, "inspect_copy") as reread:
            row = execute(req, self.root, self.silent)
        handover.assert_called_once_with(self.root / "board")
        reread.assert_not_called()
        self.assertTrue(row["design"])
        return row

    def check_build(self, current):
        row = self.build(current)
        self.assertTrue(row["paths"] and row["pins"])
        folder = self.root / "inspect"
        data, pins = load(folder / "paths.json"), load(folder / "pinmap.json")
        self.assertIn("生成时重开", data["title"])
        self.assertIn("编辑副本变更后", data["title"])
        self.assertEqual(pins["origin"], data["title"])
        self.assertEqual(pins["matched"], 6)
        self.assertEqual(load(folder / "measurement.json")["initial"]["net"], "LED_A")

    def test_build_2ma(self):
        self.check_build("2")

    def test_build_4ma(self):
        self.check_build("4")

    def test_snapshot_missing_keeps_editable(self):
        row = self.build(missing=True)
        self.assertFalse(row["paths"] or row["pins"])
        self.assertIn("无需重新建板", row["note"])
        self.assertIn("source", row["report_errors"])

    def test_measurement_error_keeps_pins(self):
        with patch("src.studio.pathways.report", side_effect=ValueError("private")):
            row = self.build()
        self.assertTrue(row["pins"] and not row["paths"])
        self.assertEqual(row["report_errors"], {"paths": "ValueError"})
        self.assertNotIn("private", str(row))

    def test_pins_error_keeps_measurement(self):
        with patch("src.inspection.pinmap.inspect", side_effect=OSError):
            row = self.build()
        self.assertTrue(row["paths"] and not row["pins"])
        self.assertIn("pins", row["report_errors"])
