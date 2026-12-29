"""用通用投影与边相交算法复核正交快速路径，避免用优化实现自证。"""
from dataclasses import replace
from itertools import product
from math import dist
from random import Random
from unittest import TestCase

from src.geometry.contact import Copper, EPS, line_box, segments


def reference(a, b, c, d):
    def side(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])

    def project(p, q, r):
        dx, dy = r[0]-q[0], r[1]-q[1]
        if not dx and not dy:
            return dist(p, q)
        t = min(1, max(0, ((p[0]-q[0])*dx+(p[1]-q[1])*dy)/(dx*dx+dy*dy)))
        return dist(p, (q[0]+t*dx, q[1]+t*dy))

    if side(a,b,c)*side(a,b,d)<0 and side(c,d,a)*side(c,d,b)<0:
        return 0.0
    return min(project(a,c,d),project(b,c,d),project(c,a,b),project(d,a,b))


class AxisDistance(TestCase):
    def test_segment_projected_distance(self):
        points=list(product((-3.4,0.,7.3), repeat=2))
        for a,b,c,d in product(points, repeat=4):
            self.assertAlmostEqual(segments(a,b,c,d),reference(a,b,c,d),delta=1e-10)

    def test_corner_and_epsilon(self):
        for slack in (-2*EPS,-EPS,0,EPS,2*EPS):
            value=line_box((2,-4-slack),(6,-4-slack),(9,0,12,2))
            self.assertAlmostEqual(value,dist((6,-4-slack),(9,0)),delta=1e-12)
        # 斜线包围框覆盖矩形并不足以认定碰撞。
        self.assertGreater(line_box((0,0),(10,10),(1,6,2,7)),2)

    def test_all_sides_outside_and_inside(self):
        rng=Random(551020)
        for n in range(1300):
            x,y=(rng.uniform(-700,300) for _ in range(2))
            u,v=x+rng.uniform(1,350),y+rng.uniform(1,350)
            a,b=[rng.uniform(-720,540) for _ in range(2)],[rng.uniform(-720,540) for _ in range(2)]
            axis=n%2
            b[axis]=a[axis]
            sides=[(x,y),(x,v),(u,v),(u,y),(x,y)]
            inner=any(x<=p[0]<=u and y<=p[1]<=v for p in (a,b))
            truth=0 if inner else min(reference(a,b,p,q) for p,q in zip(sides,sides[1:]))
            for p,q in ((a,b),(b,a)):
                self.assertAlmostEqual(line_box(p,q,(x,y,u,v)),truth,delta=1e-9)

    def test_copper_bounds_belong_to_one_reading(self):
        a,b=[0,0],[12,7]
        part=Copper("p","X",frozenset([1]),a,b,2)
        self.assertEqual(part.box,(-2,-2,14,9))
        a[0]=40
        b[1]=90
        self.assertEqual(part.a,(0,0))
        self.assertEqual(part.b,(12,7))
        self.assertEqual(replace(part,radius=3).box,(-3,-3,15,10))
