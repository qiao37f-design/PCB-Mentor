"""依据端口边界与独立复阻抗公式验证理想模型，不把教学数据当作真实板卡。"""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
import random
import unittest

from src.lab.model import evaluate, read, validate
from src.lab.line import port, step
from src.lab.supply import impedance, resonance, sweep, HIGH, LOW


class LineTests(unittest.TestCase):
    def setUp(self):
        self.c = read()["line"]

    def test_known_mismatch(self):
        m = step(self.c)
        self.assertEqual(m["launch_v"], 2/3)
        self.assertEqual(m["source_gamma"], -1/3)
        self.assertEqual(m["limit_v"], 6/7)
        self.assertEqual(m["arrivals"][1]["far_v"], 1)
        self.assertAlmostEqual(m["arrivals"][3]["far_v"], 5/6)
        self.assertAlmostEqual(m["arrivals"][2]["near_v"], 8/9)

    def test_equal_terminations(self):
        m = step(dict(self.c, source_ohm=50, load_ohm=50, delay_ns=.35))
        self.assertEqual(m["launch_v"], .5)
        self.assertEqual(m["arrivals"][1]["ns"], .35)
        self.assertTrue(all(e["far_v"] == .5 and e["near_v"] == .5 for e in m["arrivals"][1:]))
        self.assertTrue(m["port"]["return_loss_infinite"])
        self.assertEqual(m["port"]["vswr"], 1)

    def test_open_and_short(self):
        for load, expected, coefficient in [("open", 1, 1), (0, 0, -1)]:
            m = step(dict(self.c, source_ohm=50, load_ohm=load))
            self.assertEqual(m["port"]["gamma"], coefficient)
            self.assertTrue(m["port"]["vswr_infinite"])
            self.assertTrue(all(e["far_v"] == expected for e in m["arrivals"][1:]))
            self.assertEqual(m["arrivals"][2]["near_v"], expected)
            self.assertEqual(m["port"]["return_loss_db"], 0)

    def test_lossless_nonsettling(self):
        for term in (0, "open"):
            m = step(dict(self.c, source_ohm=0, load_ohm=term))
            self.assertIsNone(m["limit_v"])
            self.assertFalse(m["converges"])
            self.assertEqual(m["arrivals"][1]["far_v"], 2 if term == "open" else 0)
            self.assertEqual(m["arrivals"][3]["far_v"], 0)

    def test_no_spurious_infinity_in_json(self):
        for load in (0, 50, "open"):
            json.dumps(step(dict(self.c, load_ohm=load)), allow_nan=False)

    def test_rf_reference_identity(self):
        result = port(50, 75)
        self.assertEqual(result["gamma"], .2)
        self.assertAlmostEqual(result["vswr"], 1.5)
        self.assertAlmostEqual(result["return_loss_db"], 13.9794000867)
        self.assertAlmostEqual(result["reflected"], .04)
        self.assertAlmostEqual(port(50, 50/3)["gamma"], -.5)

    def test_reflected_power_conservation(self):
        for resistance in (.001, 11, 50, 73.4, 3500):
            m = port(50, resistance)
            self.assertAlmostEqual(m["delivered"], (1+m["gamma"])**2 * 50/resistance)
            self.assertEqual(m["reflected"]+m["delivered"], 1)
            self.assertAlmostEqual(m["vswr"], max(resistance/50, 50/resistance), delta=1e-6)

    def test_total_waves_from_boundaries(self):
        # 用总波而非增量再算，两端各延迟一拍。负载电流由行波计算，短路时也不能写成零。
        rnd = random.Random(27)
        for _ in range(73):
            z, rs, rl = rnd.uniform(1, 500), rnd.uniform(0, 90), rnd.uniform(0, 700)
            m = step(dict(self.c, z0_ohm=z, source_ohm=rs, load_ohm=rl))
            backward = near = far = 0
            for i, e in enumerate(m["arrivals"]):
                if i % 2:
                    current = 2*forward/(rl+z)
                    far = current*rl
                    backward = far-forward
                else:
                    current = (1-2*backward)/(rs+z)
                    near = 1-current*rs
                    forward = near-backward
                self.assertAlmostEqual(near, e["near_v"], places=10)
                self.assertAlmostEqual(far, e["far_v"], places=10)


