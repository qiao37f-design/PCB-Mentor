"""实机记录离线回放与内存异常测试，不能替代新一轮真实 EDA。"""
import unittest
from unittest.mock import Mock,patch
from contextlib import contextmanager
from src.eda.client import Client,Refusal,load
from src.eda.flow import HOME
from src.inspection.review import audit_board
from src.pcb.actions import policy,move,validate,trim


class Replay(unittest.TestCase):
    def setUp(self):
        self.doc=load(HOME/"examples/connected.json")
        self.board=self.doc["board"]

    def audit(self):
        return audit_board(None,self.doc["spec"],self.doc["sch"],self.board,self.doc["bodies"])

    def test_native_pair(self):
        r=self.audit()
        self.assertTrue(r["ok"])
        self.assertAlmostEqual(r["length_mm"],18.288,6)
        self.doc=load(HOME/"examples/open.json")
        self.board=self.doc["board"]
        r=self.audit()
        self.assertFalse(r["ok"])
        self.assertEqual((r["drc_groups"],r["drc_details"]),(1,6))
        self.assertEqual(sum(i["code"]=="OPEN" for i in r["findings"]),2)
        self.assertTrue(all(v["ok"] for v in r["checks"].values()))

    def test_same_name_open(self):
        self.board["lines"].pop()
        r=self.audit()
        self.assertTrue(r["drc_ok"])  # 故意不变动原快照的原生检查
        self.assertFalse(r["ok"])
        self.assertEqual(r["physical"]["matched"],1)

    def test_undersize(self):
        self.board["lines"][0]["width"]=4
        self.assertIn("WIDTH",{r["code"] for r in self.audit()["findings"]})

    def test_lock(self):
        with self.assertRaisesRegex(Refusal,"锁定件"):
            validate(self.board,[move(self.board,"R3",0,10)],policy(self.board,["R3"],kinds=["move"]))

    def test_foreign_track(self):
        s=self.board["lines"][0]
        with self.assertRaisesRegex(Refusal,"走线锁定或身份"):
            validate(self.board,[trim(s,width=10)],policy(self.board,nets=[s["net"]],kinds=["trim"]))

    def test_no_weakening(self):
        s=self.board["lines"][0]
        with self.assertRaisesRegex(Refusal,"线宽"):
            validate(self.board,[trim(s,width=4)],policy(self.board,nets=[s["net"]],
                                                kinds=["trim"],tracks=[s["id"]]))

    def test_cold_unknown_session_blocks(self):
        c=Mock(events=[])
        c.call.side_effect=[dict(connected=False),dict(connected=True,versionMatch=True)]
        c.active.return_value={"user":{}}
        c.session.side_effect=Refusal("BRIDGE_NOT_READY")
        with self.assertRaisesRegex(Refusal,"未知会话"):
            Client.prepare(c)
        self.assertEqual(c.session.call_count,1)

    def test_cold_clean_recover_once(self):
        c=Mock(events=[])
        c.call.side_effect=[dict(connected=False),dict(connected=True,versionMatch=True)]
        c.active.return_value={}
        @contextmanager
        def opened():
            yield Mock(step=Mock(return_value=dict(offline=True,empty=True)))
        c.session.side_effect=[Refusal("BRIDGE_NOT_READY"),opened()]
        Client.prepare(c)
        self.assertEqual(c.session.call_count,2)
