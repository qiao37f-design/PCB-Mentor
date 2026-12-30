"""全部使用内存构造的合成图元，无真实工程、文件读写或外部依赖。"""
from copy import deepcopy
from unittest import TestCase

from src.eda.client import Refusal
from src.inspection.practice_pairs import measure_pairs


def line(uid, net, a, b, layer=1):
    return dict(id=uid, net=net, start=list(a), end=list(b), width=2, layer=layer)


def sample(series=False):
    board = dict(unit="mil", count=4, layers=[{"id":n} for n in (1,2,15,16)],
                 components=[], lines=[], vias=[], arcs=[], polylines=[], fills=[], pours=[], poured=[],
                 standalone=[], drc={"pass":True, "issues":[],"groups":[]})
    spec = dict(parts=[], pin_names={}, nets={})
    sch = dict(parts=[], map=[], drc=[])
    pair = dict(name="test", series={})
    components = {}

    def place(pin, net, xy, label):
        ref, num = pin.split(".")
        c = components.setdefault(ref, dict(ref=ref,id=ref,pads=[],part="test",supplier="test"))
        c["pads"].append(dict(id=pin,n=num,x=xy[0],y=xy[1],shape=["RECT",10,10,0],
                              rot=0,layer=1,net=net))
        spec["pin_names"][pin] = label

    for i,(side, sign) in enumerate((("positive","+"), ("negative","-")),1):
        u, j = f"U.{i}", f"J.{i}"
        y = 40*i
        net = "OUT"+sign
        place(u, net, (0,y), "TX"+sign)
        if series:
            ref = "C"+str(i)
            a, b = ref+".1", ref+".2"
            other = "NEXT"+sign
            place(a, net, (40,y), "1")
            place(b, other, (60,y), "2")
            place(j, other, (100,y), "TX"+sign)
            pair[side] = [[net,u,a],[other,b,j]]
            pair["series"][side] = [ref]
            board["lines"].extend([line(net,net,(40,y),(0,y)),line(other,other,(100,y),(60,y))])
        else:
            place(j, net, (100,y), "TX"+sign)
            pair[side] = [[net,u,j]]
            pair["series"][side] = []
            board["lines"].append(line(net,net,(98,y),(2,y)))
        for name,x,z in pair[side]:
            spec["nets"][name] = [x,z]
    for ref, c in components.items():
        board["components"].append(c)
        sch["parts"].append(dict(ref=ref,pins=[dict(n=p["n"],name=spec["pin_names"][p["id"]]) for p in c["pads"]]))
        sch["map"].append(dict(ref=ref,pins=[dict(n=p["n"],net=p["net"]) for p in c["pads"]]))
        spec["parts"].append(dict(ref=ref,name="test",supplier="test"))
    board["padCount"] = sum(len(c["pads"]) for c in board["components"])
    board["nets"] = list(spec["nets"])
    sch["pads"] = board["pads"] = "*NET*\n"+"".join(
        f"*SIGNAL* {net}\n{a} {b}\n" for net,(a,b) in spec["nets"].items()) + "*END*"
    return sch,board,spec,[pair]


