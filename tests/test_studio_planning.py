"""桌面布线预览只运行内置教学板。预检失败时不可启动编辑器。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.agent.tasks import QUESTIONS
from src.eda.client import Refusal, fresh_dir, load
from src.studio import eda, planning, worker

TEXT = QUESTIONS["M05"]


class RouteInterface(TestCase):
    def test_only_named_profiles(self):
        self.assertEqual(planning.options({}), {})
        self.assertEqual(planning.options({"text": TEXT}), {})
        self.assertEqual(planning.options({"text": TEXT, "routing": "template"}), {})
        self.assertEqual(planning.options({"text": TEXT, "routing": "learned"}),
                         {"strategy": "learned", "obstacles": ()})
        self.assertEqual(planning.options({"text": TEXT, "routing": "avoid"}),
                         {"strategy": "learned", "obstacles": ((278, -345, 320, -305),)})
        for invalid in ({"routing": "avoid"}, {"text": TEXT, "routing": []},
                        {"text": TEXT, "routing": ""}, {"text": TEXT, "routing": "automatic"},
                        {"text": TEXT, "routing": "avoid", "obstacles": []},
                        {"text": TEXT, "routing": "avoid", "approved": True}):
            with self.subTest(invalid=invalid), self.assertRaises(Refusal):
                planning.options(invalid)
        with self.assertRaises(Refusal):
            planning.options({"text": TEXT, "routing": "template"}, preview=True)

    def test_no_editor_or_online_request(self):
        with TemporaryDirectory() as t, patch.object(eda, "DesktopClient") as editor, \
             patch("socket.create_connection", side_effect=AssertionError("不应联网")):
            for ma, route, bends, length in ((2,"learned",2,14.843751), (2,"avoid",6,15.860695),
                                             (4,"avoid",6,15.860695)):
                with self.subTest(ma=ma, route=route):
                    dest = fresh_dir(Path(t) / (route + str(ma)))
                    req = dict(op="route-example", data=dict(text=TEXT.replace("2mA", str(ma)+"mA"), routing=route))
                    item = worker.execute(req, dest, lambda _: None)
                    self.assertTrue(item["routing"])
                    self.assertIsNone(item["agent"])
                    self.assertFalse(item.get("design"))
                    self.assertEqual(item["verdict"], "info")
                    self.assertEqual(item["route_profile"], route)
                    plan = load(dest / "route-plan.json")
                    self.assertFalse(plan["verified"])
                    self.assertEqual(plan["stage"], "preview")
                    self.assertEqual(plan["original"]["conflicts"], ["LED_A"] if route == "avoid" else [])
                    self.assertEqual(plan["proposed"]["length_mm"], length)
                    self.assertEqual(plan["proposed"]["bends"], bends)
                    self.assertTrue((dest / "route-plan.html").is_file())
                    self.assertTrue((dest / "report.html").is_file())
                    self.assertNotIn("密钥", json.dumps(item, ensure_ascii=False))
            editor.assert_not_called()

    def test_non_sample_never_uses_a_nearby_current(self):
        with TemporaryDirectory() as t:
            invalid = {"text": TEXT.replace("2mA", "3.5mA"), "routing": "learned"}
            with self.assertRaises(Refusal):
                planning.try_routes(invalid, Path(t), lambda _: None)
            self.assertFalse(list(Path(t).iterdir()))

    def test_failed_preflight_never_opens_or_creates(self):
        with TemporaryDirectory() as t, patch.object(eda, "DesktopClient") as editor, \
             patch.object(eda, "generate") as create, \
             patch("src.pcb.indicator_search.preflight", side_effect=Refusal("该禁区无解")) as preflight:
            root = Path(t)
            exe = root / "lceda-pro.exe"
            exe.touch()
            req = dict(op="build", eda=str(exe), projects=t, approved=True,
                       data=dict(text=TEXT, routing="avoid"))
            with self.assertRaisesRegex(Refusal, "无解"):
                eda.run(req, root, lambda _: None)
            preflight.assert_called_once_with(2, obstacles=((278, -345, 320, -305),))
            editor.assert_not_called()
            create.assert_not_called()

    def test_reject_unapproved_build(self):
        with TemporaryDirectory() as t, patch.object(eda, "DesktopClient") as editor:
            with self.assertRaises(Refusal):
                eda.run(dict(op="build", data=dict(text=TEXT, routing="avoid")), Path(t), lambda _: None)
            editor.assert_not_called()
