"""只读复算泪滴与同层异网直线的边距。结果不替代整板原生 DRC。

字段和路径约定见嘉立创 EDA 专业版格式说明
https://prodocs.lceda.cn/cn/format/primitives/pcb/teardrop/
https://prodocs.lceda.cn/cn/format/primitives/reference/t-pcb-single-polygon/
"""
from itertools import pairwise
import json
from math import asin, atan2, ceil, cos, dist, floor, hypot, isfinite, pi, radians, sin, tan
import re

from src.eda.client import Refusal, check, plain
from src.geometry.contact import segments
from src.pcb.actions import MIL

SAG = .0005
ROUNDING = 1e-7
# TPcbSinglePolygon 的近端自动闭合约为 0.1 mil。这里只接受远小于该区间的量化尾差。
CLOSURE = .0002


def _number(v):
    return type(v) in (int, float) and isfinite(v) and abs(v) <= 1e7


def _point(x, y):
    check(_number(x) and _number(y), "坐标无效")
    return x, y


def _count(radius, sweep):
    # 弓高 h = 2r sin²(Δθ/4)。限制段数，过大几何不作近似放行。
    check(0 < radius <= 1e7, "半径超出范围")
    step = min(pi/8, 4*asin(min(1., (SAG/(2*radius))**.5)))
    n = ceil(abs(sweep)/step)
    check(1 <= n <= 1024, "离散精度预算不足")
    return n, 2*radius*sin(sweep/(4*n))**2


def _arc(a, b, angle):
    check(_number(angle) and 0 < abs(angle) < 360 and a != b, "圆弧退化")
    # 逆时针为正。沿弦的左法向移 cot(θ/2) 倍半弦，保留大于半圆的有向弧。
    theta = radians(angle)
    dx, dy = b[0]-a[0], b[1]-a[1]
    c = .5/tan(theta/2)
    x, y = (a[0]+b[0])/2-dy*c, (a[1]+b[1])/2+dx*c
    radius = hypot(dx, dy)/(2*abs(sin(theta/2)))
    n, error = _count(radius, theta)
    start = atan2(a[1]-y, a[0]-x)
    pts = [(x+radius*cos(start+theta*i/n), y+radius*sin(start+theta*i/n)) for i in range(1, n)]
    return [*pts, b], error


def _polygon(raw):
    check(type(raw) is list and 4 <= len(raw) <= 4096, "泪滴路径长度不符")
    if raw[0] == "CIRCLE":
        _, x, y, r = raw
        _point(x, y)
        check(_number(r), "整圆半径无效")
        count, error = _count(r, 2*pi)
        pts = [(x+r*cos(2*pi*i/count), y+r*sin(2*pi*i/count)) for i in range(count)]
        return [*pts, pts[0]], error+ROUNDING
    pts, error = [_point(*raw[:2])], 0.
    i = 2
    while i < len(raw):
        op = raw[i]
        i += 1
        if op == "L":
            check(i < len(raw) and _number(raw[i]), "直线参数缺失")
            while i < len(raw) and _number(raw[i]):
                pts.append(_point(*raw[i:i+2]))
                i += 2
        elif op == "ARC":
            points, bound = _arc(pts[-1], _point(*raw[i+1:i+3]), raw[i])
            pts.extend(points)
            error = max(error, bound)
            i += 3
        else:
            raise Refusal("未知或暂不支持的泪滴路径指令")
        check(len(pts) <= 1025, "泪滴顶点数超出上限")
    check(len(pts) >= 4, "路径边数不足")
    if pts[0] != pts[-1]:
        residual = dist(pts[0], pts[-1])
        # 最后一条短弧的端点扰动传播不超过残差。大圆弧不适用此界，留给人工核查。
        check(residual <= CLOSURE and (op != "ARC" or abs(raw[-3]) <= 180),
              "路径未闭合或尾弧误差不能确定")
        pts[-1] = pts[0]
        error += 2*residual
    error += ROUNDING
    edges = list(pairwise(pts))
    check(abs(sum(a[0]*b[1]-a[1]*b[0] for a, b in edges)) > ROUNDING, "轮廓面积退化")
    for j, (a, b) in enumerate(edges):
        c = edges[j-1][0]
        cross = (a[0]-c[0])*(b[1]-a[1])-(a[1]-c[1])*(b[0]-a[0])
        check(cross or (a[0]-c[0])*(b[0]-a[0])+(a[1]-c[1])*(b[1]-a[1]) >= 0, "轮廓相邻边重叠")
        check(dist(a, b) > 2*error, "轮廓含重叠或过短的边")
        for k in range(j+2, len(edges)):
            if j == 0 and k == len(edges)-1:
                continue
            u, v = edges[k]
            if (max(a[0], b[0])+2*error < min(u[0], v[0]) or max(u[0], v[0])+2*error < min(a[0], b[0])
                    or max(a[1], b[1])+2*error < min(u[1], v[1]) or max(u[1], v[1])+2*error < min(a[1], b[1])):
                continue
            check(segments(a, b, u, v) > 2*error, "轮廓自交或误差范围内无法区分")
    return pts, error


