"""只读审查同层异网泪滴与过孔、焊盘、其他泪滴的铜边距。无编辑器操作。"""
from dataclasses import dataclass
from itertools import pairwise
import json
from math import ceil, floor, hypot
import re

from src.eda.client import Refusal, check, plain
from src.geometry.contact import Copper, box_pair, distance_point_segment, edges, segments
from src.pcb.actions import MIL
from src.routing.practice_adapter import proofs_for
from src.routing.practice_teardrop import _inside, _number, _polygon, _records, _unique

DROP = "Fill Region/Teardrop"
KINDS = ("Via", "SMD Pad", "TH Pad", DROP)
# 按每项可能差一个 0.1 mil 刻度保守包围，无条件假定半刻度会漏掉截断误差。
STEP = .1
GUARD = 1e-7
DETAIL_MARGIN = 1.


@dataclass(frozen=True)
class Shape:
    key: str
    net: str
    kind: str
    layers: frozenset
    box: tuple
    error: float
    points: tuple = ()
    copper: Copper = None


def _rules(board):
    check(board["schema"] == 1 and board["unit"] == "mil", "板数据单位或版本异常")
    tables = [v for v in board["rule"]["spacing"].values() if v["isSetDefault"]]
    check(len(tables) == 1, "无唯一间距矩阵")
    t = tables[0]
    names = t["row"]
    check(t["unit"] == "mm" and t["column"] == names[:-1] and len(set(names)) == len(names)
          and set(t["tables"]) == {"1"} and t["tables"]["1"]["status"] == 1, "分层或间距矩阵未知")
    limits = {}
    for name in KINDS:
        i, j = sorted((names.index(name), names.index(DROP)))
        value = t["tables"]["1"]["content"][j][i]
        check(_number(value) and value > 0, "间距值无效 "+name)
        limits[name] = value/MIL
    return limits


def _vias(source):
    # 过孔直接核对最后的原生外径、中心和跨层类型，不从接口孔径推算外径。
    found = {}
    with source.open(encoding="utf-8-sig") as stream:
        for line in stream:
            head, sep, raw = line.rstrip().partition("||")
            if "VIA" not in head or not re.search(r'"type"\s*:\s*"VIA"', head):
                continue
            item = json.loads(head, object_pairs_hook=_unique)
            check(sep and item["type"] == "VIA", "过孔记录不明")
            if raw == "|":
                found.pop(item["id"], None)
            else:
                data = json.loads(raw.removesuffix("|"), object_pairs_hook=_unique)
                check(type(data) is dict, "过孔状态未知")
                found[item["id"]] = data
    return found


def _via(v, native, layers):
    check(not v.get("blind") and v["type"] in (0,"THROUGH","Through","through")
          and native["viaType"] == "NORMAL" and not native.get("unusedInnerLayers")
          and not native.get("partitionId"), "不能确认过孔的贯通范围")
    check((v["x"], v["y"], v["diameter"], v["hole"], v["net"]) ==
          (native["centerX"], native["centerY"], native["viaDiameter"], native["holeDiameter"], native["netName"])
          and all(_number(v[k]) for k in ("x","y","hole","diameter"))
          and 0 < v["hole"] < v["diameter"], "过孔位置、外径或孔径与原生记录不同")
    center = v["x"], v["y"]
    obj = Copper(v["id"], v["net"], layers, center, center, v["diameter"]/2)
    return Shape(obj.key, obj.net, "Via", layers, obj.box, GUARD, copper=obj)


