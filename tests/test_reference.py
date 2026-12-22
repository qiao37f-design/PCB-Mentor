"""四层实测重放与缺证据、范围、极性反例。"""
import unittest
from src.inspection.reference import analyze,gaps,gerber_rectangles,analog_proximity
from src.inspection.case02 import compare
from src.eda.client import load,Refusal
from src.eda.flow import HOME
from src.optimization.gate import freeze
from src.pcb.actions import rules


class Reference(unittest.TestCase):
    def setUp(self):
        folder=HOME/"examples/case02"
        self.first=load(folder/"continuous.json")
        self.second=load(folder/"gap.json")
        self.a=load(folder/"continuous-copper.json")
        self.b=load(folder/"gap-copper.json")

    def test_pair(self):
        compare(self.first,self.second)
        normal=analyze(self.first["board"],self.a)
        fault=analyze(self.second["board"],self.b)
        self.assertTrue(normal["ok"])
        self.assertFalse(fault["ok"])
        self.assertEqual(normal["interface_uncovered_mil"],[[[1580,-560.6],[1660,-560.6]]])
        self.assertEqual(fault["gaps_mil"],[[[1190,-560.6],[1270,-560.6]]])
        self.assertEqual(fault["uncovered_mm"],2.032)
        self.assertEqual([self.first["board"]["drc"]["pass"],self.second["board"]["drc"]["pass"]],[True,True])

    def test_unknown(self):
        for proof in (None,{},self.b,dict(self.a,order=[1,16,15,2])):
            case=analyze(self.first["board"],proof)
            self.assertEqual(case["status"],"待确认")
            self.assertIsNone(case["gaps_mil"])

    def test_floating_plane(self):
        self.first["board"]["vias"].clear()
        self.assertFalse(analyze(self.first["board"],self.a)["ok"])

    def test_wrong_net(self):
        self.first["board"]["fills"][0]["net"]="VCC"
        self.assertFalse(analyze(self.first["board"],self.a)["ok"])

    def test_change_control(self):
        self.second["board"]["lines"][0]["width"]+=.1
        with self.assertRaises(Refusal):
            compare(self.first,self.second)

    def test_other_copper(self):
        fills=self.second["board"]["fills"]
        fills.append(dict(fills[0],layer=16,net="VCC"))
        with self.assertRaisesRegex(Refusal,"参考层之外"):
            compare(self.first,self.second)

    def test_no_export_proof(self):
        self.a.pop("g1_sha256")
        self.assertEqual(analyze(self.first["board"],self.a)["status"],"待确认")

    def test_diagonal_union(self):
        rects=[(0,0,2,2),(1,1,3,3),(4,4,5,5)]
        self.assertEqual(gaps([0,0],[5,5],rects),[[[3,3],[4,4]]])
        self.assertEqual(gaps([5,5],[0,0],rects),[[[4,4],[3,3]]])
        self.assertEqual(gaps([1,0],[1,3],rects),[])

    def test_polarity(self):
        data="G04 Layer: InnerLayer1*\n%FSLAX45Y45*%\n%MOMM*%\n%LPC*%\nM02*"
        with self.assertRaisesRegex(Refusal,"负片"):
            gerber_rectangles(data)

    def test_angular_noise(self):
        self.assertEqual(freeze({"rot":-90.00000000001}),freeze({"rot":270}))
        self.assertNotEqual(freeze({"rot":-89}),freeze({"rot":270}))

    def test_spacing(self):
        b=self.first["board"]
        self.assertGreater(rules(b)["via_clearance"],rules(b)["clearance"])
        self.assertEqual(len(analog_proximity(b)),3)
