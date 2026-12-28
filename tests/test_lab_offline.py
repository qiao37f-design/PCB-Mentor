"""复算教学边界、离线页面、目录保护和按文件回放。"""
from base64 import b64encode
import csv
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from src.eda.client import Refusal
from src.lab.line import port, standing, step
from src.lab.model import read
from src.lab.report import build, render
from src.lab.supply import impedance


class BoundaryChecks(unittest.TestCase):
    def test_ideal_source_open_and_short_arrivals(self):
        # 首发电压只在源端。负载开路在抵达瞬间加倍，短路则始终是零伏。
        for load, expected in [("open", [2, 0, 2]), (0, [0, 0, 0])]:
            m = step(dict(read()["line"], source_ohm=0, load_ohm=load))
            signal = m["arrivals"][1:6:2]
            self.assertEqual([r["ns"] for r in signal], [1, 3, 5])
            self.assertEqual([r["far_v"] for r in signal], expected)
            self.assertEqual(m["converges"], False)
            self.assertIsNone(m["limit_v"])

    def test_standing_nodes(self):
        for load, expected in [(0, [0, 2, 0]), ("open", [2, 0, 2]),
                               (50, [1, 1, 1]), (75, [1.2, .8, 1.2])]:
            data = standing(port(50, load))["samples"]
            self.assertEqual(len(data), 401)
            self.assertEqual([v for x, v in data[:201:100]], expected)
            for (x, y), (_, y2) in zip(data[:201], data[200:], strict=True):
                self.assertAlmostEqual(y, y2, places=12)
                g = port(50, load)["gamma"]
                self.assertAlmostEqual(y*y, 1+g*g+2*g*math.cos(4*math.pi*x), places=12)

    def test_extreme_resistance_is_not_a_short(self):
        data = port(500, .000001)
        self.assertFalse(data["vswr_infinite"])
        self.assertEqual(data["vswr"], 500000000)
        self.assertGreater(data["delivered"], 0)

    def test_analytic_cancellation_with_nonzero_feed(self):
        # 两支路的电抗互为相反数时，可先化为实电阻，再与供电阻抗并联。这个频点未必是峰值。
        config = read()["supply"]
        for branch, nf in [("first", 100), ("second", 10)]:
            config[branch].update(cap_nf=nf, esr_mohm=5, esl_nh=1)
        w = math.sqrt((1/100e-9 + 1/10e-9)/(2e-9))
        f = w/(2*math.pi)
        x = w*1e-9 - 1/(w*100e-9)
        pair = (.005**2+x*x)/.01
        feed = complex(.03, w*5e-9)
        single, both = impedance(config, f)
        self.assertAlmostEqual(f/1e6, 37.3251426666)
        self.assertAlmostEqual(pair, 3.6843181818)
        self.assertAlmostEqual(abs(pair*feed/(pair+feed)), both, places=12)
        self.assertGreater(both, 6*single)


class OfflineChecks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)

    def test_page_self_contained_and_reproducible(self):
        page = render(read())
        self.assertEqual(page, render(read()))
        self.assertNotRegex(page, r"__[A-Z_]+__|<script[^>]+src=|<link\b|<iframe\b|fetch\(")
        scripts = re.findall(r"<script>(.*?)</script>", page, re.S)
        self.assertEqual(len(scripts), 1)
        digest = b64encode(sha256(scripts[0].encode("utf8")).digest()).decode("ascii")
        self.assertIn("script-src 'sha256-"+digest+"'", page)
        self.assertIn("default-src 'none'", page)
        self.assertIn("未读取工程", page)
        self.assertEqual(page.count("data-view="), 3)

    def test_cannot_embed_unsafe_text(self):
        data = read()
        data["line"]["load_ohm"] = "</script><script>123</script>"
        with self.assertRaises(ValueError):
            render(data)

    def test_file_outputs_and_roundtrip(self):
        folder = build(out=self.base / "第一次 练习")
        self.assertEqual({f.name for f in folder.iterdir()},
                         {"index.html", "pcb-lab.json", "results.json", "line.csv",
                          "rf.csv", "supply.csv", "使用说明.txt"})
        result = json.loads((folder / "results.json").read_text(encoding="utf8"))
        self.assertEqual(read(folder / "pcb-lab.json"), result["inputs"])
        for name, rows in [("line", result["line"]["arrivals"]),
                           ("rf", result["rf"]["samples"]), ("supply", result["supply"]["samples"])]:
            with (folder / (name+".csv")).open(encoding="utf-8-sig", newline="") as src:
                header, *table = csv.reader(src)
            self.assertEqual(len(rows), len(table))
            self.assertEqual(len(table[0]), len(header))
            if name == "line":
                self.assertEqual(table[1][1], "负载")
                self.assertEqual(float(table[1][-1]), 1.0)
            else:
                self.assertEqual([[float(x) for x in row] for row in table], rows)
        again = build(folder / "pcb-lab.json", self.base / "复算")
        for f in folder.iterdir():
            self.assertEqual((again / f.name).read_bytes(), f.read_bytes())

    def test_existing_directory_and_project_refused(self):
        (self.base / "keep.txt").write_bytes(b"keep")
        with self.assertRaises(Refusal):
            build(out=self.base)
        self.assertEqual((self.base / "keep.txt").read_bytes(), b"keep")
        (self.base / "example.eprj3").write_bytes(b"")
        with self.assertRaises(Refusal):
            build(out=self.base / "child" / "lab")
        self.assertFalse((self.base / "child").exists())

    def test_mentor_entry_and_independent_files_agree(self):
        src, dst = self.base / "教学参数.json", self.base / "新建目录"
        data = read()
        data["line"].update(load_ohm="open", source_ohm=.000001, delay_ns=.123456)
        src.write_text(json.dumps(data), encoding="utf8")
        cmd = [sys.executable, "-X", "utf8", "mentor.py", "--out", str(dst), "lab", "--input", str(src)]
        run = subprocess.run(cmd, capture_output=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr.decode("utf8"))
        result = json.loads(run.stdout)
        self.assertEqual(Path(result["page"]), dst / "index.html")
        self.assertEqual((dst / "index.html").read_bytes(), render(data).encode("utf8"))
        self.assertIn("理想模型", result["scope"])
        self.assertEqual(json.loads(Path(result["results"]).read_text("utf8"))["inputs"], data)
        again = subprocess.run(cmd, capture_output=True, timeout=30)
        self.assertEqual(again.returncode, 2)
        self.assertEqual((dst / "index.html").read_bytes(), render(data).encode("utf8"))

    def test_cli_with_custom_json_and_error(self):
        src, dst = self.base / "自定输入.json", self.base / "练习"
        data = read()
        data["line"].update(load_ohm="open", source_ohm=0, delay_ns=.123456)
        src.write_text(json.dumps(data), encoding="utf8")
        command = [sys.executable, "-X", "utf8", "-m", "src.lab", "--input", str(src), "--out", str(dst)]
        proc = subprocess.run(command, capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf8"))
        self.assertEqual(read(dst / "pcb-lab.json"), data)
        self.assertIsNone(json.loads((dst / "results.json").read_text(encoding="utf8"))["line"]["limit_v"])
        bad = self.base / "不应生成"
        src.write_text("{}", encoding="utf8")
        proc = subprocess.run(command[:-1]+[str(bad)], capture_output=True, timeout=20)
        self.assertEqual(proc.returncode, 2)
        self.assertNotIn(b"Traceback", proc.stderr)
        self.assertFalse(bad.exists())
