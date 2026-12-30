"""模块优先、旋转包络、局部重试和保护区回读。全部数据为自建矩形。"""
import unittest
from copy import deepcopy

from src.eda.client import Refusal
from src.pcb.practice_layout import arrange, bounds
from src.inspection.practice_keepout import constraints, zone, inspect


def make_fixture():
    parts = [dict(ref=k,locked=False,x=40,y=30,rot=0,pads=[dict(net="A")]) for k in ("U1","C1","R2")]
    board = dict(components=parts)
    extents = {"U1":[-8,-8,8,8],"C1":[-8,-3,8,3],"R2":[-5,-3,5,3]}
    groups = [
        dict(name="控制",origins=[[40,30,0]],area=[-30,-20,35,30],
             members={"U1":[[0,0,0,0]],"C1":[[3,3,90,0],[20,0,90,1]]}),
        dict(name="接口",origins=[[89,30,0]],area=[-13,-10,13,10],members={"R2":[[0,0,0,0]]})]
    return [board,[0,0,100,70],extents,groups]


class ModuleTest(unittest.TestCase):
    def test_coarse_then_shift(self):
        task=make_fixture()
        old=deepcopy(task)
        outcome=arrange(*task)
        self.assertTrue(outcome["complete"])
        self.assertEqual(outcome["positions"]["C1"],[60,30,90])
        self.assertEqual(outcome["conflicts"][0]["conflict"],"U1")
        self.assertEqual(bounds([-8,-3,8,3],(60,30,90)),(57,22,63,38))
        self.assertEqual(task,old)

    def test_retry_module(self):
        t=make_fixture()
        t[3][1]["origins"]=[[46,30,0],[89,30,0]]
        result=arrange(*t)
        self.assertTrue(result["complete"])
        self.assertEqual(len(result["coarse_rejections"]),1)
        self.assertEqual(result["positions"]["R2"],[89,30,0])

    def test_bounded_backtracking(self):
        t=make_fixture()
        t[3][0]["members"]["C1"]=[[20,0,90,0],[-22,0,90,1]]
        t[3][1].update(origins=[[60,30,0]], members={"R2":[[0,0,0,0],[2,0,0,1]]})
        out=arrange(*t)
        self.assertEqual(out["backtracks"],1)
        self.assertEqual(out["positions"]["C1"],[18,30,90])
        with self.assertRaises(Refusal):
            arrange(*t,budget=2)

    def test_locked_empty_or_repeated(self):
        t=make_fixture()
        t[0]["components"][1]["locked"]=True
        self.assertFalse(arrange(*t)["complete"])
        t=make_fixture()
        t[-1][0]["locked"]=True
        self.assertEqual(arrange(*t)["positions"],{})
        for a in ([],[[0,0,45,0]], [[float("nan"),3,0,0]]):
            t=make_fixture()
            t[-1][1]["members"]["R2"]=a
            with self.assertRaises(Refusal):
                arrange(*t)
        t=make_fixture()
        t[-1][1]["members"]["C1"]=[[0,0,0,0]]
        with self.assertRaises(Refusal):
            arrange(*t)

    def test_foreign_component_exclusion(self):
        t=make_fixture()
        out=arrange(*t,blocks=[dict(name="敏感区",box=[50,15,66,45],allow_refs=[])])
        self.assertFalse(out["complete"])
        self.assertEqual(out["positions"],{})
        self.assertIn("敏感区",[x["conflict"] for x in out["coarse_rejections"][0]["conflicts"]])

    def test_outer_connector_body_needs_explicit_allowance(self):
        t=make_fixture()
        t[3][1]["origins"]=[[97,30,0]]
        self.assertFalse(arrange(*t)["complete"])
        self.assertTrue(arrange(*t,overhang={"R2":[0,0,104,70]})["complete"])


class CrystalTest(unittest.TestCase):
    def setUp(self):
        self.locations=dict(U1=[50,40,0],Y1=[50,75,0],C1=[38,85,0],C2=[62,85,0],R4=[50,95,0])
        self.outlines={r:[-4,-4,4,4] for r in self.locations}
        self.input=dict(margin_mil=4,neck_mil=2)

    def test_dynamic_rebuild(self):
        first=zone(self.locations,self.outlines,{"XI":[46,44],"XO":[54,44]},[1,2],**self.input)
        self.locations["Y1"][1]-=4
        second=zone(self.locations,self.outlines,{"XI":[46,44],"XO":[54,44]},[1,2],**self.input)
        self.assertNotEqual(first["boxes"],second["boxes"])
        self.assertEqual(first["allow"],["XI","XO","GND"])
        self.assertEqual(len(constraints(first)),2)
        self.locations["Y1"][1]=40
        with self.assertRaises(Refusal):
            zone(self.locations,self.outlines,{"XI":[46,44],"XO":[54,44]},[1,2],**self.input)

    def make(self):
        from src.inspection.practice_keepout import PADS
        b=dict(schema=1,unit="mil",count=4,components=[],lines=[],vias=[],fills=[],arcs=[],polylines=[],
               pours=[],poured=[],standalone=[],keepouts=[],frames=[dict(source=[0,0,"L",140,0,140,130,0,130,0,0])],
               layers=[dict(id=i) for i in [1,2,15,16]],padCount=len(PADS))
        for ref,(x,y,rotation) in self.locations.items():
            pads=[]
            for label,net in PADS.items():
                if not label.startswith(ref+"."):continue
                pads.append(dict(id=label,n=label.split(".")[1],x=x+len(pads),y=y,net=net,layer=1,
                                 shape=["RECT",1,1],rot=0,drill=None))
            b["components"].append(dict(ref=ref,part="TUSB8041" if ref=="U1" else ref,x=x,y=y,rot=rotation,pads=pads))
        return b

    def test_trace_outside_first_box(self):
        board=self.make()
        board["lines"]=[dict(id="x",net="XO",layer=1,start=[50,41],end=[109,41],width=2),
                        dict(id="o",net="USB",layer=16,start=[95,10],end=[95,60],width=2)]
        result=inspect(board,self.outlines,**self.input)
        self.assertEqual(result["issues"],[])
        self.assertFalse(result["clear"])
        self.assertFalse(result["path_issues"][0]["same_layer"])
        self.assertLess(result["path_issues"][0]["clearance_mil"],0)

    def test_ground_remains_other_layers_and_vias_are_blocked(self):
        b=self.make()
        for k in (1,15,16,2):
            b["lines"]=[dict(net="GND",layer=k,id="a",start=[0,74],end=[80,74],width=2)]
            self.assertTrue(inspect(b,self.outlines,**self.input)["clear"])
            b["lines"][0]["net"]="USB"
            self.assertFalse(inspect(b,self.outlines,**self.input)["clear"])
        b["lines"]=[]
        b["vias"]=[dict(id="v",net="XI",x=45,y=80,hole=3,diameter=7,layer=12,type=0)]
        self.assertEqual(inspect(b,self.outlines,**self.input)["issues"][0]["kind"],"过孔")
        b["vias"][0]["net"]="GND"
        self.assertTrue(inspect(b,self.outlines,**self.input)["clear"])
