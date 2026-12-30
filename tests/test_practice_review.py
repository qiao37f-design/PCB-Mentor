"""保护件与电源角色按系统料号和物理端点核实，不能只查器件名称。"""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from src.eda.client import Refusal
from src.inspection.practice_review import power, proposals, record, RULES, PROTECTOR
from src.learning.store import database, topics


def fixture():
    items, nets = {}, {}
    def add(ref, code, part, footprint="TEST"):
        items[ref] = dict(ref=ref, supplier=code, part=part, footprint=dict(name=footprint), pads=[])
    def connect(pin, net):
        ref,n = pin.split(".")
        if ref not in items:
            add(ref, "passive", "example")
        items[ref]["pads"].append(dict(n=n,net=net,x=50,y=60))
        nets.setdefault(net,[]).append(pin)
    add("U1","PM-RGC64-EP","TUSB8041")
    for i,code,name in [(1,"C23127","0603WAF9531T5E"),(2,"C23129","0603WAF9092T5E"),(3,"C25804","0603WAF1002T5E")]:
        add(f"R{i}",code,name)
    for net,pins in {
       "HOST":["J1.1","R2.1"],"SENSE":["R2.2","R3.1","U1.48"],"RBIAS":["U1.64","R1.1"],
       "GND":["R1.2","R3.2","R17.2","U1.EP"],"RESET_N":["U1.50","R17.1","J6.15"],
       "IO33":["J6.13"],"CORE":["J6.9","J6.11"]}.items():
        for pin in pins:
            connect(pin,net)
    for j,(en,flag) in enumerate(zip((36,35,33,32),(46,47,44,43)),1):
        add(f"U{j+1}","C250546","RT9742CGJ5")
        for i,net in enumerate([f"VOUT{j}","GND",f"OC{j}_N",f"EN{j}",f"IN{j}"],1):
            connect(f"U{j+1}.{i}",net)
        for key,net in [(f"U1.{en}",f"EN{j}"),(f"U1.{flag}",f"OC{j}_N"),
                        (f"J6.{2*j-1}",f"IN{j}"), (f"J{j+1}.1",f"VOUT{j}")]:
            connect(key,net)
        for i in (26+j*2,34+j):
            connect(f"C{i}.1",f"VOUT{j}")
            connect(f"C{i}.2","GND")
    add("D1",*PROTECTOR)
    connect("D1.1","GND")
    connect("D1.2","HOST")
    return dict(components=list(items.values())), dict(nets=nets)


class CourseReviewTests(unittest.TestCase):
    def test_domain_protection(self):
        r = power(*fixture())
        self.assertEqual(r["missing"],["VOUT1","VOUT2","VOUT3","VOUT4"])
        self.assertEqual(r["ports"]["HOST"][0]["ref"],"D1")
        self.assertIsNone(r["data_esd_verified"])
        self.assertIsNone(r["supply_assurance"])
        self.assertLess(r["sense_at_5v_nominal_v"],1)

    def test_ground_missing_or_data_misuse(self):
        for net in ("XI","IO33",""):
            b,s = fixture()
            b["components"][-1]["pads"][0]["net"]=net
            with self.assertRaises(Refusal):
                power(b,s)

    def test_switch_and_divider_identity(self):
        for key in ("U1","U4","R2"):
            b,s = fixture()
            next(c for c in b["components"] if c["ref"]==key)["part"]="unknown"
            with self.assertRaises(Refusal):
                power(b,s)
        b,s=fixture()
        b["components"][-1]["supplier"]="unknown"
        r=power(b,s)
        self.assertEqual(r["unclassified_diodes"],["D1"])
        self.assertEqual(len(r["missing"]),5)

    def test_lesson_and_pending_memory(self):
        index={r["id"]:r for r in topics()["rules"]}
        self.assertTrue(set(RULES) <= set(index))
        report=dict(native=dict(layers=[1,15,16,2],tears=5,interaction_count=60),
                    clock=dict(signals={k:dict(path_mm=2) for k in ("XI","XO")}),
                    link=dict(summary=dict(nearer_connector=1,capacitors=2,ti_delta_risks=2,ti_subpair_delta_flags=1)),
                    power=dict(missing=["HOST"]), rules={k:index[k] for k in RULES})
        self.assertTrue(all(row["options"] == {} for row in proposals(report)))
        with TemporaryDirectory() as path:
            record(report,Path(path))
            with database(Path(path)/"experience.sqlite") as db:
                self.assertEqual(db.execute("SELECT DISTINCT action FROM event").fetchone()[0],"待验证")
                self.assertEqual(db.execute("SELECT COUNT(*) FROM active").fetchone()[0],0)
            with self.assertRaises(FileExistsError):
                record(report,Path(path))
