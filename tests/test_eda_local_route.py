"""真实离线读数配模拟窗口。测试运行不连接编辑器或网络。"""
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.eda.client import Refusal, load, manifest, save
from src.eda.flow import HOME
from src.eda.local_route import dry_plan, execute, preview


def footprint_file(board):
    # 脱敏样板不含库身份。只构造测试所需的两类记录，使用正式文件读取器核对。
    rows = []
    def add(kind, data):
        rows.append(json.dumps(dict(type=kind)) + "||" + json.dumps(data) + "|")
    for part in board["components"]:
        part["footprint"]["uuid"] = fp = "mock-" + part["ref"]
        add("DOCHEAD", dict(docType="FOOTPRINT", uuid=fp))
        for pad in part["pads"]:
            drill = pad["drill"]
            hole = dict(holeType=drill[0], width=drill[1], height=drill[2]) if drill else None
            add("PAD", dict(hole=hole, num=pad["n"], layerId=pad["layer"], plated=pad["plated"],
                            padOffsetX=0, padOffsetY=0,
                            defaultPad=dict(width=pad["shape"][1], height=pad["shape"][2])))
    return "\n".join(rows) + "\n"


class OfflineClient:
    def __init__(self, out, sample):
        self.output = out
        out.mkdir()
        self.sch = deepcopy(sample["sch"])
        self.board = deepcopy(sample["board"])
        self.writes = []
        self.opened = []
        self.closed = []
        self.inject = lambda stage: None

    def check_closed(self, path):
        if path in self.opened and path not in self.closed:
            raise AssertionError("副本仍在使用")

    @contextmanager
    def session(self, index, *, write=False):
        assert index.is_relative_to(self.output)
        self.opened.append(index)
        self.index = index
        self.write = write
        self.inject("before" if write else "reopened" if self.writes else "preview")
        try:
            yield self
        finally:
            self.closed.append(index)

    def attach(self):
        return dict(ready=True, board="Board1", version=self.board["editor"],
                    context=dict(project=str(len(self.opened)), sch="sch", pcb="pcb", sheet="sheet"))

    def step(self, operation, **kw):
        if operation in ("openSCH", "openPCB"):
            return {}
        if operation == "sch":
            return deepcopy(self.sch)
        if operation == "pcb":
            return deepcopy(self.board)
        if operation != "edit" or not self.write:
            raise AssertionError("意外操作")
        self.writes.append(kw)
        results = []
        for i, op in enumerate(kw["ops"]):
            uid = f"wire{i}"
            results.append(dict(kind="line", id=uid))
            track = {k: v for k, v in op.items() if k != "kind"}
            self.board["lines"].append(dict(track, id=uid, locked=False))
        self.board["drc"] = {"pass": True, "issues": [], "groups": []}
        with (self.index.parent / "board.epcb2").open("a", encoding="utf8") as stream:
            stream.write('{"type":"LINE"}||{}|\n')
        self.inject("written")
        return dict(saved=True, results=results)


