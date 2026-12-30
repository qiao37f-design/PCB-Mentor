"""只用合成符号和模拟回执检查接线意图，不代表编辑器验收。"""
from copy import deepcopy
import unittest

from src.eda.client import Refusal
from src.schematic.practice import wire_builder, verify_receipt


def pin(n, x, y, direction, name=None):
    return dict(n=n, x=x, y=y, name=name or n, direction=direction, unused=False)


def symbol(ref, x, y, pins):
    kind = ref[0]
    return dict(ref=ref, x=x, y=y, part="器件"+kind, supplier="编号"+kind, id="图元"+ref, pins=pins)


def sample():
    parts = [
        symbol("U1", 0, 0, [pin("A1", 30, 10, 0, "VCC"), pin("A2", 30, 0, 0, "DATA"),
                              pin("A3", 30, -10, 0, "VCC"), pin("EP", -30, 0, 180, "GND")]),
        symbol("U2", 140, 0, [pin("A1", 110, 10, 180, "VCC"), pin("A2", 110, 0, 180, "DATA"),
                                pin("A3", 110, -10, 180, "VCC"), pin("EP", 170, 0, 0, "GND")]),
        symbol("J1", 270, 0, [pin("1", 250, 10, 180), pin("2", 250, 0, 180), pin("3", 250, -10, 180)]),
    ]
    for i in range(3):
        x = i*140
        parts.append(symbol("C"+str(i+1), x, 200, [pin("1", x, 220, 90), pin("2", x, 180, 270)]))
    spec = dict(parts=[dict(ref=c["ref"], supplier=c["supplier"], name=c["part"], x=c["x"], y=c["y"])
                       for c in parts],
                nets=dict(VCC=["U1.A1","U1.A3","U2.A1","U2.A3","J1.1","C1.1","C2.1","C3.1"],
                          DATA=["U1.A2","U2.A2"], GND=["U1.EP","U2.EP","J1.2","C1.2","C2.2","C3.2"]),
                unused=["J1.3"], pin_names={"U1.A1":"VCC","U1.A3":"VCC"})
    return spec, parts


def receipt(spec, parts):
    owners = {key:net for net, labels in spec["nets"].items() for key in labels}
    sch = dict(parts=deepcopy(parts), drc=[], map=[], wires=[])
    for item in sch["parts"]:
        pins = []
        for p in item["pins"]:
            key = item["ref"]+"."+p["n"]
            p["unused"] = key in spec["unused"]
            pins.append(dict(n=p["n"], net=owners.get(key, "")))
        sch["map"].append(dict(ref=item["ref"], supplier=item["supplier"], part=item["part"], pins=pins))
    sch["pads"] = "*NET*\n"+"".join("*SIGNAL* "+n+"\n"+" ".join(v)+"\n"
                                      for n,v in spec["nets"].items())+"*END*\n"
    for wire in wire_builder(spec, parts):
        row = wire["lines"][0]
        sch["wires"].append(dict(net=wire["net"], line=row[2:]+row[:2]))
    return sch


