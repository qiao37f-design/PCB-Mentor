"""旧 M05 教学答卷保留原摘要，历史投影绝不参与新审批。"""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from src.agent.replay import recorded_m05
from src.agent.workflow import digest, run
from src.eda.client import load, Refusal, save
from src.eda.flow import HOME
from src.schematic.indicator import LEGACY_SELECTION


class HistoricalM05(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.src=HOME/"reports/model"
        self.old=next(r["observed"] for r in load(self.src/"run.json")["runs"] if r["name"]=="M05")
        self.args=SimpleNamespace(sample="M05", mode="教学", source=None, cap=None, approved=None, apply=False,
                                  intent=self.src/"replies/M05.json", out=self.base/"当前方案")
        with redirect_stdout(StringIO()):
            self.new=run(self.args)

    def test_only_historical_projection_matches_the_record(self):
        root=self.args.root
        self.assertNotEqual(self.new["review_digest"], self.old["review_digest"])
        self.assertEqual(recorded_m05(root,self.new), self.old)
        self.assertEqual(load(root/"result.json"), self.new)
        self.assertEqual(load(root/"proposal.json")["review_digest"], self.new["review_digest"])
        self.assertNotEqual(load(root/"design.json")["strategy"], LEGACY_SELECTION)

    def test_wrong_context_or_changed_current_hash_rejected(self):
        for patch in (dict(mode="自主"),dict(executed=True),dict(sample="M01"),
                      dict(review_digest=self.old["review_digest"])):
            with self.assertRaises(Refusal):
                recorded_m05(self.args.root,dict(self.new,**patch))

    def test_changed_design_is_not_normalized_away(self):
        root=self.base/"改动"
        spec=load(self.args.root/"design.json")
        spec["frame"][2]+=1
        save(root/"design.json",spec)
        proposal=load(self.args.root/"proposal.json")
        proposal.pop("review_digest")
        proposal["facts"]["spec_digest"]=digest(spec)
        proposal["review_digest"]=digest(proposal)
        save(root/"proposal.json",proposal)
        new=dict(self.new,outcome=proposal["facts"],review_digest=proposal["review_digest"])
        self.assertNotEqual(recorded_m05(root,new),self.old)
