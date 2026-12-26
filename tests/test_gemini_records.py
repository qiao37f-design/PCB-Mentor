"""使用真实桥接回执测试合规与拒绝两条路径。"""
from unittest import TestCase
from src.agent.batch import evaluate
from src.eda.flow import HOME
from src.eda.client import Refusal,load


class GeminiEvidence(TestCase):
    def test_two_rounds(self):
        a,b=[evaluate(load(HOME/"reports/gemini"/(n+".json"))) for n in ("a","b")]
        self.assertEqual(set(a["errors"]),{"M03","M05"})
        self.assertTrue(all("授权不一致" in v for v in a["errors"].values()))
        self.assertFalse(b["errors"])
        self.assertEqual(len(b["passed"]),6)

    def test_no_altered_prompt(self):
        r=load(HOME/"reports/gemini/a.json")
        r["instruction"]=r["instruction"].replace("220","221")
        with self.assertRaises(Refusal):
            evaluate(r)

    def test_duplicate_or_missing_key(self):
        for bad in ['{"M01":null,"M01":null}','{}','{','null']:
            r=load(HOME/"reports/gemini/a.json")
            r["response"]["result"]=bad
            with self.assertRaises(Refusal):
                evaluate(r)

    def test_model_disagreement(self):
        r=load(HOME/"reports/gemini/b.json")
        r["response"]["model"]="different"
        with self.assertRaises(Refusal):
            evaluate(r)
