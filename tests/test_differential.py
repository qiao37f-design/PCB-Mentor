"""独立微型双线测试。角点净距小于水平节距的情况必须能复现。"""
from copy import deepcopy
from math import sqrt
from unittest import TestCase

from src.eda.client import Refusal
from src.geometry.contact import Copper, connectivity
from src.inspection.differential import inspect, limits, match_drc
from src.routing.practice_shift import propose
from tests.test_practice_route import empty, ledger, part


def config():
    def table(low, high):
        return dict(status=1, data={"1":dict(minValue=low, maxValue=high, defaultValue=low)})
    form = dict(toleranceUnit="mm", differentailPairLenTolerMax=.254,
                strokeWidthTables=table(.127,2.54), diffPairSpacingTables=table(.1524,None))
    row = dict(unit="mm", editName="differentialPair", isSetDefault=True, form=form)
    return {"Physics":{"Differential Pair":{"differentialPair":row}}}


def pair_board():
    b = empty(4)
    b["pairs"] = [dict(name="USB",positiveNet="P",negativeNet="M")]
    for i,n in enumerate(("P","M")):
        x = 300+i*15
        pts = [[x,300],[x,400],[x+300,700],[x+300,800]]
        for key,pt in zip(("A","B"),(pts[0],pts[-1])):
            part(b,n+key,[(n,*pt,8,10,0)])
        for j,(a,z) in enumerate(zip(pts,pts[1:])):
            b["lines"].append(dict(net=n,id=f"{n}{j}",start=a,end=z,width=6,layer=1,locked=False))
    name = "Differential Pair Error"
    b["drc"] = {"pass":False,"groups":[dict(name=name,count=3)],"issues":[
        dict(group=name,kind=name,rule="differentialPair",name="Track to Track",objects=[p,m],
             details=dict(obj1=p,obj2=m,obj1Type="Track",obj2Type="Track"))
        for p,m in (("P1","M0"),("P1","M1"),("P2","M1"))]}
    return b