class ExistingBoard(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("禁止联网")))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("禁止启动编辑器")))
        self.enterContext(patch("src.pcb.actions.stable", side_effect=lambda win, *_: win.inject("saved")))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.sample = load(HOME / "examples/case03/F3.json")
        self.index = self.root / "试验 副本" / "试验 副本.eprj3"
        save(self.index, dict(name=self.index.stem))
        self.pcb = self.index.parent / "board.epcb2"
        self.pcb.write_text(footprint_file(self.sample["board"]), encoding="utf8")
        for suffix in ("esch2", "ecfg", "epan2"):
            (self.index.parent / ("board." + suffix)).write_bytes(b"base")
        self.original = manifest(self.index.parent)
        self.read = OfflineClient(self.root / "review", self.sample)
        self.cli = OfflineClient(self.root / "execute", self.sample)
        self.path = self.read.output / "proposal.json"

    def test_dry_and_approved_copy(self):
        direct = dry_plan(self.sample["sch"], self.sample["board"])
        self.assertEqual(direct["nets"], ["BUS_B"])
        self.assertEqual(direct["summary"]["added_mm"], 2.159)
        reviewed = preview(self.read, self.index, obstacles=[[320, -717, 340, -699]])
        self.assertGreater(reviewed["summary"]["tracks"], 1)
        self.assertFalse(reviewed["verified"])
        self.assertEqual(self.read.writes, [])
        digest = sha256(self.path.read_bytes()).hexdigest()
        result = execute(self.cli, self.index, self.path, proposal_sha256=digest)
        self.assertTrue(result["verified"])
        self.assertEqual(result["connected"], 2)
        self.assertEqual(result["drc"], 0)
        self.assertEqual(result["summary"], reviewed["summary"])
        self.assertEqual(result, load(self.cli.output / "wire-result.json"))
        self.assertEqual(self.cli.writes[0]["ops"], reviewed["ops"])
        self.assertEqual(self.cli.writes[0]["policy"]["kinds"], ["line"])
        editable = self.cli.output / result["editable"]
        design = self.cli.output / "design" / self.index.stem
        self.assertEqual(manifest(editable.parent), manifest(design))
        self.assertNotEqual(manifest(design), self.original)
        self.assertEqual(self.original, manifest(self.cli.output / "backup" / self.index.stem))
        repeated = OfflineClient(self.root / "again", self.sample)
        with self.assertRaises(Refusal):
            execute(repeated, self.index, self.path)
        self.assertEqual(repeated.opened, [])

    def test_approval_bytes_and_input_tree(self):
        preview(self.read, self.index)
        raw = self.path.read_bytes()
        self.path.write_bytes(raw + b" ")
        with self.assertRaises(Refusal):
            execute(self.cli, self.index, self.path, proposal_sha256=sha256(raw).hexdigest())
        self.path.write_bytes(raw)
        (self.index.parent / "board.ecfg").write_bytes(b"changed")
        with self.assertRaises(Refusal):
            execute(self.cli, self.index, self.path)
        self.assertEqual(self.cli.opened, [])

    def test_local_assistance_replays_only_approved_path(self):
        reviewed = preview(self.read, self.index, assist=True, obstacles=[[320, -717, 340, -699]])
        self.assertTrue(reviewed["summary"]["assist"])
        self.assertGreater(reviewed["summary"]["ranked"], 0)
        self.assertEqual(reviewed["nets"], ["BUS_B"])
        result = execute(self.cli, self.index, self.path)
        self.assertEqual(result["summary"], reviewed["summary"])
        self.assertEqual(self.cli.writes[0]["ops"], reviewed["ops"])
        self.assertEqual(self.cli.writes[0]["policy"]["nets"], ["BUS_B"])
        self.assertEqual(self.cli.writes[0]["policy"]["refs"], [])

    def test_actual_holes_affect_search_without_changing_raw_inputs(self):
        for client in (self.read, self.cli):
            for pin in client.board["components"][0]["pads"]:
                pin["drill"] = ["ROUND", 3.937, 3.937]
        options = dict(assist=True, obstacles=[[320, -717, 340, -699]])
        raw = dry_plan(self.read.sch, self.read.board, **options)
        proposal = preview(self.read, self.index, **options)
        expected = dry_plan(self.sample["sch"], self.sample["board"], **options)
        self.assertNotEqual(raw["summary"]["ranked"], expected["summary"]["ranked"])
        self.assertEqual(proposal["summary"], expected["summary"])
        self.assertEqual(len(proposal["drill_notes"]), 2)
        result = execute(self.cli, self.index, self.path)
        self.assertEqual(result["drill_notes"], proposal["drill_notes"])
        records = load(self.read.output / "drills.json")
        for row in records:
            self.assertEqual(row["api_raw"], ["ROUND", 3.937, 3.937])
            self.assertEqual(row["library_mil"], 39.37)
            self.assertEqual(row["checked_mil"], 39.37)
        for prefix in ("before", "written", "saved", "re"):
            self.assertEqual(records, load(self.cli.output / f"{prefix}-drills.json"))
        self.assertEqual(load(self.cli.output / "re-pcb.json")["components"][0]["pads"][0]["drill"][1], 3.937)

    def test_larger_api_value_is_retained(self):
        self.read.board["components"][0]["pads"][0]["drill"] = ["ROUND", 42, 42]
        preview(self.read, self.index)
        records = load(self.read.output / "drills.json")
        self.assertEqual(next(r for r in records if r["pin"] == "J1.2")["checked_mil"], 42)

    def test_uncertain_or_duplicate_holes_refuse_preview(self):
        original = self.pcb.read_text(encoding="utf8")
        rows = original.splitlines()
        for field, change in {
                "missing": original.replace(rows[1], ""),
                "duplicate": original.replace(rows[1], rows[1] + "\n" + rows[1]),
                "slot": original.replace("ROUND", "SLOT"),
                "unknown": original.replace("mock-J1", "unknown"),
                "too_large": original.replace("39.37", "74.0"),
                "offset": original.replace('"padOffsetX": 0', '"padOffsetX": 5'),
                "api_missing": original,
                "api_slot": original,
                "api_not_round": original}.items():
            client = OfflineClient(self.root / field, self.sample)
            self.pcb.write_text(change, encoding="utf8")
            if field.startswith("api_"):
                client.board["components"][0]["pads"][0]["drill"] = {
                    "api_missing": None, "api_slot": ["SLOT", 35, 35],
                    "api_not_round": ["ROUND", 30, 31]}[field]
            with self.subTest(case=field), self.assertRaises(Refusal):
                preview(client, self.index)
            self.assertFalse((client.output / "proposal.json").exists())
            self.assertFalse(client.writes)

    def test_library_changed_in_copy_prevents_write_and_delivery(self):
        for stage in ("before", "written", "saved"):
            client = OfflineClient(self.root / ("apply-" + stage), self.sample)
            read = OfflineClient(self.root / ("read-" + stage), self.sample)
            preview(read, self.index)

            def change(key):
                if key == stage:
                    pcb = client.index.parent / "board.epcb2"
                    pcb.write_text(pcb.read_text(encoding="utf8").replace("39.37", "37.5"), encoding="utf8")
            client.inject = change
            with self.subTest(stage=stage), self.assertRaises(Refusal):
                execute(client, self.index, read.output / "proposal.json")
            self.assertEqual(len(client.writes), int(stage != "before"))
            self.assertFalse((client.output / "editable").exists())

    def test_raw_change_blocked_even_when_conservative_diameter_is_unchanged(self):
        preview(self.read, self.index)
        self.cli.board["components"][0]["pads"][0]["drill"] = ["ROUND", 10, 10]
        with self.assertRaises(Refusal):
            execute(self.cli, self.index, self.path)
        self.assertFalse(self.cli.writes)

    def test_copied_preview_or_repeated_fields_are_not_a_new_approval(self):
        preview(self.read, self.index)
        copied = copytree(self.read.output, self.root / "copy")
        with self.assertRaises(Refusal):
            execute(self.cli, self.index, copied / self.path.name)
        raw = self.path.read_text(encoding="utf8")
        self.path.write_text('{"stage":"preview",' + raw[1:], encoding="utf8")
        with self.assertRaises(Refusal):
            execute(self.cli, self.index, self.path)
        self.assertFalse(self.cli.opened)

    def test_approval_replaced_during_copy(self):
        preview(self.read, self.index)
        digest = sha256(self.path.read_bytes()).hexdigest()

        def replace(stage):
            if stage == "before":
                self.path.write_bytes(b"{}")
        self.cli.inject = replace
        with self.assertRaises(Refusal):
            execute(self.cli, self.index, self.path, proposal_sha256=digest)
        self.assertFalse(self.cli.writes)
        self.assertFalse((self.cli.output / "editable").exists())

    def test_reopened_native_drc_and_schematic_each_block_delivery(self):
        for kind in ("drc", "mapping"):
            read = OfflineClient(self.root / ("preview-" + kind), self.sample)
            cli = OfflineClient(self.root / ("execute-" + kind), self.sample)
            preview(read, self.index)

            def tamper(stage):
                if stage == "reopened":
                    if kind == "drc":
                        cli.board["drc"]["pass"] = False
                    else:
                        cli.sch["map"][0]["pins"][0]["net"] = "BUS_B"
            cli.inject = tamper
            with self.subTest(kind=kind), self.assertRaises(Refusal):
                execute(cli, self.index, read.output / "proposal.json")
            self.assertFalse((cli.output / "editable").exists())
            self.assertEqual(cli.opened, cli.closed)

    def test_uncertain_edit_consumes_approval(self):
        preview(self.read, self.index)

        def timeout(stage):
            if stage == "written":
                raise TimeoutError("未收到编辑回执")
        self.cli.inject = timeout
        with self.assertRaises(TimeoutError):
            execute(self.cli, self.index, self.path)
        self.assertEqual(len(self.cli.writes), 1)
        again = OfflineClient(self.root / "retry", self.sample)
        with self.assertRaises(Refusal):
            execute(again, self.index, self.path)
        self.assertFalse(again.writes)
        self.assertFalse((self.cli.output / "editable").exists())

    def test_new_drawing_or_rule_refused_before_writing(self):
        preview(self.read, self.index)
        self.cli.sch["wires"][0]["net"] = "other"
        with self.assertRaises(Refusal):
            execute(self.cli, self.index, self.path)
        self.assertFalse(self.cli.writes)

    def test_stale_or_inconsistent_inputs(self):
        for field in ("symbol", "sch_pads", "pcb_pads", "drc", "rule", "frame", "net", "supplier"):
            sch, board = deepcopy(self.sample["sch"]), deepcopy(self.sample["board"])
            if field == "symbol":
                sch["parts"][0]["pins"].pop()
            elif field == "sch_pads":
                sch["pads"] = sch["pads"].replace("BUS_B", "BUS_C")
            elif field == "pcb_pads":
                board["pads"] = board["pads"].replace("BUS_B", "BUS_C")
            elif field == "drc":
                board["drc"]["issues"][0]["kind"] = "Spacing"
            elif field == "rule":
                board["rule"]["track"]["other"] = {}
            elif field == "frame":
                board["frames"][0]["source"].pop()
            elif field == "net":
                board["components"][0]["pads"][0]["net"] = "BUS_A"
            elif field == "supplier":
                board["components"][0]["supplier"] = "C123"
            with self.subTest(field=field), self.assertRaises(Refusal):
                dry_plan(sch, board)

    def test_all_three_reads_reject_changed_copper(self):
        for stage in ("written", "saved", "reopened"):
            read = OfflineClient(self.root / ("review-" + stage), self.sample)
            cli = OfflineClient(self.root / ("execute-" + stage), self.sample)
            preview(read, self.index)

            def tamper(key):
                if key == stage:
                    cli.board["lines"][0]["width"] += 1
            cli.inject = tamper
            with self.subTest(stage=stage), self.assertRaises(Refusal):
                execute(cli, self.index, read.output / "proposal.json")
            self.assertFalse((cli.output / "editable").exists())
            self.assertEqual(cli.opened, cli.closed)
            self.assertEqual(manifest(self.index.parent), self.original)

    def tearDown(self):
        for client in (self.read, self.cli):
            self.assertEqual(client.opened, client.closed)
