"""复盘图不可虚构失败路线，也不能在记录与重演不一致时继续出图。"""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import route_review as review
from src.eda.client import Refusal, load
from src.learning.route_rank import scorer


class RouteReviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = review.TARGET.read_text(encoding="utf8")
        cls.rows = load(review.REPORT / "tasks.json")
        cls.panels = dict(re.findall(r'<article class="sample" data-key="([^"]+)"(.*?)</article>', cls.html, re.S))

    def sample(self):
        name, task = list(review.training.generated(*review.training.BLIND[0]))[6]
        return task, deepcopy(self.rows["blind"][name])

    def test_local_page(self):
        js, = re.findall(r"<script>(.*?)</script>", self.html, re.S)
        digest = b64encode(sha256(js.encode("utf8")).digest()).decode()
        self.assertIn("script-src 'sha256-" + digest + "'", self.html)
        self.assertIn("default-src 'none'", self.html)
        self.assertNotRegex(self.html, r"https?://|file:/{2}|@@[A-Z]+@@|fetch\(|XMLHttpRequest")
        self.assertTrue(all(link.startswith("#") for link in re.findall(r'href="([^"]+)"', self.html)))

    def test_all_diagrams_match_recorded_completions(self):
        data = self.rows["testing"] | self.rows["blind"]
        self.assertEqual(len(self.panels), 96)
        self.assertEqual(set(self.panels), set(data))
        self.assertEqual(len(re.findall("<option ", self.html)), len(data))
        for name, panel in self.panels.items():
            cards = dict(re.findall(r'<figure data-method="(\w+)">(.*?)</figure>', panel, re.S))
            self.assertEqual(set(cards), {"fixed", "fixed24", "shortest", "trained"})
            for key, card in cards.items():
                row = data[name]["methods"][key]
                self.assertIn(f'试 {row["examined"]} 次', card)
                if row["cost"] is None:
                    self.assertNotIn("<polyline", card)
                    self.assertIn("未找到完整方案", card)
                else:
                    self.assertEqual(card.count("<polyline"), card.count("<circle")//2)
                    self.assertIn(f'{row["cost"][0]:.2f} mil · {row["cost"][1]} 折', card)

    def test_confirmed_route_coordinates(self):
        task, record = self.sample()
        results = review.replay(task, record, scorer())
        actual = review.scene("nested-06", task, record, results)
        self.assertIn(actual, self.html)
        self.assertEqual(results["trained"][0].points[0], task.pairs[0][1])
        self.assertEqual(results["trained"][0].points[-1], task.pairs[0][2])

    def test_wrong_reading_is_refused(self):
        task, record = self.sample()
        record["methods"]["fixed"]["examined"] += 1
        with self.assertRaisesRegex(Refusal, "复算不同"):
            review.replay(task, record, scorer())
        record["geometry"] = "invalid"
        with self.assertRaisesRegex(Refusal, "几何摘要"):
            review.replay(task, record, scorer())

    def test_check_does_not_replace_a_bad_page(self):
        with TemporaryDirectory() as folder:
            page = Path(folder) / "report.html"
            page.write_text("旧报告", encoding="utf8")
            with patch.object(sys, "argv", ["route_review.py", "--check", "--out", str(page)]), \
                    patch.object(review, "build", return_value=self.html):
                with self.assertRaisesRegex(Refusal, "复盘页"):
                    review.main()
            self.assertEqual(page.read_text(encoding="utf8"), "旧报告")
