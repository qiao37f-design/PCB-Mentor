"""空间索引只改变送检对象集合，不能替代逐边检查或影响原始定位。"""
from collections import Counter
from dataclasses import replace
from unittest import TestCase

from src.geometry.contact import Copper, EPS
from src.routing.local_geometry import TOP
from src.routing.local_maze import _lane_checks, maze
from src.routing.local_route import _issue
from src.routing.search import Task


class MazeIndexTests(TestCase):
    def setUp(self):
        self.pad = Copper("p", "N", TOP, (60, 60), (80, 80), rect=True, pin="P.1")
        self.near = Copper("q", "N", TOP, (115, 70), (115, 70), 8, pin="P.2", hole=3)
        self.other = Copper("r", "X", TOP, (165, 60), (180, 80), rect=True, pin="P.3")
        self.copper = Copper("s", "N", TOP, (110, 110), (110, 180), 5)
        self.task = Task((0, 0, 240, 240), (), ((self.pad, 7), (self.near, 6),
                         (self.other, 8), (self.copper, 4)), 10, 4, 8)
        self.ends = ((70, 70), (115, 70))
        self.calls = []

        def audit(active, net, path, *, terminals=None):
            self.calls.append(active)
            return _issue(active, net, path, terminals=terminals)

        self.index = _lane_checks(self.task, audit)

    def compare(self, path, ends, net="N", task=None):
        active = self.task if task is None else task
        count = len(self.calls)
        expected = _issue(active, net, path, terminals=ends)
        actual = self.index(active, net, path, terminals=ends)
        self.assertEqual(actual, expected)
        self.assertEqual(len(self.calls), count+1)
        return actual

    def test_endpoint_permission_depends_on_net_and_both_tips(self):
        edge = ((70, 70), (115, 70))
        self.assertIsNone(self.compare(edge, self.ends))
        self.assertEqual([o.key for o, _ in self.calls[-1].fixed], ["r"])
        self.assertIn("P.1", self.compare(edge, ((20, 20), (115, 70))))
        self.assertIn("P.2", self.compare(edge, ((70, 70), (145, 40))))
        self.assertIn("P.1", self.compare(edge, self.ends, "X"))
        self.assertIsNone(self.compare(edge[::-1], self.ends[::-1]))
        self.assertIn("P.3", self.compare(((115, 70), (170, 70)), self.ends))
        self.assertIn("中途搭接", self.compare(((90, 135), (140, 135)), self.ends))

    def test_clearance_limits_and_original_order(self):
        # 同一条水平通道上，改变纵向及横向端点与异网铜的距离。
        for delta in (-2*EPS, -EPS, -EPS/2, 0, EPS/2, EPS, 2*EPS):
            v = 165-5-8-delta
            h = 60-5-8-delta
            for a, b in (((140, 70), (v, 70)), ((172, 20), (172, h)),
                         ((145, 70), (195, 70)), ((35, 70), (195, 70))):
                for path in ((a, b), (b, a)):
                    self.compare(path, ((25, 25), (65, 25)))
        self.assertEqual(len(self.calls), 56)

    def test_other_snapshot_and_full_checks_bypass_index(self):
        other = replace(self.task, width=16)
        self.compare(self.ends, self.ends, task=other)
        self.assertIs(self.calls[-1], other)
        self.compare(self.ends, None)
        self.assertIs(self.calls[-1], self.task)
        self.compare(((70, 70), (90, 90)), self.ends)
        self.assertIs(self.calls[-1], self.task)

    def test_retry_rechecks_every_edge(self):
        # 直通通道被封死，第二轮需要再次实际检查相同图边。
        wall = Copper("wall", "", TOP, (1, 100), (239, 111), rect=True)
        task = replace(self.task, fixed=((wall, 4),))
        edges = Counter()

        def count(active, net, path, *, terminals=None):
            if terminals:
                edges[tuple(sorted(path))] += 1
            return _issue(active, net, path, terminals=terminals)

        summary = dict(assist=True, maze_runs=0, maze_nodes=0, maze_edges=0, ranked=0, maze_ranked=0)
        answer = maze(task, "N", (60, 45), (60, 180), count, summary, [])
        self.assertIsNone(answer)
        self.assertEqual(summary["maze_runs"], 2)
        self.assertEqual(sum(edges.values()), summary["maze_edges"])
        self.assertGreater(max(edges.values()), 1)
