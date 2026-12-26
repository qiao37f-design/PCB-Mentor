import unittest
from src.eda.client import load, Refusal
from src.eda.flow import HOME
from src.optimization.reference import prepare
from src.pcb.actions import validate


class TestPatchPermissions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n = load(HOME / "examples/case05/eight.json")
        cls.g = load(HOME / "examples/case05/gap.json")
        cls.r = load(HOME / "examples/case05/repair.json")
        cls.op, cls.grant = prepare(cls.n, cls.g)

    def test_single_patch(self):
        self.assertTrue(validate(self.g["board"], [self.op], self.grant))

    def test_replay_same_or_repaired(self):
        with self.assertRaises(Refusal):
            prepare(self.n, self.n)
        with self.assertRaises(Refusal):
            prepare(self.n, self.r)

    def test_validate_violations(self):
        base_op, base_grant = self.op, self.grant
        board = self.g["board"]

        bad_net = {**base_op, "net": "VCC"}
        with self.assertRaises(Refusal):
            validate(board, [bad_net], base_grant)

        bad_box = {**base_op, "box": [1190, -603, 1280, -525]}
        with self.assertRaises(Refusal):
            validate(board, [bad_box], base_grant)

        bad_layer = {**base_op, "layer": 14}
        with self.assertRaises(Refusal):
            validate(board, [bad_layer], base_grant)

        bad_width = {**base_op, "width": 1}
        with self.assertRaises(Refusal):
            validate(board, [bad_width], base_grant)

        with self.assertRaises(Refusal):
            validate(board, [dict(base_op,width=False)], base_grant)

        bad_grant_id = {**base_grant, "ground_ids": [9999]}
        with self.assertRaises(Refusal):
            validate(board, [base_op], bad_grant_id)

        with self.assertRaises(Refusal):
            validate(board, [base_op, base_op], base_grant)

        bad_grant_kinds = {**base_grant, "kinds": ["patch-reference", "other"]}
        with self.assertRaises(Refusal):
            validate(board, [base_op], bad_grant_kinds)

        init_grant = {**base_grant, "init": True}
        with self.assertRaises(Refusal):
            validate(board, [base_op], init_grant)
