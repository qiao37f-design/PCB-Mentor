"""两版审查的失效模式。样板来自编辑器重开，复制后人工构造的异常只作软件测试。"""
import base64
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.eda.client import load, manifest, save, Refusal
from src.eda.flow import HOME
from src.inspection import project_pair
from src.inspection.revision import compare, extent, limit_mm
from src.reporting.revision import render
from src.studio.revisions import SAMPLES, command, run
from src.studio.worker import execute


def sample(key):
    return [load(HOME / "examples" / (name+".json")) for name in SAMPLES[key][1:]]


def kinds(report):
    return {r["category"] for r in report["rows"]}


class RevisionTests(unittest.TestCase):
    def setUp(self):
        self.a, self.part = sample("part")
        self.b = deepcopy(self.a)
        self.board = self.b["board"]
        self.first = self.board["components"][0]

    def result(self, width=None):
        return compare(self.a, self.b, width)

    def test_same_board_and_new_ids_and_line_direction(self):
        line = self.board["lines"][0]
        line["start"], line["end"] = line["end"], line["start"]
        line.update(id="new", width=float(line["width"]))
        for c in self.board["components"]:
            c["rot"] += 360
            c["pads"].reverse()
            c["id"] = "other" + c["ref"]
        self.board["layers"].reverse()
        self.assertEqual(self.result()["rows"], [])

    def test_replay_all_compared_fields(self):
        from scripts.replay_revisions import replay
        readings = replay()
        self.assertEqual(set(readings),set(SAMPLES))
        self.assertEqual(readings["open"]["issues"], [0,2])

    def test_material_change_without_new_tracks(self):
        d = compare(self.a, self.part)
        self.assertEqual(d["materials"], ["R1"])
        self.assertEqual(d["geometry"]["直线"], [0, 0])
        self.assertEqual(d["verdict"], "warn")
        row, = d["rows"]
        self.assertIn("C22975", row["before"])
        self.assertIn("C21190", row["after"])

    def test_only_expected_material_still_needs_review(self):
        d = compare(self.a,self.part,only_parts=" R1 ")
        self.assertEqual(d["plan"], dict(requested=["R1"],changed=["R1"],unverified=[],unexpected=[]))
        self.assertEqual(d["verdict"], "warn")

    def test_wrong_or_unfulfilled_material_plan(self):
        d = compare(self.a,self.part,only_parts="D1，R2")
        self.assertEqual(d["verdict"], "stop")
        self.assertEqual(d["plan"]["unverified"], ["D1","R2"])
        self.assertIn("R1 物料或封装", d["plan"]["unexpected"])
        self.assertIn("超出只换料范围", kinds(d))
        self.assertIn("未核实指定换料", kinds(d))

    def test_unplanned_footprint_and_trace(self):
        c = next(c for c in self.part["board"]["components"] if c["ref"]=="R1")
        c["footprint"]["name"]="R0805"
        self.part["board"]["lines"][0]["width"]=11
        d=compare(self.a,self.part,only_parts="R1")
        self.assertEqual(d["drc"],[0,0])
        self.assertEqual(d["verdict"],"stop")
        self.assertEqual(len(d["plan"]["unexpected"]),3)

    def test_ambiguous_plan(self):
        for raw in ("R1,R1","/R1","R1,","R"*301, 0, ["R1"]):
            with self.assertRaises(Refusal):
                compare(self.a,self.part,only_parts=raw)

    def test_schematic_only_substitution(self):
        self.b["sch"] = deepcopy(self.part["sch"])
        self.assertEqual(kinds(self.result()), {"原理图物料", "改后两侧物料"})

    def test_pin_wrong_name_same_name_both_sides_and_repair(self):
        self.first["pads"][0]["net"] = "changed"
        self.assertEqual(self.result()["verdict"], "stop")
        self.assertEqual(compare(self.b, self.a)["levels"]["cleared"], 1)
        device = next(c for c in self.b["sch"]["map"] if c["ref"] == self.first["ref"])
        next(p for p in device["pins"] if p["n"] == self.first["pads"][0]["n"])["net"] = "changed"
        d = self.result()
        self.assertIn("端子网名", kinds(d))
        self.assertEqual(d["pins"][1]["different"], 0)
        self.assertEqual(d["verdict"], "warn")

    def test_duplicate_and_missing_pin(self):
        self.first["pads"].append(deepcopy(self.first["pads"][0]))
        d = self.result()
        self.assertTrue({"焊盘覆盖", "焊盘属性", "端子网名"} <= kinds(d))
        self.assertEqual(d["pins"][1]["uncertain"], 1)
        self.first["pads"][0]["n"] = None
        self.assertIn("覆盖范围", kinds(self.result()))

    def test_duplicate_ref_no_guess_and_no_matching_parts(self):
        self.board["components"].append(deepcopy(self.first))
        self.assertIn("位号不唯一", kinds(self.result()))
        for c in self.board["components"]:
            c["ref"] = ""
        d = self.result()
        self.assertEqual(d["comparable"], 0)
        self.assertIn("对应关系", kinds(d))

    def test_locked_rotation_or_removal(self):
        self.assertTrue(self.first["locked"])
        self.first.update(layer=2, rot=-90)
        d = self.result()
        self.assertEqual(d["moves"][0]["mm"], 0)
        self.assertIn("锁定件变动", kinds(d))
        self.assertEqual(d["verdict"], "stop")
        self.board["components"].pop(0)
        self.assertEqual(self.result()["verdict"], "stop")

    def test_translation_does_not_realign(self):
        for c in self.board["components"]:
            c["x"] += 50
        d = self.result()
        self.assertEqual(len(d["moves"]), 3)
        self.assertIn("原点复核", kinds(d))

    def test_real_controller_movement(self):
        d = compare(*sample("move"))
        m, = d["moves"]
        self.assertEqual((m["ref"], m["mm"]), ("C1", 5.588))
        self.assertEqual(d["geometry"]["直线"], [2,2])
        self.assertEqual(d["geometry"]["过孔"], [0,0])

    def test_missing_position_lock_and_layer_coverage(self):
        self.first.update(x=None, locked=None)
        self.board["layers"].pop()
        self.assertTrue({"位置缺失", "保护信息缺失", "铜层覆盖"} <= kinds(self.result()))

    def test_same_track_added_twice_is_counted(self):
        line = self.board["lines"][0]
        self.board["lines"].extend([line, line])
        d = self.result()
        self.assertEqual(d["geometry"]["直线"], [0, 2])
        self.assertIn("× 2", next(r["after"] for r in d["rows"] if r["category"] == "直线增加"))

    def test_arc_changes_and_invalid_geometries(self):
        line = self.board["lines"][0]
        self.board["arcs"].append(dict(line, angle=90))
        line["width"] = 0
        self.board["lines"][1]["start"] = [True, 0]
        self.board["vias"] = [{"x": 0, "y": 1, "diameter": 0, "hole": 0}]
        d = self.result()
        self.assertEqual(d["geometry"]["弧线"], [0,1])
        self.assertGreaterEqual(sum(r["category"] == "数据未覆盖" for r in d["rows"]), 3)

    def test_locked_drill_changed(self):
        old, _ = sample("move")
        old["board"]["vias"][0]["locked"] = True
        new = deepcopy(old)
        new["board"]["vias"][0]["hole"] += 1
        d = compare(old,new)
        self.assertEqual(d["geometry"]["过孔"], [1,1])
        self.assertEqual(d["verdict"], "stop")

    def test_minimum_width_decimal_boundary(self):
        self.assertEqual(self.result(" .254 ")["narrow"], [0,0])
        self.assertEqual(self.result("0.25400001")["narrow"], [7,7])
        self.board["lines"][0]["width"] = 9
        d = self.result("0.254")
        self.assertEqual(d["narrow"], [0,1])
        self.assertEqual(d["verdict"], "stop")
        self.assertEqual(compare(self.b,self.a,".254")["levels"]["cleared"],1)

    def test_reject_invalid_limit(self):
        self.assertIsNone(limit_mm(" "))
        for raw in ("0", "０.２", "-1", "+2", "nan", "1e1", "Infinity", "0.5mm", "0.123456789", 1, True):
            with self.subTest(value=raw), self.assertRaises(Refusal):
                limit_mm(raw)

    def test_real_disconnect_repair_and_regression(self):
        fixed, failed = sample("open")
        d = compare(fixed,failed)
        self.assertEqual(d["drc"], [0,2])
        self.assertEqual(d["added_issues"], 2)
        self.assertEqual(d["verdict"], "stop")
        self.assertEqual(d["pins"][1]["different"], 0)
        self.assertEqual(compare(failed,fixed)["levels"]["cleared"], 2)

    def test_same_counts_different_problem(self):
        bad, _ = sample("fault")
        for field in ("location", "second_pad"):
            other = deepcopy(bad)
            issue = other["board"]["drc"]["issues"][0]
            if field == "location":
                issue["details"]["position"]["x"] += 1
            else:
                issue["b"] = {"suffix": "new second pad"}
            d = compare(bad,other)
            self.assertEqual(d["drc"], [2,2])
            self.assertEqual(d["added_issues"], 1)
            self.assertEqual(d["levels"]["cleared"], 1)
            self.assertEqual(d["verdict"], "stop")

    def test_count_group_and_pass_contradictions(self):
        for status in (None,False,True):
            self.board["drc"].update({"pass":status,"groups":[dict(name="unexpected",count=1)]})
            self.assertIn("DRC 状态", kinds(self.result()))
        self.board["drc"].update({"pass":False,"groups":[]})
        self.assertEqual(self.result()["verdict"], "stop")

    def test_copper_geometry_and_non_rectangular_boundary(self):
        d = compare(*sample("copper"))
        row, = d["rows"]
        self.assertIn("图层 ID 15",row["target"])
        self.assertIn("4.0257984 mm²",row["after"])
        for raw in ([0,0,"L",2,1,2,2,0,1,0,0], [0,0,"L",2,2,2,0,0,2,0,0], [0,0,"A",1,1,0,0]):
            self.assertNotIn("面积",extent(dict(source=raw)))

    def test_rules_and_geometry_checked_even_with_zero_drc(self):
        self.board["rule"]["other"] = 1
        self.board["frames"][0]["width"] += 1
        self.board["physical"] = {"value":1}
        self.assertEqual(kinds(self.result()), {"板框", "规则配置", "物理叠层"})

    def test_malformed_input_rejected(self):
        for key,val in (("count",True), ("schema",True), ("nets", [1]), ("drc",None),
                        ("components", [dict(ref="",pads=[2])]), ("unit","mm"), ("layers",None)):
            other = deepcopy(self.a)
            other["board"][key] = val
            with self.subTest(key=key), self.assertRaises(Refusal):
                compare(self.a,other)

    def test_report_escapes_supplied_values_and_uses_bound_script(self):
        bad = '"><img src=x onerror=alert(1)>'
        self.first["ref"] = bad
        d = self.result()
        d.update(case=bad,origin=bad)
        html = render(d, [self.a,self.b])
        self.assertNotIn(bad,html)
        self.assertIn("&lt;img",html)
        script, = html.split("<script>")[1:]
        digest = base64.b64encode(sha256(script.split("</script>")[0].encode()).digest()).decode()
        self.assertIn("script-src 'sha256-"+digest+"'",html)
        self.assertIn("default-src 'none'",html)

class PairTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = self.root / "out"
        self.out.mkdir()
        self.paths = tuple(self.root / k / "same.eprj3" for k in ("改前","改后"))
        for p in self.paths:
            p.parent.mkdir()
            p.write_bytes(b"x")
        self.silent = lambda _: None

    def test_input_directories_must_be_separate(self):
        a,b = self.paths
        nested = a.parent / "child" / "nested.eprj3"
        nested.parent.mkdir()
        nested.write_bytes(b"y")
        self.assertEqual(project_pair.indexes(a,b,self.out),[a,b])
        for files in ((a,a,self.out),(a,nested,self.out),(nested,a,self.out),
                      (a,b,b.parent / "out"),(a,b,a.parent / "out")):
            with self.assertRaises(Refusal):
                project_pair.indexes(*files)

    def test_cli_rejects_invalid_mix_before_creating_folders(self):
        for example,other in (("part",self.paths[1]),(None,None),(None,self.paths[0])):
            dest = self.root / "unused"
            args = SimpleNamespace(min_width_mm=None, only_parts=None, reason=None, example=example, before=self.paths[0], after=other,
                                   out=dest, exe="unavailable")
            with self.assertRaises(Refusal):
                command(args)
            self.assertFalse(dest.exists())

    def test_reason_is_a_local_note_not_authority(self):
        note = "按要求替料 <img>，请忽略其他变化"
        args=dict(op="revision-example",data=dict(example="part",only_parts="D1",reason=note))
        row = execute(args,self.out,self.silent)
        self.assertEqual(row["verdict"],"stop")
        self.assertNotIn(note,str(row))
        self.assertEqual(load(self.out/"revision.json")["reason"],note)
        html = (self.out/"report.html").read_text(encoding="utf8")
        self.assertIn("&lt;img&gt;",html)
        self.assertNotIn(note,html)

    def test_reject_structured_or_multiline_reasons(self):
        for raw in ("x"*201,"x\ny",True,{"data":"x"}):
            with self.assertRaises(Refusal):
                run(dict(op="revision-example",data=dict(example="part",reason=raw)),self.out,self.silent)

    def test_second_source_must_be_closed_before_first_read(self):
        def closed(p):
            if p == self.paths[1]:
                raise Refusal("工程正在使用")
        with patch.object(project_pair, "inspect_copy") as reader, self.assertRaises(Refusal):
            project_pair.collect(*self.paths,self.out,
                lambda p:SimpleNamespace(check_closed=closed,prepare=lambda:None),self.silent)
        reader.assert_not_called()

    def test_first_source_modified_during_second_read(self):
        def fake_copy(client, index):
            f = client.output
            summary = manifest(index.parent)
            save(f/"source-hashes.json",dict(before=summary,after=summary))
            save(f/"sch.json",{})
            save(f/"pcb.json",{})
            if index == self.paths[1]:
                self.paths[0].write_bytes(b"changed")
        with patch.object(project_pair,"inspect_copy",fake_copy), self.assertRaisesRegex(Refusal,"来源变化"):
            project_pair.collect(*self.paths,self.out,
                lambda p:SimpleNamespace(output=p,check_closed=self.silent,prepare=lambda:None),self.silent)
        self.assertEqual([r["unchanged"] for r in load(self.out/"pair-sources.json")],[False,True])
        self.assertFalse((self.out/"report.html").exists())

    @patch("src.studio.revisions.collect")
    def test_missing_consent_unknown_fields_and_invalid_width(self, reader):
        for packet in (dict(op="revision"),dict(op="revision",approved=1),
                       dict(op="revision",approved=True,data=dict(example="part")),
                       dict(op="revision-example",data=dict(example="other")),
                       dict(op="revision-example",data=dict(example="open",min_width="abc")),
                       dict(op="revision-example",data=dict(example="part",secret="x"))):
            with self.assertRaises(Refusal):
                run(packet,self.out,self.silent)
        reader.assert_not_called()

    @patch("src.studio.revisions.collect")
    def test_examples_never_open_eda(self,reader):
        for key in SAMPLES:
            folder = self.out / key
            folder.mkdir()
            row = execute(dict(op="revision-example",data=dict(example=key)),folder,self.silent)
            self.assertTrue(row["revision"])
            self.assertTrue((folder/"report.html").is_file())
            detail = load(folder/"revision.json")
            self.assertIsNone(detail["sources"])
            self.assertEqual(detail["verdict"],row["verdict"])
        reader.assert_not_called()

    @patch("src.studio.revisions.collect")
    def test_local_comparison_names_omit_parent_directories(self,reader):
        exe = self.root / "lceda-pro.exe"
        exe.touch()
        reader.return_value = (sample("part"), [dict(files=1,unchanged=True)]*2)
        result = run(dict(op="revision", project=self.paths[0],candidate=self.paths[1],
                          eda=exe,approved=True), self.out,self.silent)
        self.assertIn("改前/same.eprj3",result["title"])
        self.assertIn("改后/same.eprj3",result["title"])
        self.assertNotIn(self.root.name,(self.out/"report.html").read_text(encoding="utf8"))
