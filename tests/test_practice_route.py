"""只用自制合成几何。沿用既有练习中的规则表，不导入任何成品路线。"""
from copy import deepcopy
import json
import unittest

from src.eda.client import Refusal, load
from src.eda.flow import HOME
from src.geometry.contact import connectivity
from src.pcb.actions import pins
from src.routing.practice_route import plan, preview
from src.routing.clearance import spacing


def empty(count):
    ids = [1, 2, *range(15, 15+count-2)]
    return dict(schema=1, unit="mil", count=count, layers=[
        dict(id=i, type="SIGNAL", locked=False, layerStatus=1) for i in ids],
        frames=[dict(layer=11, source=[0, 0, "L", 2000, 0, 2000, 2000, 0, 2000, 0, 0])],
        rule=load(HOME/"examples/case03/F3.json")["board"]["rule"], drc=dict(issues=[]),
        components=[], padCount=0, nets=[], lines=[], vias=[], arcs=[], polylines=[],
        standalone=[], fills=[], pours=[], poured=[], keepouts=[])


def part(board, ref, points):
    pads = []
    for i, (net, x, y, width, height, drill) in enumerate(points, 1):
        if net and net not in board["nets"]:
            board["nets"].append(net)
        pads.append(dict(id=f"pad-{ref}-{i}", n=str(i), net=net, x=x, y=y, rot=0,
                         shape=["ELLIPSE" if drill else "RECT", width, height], special=[],
                         drill=["ROUND", drill, drill] if drill else None, plated=bool(drill),
                         layer=12 if drill else 1, locked=True))
    board["components"].append(dict(id="part-"+ref, ref=ref, layer=1, locked=True, pads=pads))
    board["padCount"] += len(pads)


def ledger(board):
    return {n: sorted(name for name, p in pins(board).items() if p["net"] == n) for n in board["nets"]}


def simple(count=4, through=False):
    b = empty(count)
    part(b, "U1", [("ALPHA", 200, 500, 28, 34, 0)])
    part(b, "J1", [("ALPHA", 1300, 500, 50, 50, 24 if through else 0)])
    return b


def radial(count):
    # 自定的 0.5 mm 节距四边教学封装。每脚向外各接一个两端元件，再到排针。
    board = empty(count)
    chip = []
    for side, (dx, dy) in enumerate(((1, 0), (0, 1), (-1, 0), (0, -1))):
        socket = []
        for j in range(8):
            off = (j-3.5)*19.685

            def pad(n, r, drill=0):
                x = 1000+r*dx+off*dy
                y = 1000+r*dy+off*dx
                size = (13, 13) if drill else ((22, 10) if dx else (10, 22))
                return (n, x, y, *size, drill)

            k = 8*side+j+1
            near, far = f"内{k}", f"外{k}"
            chip.append(pad(near, 120))
            part(board, ("R" if k%2 else "C")+str(k), [pad(near, 240), pad(far, 300)])
            socket.append(pad(far, 440, 7))
        part(board, f"J{side+1}", socket)
    part(board, "U1", [*chip, ("", 1000, 1000, 80, 80, 0)])
    return board


