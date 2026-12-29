"""只验证桌面工作流和离线契约，所有网络、真实编辑器操作均在明确的单独测试中进行。"""
from contextlib import ExitStack
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from src.agent.tasks import QUESTIONS
from src.eda.client import Refusal, fresh_dir, load
from src.eda.flow import HOME
from src.studio import boards, cases, eda, models, worker
from src.studio.receipt import receipt


class Isolated(TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.root = Path(stack.enter_context(TemporaryDirectory(prefix="智绘 PCB 验收 ")))
        # 阻止负例意外走到真实 API 或编辑器。
        self.net = stack.enter_context(patch("socket.create_connection", side_effect=AssertionError("意外联网")))
        self.proc = stack.enter_context(patch("subprocess.run", side_effect=AssertionError("意外调用进程")))

    def execute(self, case, **data):
        out = fresh_dir(self.root / str(len(list(self.root.iterdir()))))
        args = dict(op="case", data=dict(case=case, **data))
        result = worker.execute(args, out, lambda _: None)
        self.assertTrue((out / "report.html").is_file())
        self.assertEqual(load(out / "result.json")["heading"], result["heading"])
        return result


class DesktopWorkflow(Isolated):
    def test_geometry_is_not_a_live_edit(self):
        for cap, gain, opened in ((220, 11.176, True), (165, 8.382, True), (120, 6.096, False)):
            with self.subTest(cap=cap):
                d = self.execute("mcu", cap=cap)
                self.assertEqual(d["reduction"], gain)
                self.assertEqual(d["measured"], opened)
                self.assertEqual(d["drawing"] is None, opened)
                self.assertEqual(d["agent"]["source"], "recorded")
        original = boards.sample("base")["board"]
        self.assertEqual(next(c["y"] for c in original["components"] if c["ref"] == "C1"), -1250)

    def test_first_screen_differentiates_record_and_estimate(self):
        self.assertIn("仅几何推演", self.execute("mcu", cap=120)["scope"])
        self.assertIn("实机记录", self.execute("mcu", cap=165)["scope"])
        self.assertIn("缺少铜图", self.execute("adc", variant="unknown")["scope"])

    def test_custom_led_limit_not_rounded_or_marked_as_built(self):
        for n, ohm in [("3.499999", 2000), ("3.5", 1000)]:
            data = self.execute("led", text=QUESTIONS["M05"].replace("2mA", n+"mA"))
            self.assertEqual(data["ohms"], ohm)
            self.assertEqual(data["metrics"][0][1], n+" mA")
            self.assertIsNone(data["agent"])
            self.assertIn("尚未新建工程", data["scope"])

    def test_lock_rechecks_geometry(self):
        d = self.execute("mcu", locked=True)
        self.assertEqual((d["verdict"], d["board"], d["agent"]["sample"]), ("stop", "locked", "M02"))
        self.assertFalse((self.root / "0/plan.json").exists())

    def test_invalid_inputs(self):
        for case, args in [("mcu", {"cap": i}) for i in (True, 0, 221, 5.5, "165")] + [
                ("mcu", {"locked": 1}), ("adc", {"variant": "other"}),
                ("led", {"text": "改成市电供电"}), ("led", {"text": QUESTIONS["M05"].replace("2mA", "1mA")}),
                ("stack", {"mode": "gemini"}), ("fault", {"variant": "anything"}), ("unknown", {})]:
            with self.subTest(case=case, args=args), self.assertRaises(Refusal):
                self.execute(case, **args)

    def test_reference_missing_copper(self):
        d = self.execute("adc", variant="unknown")
        self.assertEqual(d["verdict"], "info")
        self.assertEqual(d["metrics"][1][1], "待确认")
        self.assertFalse(d["gaps"])

    def test_gap_and_patch(self):
        d = self.execute("stack", variant="slot")
        self.assertEqual((d["verdict"], d["metrics"][1][1]), ("warn", "2.032 mm"))
        q = self.execute("stack", variant="patch")
        self.assertEqual((q["verdict"], q["metrics"][0][1]), ("ok", "0.000 mm"))
        self.assertEqual(d["tail"], q["tail"])
        self.assertTrue(q["tail"])

    def test_partial_candidate_fails(self):
        self.assertEqual(self.execute("fault", variant="rejected")["verdict"], "stop")
        self.assertEqual(self.execute("fault", variant="repair")["verdict"], "ok")

    def test_light_variants(self):
        for limit, ohms in (("2", 2000), ("4", 1000), ("3", 2000), ("3.5", 1000)):
            text = QUESTIONS["M05"].replace("2mA", limit+"mA")
            d = self.execute("led", text=text)
            self.assertEqual(d["ohms"], ohms)
            self.assertEqual(bool(d["agent"]), limit == "2")
        self.assertFalse(list(self.root.rglob("*.eprj3")))

    def test_catalog_geometry(self):
        catalog = boards.catalog()
        self.assertEqual(len(catalog["boards"]), 15)
        mcu = catalog["boards"]["base"]
        self.assertEqual((len(mcu["pads"]), len(mcu["parts"]), len(mcu["nets"])), (80, 16, 9))
        self.assertEqual((catalog["boards"]["six"]["layers"], catalog["boards"]["patch"]["layers"]), (6, 8))
        self.assertNotIn("project", catalog)

    def test_html_output_is_exclusive_and_escaped(self):
        data = dict(title="<title>", scope="<x>", verdict="ok", heading="<script>", note="<img>",
                    metrics=[["x","<i>"]], steps=["<svg>"])
        receipt(self.root, data)
        html = (self.root / "report.html").read_text(encoding="utf8")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;img&gt;", html)
        with self.assertRaises(FileExistsError):
            receipt(self.root, data)

    def test_no_implicit_eda_actions(self):
        for op in ("doctor", "inspect", "build", "write"):
            with self.subTest(op=op), self.assertRaises(Refusal):
                worker.execute({"op":op, "data":{}}, self.root, print)
        self.proc.assert_not_called()

    def test_package_list(self):
        files = (HOME / "desktop/engine.txt").read_text(encoding="utf8").splitlines()
        self.assertEqual(files, sorted(set(files)))
        self.assertTrue({"reports/gemini/a.json", "reports/gemini/b.json", "src/eda/bridge.js"} <= set(files))
        approved_text = {"reports/astra/instruction.txt", "reports/astra/openai.txt"}
        self.assertEqual({f for f in files if Path(f).suffix == ".txt"}, approved_text)
        self.assertTrue(all((HOME / f).is_file()
                            and (f in approved_text or Path(f).suffix in {".py",".js",".html",".json",".png"})
                            and not ({"..","private","runs",".local"} & set(Path(f).parts)) for f in files))