class PairTrace(TestCase):
    def test_off_center_contacts_and_added_tracks(self):
        args = sample()
        original = deepcopy(args[1])
        original["lines"].pop(0)
        result = measure_pairs(*args,before=original)
        row = result["pairs"][0]
        self.assertEqual(row["status"],"unique")
        self.assertEqual(row["positive"]["added_mm"], 2.4384)
        self.assertEqual(row["negative"]["added_mm"], 0)
        part = row["positive"]["segments"][0]
        self.assertEqual(part["pad_offsets_mil"], [2,2])
        self.assertEqual(part["ordered_tracks"][0]["start_mil"], [2,40])
        self.assertIsNone(row["positive"]["electrical_length_mm"])
        original["lines"][0]["width"] += 1
        with self.assertRaises(Refusal):
            measure_pairs(*args,before=original)

    def test_passive_split_does_not_include_component_length(self):
        args = sample(True)
        leg = measure_pairs(*args)["pairs"][0]["positive"]
        self.assertEqual(leg["drawn_mm"], 2.032)
        self.assertIsNone(leg["device_internal_mm"])
        self.assertIsNone(leg["added_mm"])
        args[-1][0]["series"]["positive"] = ["C2"]
        with self.assertRaises(Refusal):
            measure_pairs(*args)

    def test_vias_must_connect_both_layers_and_are_ordered(self):
        args = sample()
        board = args[1]
        board["lines"] = board["lines"][1:] + [
            line("z","OUT+",(100,40),(75,40)),line("a","OUT+",(0,40),(25,40)),
            line("c","OUT+",(75,40),(25,40),16)]
        board["vias"] = [dict(id=str(x), type=0, x=x,y=40,hole=3,diameter=8,net="OUT+") for x in (75,25)]
        part = measure_pairs(*args)["pairs"][0]["positive"]["segments"][0]
        self.assertEqual(part["layers"], [1,16,1])
        self.assertEqual(part["vias"], 2)
        self.assertEqual([r["after_track"] for r in part["changes"]],[1,2])
        board["vias"].pop()
        result = measure_pairs(*args)["pairs"][0]
        self.assertEqual(result["status"], "stop")
        self.assertIsNone(result["delta_drawn_mm"])

    def test_extra_pad_contact_keeps_only_drawn_length(self):
        args = sample()
        args[1]["lines"] = args[1]["lines"][1:] + [
            line("x","OUT+",(0,40),(4,40)),line("y","OUT+",(4,40),(100,40))]
        leg = measure_pairs(*args)["pairs"][0]["positive"]
        self.assertEqual(leg["status"], "review")
        self.assertEqual(leg["segments"][0]["extra"], {"pad":1})
        self.assertEqual(leg["drawn_mm"], 2.54)
        self.assertIsNone(leg["unique_mm"])

    def test_branches_and_loops_do_not_become_path_lengths(self):
        for items in ([line("t","OUT+",(50,40),(50,55))],
                      [line("a","OUT+",(0,40),(50,55)), line("b","OUT+",(50,55),(100,40))]):
            args = sample()
            args[1]["lines"].extend(items)
            leg = measure_pairs(*args)["pairs"][0]["positive"]
            self.assertTrue(leg["connected"])
            self.assertIsNone(leg["drawn_mm"])
            self.assertGreater(leg["total_mm"],2.54)
            self.assertEqual(leg["status"], "review")

    def test_identity_and_polarity(self):
        for fault in ("name", "source", "duplicated", "pads", "sign"):
            sch,board,spec,pairs = sample()
            if fault == "name":
                sch["parts"][0]["pins"][0]["name"] = "TX-"
            elif fault == "source":
                spec["nets"]["OUT+"][0] = "X.1"
            elif fault == "duplicated":
                board["components"][0]["pads"].append(deepcopy(board["components"][0]["pads"][0]))
            elif fault == "pads":
                board["pads"] = board["pads"].replace("U.1", "X.1")
            else:
                pairs[0]["positive"],pairs[0]["negative"] = pairs[0]["negative"],pairs[0]["positive"]
            with self.subTest(fault=fault), self.assertRaises(Refusal):
                measure_pairs(sch,board,spec,pairs)

    def test_existing_copper_short_is_not_a_success(self):
        args = sample()
        args[1]["lines"].append(line("short","OUT+",(50,40),(50,80)))
        pair = measure_pairs(*args)["pairs"][0]
        self.assertEqual(pair["status"],"stop")
        self.assertEqual(pair["negative"]["status"],"stop")
        self.assertIsNone(pair["delta_unique_mm"])

    def test_locked_pin_is_measured_without_modification(self):
        args = sample()
        args[1]["components"][0]["pads"][0]["locked"] = True
        original = deepcopy(args)
        result = measure_pairs(*args)
        self.assertEqual(result["counts"]["connected"],2)
        self.assertEqual(args, original)

    def test_unknown_via_span_rejected(self):
        args = sample()
        args[1]["vias"].append(dict(id="unknown",type=0,blind="custom",x=50,y=40,
                                        hole=2,diameter=6,net="OUT+"))
        with self.assertRaises(Refusal):
            measure_pairs(*args)
