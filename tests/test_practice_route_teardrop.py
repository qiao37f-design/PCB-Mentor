"""泪滴审查使用合成坐标与合成规则，不依赖编辑器或已知的 DRC 结论。"""
from copy import deepcopy
import json
from math import cos, dist, pi, sin
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.geometry.contact import distance_point_segment
from src.routing.practice_teardrop import SAG, _arc, audit


def track(label, y, *, net="B", layer=1, width=2):
    return dict(id=label, net=net, start=[-1,y], end=[1,y], layer=layer, width=width)


def record(path, *, name="t", ticket=1, refs=None):
    header = dict(type="TEARDROP", id=name, ticket=ticket)
    data = dict(path=path, netName="A", layerId=1, refs=refs or [], locked=False, groupId=0)
    return json.dumps(header)+"||"+(json.dumps(data) if path is not None else "")+"|"


def board(*tracks):
    rule = dict(isSetDefault=True, unit="mm", row=["Track","Fill Region/Teardrop","Hole"],
                column=["Track","Fill Region/Teardrop"],
                tables={"1":dict(status=1,content=[[.127],[.1524,.2]])})
    return dict(schema=1, unit="mil", count=2, layers=[dict(id=1),dict(id=2)], lines=list(tracks),
                rule=dict(spacing=dict(custom=rule)))


class TeardropTests(TestCase):
    square = [-5,-5,"L",5,-5,5,5,-5,5,-5,-5]

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name)/"simple.epcb2"

    def read(self, b, *records):
        self.file.write_text("\n".join(records), encoding="utf8")
        old = deepcopy(b)
        result = audit(b, self.file)
        self.assertEqual(old, b)
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        self.assertNotIn(str(self.file.parent), str(result))
        return result

    def test_compact_proof_is_conservative(self):
        b = board(track("far", 80), track("near", 11.9), track("border", 12), track("back", 3, layer=2))
        whole = self.read(b, record(self.square))
        compact = audit(b, self.file, compact=True)
        for key in ("ok", "status", "violations", "unknown", "pairs", "active"):
            self.assertEqual(whole[key], compact[key])
        self.assertEqual(compact["bounded_pairs"], 1)
        self.assertEqual(len(compact["teardrops"][0]["checks"]), 2)
        self.assertEqual(audit(b, self.file, compact=1)["status"], "unknown")

    def test_arc_margin_is_not_lost_to_preselection(self):
        b = board(track("a", 16.9999), track("b", 17.00001), track("c", 21))
        whole = self.read(b, record(["CIRCLE", 0, 0, 10]))
        fast = audit(b, self.file, compact=True)
        self.assertEqual(fast["pairs"], 3)
        self.assertEqual(fast["bounded_pairs"], 1)
        self.assertEqual(whole["unknown"], fast["unknown"])
        self.assertEqual(whole["violations"], fast["violations"])

    def test_only_quantized_ends_are_bounded(self):
        model = board(track("near", 12.0001))
        shape = self.square[:-1] + [-4.9999]
        r = self.read(model, record(shape))
        self.assertEqual(r["status"], "unknown")
        self.assertAlmostEqual(r["teardrops"][0]["closure_mil"], .0001)
        self.assertGreater(r["teardrops"][0]["error_mil"], .00019)
        self.assertTrue(self.read(board(track("far", 40)), record(shape))["ok"])
        self.assertEqual(self.read(model, record(self.square[:-1]+[-4.99]))["status"], "unknown")
        self.assertEqual(self.read(model, record(self.square[:-1]+[-4.99]))["teardrops"], [])

    def test_signed_arc_and_interval(self):
        def semidisk(angle):
            return record([-10,0,"ARC",angle,10,0,"L",-10,0])
        b = board(track("s",16))
        self.assertTrue(self.read(b,semidisk(180))["ok"])
        upper = self.read(b,semidisk(-180))
        self.assertEqual(upper["status"], "violation")
        hit, = upper["violations"]
        self.assertLessEqual(hit["lower_mil"], 5)
        self.assertGreaterEqual(hit["upper_mil"], 5)
        self.assertLess(hit["upper_mil"]-hit["lower_mil"], 2*SAG+1e-6)
        borderline = self.read(board(track("s",17)),semidisk(-180))
        self.assertFalse(borderline["ok"])
        self.assertEqual(borderline["status"],"unknown")
        self.assertEqual(borderline["unknown"][0]["track_id"], "s")

    def test_large_arcs_obey_sagitta(self):
        for degrees in (30,-90,180,270,-270,352):
            rad = degrees*pi/180
            target = (10*cos(rad),10*sin(rad))
            pts,bound = _arc((10,0),target,degrees)
            self.assertLessEqual(bound,SAG+1e-12)
            self.assertEqual(pts[-1],target)
            for i,(a,b) in enumerate(zip([(10,0),*pts[:-1]],pts)):
                theta = rad*(i+.5)/len(pts)
                exact = (10*cos(theta),10*sin(theta))
                self.assertLessEqual(distance_point_segment(exact,a,b),bound+1e-10)

    def test_fill_not_only_boundary_and_circle(self):
        for shape in (self.square,["CIRCLE",0,0,10]):
            result = self.read(board(track("in",0),track("out",25)),record(shape))
            self.assertEqual(result["pairs"],2)
            hit, = result["violations"]
            self.assertEqual((hit["lower_mil"],hit["upper_mil"]),(0,0))

    def test_other_layers_and_same_net_not_counted(self):
        b = board(track("self",0,net="A"),track("back",0,layer=2),track("far",30))
        result = self.read(b,record(self.square,refs=["self"]))
        self.assertEqual((result["pairs"],result["status"]),(1,"pass"))
        self.assertEqual(result["teardrops"][0]["refs"],["self"])
        self.assertFalse(self.read(b,record(self.square,refs=["back"]))["ok"])

    def test_last_effective_record_and_tombstone(self):
        b = board(track("near",0))
        far = ["CIRCLE",90,90,2]
        result = self.read(b,record(self.square),record(None,ticket=2),
                           record(self.square,name="u",ticket=3),record(far,name="u",ticket=4)[:-1])
        self.assertEqual((result["records"],result["active"],result["deleted"]),(4,1,["t"]))
        self.assertTrue(result["ok"])
        self.assertEqual(result["teardrops"][0]["ticket"],4)
        restored = self.read(b,record(far),record(None,ticket=2),record(self.square,ticket=3))
        self.assertEqual(restored["status"],"violation")
        self.assertFalse(self.read(b,record(None))["ok"])

    def test_malformed_cannot_inherit_pass(self):
        good = record(self.square)
        b = board(track("s",40))
        for broken in [good[:-4],good.split("||")[0]+"||",record([1,2,"ARC",360,1,2]),
                       record([1,2,"CARC",80,5,2]),record([0,0,"L",1,1,0,1,1,0,0,0]),
                       record([0,0,"L",1,0,1,1,0,1])]:
            result = self.read(b,good,broken)
            self.assertFalse(result["ok"])
            self.assertTrue(result["unknown"])

    def test_rule_is_read_from_active_matrix(self):
        b = board(track("s",13))
        self.assertTrue(self.read(b,record(self.square))["ok"])
        table = b["rule"]["spacing"]["custom"]
        table["tables"]["1"]["content"][1][0] = .2032
        result = self.read(b,record(self.square))
        self.assertEqual(result["status"], "violation")
        self.assertAlmostEqual(result["required_mil"],8)
        table["unit"] = "mil"
        self.assertEqual(self.read(b,record(self.square))["status"],"unknown")
