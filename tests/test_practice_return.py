"""接地孔规划和过孔精度。使用自建无原生工程的几何样例。"""
from copy import deepcopy
import unittest

from src.eda.client import Refusal
from src.routing.practice_precision import bind_native
from src.routing.practice_return import propose
from tests.test_practice_route import simple, ledger, part


def fixture():
    board=simple()
    part(board,"G1",[("GND",240,200,48,48,24),("GND",1700,200,48,48,24)])
    def via(key,net,x,y):
        return dict(id=key,net=net,x=x,y=y,hole=12,diameter=24,type=0,layer=12,locked=False)
    board["vias"]=[via("v1","ALPHA",690,500),via("v2","GND",250,320)]
    return board


def trial(board,**changes):
    kw=dict(ground="GND",reference_layer=15,boxes=[[80,80,650,1900],[630,80,1900,440],
            [730,430,1900,1900],[640,554,750,1900]],signal_names=["ALPHA"],target_mil=76)
    kw.update(changes)
    return propose(board,ledger(board),**kw)


class ReturnTests(unittest.TestCase):
    def test_ground_only_and_bounded(self):
        board=fixture()
        original=deepcopy(board)
        r=trial(board,max_added=1)
        self.assertEqual(board,original)
        self.assertEqual(r["added"],1)
        self.assertEqual(r["thermal"],0)
        self.assertEqual(r["unresolved"],[])
        self.assertEqual(r["ops"][0]["net"],"GND")
        self.assertLess(r["after"][0]["nearest_mm"],r["before"][0]["nearest_mm"])

    def test_sensitive_zone_and_intersection(self):
        board=fixture()
        r=trial(board,exclusion=[[555,370,820,630]])
        self.assertEqual(r["added"],0)
        self.assertEqual(len(r["unresolved"]),1)
        for bad in (dict(boxes=[[80,80,1900,1900]]),dict(reference_layer=1),
                    dict(boxes=[[80,80,610,1900],[800,80,1900,1900]]),dict(ground="other"),
                    dict(target_mil=0),dict(exclusion=[[0,0,0,0]]),dict(max_added=True)):
            with self.assertRaises(Refusal):
                trial(board,**bad)
        board["vias"][1]["locked"]=True
        with self.assertRaises(Refusal):
            trial(board)

    def test_thermal_landing_and_budget(self):
        b=fixture()
        part(b,"SH",[("GND",400,1280,150,150,0)])
        r=trial(b,thermal_pad="SH.1",max_added=2)
        self.assertLessEqual(r["added"],2)
        self.assertGreater(r["thermal"],0)
        self.assertEqual(len([s for s in r["ops"] if s["kind"]=="line"]),r["thermal"])
        for v in r["ops"]:
            if v["kind"]=="via":
                self.assertGreater(max(abs(v["at"][0]-400),abs(v["at"][1]-1280)),75+v["diameter"]/2)


class NativePrecisionTests(unittest.TestCase):
    def test_rounding_must_be_confirmed_by_native_id(self):
        b=fixture()
        source={v["id"]:dict(centerX=v["x"],centerY=v["y"],netName=v["net"],locked=False,
                              viaType="NORMAL",holeDiameter=12.0078,viaDiameter=24.0158) for v in b["vias"]}
        exact,changed=bind_native(b,source)
        self.assertEqual(len(changed),4)
        self.assertEqual(exact["vias"][0]["hole"],12.0078)
        self.assertEqual(b["vias"][0]["hole"],12)
        for variation in (dict(netName="B"),dict(holeDiameter=13),dict(centerY=499.7),
                          dict(viaType="blind"),dict(locked=True),dict(unusedInnerLayers=[15])):
            altered=deepcopy(source)
            altered["v1"].update(variation)
            with self.assertRaises(Refusal):
                bind_native(b,altered)
        del source["v1"]
        with self.assertRaises(Refusal):
            bind_native(b,source)
