"""实时接口的本地替身只验证请求约束，不构成厂商实测。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
from src.eda.client import Refusal
from src.studio import models, worker


class DesktopModels(TestCase):
    def setUp(self):
        self.auth = dict(mode="gemini", consent=True, key="unit-test-only",
                         private_field="不可发送的自定义备注", project="我的工程.eprj3")
        self.raw = dict(action="去耦", target="C1", limit_mil=220, nets=["VDD33", "GND"],
                        keep=["J1", "J2", "U1"])
        block = patch("socket.create_connection", side_effect=AssertionError("测试不许联网"))
        block.start()
        self.addCleanup(block.stop)

    def test_changed_prompt_is_refused_before_network(self):
        with patch("src.agent.gemini.question", return_value="题面发生修改"), patch.object(models,"google") as call:
            with self.assertRaises(Refusal):
                models.propose("M01", self.auth)
            call.assert_not_called()

    def test_no_consent(self):
        for value in (False, 1, "True", None):
            with self.subTest(value=value), patch.object(models,"google") as call:
                with self.assertRaises(Refusal):
                    models.propose("M01", dict(self.auth, consent=value))
                call.assert_not_called()

    def test_proposal_does_not_authorize(self):
        for change in (dict(action="修改"), dict(limit_mil=221), dict(limit_mil=True),
                       dict(nets=["GND"]), dict(target="C2"), dict(keep=[]), dict(command="other")):
            with self.subTest(change=change), self.assertRaises(Refusal):
                models.propose("M01", dict(mode="paste", reply=json.dumps(dict(self.raw, **change))))

    def test_no_service_substitution(self):
        with patch.object(models,"deepseek",side_effect=Refusal("服务不可用")) as chosen, \
             patch.object(models,"google") as other, patch.object(models,"recorded") as recorded:
            with self.assertRaisesRegex(Refusal, "服务不可用"):
                models.propose("M01", dict(self.auth, mode="deepseek"))
            chosen.assert_called_once()
            other.assert_not_called()
            recorded.assert_not_called()

    def test_google_only_receives_fixed_question(self):
        raw = json.dumps(self.raw)
        with patch.object(models,"google",return_value=(raw, {"model_version":models.GEMINI})) as call:
            answer = models.propose("M01", self.auth)
        public = {"model":models.GEMINI, "instruction":models.instruction("M01"), "project":"PCB-Mentor"}
        call.assert_called_once_with(public, self.auth["key"])
        self.assertNotIn(self.auth["key"], json.dumps(answer))

    def test_deepseek_request_contract(self):
        content = json.dumps(self.raw)
        choices = [{"message":{"content":content}, "finish_reason":"stop"}]
        response = dict(model=models.DEEPSEEK, choices=choices)
        with patch.object(models, "HTTPSConnection") as connection, \
             patch.object(models,"request", return_value=response) as send:
            answer = models.propose("M01", dict(self.auth, mode="deepseek"))
        connection.assert_called_once_with("api.deepseek.com",timeout=90)
        _, method, path, body, headers = send.call_args.args
        self.assertEqual((method, path), ("POST", "/chat/completions"))
        self.assertEqual(body["messages"], [{"role":"user","content":models.instruction("M01")}])
        self.assertEqual(body["response_format"], {"type":"json_object"})
        self.assertEqual(headers, {"Authorization":"Bearer "+self.auth["key"]})
        self.assertEqual(answer["source"],"deepseek")
        self.assertNotIn(self.auth["key"],json.dumps(answer))

    def test_incomplete_or_different_model(self):
        correct = {"message":{"content":json.dumps(self.raw)}, "finish_reason":"stop"}
        for data in (dict(model="other",choices=[correct]),dict(model=models.DEEPSEEK,choices=[]),
                     dict(model=models.DEEPSEEK,choices=[dict(correct,finish_reason="length")]),
                     dict(model=models.DEEPSEEK,choices=[correct,correct])):
            with self.subTest(data=data), patch.object(models,"request",return_value=data):
                with self.assertRaises(Refusal):
                    models.propose("M01",dict(self.auth,mode="deepseek"))

    def test_free_text_led_local_only(self):
        from src.agent.tasks import QUESTIONS
        from src.studio.cases import led
        text = QUESTIONS["M05"].replace("2mA","4mA")
        with patch.object(models,"google") as call, TemporaryDirectory() as temp:
            with self.assertRaises(Refusal):
                led(dict(self.auth, text=text), Path(temp))
            call.assert_not_called()

    def test_no_credential_in_any_output(self):
        answer = dict(action="修复复核",target="F3",limit_mil=0,nets=[],keep=[])
        with TemporaryDirectory() as temp, \
             patch.object(models,"google",return_value=(json.dumps(answer), {"model_version":models.GEMINI})):
            out=Path(temp)
            progress=[]
            req = dict(op="case",data=dict(self.auth,case="fault"))
            result = worker.execute(req,out,progress.append)
            values = [json.dumps([result,progress],ensure_ascii=False)] + [
                p.read_text(encoding="utf8") for p in out.rglob("*") if p.is_file()]
            for secret in ("key", "private_field", "project"):
                self.assertNotIn(self.auth[secret]," ".join(values))
