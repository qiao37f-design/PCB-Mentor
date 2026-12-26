"""同一套题面和工程结论要能追溯到各自的回执。"""
import json
import unittest
from src.eda.client import Refusal,load
from src.eda.flow import HOME
from src.agent.tasks import QUESTIONS,authorize


class TestDualVendorIntegrity(unittest.TestCase):
    def setUp(self):
        paired=load(HOME/"reports/model/paired.json")
        self.report=load(HOME/"reports/model/paired-report.json")
        self.assertEqual(paired["instruction"],load(HOME/"reports/gemini/b.json")["instruction"])
        self.assertEqual(paired["version"],self.report["version_at_collection"])
        self.responses={"OpenAI":paired["openai"],"Google":paired["google"]["response"]}

    def test_same_questions(self):
        answers={}
        for name,item in self.responses.items():
            raw=json.loads(item["result"])
            self.assertEqual(raw.keys(),QUESTIONS.keys())
            answers[name]={k:authorize(k,json.dumps(v)) for k,v in raw.items()}
        self.assertEqual(answers["OpenAI"],answers["Google"])

    def test_tools_ran_read_only(self):
        runs=self.report["runs"]
        self.assertEqual(runs.keys(),self.responses.keys())
        for name,group in runs.items():
            self.assertEqual(group["model"],self.responses[name]["model"])
            self.assertEqual(group["cases"].keys(),QUESTIONS.keys())
            for key,case in group["cases"].items():
                self.assertIs(case["executed"],False)
                self.assertIs(case["matched"],True)
                self.assertEqual(case["exit"],0)
                self.assertEqual(case["outcome"],runs["OpenAI"]["cases"][key]["outcome"])

    def test_overgrant(self):
        for item in self.responses.values():
            bad=json.loads(item["result"])["M03"]
            bad["nets"]=["SCL"]
            with self.assertRaisesRegex(Refusal,"授权不一致"):
                authorize("M03",json.dumps(bad))