def _inside(p, points):
    x, y = p
    odd = False
    for (a, b), (c, d) in pairwise(points):
        if (b > y) != (d > y) and x < a+(c-a)*(y-b)/(d-b):
            odd = not odd
    return odd


def _distance(points, line, error, need):
    p, q = line["start"], line["end"]
    # 泪滴是实心铜。中心线完全落入铜内时，不能误报到边界的正距离。
    distance = 0. if _inside(p, points) or _inside(q, points) else min(
        segments(p, q, a, b) for a, b in pairwise(points))
    value = distance-line["width"]/2
    lo = max(0., floor((value-error)*1e7)/1e7)
    hi = max(0., ceil((value+error)*1e7)/1e7)
    return dict(track_id=line["id"], track_net=line["net"], lower_mil=lo, upper_mil=hi,
                status="violation" if hi < need else "pass" if lo >= need else "unknown")


def _unique(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, "记录字段重复")
        result[key] = value
    return result


def _records(path):
    source = plain(path)
    if source.is_dir():
        files = list(source.rglob("*.epcb2"))
        check(len(files) == 1, "须有唯一 PCB 文档")
        source = plain(files[0])
    check(source.suffix.lower() == ".epcb2", "须提供 PCB 文档或其工程目录")
    states, unknown, count = {}, [], 0
    with source.open(encoding="utf-8-sig") as f:
        for number, line in enumerate(f, 1):
            head, separator, raw = line.rstrip().partition("||")
            if "TEARDROP" not in head or not re.search(r'"type"\s*:\s*"TEARDROP"', head):
                continue
            count += 1
            try:
                h = json.loads(head, object_pairs_hook=_unique)
                ident = h["id"]
                check(separator and h["type"] == "TEARDROP" and type(ident) is str and ident
                      and type(h["ticket"]) is int, "记录头不完整")
                # 文件尾的完整 JSON 可以没有末尾竖线，只有明确的空体占位符才是删除。
                value = None if raw == "|" else json.loads(raw.removesuffix("|"), object_pairs_hook=_unique)
                check(raw == "|" or type(value) is dict, "空体不明")
                states[ident] = (h["ticket"], number, value)
            except (Refusal, KeyError, TypeError, ValueError):
                unknown.append(dict(record=number, reason="泪滴记录损坏或删除状态不明"))
    return count, states, unknown


def _rule(board):
    check(board["schema"] == 1 and board["unit"] == "mil", "PCB 单位或版本不符")
    tables = [t for t in board["rule"]["spacing"].values() if t["isSetDefault"]]
    check(len(tables) == 1, "没有唯一的默认安全间距矩阵")
    table = tables[0]
    names = table["row"]
    check(table["unit"] == "mm" and len(set(names)) == len(names) and set(table["tables"]) == {"1"}
          and table["tables"]["1"]["status"] == 1 and table["column"] == names[:-1], "安全间距表状态不支持")
    i, j = sorted((names.index("Track"), names.index("Fill Region/Teardrop")))
    mm = table["tables"]["1"]["content"][j][i]
    check(_number(mm) and mm > 0, "泪滴与走线的间距规则无效")
    return mm


