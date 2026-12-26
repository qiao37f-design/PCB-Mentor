import unittest
import tempfile
import pathlib
import json
import html
from contextlib import redirect_stdout
import io
from src.inspection.suite import collect
from src.reporting.dashboard import render

class TestPCBMentorCoreRobustness(unittest.TestCase):

    def setUp(self):
        self.enterContext(redirect_stdout(io.StringIO()))
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp_dir.name)

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_01_faults_do_not_mask_each_other(self):
        """多项检测中部分失败时，所有失败必须被完整收录。"""
        def pass_func(d):
            return {"status": "good"}

        def fail_func_1(d):
            raise ValueError("Error in Case 1")

        def fail_func_2(d):
            return {"ok": False, "accepted": False, "reason": "Error in Case 2"}

        suite = [
            ("case01", "正常项", pass_func),
            ("case02", "异常项一", fail_func_1),
            ("case03", "异常项二", fail_func_2),
        ]

        result = collect(self.root, suite=suite)

        self.assertFalse(result["ok"])
        self.assertEqual(result["passed"], 1)
        self.assertEqual(result["total"], 3)

        tests = result["tests"]
        self.assertTrue(tests["case01"]["passed"])
        self.assertFalse(tests["case02"]["passed"])
        self.assertIn("Error in Case 1", tests["case02"]["error"])
        self.assertFalse(tests["case03"]["passed"])
        self.assertIn("Error in Case 2", tests["case03"]["error"])

    def test_02_no_false_positives(self):
        """返回空字典、ok=False 或 accepted=False 均必须判定为失败。"""
        def empty_dict_func(d):
            return {}

        def explicit_false_func(d):
            return {"ok": False, "accepted": True}

        suite = [
            ("case01", "空返回", empty_dict_func),
            ("case02", "显式否定", explicit_false_func),
        ]

        result = collect(self.root, suite=suite)

        self.assertFalse(result["ok"])
        self.assertEqual(result["passed"], 0)
        self.assertFalse(result["tests"]["case01"]["passed"])
        self.assertFalse(result["tests"]["case02"]["passed"])

    def test_03_failure_report_inspectable(self):
        """当任务失败时，summary.json 必须完整落地且包含详细错误现场。"""
        def crash_func(d):
            raise RuntimeError("Critical EDA failure details")

        suite = [("case01", "崩溃项", crash_func)]

        collect(self.root, suite=suite)

        summary_path = self.root / "summary.json"
        self.assertTrue(summary_path.is_file())

        with open(summary_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        self.assertFalse(data["ok"])
        self.assertIn("Critical EDA failure details", data["tests"]["case01"]["error"])

    def test_04_safe_escaping_in_dashboard(self):
        """当检测标题或错误信息包含 HTML/JS 注入载荷时，HTML 报告必须进行安全转义防止注入。"""
        malicious_title = '<script>alert("XSS")</script>PCB检查'
        malicious_error = '"><img src=x onerror=alert(1)>'

        def fail(directory):
            raise ValueError(malicious_error)

        data=collect(self.root,[("case01",malicious_title,fail)])
        render(self.root,data)

        index_html = self.root / "index.html"
        self.assertTrue(index_html.is_file())

        content = index_html.read_text(encoding="utf-8")

        self.assertNotIn(malicious_title, content)
        self.assertNotIn(malicious_error, content)

        self.assertIn(html.escape(malicious_title), content)
        self.assertIn(html.escape(malicious_error), content)

    def test_05_existing_output_protection(self):
        # 即使测试目录复用有误，也不能替换旧证据。
        path=self.root/"summary.json"
        path.write_text("历史报告",encoding="utf8")
        with self.assertRaises(FileExistsError):
            collect(self.root,[("case01","常规",lambda _:{"ok":True})])
        self.assertEqual(path.read_text(encoding="utf8"),"历史报告")
        self.assertFalse((self.root/"case01").exists())
        previous=self.root/"index.html"
        previous.write_text("旧页面",encoding="utf8")
        with self.assertRaises(FileExistsError):
            render(self.root,{"ok":False})
        self.assertEqual(previous.read_text(encoding="utf8"),"旧页面")

    def test_06_keyboard_interrupt_propagation(self):
        """KeyboardInterrupt 必须能够正确向上抛出，不被内部异常捕获机制吞没。"""
        def interrupt_func(d):
            raise KeyboardInterrupt()

        suite = [("case01", "中断项", interrupt_func)]

        with self.assertRaises(KeyboardInterrupt):
            collect(self.root, suite=suite)

if __name__ == "__main__":
    unittest.main()