class SupplyTests(unittest.TestCase):
    def setUp(self):
        self.c = read()["supply"]

    def test_series_resonance(self):
        cap = self.c["first"]
        self.assertAlmostEqual(resonance(cap), 1e9/(2*math.pi*math.sqrt(80)))
        w = 2*math.pi*resonance(cap)
        z = complex(.03, 5e-9*w)
        self.assertAlmostEqual(impedance(self.c, resonance(cap))[0], abs(z*.01/(z+.01)))

    def test_complex_voltage_divider(self):
        for i in range(501):
            f = LOW*10**(i/100)
            w = 2*math.pi*f
            z0 = complex(.03, 5e-9*w)
            z1 = complex(.01, .8e-9*w-1/(w*100e-9))
            z2 = complex(.01, .5e-9*w-1/(w*1e-9))
            a, b = impedance(self.c, f)
            self.assertAlmostEqual(abs(z0*z1/(z0+z1)), a, places=10)
            self.assertAlmostEqual(abs(z0*z1*z2/(z0*z1+z1*z2+z2*z0)), b, places=10)

    def test_interior_peak_not_endpoint(self):
        data = sweep(self.c)
        p = data["peak"]
        f = p["hz"]
        self.assertTrue(data["first_hz"] < f < data["second_hz"])
        self.assertTrue(146.44e6 < f < 146.46e6)
        self.assertGreater(p["ratio"], 30)
        self.assertAlmostEqual(p["both_ohm"]/p["single_ohm"], p["ratio"])
        for ratio in (.995, 1.005):
            self.assertGreater(p["both_ohm"], impedance(self.c, f*ratio)[1])
        self.assertEqual(data["samples"][0][0], LOW)
        self.assertEqual(data["samples"][-1][0], HIGH)

    def test_damping_no_peak_and_coincident_resonances(self):
        other = self.c["second"]
        first = sweep(self.c)["peak"]
        other["esr_mohm"] = 250
        self.assertLess(sweep(self.c)["peak"]["both_ohm"], first["both_ohm"])
        other["esr_mohm"] = 10000
        self.assertIsNone(sweep(self.c)["peak"])
        self.c["second"] = self.c["first"].copy()
        self.assertIsNone(sweep(self.c)["peak"])

    def test_reverse_order_and_sharp_peak(self):
        self.c["first"]["esr_mohm"] = self.c["second"]["esr_mohm"] = .1
        self.c["feed_mohm"] = .1
        peak = sweep(self.c)["peak"]
        self.c["first"], self.c["second"] = self.c["second"], self.c["first"]
        p = sweep(self.c)["peak"]
        self.assertAlmostEqual(p["hz"]/peak["hz"], 1)
        self.assertAlmostEqual(p["both_ohm"]/peak["both_ohm"], 1)
        self.assertGreater(p["both_ohm"], 100)

    def test_resonance_outside_window(self):
        for key in ["first","second"]:
            self.c[key].update(esl_nh=.001,cap_nf=.001)
        self.assertIsNone(sweep(self.c)["peak"])


class ModelInputTests(unittest.TestCase):
    def test_invalid_quantities(self):
        for wrong in (False, True, None, .0000005, -1, math.inf, math.nan, "1", 20000, []):
            data = read()
            data["line"]["source_ohm"] = wrong
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                evaluate(data)

    def test_exact_schema_and_boundary(self):
        data = read()
        data["line"]["load_ohm"] = 0
        self.assertEqual(validate(data), data)
        data["supply"]["first"]["esr_mohm"] = 0
        with self.assertRaises(ValueError):
            validate(data)
        for key in ("case", "supply", "line"):
            data = read()
            del data[key]
            with self.assertRaises(ValueError):
                validate(data)
        data = read()
        data["eda"] = True
        with self.assertRaises(ValueError):
            validate(data)

    def test_explicit_assumptions_not_hardware(self):
        result = evaluate(read())
        self.assertEqual(result["scope"]["hardware"], "未验证")
        self.assertEqual(result["scope"]["eda_calls"], 0)
        self.assertEqual(result["scope"]["external_calls"], 0)
        self.assertNotIn("passed", result)
        json.dumps(result, allow_nan=False)

    def test_malformed_duplicate_keys_and_nonfinite(self):
        raw = json.dumps(read())
        with TemporaryDirectory() as tmp:
            for i, text in enumerate(['{"case":0,'+raw[1:], "["*1400+"]"*1400, " "*16385, "",
                                      *(raw.replace('"source_ohm": 25.0', '"source_ohm": '+x)
                                        for x in ("NaN", "1e-600", "Infinity", "0.000001000000000000000001"))]):
                file = Path(tmp) / f"check{i}.json"
                file.write_text(text, "utf8")
                with self.subTest(i=i), self.assertRaises(ValueError):
                    read(file)
