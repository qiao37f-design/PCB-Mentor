"""旧教学入口、已有工程审批和本机补线报告使用同一流程。"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.eda.client import Refusal, fresh_dir, load, save
from src.eda.flow import HOME
from src.eda.local_route import dry_plan
from src.learning.route_advisor import bands, score, scoring
from src.studio.wiring import DETOUR, publish, rectangles, request
from src.studio.worker import execute


class Wiring(TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("不得打开 EDA")))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("不得联网")))
        self.src = self.tmp / "原副本" / "原副本.eprj3"
        save(self.src, dict(name="原副本"))
        self.exe = self.tmp / "lceda-pro.exe"
        self.exe.touch()
        self.req = dict(op="wire-plan", project=self.src, eda=self.exe, approved=True, data=dict(assist=False))

    def test_f3_uses_existing_paths_and_pins_but_issues_no_approval(self):
        for assist in (False, True):
            for barrier in (False, True):
                out=fresh_dir(self.tmp/f"预演-{assist}-{barrier}")
                req=dict(op="wire-example",data=dict(assist=assist,detour=barrier))
                r=execute(req,out,lambda text: None)
                self.assertEqual((r["wire"],r["wire_verified"],r["wire_nets"]), ("example",False,["BUS_B"]))
                self.assertEqual(r["wire_mm"],2.55922 if barrier else 2.159)
                self.assertEqual(r["wire_tracks"],3 if barrier else 1)
                self.assertEqual(r["wire_obstacles"],[list(DETOUR[0])] if barrier else [])
                self.assertEqual(bool(r["wire_ranked"]),assist and barrier)
                self.assertEqual(r["report_errors"],{})
                self.assertEqual(load(out/"inspect/measurement.json")["initial"]["kind"],"missing")
                self.assertTrue((out/"inspect/pinmap.html").is_file())
                body=(out/"route-plan.html").read_text(encoding="utf8")
                self.assertIn("未连接编辑器",body)
                self.assertNotIn("已保存重开",body)
                self.assertNotIn("<script",body)
                self.assertFalse((out/"proposal.json").exists())

    def test_validate_before_creating_output(self):
        request(self.req,self.tmp/"输出")
        for bad in [dict(self.req,approved=False), dict(self.req,approved=1),
                    dict(self.req,op="wire-example"), dict(self.req,op="wire-apply"),
                    dict(self.req,nets=["OTHER"]), dict(self.req,data=dict(assist=1)),
                    dict(self.req,data=dict(assist=True,ops=[]))]:
            with self.assertRaises(Refusal):
                request(bad,self.tmp/"输出")
        with self.assertRaises(Refusal):
            request(self.req,self.src.parent/"输出")
        self.assertEqual(list(self.src.parent.iterdir()),[self.src])

    def test_boxes(self):
        box=[320,-717,340,-699]
        request(dict(self.req,data=dict(assist=True,obstacles=[box])), self.tmp/"预览")
        for v in ([box]*5, [[320, -717, 320, -699]], [box[:3]], ["bad"], None,
                  [[False,0,1,2]], [[0,0,1.00001,2]], [[0,0,1,float("inf")]], [[0,0,1,float("nan")]]):
            with self.assertRaises(Refusal):
                rectangles(v)

    def test_approval_must_preexist_and_cannot_be_reused(self):
        base=fresh_dir(self.tmp/"审批")
        file=base/"proposal.json"
        save(file,dict(stage="preview",verified=False))
        req=dict(self.req,op="wire-apply",data={},proposal=file,proposal_sha256=sha256(file.read_bytes()).hexdigest())
        request(req,self.tmp/"执行")
        for bad in (dict(req,proposal_sha256="0"*64), dict(req,data={"assist":True})):
            with self.assertRaises(Refusal):
                request(bad,self.tmp/"执行")
        with self.assertRaises(Refusal):
            request(req,base/"执行")
        save(base/"execution-started.json",dict())
        with self.assertRaisesRegex(Refusal,"禁止重发"):
            request(req,self.tmp/"执行")

    def test_boundaries_and_feature_arity(self):
        self.assertEqual(list(bands([2,10,10.5,11,11.01])),[(1,3),(3,5)])
        self.assertFalse(list(bands([2])))
        for v in ([0]*4, [0]*6, [0,0,float("nan"),0,0], [0,0,False,0,0]):
            with self.assertRaises(Refusal):
                score(v)
        model=load(HOME/"src/learning/route_advisor.json")
        self.assertEqual(scoring(model)([0]*5),0)
        with self.assertRaises(Refusal):
            scoring(dict(model,task="other"))

    def test_cannot_mark_preview_as_a_finished_board(self):
        sample=load(HOME/"examples/case03/F3.json")
        sch,board=sample["sch"],sample["board"]
        plan=dry_plan(sch,board)
        with self.assertRaises(Refusal):
            publish(self.tmp,"applied",plan,dict(verified=False),board,sch)
        self.assertFalse((self.tmp/"route-plan.html").exists())

    def test_postcheck_report_degrades_without_granting_a_second_write(self):
        sample=load(HOME/"examples/case03/F3.json")
        sch,board=sample["sch"],sample["board"]
        plan=dry_plan(sch,board)
        after=deepcopy(board)
        after["lines"] += [dict(op,id=f"test-{i}",locked=False) for i,op in enumerate(plan["ops"])]
        after["drc"]={"pass":True,"issues":[],"groups":[]}
        proof=dict(accepted=True,verified=True,stage="reopened",connected=2,total=2,drc=0,
                   proposal_sha256="1"*64,summary=plan["summary"],nets=plan["nets"])
        with patch("src.reporting.wiring.render",side_effect=OSError("模拟报告失败")):
            r=publish(self.tmp,"applied",plan,proof,board,sch,after=after,last_sch=sch,digest="1"*64)
        self.assertTrue(r["wire_verified"])
        self.assertFalse(r["routing"])
        self.assertEqual(r["report_errors"],{"routing":"OSError"})
        self.assertEqual(load(self.tmp/"comparison/revision.json")["geometry"]["直线"],[0,1])
        self.assertEqual(load(self.tmp/"inspect/measurement.json")["initial"]["length_mm"],15.961577)
