"""模型只提出语义范围，几何、审批和回退由本机程序独立承担。"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from src.agent.local_change import task, inputs, accept, run, prompt, bind_task
from src.eda.client import Refusal, load
from src.optimization.local_contract import preview, recheck, _trial

REQUEST="请把两端实际引线合计最长的去耦电容靠近主控，移动不超过 190 mil，保持晶体与调试口不变。"
BOX=[1108,-1088,1210,-1040]


def answer(data, **changes):
    row=dict(action="去耦",target="C1",limit_mil=190,nets=["VDD33","GND"],keep=data["keep"])
    return json.dumps(dict(row,**changes),ensure_ascii=False)


class ChangeTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b,cls.spec,cls.hulls,cls.labels,cls.snapshot=inputs()

    def data(self, cap=220, margin=14, regions=None):
        return task(REQUEST,cap,self.b,self.spec,self.hulls,margin,regions or [])

    def plan(self, data):
        intent=accept(data,answer(data))
        return preview(self.b,self.spec,self.hulls,self.labels,intent,data["guard"])

    def test_request_only_narrows(self):
        d=self.data()
        self.assertEqual(d["cap_mil"],190)
        self.assertEqual(self.plan(d)["dy_mil"],190)
        for key in ("id","footprint","libraryUuid","source_path","sessionId","supplier","bodies"):
            self.assertNotIn('"'+key+'"',prompt(d))
        self.assertEqual(self.data(cap=100)["cap_mil"],100)
        with self.assertRaises(Refusal):
            accept(self.data(cap=100),answer(d))

    def test_written_limits_cannot_increase_permission(self):
        def given(text,cap=200):
            return task(text,cap,self.b,self.spec,self.hulls,14,[])
        for text,want in (("最多移动 90 mil",90),("平移上限为 2.54 毫米",100),
                          ("最多 2.53 mm，移动距离≤80密耳",80),("最大位移５０ｍｉｌ",50),
                          ("位移 <= 100 mils",100),("移动不超过 0.01 mm",0)):
            data=given(text)
            self.assertEqual(data["cap_mil"],want)
            with self.assertRaises(Refusal):
                accept(data,answer(data,limit_mil=want+1))
        self.assertIsNone(given("最多平移 2.54mm",None)["cap_mil"])
        for invalid in ("最多移动 3.5 mil","移动上限为 -20 mil"):
            with self.assertRaises(Refusal):
                given(invalid)

    def test_full_sweep_and_reopened_geometry(self):
        old=deepcopy(self.b)
        p=self.plan(self.data(regions=[BOX]))
        self.assertEqual(p["dy_mil"],144)
        self.assertEqual(p["clipped_by"]["first_blocked_mil"],145)
        self.assertAlmostEqual(p["reduction_mm"],7.3152)
        future,outline=_trial(self.b,self.hulls,"C1",144)
        self.assertEqual(recheck(self.b,future,self.hulls,outline,p),p["clock_after"])
        outline["C9"]=[10,10,30,30]
        with self.assertRaises(Refusal):
            recheck(self.b,future,self.hulls,outline,p)
        self.assertEqual(self.b,old)

    def test_stop_before_narrow_obstacle_even_if_final_pose_clear(self):
        p=self.plan(self.data(regions=[[1155,-1170,1160,-1169]]))
        self.assertLess(p["dy_mil"],75)
        self.assertEqual(p["clipped_by"]["index"],1)

    def test_clock_limit_is_part_of_authorization(self):
        p=self.plan(self.data(margin=440))
        self.assertLess(p["dy_mil"],190)
        self.assertEqual(p["clipped_by"]["reason"],"晶振保护余量")
        self.assertGreaterEqual(p["clock_after"]["minimum_mil"],440)
        with self.assertRaises(Refusal):
            self.plan(self.data(margin=600))

    def test_bad_limits_and_boxes(self):
        for cap in (True,0,-2,221,3.5):
            with self.assertRaises(Refusal):
                self.data(cap)
        for m in (-1,True,0,float('nan'),float('inf')):
            with self.assertRaises(Refusal):
                self.data(margin=m)
        for r in ([BOX,BOX],[[1,0,8,100]],[[1,1]],[[0,-200,float("nan"),-10]]):
            with self.assertRaises(Refusal):
                self.data(regions=r)

    def test_bad_proposals(self):
        d=self.data()
        for patch_ in (dict(target="C2"),dict(limit_mil=191),dict(nets=["GND"]),
                       dict(keep=["U1"]),dict(action="拒绝"),dict(apply=True),dict(limit_mil=True)):
            with self.assertRaises(Refusal):
                accept(d,answer(d,**patch_))
        with self.assertRaises(Refusal):
            accept(self.data(cap=None),answer(d))
        self.assertEqual(accept(d,answer(d,action="澄清",nets=[],target="",limit_mil=0))["action"],"澄清")

    def test_locked_rejection_no_writes(self):
        b,s,h,_,_=inputs(locked=True)
        d=task(REQUEST,190,b,s,h,14,[])
        self.assertIn("C1",d["keep"])
        with self.assertRaises(Refusal):
            accept(d,answer(d))
        self.assertEqual(accept(d,answer(d,action="拒绝",nets=[],target="",limit_mil=0))["action"],"拒绝")

    def test_different_request_scope_path_or_mode_rejects(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)
            src=path/"one"
            src.mkdir()
            other=path/"two"
            other.mkdir()
            a=bind_task(self.data(),src,self.snapshot,"自主")
            response=answer(a,task_id=a["task_id"])
            self.assertEqual(accept(a,response)["target"],"C1")
            self.assertIn(a["task_id"],prompt(a))
            self.assertNotIn(str(src),prompt(a))
            for invalid in (answer(a),response.replace(a["task_id"],"other"),
                            '{"task_id":"wrong",'+response[1:]):
                with self.assertRaises(Refusal):
                    accept(a,invalid)
            for args in ((dict(self.data(),request="查看上次结果"),src,self.snapshot,"自主"),
                         (self.data(margin=20),src,self.snapshot,"自主"),
                         (self.data(regions=[BOX]),src,self.snapshot,"自主"),
                         (self.data(),other,self.snapshot,"自主"),
                         (self.data(),src,{"new":"sample"},"自主"),
                         (self.data(),src,self.snapshot,"协作")):
                with self.assertRaises(Refusal):
                    accept(bind_task(*args),response)

    def test_autonomous_stale_answer_stops_before_connection(self):
        with TemporaryDirectory() as temp:
            root=Path(temp)
            src=root/"source"
            src.mkdir()
            d=bind_task(self.data(),src,self.snapshot,"自主")
            a=SimpleNamespace(request="这次只查看，不要动板",cap=190,clock_margin=14,reserve=[],
               source=src,mode="自主",intent=root/"intent.json",locked_example=False,
               apply=True,approved=None,out=root/"result")
            a.intent.write_text(answer(d,task_id=d["task_id"]),encoding="utf8")
            with patch("src.agent.local_change.inputs",return_value=(self.b,self.spec,self.hulls,self.labels,self.snapshot)), \
                 patch("src.agent.local_change.Client") as editor, patch("builtins.print"):
                with self.assertRaisesRegex(Refusal,"任务不符"):
                    run(a)
                editor.assert_not_called()
            self.assertFalse(load(a.out/"stopped.json")["editor_started"])

    def test_stale_or_empty_review_never_starts_editor(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            a=SimpleNamespace(request=REQUEST,cap=190,clock_margin=14,reserve=[BOX],
               source=root/"source",mode="协作",intent=root/"intent.json",locked_example=False,
               apply=False,approved=None,out=root/"preview")
            a.source.mkdir()
            d=bind_task(self.data(cap=190,regions=[BOX]),a.source,self.snapshot,"协作")
            a.intent.write_text(answer(d,task_id=d["task_id"]),encoding="utf8")
            with patch("src.agent.local_change.inputs",return_value=(self.b,self.spec,self.hulls,self.labels,self.snapshot)), \
                 patch("src.agent.local_change.Client") as editor:
                with patch("builtins.print"):
                    run(a)
                a.approved=a.out/"proposal.json"
                a.apply=True
                a.clock_margin=15
                changed=bind_task(self.data(cap=190,margin=15,regions=[BOX]),a.source,self.snapshot,"协作")
                a.intent.write_text(answer(changed,task_id=changed["task_id"]),encoding="utf8")
                a.out=root/"attempt"
                with self.assertRaises(Refusal),patch("builtins.print"):
                    run(a)
                self.assertFalse(load(a.out/"stopped.json")["editor_started"])
                a.clock_margin=14
                a.out=root/"empty"
                a.approved=root/"empty.json"
                a.approved.write_text("  ",encoding="utf8")
                with self.assertRaises(Refusal):
                    run(a)
                editor.assert_not_called()
