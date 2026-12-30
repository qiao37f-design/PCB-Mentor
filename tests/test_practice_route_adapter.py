"""模拟桥接器、逐孔原生封装和重开读数，不导入任何外部设计。"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.eda.client import Refusal, load
from src.eda.flow import HOME
from src.geometry.contact import connectivity
from src.pcb.actions import pins
from src.routing.practice_adapter import adapt, proofs_for
from src.routing.practice_geometry import Field
from src.routing.practice_route import plan, preview, validate_result


def board_and_schematic():
    shell = [dict(id="ae"+str(j), n="10", x=x, y=420, rot=0, net="GND", layer=12, locked=False,
                  shape=["OVAL", 52, 106], drill=["SLOT", 2.8, 9.1], plated=True, special=[])
             for j, x in enumerate((850, 1150), 1)]
    chip = [dict(id="be1", n="EP", x=200, y=420, rot=0, net="GND", layer=1, locked=False,
                 shape=["RECT", 38, 38, 0], drill=None, special=[]),
            dict(id="be2", n="1", x=400, y=420, rot=0, net="", layer=1, locked=False,
                 shape=["RECT", 44, 38, 0], drill=None, special=[])]
    base = dict(y=420, rot=0, layer=1, locked=False)
    b = dict(schema=1, unit="mil", count=4, frames=[dict(layer=11, source=[0,0,"L",1600,0,1600,900,0,900,0,0])],
             layers=[dict(id=i, type="SIGNAL", locked=False, layerStatus=1) for i in (1,2,15,16)],
             components=[dict(ref="J1", id="a", x=1000, pads=shell, footprint=dict(uuid="fp"), **base),
                         dict(ref="U1", id="b", x=200, pads=chip, **base)], nets=["GND"], padCount=4,
             lines=[], vias=[], arcs=[], keepouts=[], polylines=[], fills=[], standalone=[], pours=[], poured=[],
             rule=load(HOME/"examples/case03/F3.json")["board"]["rule"])
    items = [dict(ref="J1", pins=[dict(n="10", net="GND")]),
             dict(ref="U1", pins=[dict(n="EP", net="GND"), dict(n="1", net="", unused=True)])]
    return b, dict(parts=deepcopy(items), map=items), {"GND":["J1.10","U1.EP"]}


def native(path, *, hole_type="SLOT", bad_id=False):
    def row(t, key, data):
        return json.dumps(dict(type=t, id=key))+"||"+json.dumps(data)+"|\n"
    text = row("DOCHEAD", "h", dict(docType="FOOTPRINT", uuid="fp"))
    for j, x in enumerate((-150, 150), 1):
        hole = dict(holeType=hole_type, width=91 if hole_type == "SLOT" else 28, height=28)
        p = dict(num="10", layerId=12, centerX=x, centerY=0, padAngle=0, plated=True, padType="NORMAL",
                 specialPad=[], padOffsetX=0, padOffsetY=0, relativeAngle=90, hole=hole,
                 defaultPad=dict(padType="OVAL", width=52, height=106))
        text += row("PAD", ("z" if bad_id else "e")+str(j), p)
    path.write_text(text, encoding="utf8")


class PracticeAdapterTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"training.epcb2"
        native(self.path)
        self.b, self.s, self.n = board_and_schematic()
        self.proofs = proofs_for(self.b, self.path)

    def read(self):
        return adapt(self.b, self.s, self.n, proofs=self.proofs)

    def test_two_shell_ids_are_not_one_electrical_connection(self):
        self.b["lines"] = [dict(id="s", net="GND", layer=1, width=10, locked=False,
                                start=[200,420], end=[850,420])]
        self.b["components"][1]["pads"][1]["y"] = 650
        data = self.read()
        self.assertEqual(data["aliases"]["J1.10"], ["J1.10#1", "J1.10#2"])
        self.assertEqual(data["identity"]["J1.10#2"]["id"], "ae2")
        self.assertEqual(data["nets"], {"GND":["J1.10#1","J1.10#2","U1.EP"]})
        self.assertEqual(len(pins(data["board"])), 4)
        state = connectivity(data["board"], data["nets"])
        self.assertFalse(state["ok"])
        self.assertIn(["J1.10#2"], state["nets"]["GND"]["groups"])
        proposal = plan(data["board"], data["nets"])
        self.assertEqual(proposal["summary"]["tracks"], 1)
        after = preview(data["board"], proposal)
        self.assertTrue(connectivity(after, data["nets"])["ok"])

    def test_reopen_order_proof_and_via_to_ground(self):
        before = deepcopy(self.b)
        a = self.read()
        self.assertEqual(before, self.b)
        self.assertEqual(a, json.loads(json.dumps(a)))
        self.assertFalse(self.proofs["ae2"]["consistent"])
        self.assertEqual(self.proofs["ae2"]["drill"], ["SLOT",28,91])
        wall = [dict(layers=[1], box=[600,0,630,900])]
        p = plan(a["board"], a["nets"], obstacles=wall)
        self.assertEqual(p["summary"]["vias"], 1)
        self.b["components"][0]["pads"].reverse()
        after = self.read()
        self.assertEqual(a, after)
        check = validate_result(a["board"], preview(after["board"], p), a["nets"], p,
                                obstacles=wall, require_drc=False)
        self.assertEqual(check["remaining"], [])
        self.assertEqual(pins(a["board"])["U1.1"]["net"], "")

    def test_native_coordinates_follow_part(self):
        c = self.b["components"][0]
        c.update(x=850, y=500, rot=90)
        for pad in c["pads"]:
            pad.update(x=850, y=500+(pad["x"]-1000), rot=90)
        d = self.read()
        field = Field(d["board"], d["nets"], None, ())
        x,y,u,v = field.drilled["J1.10#1"].box
        self.assertGreater(u-x,91)
        self.assertGreater(v-y,28)
        self.assertLess(v-y,29)
        c["pads"][0]["x"] += 1
        with self.assertRaises(Refusal):
            self.read()

    def test_duplicate_assignment_requires_both_schematic_and_board(self):
        for change in (lambda b,s: b["components"][0]["pads"][0].update(net=""),
                       lambda b,s: b["components"][0]["pads"][0].update(net="OTHER"),
                       lambda b,s: b["components"][0]["pads"][1].update(id="ae1"),
                       lambda b,s: s["map"][0]["pins"][0].update(net="OTHER"),
                       lambda b,s: s["parts"][0]["pins"][0].update(unused=True),
                       lambda b,s: s.pop("map")):
            b,s = deepcopy(self.b),deepcopy(self.s)
            change(b,s)
            with self.assertRaises(Refusal):
                adapt(b,s,self.n,proofs=self.proofs)

    def test_hole_clearance_uses_entire_slot(self):
        # 线在槽的长轴末端之外。只测内切圆会漏掉此孔到线约束。
        self.b["nets"].append("X")
        for s in (self.s["map"], self.s["parts"]):
            s[1]["pins"][1].update(net="X", unused=False)
        self.b["components"][1]["pads"][1].update(net="X")
        self.n["X"] = ["U1.1"]
        self.b["lines"] = [dict(id="near",net="X",locked=False,width=10,layer=15,
                                start=[700,490],end=[960,490])]
        table = next(t for t in self.b["rule"]["spacing"].values() if t["isSetDefault"])
        table["tables"]["1"]["content"][-1][0] = 0.6
        d = self.read()
        with self.assertRaisesRegex(Refusal, "孔与铜"):
            plan(d["board"],d["nets"])

    def test_hole_proof_identity_and_slot_only_segment(self):
        native(self.path, bad_id=True)
        with self.assertRaises(Refusal):
            proofs_for(self.b,self.path)
        with self.assertRaises(Refusal):
            adapt(self.b,self.s,self.n,proofs={})
        self.b["lines"] = [dict(id="internal",net="GND",locked=False,width=10,layer=1,
                                start=[850,420],end=[850,440])]
        d = self.read()
        with self.assertRaisesRegex(Refusal, "长槽孔"):
            plan(d["board"],d["nets"])

    def test_native_round_rect_unused_and_wrong_assignment(self):
        native(self.path, hole_type="ROUND")
        self.path.write_text(self.path.read_text(encoding="utf8").replace('"OVAL"', '"RECT"'), encoding="utf8")
        for p in self.b["components"][0]["pads"]:
            p.update(shape=["RECT",52,106,0],drill=["ROUND",3,3])
        self.proofs = proofs_for(self.b,self.path)
        self.s["map"][1]["pins"].pop()
        d = self.read()
        self.assertEqual(pins(d["board"])["J1.10#1"]["drill"], ["ROUND",28,28])
        self.assertEqual(pins(d["board"])["U1.1"]["net"], "")
        self.assertTrue(plan(d["board"],d["nets"])["summary"]["complete"])
        self.proofs["ae1"], self.proofs["ae2"] = self.proofs["ae2"], self.proofs["ae1"]
        with self.assertRaisesRegex(Refusal, "实体"):
            self.read()

    def test_unassigned_pair_stays_obstacles(self):
        for p in self.b["components"][0]["pads"]:
            p["net"] = ""
        for key in ("parts", "map"):
            self.s[key][0]["pins"][0].update(net="", unused=True)
        self.n = {"GND":["U1.EP"]}
        adapted = self.read()
        self.assertEqual(adapted["nets"], self.n)
        self.assertEqual(len(adapted["aliases"]["J1.10"]),2)
        self.assertEqual(len(pins(adapted["board"])),4)
        self.assertEqual(plan(adapted["board"], adapted["nets"])["ops"],[])
