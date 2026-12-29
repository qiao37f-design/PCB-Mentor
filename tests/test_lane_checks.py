"""只在单轴距离已足以排除接触时跳过远处铜。单条边与整条路径仍须实际校验。"""
from random import Random
from unittest import TestCase
from src.eda.client import load
from src.eda.flow import HOME
from src.geometry.contact import EPS
from src.pcb.actions import pins
from src.routing.local_geometry import geometry
from src.routing.local_maze import _lane_checks
from src.routing.local_route import _issue


class LaneTests(TestCase):
    def setUp(self):
        raw=load(HOME/"examples/case03/F3.json")["board"]
        nets={n:sorted(k for k,p in pins(raw).items() if p["net"]==n) for n in raw["nets"]}
        self.task=geometry(raw, nets, [[288,-694,338,-688],[322,-733,599,-727]])[0]
        self.ends=((329.7,-670),(329.7,-755))
        self.seen=[]
        def record(active, net, points, *, terminals=None):
            self.seen.append(active)
            return _issue(active, net, points, terminals=terminals)
        self.inspect=_lane_checks(self.task,record)

    def same(self, points, ends):
        ref=_issue(self.task, "BUS_B", points, terminals=ends)
        self.assertEqual(ref,self.inspect(self.task,"BUS_B",points,terminals=ends))

    def test_adjacent_to_clearance_limits(self):
        count=0
        for obj,gap in self.task.fixed:
            for axis in (0,1):
                for direction in (-1,1):
                    for slack in (-2*EPS, -EPS/2, 0, EPS/2, 2*EPS):
                        value=obj.box[axis+(2 if direction==1 else 0)]+direction*(self.task.width/2+gap+slack)
                        p,q=[0.,0.],[0.,0.]
                        p[axis]=q[axis]=value
                        p[1-axis],q[1-axis]=obj.box[1-axis]-8,obj.box[3-axis]+8
                        self.same((tuple(p),tuple(q)),self.ends)
                        self.same((tuple(q),tuple(p)),self.ends)
                        count+=2
        self.assertEqual(len(self.seen),count)
        self.assertTrue(any(len(active.fixed)<len(self.task.fixed) for active in self.seen))

    def test_no_shortcut_for_full_path_or_diagonal(self):
        before,after=self.ends
        self.same((before,(350,-690),(330,-710),after),None)
        self.same(((100,-135),(160,-195)),self.ends)
        self.assertEqual(len(self.seen),2)
        self.assertTrue(all(active is self.task for active in self.seen))

    def test_axis_cache_changes_neither_direction_nor_decision(self):
        rng=Random(531007)
        for _ in range(64):
            a,b=tuple((rng.randrange(50,550),rng.randrange(-860,-40)) for _ in range(2))
            self.same((a,(a[0],b[1])),self.ends)
            self.same((a,(b[0],a[1])),self.ends)
        self.assertEqual(len(self.seen),128)
