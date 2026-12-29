"""只在 HTTPS 连接对象处替换网络，保留正文编码、回执读取、授权和落盘逻辑。"""
import json
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.agent.gemini import LIMIT
from src.eda.client import Refusal
from src.studio import models, worker


M01 = dict(action="去耦", target="C1", limit_mil=220, nets=["GND", "VDD33"], keep=["J1", "J2", "U1"])
M04 = dict(action="修复复核", target="F3", limit_mil=0, nets=[], keep=[])
KEY = "unit-key-for-contract"
THOUGHT = "模拟思考内容不可留存"
PRIVATE = "工程目录和私有备注不可外发"
MODES = ("openai", "qwen", "glm")


def reply(mode, text):
    if mode == "openai":
        return dict(model="gpt-6.3-astra", status="completed", output=[
            dict(type="reasoning", summary=[dict(type="summary_text", text=THOUGHT)]),
            dict(type="message", status="completed", role="assistant",
                 content=[dict(type="output_text", text=text)])])
    message = dict(role="assistant", content=text, reasoning_content=THOUGHT)
    return dict(model={"qwen": "qwen-plus", "glm": "glm-4.7"}[mode],
                choices=[dict(finish_reason="stop", message=message)])


def args(mode, **extra):
    return dict({"mode": mode, "consent": True, "key": KEY, "project": PRIVATE,
                 "url": "https://invalid.example", "model": PRIVATE, "reply": PRIVATE}, **extra)


