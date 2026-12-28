"""离线复核中心线路径。合成几何与教学板重开记录分别验算。"""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from scripts import path_crosscheck as oracle
from src.eda.client import Refusal, load
from src.inspection.pathnet import make_board, measure, limits, select
from src.reporting.pathview import render
from src.studio.pathways import example, report
from src.studio.worker import execute


def pair(key):
    sample, _, focus = example(key)
    data = make_board(sample["sch"], sample["board"])
    n, a, b = select(data, *focus)
    return data["nets"][n], a, b


class Samples(unittest.TestCase):
    def test_gap(self):
        r = measure(*pair("break"))
        self.assertEqual((r["status"], r["kind"], len(r["issues"])), ("stop", "missing", 2))
        self.assertIsNone(r["length_mm"])
        self.assertEqual(r["hint"]["distance"], 2159000)

    def test_repair(self):
        r = measure(*pair("fixed"))
        self.assertEqual((r["kind"], r["length_mm"], r["minimum_mm"]), ("unique",15.961577,.254))
        self.assertFalse(r["issues"])

    def test_decoupling(self):
        self.assertEqual([measure(*pair(k))["length_mm"] for k in ("cap", "moved")], [8.636802,3.048802])

    def test_clock(self):
        self.assertEqual(measure(*pair("clock"))["length_mm"], 6.278677)

    def test_layer_count(self):
        for key, count in [("four",4),("six",6),("stack",8)]:
            with self.subTest(key=key):
                self.assertEqual(example(key)[0]["board"]["count"], count)
                r = measure(*pair(key))
                self.assertEqual((r["length_mm"], r["branches"], r["via_count"], r["changes"]),
                                 (20.90166,3,1,1))

    def test_reverse(self):
        g, a, b = pair("stack")
        r, s = measure(g,a,b), measure(g,b,a)
        for k in ("steps","vertices","endpoints"):
            self.assertEqual(r[k], s[k][::-1])
        for k in ("via_count","length_mm","branches","minimum_mm"):
            self.assertEqual(r[k], s[k])

    def test_equal_limits(self):
        r = measure(*pair("stack"), limits("20.901660",".203200","1"))
        self.assertEqual(r["over"], [])

    def test_three_failures(self):
        r = measure(*pair("stack"), limits("20.901659",".203201","0"))
        self.assertEqual(r["over"], ["length","width","vias"])
        self.assertEqual(r["status"], "stop")

    def test_input_validation(self):
        for args in (["-1"],["NaN"],["1e2"],["."],["0"],[None,"0"],[0],["１"],
                     ["1.1234567"],["12 3"],[None,None,"1.0"],[None,None,"-1"],[None,None,False]):
            with self.subTest(args=args), self.assertRaises(Refusal):
                limits(*args)
        self.assertEqual(limits(" ",None,"0"), dict(length=None,width=None,vias=0))

    def test_desktop_without_eda(self):
        with TemporaryDirectory() as root, patch("subprocess.run",side_effect=AssertionError), \
                patch("socket.create_connection",side_effect=AssertionError):
            out = Path(root)
            result = execute(dict(op="path-example",data={"example":"led"}),out,lambda _:None)
            self.assertTrue(result["paths"] and result["pins"])
            self.assertTrue((out/"inspect/pinmap.html").is_file())
            self.assertTrue((out/"inspect/paths.html").is_file())
            r = load(out/"inspect/measurement.json")["initial"]
            self.assertEqual(r["length_mm"],3.47472)

    def test_invalid_sample(self):
        for name in ("../foo","",{},None):
            with self.assertRaises(Refusal):
                example(name)

    def test_output_does_not_replace_file(self):
        v,t,f = example("led")
        with TemporaryDirectory() as root:
            p = Path(root)
            page = p/"paths.html"
            page.write_text("keep",encoding="utf8")
            with self.assertRaises(FileExistsError):
                report(v["sch"],v["board"],p,t,f)
            self.assertEqual(page.read_text(encoding="utf8"),"keep")

    def test_escape_and_policy(self):
        text = '</script><img src="https://invalid.example" onerror="alert(1)">'
        doc = render(dict(title=text,nets=[dict(name=text)]))
        self.assertNotIn("<img",doc)
        self.assertEqual(doc.count("</script>"),1)
        self.assertNotIn("innerHTML",doc)
        code = doc.split("<script>")[1].split("</script>")[0]
        key = b64encode(sha256(code.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-"+key+"'",doc)
        self.assertIn("default-src 'none'",doc)

    def test_refuse_nonfinite(self):
        with self.assertRaises(ValueError):
            render({"x":float("nan")})


class Geometry(unittest.TestCase):
    def setUp(self):
        data = example("fixed")[0]
        self.sch, self.board = data["sch"], data["board"]

    def read(self):
        return make_board(self.sch,self.board)

    def test_synthetic_geometry(self):
        self.assertEqual(oracle.synthetic(),18)

    def test_duplicate(self):
        comp = next(c for c in self.board["components"] if c["ref"]=="J1")
        comp["pads"].append(next(p for p in comp["pads"] if p["n"]=="2").copy())
        d = self.read()
        with self.assertRaises(Refusal):
            select(d,"BUS_B",("J1","2"),("R3","2"))
        g = next(n for n in d["nets"] if n["name"]=="BUS_B")
        self.assertEqual(measure(g,0,1)["kind"],"pin")

    def test_missing_pin(self):
        self.sch["map"] = [v for v in self.sch["map"] if v["ref"]!="J1"]
        d = self.read()
        n,a,b = select(d,"BUS_B",("J1","2"),("R3","2"))
        self.assertEqual(measure(d["nets"][n],a,b)["kind"],"pin")

    def test_no_map(self):
        del self.sch["map"]
        with self.assertRaises(Refusal):
            self.read()

    def test_wrong_units(self):
        self.board["unit"]="mm"
        with self.assertRaises(Refusal):
            self.read()

    def test_missing_lists(self):
        for field in ("vias","layers","drc","lines","arcs","pours","nets","standalone"):
            with self.subTest(field=field), self.assertRaises(Refusal):
                make_board(self.sch,{k:v for k,v in self.board.items() if k!=field})

    def test_bad_native_status(self):
        self.board["drc"]["pass"] = False
        self.assertTrue(self.read()["notes"])

    def test_unassigned_violation(self):
        self.board["drc"] = {"pass":False,"groups":[{"count":1}],"issues":[{"details":None}]}
        d = self.read()
        n,a,b = select(d,"BUS_B")
        self.assertEqual(measure(d["nets"][n],a,b)["status"],"review")

    def test_wrong_layer_count(self):
        self.board["count"] = True
        self.assertTrue(self.read()["notes"])

    def test_wrong_endpoint(self):
        data = self.read()
        for args in [("bus_b",), ("BUS_B",("J1","2")), ("BUS_B",("J1","2"),("J1","2")),
                     ("BUS_B",("J1","2"),("R3","7"))]:
            with self.assertRaises(Refusal):
                select(data,*args)

    def test_columns_missing(self):
        g, a, b = pair("fixed")
        g["edges"][measure(g,a,b)["steps"][0]]["width"] = None
        g["reasons"].append("线宽未读到")
        r = measure(g,a,b,limits(width=".255"))
        self.assertIsNone(r["minimum_mm"])
        self.assertEqual(r["over"], ["width"])

    def test_floating_pin(self):
        g = oracle.fixture([(0,0,1),(30,0,1)],[(0,0,10,0,1)])
        self.assertEqual(measure(g,0,1)["kind"],"missing")

    def test_dead_end_spur(self):
        g = oracle.fixture([(0,0,1),(20,0,1)],[(0,0,20,0,1),(10,0,10,5,1)])
        r = measure(g,0,1)
        self.assertEqual((r["length_mm"],r["branches"]),(.508,1))

    def test_back_to_top(self):
        g = oracle.fixture([(0,0,1),(10,0,1)],[(0,0,2,0,1),(2,0,8,0,2),(8,0,10,0,1)],[(2,0),(8,0)])
        r = measure(g,0,1)
        self.assertEqual((r["length_mm"],r["changes"],r["via_count"]),(.254,2,2))

    def test_coincident(self):
        g = oracle.fixture([(0,0,1),(0,0,1)],[])
        self.assertEqual(measure(g,0,1)["kind"],"coincident")

    def test_no_join_via_duplicate(self):
        g = oracle.fixture([(0,0,1),(5,0,2)],[(0,0,2,0,1),(2,0,5,0,2)],[(2,0),(2,0)])
        self.assertEqual(measure(g,0,1)["kind"],"missing")

    def test_blind_via(self):
        sample,t,f = example("stack")
        for via in sample["board"]["vias"]:
            via["type"] = 1
        d = make_board(sample["sch"],sample["board"])
        n,a,b = select(d,*f)
        self.assertEqual(measure(d["nets"][n],a,b)["kind"],"missing")

    def test_too_many_intersections(self):
        with patch("src.inspection.pathnet.intersection", side_effect=AssertionError):
            g = oracle.fixture([(0,0,1),(20,0,1)],[(0,0,20,0,1)]*900)
            self.assertTrue(g["limited"])
            self.assertFalse(g["edges"])
            self.assertIsNone(measure(g,0,1)["length_mm"])

    def test_object_limit(self):
        with patch("src.inspection.pathnet.segment_breaks", side_effect=AssertionError):
            g = oracle.fixture([(0,0,1),(20,0,1)],[(0,0,20,0,1)]*12001)
            self.assertTrue(g["limited"])
            self.assertFalse(g["edges"])
