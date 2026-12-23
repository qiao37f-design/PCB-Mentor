"""原理图预检。使用合成的两个端点定位网格错误，不计为真实工程结果。"""
import unittest
from src.eda.client import Refusal
from src.schematic.taps import stubs


class Stubs(unittest.TestCase):
    def setUp(self):
        self.spec={"nets":{"VCC":["D1.1"]},"unused":["D1.2"],"pin_names":{"D1.1":"A"}}
        self.places=[dict(ref="D1",pins=[
            dict(n="1",x=25,y=60,direction=180,name="A"),
            dict(n="2",x=75,y=60,direction=0,name="K")])]

    def test_only_used(self):
        self.assertEqual(stubs(self.spec,self.places),[
            dict(pin="D1.1",net="VCC",lines=[[25,60,-30,60]])])

    def test_snap(self):
        self.places[0]["pins"][0]["y"]=64
        with self.assertRaisesRegex(Refusal,"网格"):
            stubs(self.spec,self.places)

    def test_unlisted(self):
        self.spec["unused"]=[]
        with self.assertRaises(Refusal):
            stubs(self.spec,self.places)

    def test_used_and_unused(self):
        self.spec["unused"].append("D1.1")
        with self.assertRaises(Refusal):
            stubs(self.spec,self.places)

    def test_swapped_symbol(self):
        self.spec["pin_names"]["D1.1"]="K"
        with self.assertRaisesRegex(Refusal,"脚名"):
            stubs(self.spec,self.places)