def _pad(p, layers, proofs):
    name, w, h, *rest = p["shape"]
    x, y, rotation = p["x"], p["y"], p["rot"]
    check(not any(rest) and not p.get("special") and all(map(_number, (x,y,w,h,rotation)))
          and min(w,h) > STEP and abs(rotation-90*round(rotation/90)) <= 1e-7, "焊盘外形或旋转未知")
    if round(rotation/90) % 2:
        w, h = h, w
    if p.get("drill"):
        check(p["layer"] == 12 and p["plated"] is True and p["id"] in proofs, "通孔焊盘未完成原生交叉复核")
        kind = "TH Pad"
        offset = hypot(*proofs[p["id"]]["offset"])
    else:
        check(p["layer"] in layers, "表贴焊盘未在活动铜层")
        kind, layers, offset = "SMD Pad", frozenset([p["layer"]]), 0.
    common = p["id"], p["net"], layers
    # 矩形用四边计算。长圆为轴线段加圆端；不把非圆椭圆擅自当成长圆。
    err = hypot(STEP, STEP)+offset+GUARD
    if name == "RECT":
        obj = Copper(*common, (x-w/2,y-h/2), (x+w/2,y+h/2), rect=True)
        err += hypot(STEP/2, STEP/2)
    else:
        check(name in ("OVAL","OBLONG") or (name in ("ROUND","CIRCLE","ELLIPSE") and w == h),
              "未识别的焊盘形状")
        radius = min(w,h)/2
        obj = Copper(*common, (x-w/2+radius,y-h/2+radius), (x+w/2-radius,y+h/2-radius), radius)
        # 宽高误差可能同时移动轴端和改变半径。
        err += 1.5*STEP if name in ("OVAL","OBLONG") else STEP/2
    return Shape(obj.key, obj.net, kind, layers, obj.box, err, copper=obj)


def _tear(key, data, layers, refs):
    net, layer = data["netName"], data["layerId"]
    check(type(layer) is int and layer in layers and type(net) is str and net and not data.get("partitionId"),
          "泪滴层、网络或分区未知")
    check(type(data.get("refs", [])) is list, "泪滴引用格式未知")
    for k in data.get("refs", []):
        check(k in refs and refs[k]["net"] == net and ("start" not in refs[k] or refs[k]["layer"] == layer), "泪滴引用与板上对象不一致")
    pts, err = _polygon(data["path"])
    x, y = zip(*pts)
    return Shape(key, net, DROP, frozenset([layer]), (min(x),min(y),max(x),max(y)), err, tuple(pts))


def _contour_gap(a, b):
    if _inside(a[0],b) or _inside(b[0],a):
        return 0.
    return min(segments(p,q,r,s) for p,q in pairwise(a) for r,s in pairwise(b))


def _interval(tear, other):
    pts = tear.points
    err = tear.error+other.error+GUARD
    if other.points:
        low = high = _contour_gap(pts, other.points)
    elif other.copper.rect:
        # 通孔内部未必有铜。泪滴全在焊盘内时，下界按实心铜，上界取到外圈的距离。
        rect = tuple(p for p, _ in edges(other.box))
        perimeter = (*rect, rect[0])
        high = 0. if _inside(rect[0], pts) else min(
            segments(a,b,c,d) for a,b in pairwise(pts) for c,d in pairwise(perimeter))
        low = 0. if _inside(pts[0], perimeter) else high
        if other.kind == "SMD Pad":
            high = low
    else:
        c = other.copper
        d = 0. if _inside(c.a, pts) or _inside(c.b, pts) else min(
            segments(p,q,c.a,c.b) for p,q in pairwise(pts))
        low = high = max(0., d-c.radius)
        if other.kind != "SMD Pad" and not low:
            # 到轴线段的距离是凸函数，沿折线最远点在顶点上。
            far = max(distance_point_segment(p,c.a,c.b) for p in pts)
            high = max(0., c.radius-far)
    return max(0., floor((low-err)*1e7)/1e7), ceil((high+err)*1e7)/1e7


def _pair(report, a, b):
    if a.net == b.net or not a.layers & b.layers:
        return
    kind = b.kind
    stats = report["counts"][kind]
    stats["pairs"] += 1
    need = report["required_mil"][kind]
    lower = box_pair(a.box,b.box)-a.error-b.error-GUARD
    if lower > need+DETAIL_MARGIN:
        stats["screened"] += 1
        return
    stats["detailed"] += 1
    lo, hi = _interval(a,b)
    result = "pass" if lo >= need else "violation" if hi < need else "unknown"
    row = dict(teardrop_id=a.key, net=a.net, layer=next(iter(a.layers)), other_id=b.key, other_net=b.net,
               kind=kind, required_mil=need, lower_mil=lo, upper_mil=hi, status=result,
               pad_estimate=kind in ("SMD Pad", "TH Pad"), applicable_layers=sorted(b.layers))
    report["details"].append(row)
    if result != "pass":
        report["unknown" if result == "unknown" else "violations"].append(row)


