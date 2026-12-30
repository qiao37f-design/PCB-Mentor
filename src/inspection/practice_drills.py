"""核查教学板的绝对公制 PTH 钻表，包括 G85 长槽。只读，输出不含原始图元标识。"""
from dataclasses import dataclass
from math import dist, hypot, isfinite
import json
import re

from src.eda.client import Refusal, check, plain

MIL = 0.0254
# 仅限声明小数五位的钻表。每一坐标最多半个末位，余量仅用于二进制浮点尾差。
HALF_STEP = 0.000005
EPS = 1e-10
READBACK_MIL = .051
DECIMAL = r"\d{1,4}\.\d{1,5}"
POINT = rf"X(-?{DECIMAL})Y(-?{DECIMAL})"


@dataclass(frozen=True)
class Hole:
    a: tuple
    b: tuple
    diameter: float

    @property
    def center(self):
        return tuple((x+y)/2 for x,y in zip(self.a,self.b))

    @property
    def slot(self):
        return self.a != self.b


def parse(text, *, vias=False):
    """只允许本项目实测的显式小数和单行绝对 G85，两端为刀具中心。"""
    which = "PTH_Through_Via" if vias else "PTH_Through"
    rows = [s.strip() for s in text.splitlines() if s.strip()]
    check(rows[:2] == [";TYPE=PLATED", ";Layer: "+which]
          and not any(s.startswith((";TYPE=", ";Layer:")) for s in rows[2:]), "电镀钻表身份不符")
    rows = [s for s in rows if not s.startswith(";")]
    check(rows[:2] == ["M48","METRIC,LZ,0000.00000"] and rows[-1]=="M30" and rows.count("%")==1,
          "钻表单位、精度或结束标记不符")
    cut = rows.index("%")
    check(rows[cut+1:cut+3] == ["G05","G90"], "只支持绝对坐标点钻和单行 G85")
    tools = {}
    for s in rows[2:cut]:
        m = re.fullmatch(rf"T(\d+)C({DECIMAL})",s)
        check(m and int(m[1])>0 and int(m[1]) not in tools and float(m[2])>0, "刀具重复或直径无效")
        tools[int(m[1])] = float(m[2])
    selected, holes, used = None, [], set()
    for s in rows[cut+3:-1]:
        tool = re.fullmatch(r"T(\d+)",s)
        if tool:
            selected = tools.get(int(tool[1]))
            check(selected, "选择了未定义的刀具")
            continue
        m = re.fullmatch(POINT + rf"(?:G85{POINT})?",s)
        check(selected and m, "缺少选刀、坐标不合法或钻表包含未支持的操作")
        a = float(m[1]),float(m[2])
        b = (float(m[3]),float(m[4])) if m[3] else a
        check(not m[3] or (not vias and a!=b), "过孔表出现槽孔或 G85 长度为零")
        hole = Hole(a,b,selected)
        check(hole.center not in used, "出现重复钻孔中心")
        holes.append(hole)
        used.add(hole.center)
    check(holes, "未读到钻孔")
    return holes


def _unique(items):
    check(len(items)==len(dict(items)), "原生记录字段重复")
    return dict(items)


def native_records(epcb2):
    """只接收明确指定的唯一自建板文件。读取板上实例和原始 VIA，不输出工程路径。"""
    try:
        path = plain(epcb2)
        check(path.is_file() and path.suffix.lower()==".epcb2", "需要明确的单个板文档")
        found = active = False
        tables = dict(COMPONENT={}, VIA={}, FOOTPRINT={})
        package = None
        with path.open(encoding="utf-8-sig") as stream:
            for line in stream:
                if "||" not in line:
                    continue
                head, raw = line.rstrip().split("||",1)
                meta = json.loads(head,object_pairs_hook=_unique)
                kind = meta["type"]
                if kind not in ("DOCHEAD","COMPONENT","VIA","PAD"):
                    continue
                # 4.1.78 的最后一条 VIA 在文件尾可直接以 JSON 结束。
                # 行内仍需分隔符，尾记录也必须能完整解析并绑定到回执。
                check(raw.endswith("|") or not line.endswith("\n"), "原生记录不完整")
                data = json.loads(raw.removesuffix("|"),object_pairs_hook=_unique)
                check(isinstance(data,dict), "原生记录体无效")
                if kind == "DOCHEAD":
                    active = data["docType"] == "PCB"
                    check(not (active and found), "原生 PCB 文档不唯一")
                    found |= active
                    package = None
                    if data["docType"] == "FOOTPRINT":
                        fp = data["uuid"]
                        check(fp and fp not in tables["FOOTPRINT"], "封装来源重复")
                        tables["FOOTPRINT"][fp] = package = {}
                elif kind == "PAD":
                    check(not active, "板上独立焊盘尚未纳入核对")
                    if package is not None:
                        check(meta["id"] and meta["id"] not in package, "封装内焊盘身份重复")
                        package[meta["id"]] = data
                elif active:
                    key = meta["id"]
                    check(key and key not in tables[kind], "原生实例或过孔身份重复")
                    tables[kind][key] = data
        check(found, "未找到原生 PCB 文档")
        return tables
    except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise Refusal("无法核实原生板的实例与过孔记录") from exc


