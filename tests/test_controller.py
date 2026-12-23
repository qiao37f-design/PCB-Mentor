"""主控板重开读数、制造文件交叉验证和受限改动反例。"""
import unittest
from copy import deepcopy
from src.eda.client import load,Refusal
from src.eda.flow import HOME
from src.inspection.case01 import evaluate,assess
from src.inspection.controller import bottom_boxes,measure
from src.inspection.probe import verify_probe
from src.optimization.decoupling import propose
from src.pcb.actions import by_ref


class Controller(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original,cls.modified,cls.locked=[load(HOME/"examples/case01"/(n+".json"))
                                             for n in ("base","modified","locked")]

    def test_replay(self):
        result=evaluate(self.original,self.modified,self.locked)
        self.assertEqual(result["connected"],[9,9])
        self.assertEqual(result["drc"],[0,0])
        self.assertEqual(result["locked_trials"],2)
        self.assertEqual(result["decision"]["reduction_mm"],11.176)
        self.assertEqual(result["decision"]["new_issues"],[])
        self.assertEqual(result["probe"][0]["isolated_test_labels"],32)

    def test_limit(self):
        a=self.original
        pick=propose(a["board"],a["spec"],a["bodies"],a["contours"],120)
        self.assertEqual(pick["chosen"]["dy_mil"],120)
        self.assertEqual(len(pick["chosen"]["ops"]),3)
        with self.assertRaises(Refusal):
            propose(a["board"],a["spec"],a["bodies"],a["contours"],221)

    def test_locked_pad_does_not_pass_as_locked_component(self):
        bad=deepcopy(self.locked)
        by_ref(bad["board"])["C1"]["pads"][0]["locked"]=False
        bad["saved"]=deepcopy(bad["board"])
        with self.assertRaisesRegex(Refusal,"锁定范围"):
            evaluate(self.original,self.modified,bad)

    def test_reopened_state(self):
        bad=deepcopy(self.modified)
        bad["saved"]["lines"][0]["width"]+=.1
        with self.assertRaisesRegex(Refusal,"图元"):
            assess(bad)

    def test_nc_annotation(self):
        bad=deepcopy(self.modified)
        ng=next(v for c in bad["sch"]["parts"] for v in c["pins"] if v["unused"])
        ng["unused"]=False
        with self.assertRaisesRegex(Refusal,"引脚标记"):
            assess(bad)

    def change_probe(self,a,b):
        s=self.original
        probe=deepcopy(s["probe"])
        pins=probe["pins"]
        i,j=map(pins["fields"].index,("PIN_NAME","NET_NAME"))
        row=next(r for r in pins["rows"] if r[i]==a)
        row[j]=b
        with self.assertRaises(Refusal):
            verify_probe(probe,s["board"],s["spec"])

    def test_nc_cannot_hide_signal(self):
        self.change_probe("U1_1","NET_600")

    def test_nc_shared(self):
        self.change_probe("U1_2","NET_2")

    def test_nc_ground(self):
        self.change_probe("U1_3","GND")

    def test_extra_copper(self):
        s=self.original
        for mark in ("%LPC*%","G04 TearDrop Start*","G36*"):
            with self.assertRaises(Refusal):
                bottom_boxes(s["bottom"].replace("G04 TearDrop Start*",mark+"\nG04 TearDrop Start*"),s["board"])

    def test_clock(self):
        a,b=[measure(data["board"],data["spec"]) for data in (self.original,self.modified)]
        self.assertEqual(a["clock"],b["clock"])
        self.assertEqual({r["net"] for r in a["clock"]["foreign"]},{"VDD33","NRST"})
        self.assertEqual(a["pairs"]["C1"]["supply"]["length_mm"],8.636802)