class DifferentialTests(TestCase):
    def test_mm_and_edge(self):
        rules = config()
        self.assertEqual(limits(rules),dict(gap=6, low=5, high=100, skew=10))
        board = pair_board()
        info = inspect(board,rules)
        self.assertTrue(info["native"])
        self.assertEqual(info["issues"],3)
        self.assertEqual(info["affected"],1)
        for problem in info["pairs"][0]["hits"]:
            self.assertAlmostEqual(problem["gap_mil"],15/sqrt(2)-6)
        match_drc(board,info)
        board["lines"][4]["layer"] = 2
        self.assertEqual(inspect(board,rules)["issues"],1)

    def test_explicit_preflight_is_not_registration(self):
        board = pair_board()
        table = board.pop("pairs")
        with self.assertRaises(Refusal):
            inspect(board,config())
        info = inspect(board,config(),declared=table)
        self.assertEqual(info["issues"],3)
        self.assertFalse(info["native"])
        with self.assertRaises(Refusal):
            match_drc(board,info)

    def test_refuse_incomplete_rules_and_unknown_copper(self):
        for edit in (lambda r:r.update(unit="mil"), lambda r:r.update(isSetDefault=False),
                     lambda r:r["form"].pop("toleranceUnit"),
                     lambda r:r["form"]["diffPairSpacingTables"].update(status=0),
                     lambda r:r["form"]["strokeWidthTables"]["data"].update({"2":{}}),
                     lambda r:r["form"].update(differentailPairLenTolerMax=float("nan"))):
            rules=config()
            edit(rules["Physics"]["Differential Pair"]["differentialPair"])
            with self.assertRaises(Refusal):
                limits(rules)
        for mutate in (lambda b:b["pairs"].append(dict(name="other",positiveNet="M",negativeNet="P")),
                       lambda b:b["arcs"].append(dict(net="M")),
                       lambda b:b["lines"][1].update(start=[float("nan"),10]),
                       lambda b:b["lines"][1].update(width=4.9),
                       lambda b:b["lines"][1].update(id="P0")):
            board=pair_board()
            mutate(board)
            with self.assertRaises(Refusal):
                inspect(board,config())

    def test_only_three_trims_and_source_unchanged(self):
        board=pair_board()
        original=deepcopy(board)
        plan=propose(board,ledger(board),config(),zones=[],skew_mil=5,radius=2)
        self.assertEqual(board,original)
        self.assertFalse(plan["written"])
        self.assertEqual(plan["policy"]["kinds"],["trim"])
        self.assertEqual(len(plan["ops"]),3)
        self.assertEqual(plan["steps"][0]["motion_mil"],2)
        lookup={s["id"]:s for s in board["lines"]}
        for op in plan["ops"]:
            self.assertLessEqual(set(op),{"id","net","kind","start","end"})
            for key in ("start","end"):
                if key in op:
                    lookup[op["id"]][key]=op[key]
        info=inspect(board,config())
        self.assertEqual(info,plan["predicted"])
        self.assertEqual(info["issues"],0)
        self.assertTrue(connectivity(board,ledger(board))["ok"])
        for i in (0,3):
            self.assertEqual(original["lines"][i]["start"],board["lines"][i]["start"])
            self.assertEqual(original["lines"][i+2]["end"],board["lines"][i+2]["end"])

    def test_specific_smd_landing_only(self):
        board=pair_board()
        board["components"]=[]
        board.update(lines=[],padCount=0)
        for net,pts in (("P",[[500,700],[500,600],[300,400]]),
                        ("M",[[518,700],[518,603],[340,425],[340,390]])):
            for key,pt in zip(("A","B"),(pts[0],pts[-1])):
                part(board,net+key,[(net,*pt,12,12,0)])
            for i,(a,b) in enumerate(zip(pts,pts[1:])):
                board["lines"].append(dict(net=net,id=f"{net}{i}",locked=net=="M",
                                           layer=1,width=6,start=a,end=b))
        info=inspect(board,config())
        self.assertEqual(info["issues"],3)
        for item,hit in zip(board["drc"]["issues"],info["pairs"][0]["hits"]):
            x,y=hit["positive"],hit["negative"]
            item["objects"]=[x,y]
            item["details"].update(obj1=x,obj2=y)
        options=dict(zones=[],radius=2,skew_mil=5)
        with self.assertRaises(Refusal):
            propose(board,ledger(board),config(),allow_landings=["PB.1"],**options)
        pad=next(v for v in board["components"] if v["ref"]=="PB")
        pad["locked"]=pad["pads"][0]["locked"]=False
        with self.assertRaises(Refusal):
            propose(board,ledger(board),config(),**options)
        result=propose(board,ledger(board),config(),allow_landings=["PB.1"],**options)
        self.assertEqual(result["predicted"]["issues"],0)
        self.assertEqual(result["policy"]["tracks"],["P0","P1"])
        self.assertEqual(result["policy"]["nets"],["P"])
        self.assertEqual((pad["pads"][0]["x"],pad["pads"][0]["y"]),(300,400))

    def test_optional_margin_keeps_hard_rules_and_scope(self):
        board=pair_board()
        solution=propose(board,ledger(board),config(),zones=[],skew_mil=5,radius=3,margin_mil=.25)
        self.assertEqual(solution["steps"][0]["motion_mil"],2.5)
        self.assertEqual(solution["steps"][0]["under_goal"],0)
        self.assertEqual(len(solution["ops"]),3)
        self.assertEqual(solution["predicted"]["issues"],0)
        self.assertEqual(solution["predicted"]["limit_mil"],limits(config()))
        self.assertEqual(solution["before"]["limit_mil"],limits(config()))
        for extra in (-.2,1.25,True,float("nan")):
            with self.assertRaises(Refusal):
                propose(board,ledger(board),config(),zones=[],skew_mil=5,radius=3,margin_mil=extra)

    def test_refuse_stale_or_unfixable(self):
        for mutate in (lambda b:b["drc"]["issues"].pop(),
                       lambda b:b["drc"]["issues"][0].update(rule="other"),
                       lambda b:b["drc"]["issues"][1].update(objects=["M1","P2"]),
                       lambda b:b["drc"].update({"pass":True}),
                       lambda b:[s.update(locked=True) for s in b["lines"]]):
            board=pair_board()
            mutate(board)
            with self.assertRaises(Refusal):
                propose(board,ledger(board),config(),zones=[],skew_mil=5)
        board=pair_board()
        forbidden=Copper("晶振","",frozenset([1]),(295,380),(650,720),rect=True)
        for options in (dict(zones=[forbidden]), dict(zones=[],radius=1),
                        dict(zones=[],allow_landings=["PA.1"]), dict(zones=[],series=[("USB","USB")])):
            with self.assertRaises(Refusal):
                propose(board,ledger(board),config(),skew_mil=5,**options)
