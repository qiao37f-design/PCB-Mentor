import unittest
import copy
from src.inspection.case05 import assess
from src.eda.client import load, Refusal
from src.eda.flow import HOME


class TestStackEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load(HOME/'examples/case05/six.json')

    def _run_mutation(self, mutator):
        d = copy.deepcopy(self.base)
        mutator(d)
        with self.assertRaises(Refusal):
            assess(d, 6)

    def test_missing_file(self):
        self._run_mutation(lambda d: d['copper']['files'].pop('Gerber_InnerLayer4.G4'))

    def test_extra_hole(self):
        self._run_mutation(lambda d: d['copper']['files']['Drill_PTH_Through.DRL']['points_mm'].append([0,0,0.3]))

    def test_extra_fill(self):
        self._run_mutation(lambda d: d['copper']['files']['Gerber_InnerLayer1.G1']['boxes_mil'].append([1,1,2,2]))

    def test_offset(self):
        self._run_mutation(lambda d: d['copper']['files']['Gerber_InnerLayer4.G4']['via_mil'][0].__setitem__(0, 999))

    def test_line_width(self):
        self._run_mutation(lambda d: d['copper']['files']['Gerber_InnerLayer4.G4']['power_mil'][0].__setitem__(4, -1))

    def test_hole_size(self):
        self._run_mutation(lambda d: d['copper']['files']['Drill_PTH_Through.DRL']['points_mm'][0].__setitem__(2, 0))

    def test_missing_hash(self):
        self._run_mutation(lambda d: d['source_hashes'].pop('before'))

    def test_bool_trap(self):
        self._run_mutation(lambda d: d['copper']['files']['Gerber_InnerLayer4.G4']['order'].__setitem__(0, True))

    def test_copper_order_swapped(self):
        def reorder(d):
            d['copper']['files']['Gerber_InnerLayer4.G4']['order'] = [15,1,16,17,18,2]
        self._run_mutation(reorder)

    def test_drill_rows_any_order(self):
        d = copy.deepcopy(self.base)
        d['copper']['files']['Drill_PTH_Through.DRL']['points_mm'].reverse()
        self.assertEqual(assess(d,6)['drill_count'],19)

    def test_duplicate_hole_same_count(self):
        def duplicate(d):
            points=d['copper']['files']['Drill_PTH_Through.DRL']['points_mm']
            points[0]=list(points[-1])
        self._run_mutation(duplicate)

    def test_probe_hole(self):
        def alter(d):
            table=d["probe"]["pins"]
            i=table["fields"].index("HOLE_SIZE")
            for row in table["rows"]:
                if row[i]:
                    row[i]*=2
        self._run_mutation(alter)

    def test_rule_cannot_be_weakened_by_missing_proof(self):
        self._run_mutation(lambda d: d["copper"].pop("archive_sha256"))
        self._run_mutation(lambda d: d["holes"].pop())
        self._run_mutation(lambda d: d["disk"].pop("reopened"))

    def test_line_reverse_allowed(self):
        d = copy.deepcopy(self.base)
        p = d['copper']['files']['Gerber_InnerLayer4.G4']['power_mil'][0]
        p[0], p[1], p[2], p[3] = p[2], p[3], p[0], p[1]
        self.assertEqual(assess(d, 6)["power_segments"],9)
