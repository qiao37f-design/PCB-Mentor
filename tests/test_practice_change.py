"""证明复演不会漏过意外删线、改宽、改层与保护区变化。"""
from copy import deepcopy
from unittest import TestCase

from src.eda.client import Refusal
from src.inspection.practice_change import check_change, predictions, risk_pairs
from src.routing.practice_shift import propose
from tests.test_differential import config, pair_board
from tests.test_practice_route import ledger


class ReplayPairsTest(TestCase):
    def setUp(self):
        self.b=pair_board()
        self.b.update(pair_cfg=config()["Physics"]["Differential Pair"],physical=None,silk=[])
        plan=propose(self.b,ledger(self.b),config(),zones=[],skew_mil=5,radius=2)
        self.ops=plan["ops"]
        self.after=deepcopy(self.b)
        self.after["lines"]=list(predictions(self.after,self.ops,radius=2).values())

    def test_refuse_unlisted_change_even_when_counts_match(self):
        self.after["lines"].reverse()
        result=check_change(self.b,self.after,self.ops,radius=2)
        self.assertEqual((result["changed"],result["unchanged"]),(3,3))
        for mutate in (lambda b:b["lines"].pop(),lambda b:b["lines"][1].update(width=6.1),
                       lambda b:b["lines"][4].update(layer=16),
                       lambda b:b["components"][0].update(locked=False),
                       lambda b:b["keepouts"].append(dict(id="new")),
                       lambda b:b["pairs"][0].update(negativeNet="X"),
                       lambda b:b["pair_cfg"].clear()):
            altered=deepcopy(self.after)
            mutate(altered)
            with self.assertRaises(Refusal):
                check_change(self.b,altered,self.ops,radius=2)

    def test_no_permission_expansion(self):
        for invalid in (self.ops+self.ops[:1], [], [dict(self.ops[0],width=6)],
                        [dict(self.ops[0],net="OTHER")], [dict(self.ops[0],start=[1,10])]):
            with self.assertRaises(Refusal):
                predictions(self.b,invalid,radius=2)
        with self.assertRaises(Refusal):
            predictions(self.b,self.ops,radius=1)

    def test_pre_and_post_capacitor_count_as_one_pair(self):
        for i in ("T","C","R"):
            self.b["pairs"].append(dict(name="PM_D1_"+i,positiveNet=i+"P",negativeNet=i+"M"))
        self.b["lines"]=[dict(net=key+"P",id=key,width=6,start=[100,100+12*i],end=[200,100+12*i],layer=1)
                         for i,key in enumerate(("T","C","R"))]
        self.assertEqual(risk_pairs(self.b),{("C","R"),("R","T")})
        self.b["lines"][2]["layer"]=2
        self.assertFalse(risk_pairs(self.b))
