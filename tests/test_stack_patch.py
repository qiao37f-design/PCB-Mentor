import copy
import unittest

from src.eda.client import Refusal, load
from src.eda.flow import HOME
from src.inspection.case05 import assess, compare_variants


class TestEightLayerRepairLocal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base_dir = HOME / "examples/case05"
        cls.raw_eight = load(base_dir / "eight.json")
        cls.raw_gap = load(base_dir / "gap.json")
        cls.raw_repair = load(base_dir / "repair.json")

    def test_01_normal_and_repair_assessment(self):
        for board_data in [self.raw_eight, self.raw_repair]:
            d_copy = copy.deepcopy(board_data)
            res = assess(d_copy, 8)
            self.assertEqual(res["reference"]["status"], "连续")
            self.assertAlmostEqual(res["reference"]["tail_mm"], 2.032)
            self.assertEqual(res["reference"]["uncovered_mm"], 0.0)
            self.assertEqual(res["drc"], 0)
            self.assertEqual(res["connected"], 9)

    def test_02_gap_assessment_and_variant_comparison(self):
        gap_copy = copy.deepcopy(self.raw_gap)
        res_gap = assess(gap_copy, 8)
        self.assertEqual(res_gap["reference"]["status"], "跨隙风险")
        self.assertAlmostEqual(res_gap["reference"]["tail_mm"], 2.032)
        self.assertAlmostEqual(res_gap["reference"]["uncovered_mm"], 2.032)

        normal_copy = copy.deepcopy(self.raw_eight)
        repair_copy = copy.deepcopy(self.raw_repair)
        counts = compare_variants(normal_copy, gap_copy, repair_copy)
        self.assertEqual([counts[k+"_count"] for k in ("normal","gap","repair")],[7,10,11])
        self.assertAlmostEqual(counts["repair_area_mm2"],80*78*.0254**2)
        self.assertEqual(res_gap["drc"],0)
        self.assertEqual(res_gap["connected"],9)

    def test_refuse_replaced_sources(self):
        for key in ("normal","gap","repair"):
            with self.subTest(source=key):
                samples = dict(normal=self.raw_eight,gap=self.raw_gap,repair=self.raw_repair)
                samples[key] = copy.deepcopy(samples[key])
                samples[key]["source_hashes"]["before"] = {}
                with self.assertRaises(Refusal):
                    compare_variants(**samples)

    def test_repair_changes_only_one_fill(self):
        original_ids = {f["id"] for f in self.raw_gap["board"]["fills"]}
        for which in ("id","duplicate","net","corner","moved"):
            d=copy.deepcopy(self.raw_repair)
            b=d["board"]
            # 列表顺序不代表原图元身份，每个负例只引入一个故障。
            prior=next(f for f in b["fills"] if f["id"] in original_ids)
            extra=next(f for f in b["fills"] if f["id"] not in original_ids)
            if which=="id":
                prior["id"]="replaced"
            elif which=="duplicate":
                b["fills"].append(extra)
            elif which=="net":
                b["lines"][0]["net"]="INVALID"
            elif which=="corner":
                extra["source"][0]+=1
            else:
                b["components"][0]["x"]+=1
            with self.subTest(failure=which),self.assertRaises(Refusal):
                compare_variants(self.raw_eight,self.raw_gap,d)
