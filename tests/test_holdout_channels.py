"""后测登记、逐题计时、统计与模拟异常。测试不启动模型服务或编辑器。"""
from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import patch

from scripts import holdout_channels as h


class ChannelEvidence(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("禁止联网")))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("禁止启动外部程序")))
        self.protocol = json.loads(h._read("registration.json"))
        self.report = json.loads(h._read("measured.json"))

    def test_recorded_comparison(self):
        result = h.verify()
        self.assertIsNone(result["replay"])
        self.assertEqual(result["questions"], 144)
        for mode in result["modes"].values():
            self.assertEqual(mode["groups"]["封死"]["refused"], 24)
            self.assertEqual(mode["overall"]["solved"], 120)
        delta = result["pairs"]["新规则→新辅助"]
        self.assertEqual((delta["shorter"], delta["longer"], delta["losses"]), (41, 4, []))

    def test_swapped_tasks_or_unstable_records_fail(self):
        for fault in ("identity", "round", "negative", "input", "unstable", "summary"):
            report = deepcopy(self.report)
            row = next(r for r in report["rows"] if r["group"] == "封死")
            cell = row["runs"][1]
            if fault == "identity":
                row["key"] = "other"
            elif fault == "round":
                cell["ns"].pop()
            elif fault == "negative":
                cell["ok"] = True
            elif fault == "input":
                cell["intact"] = False
            elif fault == "unstable":
                cell["stable"] = False
            else:
                report["summary"]["modes"]["新辅助"]["overall"]["bends"] -= 1
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                h.verify_records(self.protocol, report)

    def test_replay_rejects_non_specific_reason(self):
        from src.eda.client import Refusal
        cases = h.verify_records(self.protocol, self.report)
        i = next(i for i, case in enumerate(cases) if case["group"] == "封死")
        with patch("src.routing.local_route.plan", side_effect=Refusal("未找到候选")), \
             self.assertRaisesRegex(ValueError, "隔断证据"):
            h.replay_once([cases[i]], [self.report["rows"][i]])
