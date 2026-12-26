"""从实机证据做独立反例，保留放置前的估算与放置后读数差异。"""
from unittest import TestCase
from src.eda.client import load,Refusal
from src.eda.flow import HOME
from src.inspection.case04 import assess
from src.pcb.indicator import verify_routes


class IndicatorReplay(TestCase):
    def setUp(self):
        root=HOME/"examples/case04"
        self.d=load(root/"2mA.json")
        self.proof=load(root/"2mA-export.json")
        self.proof["placement"]=load(root/"2mA-layout.json")

    def result(self):
        return assess(self.d,self.proof,2)

    def test_observed_rounding(self):
        r=self.result()
        self.assertEqual(r["difference_mm"],-.00254)
        self.assertEqual(set(r["pad_changes"]),{"R1.2"})
        self.assertEqual(r["drill_mm"],[1,1])
        self.assertEqual(r["ohms"],2000)

    def test_reject_extra_drill(self):
        self.proof["drill"]=self.proof["drill"].replace("M30","X1.01Y1.01\nM30")
        with self.assertRaisesRegex(Refusal,"钻表"):
            self.result()

    def test_reject_diameter(self):
        self.proof["drill"]=self.proof["drill"].replace("T01C1.00000","T01C1.50000")
        with self.assertRaisesRegex(Refusal,"钻孔表"):
            self.result()

    def test_reject_mismatched_probe(self):
        self.proof["probe"]["pins"]["rows"].clear()
        with self.assertRaisesRegex(Refusal,"飞针"):
            self.result()

    def test_reject_changed_line(self):
        b=self.d["board"]
        b["lines"][0]["width"]+=1
        with self.assertRaisesRegex(Refusal,"线段"):
            verify_routes(b,self.d["spec"])

    def test_reject_options(self):
        self.proof["options"][0]["predicted_mm"]-=.00254
        with self.assertRaisesRegex(Refusal,"布局"):
            self.result()

    def test_reject_broken_origin(self):
        self.proof["original"]["backup"].pop()
        with self.assertRaisesRegex(Refusal,"摘要"):
            self.result()

    def test_reject_wrong_material(self):
        self.d["sch"]["parts"][1]["supplier"]="C21190"
        with self.assertRaises(Refusal):
            self.result()
