"""线段精确重数和旧铜保护，含四种方向、一个分支点及故意错误。"""
import unittest
from copy import deepcopy

from src.eda.client import Refusal
from src.pcb.actions import line
from src.routing.practice_identity import compare_segments, verify_additions


def piece(a, b, **changes):
    return {**line("A", a, b, 10), **changes}


class SplitTests(unittest.TestCase):
    def test_split_and_reversal(self):
        for x,y in ((0, 1), (1, 0), (1, -1), (1, 1)):
            for k in (-1, 1):
                q = (x*k, y*k)
                end = (x*k*3, y*k*3)
                expected = [piece((0,0), end)]
                actual = [piece(q,(0,0)), piece(end,q)]
                self.assertEqual(compare_segments(expected, actual)["splits"], 1)
                self.assertTrue(compare_segments(expected, [piece(end,(0,0))])["exact"])

    def test_gap_overlap_and_net(self):
        old = [piece((0,0), (10,0))]
        for new in [[], [*old,*old], [piece((0,0),(4,0)), piece((4.000000001,0),(10,0))],
                    [piece((0,0),(6,0)), piece((4,0),(10,0))],
                    [piece((0,0),(5,0),width=9), piece((5,0),(10,0))],
                    [piece((0,1),(10,1))], [piece((0,0),(10,0),net="B")],
                    [piece((0,0),(10,0),layer=2)], [piece((0,0),(10,0),width=10.001)]]:
            with self.subTest(new=new), self.assertRaises(Refusal):
                compare_segments(old, new)

    def test_junction_must_remain(self):
        a = [piece((0,0),(5,5)), piece((5,5),(10,10))]
        with self.assertRaises(Refusal):
            compare_segments(a,[piece((0,0),(10,10))])
        with self.assertRaises(Refusal):
            compare_segments(a,[piece((0,0),(6,6)), piece((6,6),(10,10))])

    def test_corrupt_data(self):
        for change in [dict(width=True), dict(width=float("inf")), dict(start=(1,1)),
                       dict(end=[0,0]), dict(layer=False), dict(net=""), dict(end=[1])]:
            with self.subTest(change=change), self.assertRaises(Refusal):
                op = dict(piece((0,0),(10,0)),**change)
                compare_segments([op],[op])

    def test_old_ids_and_via(self):
        before = dict(lines=[piece((0,0),(10,0),id="1",locked=False)],vias=[])
        prior = deepcopy(before)
        ops = [piece((20,0),(30,0)),dict(kind="via",net="A",at=[30,0],diameter=24,hole=12)]
        after = deepcopy(before)
        after["lines"].extend([piece((20,0),(21,0),id="2",locked=False),
                               piece((21,0),(30,0),id="3",locked=False)])
        after["vias"].append(dict(id="4",net="A",x=30,y=0,diameter=24,hole=12,locked=False))
        info = verify_additions(before, after, ops)
        self.assertEqual((info["kept"],info["vias"],info["lines"]["splits"]),(1,1,1))
        self.assertEqual(prior,before)
        for name, changes in [("lines",dict(end=[2,0])),("lines",dict(id="fresh")),
                              ("vias",dict(blind="L1-L2")),("vias",dict(x=29.99)),
                              ("vias",dict(id="1")),("vias",dict(locked=True))]:
            altered = deepcopy(after)
            altered[name][0].update(changes)
            with self.assertRaises(Refusal):
                verify_additions(before, altered, ops)


if __name__ == "__main__":
    unittest.main()
