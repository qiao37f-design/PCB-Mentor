"""单独记录合成负例与保存重开的实机读数，不能把网名检查冒充铜连通。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.eda.client import Refusal, load
from src.eda.flow import HOME
from src.inspection.pinmap import compare, inspect
from src.studio.worker import execute


def one(a="BUS", b="BUS", ref="R1"):
    return ({"map": [{"ref": ref, "pins": [{"n": "1", "net": a}]}], "drc": []},
            {"components": [{"ref": ref, "pads": [{"n": "1", "net": b}]}], "unit": "mil",
             "lines": [], "vias": [], "nets": [], "drc": {"issues": [], "groups": []}})


class SyntheticPinChecks(unittest.TestCase):
    def test_missing_pin(self):
        sch, pcb = one()
        pcb["components"] = []
        self.assertEqual(compare(sch, pcb)["unresolved"], 1)

    def test_extra_pad(self):
        sch, pcb = one()
        pcb["components"][0]["pads"].append({"n": "2", "net": "GND"})
        self.assertEqual(compare(sch, pcb)["unresolved"], 1)

    def test_empty_is_not_a_match(self):
        for n, m, expect in [("", "", "empty"), (None, "A", "uncertain"), ("B", "", "uncertain")]:
            r = compare(*one(n, m))
            self.assertEqual(r["matched"], 0)
            self.assertEqual(r["records"][0]["state"], expect)
            self.assertTrue(r["issues"])

    def test_case_sensitive(self):
        r = compare(*one("VCC", "vcc"))
        self.assertEqual((r["matched"], len(r["mismatches"])), (0, 1))

    def test_dots_are_not_key_separators(self):
        sch, pcb = one(ref="A.2")
        sch["map"].append({"ref": "A", "pins": [{"n": "2.1", "net": "OTHER"}]})
        self.assertEqual(compare(sch, pcb)["matched"], 1)
        self.assertEqual(compare(sch, pcb)["unresolved"], 1)

    def test_network_resources_and_units(self):
        sch, pcb = one()
        seg = dict(net="BUS", start=[0, 0], end=[3, 4])
        pcb.update(lines=[seg, seg], vias=[dict(net="BUS")], arcs=[dict(net="BUS")])
        original = deepcopy(pcb)
        data = compare(sch, pcb)
        self.assertEqual(data["by_net"], [dict(net="BUS", pads=1, vias=1, segments=2, mm=0.254)])
        self.assertTrue(data["issues"])
        self.assertEqual(pcb, original)
        pcb["unit"] = "mm"
        with self.assertRaisesRegex(Refusal, "单位"):
            compare(sch, pcb)

    def test_distinct_nets(self):
        mis = compare(*one("NET_A", "NET_B"))["mismatches"][0]
        self.assertEqual((mis["schematic"], mis["pcb"], mis["reason"]), ("NET_A", "NET_B", "网名不同"))

    def test_repeated_ref_and_pad(self):
        for duplicate in ("ref", "pin"):
            sch, pcb = one()
            comp = pcb["components"][0]
            if duplicate == "ref":
                pcb["components"].append(dict(ref="R1", pads=[dict(n="9", net="BUS")]))
            else:
                comp["pads"].append(dict(n="1", net="OTHER"))
            r = compare(sch, pcb)
            self.assertEqual((r["matched"], r["mismatches"]), (0, []))
            self.assertGreater(r["unresolved"], 0)

    def test_invalid_number_standalone_and_partial_coordinates(self):
        sch, pcb = one()
        pcb["components"][0]["pads"][0]["n"] = ""
        pcb.update(standalone=[{}], lines=[dict(net="BUS", start=[float("nan"), 1], end=[2, 3])])
        r = compare(sch, pcb)
        self.assertGreaterEqual(len(r["issues"]), 3)
        self.assertEqual(r["by_net"][0]["segments"], 0)

    def test_project_text_only_appears_escaped(self):
        with TemporaryDirectory() as root:
            file = Path(root) / "pinmap.html"
            sch, pcb = one("<script>bad()</script>", '"><svg onload=bad()>', "U&2")
            inspect(sch, pcb, Path(root))
            html = file.read_text(encoding="utf8")
            self.assertNotIn("<script>bad()", html)
            self.assertNotIn("<svg onload", html)
            self.assertIn("U&amp;2", html)
            self.assertIn("Content-Security-Policy", html)
            self.assertIn("&lt;script&gt;", html)
            with self.assertRaises(FileExistsError):
                inspect(sch, pcb, Path(root))


class SavedPinChecks(unittest.TestCase):
    def test_reopened_schematic_and_board(self):
        for name, matched, empty in [("01/base", 48, 32), ("02/gap", 28, 0),
                                      ("03/F3", 8, 0), ("04/2mA", 6, 0), ("04/4mA", 6, 0)]:
            raw = load(HOME / f"examples/case{name}.json")
            d = compare(raw["sch"], raw["board"])
            self.assertEqual((d["matched"], d["empty"], d["unresolved"], d["mismatches"]),
                             (matched, empty, 0, []), name)
            if name == "01/base":
                self.assertAlmostEqual(sum(v["mm"] for v in d["by_net"]), 203.613167, places=5)

    def test_open_net_with_all_names_matching(self):
        with TemporaryDirectory() as folder, patch("subprocess.run", side_effect=AssertionError), \
                patch("socket.create_connection", side_effect=AssertionError):
            r = execute({"op": "pin-example"}, Path(folder), lambda _: None)
            self.assertEqual(r["verdict"], "warn")
            self.assertEqual([p[1] for p in r["metrics"]], ["8", "0 / 0", "2"])
            self.assertTrue((Path(folder) / "inspect/pinmap.html").is_file())
