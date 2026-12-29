"""新路径建议不能取得审批权，遇阻时与纯规则搜索独立，历史回放使用原方法。"""
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from src.eda.client import Refusal,load
from src.eda.flow import HOME
from src.geometry.contact import Copper
from src.pcb.indicator_search import minimum_gap
from src.routing.channel_pass import CLEAN_LIMIT, TRY_LIMIT, refine, separator
from src.routing.local_geometry import TOP
from src.routing.local_route import _issue, _length, plan, replay_v6, validate_result
from src.routing.search import Task


class ChannelTests(unittest.TestCase):
    def setUp(self):
        source=load(HOME/"examples/case03/F3.json")
        self.board,self.nets=source["board"],source["spec"]["nets"]
        self.boxes=[[288,-694,338,-688],[322,-733,599,-727]]
        self.enterContext(patch("socket.create_connection",side_effect=AssertionError("禁止联网")))
        self.enterContext(patch("subprocess.run",side_effect=AssertionError("不得启动编辑器")))

    def run_case(self, assisted=True):
        return plan(self.board,self.nets,assist=assisted,obstacles=self.boxes)

    def test_two_gates_exercise_the_model_and_cleanup(self):
        original=deepcopy(self.board)
        p=self.run_case()
        self.assertEqual(p,json.loads(json.dumps(self.run_case())))
        self.assertEqual(original,self.board)
        self.assertEqual(p["nets"],["BUS_B"])
        s=p["summary"]
        self.assertLess(s["added_mm"],self.run_case(False)["summary"]["added_mm"])
        self.assertEqual(s["channel"]["chosen"],1)
        self.assertFalse(s["channel"]["fallback"])
        self.assertGreater(s["channel"]["saved_mm"],0)
        self.assertGreaterEqual(minimum_gap(p["ops"],self.boxes),4.5157)
        self.assertLessEqual(s["channel"]["checks"],TRY_LIMIT)
        self.assertLessEqual(s["channel"]["cleanup_checks"],CLEAN_LIMIT)
        self.assertTrue(all(op["kind"]=="line" and op["width"]==10 for op in p["ops"]))
        self.assertEqual(replay_v6(self.board,self.nets,assist=True,obstacles=self.boxes)["summary"]["added_mm"],3.939032)

    def test_unavailable_channel_gives_complete_budget_to_rule_search(self):
        baseline=self.run_case(False)
        for hints in (((),0), ((((329.7,-670),(329.7,-755)),),1)):
            with patch("src.routing.learned_hints.suggest",return_value=hints):
                candidate=self.run_case()
            self.assertTrue(candidate["summary"]["channel"]["fallback"])
            self.assertEqual(candidate["ops"],baseline["ops"])
            for k in ("budget","expanded","maze_edges","maze_nodes","added_mm"):
                self.assertEqual(candidate["summary"][k],baseline["summary"][k])

    def test_partial_board_trial_does_not_survive_retry(self):
        b=load(HOME/"examples/case04/2mA.json")
        b["board"]["lines"]=[]
        boxes=[[255,-559,260,-316],[298,-335,303,-1],[337,-559,342,-316]]
        old=plan(b["board"],b["spec"]["nets"],obstacles=boxes)
        with patch("src.routing.learned_hints.suggest",return_value=((),0)):
            fresh=plan(b["board"],b["spec"]["nets"],obstacles=boxes,assist=True)
        self.assertTrue(fresh["summary"]["channel"]["fallback"])
        self.assertEqual(fresh["ops"],old["ops"])
        self.assertEqual(b["board"]["lines"],[])

    def test_untrusted_prediction_cannot_change_endpoints_or_budget(self):
        for suggestion in [((((1,1),(2,2)),),1), ((),1), ((),65),
                           ((((329.7,-670),(310.777,-681),(329.7,-755)),),1),
                           ((((329.7,-670),(float("nan"),-681),(329.7,-755)),),1)]:
            with patch("src.routing.learned_hints.suggest",return_value=suggestion):
                with self.assertRaises(Refusal):
                    self.run_case()

    def test_no_request_or_approval_when_a_net_is_physically_blocked(self):
        self.boxes=[[1,-710,599,-708]]
        with patch("src.routing.local_maze.maze") as graph, patch("src.routing.learned_hints.suggest") as model:
            for mode in (True,False):
                with self.assertRaisesRegex(Refusal,"BUS_B.*禁行矩形.*Y="):
                    self.run_case(mode)
            graph.assert_not_called()
            model.assert_not_called()

    def test_claims_and_legacy_cannot_replace_current_route(self):
        p=self.run_case()
        actual=deepcopy(self.board)
        actual["lines"].extend(dict(op,id=f"new{i}",locked=False) for i,op in enumerate(p["ops"]))
        actual["drc"]={"pass":True,"issues":[],"groups":[]}
        self.assertTrue(validate_result(self.board,actual,self.nets,p,obstacles=self.boxes)["ok"])
        for k in ("saved_mm","cleanup_checks","chosen"):
            r=deepcopy(p)
            r["summary"]["channel"][k]+=1
            with self.assertRaises(Refusal):
                validate_result(self.board,actual,self.nets,r,obstacles=self.boxes)
        previous=replay_v6(self.board,self.nets,assist=True,obstacles=self.boxes)
        with self.assertRaises(Refusal):
            validate_result(self.board,actual,self.nets,previous,obstacles=self.boxes)

    def test_cleanup_never_increases_cost_or_touches_object(self):
        block=Copper("B","other",TOP,(40,-10),(60,0),rect=True)
        task=Task((-50,-80,160,80),(),((block,4),),8,4,5)
        start=((0,0),(0,32),(100,32),(100,0))
        stats=dict(cleanup_checks=0,saved_mm=0,removed_bends=0)
        after=refine(task,"N",start,_issue,stats)
        self.assertEqual((after[0],after[-1]),(start[0],start[-1]))
        self.assertLessEqual(len(after),len(start))
        self.assertLessEqual(_length(after),_length(start))
        self.assertIsNone(_issue(task,"N",after))
        self.assertNotEqual(after,(start[0],start[-1]))

    def test_separator_requires_strictly_closed_neck_and_no_copper_bridge(self):
        pads=[Copper(str(i),"N",TOP,(50,y),(50,y),2,pin=f"J.{i}") for i,y in enumerate([15,85])]
        wall=Copper("禁行矩形","",TOP,(1,48),(99,52),rect=True)
        task=Task((0,0,100,100),(),((wall,5),),10,5,5)
        self.assertTrue(separator(task,pads,["N"]))
        # 板内中心线可到 X=10，距矩形正好 10 mil 时仍有可能通过。
        opening=replace(wall,a=(20,48))
        self.assertFalse(separator(replace(task,fixed=((opening,5),)),pads,["N"]))
        bridge=Copper("old","N",TOP,(41,29),(41,63),5)
        self.assertFalse(separator(task,pads+[bridge],["N"]))
        vertical=replace(wall,a=(48,1),b=(52,99))
        rotated=[replace(o,a=o.a[::-1],b=o.b[::-1]) for o in pads]
        self.assertTrue(separator(replace(task,fixed=((vertical,5),)),rotated,["N"]))
