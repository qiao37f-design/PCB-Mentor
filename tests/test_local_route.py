"""离线重建实际铜几何。模拟读回只用于校验拒绝条件，不作为实机验收。"""
from copy import deepcopy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from src.eda.client import Refusal, load
from src.geometry.contact import line_box
from src.pcb.actions import pins, rules
from src.routing.local_route import plan, validate_result

ROOT = Path(__file__).resolve().parents[1]
BOX = [[320, -717, 340, -699]]


def sample(name="case03/F3"):
    return load(ROOT / "examples" / (name + ".json"))["board"]


def ledger(board):
    return {net: sorted(k for k, p in pins(board).items() if p["net"] == net) for net in board["nets"]}


def simulated(board, proposal):
    result = deepcopy(board)
    for i, op in enumerate(proposal["ops"]):
        s = dict(op, id=f"test-{i}", locked=False)
        s.pop("kind")
        result["lines"].append(s)
    result["drc"] = {"pass": True, "issues": [], "groups": []}
    return result


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.board = sample()
        self.nets = ledger(self.board)

    def test_only_extend_free_tip(self):
        p = plan(self.board, self.nets)
        self.assertEqual(p, json.loads(json.dumps(p)))
        self.assertEqual(self.board, sample())
        self.assertEqual(p["nets"], ["BUS_B"])
        self.assertEqual(p["ops"], [dict(kind="line", layer=1, net="BUS_B", width=10,
                                         start=[329.7, -670], end=[329.7, -755])])
        self.assertEqual(p["summary"]["added_mm"], 2.159)
        self.assertEqual(plan(self.board, self.nets, assist=True)["summary"]["ranked"], 0)
        finished = simulated(self.board, p)
        s = finished["lines"][-1]
        s["start"], s["end"] = s["end"], s["start"]
        finished["lines"].reverse()
        self.assertTrue(validate_result(self.board, finished, self.nets, p)["ok"])

    def test_no_identity_or_coordinate_shortcut(self):
        self.board["nets"] = ["BUS_A", "返回线"]
        for x in self.board["lines"] + list(pins(self.board).values()):
            if x["net"] == "BUS_B":
                x["net"] = "返回线"
        self.board["lines"][-1]["end"][1] += 11
        self.board["components"][-1]["ref"] = "XT4"
        p = plan(self.board, ledger(self.board))
        self.assertEqual(p["nets"], ["返回线"])
        self.assertEqual(p["ops"][0]["start"], [329.7, -659])

    def test_three_unrouted_nets(self):
        for name in ("case04/2mA", "case04/4mA"):
            b = sample(name)
            b["lines"] = []
            nets = ledger(b)
            for boxes in ([], [[278, -345, 320, -305]]):
                p = plan(b, nets, obstacles=boxes)
                self.assertEqual(p["nets"], sorted(nets))
                self.assertTrue(validate_result(b, simulated(b, p), nets, p, obstacles=boxes)["ok"])

    def test_multiple_pads_per_net(self):
        self.board["lines"] = []
        p = plan(self.board, self.nets)
        self.assertEqual(p["nets"], sorted(self.nets))
        self.assertTrue(validate_result(self.board, simulated(self.board, p), self.nets, p)["ok"])

    def test_detour(self):
        p = plan(self.board, self.nets, obstacles=BOX)
        self.assertGreater(p["summary"]["expanded"], 1)
        self.assertEqual(p, plan(self.board, self.nets, obstacles=BOX))
        for s in p["ops"]:
            self.assertGreaterEqual(line_box(s["start"], s["end"], BOX[0])-s["width"]/2,
                                    rules(self.board)["clearance"])
        self.assertTrue(validate_result(self.board, simulated(self.board, p), self.nets, p, obstacles=BOX)["ok"])
        with self.assertRaises(Refusal):
            validate_result(self.board, simulated(self.board, p), self.nets, p)

    def test_full_barrier_and_budget(self):
        with self.assertRaisesRegex(Refusal, "BUS_B.*禁行矩形"):
            plan(self.board, self.nets, obstacles=[[1, -710, 599, -708]])
        with patch("src.routing.local_route.BUDGET", 1), self.assertRaisesRegex(Refusal, "上限"):
            plan(self.board, self.nets, obstacles=BOX)

    def test_incomplete_or_unsupported(self):
        for field in ("arcs", "fills", "keepouts", "vias", "polylines", "pours", "poured", "standalone"):
            with self.subTest(field=field), self.assertRaisesRegex(Refusal, field):
                plan(dict(self.board, **{field: [{}]}), self.nets)
        for board in (dict(self.board, count=4), dict(self.board, frames=[]),
                      dict(self.board, rule={}), dict(self.board, padCount=4), sample("case03/repair")):
            with self.assertRaises(Refusal):
                plan(board, self.nets)
        self.board["lines"][-1]["locked"] = True
        with self.assertRaisesRegex(Refusal, "锁定"):
            plan(self.board, self.nets)

    def test_invalid_nets(self):
        for name in ("a\n", "b\u202e", "c"*65):
            board = deepcopy(self.board)
            board["nets"] = ["BUS_A", name]
            for row in list(pins(board).values())+board["lines"]:
                if row["net"] == "BUS_B":
                    row["net"] = name
            with self.assertRaises(Refusal):
                plan(board, ledger(board))
        with self.assertRaises(Refusal):
            plan(self.board, dict(self.nets, BUS_B=["R3.2"]))

    def test_invalid_spacing_width_or_obstacle(self):
        for box in ([0, -72, 50, -60], [True, -70, 50, -60], [1, -80, 40, float("nan")], [50, -70, 3, -60]):
            with self.assertRaises(Refusal):
                plan(self.board, self.nets, obstacles=[box])
        table = next(t for t in self.board["rule"]["spacing"].values() if t["isSetDefault"])
        table["tables"]["1"]["content"][1][0] = float("nan")
        with self.assertRaisesRegex(Refusal, "间距"):
            plan(self.board, self.nets)

    def test_original_copper_and_rules_immutable(self):
        p = plan(self.board, self.nets)
        for tamper in (lambda b: b["lines"].pop(0), lambda b: b["rule"].update(name="other"),
                       lambda b: b["lines"][0].update(locked=True), lambda b: b["components"][0].update(x=200),
                       lambda b: b["lines"][-1].update(width=8), lambda b: b["lines"][-1].update(net="BUS_A"),
                       lambda b: b["lines"].append(dict(b["lines"][-1], id="extra")),
                       lambda b: b["lines"][-1].update(end=[329.7, -754]),
                       lambda b: b["drc"].update(issues=[{}]), lambda b: b.pop("drc")):
            after = simulated(self.board, p)
            tamper(after)
            with self.assertRaises(Refusal):
                validate_result(self.board, after, self.nets, p)
        with self.assertRaises(Refusal):
            validate_result(self.board, sample("case03/repair"), self.nets, p)

    def test_extra_branch_and_claims_replayed(self):
        for key in ("ops", "summary"):
            p = plan(self.board, self.nets)
            if key == "ops":
                p["ops"].append(dict(p["ops"][0], end=[369.7, -670]))
            else:
                p["summary"]["added_mm"] = 0
            with self.assertRaisesRegex(Refusal, "提案"):
                validate_result(self.board, simulated(self.board, p), self.nets, p)
