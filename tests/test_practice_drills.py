"""人工封装、板图和绝对公制钻表。测试不需要外部文件或编辑器。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.eda.client import Refusal
from src.inspection.practice_drills import audit, native_records, parse


VIA = """;TYPE=PLATED
;Layer: PTH_Through_Via
M48
METRIC,LZ,0000.00000
T01C0.254
%
G05
G90
T01
X-0.254Y1.016
M30"""
THROUGH = VIA.replace("_Via","").replace("%","T02C0.508\n%").replace("M30","""T02
X2.54Y3.048
X2.8194Y3.8608G85X1.8034Y3.8608
M30""")


class PracticeDrills(TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "sample.epcb2"
        rows = []
        def emit(kind, key, **values):
            rows.append(json.dumps(dict(type=kind,id=key))+"||"+json.dumps(values)+"|")
        emit("DOCHEAD", "", docType="FOOTPRINT", uuid="test")
        parts = []
        self.proofs = {}
        # 同号而不同实体，第二孔自身相对角为 90 度，组件再旋转 90 度。
        for name,x,y,off,kind,angle,dims,at,raw in (
                ("a",20,0,[0,0],"ROUND",0,[20,20],(100,120),[6,6]),
                ("b",50,10,[2,-1],"SLOT",90,[20,60],(90,150),[3,8])):
            emit("PAD",name,num="1",layerId=12,plated=True,padAngle=0,relativeAngle=angle,
                 centerX=x,centerY=y,padOffsetX=off[0],padOffsetY=off[1],
                 hole=dict(holeType=kind,width=max(dims),height=min(dims)))
            uid = "c"+name
            parts.append(dict(id=uid,drill=[kind,*raw],layer=12,plated=True,n="1",rot=90,x=at[0],y=at[1]))
            self.proofs[uid] = dict(source="epcb2/FOOTPRINT/test/"+name,footprint="test",number="1",
                                    pad_id=uid,component_id="c",drill=[kind,*dims],api_drill=[kind,*raw],
                                    local=[x,y],rotation=0,relative_angle=angle,offset=off)
        emit("DOCHEAD","",docType="PCB",uuid="board")
        emit("COMPONENT","c",layerId=1,x=100,y=100,angle=90)
        emit("VIA","v",centerX=-10,centerY=40,holeDiameter=10,viaDiameter=20,viaType="NORMAL",netName="A")
        self.path.write_text("\n".join(rows),encoding="utf8")
        self.native = native_records(self.path)
        component = dict(id="c",footprint=dict(uuid="test"),layer=1,x=100,y=100,rot=90,pads=parts)
        via = dict(id="v",x=-10,y=40,hole=10,diameter=20,type=0,net="A")
        self.board = dict(unit="mil",standalone=[],layers=[dict(id=k) for k in (1,2,15,16,17,18)],
                          count=6,padCount=2,components=[component],vias=[via])

    def run_audit(self, through=THROUGH, via=VIA):
        return audit(self.board,self.proofs,through,via,native=self.native)

    def test_complete_via_at_end_of_file(self):
        text = self.path.read_text(encoding="utf8")
        self.path.write_text(text[:-1],encoding="utf8")
        self.assertEqual(native_records(self.path),self.native)
        for invalid in (text[:-2], text.replace("|\n","\n",1), text[:-1]+"{}"):
            self.path.write_text(invalid,encoding="utf8")
            with self.assertRaises(Refusal):
                native_records(self.path)

    def test_absolute_reversed_slot_and_same_number(self):
        result = self.run_audit()
        self.assertEqual((result["pads"],result["total"],result["slot_horizontal"]),(2,3,1))
        self.assertEqual(result["offset_pads"],1)
        self.assertEqual(result["api_discrepancies"],2)
        self.assertTrue(result["native_checked"])
        self.assertEqual(result["unknown"],[])
        partial = audit(self.board,self.proofs,THROUGH,VIA)
        self.assertFalse(partial["native_checked"])
        self.assertTrue(partial["unknown"])

    def test_wrong_axis_length_or_center(self):
        original = "X2.8194Y3.8608G85X1.8034Y3.8608"
        for broken in ("X2.3114Y3.3528G85X2.3114Y4.3688",
                       "X2.8195Y3.8608G85X1.8033Y3.8608",
                       "X2.81941Y3.8608G85X1.80341Y3.8608",
                       "X2.3114Y3.8608",original+"\n"+original):
            with self.subTest(slot=broken), self.assertRaises(Refusal):
                self.run_audit(THROUGH.replace(original,broken))

    def test_api_diameter_cannot_override_drill_file(self):
        with self.assertRaises(Refusal):
            self.run_audit(THROUGH.replace("0.508","0.1524"))
        self.proofs["cb"]["offset"]=[0,0]
        with self.assertRaises(Refusal):
            self.run_audit()

    def test_untrusted_input_mode(self):
        for old,new in (("G90","G91"), ("G05","G00"), ("METRIC","INCH"),
                        ("T01C","T01C0.254\nT1C"), ("M30",""), ("T01\n","T03\n"),
                        ("G90","G90\nM15"), ("0.254","0.254000")):
            with self.subTest(old=old), self.assertRaises(Refusal):
                parse(VIA.replace(old,new),vias=True)
        with self.assertRaises(Refusal):
            parse(THROUGH.replace("PTH_Through","PTH_Through_Via"),vias=True)

    def test_missing_or_duplicate_native_via(self):
        self.native["VIA"]["v"]["centerY"]+=1
        with self.assertRaises(Refusal):
            self.run_audit()
        with self.path.open("a",encoding="utf8") as f:
            f.write('\n{"type":"VIA","id":"v"}||{}|')
        with self.assertRaises(Refusal):
            native_records(self.path)

    def test_both_tables_required_and_native_set_complete(self):
        with self.assertRaises(Refusal):
            self.run_audit(via=VIA.replace("1.016","1.017"))
        with self.assertRaises(Refusal):
            self.run_audit(THROUGH.replace("X-0.254Y1.016",""))
        self.board["components"][0]["pads"].pop()
        self.board["padCount"]-=1
        self.proofs.pop("cb")
        with self.assertRaises(Refusal):
            self.run_audit(THROUGH.replace("X2.8194Y3.8608G85X1.8034Y3.8608",""))

    def test_diameter_tolerance_is_half_last_decimal(self):
        self.native["VIA"]["v"]["holeDiameter"] += .0000049/.0254
        self.assertEqual(self.run_audit()["maximum_error_mm"]["via"]["diameter_mm"],.0000049)
        self.native["VIA"]["v"]["holeDiameter"] += .0000002/.0254
        with self.assertRaises(Refusal):
            self.run_audit()