class ProviderContract(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("禁止联网")))
        self.conn = self.enterContext(patch.object(models, "HTTPSConnection"))
        self.http = self.conn.return_value
        self.response = self.http.getresponse.return_value
        self.response.status = 200

    def respond(self, doc):
        self.conn.reset_mock()
        self.response.read.return_value = json.dumps(doc, ensure_ascii=False).encode()

    def request_body(self, mode, host, path):
        self.respond(reply(mode, json.dumps(M01)))
        result = models.propose("M01", args(mode))
        self.assertEqual((result["source"], result["proposal"]), (mode, M01))
        self.assertIn(reply(mode, "")["model"], result["label"])
        self.conn.assert_called_once_with(host, timeout=90)
        self.http.request.assert_called_once()
        self.http.close.assert_called_once()
        self.response.read.assert_called_once_with(LIMIT + 1)
        call = self.http.request.call_args
        self.assertEqual(call.args, ("POST", path))
        self.assertEqual(call.kwargs["headers"], {"Content-Type": "application/json",
                                                  "Authorization": "Bearer " + KEY})
        raw = call.kwargs["body"].decode()
        for marker in (KEY, PRIVATE, "invalid.example"):
            self.assertNotIn(marker, raw)
        return json.loads(raw)

    def test_qwen_and_glm_contracts(self):
        for mode, host, path, model, extra in [
            ("qwen", "dashscope.aliyuncs.com", "/compatible-mode/v1/chat/completions",
             "qwen-plus", {"enable_thinking": False}),
            ("glm", "open.bigmodel.cn", "/api/paas/v4/chat/completions",
             "glm-4.7", {"thinking": {"type": "disabled"}}),
        ]:
            with self.subTest(mode=mode):
                body = self.request_body(mode, host, path)
                self.assertEqual(body, {"messages": [{"role": "user", "content": models.instruction("M01")}],
                                        "model": model, "stream": False, "max_tokens": 2048,
                                        "response_format": {"type": "json_object"}, **extra})

    def test_openai_responses_contract(self):
        body = self.request_body("openai", "api.openai.com", "/v1/responses")
        fmt = body.pop("text")["format"]
        self.assertEqual(body, dict(input=models.instruction("M01"), model="gpt-6.3-astra",
                                    tools=[], tool_choice="none", stream=False, store=False,
                                    max_output_tokens=2048, reasoning={"effort": "low"}))
        self.assertEqual(fmt["type"], "json_schema")
        self.assertIs(fmt["strict"], True)
        self.assertEqual(set(fmt["schema"]["required"]), set(M01))
        self.assertEqual(set(fmt["schema"]["properties"]), set(M01))
        self.assertIs(fmt["schema"]["additionalProperties"], False)

    def test_local_checks_precede_transport(self):
        for mode in (*MODES, "unknown"):
            for change in ({"consent": 1}, {"consent": False}, {"key": ""}, {"key": "x\ny"}):
                with self.subTest(mode=mode, change=change), self.assertRaises(Refusal):
                    models.propose("M01", args(mode, **change))
            with patch("src.agent.gemini.question", return_value=PRIVATE), self.assertRaises(Refusal):
                models.propose("M01", args(mode))
        with self.assertRaises(Refusal):
            models.propose("M01", args("unknown"))
        self.conn.assert_not_called()

    def rejected(self, mode, doc):
        self.respond(doc)
        with self.assertRaises(Refusal) as exc:
            models.propose("M01", args(mode))
        self.conn.assert_called_once()
        self.http.request.assert_called_once()
        self.http.close.assert_called_once()
        for marker in (KEY, THOUGHT, PRIVATE):
            self.assertNotIn(marker, str(exc.exception))

    def test_no_new_authority_or_model_substitution(self):
        for mode in MODES:
            for change in (dict(limit_mil=221), dict(keep=[]), dict(command=PRIVATE), dict(nets=[])):
                self.rejected(mode, reply(mode, json.dumps(dict(M01, **change))))
            doc = reply(mode, json.dumps(M01))
            self.rejected(mode, dict(doc, model="other"))
            self.rejected(mode, dict(doc, error={"message": PRIVATE}))
            self.rejected(mode, reply(mode, None))
            self.rejected(mode, reply(mode, json.dumps(M01) + "\n" + PRIVATE))

    def test_openai_refusal_tool_and_partial_answers_stop(self):
        doc = reply("openai", json.dumps(M01))
        message = doc["output"][1]
        self.rejected("openai", dict(doc, status="incomplete"))
        self.rejected("openai", dict(doc, incomplete_details={"reason": "max_output_tokens"}))
        for items in ([], [message, message], [dict(message, status="incomplete")],
                      [dict(message, role="user")], [dict(type="function_call"), message],
                      [dict(message, content=[dict(type="refusal", refusal=PRIVATE)])],
                      [dict(message, content=message["content"] + [dict(type="refusal")])]):
            self.rejected("openai", dict(doc, output=items))

    def test_chat_refusal_tool_and_partial_answers_stop(self):
        for mode in ("qwen", "glm"):
            doc = reply(mode, json.dumps(M01))
            row = doc["choices"][0]
            for choice in ([], [row, row], [dict(row, finish_reason="length")]):
                self.rejected(mode, dict(doc, choices=choice))
            for change in (dict(role="user"), dict(refusal=PRIVATE), dict(tool_calls=[{}])):
                message = dict(row["message"], **change)
                self.rejected(mode, dict(doc, choices=[dict(row, message=message)]))

    def test_transport_error_never_retries_or_follows_redirect(self):
        for mode in MODES:
            for code in (302, 307, 401, 429, 500):
                self.response.status = code
                self.rejected(mode, {"message": KEY})
                self.response.read.assert_not_called()
            self.response.status = 200
            self.rejected(mode, {"message": "x" * LIMIT})
            self.response.read.side_effect = TimeoutError(KEY)
            self.rejected(mode, {})
            self.response.read.side_effect = None

    def test_worker_writes_only_checked_proposal(self):
        for mode in MODES:
            self.respond(reply(mode, json.dumps(M04)))
            progress = []
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                out = Path(folder)
                result = worker.execute(dict(op="case", data=args(mode, case="fault")), out, progress.append)
                self.assertEqual(result["agent"]["proposal"], M04)
                self.assertIn("等待所选模型", progress[0])
                rendered = json.dumps([result, progress], ensure_ascii=False).encode()
                for path in out.rglob("*"):
                    if path.is_file():
                        rendered += path.read_bytes()
                for marker in (KEY, THOUGHT, PRIVATE):
                    self.assertNotIn(marker.encode(), rendered)
                    self.assertNotIn(json.dumps(marker)[1:-1].encode(), rendered)
                self.http.request.assert_called_once()

    def test_worker_error_record_contains_no_server_text(self):
        for mode in MODES:
            self.respond(reply(mode, PRIVATE + KEY))
            req = dict(op="case", data=args(mode, case="fault"))
            with self.subTest(mode=mode), TemporaryDirectory() as folder:
                out = Path(folder) / "task"
                with patch.object(worker.sys, "argv", ["worker", str(out)]), \
                     patch.object(worker.sys, "stdin") as stream, patch.object(worker, "emit") as emit:
                    stream.buffer = BytesIO(json.dumps(req).encode())
                    self.assertEqual(worker.main(), 2)
                error = json.loads((out / "error.json").read_text(encoding="utf8"))
                self.assertEqual(error["kind"], "Refusal")
                self.assertFalse(error["ok"])
                self.assertFalse((out / "result.json").exists())
                for marker in (KEY, THOUGHT, PRIVATE):
                    self.assertNotIn(marker, str(error))
                    self.assertNotIn(marker, str(emit.call_args_list))
                self.http.request.assert_called_once()
