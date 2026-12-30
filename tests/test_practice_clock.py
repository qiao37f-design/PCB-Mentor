"""合成晶体网络的几何和拒绝测试，不作为编辑器或实物证据。"""
from copy import deepcopy
import json
import unittest

from src.eda.client import Refusal
from src.inspection.practice_clock import audit, PARTS, VALUES


def example():
    # 同网电容和反馈电阻均有独立引线。首尾线端偏离焊盘中心 1 mil。
    geometry = {
        "U1":[("62","XI",0,20,"XI"),("61","XO",0,-20,"XO"),
              ("EP","VSS",0,-65,"GND"),("53","USB_DP_UP",0,40,"DATA")],
        "Y1":[("1","OSC1",100,20,"XI"),("3","OSC2",100,-20,"XO"),
              ("2","GND",80,-65,"GND"),("4","GND",100,-65,"GND")],
        "R4":[("1","1",160,20,"XI"),("2","2",160,-20,"XO")],
        "C1":[("1","1",130,20,"XI"),("2","2",40,-65,"GND")],
        "C2":[("1","1",130,-20,"XO"),("2","2",140,-65,"GND")],
        "J1":[("1","1",170,40,"DATA")],
    }
    spec = dict(parts=[],nets={})
    sch = dict(parts=[],map=[],drc=[])
    pcb = dict(schema=1,unit="mil",count=2,components=[],lines=[],vias=[],standalone=[],arcs=[],
               polylines=[],fills=[],poured=[],pours=[],layers=[dict(id=i,type="SIGNAL") for i in (1,2)],
               drc={"pass":True,"issues":[],"groups":[]},padCount=0)
    for ref, rows in geometry.items():
        supplier, name = PARTS.get(ref, ("demo","J"))
        identity = dict(ref=ref,supplier=supplier,part=name)
        spec["parts"].append(dict(ref=ref,supplier=supplier,name=name,footprint=ref,display=VALUES.get(ref)))
        c = dict(identity,name=VALUES.get(ref),footprint=dict(name=ref),pads=[],x=rows[0][2],y=0)
        pcb["components"].append(c)
        sch["parts"].append(dict(identity,pins=[]))
        sch["map"].append(dict(identity,pins=[]))
        for num, title, x, y, net in rows:
            key = ref+"."+num
            spec["nets"].setdefault(net,[]).append(key)
            c["pads"].append(dict(id=key,n=num,net=net,x=x,y=y,rot=0,layer=1,shape=["RECT",10,10]))
            pcb["padCount"] += 1
            sch["parts"][-1]["pins"].append(dict(n=num,name=title,unused=False))
            sch["map"][-1]["pins"].append(dict(n=num,net=net))
    pcb["pads"] = sch["pads"] = "*NET*\n"+"".join(
        "*SIGNAL* "+k+"\n"+" ".join(v)+"\n" for k,v in spec["nets"].items())+"*END*\n"
    for net, y, xs in [("XI",20,[1,25,75,99,130,160]),("XO",-20,[1,99,130,160]),
                       ("DATA",40,[0,170]),("GND",-65,[0,140])]:
        for x,u in zip(xs,xs[1:]):
            pcb["lines"].append(dict(id=net+str(x),net=net,start=[x,y],end=[u,y],width=4,layer=1))
    return spec, sch, pcb


class ClockTests(unittest.TestCase):
    def test_measured_segments_and_assumptions(self):
        data = example()
        before = deepcopy(data)
        report = audit(*data)
        self.assertEqual(before,data)
        json.dumps(report,allow_nan=False)
        self.assertIsNone(report["physical_test"])
        self.assertEqual(report["catalog"]["tolerance_ppm"],10)
        self.assertIsNone(report["catalog"]["frequency_stability_ppm"])
        self.assertIsNone(report["catalog"]["worst_case_esr_ohm"])
        self.assertIsNone(report["load"]["effective_pf"])
        self.assertEqual(audit(*data,parasitic_pf=3)["load"]["effective_pf"],18)
        self.assertEqual(audit(*data,parasitic_pf=5)["load"]["delta_pf"],2)
        self.assertEqual(report["center_mm"],2.54)
        self.assertEqual(report["signals"]["XI"]["path_mm"],2.4892)
        self.assertEqual(report["signals"]["XI"]["all_drawn_mm"],4.0386)
        self.assertEqual(report["nearby"]["same_layer"]["edge_gap_mm"],.4064)

    def test_changes_are_measured_not_assumed(self):
        data = example()
        board = data[2]
        board["lines"][1]["layer"] = 2
        board["vias"] = [dict(id=str(x),net="XI",x=x,y=20,type=0,diameter=10,hole=4) for x in (25,75)]
        result = audit(*data)["signals"]["XI"]
        self.assertEqual((result["path_layer_changes"],result["path_vias"]),(2,2))
        board["vias"].pop()
        with self.assertRaises(Refusal):
            audit(*data)

    def test_refuse_disabled_or_invalid(self):
        data = example()
        for opts in [dict(enabled=False),dict(enabled=1),dict(parasitic_pf=-1),
                     dict(parasitic_pf=float("nan")),dict(parasitic_pf=True)]:
            with self.assertRaises(Refusal):
                audit(*data,**opts)
        with self.assertRaises(Refusal):
            audit({}, {}, {})

    def test_no_inference_from_net_labels(self):
        for change in [
            lambda i,s,b:b["lines"].pop(1),
            lambda i,s,b:b["components"][1]["pads"][2].update(net=""),
            lambda i,s,b:b["components"][2].update(part="other"),
            lambda i,s,b:b["components"][3]["pads"][1].update(net="XI"),
            lambda i,s,b:s["parts"][0]["pins"][0].update(name="XO"),
            lambda i,s,b:s["parts"][1]["pins"][1].update(name="GND"),
            lambda i,s,b:s["map"][1]["pins"][0].update(net="XO"),
            lambda i,s,b:b["lines"][0].update(start=[6,20]),
            lambda i,s,b:b["drc"].update(issues=["short"]),
            lambda i,s,b:b.update(unit="mm"),
        ]:
            data = example()
            change(*data)
            with self.assertRaises(Refusal):
                audit(*data)
        i,s,b = example()
        i["parts"][1]["display"] = b["components"][1]["name"] = "25 MHz"
        with self.assertRaises(Refusal):
            audit(i,s,b)
