"""审批与模型边界只用内置教学输入。禁止访问网络或编辑器。"""
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.agent import gemini, workflow
from src.eda.client import Refusal
from src.eda.flow import HOME
from src.studio import astra, models


class CollaborationApproval(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(redirect_stdout(StringIO()))
        self.client = self.enterContext(patch.object(workflow, "Client"))
        self.build = self.enterContext(patch("src.pcb.indicator.full", return_value={}))
        self.args = Namespace(sample="M05", mode="协作", cap=None, source=None,
                              intent=HOME / "reports/model/replies/M05.json",
                              projects=self.root, exe=None, out=self.root / "本次",
                              apply=True, approved=self.root / "上次" / "proposal.json")

    def test_current_output_cannot_approve_itself(self):
        self.args.approved = self.args.out / "proposal.json"
        with self.assertRaises(Refusal):
            workflow.run(self.args)
        self.assertFalse(self.args.out.exists())
        self.client.assert_not_called()

    def test_missing_or_linked_review_stops_before_output(self):
        with self.assertRaises(Refusal):
            workflow.run(self.args)
        self.review()
        # 用替身模拟联接目录，避免要求系统授予创建链接权限。
        original = Path.is_symlink
        with patch.object(Path, "is_symlink", lambda p: p == self.args.approved.parent or original(p)):
            with self.assertRaises(Refusal):
                workflow.run(self.args)
        self.assertFalse(self.args.out.exists())
        self.client.assert_not_called()

    def review(self):
        workflow.run(Namespace(**dict(vars(self.args), apply=False, approved=None,
                                      out=self.args.approved.parent)))

    def test_previous_review_still_accepted(self):
        self.review()
        self.assertTrue(workflow.run(self.args)["executed"])
        self.build.assert_called_once()


class PrimaryProposal(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("禁止联网")))
        self.client = self.enterContext(patch.object(workflow, "Client"))
        self.auth = dict(consent=True, key="test-only")

    def test_bad_primary_stops_before_any_paid_review(self):
        with patch.object(astra, "selected", return_value=("{}", models.OPENAI)), \
             patch.object(models, "google") as google, patch.object(models, "_post") as post:
            for mode in ("gemini", "deepseek", "qwen", "glm"):
                with self.subTest(mode=mode), self.assertRaises(Refusal):
                    models.propose("M01", dict(self.auth, mode=mode))
            google.assert_not_called()
            post.assert_not_called()

    def test_selected_service_and_primary_are_distinct(self):
        raw, _ = astra.selected("M01")
        with patch.object(models, "google", return_value=(raw, {"model_version": models.GEMINI})) as call:
            result = models.propose("M01", dict(self.auth, mode="gemini"))
            call.assert_called_once()
        self.assertEqual(result["proposal"], models.propose("M01", {})["proposal"])
        self.assertEqual((result["source"], result["primary"], result["assistant"]),
                         ("gemini", "astra", "gemini"))
        for word in (models.OPENAI, "历史", "辅助复核一致", "实时调用", models.GEMINI):
            self.assertIn(word, result["label"])
        with patch.object(astra, "selected", side_effect=AssertionError("禁止历史代答")), \
             patch.object(models, "_openai", return_value=(raw, {"model_version": models.OPENAI})):
            live = models.propose("M01", dict(self.auth, mode="openai"))
        self.assertEqual((live["primary"], live["assistant"]), ("openai", None))
        self.assertNotIn("历史", live["label"])

    def test_disagreement_stops_even_if_each_reply_were_allowed(self):
        # 即使以后同一题放宽到多个合法目标，也不能静默替换主提案。
        with patch.object(models, "authorize", side_effect=[{"target": "C1"}, {"target": "C2"}]):
            with self.assertRaisesRegex(Refusal, "辅助答卷"):
                models.propose("M01", dict(mode="paste", reply="{}"))

    def test_clarification_diagnostic_has_no_execution_rights(self):
        for mode in models.LIVE_MODES:
            with self.subTest(mode=mode), self.assertRaises(Refusal):
                models.propose("M06", dict(self.auth, mode=mode))
        raw = (HOME / "reports/model/replies/M06.json").read_text(encoding="utf8")
        args = Namespace(sample="M06", operation="verify", via="google", model=models.GEMINI, live=True)
        with TemporaryDirectory() as folder, patch.object(gemini, "google", return_value=(raw, {})) as call:
            result = gemini.command(args, Path(folder))
            self.assertEqual(result["proposal"]["action"], "澄清")
            call.assert_called_once()
            with self.assertRaises(Refusal):
                workflow.run(Namespace(sample="M06", intent=Path(folder) / "intent.json", cap=None,
                                       source=None, approved=None, mode="自主", apply=True))
        self.client.assert_not_called()