def audit(board, path, *, compact=False):
    """完整模式逐对保留区间。精简模式只省略包围盒已能严格证明安全的对。"""
    result = dict(scope="只复核泪滴与同层异网直线，未检查焊盘、过孔及其他图元",
                  error_scope="区间仅覆盖读数几何的弓高和浮点误差，不含编辑器导出或制造公差",
                  ok=False, status="unknown", records=0, active=0, deleted=[], pairs=0,
                  teardrops=[], violations=[], unknown=[])
    try:
        result["records"], states, result["unknown"] = _records(path)
        result["deleted"] = [k for k, (_, _, v) in states.items() if v is None]
        result["active"] = len(states)-len(result["deleted"])
        mm = _rule(board)
        need = mm/MIL
        result.update(required_mm=mm, required_mil=need)
        layers = {v["id"] for v in board["layers"]}
        check(len(layers) == board["count"] and layers, "铜层信息不完整")
        check(type(compact) is bool, "精简模式值必须明确")
        bounds = {}
        skipped = 0
        ids = set()
        for line in board["lines"]:
            check(type(line["id"]) is str and line["id"] and line["id"] not in ids and type(line["net"]) is str and line["net"]
                  and type(line["layer"]) is int and line["layer"] in layers and _number(line["width"]) and line["width"] > 0
                  and _point(*line["start"]) != _point(*line["end"]), "直线的网名、层、宽度或身份不明")
            ids.add(line["id"])
            if compact:
                x,y = line["start"]
                u,v = line["end"]
                bounds[line["id"]] = (min(x,u), min(y,v), max(x,u), max(y,v), line["width"]/2)
        refs_by_id = {x["id"]:x for x in board["lines"]+board.get("vias", [])+
                      [pad for c in board.get("components", []) for pad in c["pads"]]}
        check(result["active"] > 0, "未得到可核实的泪滴")
        for ident, (ticket, record, item) in states.items():
            if item is None:
                continue
            try:
                layer, net = item["layerId"], item["netName"]
                refs = item.get("refs", [])
                check(type(layer) is int and layer in layers and type(net) is str and net and not item.get("partitionId"),
                      "泪滴层、网名或分区不明")
                check(type(refs) is list and all(type(k) is str for k in refs), "泪滴引用格式不明")
                check(all(k in refs_by_id and refs_by_id[k]["net"] == net
                          and (k not in ids or refs_by_id[k]["layer"] == layer) for k in refs),
                      "泪滴引用与当前铜对象、网络或层不符")
                points, error = _polygon(item["path"])
                path_data = item["path"]
                residual = 0. if path_data[0] == "CIRCLE" else dist(path_data[:2], path_data[-2:])
                checks = []
                separated = 0
                if compact:
                    xs, ys = zip(*points)
                    left, bottom, right, top = min(xs), min(ys), max(xs), max(ys)
                for line in board["lines"]:
                    if line["layer"] == layer and line["net"] != net:
                        if compact:
                            x,y,u,v,r = bounds[line["id"]]
                            # 输入直线的包围盒按半线宽扩张，离散泪滴按弓高与舍入误差扩张。
                            gap = max(x-right, left-u, y-top, bottom-v)
                            if gap > need + error + r + ROUNDING:
                                separated += 1
                                continue
                        row = _distance(points, line, error, need)
                        checks.append(row)
                        if row["status"] != "pass":
                            target = "violations" if row["status"] == "violation" else "unknown"
                            result[target].append(dict(teardrop_id=ident, net=net, layer=layer, **row))
                result["pairs"] += len(checks) + separated
                skipped += separated
                result["teardrops"].append(dict(id=ident, net=net, layer=layer, ticket=ticket, record=record,
                    refs=refs, closure_mil=residual, segments=len(points)-1, error_mil=error, checks=checks))
                if compact:
                    result["teardrops"][-1]["bounded_pairs"] = separated
            except (KeyError, ValueError, TypeError, ArithmeticError, IndexError, Refusal) as exc:
                result["unknown"].append(dict(teardrop_id=ident, record=record,
                    reason=str(exc) if isinstance(exc, Refusal) else "无法确认路径或关联数据"))
        if compact:
            result["bounded_pairs"] = skipped
        check(result["pairs"] > 0, "没有可复核的同层异网直线对")
        result["status"] = "violation" if result["violations"] else "unknown" if result["unknown"] else "pass"
        result["ok"] = result["status"] == "pass"
    except (KeyError, ValueError, TypeError, ArithmeticError, IndexError, AttributeError, OSError, Refusal) as exc:
        result["unknown"].append(dict(reason=str(exc) if isinstance(exc, Refusal) else "无法读取或核实规则和板数据"))
    return result
