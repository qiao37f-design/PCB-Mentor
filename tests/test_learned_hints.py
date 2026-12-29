"""通道建议只接受几何输入，候选仍须由原求解器独立精检。"""
from itertools import pairwise
from pathlib import Path
import unittest
from unittest.mock import patch

from scripts.train_hints import cases
from src.eda.client import Refusal
from src.geometry.contact import Copper
from src.routing import learned_hints as hints
from src.routing.local_geometry import TOP
from src.routing.local_route import _issue
from src.routing.search import Task


def fixture(n):
    bars = [(38+40*i, -99 if i%2 else -8, 42+40*i, 8 if i%2 else 99) for i in range(n)]
    fixed = tuple((Copper(str(i), "", TOP, b[:2], b[2:], rect=True), 5) for i,b in enumerate(bars))
    end = (40*(n+1), 0)
    return Task((-25,-100,250,100), (), fixed, 8, 5, 5), (0,0), end


class HintTests(unittest.TestCase):
    def test_alternating(self):
        for n in range(1,5):
            task, a, b = fixture(n)
            paths, count = hints.suggest(task, "信号", a, b)
            self.assertTrue(paths)
            self.assertGreaterEqual(count, len(paths))
            self.assertIsNone(_issue(task, "信号", paths[0]))
            self.assertEqual((paths,count), hints.suggest(task,"另一个名字",a,b))

    def test_shape_and_count(self):
        for _, _, task, a, b in cases(35607, 48):
            paths, count = hints.suggest(task, "待连", a, b)
            self.assertEqual(count, len(list(hints.candidates(task,"待连",a,b))))
            self.assertLessEqual(count,64)
            self.assertLessEqual(len(paths),8)
            self.assertEqual(len(set(paths)),len(paths))
            for p in paths:
                self.assertEqual((a,b),(p[0],p[-1]))
                for x,y in p[1:-1]:
                    self.assertEqual((x,y),(round(x,2),round(y,2)))
                for (x,y),(u,v) in pairwise(p):
                    self.assertTrue(x==u or y==v or abs(abs(x-u)-abs(y-v)) < 1e-8)

    def test_no_applicable_lane(self):
        task, a, b = fixture(0)
        self.assertEqual(hints.suggest(task,"S",a,b), ((),0))
        task, a, b = fixture(2)
        self.assertEqual(hints.suggest(task,"S",(.004,0),b), ((),0))

    def test_missing_or_changed(self):
        task, a, b = fixture(2)
        self.addCleanup(hints._weights.cache_clear)
        for file in (Path(__file__),Path(__file__).with_suffix(".missing")):
            with patch.object(hints,"MODEL",file), self.assertRaises(Refusal):
                hints._weights.cache_clear()
                hints.suggest(task,"S",a,b)