class PracticeTests(unittest.TestCase):
    def test_dense_multiple_packages(self):
        for count in (4, 6, 8):
            b = radial(count)
            before = deepcopy(b)
            nets = ledger(b)
            self.assertEqual((len(b["components"]), len(nets)), (37, 64))
            p = plan(b, nets, width_mil=6, pairs=[("内1", "内2")])
            self.assertEqual(p, json.loads(json.dumps(p)))
            self.assertEqual(p["nets"][:2], ["内1", "内2"])
            self.assertEqual(p["summary"]["pairs"][0]["added_skew_mm"], 0)
            self.assertEqual(p["summary"]["tracks"], 64)
            self.assertEqual(p["summary"]["vias"], 0)
            self.assertTrue(p["summary"]["complete"])
            after = preview(b, p)
            self.assertNotIn("drc", after)
            self.assertTrue(connectivity(after, nets)["ok"])
            self.assertEqual(spacing(after), [])
            self.assertEqual(b, before)
            self.assertEqual(plan(after, nets)["ops"], [])

    def test_disjoint_layer_obstacles(self):
        for count in (4, 6, 8):
            b = simple(count)
            target = 15+count-3
            layers = [r["id"] for r in b["layers"] if r["id"] != target]
            wall = dict(layers=layers, box=[500, 0, 700, 2000])
            proposal = plan(b, ledger(b), obstacles=[wall])
            self.assertEqual(proposal["summary"]["vias"], 2)
            self.assertEqual({o["layer"] for o in proposal["ops"] if o["kind"] == "line"}, {1, target})
            after = preview(b, proposal)
            self.assertTrue(connectivity(after, ledger(b))["ok"])
            self.assertFalse(spacing(after))
            self.assertTrue(all(v["x"] < 500 or v["x"] > 700 for v in after["vias"]))

    def test_through_pad_avoids_second_via(self):
        b = simple(6, True)
        p = plan(b, ledger(b), obstacles=[dict(layers=[1], box=[610, 0, 630, 2000])])
        self.assertEqual(p["summary"]["vias"], 1)
        self.assertTrue(connectivity(preview(b, p), ledger(b))["ok"])

    def test_crossing_copper_per_layer(self):
        b = simple()
        part(b, "J2", [("B", 700, 80, 45, 45, 18), ("B", 700, 1920, 45, 45, 18)])
        b["lines"].append(dict(id="base", net="B", start=[700, 80], end=[700, 1920],
                               width=10, layer=16, locked=True))
        p = plan(b, ledger(b))
        self.assertEqual((p["summary"]["tracks"], p["summary"]["vias"]), (1, 0))
        self.assertEqual(preview(b, p)["lines"][0], b["lines"][0])

    def test_no_via_in_pad_or_other_layer_block(self):
        b = simple()
        obstacles = [dict(layers=[1], box=[500, 0, 700, 2000]),
                     dict(layers=[2], box=[0, 0, 2000, 2000])]
        with self.assertRaises(Refusal):
            plan(b, ledger(b), obstacles=obstacles, routing_layers=[1, 15])
        p = plan(b, ledger(b), obstacles=obstacles[:1])
        for v in preview(b, p)["vias"]:
            self.assertGreater(min(abs(v["x"]-200), abs(v["x"]-1300))+abs(v["y"]-500), 26)

    def test_remaining_and_stage(self):
        b = simple()
        part(b, "J2", [("B", 200, 1200, 28, 28, 0), ("B", 1300, 1200, 28, 28, 0)])
        nets = ledger(b)
        p = plan(b, nets, selected=["B"], budget=50000)
        self.assertFalse(p["summary"]["complete"])
        self.assertEqual(p["summary"]["remaining"], ["ALPHA"])
        self.assertEqual(p["summary"]["unselected"], ["ALPHA"])
        stage = preview(b, p)
        second = plan(stage, nets)
        self.assertEqual(second["nets"], ["ALPHA"])
        self.assertTrue(second["summary"]["complete"])
        self.assertTrue(connectivity(preview(stage, second), nets)["ok"])

    def test_partial_rollback_and_budget(self):
        b = simple()
        part(b, "J2", [("B", 200, 1200, 28, 28, 0), ("B", 1300, 1200, 28, 28, 0)])
        part(b, "J3", [("ALPHA", 350, 500, 28, 28, 0)])
        nets = ledger(b)
        kwargs = dict(selected=["B", "ALPHA"], budget=2)
        with self.assertRaisesRegex(Refusal, "上限"):
            plan(b, nets, **kwargs)
        p = plan(b, nets, allow_partial=True, **kwargs)
        self.assertEqual([s["net"] for s in p["ops"]], ["B"])
        self.assertIn("ALPHA", p["summary"]["failed"])
        self.assertEqual(p["summary"]["remaining"], ["ALPHA"])
        self.assertFalse(p["summary"]["complete"])

    def test_nc_is_not_a_route(self):
        b = simple()
        part(b, "X1", [("", 600, 500, 140, 90, 0)])
        p = plan(b, ledger(b))
        self.assertGreater(p["summary"]["tracks"], 1)
        self.assertTrue(all(s["net"] == "ALPHA" for s in p["ops"]))
        self.assertFalse(spacing(preview(b, p)))

    def test_complete_netlist_locked_layer_and_geometry(self):
        b = simple()
        with self.assertRaises(Refusal):
            plan(b, {"ALPHA": ["U1.1"]})
        for change in (lambda b: b["layers"][2].update(locked=True),
                       lambda b: b["layers"][3].update(type="PLANE"),
                       lambda b: b["frames"][0].update(source=[1, 2]),
                       lambda b: b["components"][0]["pads"][0].update(x=3),
                       lambda b: b["components"][0]["pads"][0].update(drill=["SLOT", 8, 12]),
                       lambda b: b["components"][0]["pads"][0].update(net="UNLISTED"),
                       lambda b: b["rule"]["via"]["viaSize"]["form"].update(viaOuterdiameterDefault=0.2)):
            altered = deepcopy(b)
            change(altered)
            with self.assertRaises(Refusal):
                plan(altered, ledger(b))
        for kwargs in (dict(budget=0), dict(selected=["ALPHA", "ALPHA"]), dict(width_mil=4),
                       dict(obstacles=[dict(layers=[99], box=[1, 1, 100, 100])])):
            with self.assertRaises(Refusal):
                plan(b, ledger(b), **kwargs)

    def test_split_ground_then_reuse_via(self):
        b = empty(8)
        for i, x in enumerate((200, 650, 1300)):
            part(b, f"C{i}", [("GND", x, 500, 32, 28, 0)])
        nets = ledger(b)
        obstacles = [dict(layers=[1], box=[x, 0, x+50, 2000]) for x in (400, 800)]
        initial = plan(b, nets, selected=["GND"], targets={"GND": ["C0.1", "C1.1"]}, obstacles=obstacles)
        self.assertEqual(initial["summary"]["remaining"], ["GND"])
        self.assertFalse(initial["summary"]["complete"])
        self.assertEqual(initial["summary"]["vias"], 2)
        stage = preview(b, initial)
        tail = plan(stage, nets, selected=["GND"], targets={"GND": ["C1.1", "C2.1"]}, obstacles=obstacles)
        self.assertEqual(tail["summary"]["vias"], 1)
        self.assertTrue(tail["summary"]["complete"])
        self.assertTrue(connectivity(preview(stage, tail), nets)["ok"])

    def test_reopened_contract(self):
        from src.routing.practice_route import validate_result
        b = simple(8)
        nets = ledger(b)
        boxes = [dict(layers=[1], box=[400, 0, 500, 2000])]
        p = plan(b, nets, obstacles=boxes)
        after = preview(b, p)
        with self.assertRaisesRegex(Refusal, "DRC"):
            validate_result(b, after, nets, p, obstacles=boxes)
        stage = validate_result(b, after, nets, p, obstacles=boxes, require_drc=False)
        self.assertFalse(stage["native_pass"])
        # 合成一个回执，只核对验收分支。此读数不来自软件。
        after["drc"] = dict(groups=[], issues=[], **{"pass": True})
        self.assertTrue(validate_result(b, after, nets, p, obstacles=boxes)["native_pass"])
        for mutate in (lambda a: a["vias"][0].update(hole=14), lambda a: a["lines"][1].update(layer=2),
                       lambda a: a["lines"].pop(), lambda a: a["components"][0].update(locked=False),
                       lambda a: a["rule"].update(name="other"), lambda a: a["drc"].update(issues=[{}])):
            damaged = deepcopy(after)
            mutate(damaged)
            with self.assertRaises(Refusal):
                validate_result(b, damaged, nets, p, obstacles=boxes)
        with self.assertRaisesRegex(Refusal, "禁行区"):
            validate_result(b, after, nets, p, obstacles=boxes+[dict(layers=[2], box=[0, 0, 2000, 2000])])

    def test_ground_power_and_pair(self):
        b = empty(6)
        for i in range(32):
            x = 100+95*(i%16)
            y = 260+600*(i//16)
            part(b, f"C{i}", [("GND", x, y, 25, 18, 0), ("VCC", x, y+100, 25, 18, 0)])
        for endpoint in (1, 2):
            part(b, f"J{endpoint}", [(n, 200+1200*(endpoint-1), 1300+60*j, 25, 24, 0)
                                     for j, n in enumerate(("DP", "DM"))])
        nets = ledger(b)
        p = plan(b, nets, pairs=[["DP","DM"]])
        self.assertEqual(p["nets"][:2], ["DP", "DM"])
        self.assertTrue(p["summary"]["complete"])
        self.assertTrue(connectivity(preview(b, p), nets)["ok"])

    def test_rolls_back_failed_multiterminal_route(self):
        b = simple()
        part(b, "J2", [("B", 200, 1200, 28, 28, 0), ("B", 400, 1200, 28, 28, 0)])
        part(b, "J3", [("ALPHA", 250, 500, 28, 28, 0)])
        p = plan(b, ledger(b), selected=["ALPHA", "B"], allow_partial=True,
                 obstacles=[dict(layers=[1,2,15,16], box=[900, 0, 1000, 2000])])
        self.assertFalse(p["summary"]["complete"])
        self.assertIn("ALPHA", p["summary"]["failed"])
        self.assertEqual([o["net"] for o in p["ops"]], ["B"])

    def test_exact_existing_anchor_and_locked_line(self):
        b = simple()
        b["lines"] = [dict(id="l0", net="ALPHA", layer=1, width=10, start=[200, 500],
                           end=[490.123456789, 500], locked=False)]
        p = plan(b, ledger(b))
        self.assertEqual(len(p["ops"]), 1)
        self.assertIn([490.123456789, 500], [p["ops"][0]["start"], p["ops"][0]["end"]])
        b["lines"][0]["locked"] = True
        with self.assertRaisesRegex(Refusal, "锁定"):
            plan(b, ledger(b))

    def test_hole_and_overlap_refusal(self):
        b = simple()
        b["vias"].append(dict(id="existing", x=200, y=500, hole=13, diameter=25, type=0, blind="",
                              locked=False, layer=12, net="ALPHA"))
        with self.assertRaisesRegex(Refusal, "净距"):
            plan(b, ledger(b))
        b["vias"][0].update(x=320, blind="inner")
        with self.assertRaisesRegex(Refusal, "未识别"):
            plan(b, ledger(b))

    def test_foreign_copper_gap_exact_boundary(self):
        b = simple()
        part(b, "C3", [("", 700, 535, 100, 48, 0)])
        p = plan(b, ledger(b))
        self.assertEqual(len(p["ops"]), 1)
        b["components"][-1]["pads"][0]["y"] -= .1
        p = plan(b, ledger(b))
        self.assertGreater(len(p["ops"]), 1)
        self.assertEqual(spacing(preview(b, p)), [])
