"""用真实样板检查重放，再逐项篡改证据。仅允许内存计算。"""
from copy import deepcopy
import json
from unittest import TestCase
from unittest.mock import patch

from scripts.verify_wires import FOLDER, HASHES, verify, verify_case
from src.eda.client import Refusal, load


class WireEvidence(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("禁止联网")))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("禁止启动编辑器")))
        self.data = load(FOLDER / "single.json")

    def test_saved_evidence(self):
        by_case = {row["case"]: row for row in verify()}
        self.assertEqual(set(by_case), {"single", "multi", "boxes", "triple", "channel"})
        single, multi, boxes = [by_case[k] for k in ("single", "multi", "boxes")]
        self.assertEqual((single["historical"]["ranked"], single["recalculated"]["ranked"]), (2, 3))
        self.assertEqual((multi["connected"], multi["drc_before"], multi["added_mm"]), (3, 6, 17.637751))
        self.assertEqual(boxes["historical"], boxes["recalculated"])
        self.assertEqual((boxes["tracks"], boxes["retained"], boxes["added_mm"]), (5, 10, 3.939032))
        self.assertGreater(boxes["historical"]["maze_nodes"], 0)
        triple = by_case["triple"]
        self.assertEqual((triple["connected"], triple["tracks"], triple["added_mm"]), (3, 11, 20.510999))
        self.assertEqual(triple["retained"], 0)
        self.assertEqual(triple["historical"], triple["recalculated"])
        self.assertEqual((triple["drc_before"],triple["drc"]), (6,0))
        channel = by_case["channel"]
        self.assertEqual((channel["retained"],channel["tracks"],channel["added_mm"]), (10,5,3.682816))
        self.assertEqual(channel["historical"]["channel"]["chosen"],1)
        self.assertEqual(channel["historical"],channel["recalculated"])
        for row in (single, boxes, triple, channel):
            self.assertGreaterEqual(row["gap_mil"], row["required_mil"])

    def test_no_native_identifiers(self):
        for case in HASHES:
            sample = load(FOLDER / (case + ".json"))
            text = json.dumps(sample, ensure_ascii=False)
            self.assertNotRegex(text, r"(?i)uuid|session|\.e(prj3|pcb2|sch2)|password|api[_-]?key|[a-z]:[\\/]|\*REMARK\*")
            self.assertNotRegex(text, r'(?i)"[a-f0-9-]{12,63}"')
            for c in sample["board"]["components"]:
                self.assertEqual(set(c["footprint"]), {"name"})
                for obj in [c, *c["pads"]]:
                    self.assertRegex(obj["id"], "^g[0-9]{3}$")

    def test_each_stage_rejects_modified_original_or_new_tracks(self):
        for phase in ("written", "saved", "reopened"):
            for index in (0, -1):
                record = deepcopy(self.data)
                record["stages"][phase]["lines"][index]["width"] += 1
                with self.subTest(phase=phase, index=index), self.assertRaises(Refusal):
                    verify_case(record)

    def test_tamper_detection_without_file_hash_guard(self):
        for change in ("extra edit", "receipt", "stats", "source", "drc", "drill", "sch", "clearance"):
            data = deepcopy(self.data)
            if change == "extra edit":
                data["events"]["apply"][-2]["steps"].insert(3, "edit")
            elif change == "receipt":
                data["receipt"]["results"][0]["id"] = "g999"
            elif change == "stats":
                data["plan"]["summary"]["ranked"] += 1
            elif change == "source":
                data["hashes"]["backup"].pop()
            elif change == "drc":
                data["stages"]["saved"]["drc"]["pass"] = False
            elif change == "drill":
                data["drills"]["reopened"][0]["library_mil"] += 1
            elif change == "sch":
                data["sch"]["map"][0]["pins"][0]["net"] = "other"
            else:
                data["plan"]["obstacles"][0][0] -= 2
            with self.subTest(change=change), self.assertRaises(Refusal):
                verify_case(data)
