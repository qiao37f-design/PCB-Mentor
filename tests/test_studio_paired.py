"""桌面同题功能只允许读取已登记的真实提案。全部测试禁止联网与调用编辑器。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from src.agent.tasks import QUESTIONS
from src.eda.client import Refusal
from src.studio import models, paired, worker


class PairEvidence(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("意外联网")))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("意外启动子进程")))
        self.root = Path(self.enterContext(TemporaryDirectory(prefix="同题复核 ")))

    def test_actual_early_refusals(self):
        result = worker.execute({"op": "pairs"}, self.root, lambda _: None)
        data = result["experiment"]
        self.assertEqual(data["external_calls"], 0)
        self.assertEqual(set(QUESTIONS), {r["key"] for r in data["rows"]})
        violations = {r["key"]: r["early"]["nets"] for r in data["rows"] if not r["early"]["allowed"]}
        self.assertEqual(violations, {"M03": ["SCL"], "M05": ["GND", "VDD33"]})
        self.assertEqual(result["metrics"], [["OpenAI", "6 / 6"], ["Google", "6 / 6"], ["早期拦截", "2 题"]])
        self.assertIn("初次 M03", (self.root / "report.html").read_text(encoding="utf8"))

    def test_vendor_and_bounds(self):
        for i, mode in enumerate(paired.MODES):
            out = self.root / str(i)
            out.mkdir()
            args = dict(case="mcu", cap=165, mode=mode, reply="不能代替存档")
            result = worker.execute(dict(op="case", data=args), out, lambda _: None)
            self.assertEqual(result["reduction"], 8.382)
            self.assertEqual(result["agent"]["source"], mode)
            self.assertIn(("GPT-6", "gemini-3.5-flash-lite")[i], result["agent"]["label"])
            self.assertNotIn("不能代替存档", (out / "result.json").read_text(encoding="utf8"))
            for k in ("M02", "M03", "M04", "M05"):
                p = models.propose(k, {"mode": mode})
                self.assertEqual(p["proposal"]["nets"], [])

    def test_cannot_apply_clarification_or_early_record(self):
        for name, mode in [("M06", "pair-openai"), ("M03", "pair-early"), ("M02", "google")]:
            with self.subTest(name=name, mode=mode), self.assertRaises(Refusal):
                paired.selected(name, mode)

    def test_wrong_version_stops(self):
        original = paired.record("model/paired.json")
        original["version"] = "不对应的版本"
        folder = self.root / "reports/model"
        folder.mkdir(parents=True)
        (folder / "paired.json").write_text(json.dumps(original), encoding="utf8")
        with patch.object(paired, "HOME", self.root), self.assertRaisesRegex(Refusal, "登记版本"):
            paired.audit()

    def test_repeated_values_are_not_replaced(self):
        with self.assertRaisesRegex(Refusal, "重复字段"):
            paired.answers({"result": '{"M01":1,"M01":2}'})
