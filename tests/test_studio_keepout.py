"""自定义禁行区只用于本机试算。使用公开教学记录，不启动编辑器。"""
from fractions import Fraction
from math import ulp
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.agent.tasks import QUESTIONS
from src.eda.client import Refusal, load
from src.studio import eda, planning, worker

DEFAULT = {"x": "7", "y": "7.75", "width": "1.2", "height": "1"}


def custom(ma=2, **overrides):
    return dict(text=QUESTIONS["M05"].replace("2mA", str(ma)+"mA"),
                routing="custom", rectangle=dict(DEFAULT, **overrides))


class KeepoutPreview(TestCase):
    def setUp(self):
        folder = TemporaryDirectory(prefix="离线 禁行区 ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_matches_original_obstacle_with_exact_units(self):
        data = custom(x="7.0612", y="7.747", width="1.0668", height="1.016")
        self.assertEqual(planning.options(data, preview=True),
                         planning.options(dict(text=data["text"], routing="avoid"), preview=True))
        # 每条边与真值相比只允许向外，且误差小于一个浮点间隔。
        for i, n in enumerate((70000, -87500, 82000, -77500)):
            value = planning.rectangle(DEFAULT)[i]
            error = Fraction(value) - Fraction(n, 254)
            self.assertGreaterEqual(error * (-1 if i < 2 else 1), 0)
            self.assertLess(abs(error), Fraction(ulp(value)))

    def test_positive_open_bounds_no_rounding(self):
        for key in DEFAULT:
            for value in (True, 1, None, [], {}, 0.4, float("nan"), float("inf"), "1e-2", ".5", "1.",
                          "-1", "0", "0.0000", "+1", " 1", "1\n", "１", "", "0.10001", "NaN"):
                with self.subTest(key=key, value=value), self.assertRaises(Refusal):
                    planning.options(custom(**{key: value}), preview=True)
        for width, height in (("8.24", "1"), ("1", "6.474"), ("8.2401", "1"), ("99", "99")):
            with self.assertRaises(Refusal):
                planning.options(custom(width=width, height=height), preview=True)
        near = planning.rectangle(custom(width="8.2399", height="6.4739")["rectangle"])
        self.assertAlmostEqual(near[2], 600 - 1/254)
        self.assertAlmostEqual(near[1], -560 + 1/254)

    def test_reject_missing_and_extra_fields(self):
        for bad in (custom(other=""), dict(custom(), path="xx"), dict(custom(), routing="avoid"),
                    dict(custom(), routing="learned"), dict(custom(), routing="template"),
                    dict(custom(), rectangle=["1"]*4), dict(custom(), rectangle={}),
                    dict(custom(), rectangle=None), dict(custom(), rectangle=dict(x="2"))):
            with self.subTest(bad=bad), self.assertRaises(Refusal):
                planning.options(bad, preview=True)
        for bad in (custom(3), custom(3.5)):
            with self.assertRaises(Refusal):
                planning.try_routes(bad, self.root, lambda _: None)

    def test_real_creation_never_receives_preview_coordinates(self):
        exe = self.root/"lceda-pro.exe"
        exe.touch()
        for mode in ("custom", "template", "avoid", "learned"):
            packet = dict(op="build", eda=str(exe), projects=str(self.root), approved=True,
                          data=dict(custom(), routing=mode))
            with patch.object(eda, "DesktopClient") as editor, patch.object(eda, "generate") as create, \
                    patch("src.pcb.indicator_search.preflight") as plan:
                with self.assertRaises(Refusal):
                    eda.run(packet, self.root, lambda _: None)
                editor.assert_not_called()
                create.assert_not_called()
                plan.assert_not_called()

    def test_result_and_replay_use_the_same_rectangle(self):
        for current in (2, 4):
            out = self.root / str(current)
            item = worker.execute(dict(op="route-example", data=custom(current)), out, lambda _: None)
            plan = load(out / "route-plan.json")
            self.assertEqual(item["route_profile"], "custom")
            self.assertIsNone(item["agent"])
            self.assertFalse(item.get("design"))
            self.assertEqual(item["rectangle"], DEFAULT)
            self.assertEqual(plan["current_ma"], current)
            self.assertIs(type(plan["current_ma"]), int)
            self.assertEqual(plan["original"]["conflicts"], ["LED_A"])
            self.assertFalse(plan["verified"])
            args = item["preview_command"].split()
            self.assertEqual(args[:9], ["py", "-3", "-B", "-X", "utf8", "mentor.py",
                                        "indicator-plan", "--ma", str(current)])
            self.assertEqual(args[9], "--obstacle")
            self.assertEqual([list(map(float, args[10:]))], plan["obstacles"])
            self.assertIn("上边距 7.75", (out/"report.html").read_text("utf8"))

    def test_clear_rectangle_is_not_reported_as_missing(self):
        task = custom(x="0.5", y="0.5", width="1", height="1")
        item = planning.try_routes(task, self.root, lambda _: None)
        self.assertIn("已避开", item["note"])
        self.assertNotIn("没有附加禁行区", item["note"])

    def test_blocked_then_no_fallback(self):
        task = custom(x="0.254", y="7.112", width="14.732", height="0.254")
        with self.assertRaisesRegex(Refusal, "缩小或移动"):
            planning.try_routes(task, self.root, lambda _: None)
        self.assertFalse(list(self.root.iterdir()))

    def test_reject_mismatched_preview(self):
        fake = dict(stage="preview", verified=False, report="route-plan.html", current_ma=2,
                    obstacles=[], original={}, proposed={})
        with patch("src.pcb.indicator_search.preview", return_value=fake):
            with self.assertRaisesRegex(Refusal, "条件不符"):
                planning.try_routes(custom(), self.root, lambda _: None)