def audit(board, path):
    """返回 JSON 兼容摘要，details 只包含未被保守下界排除的近邻对。"""
    result = dict(ok=False, status="unknown", records=0, active=0, deleted=[], pairs=0, screened=0,
                  detailed=0, parsed=0, unknown=[], violations=[], details=[], required_mil={},
                  counts={k:dict(pairs=0,screened=0,detailed=0) for k in KINDS},
                  scope="同层异网泪滴对焊盘、通孔过孔和其他泪滴。未检查走线、钻孔间距、连接或实物。",
                  precision="焊盘中心和长宽按接口各 ±0.1 mil 作保守估算，设备未提供绝对精度保证。"
                            "其余仅计原生几何、弧离散与浮点误差，不含制造公差。")
    try:
        source = plain(path)
        if source.is_dir():
            docs = list(source.rglob("*.epcb2"))
            check(len(docs) == 1, "须有唯一 PCB 文档")
            source = plain(docs[0])
        result["records"], states, result["unknown"] = _records(source)
        result["deleted"] = [k for k, (_, _, d) in states.items() if d is None]
        result["active"] = len(states)-len(result["deleted"])
        result["required_mil"] = _rules(board)
        layers = frozenset(v["id"] for v in board["layers"])
        check(layers and len(layers) == board["count"] == len(board["layers"])
              and all(type(i) is int for i in layers), "铜层信息不完整")
        pads = [p for c in board["components"] for p in c["pads"]]
        check(len(pads) == board["padCount"] and not board["standalone"], "独立焊盘或数量不明")
        items = pads+board["vias"]+board["lines"]
        refs = {s["id"]:s for s in items}
        check(len(refs) == len(items) and all(type(o["net"]) is str and type(o["id"]) is str and o["id"]
              for o in items), "实体身份、网名不明或重复")
        native = _vias(source)
        if set(native) != {v["id"] for v in board["vias"]}:
            result["unknown"].append(dict(reason="原生与回读过孔身份不一致"))
        proofs = {}
        if any(p.get("drill") for p in pads):
            try:
                proofs = proofs_for(board,source)
            except Refusal:
                result["unknown"].append(dict(reason="通孔焊盘原生身份或外形未核实"))
        result["hole_evidence"] = dict(verified=len(proofs), api_differences=sum(
            not v["consistent"] for v in proofs.values()), source="原生封装逐实体核对，未按接口孔径推算外铜")
        copper, drops = [], []
        via_ids = {v["id"] for v in board["vias"]}
        for item in pads+board["vias"]:
            try:
                if item["id"] in via_ids:
                    copper.append(_via(item,native[item["id"]],layers))
                else:
                    copper.append(_pad(item,layers,proofs))
            except (KeyError, ValueError, TypeError, ArithmeticError, IndexError, Refusal) as exc:
                result["unknown"].append(dict(other_id=item["id"],
                    reason=str(exc) if isinstance(exc,Refusal) else "图元资料不完整"))
        for key, (_, record, data) in states.items():
            if data is None:
                continue
            try:
                a = _tear(key,data,layers,refs)
            except (KeyError, ValueError, TypeError, ArithmeticError, IndexError, Refusal) as exc:
                result["unknown"].append(dict(teardrop_id=key,record=record,
                    net=data.get("netName") if type(data.get("netName")) is str else None,
                    layer=data.get("layerId") if type(data.get("layerId")) is int else None,
                    reason=str(exc) if isinstance(exc,Refusal) else "路径或引用资料不明"))
                continue
            for b in copper:
                _pair(result,a,b)
            for b in drops:
                _pair(result,a,b)
            drops.append(a)
        for counter in ("pairs","screened","detailed"):
            result[counter] = sum(s[counter] for s in result["counts"].values())
        result["parsed"] = len(drops)
        check(result["pairs"], "没有可核实的同层异网对")
        result["status"] = "violation" if result["violations"] else "unknown" if result["unknown"] else "pass"
        result["ok"] = result["status"] == "pass"
    except (KeyError, ValueError, TypeError, ArithmeticError, IndexError, AttributeError, OSError, Refusal) as exc:
        result["unknown"].append(dict(reason=str(exc) if isinstance(exc,Refusal) else "文件或规则数据不完整"))
    return result
