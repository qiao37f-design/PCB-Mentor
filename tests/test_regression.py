"""只在临时目录检查复验入口，不从单测嵌套运行整套验收。"""
import json
from hashlib import sha256
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import regression as reg


class RegressionTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.runs = self.root / "runs"
        self.runs.mkdir()
        self.folder = self.runs / "new"
        self.folder.mkdir()
        self.plan = {item[0]: item for item in reg.PLAN}
        self.source = reg.ROOT
        self.enterContext(patch.object(reg, "ROOT", self.root))
        self.call = self.enterContext(patch.object(reg.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)))

    def test_empty_missing_duplicate_and_failed_results(self):
        self.assertEqual(len(self.plan), len(reg.PLAN))
        self.assertTrue({"rank", "detour", "reopened", "review", "advisor", "wire", "wires", "bench", "channels", "holdout", "demo"} <= self.plan.keys())
        rows = [dict(key=k, title=k, passed=True, exit=0, seconds=1, result="成功", error="") for k in self.plan]
        for subset in ([], rows[:-1], rows[:-1]+[rows[0]], rows[::-1]):
            self.assertFalse(reg.report(self.folder, subset))
        self.assertTrue(reg.report(self.folder, rows))
        for change in ({"passed": 1}, {"exit": 1}, {"exit": False}, {"result": ""}, {"error": "中断"}):
            with self.subTest(change=change), patch.dict(rows[-1], change):
                self.assertFalse(reg.report(self.folder, rows))
        rows[-1].update(passed=False, result="", error="失败示例")
        self.assertFalse(reg.report(self.folder, rows))
        self.assertFalse(reg.read(self.folder / "summary.json")["ok"])
        self.assertIn("失败示例", (self.folder / "README.md").read_text(encoding="utf8"))

    def test_temporary_windows_reader_does_not_rerun_steps(self):
        target = self.folder / "summary.json"
        target.write_text("旧报告", encoding="utf8")
        replace = Path.replace
        attempts = []
        def busy(source, dest):
            attempts.append(source.read_bytes())
            if len(attempts) < 3:
                error = PermissionError("被读取中")
                error.winerror = 5
                raise error
            return replace(source, dest)
        with patch.object(Path, "replace", busy), patch.object(reg, "sleep") as pause:
            reg.publish(target, "新报告")
        self.assertEqual(target.read_bytes(), "新报告\n".encode())
        self.assertEqual(pause.call_count, 2)
        self.assertEqual(len(set(attempts)), 1)
        self.call.assert_not_called()

    def test_permanent_denial_keeps_both_records(self):
        target = self.folder / "summary.json"
        target.write_bytes(b"prior")
        error = PermissionError("持续拒绝")
        error.winerror = 32
        with patch.object(Path, "replace", side_effect=error), patch.object(reg, "sleep") as pause:
            with self.assertRaises(PermissionError):
                reg.publish(target, "new")
        self.assertGreater(pause.call_count, 0)
        self.assertLess(pause.call_count, 10)
        self.assertEqual(target.read_bytes(), b"prior")
        self.assertEqual((self.folder/"summary.json.tmp").read_bytes(), b"new\n")

    def test_replaced_before_exception_is_not_repeated(self):
        target = self.folder / "summary.json"
        rename = Path.replace
        def moved(source, destination):
            rename(source, destination)
            error = PermissionError("回执不明")
            error.winerror = 33
            raise error
        with patch.object(Path, "replace", moved), patch.object(reg, "sleep") as pause:
            reg.publish(target, "done")
        pause.assert_not_called()
        self.assertEqual(target.read_bytes(), b"done\n")

    def test_success_code_without_files(self):
        row = reg.run_step(self.plan["compare"], self.folder)
        self.assertFalse(row["passed"])
        self.assertEqual(row["exit"], 0)
        self.assertIn("report.html", row["error"])

    def test_nonzero_code_overrides_evidence(self):
        self.call.return_value.returncode = 2
        with patch.object(reg, "evidence") as check:
            row = reg.run_step(self.plan["fixed"], self.folder)
            self.assertFalse(row["passed"])
            self.assertEqual(row["exit"], 2)
            check.assert_not_called()

    def test_missing_node(self):
        with patch.object(reg.shutil, "which", return_value=None):
            row = reg.run_step(self.plan["lab"], self.folder)
        self.assertFalse(row["passed"])
        self.assertIn("Node.js", row["error"])
        self.call.assert_not_called()

    def test_timeout_and_old_directory(self):
        self.call.side_effect = subprocess.TimeoutExpired("模拟", 1)
        self.assertIn("超过", reg.run_step(self.plan["pair"], self.folder)["error"])
        self.assertFalse(reg.run_step(self.plan["pair"], self.folder)["passed"])
        self.call.assert_called_once()

    def test_old_and_unrelated_reports(self):
        old = self.runs / "verify-old"
        old.mkdir()
        with patch.object(reg, "checked_page") as check:
            for source in (old, self.root / "verify-other", self.folder):
                with self.assertRaises(ValueError):
                    reg.accepted("本次独立目录 " + str(source), self.folder, {old})
            check.assert_not_called()

    def test_empty_skipped_and_mixed_test_logs(self):
        source = self.runs / "verify-fake"
        source.mkdir()
        with patch.object(reg, "checked_page"):
            for summary in ("Ran 0 tests in 1s\nOK", "Ran 4 tests in 1s\nOK (skipped=1)",
                            "Ran 1 test in 1s\nFAILED\nRan 2 tests in 1s\nOK"):
                (source / "tests.txt").write_text(summary, encoding="utf8")
                with self.assertRaises(ValueError):
                    reg.accepted("本次独立目录 " + str(source), self.folder, set())

    def test_missing_case_external_call_and_execution(self):
        dest = self.folder / "mentor-answers-test"
        dest.mkdir()
        cases = {f"M{i:02}": dict(exit=0, authorized=True, executed=False, matched=True) for i in range(1, 7)}
        data = dict(cases=cases, replay_external_calls=0, matched=6, total=6)

        def check():
            (dest / "audit.json").write_text(json.dumps(data), encoding="utf8")
            return reg.receipts("guided", self.folder)

        self.assertTrue(check())
        for obj, change in ((data, {"replay_external_calls": 1}), (cases["M03"], {"executed": True}),
                            (cases["M03"], {"authorized": False})):
            with patch.dict(obj, change), self.assertRaises(ValueError):
                check()
        cases.pop("M03")
        with self.assertRaises(ValueError):
            check()

    def test_both_sides_required_and_precision_preserved(self):
        (self.folder / "report.html").write_text("<body></body></html>", encoding="utf8")
        data = dict(verdict="stop", narrow=[7, 7], plan=dict(unverified=["D1"], unexpected=["R1 物料"]))
        (self.folder / "revision.json").write_text(json.dumps(data), encoding="utf8")
        row = dict(net="LED_A", over=["width"], status="stop", minimum_mm=.254, limits=dict(width=.25400001))
        with patch.object(reg, "measurement", side_effect=[row, dict(row, limits=dict(width=.254))]) as measure:
            with self.assertRaisesRegex(ValueError, "after"):
                reg.compare(self.folder)
            self.assertEqual([call.args[0].name for call in measure.call_args_list], ["before-paths", "after-paths"])

    def test_lab_file_omission_and_mismatch(self):
        with self.assertRaises(ValueError):
            reg.lab_files(self.folder)
        original = self.root / "training"
        original.mkdir()
        for name in reg.LAB_FILES:
            (original / name).write_bytes(b"abc")
            (self.folder / name).write_bytes(b"abc")
        (self.folder / "rf.csv").write_bytes(b"abd")
        with self.assertRaisesRegex(ValueError, "rf.csv"):
            reg.lab_files(self.folder, original)

    def test_no_new_step_accepts_a_bare_zero_exit(self):
        for key in ("rank", "detour", "reopened", "review", "advisor", "wire", "wires", "bench", "channels", "holdout", "demo"):
            with self.subTest(key=key):
                row = reg.run_step(self.plan[key], self.folder)
                self.assertEqual(row["exit"], 0)
                self.assertFalse(row["passed"])
                self.assertTrue(row["error"])

    def test_retraining_files_and_blind_counts(self):
        out = self.folder / "中文 路径"
        out.mkdir()
        for name in ("route_rank.json", "summary.json", "tasks.json", "case04.json"):
            src = ("src/learning/" if name == "route_rank.json" else "reports/route_learning/") + name
            dst = self.root / src
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(self.source / src, dst)
            (out / name).write_text(dst.read_text(encoding="utf8"), encoding="utf8", newline="\r\n")
        stats = reg.read(out / "summary.json")["heldout"]
        log = "\r\n".join([f"本次训练 {out}", json.dumps(stats), "重训参数、全部任务、留出统计和指示板对照均一致"])
        self.assertIn("盲测 47/48", reg.rank(out, log))
        for bad in (log.replace(str(out), str(self.folder)), log.splitlines()[0], log + "\n重复"):
            with self.assertRaises(ValueError):
                reg.rank(out, bad)
        for name, change in (("route_rank.json", lambda m: m["weights"].__setitem__(2, 0)),
                             ("summary.json", lambda s: s["heldout"]["scores"]["trained"].update(solved=48)),
                             ("case04.json", lambda cases: cases["4mA"].pop("wall")),
                             ("tasks.json", lambda tasks: tasks["blind"].popitem())):
            original = (out / name).read_bytes()
            data = reg.read(out / name)
            change(data)
            (out / name).write_text(json.dumps(data), encoding="utf8")
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                reg.rank(out, log)
            (out / name).write_bytes(original)
        # 即使输出、登记汇总和打印成绩一起被抬高，也要与每道盲测的实际结果相符。
        data = reg.read(out / "summary.json")
        data["heldout"]["scores"]["trained"]["solved"] = 48
        for path in (out / "summary.json", self.root / "reports/route_learning/summary.json"):
            path.write_text(json.dumps(data), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "逐题"):
            reg.rank(out, log.replace(json.dumps(stats), json.dumps(data["heldout"])))

    def test_fixed_obstacle_and_rendered_detour(self):
        from src.pcb.indicator_search import preview
        from src.eda.client import Refusal

        dst = self.root / "examples/case04"
        dst.mkdir(parents=True)
        shutil.copyfile(self.source / "examples/case04/2mA.json", dst / "2mA.json")
        out = self.folder / "result"
        out.mkdir()
        data = preview(out, 2, obstacles=[[278., -345., 320., -305.]])

        def check():
            text = json.dumps(data, ensure_ascii=False)
            (out / "route-plan.json").write_text(text, encoding="utf8")
            return reg.detour(out, f"本次输出 {out}\n{text}")

        self.assertIn("14.843751 → 15.860695", check())
        for change in ({"verified": True}, {"stage": "reopened"}, {"obstacles": []}, {"delta_mm": 0},
                       {"original": dict(data["original"], conflicts=[])}, {"current_ma": 4}):
            with self.subTest(change=change), patch.dict(data, change), self.assertRaises(ValueError):
                check()
        proposal = out / "route-proposal.json"
        initial = proposal.read_bytes()
        edited = reg.read(proposal)
        edited["ops"][0]["end"][0] += 1
        proposal.write_text(json.dumps(edited), encoding="utf8")
        with self.assertRaises(Refusal):
            check()
        proposal.write_bytes(initial)
        (out / "route-plan.html").write_text("<body>过期报告</body></html>", encoding="utf8")
        with self.assertRaisesRegex(ValueError, "页面"):
            check()

    def test_demo_digest_and_embedded_pages(self):
        path = self.root / "双击体验.html"
        raw = (self.source / path.name).read_bytes()

        def receipt(raw):
            path.write_bytes(raw)
            return f"复核一致 {path.name} {len(raw)} {sha256(raw).hexdigest()}\r\n"

        log = receipt(raw)
        self.assertIn("改版图", reg.demo(log))
        for bad in (log + "第二次", log.replace("复核一致", "生成成功"), log.replace(str(len(raw)), "0")):
            with self.assertRaises(ValueError):
                reg.demo(bad)
        with self.assertRaisesRegex(ValueError, "教学报告"):
            reg.demo(receipt(raw.replace(b'view-after', b'view-before')))
        with self.assertRaisesRegex(ValueError, "教学报告"):
            reg.demo(receipt(raw.replace(b'view-detour', b'view-offline')))
        with self.assertRaisesRegex(ValueError, "教学报告"):
            reg.demo(receipt(raw.replace(b'view-boxes', b'view-single')))
        with self.assertRaisesRegex(ValueError, "实机板图"):
            reg.demo(receipt(raw.replace(b'data:image/png;base64,', b'data:image/jpeg;base64,')))
