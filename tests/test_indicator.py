"""指示板实机快照与故意篡改的输入。"""
import unittest
from src.eda.client import load,Refusal
from src.eda.flow import HOME
from src.schematic.indicator import checked_intent,parse,design,select,circuit
from src.inspection.probe import verify_probe
from src.inspection.benchmark import measurements
from src.geometry.contact import pad


class Indicator(unittest.TestCase):
    def setUp(self):
        self.read=load(HOME/"examples/case04/4mA.json")
        self.request=load(HOME/"examples/indicator.json")
        self.text=self.request["request"]
        self.probe=load(HOME/"examples/case04/probe.json")

    def test_two_real_inputs(self):
        for value,code,bound in [(4,"C21190",3.5),(2,"C22975",1.75)]:
            d=load(HOME/f"examples/case04/{value}mA.json")
            spec=d["spec"]
            current=design(dict(self.request,request=spec["request"]))
            self.assertEqual(checked_intent(spec),spec)
            self.assertEqual(checked_intent(current),current)
            self.assertEqual(current,dict(spec,strategy=current["strategy"]))
            self.assertIn(f"2 个候选型号中，{value//2} 个满足",current["strategy"])
            v=select(parse(spec["request"]))[1]
            self.assertEqual((v["supplier"],v["i_upper_ma"]),(code,bound))
            self.assertTrue(measurements(d)["ok"])
            self.assertEqual(next(c for c in d["board"]["components"] if c["ref"]=="R1")["supplier"],code)

    def test_legacy_record_cannot_change_selection(self):
        prior=self.read["spec"]
        with self.assertRaises(Refusal):
            checked_intent(dict(prior,strategy="强制选用"))
        prior["candidates"][0]["eligible"]=False
        with self.assertRaises(Refusal):
            checked_intent(prior)

    def test_missing(self):
        with self.assertRaisesRegex(Refusal,"直流电压"):
            parse("画一块两层红色指示灯板，电流上限 4 mA")

    def test_out_of_scope(self):
        for s in (self.text+"再加一个负载",self.text.replace("3.3","5"),self.text.replace("直流","交流"),
                  self.text.replace("4 mA","8mA"),self.text+"1脚接正极",self.text.replace("正极","负极")):
            with self.subTest(s=s),self.assertRaises(Refusal):
                parse(s)

    def test_no_safe_resistor(self):
        with self.assertRaisesRegex(Refusal,"电阻"):
            select(parse(self.text.replace("4 mA","1 mA")))

    def test_current_limits_must_survive_numeric_roundtrip(self):
        # 不能把略低于 1.75 mA 的严格限制放宽为 1.75 mA。
        for n in ("1.749999999999999999", "3.4999999999999999999", "0."+"0"*400+"1"):
            with self.subTest(n=n), self.assertRaisesRegex(Refusal, "精度"):
                parse(self.text.replace("4 mA", n+" mA"))

    def test_exact_current_boundaries(self):
        for n, ohm in [("1.750", 2000), ("3.499999", 2000), ("3.50", 1000)]:
            req = parse(self.text.replace("4 mA", n+" mA"))
            self.assertEqual(select(req)[1]["ohm"], ohm)
        with self.assertRaisesRegex(Refusal, "1.75 mA"):
            select(parse(self.text.replace("4 mA", "1.74999 mA")))

    def test_pin_polarity(self):
        parts=self.read["sch"]["parts"]
        c=next(c for c in parts if c["ref"]=="D1")
        self.assertEqual(len(circuit(self.read["spec"],parts)),3)
        c["pins"][0]["name"]="?"
        with self.assertRaisesRegex(Refusal,"极性"):
            circuit(self.read["spec"],parts)

    def test_negative_quarter(self):
        p=next(c for c in self.read["board"]["components"] if c["ref"]=="D1")["pads"][0]
        self.assertIsNotNone(pad(dict(p,rot=-90.00000000000001),"D1.1",{1,2}))
        self.assertIsNone(pad(dict(p,rot=-89.99),"D1.1",{1,2}))

    def test_probe(self):
        result=verify_probe(self.probe,self.read["board"],self.read["spec"])
        self.assertEqual((result["rows"],result["pins"]),(8,6))
        table=self.probe["pins"]
        table["rows"][0][table["fields"].index("NET_NAME")]="wrong"
        with self.assertRaisesRegex(Refusal,"网络不符"):
            verify_probe(self.probe,self.read["board"],self.read["spec"])

    def test_missing_probe(self):
        self.probe["pins"]["rows"].pop(0)
        with self.assertRaisesRegex(Refusal,"缺少焊盘"):
            verify_probe(self.probe,self.read["board"],self.read["spec"])
