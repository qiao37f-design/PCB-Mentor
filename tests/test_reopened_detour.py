"""实机绕行读数、历史样板和报告的离线交叉验证。"""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.check_detour import FOLDER, verify
from src.eda.client import load, Refusal, save
from src.geometry.drill import matches_round, reconcile
from src.inspection.case04 import assess
from src.pcb.indicator_search import minimum_gap
from src.reporting.indicator import hole_note, route_note


class DetourEvidence(unittest.TestCase):
    def setUp(self):
        self.sample, self.export, self.plan = (
            load(FOLDER / name) for name in ("sample.json", "export.json", "detour.json"))

    def check_readings(self):
        return assess(self.sample, self.export, 2, detour=self.plan)

    def test_reopened_matches_public_page_and_fresh_report(self):
        facts = verify()
        self.assertEqual((facts["selected"], facts["tracks"], facts["bends"]), ("shortest", 9, 6))
        self.assertEqual((facts["connected"], facts["native_issues"], facts["vias"]), (3, 0, 0))
        self.assertEqual((facts["length_mm"], facts["delta_mm"]), (15.860695, 1.016944))
        self.assertEqual((facts["gap_mil"], facts["required_mil"]), (6.7343, 4.0157))
        self.assertEqual(facts["original_conflicts"], ["LED_A"])
        with TemporaryDirectory() as tmp:
            target = Path(tmp)/"重新绘制"
            self.assertEqual(verify(output=target), facts)
            self.assertEqual(load(target/"verification.json"), facts)
            self.assertEqual((target/"route-plan.html").read_bytes(), (FOLDER/"route-plan.html").read_bytes())
            with self.assertRaises(FileExistsError):
                verify(output=target)

    def test_each_stage_is_compared_to_the_plan(self):
        for key, lines in [
            ("drawn", self.plan["drawn"]), ("saved", self.export["saved"]["lines"]),
            ("reopened", self.sample["board"]["lines"]),
        ]:
            with self.subTest(stage=key):
                backup = lines.pop()
                with self.assertRaises(Refusal):
                    self.check_readings()
                lines.append(backup)

    def test_tampered_summary_or_changed_ranking(self):
        self.plan["readout"]["delta_mm"] = 0
        with self.assertRaises(Refusal):
            self.check_readings()
        self.plan["readout"]["delta_mm"] = 1.016944
        self.plan["proposed"]["summary"]["selected"] = "trained"
        with self.assertRaises(Refusal):
            self.check_readings()

    def test_actual_distance_includes_line_radius_and_round_ends(self):
        line = dict(start=[10, 0], end=[20, 0], width=4)
        self.assertAlmostEqual(minimum_gap([line], [[23,4,30,20]]), 3)
        self.assertAlmostEqual(minimum_gap([line], [[13,6,27,20]]), 4)
        self.assertIsNone(minimum_gap([line], []))

    def test_readback_and_drill_sources_stay_distinct(self):
        self.assertTrue(matches_round(["ROUND", 39.37, 39.37], 39.37))
        for raw in (["ROUND", 39.37, 3.937], ["ROUND", 39.37], ["SLOT", 39.37, 39.37], None):
            self.assertFalse(matches_round(raw, 39.37))
        actual = reconcile(deepcopy(self.sample["holes"]), self.export["probe"],
                           self.export["drill"], exact=True)
        note = hole_note(actual)
        for token in ("需人工核对", "3.937", "39.37 mil", "1 mm"):
            self.assertIn(token, note)
        actual[0]["file_match"] = False
        with self.assertRaises(Refusal):
            hole_note(actual)
        self.sample["holes"][0]["consistent"] = True
        with self.assertRaises(Refusal):
            self.check_readings()

    def test_keepout_note_uses_same_pads_for_length_delta(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name, doc in [
                ("placed", self.plan["placed"]), ("re-pcb", self.sample["board"]),
                ("route-proposal", self.plan["proposed"]), ("route-plan", self.plan["readout"]),
            ]:
                save(root/(name+".json"), doc)
            (root/"route-plan.html").write_bytes((FOLDER/"route-plan.html").read_bytes())
            summary = self.plan["readout"]
            result = dict(tracks=9, length_mm=15.860695, vias=0, routing=summary)
            note = route_note(root, result, self.export["options"], self.sample["spec"])
            for token in ("14.846291", "14.843751", "+1.016944", "6.734300", "LED_A"):
                self.assertIn(token, note)
            self.assertNotIn("取整", note)
            result.pop("routing")
            with self.assertRaises(Refusal):
                route_note(root, result, self.export["options"], self.sample["spec"])
