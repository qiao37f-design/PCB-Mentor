import unittest
from src.geometry.bodies import transform
from src.geometry.contact import Copper,rectangle,segments,connectivity,pad


def trace(a,b,r=2,layer=1):
    return Copper("L","A",frozenset([layer]),a,b,r)


class Geometry(unittest.TestCase):
    def test_segment_crossing(self):
        self.assertEqual(segments((1,1),(4,4),(1,4),(4,1)),0)
        self.assertEqual(segments((0,1),(1,1),(2,1),(3,1)),1)
        self.assertEqual(segments((0,0),(0,0),(1,0),(1,0)),1)

    def test_rect(self):
        self.assertEqual(rectangle([4,1,"L",4,5,1,5,1,1,4,1]),(1,1,4,5))
        self.assertIsNone(rectangle([4,1,"L",4,5,1,5,1,1,4,2]))
        self.assertIsNone(rectangle([0,1,"A",4,5,1,5,1,1,4,1]))

    def test_radius(self):
        a=trace((1,0),(10,0))
        self.assertTrue(a.contact(trace((2,4),(8,4))))
        self.assertFalse(a.contact(trace((2,4.0001),(8,4.0001))))
        self.assertFalse(a.contact(trace((2,0),(8,0),layer=2)))
        self.assertFalse(a.contact(trace((14,3),(15,5))))

    def test_pad_not_center(self):
        p=pad(dict(id="C",shape=["RECT",30,20,0],x=20,y=20,net="A",layer=1,rot=90),"C.1",{1,2})
        self.assertEqual(p.box,(10,5,30,35))
        self.assertTrue(p.contact(trace((3,20),(8,20))))
        self.assertFalse(p.contact(trace((1,1),(8,3))))

    def test_hole(self):
        v=Copper("V","N",frozenset([1,2]),(0,0),(0,0),10,hole=5)
        self.assertFalse(v.contact(trace((0,0),(1,0),1)))
        self.assertTrue(v.contact(trace((-15,0),(0,0),1,2)))

    def test_body_rotation(self):
        self.assertEqual(transform([-10,1,20,3],dict(layer=1,x=100,y=200,rot=90)),(97,190,99,220))

    def test_wrong_member(self):
        board=dict(layers=[dict(id=1),dict(id=2)],count=2,padCount=2,standalone=[],lines=[],
                   components=[dict(ref="J1",pads=[
                       dict(n=str(i),id=str(i),x=i*50,y=0,layer=1,net="A",shape=["RECT",10,10])
                       for i in (1,2)])],vias=[],fills=[],arcs=[],polylines=[],pours=[],poured=[])
        net={"A":["J1.1","J1.2"]}
        self.assertFalse(connectivity(board,net)["ok"])
        board["lines"].append(dict(id="L",layer=1,net="A",width=4,start=(53,0),end=(100,0)))
        self.assertTrue(connectivity(board,net)["ok"])
        board["lines"].append(dict(id="M",layer=1,net="B",width=4,start=(70,-10),end=(70,10)))
        result=connectivity(board,net)
        self.assertFalse(result["ok"])
        self.assertEqual(len(result["shorts"]),1)
        board["lines"].pop()
        board["pours"]=[{}]
        self.assertFalse(connectivity(board,net)["ok"])
