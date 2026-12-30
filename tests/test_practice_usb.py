"""合成双通道检查，以独立的铜线、标称值和拓扑验证失配与未知项。"""
from copy import deepcopy
import json
from math import dist
from unittest import TestCase

from src.eda.client import Refusal
from src.inspection.practice_usb import _five_widths, _limits, _nf, _trace, _turn, _vias, audit


def wire(key,net,start,end,layer=1,width=6):
    return dict(id=key,net=net,start=start,end=end,width=width,layer=layer)


def segment(net, pins, tracks):
    ordered = [dict(layer=t["layer"],start_mil=t["start"][:],end_mil=t["end"][:]) for t in tracks]
    layers, changes = [], []
    for i,line in enumerate(tracks):
        if not layers or line["layer"] != layers[-1]:
            if layers:
                changes.append(dict(start_layer=layers[-1],end_layer=line["layer"],after_track=i))
            layers.append(line["layer"])
    length = sum(dist(t["start"],t["end"]) for t in tracks)
    return dict(net=net,pins=pins,tracks=len(tracks),vias=len(changes),ordered_tracks=ordered,
                status="unique",connected=True,changes=changes,layers=layers,drawn_mm=round(length*.0254,6))


def sample():
    b = dict(unit="mil",count=2,layers=[dict(id=1),dict(id=2)],components=[],lines=[],vias=[])
    sch = dict(parts=[],map=[])
    intent = dict(nets={},parts=[],pin_names={})
    pair = dict(name="UP_TX")
    parts = {}
    for ref, x, y, model, value in [("U1",0,0,"TUSB8041","TUSB8041"), ("J1",1020,0,"socket","port"),
                                     ("C1",110,0,"part1","100 nF"), ("C2",130,40,"part1","0.1uF")]:
        item = dict(ref=ref,x=x,y=y,name=value,supplier="s",part=model,pads=[],layer=1)
        parts[ref]=item
        b["components"].append(item)
        intent["parts"].append(dict(ref=ref,supplier="s",name=model,display=value))
    for i,side in enumerate(("positive","negative")):
        x,y = 100+20*i,40*i
        n = str(i+1)
        cap = "C"+n
        start, end = "U1."+n, "J1."+n
        intent["pin_names"].update({start:"USB_SSTX"+("M" if i else "P")+"_UP",
                                     end:"SSTX"+("-" if i else "+")})
        leg = []
        for name,pins,a,z in [("T"+n,[start,cap+".1"],0,x),("L"+n,[cap+".2",end],x+20,1020)]:
            intent["nets"][name]=pins
            for label,pos in zip(pins,(a,z)):
                ref,num=label.split(".")
                parts[ref]["pads"].append(dict(n=num,x=pos,y=y,net=name))
            line=wire("id"+name,name,[a,y],[z,y])
            b["lines"].append(line)
            leg.append(segment(name,pins,[line]))
        pair[side]=dict(segments=leg,series=[cap])
    for ref, item in parts.items():
        sch["map"].append(dict(ref=ref,part=item["part"],supplier="s",
                               pins=[dict(n=p["n"],net=p["net"]) for p in item["pads"]]))
        sch["parts"].append(dict(ref=ref,pins=[dict(n=p["n"],name=intent["pin_names"].get(ref+"."+p["n"],p["n"]))
                                              for p in item["pads"]]))
    return b,sch,intent,dict(pairs=[pair])


