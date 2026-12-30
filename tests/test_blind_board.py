"""只使用临时目录与人工构造的图纸回执，不读取外部项目。"""
from pathlib import Path
import json
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import blind_board as blind
from src.eda.client import Refusal, save


class Registration(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("禁止联网")))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("禁止启动编辑器")))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.runs = self.root / "runs"
        self.runs.mkdir()
        self.enterContext(patch.multiple(blind, ROOT=self.root, RUNS=self.runs))
        self.description = dict(title="自建样例", objective="演示回执校验", layers=4,
                                constraints=["限教学副本"], sources=["https://example.org/task"],
                                allowed_inputs=["自建网表"], criteria=["原生检查无违规"],
                                inputs=["runs/input.json"])
        self.input = self.runs / "input.json"
        save(self.input, {"test": True})
        self.brief = self.runs / "brief.json"
        save(self.brief, self.description)
        self.registration = self.runs / "登记"
        self.sealed = self.runs / "封存"

    def test_registration(self):
        data = blind.register("runs/brief.json", "runs/登记")
        record, digest = blind._record(self.registration, "registration")
        self.assertEqual(digest, data["registration_sha256"])
        self.assertEqual(record["brief"], self.description)
        self.assertIn("runs/input.json", record["inputs"])
        with self.assertRaises(Refusal):
            blind.register(self.brief, self.registration)

    def test_no_external_paths_or_credentials(self):
        for k, v in (("layers", True), ("layers", 9), ("criteria", []), ("sources", ["https://a.b/?token=x"]),
                     ("inputs", ["runs/../secret"]), ("extra", "unknown")):
            with self.subTest(key=k), self.assertRaises(Refusal):
                item = dict(self.description, **{k:v})
                blind._brief(item)
                for path in item["inputs"]:
                    blind._bytes(path)
        with patch.object(Path, "is_symlink", return_value=True), self.assertRaises(Refusal):
            blind.register(self.brief, self.registration)

    def stage(self, name="stage", previous=None, layers=4):
        stage = self.runs / name
        design = stage / "design" / "fixture"
        save(design/"fixture.eprj3", {"name": "fixture"})
        save(design/"page.esch2", {})
        save(design/"drawing.epcb2", {"test": name})
        actual = blind._manifest(design)
        save(stage/"design-hashes.json", dict(saved=actual, reopened=actual))
        if previous:
            old = blind._manifest(previous/"design"/"fixture")
            save(stage/"source-hashes.json", dict(before=old, after=old, backup=old))
        save(stage/"tree.json", dict(ready=True, version="mock", context=dict(sch="a", sheet="b", pcb="c")))
        ledger = "*NET*\n*SIGNAL* A\nJ1.1 J2.1\n*END*"
        pins = [dict(ref=ref, pins=[dict(n="1", net="A")]) for ref in ("J1","J2")]
        save(stage/"re-sch.json", dict(drc=[], map=pins, pads=ledger))
        board = dict(unit="mil", editor="mock", count=layers, layers=[dict(id=i+1) for i in range(layers)],
                     padCount=2, frames=[{}], pads=ledger, lines=[], vias=[], arcs=[], polylines=[],
                     components=[dict(ref=c["ref"], pads=[dict(c["pins"][0], id="p"+str(i))],
                                      x=i, y=0, layer=1, rot=0)
                                 for i,c in enumerate(pins)],
                     drc={"pass":False, "groups":[{"count":1}], "issues":[{"kind":"No Connection"}]})
        save(stage/"re-pcb.json", board)
        with (stage/"events.jsonl").open("x", encoding="utf8") as stream:
            for window, steps in (("w", ["open","tree","edit","saveBoard","close"]),
                                  ("r", ["open","tree","sch","pcb","close"])):
                for action in steps:
                    message = dict(action=action, window=window, write=window=="w", received=True,
                                   unconfirmed=False, at=blind._now())
                    stream.write(json.dumps(message)+"\n")
        return stage

    def test_two_stage_partial_and_replay(self):
        receipt = blind.register(self.brief, self.registration)
        first = self.stage("底稿", layers=2)
        last = self.stage("副本", first)
        result = blind.seal(self.registration, [first,last], self.sealed, receipt["registration_sha256"])
        self.assertEqual(result["status"], "partial")
        self.assertIn("原生 PCB 检查未通过", result["hard_issues"])
        self.assertEqual(result["stages"], 2)
        with self.assertRaises(Refusal):
            blind.seal(self.registration, [first,last], self.runs/"重复")
        (last/"re-pcb.json").write_bytes(b"{}")
        self.assertEqual(result, blind.verify(self.sealed, result["seal_sha256"]))
        with self.assertRaises(Refusal):
            blind.verify(self.sealed, "0"*64)

    def test_changed_or_unrelated_design(self):
        blind.register(self.brief, self.registration)
        first = self.stage()
        last = self.stage("other")
        with self.assertRaises(Refusal):
            blind.seal(self.registration, [first,last], self.sealed)
        (first/"design"/"fixture"/"drawing.epcb2").write_bytes(b"{}")
        with self.assertRaises(Refusal):
            blind.seal(self.registration, [first], self.sealed)
        self.assertFalse(self.sealed.exists())

    def test_uncertain_and_duplicate_write(self):
        blind.register(self.brief, self.registration)
        first = self.stage()
        log = first/"events.jsonl"
        messages = log.read_text(encoding="utf8").splitlines()
        for bad in (messages[:-1], messages[:3]+messages[2:], [v.replace('"unconfirmed": false',
                    '"unconfirmed": true') for v in messages]):
            log.write_text("\n".join(bad), encoding="utf8")
            with self.assertRaises(Refusal):
                blind.seal(self.registration, [first], self.sealed)

    def test_reference_never_opened_before_verification(self):
        blind.register(self.brief, self.registration)
        blind.seal(self.registration, [self.stage()], self.sealed)
        (self.sealed/"seal.json").write_bytes(b"{}")
        reference = self.runs / "unseen.json"
        with patch.object(blind, "_bytes", wraps=blind._bytes) as access, self.assertRaises(Refusal):
            blind.compare(self.sealed, self.runs / "comparison", reference)
        self.assertNotIn(reference, [call.args[0] for call in access.call_args_list])

    def test_unknown_reference_and_incompatible_units(self):
        blind.register(self.brief, self.registration)
        blind.seal(self.registration, [self.stage()], self.sealed)
        empty = blind.compare(self.sealed, self.runs / "empty")
        self.assertEqual(empty["comparable"], [])
        reference = self.runs / "metrics.json"
        save(reference, dict(source="https://example.org/measurements", measurements={
            "layers": dict(value=6, unit="count"), "length": dict(value=25, unit="mil")}))
        result = blind.compare(self.sealed, self.runs / "comparison", reference)
        self.assertEqual(result["comparable"], ["layers"])
        self.assertEqual(result["measures"]["layers"]["delta"], -2)
        self.assertIsNone(result["measures"]["length"]["delta"])
        self.assertEqual(result["self_review"]["status"], "partial")
        candidate = blind._json(self.runs / "comparison" / "candidate-lesson.json")
        self.assertFalse(candidate["adopted"])

    def test_position_requires_confirmed_coordinates(self):
        blind.register(self.brief, self.registration)
        stage = self.stage()
        path = stage / "re-pcb.json"
        data = blind._json(path)
        data["frames"] = [dict(source=[0,0,"L",0,80,80,80,80,0,0,0])]
        for component in data["components"]:
            component.update(supplier="mock", part="pin", footprint=dict(name="mock-pad"))
        data["lines"] = [dict(layer=1, width=2, start=[0,0], end=[10,0], net="A")]
        path.write_text(json.dumps(data), encoding="utf8")
        blind.seal(self.registration, [stage], self.sealed)
        data["components"][0]["x"] += 1
        save(self.runs / "alternate.json", data)
        for flag in (False, True):
            ref = self.runs / f"ref{flag}.json"
            save(ref, dict(source="https://example.org/readout", pcb="runs/alternate.json", same_frame=flag))
            result = blind.compare(self.sealed, self.runs / f"compare{flag}", ref)
            self.assertEqual(result["details"]["pin_networks"]["same_labels"], 2)
            if flag:
                self.assertEqual(result["details"]["placement"]["changed"], ["J1"])
                self.assertEqual(result["details"]["straight_segments"]["common"], 1)
            else:
                self.assertIsNone(result["details"]["placement"])

    def duplicate_pads(self, folder):
        pcb = folder / "re-pcb.json"
        data = blind._json(pcb)
        one = data["components"][0]["pads"][0]
        one.update(x=1, y=1, layer=12, plated=True, drill=["ROUND", 10, 10])
        data["components"][0]["pads"].append(dict(one, id="second", y=30))
        data["padCount"] += 1
        pcb.write_text(json.dumps(data), encoding="utf8")
        return data

    def test_each_pad_checked_separately(self):
        blind.register(self.brief, self.registration)
        stage = self.stage()
        self.duplicate_pads(stage)
        report = blind.seal(self.registration, [stage], self.sealed)
        network = report["network"]
        self.assertEqual(network["repeated"], {"J1.1": 2})
        self.assertEqual((network["logical_pins"], network["physical_pads"]), (2,3))
        for key in ("schematic_pads", "board_pads", "physical_membership"):
            self.assertTrue(network[key])
        self.assertFalse(network["copper_verified"])
        self.assertIn("物理孔", network["review"])
        self.assertIn("原生 PCB 检查未通过", report["hard_issues"])
        self.assertEqual(report, blind.verify(self.sealed))

    def test_wrong_net_on_either_duplicate_never_passes(self):
        stage = self.stage()
        sch = blind._json(stage / "re-sch.json")
        for index in (0,1):
            for wrong in ("", "B"):
                data = self.duplicate_pads(self.stage(f"bad{index}{wrong}"))
                data["components"][0]["pads"][index]["net"] = wrong
                network = blind._network_report(sch, data, blind._physical(data))
                self.assertFalse(network["physical_membership"])

    def test_no_deduplication_on_either_export(self):
        stage = self.stage()
        for side, key in ((0,"schematic_pads"), (1,"board_pads")):
            for text in ("J1.1 J1.1", "J9.7"):
                sch = blind._json(stage / "re-sch.json")
                data = self.duplicate_pads(self.stage(f"export{side}{len(text)}"))
                doc = (sch, data)[side]
                doc["pads"] = doc["pads"].replace("J1.1", text)
                report = blind._network_report(sch, data, blind._physical(data))
                self.assertFalse(report[key])
                self.assertTrue(report["physical_membership"])

    def test_duplicate_identity_and_missing_drill_block_seal(self):
        blind.register(self.brief, self.registration)
        for i, change in enumerate(({"id":"p0"}, {"id":""}, {"drill":None})):
            stage = self.stage(str(i))
            data = self.duplicate_pads(stage)
            data["components"][0]["pads"][1].update(change)
            (stage / "re-pcb.json").write_text(json.dumps(data), encoding="utf8")
            with self.assertRaises(Refusal):
                blind.seal(self.registration, [stage], self.sealed)

    def test_missing_physical_pad_even_after_count_changed(self):
        blind.register(self.brief, self.registration)
        prior = self.stage("first", layers=2)
        self.duplicate_pads(prior)
        last = self.stage("last", prior)
        with self.assertRaisesRegex(Refusal,"前后阶段焊盘"):
            blind.seal(self.registration, [prior,last], self.sealed)
        save(last / "before-pcb.json", blind._json(prior / "re-pcb.json"))
        with self.assertRaisesRegex(Refusal,"焊盘身份"):
            blind.seal(self.registration, [last], self.sealed)