def _numbers(*values):
    check(all(type(v) in (float,int) and isfinite(v) for v in values), "无效孔径、角度或坐标")


def _quarter(deg):
    _numbers(deg)
    q = round(deg/90)
    check(abs(deg-90*q)<1e-7, "暂不接受非正交器件或槽孔角度")
    return q%4


def _rotate(q,x,y):
    return ((x,y),(-y,x),(-x,-y),(y,-x))[q%4]


def _native_pad(proof, record):
    hole = record["hole"]
    w,h = hole["width"],hole["height"]
    _numbers(w,h)
    if _quarter(record["relativeAngle"]) % 2:
        w,h = h,w
    check(record["layerId"]==12 and record["plated"] is True and not record.get("specialPad")
          and proof["number"] == str(record["num"]) and proof["drill"] == [hole["holeType"],w,h]
          and proof["local"] == [record["centerX"],record["centerY"]]
          and proof["offset"] == [record["padOffsetX"],record["padOffsetY"]]
          and proof["rotation"] == record["padAngle"] and proof["relative_angle"] == record["relativeAngle"],
          "角度、局部孔位、孔径或偏心与原始封装不符")


def _pad_hole(c,p,proof,instance):
    key, ref = p["id"],c["id"]
    fp = c["footprint"]["uuid"]
    check(ref and key.startswith(ref) and len(key)>len(ref) and fp and proof["pad_id"]==key
          and proof["component_id"]==ref and proof["footprint"]==fp and proof["number"]==p["n"]
          and proof["source"]=="epcb2/FOOTPRINT/"+fp+"/"+key[len(ref):]
          and proof["api_drill"]==p["drill"], "封装、器件与焊盘孔证据不匹配")
    check(c["layer"]==1 and p["plated"] is True and p["layer"]==12 and not p.get("special"),
          "仅核对顶面非镜像器件上的普通金属化通孔")
    x,y = c["x"],c["y"]
    rot = _quarter(c["rot"])
    if instance is not None:
        _numbers(instance["x"],instance["y"])
        check(instance["layerId"]==1 and _quarter(instance["angle"])==rot
              and max(abs(x-instance["x"]),abs(y-instance["y"])) <= READBACK_MIL,
              "原生实例位置、朝向或板面不符")
        x,y = instance["x"],instance["y"]
    mount = _quarter(proof["rotation"])
    _quarter(proof["relative_angle"])
    check(_quarter(p["rot"])==(rot+mount)%4, "焊盘朝向与封装不同")
    dx,dy = proof["local"]
    ox,oy = proof["offset"]
    kind,w,h = proof["drill"]
    raw,a,b = p["drill"]
    _numbers(x,y,dx,dy,ox,oy,w,h,a,b,p["x"],p["y"])
    check(min(a,b,w,h)>0 and kind==raw and ((kind=="ROUND" and w==h and a==b) or
          (kind=="SLOT" and w!=h and (w>h)==(a>b))), "孔形或槽轴读数无法核实")
    check(a<=w+READBACK_MIL and b<=h+READBACK_MIL, "接口孔径大于封装文件，需复核")
    # 样板只验证了正面封装中未旋转焊盘的局部偏移。其余偏移坐标系缺少证据。
    check(not mount or (ox==0 and oy==0), "有局部旋转又有偏心，偏移坐标系待确认")
    ux,uy = _rotate(rot,dx+ox,dy+oy)
    center = (x+ux)*MIL,(y+uy)*MIL
    check(max(abs(x+ux-p["x"]),abs(y+uy-p["y"])) <= READBACK_MIL+hypot(ox,oy),
          "封装孔中心与接口位置不一致")
    # proofs_for 已按 relativeAngle 交换长短边，此处只再转焊盘、组件角，不能重复旋转。
    vx,vy = _rotate(rot+mount,max(w-h,0)*MIL/2,max(h-w,0)*MIL/2)
    cut = Hole((center[0]-vx,center[1]-vy),(center[0]+vx,center[1]+vy),min(w,h)*MIL)
    return cut, max(abs(a-w),abs(b-h)), bool(ox or oy)


def _via_hole(v, original):
    x,y,d,outer = v["x"],v["y"],v["hole"],v["diameter"]
    _numbers(x,y,d,outer)
    check(type(v["type"]) is int and v["type"]==0 and not v.get("blind") and 0<d<outer, "过孔类型或孔径不明")
    if original is not None:
        u,z,h,r = (original[k] for k in ("centerX","centerY","holeDiameter","viaDiameter"))
        _numbers(u,z,h,r)
        check(original["viaType"]=="NORMAL" and original["netName"]==v["net"] and 0<h<r
              and max(abs(x-u),abs(y-z),abs(d-h),abs(outer-r))<=READBACK_MIL,
              "原生 VIA 与回读网络、类型或尺寸不符")
        x,y,d = u,z,h
    return Hole((x*MIL,y*MIL),(x*MIL,y*MIL),d*MIL)


