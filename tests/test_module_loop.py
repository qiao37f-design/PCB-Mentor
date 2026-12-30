"""离线检查从分区到器件和时钟试走的控制逻辑，不给求解器写工程权限。"""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from src.eda.client import Refusal
from src.inspection.practice_keepout import PADS
from src.learning.clock_rank import FEATURES, VERSION
from src.optimization.module_loop import choose, project
from src.pcb.actions import pins
from tests.test_practice_route import empty, ledger


def example():
    board = empty(4)
    locations = dict(U1=[500,400,0], Y1=[500,750,0], C1=[380,850,0], C2=[620,850,0], R4=[500,950,0])
    for ref,(x,y,rot) in locations.items():
        pads = []
        for label,net in PADS.items():
            if not label.startswith(ref+"."):
                continue
            pads.append(dict(id=label,n=label.split(".")[1],x=x+len(pads)*20,y=y,net=net,layer=1,
                             shape=["RECT",8,8],rot=0,drill=None,locked=False))
        board["components"].append(dict(ref=ref,id=ref,part="TUSB8041" if ref=="U1" else ref,
                                        x=x,y=y,rot=rot,pads=pads,layer=1,locked=False))
    board.update(nets=sorted(set(PADS.values())),padCount=len(PADS))
    variants=[]
    for name,dy in (("a",0),("b",80),("overlap",-350)):
        modules=[dict(name="芯片",origins=[[500,400,0]],area=[-100,-100,100,100],
                      members={"U1":[[0,0,0,0]]}),
                 dict(name="时钟",origins=[[500,750+dy,0]],area=[-200,-90,200,300],
                      members={k:[[x-500,y-750,r,0]] for k,(x,y,r) in locations.items() if k!="U1"})]
        variants.append(dict(name=name,modules=modules))
    plan=dict(variants=variants,frame=[0,0,2000,2000],layers=4,width_mil=6,pitch_mil=3,
              clock_margin_mil=10,neck_mil=4,part_margin_mil=2, outlines={r:[-30,-30,65,30] for r in locations})
    return board, locations, plan


class ClockLoopTest(TestCase):
    def test_fixed_or_occupied_source(self):
        b,pos,plan=example()
        for feature in ("arcs","lines","vias","keepouts","fills","pours","polylines","poured","standalone"):
            with self.assertRaises(Refusal):
                project(dict(b,**{feature:[{}]}),pos,plan["frame"],4)
        b["components"][0]["locked"]=True
        before=deepcopy(b)
        with self.assertRaises(Refusal):
            project(b,dict(pos,U1=[400,350,0]),plan["frame"],4)
        moved=project(b,dict(pos,Y1=[500,720,90]),plan["frame"],4)
        self.assertEqual(b,before)
        self.assertEqual(pins(moved)["Y1.3"]["x"],500)
        self.assertEqual(pins(moved)["Y1.3"]["rot"],90)
        with self.assertRaises(Refusal):
            project(b,pos,[0,0,2000,2100],4)

    def test_model_rejection_and_limits(self):
        b,pos,plan=example()
        base=dict(version=VERSION,features=list(FEATURES),weights=[0]*len(FEATURES))
        for delta in (dict(version="other"),dict(weights=[]),dict(features=[]),
                      dict(weights=[float("nan")]*len(FEATURES))):
            with self.assertRaises(Refusal):
                choose(b,ledger(b),plan,lambda raw: b"", model=dict(base,**delta))
        with self.assertRaises(Refusal):
            choose(b,ledger(b),plan,lambda raw:b"",top=True)

    def test_failed_first_falls_back_after_placement(self):
        b,_,plan=example()
        initial=deepcopy(b)
        model=dict(version=VERSION,features=FEATURES,weights=[0]*len(FEATURES))
        with patch("src.optimization.module_loop._trial",
                   side_effect=[Refusal("无解"),dict(drawn_mm=12.75,segments=4)]) as trial:
            result=choose(b,ledger(b),plan,lambda raw:b"",top=1,model=model)
        self.assertFalse(result["written"])
        self.assertEqual(result["viable"],2)
        self.assertEqual(trial.call_count,2)
        self.assertEqual([r["clear"] for r in result["trials"]],[False,True])
        self.assertEqual(result["rejected"][0]["name"],"overlap")
        self.assertEqual(result["selected"]["name"],"b")
        placement=result["selected"]["placement"]
        self.assertEqual(placement["modules"]["Y1"],"时钟")
        self.assertEqual(placement["positions"]["Y1"],[500,830,0])
        self.assertEqual(initial,b)

    def test_empty_or_corrupt_solver_response(self):
        b,_,plan=example()
        seen=[]
        def wrong(raw):
            seen.append(raw)
            return b"not a valid route"
        r=choose(b,ledger(b),plan,wrong)
        self.assertIsNone(r["selected"])
        self.assertEqual(len(seen),2)
        self.assertTrue(all(not v["clear"] for v in r["trials"]))
        self.assertFalse(any(net.encode() in job for job in seen for net in PADS.values()))
