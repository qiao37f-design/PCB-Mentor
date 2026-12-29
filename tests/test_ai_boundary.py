"""审批与模型边界只用内置教学输入。禁止访问网络或编辑器。"""
from argparse import Namespace
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.agent import workflow
from src.eda.client import Refusal
from src.eda.flow import HOME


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
