"""只使用历史样板和模拟的失败回执。此处不启动编辑器，也不代替实机验收。"""
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from src.eda.client import Refusal, load, save
from src.eda.flow import HOME
from src.pcb import indicator, indicator_search as search


BLOCK = [[278, -345, 320, -305]]
WALL = [[10, -290, 590, -280]]


class IndicatorSearch(TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="布线 预演 ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        sample = load(HOME / "examples/case04/2mA.json")
        self.spec = sample["spec"]
        self.placed = dict(sample["board"], lines=[])
        self.placed.pop("drc")

    def test_no_copy_or_native_drc_in_preview(self):
        for ma in (2, 4):
            dest = self.root / str(ma)
            dest.mkdir()
            with patch.object(indicator.Client, "session", side_effect=AssertionError):
                d = search.preview(dest, ma)
            self.assertFalse(d["verified"])
            self.assertEqual(d["stage"], "preview")
            self.assertEqual(load(dest/"route-plan.json"), d)
            self.assertEqual(load(dest/"route-proposal.json")["summary"], d["proposed"])
            self.assertEqual(d["original"]["length_mm"], 14.843751)
            self.assertEqual(d["original"]["tracks"], 7)
            self.assertLess(d["proposed"]["bends"], d["original"]["bends"])
            self.assertEqual(d["delta_mm"], 0)
            page = (dest/d["report"]).read_text("utf8")
            self.assertEqual(page.count("<svg "), 2)
            self.assertIn("未写入工程", page)
            self.assertIn("学习评分", page)
            self.assertIn("为什么选用短线优先", page)
            self.assertNotIn("<script", page)
            self.assertNotIn("file:", page)
            self.assertFalse((dest/"result.json").exists())

    def test_extra_condition_changes_path_and_never_claims_shortening(self):
        result = search.preview(self.root, 2, obstacles=BLOCK)
        self.assertEqual(result["original"]["conflicts"], ["LED_A"])
        self.assertEqual(result["obstacles"], BLOCK)
        self.assertGreater(result["delta_mm"], 0)
        self.assertGreater(result["proposed"]["nets"]["LED_A"]["bends"], 0)
        self.assertTrue(all(n > 0 for n in result["proposed"]["candidates"].values()))
        self.assertIn("仅作对照", (self.root / result["report"]).read_text("utf8"))

    def test_unsupported_inputs_are_rejected(self):
        for ma in (True, "2", 3, 1, float("inf")):
            with self.subTest(ma=ma), self.assertRaises(Refusal):
                search.preview(self.root, ma)
        for boxes in ([[0,-10,1,-9]], [[1,0,2,5]], [[2,-30,1,-5]], [[1,-25,5,-25]],
                      [[True,-30,5,-20]], [[1,-10,float("nan"),-5]], [[1,2,3]], BLOCK*17, "x"):
            with self.subTest(boxes=boxes), self.assertRaises(Refusal):
                search.preview(self.root, 2, obstacles=boxes)
        with self.assertRaises(Refusal):
            search.options("template", BLOCK)
        with self.assertRaises(Refusal):
            search.options("fallback", [])
        self.assertFalse(list(self.root.iterdir()))

    def test_blocked_or_invalid_does_not_create_a_seed(self):
        request = load(HOME / "examples/indicator.json")
        for strategy, boxes in (("learned", WALL), ("learned", [[1,1,2,2]]), ("template", BLOCK)):
            with patch.object(indicator, "generate") as generate:
                with self.assertRaises(Refusal):
                    indicator.full(None, None, request, strategy=strategy, obstacles=boxes)
                generate.assert_not_called()
        save(self.root/"intent.json", self.spec)
        with patch.object(indicator, "candidate") as clone:
            with self.assertRaises(Refusal):
                indicator.layout(None, self.root, strategy="learned", obstacles=WALL)
            clone.assert_not_called()
        search.preflight(3.2, obstacles=BLOCK)
        with self.assertRaises(Refusal):
            search.preflight(1)

    def test_planner_cannot_move_components_or_modify_input(self):
        def bad(board, spec, **kw):
            board["lines"].append({})
            spec["nets"].clear()
            return dict(ops=[dict(kind="move", ref="J1")], summary={})
        before = deepcopy((self.placed, self.spec))
        with patch.object(search, "_planner", return_value=SimpleNamespace(plan=bad)):
            with self.assertRaises(Refusal):
                search.propose(self.placed, self.spec, [])
        self.assertEqual((self.placed, self.spec), before)

    def test_replay_rejects_forged_reports_even_at_identical_total_length(self):
        module = search._planner()
        original = module.plan(self.placed, self.spec)
        for change in ("points", "score", "selected", "tie", "cost"):
            plan = deepcopy(original)
            summary = plan["summary"]
            if change == "points":
                summary["nets"]["GND"]["points"][0][0] += .5
            elif change == "score":
                summary["nets"]["GND"]["score"] += .1
            elif change == "selected":
                summary["selected"] = "fake"
            elif change == "tie":
                summary["selected"] = "trained"
            elif change == "cost":
                summary["strategies"]["trained"]["length_mm"] += 1
            with self.subTest(change=change), patch.object(module, "plan", return_value=plan):
                with self.assertRaises(Refusal):
                    search.propose(self.placed, self.spec, [])

    def test_frame_and_rules_must_match_before_routing(self):
        for change in ("rule", "width", "net", "layer", "locked", "copper"):
            placed = deepcopy(self.placed)
            if change == "rule":
                # 将默认线间距从工程原值改为 1 mil，不能用放宽后的规则许可直穿禁行区。
                spacing = next(t for t in placed["rule"]["spacing"].values() if t["isSetDefault"])
                spacing["tables"]["1"]["content"][0][0] = .0254
            elif change == "copper":
                placed["layers"][0]["locked"] = True
            else:
                placed["frames"][0][change] = {"width": 1, "net": "GND", "layer": 1, "locked": True}[change]
            with self.subTest(change=change), self.assertRaises(Refusal):
                search.check_frame(self.placed, placed)

    def test_recheck_geometry_priority_over_summary(self):
        before = deepcopy(self.placed)
        plan = search.propose(before, self.spec, BLOCK)
        actual = deepcopy(before)
        actual["lines"] = [
            {**{k:v for k,v in row.items() if k != "kind"}, "id": str(i), "locked": False}
            for i,row in enumerate(deepcopy(plan["ops"]))
        ]
        self.assertEqual(search.confirm(before,actual,self.spec,plan,BLOCK), plan["summary"]["length_mm"])
        self.assertEqual(before, self.placed)
        for change in ("shift", "missing", "extra", "locked", "layer", "net", "width", "rule", "via", "pin"):
            with self.subTest(change=change):
                b = deepcopy(actual)
                row = b["lines"][0]
                if change=="shift":
                    # 整段平移保持长度不变，仍必须拒绝。
                    row["start"][0]+=1
                    row["end"][0]+=1
                elif change=="missing": b["lines"].pop()
                elif change=="extra": b["lines"].append(deepcopy(row))
                elif change=="locked": row["locked"]=True
                elif change=="layer": row["layer"]=2
                elif change=="width": row["width"]+=.01
                elif change=="net": row["net"]="unapproved"
                elif change=="rule": b["rule"]["name"]="changed"
                elif change=="via": b["vias"].append({"id":"extra","blind":True})
                elif change=="pin": b["components"][0]["pads"][0]["x"]+=.01
                with self.assertRaises(Refusal):
                    search.confirm(before,b,self.spec,plan,BLOCK)
        with self.assertRaises(Refusal):
            search.confirm(before,actual,self.spec,plan,WALL)

    def test_search_failure_never_falls_back_or_marks_accepted(self):
        with patch.object(search, "_planner", side_effect=Refusal("无可用模型")):
            with self.assertRaisesRegex(Refusal,"无可用模型"):
                search.preview(self.root, 2)
        self.assertFalse(list(self.root.iterdir()))

    def test_no_replay_on_unconfirmed_edit_and_no_false_success(self):
        # 只模拟写入回执丢失。置件后的读数取自真实脱敏样板，不模拟成品成功。
        source=self.root/"seed"
        out=self.root/"candidate"
        out.mkdir()
        prior=dict(self.placed, frames=[])
        save(source/"intent.json",self.spec)
        save(source/"re-pcb.json",prior)
        save(source/"design-hashes.json",{"reopened":{"index":"test"}})
        options=load(HOME/"examples/case04/2mA-export.json")["options"]
        window=Mock()
        window.step.return_value=self.placed
        def trial(cli,index,spec,build,**kwargs):
            build(window,prior,out)
            self.fail("未确认的写入不应进入保存流程")
        edit=Mock(side_effect=[{},Refusal("未确认写入")])
        with patch.multiple(indicator, candidate=trial, trusted_design=Mock(return_value=None),
                            choices=Mock(return_value=options), outlines=Mock(return_value={}), apply=edit):
            with self.assertRaisesRegex(Refusal,"未确认写入"):
                indicator.layout(SimpleNamespace(output=out),source,strategy="learned",obstacles=BLOCK)
        self.assertEqual(edit.call_count,2)
        window.step.assert_called_once_with("pcb")
        plan=load(out/"route-proposal.json")
        actions=load(out/"operations.json")[1]["ops"]
        self.assertEqual([op for op in actions if op["kind"]=="line"],plan["ops"])
        self.assertFalse((out/"result.json").exists())
        self.assertFalse((out/"route-plan.html").exists())

    def test_cli_rejection_preserves_fresh_output(self):
        folder=self.root/"拒绝"
        cmd=[sys.executable,"-B","-X","utf8","mentor.py","--out",str(folder),
             "indicator-plan","--ma","2","--obstacle",*map(str,WALL[0])]
        answer=subprocess.run(cmd,cwd=HOME,capture_output=True,timeout=90)
        self.assertEqual(answer.returncode,2)
        self.assertFalse((folder/"route-plan.json").exists())

    def test_known_blocker_never_starts_editor(self):
        import mentor
        source = self.root / "未布线底稿"
        save(source / "intent.json", self.spec)
        for command in (["indicator"], ["indicator-layout", str(source)]):
            argv = ["mentor.py", "--out", str(self.root / "新目录"), *command,
                    "--strategy", "learned", "--obstacle", *map(str, WALL[0])]
            with patch.object(sys, "argv", argv), patch.object(mentor, "Client") as editor:
                with self.assertRaises(Refusal):
                    mentor.main()
                editor.assert_not_called()

    def test_keeps_existing_output(self):
        original=b"keep"
        (self.root/"route-proposal.json").write_bytes(original)
        with self.assertRaises(FileExistsError):
            search.preview(self.root,2)
        self.assertEqual((self.root/"route-proposal.json").read_bytes(), original)
