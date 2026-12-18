import unittest
from src.eda.client import Refusal
from src.schematic.nets import parse_pads, compare, normal


class NetChecks(unittest.TestCase):
    def test_wrap(self):
        self.assertEqual(parse_pads("*NET*\n*SIGNAL* A\nR2.1\n R1.1 \r\n*END*  END"),
                         {"A":["R1.1","R2.1"]})

    def test_extra(self):
        got = compare({"A":["R1.1"]},{"A":["R1.1"],"B":["C1.2"]})
        self.assertEqual((got["ok"],got["matched"],got["total"]),(False,1,2))

    def test_unusable(self):
        for s in ["*NET*\n*SIGNAL* A\nR1.1","*NET*\nR1.1\n*END*",
                  "*NET*\n*SIGNAL* A\nR1.1\n*SIGNAL* A\nC1.1\n*END*",
                  "*NET*\n*SIGNAL* A\nR1.1 R1.1\n*END*"]:
            with self.assertRaises(Refusal):
                parse_pads(s)

    def test_wrong_net(self):
        diff=compare({"A":["C1.1"],"B":["C1.2"]},{"B":["C1.1"],"A":["C1.2"]})
        self.assertEqual(diff["matched"],0)
        self.assertEqual(diff["errors"]["A"]["extra"],["C1.2"])

    def test_empty(self):
        self.assertFalse(compare({}, {})["ok"])
        with self.assertRaises(Refusal):
            normal({"V":["C1.1"],"G":["C1.1"]})