class UsbTests(TestCase):
    def test_ti_inequalities_and_course(self):
        self.assertFalse(_limits("RX",100,105)["ti_drawn_delta_within"])
        self.assertTrue(_limits("TX",100,104.9999)["ti_drawn_delta_within"])
        self.assertTrue(_limits("D",100,150)["ti_drawn_delta_within"])
        self.assertFalse(_limits("D",100,150.1)["ti_drawn_delta_within"])
        self.assertTrue(_limits("D",1800,1800)["lesson_drawn_length_within"])
        over = _limits("D",1801,1811)
        self.assertFalse(over["lesson_drawn_length_within"])
        self.assertTrue(over["ti_drawn_length_within"])
        self.assertFalse(over["lesson_drawn_delta_within"])
        self.assertIsNone(_limits("D",None,10)["ti_drawn_delta_within"])

    def test_subpairs_may_cancel(self):
        args = sample()
        before = deepcopy(args)
        result = audit(*args)
        self.assertEqual(args,before)
        self.assertEqual(result,json.loads(json.dumps(result,allow_nan=False)))
        self.assertEqual(result["summary"]["ti_delta_risks"],0)
        self.assertEqual(result["summary"]["ti_subpair_delta_flags"],2)
        self.assertFalse(result["summary"]["full_set"])
        self.assertEqual(result["summary"]["nearer_connector"],0)
        self.assertEqual(result["summary"]["nominal_100nf"],2)
        self.assertIsNone(result["ground"]["connected"])
        self.assertIsNone(result["electrical_pass"])

    def test_capacitor_identity_and_value(self):
        self.assertEqual(_nf("100000 pF"),100)
        self.assertEqual(_nf("0.1 μF"),100)
        self.assertIsNone(_nf("104"))
        b,s,t,r=sample()
        b["components"][2]["name"]="47 nF"
        result=audit(b,s,t,r)
        self.assertIsNone(result["capacitors"][0]["nominal_100nf"])
        t["parts"][2]["display"]="47 nF"
        result=audit(b,s,t,r)
        self.assertFalse(result["capacitors"][0]["nominal_100nf"])
        s["map"][2]["part"]="changed"
        self.assertFalse(audit(b,s,t,r)["capacitors"][0]["matched_bom"])

    def test_detects_swapped_pin_or_stale_geometry(self):
        b,s,t,r=sample()
        s["parts"][0]["pins"][0]["name"]="USB_SSTXM_UP"
        with self.assertRaises(Refusal):
            audit(b,s,t,r)
        b,s,t,r=sample()
        b["lines"][0]["end"][0]+=1
        with self.assertRaises(Refusal):
            audit(b,s,t,r)

    def test_five_width_uses_copper_edge_and_larger_width(self):
        lines = {"A":[wire("a","n1",[0,0],[100,0],width=4)],
                 "B":[wire("b","n2",[0,46],[100,46],width=8)],
                 "C":[wire("c","n3",[0,1],[100,1],layer=2)]}
        comparisons=_five_widths(lines)
        self.assertEqual(comparisons[0]["nearest"]["gap_mil"],40)
        self.assertEqual(comparisons[0]["risks"],0)
        self.assertEqual(comparisons[1]["comparisons"],0)
        lines["B"][0].update(start=[0,45],end=[100,45])
        self.assertEqual(_five_widths(lines)[0]["risks"],1)

    def test_via_transition_ground_distance_and_bend(self):
        self.assertEqual(_turn([0,0],[10,0],[15,5]),(135,"左"))
        lines=[wire("a","n",[0,0],[10,0]),wire("b","n",[10,0],[10,20]),
               wire("c","n",[10,20],[10,30],layer=2)]
        v=dict(id="via",x=10,y=20,net="n",type=0,hole=12,diameter=21)
        board=dict(lines=lines,vias=[v])
        seg=segment("n",["U.1","J.1"],lines)
        info,_=_trace(seg,board,[dict(id="g",x=13,y=24)],[0,0],[10,30])
        self.assertEqual(info["changes"][0]["nearest_ground_mil"],5)
        self.assertEqual(len(info["bends"]),1)
        self.assertTrue(info["bends"][0]["risk"])
        other=deepcopy(info)
        other["changes"][0]["diameter"]=24
        self.assertFalse(_vias(info,other)["matched_geometry"])
        info,_=_trace(seg,board,[],[0,0],[10,30])
        self.assertIsNone(info["changes"][0]["nearest_ground_mil"])
        board["vias"][0]["x"]+=1
        with self.assertRaises(Refusal):
            _trace(seg,board,[],[0,0],[10,30])