def _errors(expected, actual):
    if expected.slot != actual.slot:
        return None
    center = max(abs(x-y) for x,y in zip(expected.center,actual.center))
    if center > HALF_STEP+EPS:
        return None
    # 刀具往返方向不同不改变几何。必须两端同时匹配，单看槽长或中心可能漏掉横纵互换。
    end = min(max(abs(x-y) for u,v in ((expected.a,a),(expected.b,b)) for x,y in zip(u,v))
              for a,b in ((actual.a,actual.b),(actual.b,actual.a)))
    diameter = abs(expected.diameter-actual.diameter)
    if max(end,diameter)>HALF_STEP+EPS:
        return None
    length = abs((dist(expected.a,expected.b)+expected.diameter)
                 -(dist(actual.a,actual.b)+actual.diameter))
    return center, end, diameter, length


def _compare(expected, actual, kind):
    check(len(expected)==len(actual), kind+"孔数与原生图元数不同")
    maxima = [0.,0.,0.,0.]
    taken = set()
    for i, feature in enumerate(expected):
        candidates = [(j,e) for j,read in enumerate(actual) if (e:=_errors(feature,read)) is not None]
        check(len(candidates)==1 and candidates[0][0] not in taken,
              f"{kind}第 {i+1} 孔的中心、端点、刀径或唯一性未通过")
        j, errors = candidates[0]
        taken.add(j)
        maxima = list(map(max,maxima,errors))
    check(len(taken)==len(actual), kind+"存在未匹配的钻孔")
    return dict(zip(("center_axis_mm","end_axis_mm","diameter_mm","overall_length_mm"),
                    [round(v,10) for v in maxima]))


def audit(board, proofs, through_text, via_text, *, native=None):
    """proofs 来自同一副本的 proofs_for。传 native_records 的结果才能核对原生 VIA。
    总表包含过孔，过孔表再独立核验一次。未知尺寸或不唯一时抛出 Refusal。
    """
    try:
        check(board["unit"]=="mil" and not board["standalone"]
              and len({x["id"] for x in board["layers"]})==board["count"]>=2, "板图单位、层或独立焊盘不支持")
        check(len({v["id"] for v in board["vias"]})==len(board["vias"])
              and len({c["id"] for c in board["components"]})==len(board["components"]), "重复原生图元")
        if native is not None:
            check(set(native["VIA"])=={v["id"] for v in board["vias"]}
                  and set(native["COMPONENT"])=={c["id"] for c in board["components"]},
                  "原生与回读的器件或过孔集合不一致")
        pads, seen, differences, offsets = [], set(), [], 0
        for c in board["components"]:
            if native:
                package = native["FOOTPRINT"][c["footprint"]["uuid"]]
                check({c["id"]+key for key,pad in package.items() if pad.get("hole")}
                      == {p["id"] for p in c["pads"] if p.get("drill")}, "原生封装的钻孔数量或身份不符")
            for p in c["pads"]:
                key = p["id"]
                check(key and key not in seen and bool(p.get("drill"))==(p["layer"]==12), "焊盘身份或孔清单异常")
                seen.add(key)
                if not p.get("drill"):
                    continue
                if native:
                    _native_pad(proofs[key], package[key[len(c["id"]):]])
                cut, error, shifted = _pad_hole(c,p,proofs[key],native["COMPONENT"][c["id"]] if native else None)
                pads.append(cut)
                differences.append(error)
                offsets += shifted
        check(len(seen)==board["padCount"] and len(pads)==len(proofs), "焊盘与封装孔数量不同")
        vias = [_via_hole(v, native["VIA"][v["id"]] if native else None) for v in board["vias"]]
        all_holes = parse(through_text)
        via_holes = parse(via_text,vias=True)
        via_err = _compare(vias,via_holes,"过孔专表")
        all_err = _compare(vias+pads,all_holes,"电镀通孔总表")
        check(set(via_holes)<=set(all_holes), "过孔表与总表未逐孔一致")
        slots = sum(v.slot for v in pads)
        return dict(matched=True, native_checked=native is not None, layers=board["count"], pads=len(pads),
                    pad_round=len(pads)-slots, slots=slots, vias=len(vias), total=len(all_holes),
                    offset_pads=offsets, slot_horizontal=sum(v.slot and v.a[1]==v.b[1] for v in pads),
                    slot_vertical=sum(v.slot and v.a[0]==v.b[0] for v in pads),
                    api_discrepancies=sum(d>READBACK_MIL for d in differences),
                    max_api_difference_mil=round(max(differences,default=0.),8),
                    maximum_error_mm=dict(through=all_err, via=via_err), half_step_mm=HALF_STEP,
                    unknown=[] if native is not None else ["未独立读取原生 VIA 与组件坐标"],
                    scope="仅比对公制绝对坐标电镀通孔与槽。不验证非电镀孔、孔壁质量、实际加工和实物。")
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, ArithmeticError) as exc:
        raise Refusal("板图、原生孔证据或钻表字段不完整") from exc
