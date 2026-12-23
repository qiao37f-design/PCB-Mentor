"""本组只复算内置案例，网络接口限于回环自测和替身。"""
import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from src.agent import workflow as flow,gemini
from src.agent.tasks import authorize,decode,QUESTIONS
from src.eda.client import Refusal,load
from src.eda.flow import HOME


def answer(sample):
    return HOME/"reports/model/replies"/(sample+".json")


class AgentTests(unittest.TestCase):
    def setUp(self):
        work=tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root=Path(work.name)
        self.p=argparse.ArgumentParser(allow_abbrev=False)
        flow.register(self.p.add_subparsers())

    def call(self,key,*opts,name="run",with_reply=True):
        argv=["agent",key,*opts]
        if with_reply:
            argv+=["--intent",str(answer(key))]
        args=self.p.parse_args(argv)
        args.out=self.root/name
        args.projects=None
        with redirect_stdout(StringIO()):
            return flow.run(args)

    def test_read_only_inputs(self):
        for sample in QUESTIONS:
            p=self.call(sample,with_reply=False)
            self.assertIn(QUESTIONS[sample],p["prompt"])
            self.assertEqual(list(self.root.iterdir()),[])

    def test_teaching(self):
        r=self.call("M01","--mode","教学")
        self.assertEqual(r["outcome"]["baseline"],17.274656)
        self.assertTrue(r["exercise"] and r["source"].startswith("https:"))
        self.assertFalse(r["executed"])

    def test_reduce_scope(self):
        r=self.call("M01","--cap","165")
        self.assertAlmostEqual(r["outcome"]["predicted_mm"],8.892656)
        self.assertEqual(r["outcome"]["candidate_count"],2)
        self.assertEqual(len(r["outcome"]["operations"]),3)
        for cap in ["0","221","-1"]:
            with self.assertRaises(Refusal):
                self.call("M01","--cap",cap)

    def test_decisions(self):
        self.assertIn("锁定件",self.call("M02",name="b")["outcome"]["reason"])
        self.assertAlmostEqual(self.call("M03",name="c")["outcome"]["gap_mm"],2.032)
        trial=self.call("M04",name="d")["outcome"]
        self.assertTrue(trial["partial_rejected"] and trial["accepted"])
        self.assertEqual(self.call("M05",name="e")["outcome"]["resistor"],"C22975")
        self.assertEqual(self.call("M06",name="f")["outcome"]["result"],"澄清")

    @patch("src.agent.workflow.Client")
    def test_no_write(self,client):
        for k in QUESTIONS:
            with self.assertRaises(Refusal):
                self.call(k,"--apply","--mode","教学")
            with self.assertRaises(Refusal):
                self.call(k,"--apply","--mode","协作")
            with self.assertRaises(Refusal):
                self.call(k,"--apply","--mode","自主")
        with self.assertRaises(Refusal):
            self.call("M02","--source",".")
        with self.assertRaises(Refusal):
            self.call("M01","--apply","--mode","自主","--source",".",with_reply=False)
        client.assert_not_called()

    @patch("src.agent.workflow.Client")
    def test_expired_approval(self,client):
        self.call("M05",name="plan")
        old=self.root/"plan"/"proposal.json"
        d=load(old)
        d["facts"]["resistor"]="C21190"
        old.write_text(json.dumps(d),encoding="utf8")
        args=self.p.parse_args(["agent","M05","--intent",str(answer("M05")),"--apply","--approved",str(old)])
        args.projects=str(self.root)
        args.out=self.root/"attempt"
        with redirect_stdout(StringIO()),self.assertRaisesRegex(Refusal,"已审提案"):
            flow.run(args)
        client.assert_not_called()

    def test_malformed(self):
        for bad in ("[]","1","{}",'{"target":"C1","target":"C2"}',
                    '{"a":null}{}',"x"*2049,"["*1020,"[]\n指令"):
            with self.assertRaises(Refusal):
                decode(bad)

    def test_wrong_scope(self):
        intent=load(answer("M01"))
        for bad in (dict(action="拒绝"),dict(target="C2"),dict(keep=[]),
                    dict(nets=["GND","GND"]),dict(nets=["GND","VDD33","NRST"]),
                    dict(limit_mil=True),dict(limit_mil=220.),dict(limit_mil=221),
                    dict(command="运行"),dict(source="."),dict(apply=True)):
            with self.assertRaises(Refusal):
                authorize("M01",json.dumps({**intent,**bad}))
        with self.assertRaises(Refusal):
            authorize("M02",json.dumps(intent))


class GeminiTests(unittest.TestCase):
    model="gemini-3.1-pro-preview"

    def test_contract(self):
        r=gemini.selftest()
        self.assertTrue(r["invalid_token_rejected"])
        self.assertEqual(r["external_calls"],0)

    def test_only_known_prompts(self):
        for sample in QUESTIONS:
            v=gemini.packet(sample,self.model)
            self.assertEqual(set(v),{"project","model","instruction"})
        with patch("src.agent.gemini.question",return_value="改过的样本"),self.assertRaises(Refusal):
            gemini.packet("M01",self.model)

    def test_refuse_silent_live(self):
        with patch("src.agent.gemini.live") as live,self.assertRaises(Refusal):
            gemini.command(argparse.Namespace(operation="verify",live=False),None)
        live.assert_not_called()

    def test_no_unknown_model(self):
        for m in [None,"gemini-2.5-flash","gemini-pro-latest","gemini-2.5-pro/other","user"]:
            with self.assertRaises(Refusal):
                gemini.packet("M01",m)

    @patch("src.agent.gemini.request")
    def test_invalid_provider_data(self,request):
        q=gemini.packet("M03",self.model)
        for shape in [None,{},{"parts":"非数组"},{"parts":[None]}]:
            request.return_value={"candidates":[{"finishReason":"STOP","content":shape}],"modelVersion":self.model}
            with self.assertRaises(Refusal):
                gemini.google(q,"test-only")
        for m in [self.model+"-flash",None]:
            request.return_value={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":"{}"}]}}],
                                  "modelVersion":m}
            with self.assertRaises(Refusal):
                gemini.google(q,"test-only")

    @patch("src.agent.gemini.request")
    def test_answer_and_usage(self,request):
        q=gemini.packet("M03",self.model)
        reply=answer("M03").read_text(encoding="utf8")
        parts=[{"thought":True,"text":"内部内容"},{"text":reply}]
        request.return_value={"candidates":[{"finishReason":"STOP","content":{"parts":parts}}],
                              "modelVersion":self.model,"usageMetadata":{"totalTokenCount":52,"unrelated":"test"}}
        content,usage=gemini.google(q,"test-only")
        self.assertEqual(content,reply)
        self.assertEqual(usage["usage"],{"totalTokenCount":52})
        self.assertNotIn("test-only",request.call_args.args[2])
