"""独立几何对照。小型构造图用于检验算法，不计作 EDA 运行结果。"""
import unittest
from src.inspection.controller import trace_path
from src.eda.client import Refusal
from src.pcb.actions import line


class LocalPath(unittest.TestCase):
    def setUp(self):
        parts=[dict(ref=ref,pads=[dict(n="1",x=x,y=y,net="P",layer=1)])
               for ref,x,y in (("C1",0,0),("U1",80,60))]
        self.b=dict(components=parts,pours=[],poured=[],arcs=[],polylines=[],fills=[],lines=[
              dict(line("P",a,b,6),id=str(i)) for i,(a,b) in enumerate(
                  [((0,0),(100,0)),((80,60),(80,0))])])

    def route(self):
        return trace_path(self.b,"C1.1","U1.1","P")

    def test_branch(self):
        path=self.route()
        self.assertEqual(path["length_mm"],3.556)
        self.assertEqual(path["direct_mm"],2.54)
        self.assertEqual(path["segments"][0]["end"],[80,0])

    def test_open(self):
        self.b["lines"][1]["end"]=[80,12]
        with self.assertRaises(Refusal):
            self.route()

    def test_other_layer(self):
        self.b["lines"][1]["layer"]=2
        with self.assertRaises(Refusal):
            self.route()

    def test_wrong_pin(self):
        self.b["components"][0]["pads"][0]["net"]="Q"
        with self.assertRaises(Refusal):
            self.route()

    def test_fill(self):
        self.b["fills"].append(dict(net="P"))
        with self.assertRaisesRegex(Refusal,"平面"):
            self.route()

    def test_extra_branch(self):
        self.b["lines"].append(dict(line("P",(80,60),(0,0),6),id="direct"))
        self.assertEqual(self.route()["length_mm"],2.54)