class PracticeTests(unittest.TestCase):
    def setUp(self):
        self.spec, self.parts = sample()

    def test_real_numbers_directions_and_repeat_parts(self):
        before = deepcopy((self.spec,self.parts))
        wires = wire_builder(self.spec, self.parts)
        self.assertEqual(before,(self.spec,self.parts))
        self.assertEqual(wires,wire_builder(self.spec,self.parts[::-1]))
        self.assertEqual([w for w in wires if w["net"]=="DATA"],
                         [dict(pin="U1.A2",net="DATA",lines=[[30,0,110,0]])])
        routes = {w["pin"]:w["lines"][0] for w in wires}
        self.assertEqual(routes["C1.1"],[0,220,0,260])
        self.assertEqual(routes["C1.2"],[0,180,0,140])
        self.assertEqual(routes["U1.EP"],[-30,0,-70,0])
        self.assertNotIn("J1.3",routes)
        self.assertEqual(routes["U1.A1"],[30,10,110,10])
        self.assertEqual(routes["U1.A3"],[30,-10,110,-10])

    def test_preflight_refuses_ambiguity(self):
        for change in [dict(n="A2"), dict(n=""), dict(n="A.1"), dict(n="undefined"), dict(n=1), dict(name=""),
                       dict(name="VSS"), dict(x=float("nan")), dict(direction=45), dict(direction=True),
                       dict(unused=True), dict(y=0)]:
            parts = deepcopy(self.parts)
            parts[0]["pins"][0].update(change)
            with self.subTest(change=change), self.assertRaises(Refusal):
                wire_builder(self.spec, parts)
        for change in [dict(supplier="错料"), dict(ref="U2"), dict(id="图元U2"), dict(x=1)]:
            parts = deepcopy(self.parts)
            parts[0].update(change)
            with self.assertRaises(Refusal):
                wire_builder(self.spec, parts)

    def test_orientation_must_match_placement_when_specified(self):
        self.spec["parts"][0]["rotation"] = 90
        with self.assertRaises(Refusal):
            wire_builder(self.spec,self.parts)
        self.parts[0]["rot"] = -270
        self.assertTrue(wire_builder(self.spec,self.parts))

    def test_no_silent_unused_or_ambiguous_network(self):
        for unused in ([], ["J1.3","J1.3"], ["U1.A2","J1.3"], ["J1.3","J1.Z"]):
            with self.assertRaises(Refusal):
                wire_builder(dict(self.spec,unused=unused),self.parts)
        for name in ("+3V3","bad name","vcc"):
            spec = deepcopy(self.spec)
            spec["nets"][name] = spec["nets"].pop("DATA")
            with self.assertRaises(Refusal):
                wire_builder(spec,self.parts)
        self.spec["nets"]["GND"].append("U1.A1")
        with self.assertRaises(Refusal):
            wire_builder(self.spec,self.parts)

    def test_unused_in_direct_path_forces_shorter_stubs(self):
        self.parts.append(symbol("J2",70,0,[pin("EN",70,0,90)]))
        self.spec["parts"].append(dict(ref="J2",supplier="编号J",name="器件J"))
        self.spec["unused"].append("J2.EN")
        data = [w["lines"][0] for w in wire_builder(self.spec,self.parts) if w["net"]=="DATA"]
        self.assertEqual(data,[[30,0,60,0],[110,0,80,0]])

    def test_crossing_wires_and_no_space(self):
        self.parts[1]["pins"][1].update(x=50,y=-20,direction=90)
        wires = wire_builder(self.spec,self.parts)
        data = [w["lines"][0] for w in wires if w["net"]=="DATA"]
        self.assertEqual(len(data),2)
        self.assertLess(data[1][-1],0)
        self.parts[1]["pins"][1].update(x=31,y=-1)
        with self.assertRaises(Refusal):
            wire_builder(self.spec,self.parts)

    def test_receipt_checks_net_membership_independent_of_name(self):
        sch = receipt(self.spec,self.parts)
        self.assertEqual(verify_receipt(self.spec,sch)["segments"],len(sch["wires"]))
        for change in [lambda r:r["wires"].pop(),lambda r:r["wires"].append(r["wires"][0]),
                       lambda r:r["wires"][0].update(net="DATA"),
                       lambda r:r["map"][0]["pins"][0].update(net=""),
                       lambda r:r["map"][2]["pins"].pop(),
                       lambda r:r.update(pads=r["pads"].replace("U1.A1 ","")),
                       lambda r:r["parts"][2]["pins"][2].update(unused=False),
                       lambda r:r.update(drc=[{"issue":"ONENETNAME"}])]:
            other = deepcopy(sch)
            change(other)
            with self.assertRaises(Refusal):
                verify_receipt(self.spec, other)
