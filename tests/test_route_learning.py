"""仅用脱敏读数和几何任务，不打开编辑器。"""
from copy import deepcopy
from itertools import product
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.train_routes import TRAIN, TEST, BLIND, generated, oracle, fingerprint, evaluate
from src.eda.client import Refusal, load
from src.learning.route_rank import MODEL, fit, scorer
from src.pcb.actions import line, rules
from src.routing.learned import BUDGET, geometry, plan, validate_proposal, validate_reopened
from src.routing.search import candidates, compatible, cost, legal, solve

ROOT = Path(__file__).resolve().parents[1]
BLOCK = [[278, -345, 320, -305]]
WALL = [[10, -290, 590, -280]]


class RouteTests(unittest.TestCase):
    def setUp(self):
        sample = load(ROOT / "examples/case04/2mA.json")
        self.saved = sample["board"]
        self.board = dict(self.saved, lines=[])
        self.spec = sample["spec"]

    def after(self, ops):
        return dict(self.board, lines=[dict(s, locked=False, id=str(i)) for i, s in enumerate(ops)])

    def test_real_readings_and_repeatability(self):
        original = deepcopy(self.board)
        result = plan(self.board, self.spec)
        self.assertEqual(original, self.board)
        self.assertEqual(result, plan(self.board, self.spec))
        summary = result["summary"]
        self.assertEqual(summary["length_mm"], 14.843751)
        self.assertEqual((summary["tracks"], summary["bends"]), (5, 2))
        self.assertLessEqual(summary["examined"], 3 * BUDGET)
        self.assertTrue(all(n > 1 for n in summary["candidates"].values()))
        self.assertEqual(summary["length_mm"], validate_reopened(self.after(result["ops"]), self.spec, result["ops"]))
        with self.assertRaises(Refusal):
            plan(self.saved, self.spec)

    def test_untrusted_explanations_and_selected_strategy(self):
        result = plan(self.board, self.spec)
        length = validate_proposal(self.board, self.spec, result)
        self.assertEqual(length, result["summary"]["length_mm"])
        for key, value in (("selected", "trained"), ("examined", 0), ("budget", True)):
            altered = deepcopy(result)
            altered["summary"][key] = value
            with self.assertRaises(Refusal):
                validate_proposal(self.board, self.spec, altered)
        for field, value in (("points", []), ("length_mm", float("nan")), ("bends", True), ("score", 1000)):
            altered = deepcopy(result)
            altered["summary"]["nets"]["VPLUS"][field] = value
            with self.assertRaises(Refusal):
                validate_proposal(self.board, self.spec, altered)
        with self.assertRaises(Refusal):
            validate_proposal(self.board, self.spec, result, obstacles=BLOCK)

    def test_detour_or_refuse(self):
        direct = plan(self.board, self.spec)
        detour = plan(self.board, self.spec, obstacles=BLOCK)
        self.assertGreater(detour["summary"]["length_mm"], direct["summary"]["length_mm"])
        self.assertEqual(validate_reopened(self.after(detour["ops"]), self.spec, detour["ops"], obstacles=BLOCK),
                         detour["summary"]["length_mm"])
        with self.assertRaises(Refusal):
            validate_reopened(self.after(direct["ops"]), self.spec, direct["ops"], obstacles=BLOCK)
        with self.assertRaisesRegex(Refusal, "保留原版"):
            plan(self.board, self.spec, obstacles=WALL)

    def test_no_weight_overrides_blocking(self):
        with patch("src.routing.learned.scorer", return_value=lambda p: -1000*p.features[3]):
            with self.assertRaises(Refusal):
                plan(self.board, self.spec, obstacles=WALL)

    def test_invalid_snapshot(self):
        for changes in (dict(keepouts=[{}]), dict(vias=[{}]), dict(standalone=[{}]),
                        dict(count=4), dict(unit="mm"), dict(frames=[]), dict(rule={})):
            with self.subTest(changes=changes), self.assertRaises(Refusal):
                plan(dict(self.board, **changes), self.spec)
        for target, key, value in [(self.board["layers"][0], "locked", True),
                                   (self.board["components"][0], "locked", False),
                                   (self.board["components"][0]["pads"][0], "net", "VPLUS"),
                                   (self.board["components"][0]["pads"][0], "shape", ["unknown", 10, 10])]:
            with patch.dict(target, {key: value}), self.assertRaises(Refusal):
                plan(self.board, self.spec)

    def test_no_nonfinite_or_excessive_obstacles(self):
        for item in (None, [[0, -5, 4, -4]], [[300, -50, 200, -35]], [[1, -2, float("nan"), -1]],
                     [[True, -5, 4, -4]], BLOCK * 17):
            with self.subTest(obstacles=item), self.assertRaises(Refusal):
                plan(self.board, self.spec, obstacles=item)

    def test_compare_exact_operations(self):
        ops = plan(self.board, self.spec)["ops"]
        for change in ({"layer": 2}, {"locked": True}, {"width": ops[0]["width"] + 1}, {"net": "GND"}):
            after = self.after(ops)
            after["lines"][0].update(change)
            with self.assertRaises(Refusal):
                validate_reopened(after, self.spec, ops)
        with self.assertRaises(Refusal):
            validate_reopened(self.after(ops + ops[:1]), self.spec, ops)

    def test_forged_plan(self):
        ops = plan(self.board, self.spec)["ops"]
        for replacement in (dict(net="not-allowed"), dict(layer=2), dict(width=1),
                            dict(end=[150, -295]), dict(kind="move")):
            tampered = [dict(ops[0], **replacement), *ops[1:]]
            with self.assertRaises(Refusal):
                validate_reopened(self.after(tampered), self.spec, tampered)
        # 在板框外绕行和从异网焊盘中穿越都必须拒绝，即使重读值与伪造的计划相同。
        for y in (-559, -135):
            a, b = (229.7, -325), (366.5, -325)
            points = [a, (a[0], y), (b[0], y), b]
            detour = [line("LED_A", u, v, rules(self.board)["width"]) for u, v in zip(points, points[1:])]
            tampered = [s for s in ops if s["net"] != "LED_A"] + detour
            with self.assertRaises(Refusal):
                validate_reopened(self.after(tampered), self.spec, tampered)

    def test_reject_same_net_shortcuts_even_with_unchanged_endpoints(self):
        ops = [s for s in plan(self.board, self.spec)["ops"] if s["net"] != "LED_A"]
        for nodes, reason in [
            ([(310, -325), (295, -325)], "相邻线段回折"),
            ([(310, -325), (310, -385), (280, -385), (280, -325)], "非相邻同网"),
            ([(310, -325), (310, -335), (270, -335), (270, -365), (366.5, -365)], "非相邻同网")
        ]:
            points = [(229.7, -325), *nodes, (366.5, -325)]
            changed = ops + [line("LED_A", a, b, 10) for a, b in zip(points, points[1:])]
            with self.subTest(points=points), self.assertRaisesRegex(Refusal, reason):
                validate_reopened(self.after(changed), self.spec, changed)

    def test_pad_and_drill_edges_use_their_own_rules(self):
        for kind, threshold in (("SMD Pad", 150.75), ("TH Pad", 99.55), ("Hole", 115.315)):
            board = deepcopy(self.board)
            table = next(v for v in board["rule"]["spacing"].values() if v.get("isSetDefault"))
            i, j = sorted(table["row"].index(x) for x in (kind, "Board Outline"))
            data = table["tables"]["1"]["content"]
            data[j][i] = threshold * .0254
            self.assertTrue(plan(board, self.spec)["ops"])
            for mm in ((threshold + .01) * .0254, float("nan"), -1):
                data[j][i] = mm
                with self.subTest(kind=kind, mm=mm), self.assertRaises(Refusal):
                    plan(board, self.spec)

    def test_node_budget(self):
        task = geometry(self.board, self.spec, ())
        rows = candidates(task)
        self.assertEqual(solve(task, rows, scorer(), 2), (None, 2))
        for limit in (0, -1, True, 4097):
            with self.assertRaises(Refusal):
                solve(task, rows, scorer(), limit)

    def test_verify_training_signal(self):
        vectors = [(1.0, 0, 0, 0, 0), (0.3, 0.2, 0, 0, 0)]
        self.assertEqual(fit(vectors), fit(vectors))
        self.assertGreater(fit(vectors)["weights"][0], 0)
        self.assertLess(fit([tuple(-x for x in row) for row in vectors])["weights"][0], 0)
        model = load(MODEL)
        for weights in ([float("nan")]*5, [0], [True]*5):
            with self.assertRaises(Refusal):
                scorer(dict(model, weights=weights))

    def test_disjoint_families(self):
        all_groups = TRAIN + TEST + BLIND
        self.assertEqual(len({g[0] for g in all_groups}), len(all_groups))
        fingerprints = [fingerprint(task) for group in all_groups for _, task in generated(*group)]
        self.assertEqual(len(set(fingerprints)), len(fingerprints))
        self.assertNotIn(fingerprint(geometry(self.board, self.spec, ())), fingerprints)

    def test_reference_against_full_enumeration(self):
        for _, task in generated("nested", 505, 3):
            rows = candidates(task)
            valid = [tuple(p for p in row if legal(task, p)) for row in rows]
            costs = [cost((a, b)) for a, b in product(*valid) if compatible(task, a, b)]
            found = oracle(task, rows)
            self.assertEqual(cost(found) if found else None, min(costs, default=None))

    def test_learned_can_lose_and_win(self):
        # 保留首次盲测两道反例。额外预算有时比学习排序更有效。
        tasks = load(ROOT / "reports/route_learning/tasks.json")["blind"]
        for name, task in (pair for group in BLIND for pair in generated(*group) if pair[0] in ("nested-06", "split-13")):
            self.assertEqual(evaluate(task, scorer())["methods"]["combined"]["selected"], "trained")
        win, loss = tasks["nested-06"]["methods"], tasks["split-13"]["methods"]
        self.assertLess(win["trained"]["cost"], win["fixed"]["cost"])
        self.assertGreater(loss["trained"]["cost"], loss["fixed24"]["cost"])
