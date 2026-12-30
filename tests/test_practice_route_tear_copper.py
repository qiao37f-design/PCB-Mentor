"""用合成桥接读数验证泪滴对焊盘、过孔和其他泪滴的区间边界。"""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.routing.practice_tear_copper import DROP, audit


def row(kind, uid, data):
    header = dict(type=kind, id=uid, ticket=1)
    return json.dumps(header)+"||"+(json.dumps(data) if data is not None else "")+"|"


def tear(uid="t", net="SIG", layer=1, path=None):
    path = path or [-5,-5,"L",5,-5,5,5,-5,5,-5,-5]
    return row("TEARDROP",uid,dict(netName=net,layerId=layer,path=path,locked=False,groupId=0))


def sample():
    names = ["Track", "SMD Pad", "TH Pad", "Via", DROP, "Hole"]
    data = [[.1524]*(i+1) for i in range(len(names))]
    rule = dict(isSetDefault=True, unit="mm", row=names, column=names[:-1],
                tables={"1":dict(status=1, content=data)})
    return dict(schema=1,unit="mil",count=4,layers=[dict(id=i) for i in (1,2,15,16)],lines=[],
                components=[],standalone=[],padCount=0,vias=[],rule=dict(spacing=dict(standard=rule)))


def pad(x, layer=1, net="B"):
    return dict(id="pe1",n="10",layer=layer,net=net,rot=0,x=x,y=0,
                shape=["RECT",10,20,0],special=[],drill=None)


def vessel(x):
    return row("VIA","v",dict(viaType="NORMAL",netName="B",centerX=x,centerY=0,holeDiameter=6,
                             viaDiameter=14,unusedInnerLayers=[]))


class TearCopperTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)/"synthetic.epcb2"
        self.board = sample()

    def read(self,*records):
        before = deepcopy(self.board)
        self.path.write_text("\n".join(records),encoding="utf8")
        result = audit(self.board,self.path)
        self.assertEqual(self.board,before)
        self.assertEqual(json.loads(json.dumps(result,allow_nan=False)),result)
        self.assertNotIn(str(self.path.parent),str(result))
        self.assertEqual(result["pairs"],result["screened"]+result["detailed"])
        return result

    def set_pad(self,p,rot=0):
        self.board.update(padCount=1,components=[dict(id="p",ref="J1",x=p["x"],y=p["y"],
                          rot=rot,pads=[p],footprint=dict(uuid="fp"))])

    def test_pad_quantization_does_not_pass_borderline(self):
        for x, expected in ((16.4,"pass"), (16.1,"unknown"), (15.9,"unknown"), (15.5,"violation")):
            self.set_pad(pad(x,net=""))
            r = self.read(tear())
            self.assertEqual(r["status"],expected)
            self.assertEqual(r["ok"],expected=="pass")
            info, = r["details"]
            self.assertTrue(info["pad_estimate"])
            self.assertLess(info["lower_mil"],x-10)
            self.assertGreater(info["upper_mil"],x-10)

    def test_smd_rotation_and_layer_filter(self):
        p = pad(20)
        p["rot"] = -90.00000000000001
        self.set_pad(p)
        result = self.read(tear(),tear("b","C",15),tear("c","B",1,["CIRCLE",100,0,1]))
        self.assertEqual(result["counts"]["SMD Pad"]["pairs"],1)
        self.assertEqual(result["violations"][0]["other_id"],"pe1")
        self.assertEqual(result["counts"][DROP]["pairs"],1)
        p["rot"] = 31
        self.assertFalse(self.read(tear(),tear("b","C",1,["CIRCLE",100,0,1]))["ok"])

    def test_via_all_layers_requires_native_evidence(self):
        self.board["vias"]=[dict(id="v",net="B",type=0,x=17.5,y=0,diameter=14,hole=6,blind="")]
        hit = self.read(vessel(17.5),tear(layer=16))
        self.assertEqual(hit["status"],"violation")
        self.assertEqual(hit["details"][0]["applicable_layers"],[1,2,15,16])
        self.assertFalse(hit["details"][0]["pad_estimate"])
        for records in [(vessel(17.51),),(vessel(17.5),row("VIA","v",None)),()]:
            self.assertEqual(self.read(*records,tear(layer=16))["status"],"unknown")

    def test_slot_outer_oval_is_not_a_rect_or_an_api_hole(self):
        p = pad(24,layer=12)
        p.update(shape=["OVAL",30,12],drill=["SLOT",2,.6],plated=True)
        self.set_pad(p)
        fp = row("DOCHEAD","fp",dict(docType="FOOTPRINT",uuid="fp"))
        native = row("PAD","e1",dict(num="10",layerId=12,padAngle=0,centerX=0,centerY=0,
            plated=True,specialPad=[],padOffsetX=0,padOffsetY=0,relativeAngle=0,
            hole=dict(holeType="SLOT",width=20,height=6),defaultPad=dict(padType="OVAL",width=30,height=12)))
        result = self.read(fp,native,tear(layer=15))
        self.assertEqual(result["hole_evidence"]["api_differences"],1)
        info, = result["violations"]
        self.assertLess(info["lower_mil"],4)
        self.assertGreater(info["upper_mil"],4)
        p["rot"] = 90
        self.set_pad(p,90)
        self.assertTrue(self.read(fp,native,tear(layer=15))["ok"])

    def test_drop_pairs_and_rule_matrix(self):
        t = tear("b","P",1,["CIRCLE",15,0,5])
        r = self.read(tear(), t, tear("other","P",2))
        self.assertEqual(r["pairs"],1)
        self.assertEqual(r["violations"][0]["kind"],DROP)
        self.board["rule"]["spacing"]["standard"]["tables"]["1"]["content"][4][4] = .1016
        self.assertTrue(self.read(tear(),t)["ok"])
        self.assertEqual(self.read(tear(),t,row("TEARDROP","b",None))["status"],"unknown")

    def test_unknown_outline_prevents_success(self):
        self.set_pad(pad(200))
        r = self.read(tear(),tear("u","B",2,[1,1,"L",2,1,2,3,1,3]))
        self.assertFalse(r["ok"])
        self.assertEqual(r["parsed"],1)
        self.assertEqual(r["unknown"][0]["teardrop_id"],"u")

    def test_bounding_box_saves_only_distant_pairs(self):
        self.set_pad(pad(250))
        with patch("src.routing.practice_tear_copper._interval",side_effect=AssertionError):
            result = self.read(tear())
        self.assertTrue(result["ok"])
        self.assertEqual(result["screened"],1)
        self.assertEqual(result["detailed"],0)
