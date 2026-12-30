"""纯 Python 交叉核查。真实 Rust 构建及求解另由 scripts/check_practice_grid.py 实测。"""
from copy import deepcopy
import unittest

from src.eda.client import Refusal
from src.routing.practice_grid import prepare, verify
from tests.test_practice_route import ledger, part, simple


class GridTest(unittest.TestCase):
    def setUp(self):
        self.board = simple()
        self.nets = ledger(self.board)
        self.request = prepare(self.board, self.nets)
        self.reply = b"N 1 276 1\nL 0 200 1500 1300 1500\n"

    def test_anonymous_round_trip(self):
        before = deepcopy(self.board)
        self.assertTrue(self.request.data.startswith(b"PMGRID1 "))
        for key in (b"ALPHA", b"pad-", b"U1", b"J1", b"mil", b"part-"):
            self.assertNotIn(key, self.request.data)
        out = verify(self.board, self.nets, self.request, self.reply)
        self.assertEqual((out["connected"], out["added_mm"], out["vias"]), (1, 27.94, 0))
        self.assertTrue(out["complete"])
        self.assertFalse(out["written"] or out["native_drc"])
        self.assertEqual(self.board, before)

    def test_failures_do_not_return_fragments(self):
        out = verify(self.board, self.nets, self.request, b"F 1 55 1\n")
        self.assertFalse(out["complete"])
        self.assertEqual(out["failed"], {"ALPHA": [self.nets["ALPHA"][1]]})
        self.assertEqual(out["by_net"], {})

    def test_guide_and_allowed_layers(self):
        part(self.board, "R2", [("B", 200, 800, 30, 30, 0), ("B", 1200, 800, 30, 30, 0)])
        nets = ledger(self.board)
        prepare(self.board, nets, selected=["B", "ALPHA"], follows={"ALPHA":"B"})
        with self.assertRaises(Refusal):
            prepare(self.board, nets, selected=["ALPHA", "B"], follows={"ALPHA":"B"})
        with self.assertRaises(Refusal):
            prepare(self.board, nets, terminals={"U1.1":[2]})
        with self.assertRaises(Refusal):
            prepare(self.board, nets, paths={"B":{"layers":[2]}})

    def test_only_allowed_footprint_entry(self):
        b = simple(4, through=True)
        q = prepare(b, self.nets, terminals={"J1.1":[16]})
        with self.assertRaises(Refusal):
            verify(b, self.nets, q, self.reply)
        reply = b"N 1 346 3\nL 0 200 1500 604 1500\nV 604 1500\nL 2 604 1500 1300 1500\n"
        self.assertEqual(verify(b, self.nets, q, reply)["vias"], 1)

    def test_changed_data(self):
        b = deepcopy(self.board)
        b["components"][0]["pads"][0]["x"] += .001
        with self.assertRaises(Refusal):
            verify(b, self.nets, self.request, self.reply)
        with self.assertRaises(Refusal):
            verify(self.board, {"ALPHA":["J1.1"]}, self.request, self.reply)

    def test_bad_policies(self):
        examples = [dict(pitch=0), dict(budget=True), dict(hole=24, diameter=23), dict(hole=1),
                    dict(selected=[]), dict(selected=["ALPHA"]*2), dict(paths={"ALPHA":{"layers":[1,8]}}),
                    dict(paths={"ALPHA":{"width_mil":4}}), dict(paths={"ALPHA":{"foreign":1}}),
                    dict(paths={"ALPHA":{"via_cost":-5}}), dict(paths={"ALPHA":{"via_cost":True}}),
                    dict(paths={"ALPHA":{"layers":[1], "prefer":[2]}}), dict(selected="ALPHA")]
        for kwargs in examples:
            with self.subTest(kwargs=kwargs), self.assertRaises(Refusal):
                prepare(self.board, self.nets, **kwargs)

    def test_malformed_and_misleading_replies(self):
        values = [b"", b"F 1 10 0", b"F 1 10 1 1", b"N 1 1 0", self.reply + b"extra",
                  self.reply.replace(b"L 0", b"L -1"), self.reply.replace(b"N 1", b"N 7"),
                  self.reply.replace(b"1300", b"1299"), self.reply.replace(b"1300", b"2096"),
                  self.reply.replace(b"1300", b"NaN"), self.reply.replace(b"1300", b"200"),
                  self.reply.replace(b"1300", b"840"), self.reply.replace(b"276", b"9999999"),
                  b"N 1 1 1\nL 0 200 1500 1300 1504",
                  b"N 1 1 2\nL 0 200 1500 1300 1500\nV 1700 1500",
                  b"N 1 1 2\nL 0 200 1500 1300 1500\nL 0 200 1500 1300 1500"]
        for reply in values:
            with self.subTest(reply=reply), self.assertRaises(Refusal):
                verify(self.board, self.nets, self.request, reply)

    def test_real_gap_and_work_area(self):
        q = prepare(self.board, self.nets,
                    obstacles=[dict(layers=[1], box=[700, 300, 850, 750])])
        with self.assertRaises(Refusal):
            verify(self.board, self.nets, q, self.reply)
        b = deepcopy(self.board)
        part(b, "NC1", [("", 600, 500, 15, 26, 0)])
        q = prepare(b, self.nets)
        with self.assertRaises(Refusal):
            verify(b, self.nets, q, self.reply)

    def test_off_grid_origin(self):
        b = deepcopy(self.board)
        for c in b["components"]:
            for p in c["pads"]:
                p["x"] += 13.25
                p["y"] -= 2200.5
        b["frames"][0]["source"] = [13.25, -2200.5, "L", 2013.25, -2200.5, 2013.25, -200.5,
                                     13.25, -200.5, 13.25, -2200.5]
        out = verify(b, self.nets, prepare(b, self.nets), self.reply)
        self.assertEqual(out["by_net"]["ALPHA"][0]["start"], [213.25, -1700.5])


if __name__ == "__main__":
    unittest.main()
