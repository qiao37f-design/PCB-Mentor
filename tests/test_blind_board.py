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
                     components=[dict(ref=c["ref"], pads=c["pins"], x=i, y=0, layer=1, rot=0)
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
