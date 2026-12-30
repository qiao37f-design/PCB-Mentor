"""独立练习板的差分对读数。按图元实铜和线段端点分别检查，不估算传播时延。"""
from collections import Counter, defaultdict
from itertools import combinations, pairwise
from math import dist, fsum, isfinite
import re

from src.eda.client import check
from src.geometry.contact import Copper, EPS, shapes
from src.schematic.nets import extract, normal, parse_pads

MIL = .0254


def hub_pairs(intent):
    """显式按芯片、无源件、接口顺序列出五口的三类信号。只使用本稿登记的连接与引脚名。"""
    nets, names = intent["nets"], intent["pin_names"]
    result = []
    for port in ("UP", "D1", "D2", "D3", "D4"):
        for kind, suffix in (("TX", "T"), ("RX", "R"), ("D", "D")):
            pair = dict(name=port + "_" + kind, series={})
            for side, sign in (("positive", "P"), ("negative", "M")):
                first = f"{port}_{suffix}{sign}"
                last = f"{port}_C{sign}" if kind == "TX" else first
                code = "UP" if port == "UP" else "DN" + port[1:]
                signal = "D" if kind == "D" else "SS" + kind
                starts = [p for p in nets[first] if names.get(p) == f"USB_{signal}{sign}_{code}"]
                ends = [p for p in nets[last] if names.get(p, "").endswith(signal + ("+" if sign=="P" else "-"))]
                check(len(starts) == len(ends) == 1, "需核实芯片或接口极性 " + first)
                a, b = starts[0], ends[0]
                if first == last:
                    pair[side], pair["series"][side] = [[first, a, b]], []
                else:
                    mid = [p for p in nets[first] if p != a]
                    out = [p for p in nets[last] if p != b]
                    check(len(mid) == len(out) == 1 and mid[0].startswith("C"), "无法确认串联电容 " + first)
                    pair[side] = [[first, a, mid[0]], [last, out[0], b]]
                    pair["series"][side] = [mid[0].split(".")[0]]
            result.append(pair)
    return result


def _polarity(name):
    match = re.search(r"(?:^|_|TX|RX|D)([PM])(?:_|$)", name.upper())
    if name.endswith(("+", "-")):
        return "P" if name.endswith("+") else "M"
    return match[1] if match else None


def _reach(graph, start):
    seen, stack = {start}, [start]
    while stack:
        for other in graph[stack.pop()]:
            if other not in seen:
                seen.add(other)
                stack.append(other)
    return seen


def _walk(graph, start, end):
    # 同名铜或多条可选路径不能靠挑最短的一支消除疑点。
    chain = [start]
    while chain[-1] != end:
        choices = graph[chain[-1]] - set(chain[-2:])
        if len(choices) != 1:
            return []
        following, = choices
        if following in chain:
            return []
        chain.append(following)
    return chain if len(chain) == len(graph) and len(graph[end]) == 1 else []


def _trace(name, start, end, copper, lines, vias, pads, issues, shorts, previous):
    elements = {o.key: o for o in copper}
    first, last = pads[start]["id"], pads[end]["id"]
    physical = {k:set() for k in elements}
    strict = {k:set() for k in elements}
    joins = {}
    used = set()
    touches = []
    via_ids = set(vias) & set(elements)
    keys = set(lines) & set(elements)
    check(set(elements) == keys | via_ids | {first,last} and len(elements)==len(copper),
          "存在不支持或重复的目标铜图元 " + name)

    def link(a, b, where):
        strict[a].add(b)
        strict[b].add(a)
        joins[a,b] = joins[b,a] = where

    for a,b in combinations(elements, 2):
        if not elements[a].contact(elements[b]):
            continue
        physical[a].add(b)
        physical[b].add(a)
        touches.append((a,b))
        if a not in keys and b not in keys:
            continue
        x,y = (a,b) if a in keys else (b,a)
        if y in keys:
            ends = {elements[y].a, elements[y].b}
        elif y in via_ids:
            ends = {elements[y].a}
        else:
            continue
        match = {elements[x].a, elements[x].b} & ends
        if len(match) == 1:
            point, = match
            link(a,b,point)
            used.add((x,point))
            if y in keys:
                used.add((y,point))

    # 线段端点可以落在焊盘的任意有效铜面，不能强制它和焊盘中心坐标相同。
    for terminal in (first,last):
        pad = elements[terminal]
        for key in physical[terminal] & keys:
            line = elements[key]
            points = [p for p in (line.a,line.b) if (key,p) not in used and
                      pad.gap(Copper("", name, line.layers, p, p, line.radius)) <= EPS]
            if len(points) == 1:
                link(terminal,key,points[0])

    seen = _reach(physical, first)
    connected = last in seen
    chain = _walk(strict, first, last)
    extra = Counter()
    contacts = []
    labels = {first:start, last:end}
    sequence = chain or list(elements)
    for prefix, selected in (("line",keys),("via",via_ids)):
        labels.update({k:prefix+str(i) for i,k in enumerate((k for k in sequence if k in selected),1)})
    for a,b in touches:
        if b not in strict[a]:
            extra["pad" if elements[a].pin or elements[b].pin else
                  "via" if a in via_ids or b in via_ids else "line"] += 1
            contacts.append(dict(objects=[labels[a],labels[b]],
                                 layers=sorted(elements[a].layers & elements[b].layers),
                                 gap_mil=round(elements[a].gap(elements[b]),6)))
    notes = []
    if not connected:
        notes.append("实铜图未能连通两端")
    if len(seen) != len(elements):
        notes.append("存在分离的同网铜图元")
    if extra:
        notes.append("存在链外铜接触，需检查局部搭接或旁路")
    if not chain:
        notes.append("端点未构成单一完整链，不能累加作路径长度")
    if issues:
        notes.append("有相关原生检查项")
    if shorts:
        notes.append("与可识别的异网铜发生接触")
    lengths = {k:dist(elements[k].a,elements[k].b) for k in keys}
    added = None if previous is None else round(fsum(lengths[k] for k in keys-previous)*MIL,6)
    out = dict(net=name, pins=[start,end], connected=connected, total_mm=round(fsum(lengths.values())*MIL,6),
               tracks=len(keys), vias=len(via_ids), extra=dict(extra), notes=notes, drawn_mm=None,
               added_mm=added, extra_contacts=contacts, endpoint_layers=[pads[start]["layer"],pads[end]["layer"]],
               unique_mm=None, layers=[], changes=[], pad_offsets_mil=None,
               branches=sum(len(edges)>2 for edges in strict.values()), ordered_tracks=[])
    if chain:
        ordered = [k for k in chain if k in keys]
        check(ordered, "没有可量测的直线")
        layers = out["layers"]
        for i, key in enumerate(chain[1:-1], 1):
            prev, following = chain[i-1], chain[i+1]
            if key in keys:
                if joins[prev,key] == joins[key,following]:
                    notes.append("同一端点折回，疑似悬空支线")
                    break
                if prev in keys:
                    a = joins[chain[i-2],prev]
                    u,v = joins[prev,key],joins[key,following]
                    if sum((u[j]-a[j])*(v[j]-u[j]) for j in (0,1)) < -EPS:
                        notes.append("相邻走线形成锐角或回折，检查铜边重叠")
                layer = lines[key]["layer"]
                if not layers or layers[-1]!=layer:
                    layers.append(layer)
                out["ordered_tracks"].append(dict(layer=layer, length_mm=round(lengths[key]*MIL,6),
                    start_mil=list(joins[prev,key]), end_mil=list(joins[key,following])))
            else:
                a, b = lines[prev]["layer"], lines[following]["layer"]
                out["changes"].append(dict(start_layer=a, end_layer=b, after_track=len(out["ordered_tracks"])))
                if a == b:
                    notes.append("过孔未换层")
        else:
            out["drawn_mm"] = round(fsum(lengths[k] for k in ordered)*MIL,6)
            out["pad_offsets_mil"] = [round(dist((pads[p]["x"],pads[p]["y"]),q),6) for p,q in
                                      ((start,joins[first,chain[1]]),(end,joins[last,chain[-2]]))]
            if not notes:
                out["unique_mm"] = out["drawn_mm"]
    out["status"] = ("stop" if not connected or shorts or issues else "review" if notes else "unique")
    return out


def _level(items):
    return max((v["status"] for v in items), key=("unique","review","stop").index)


def _sum(items, field):
    values = [v[field] for v in items]
    return None if None in values else round(fsum(values),6)


def measure_pairs(sch, board, intent, pairs=None, *, before=None):
    """pairs 的每条腿为有序 [网名,起点,终点] 列表，series 两侧分别列每个间隔中的无源位号。"""
    check(board["unit"] == "mil" and len({v["id"] for v in board["layers"]}) == board["count"]
          == len(board["layers"]) and board["padCount"] == len(board["standalone"])
          + sum(len(c["pads"]) for c in board["components"]),
          "单位或活动铜层不明")
    pairs = hub_pairs(intent) if pairs is None else pairs
    check(pairs and len({row["name"] for row in pairs}) == len(pairs), "缺少差分对或名称重复")
    expected = normal(intent["nets"])
    check(expected == extract(sch["map"],"pins") == parse_pads(sch["pads"]) == parse_pads(board["pads"])
          and sorted(expected)==sorted(board["nets"]), "独立连接表与图纸导出不一致")
    wanted = [seg[0] for pair in pairs for side in ("positive","negative") for seg in pair[side]]
    targets = set(wanted)
    check(len(wanted)==len(targets) and targets <= set(expected), "子网重复或未登记")
    check(not any(x.get("net") in targets for kind in ("standalone","arcs","polylines","fills","pours")
                  for x in board[kind]), "有线段和过孔以外的目标网络图元")
    symbol_names = {c["ref"]+"."+p["n"]:p.get("name") for c in sch["parts"] for p in c["pins"]}
    check(len(symbol_names)==sum(len(c["pins"]) for c in sch["parts"]), "原理图引脚身份重复")
    parts = {c["ref"]:c for c in board["components"]}
    declared = {c["ref"]:c for c in intent["parts"]}
    check(len(parts)==len(board["components"]) and len(declared)==len(intent["parts"]), "重复位号")
    pads = {}
    for c in board["components"]:
        for p in c["pads"]:
            if p["net"] in targets:
                label = c["ref"]+"."+p["n"]
                check(label not in pads and label in expected[p["net"]], "目标焊盘不唯一或网名不符")
                pads[label] = p
    check(set(pads) == {pin for net in targets for pin in expected[net]}, "目标焊盘缺失")
    lines = {s["id"]:s for s in board["lines"] if s["net"] in targets}
    vias = {v["id"]:v for v in board["vias"] if v["net"] in targets}
    previous = None
    if before is not None:
        # 只有同源、原线逐段保留的底稿才可计算新增量，单次成板读数不能反推原有走线。
        old = {s["id"]:s for s in before["lines"]}
        check(before["unit"] == "mil" and len(old) == len(before["lines"])
              and {c["ref"]:c["id"] for c in before["components"]} == {k:v["id"] for k,v in parts.items()}
              and all(lines.get(key)==v for key,v in old.items() if v["net"] in targets)
              and all(k not in old or old[k]==v for k,v in lines.items()), "底稿身份或原线保留情况不符")
        previous = set(old)
    for line in lines.values():
        check(all(type(v) in (int,float) and isfinite(v) for v in [*line["start"], *line["end"], line["width"]])
              and line["width"]>0 and line["start"]!=line["end"], "目标线段数据无效")
    for via in vias.values():
        check(type(via["type"]) is int and via["type"]==0 and not via.get("blind")
              and all(type(via[k]) in (int,float) and isfinite(via[k]) for k in ("x","y","hole","diameter"))
              and 0<via["hole"]<via["diameter"], "过孔跨层或尺寸未知")
    all_objects, unsupported = shapes(board)
    copper = defaultdict(list)
    for obj in all_objects:
        copper[obj.net].append(obj)
    relevant = [o for o in all_objects if o.net in targets]
    check(len({o.key for o in relevant}) == len(relevant) == len(pads)+len(lines)+len(vias)
          and {o.key for o in relevant}==set(lines)|set(vias)|{p["id"] for p in pads.values()},
          "目标焊盘形状、层或铜图元不完整")
    shorted = {o.net for o in relevant if any(o.net!=other.net and o.contact(other) for other in all_objects)}
    problem_nets = {key for row in board["drc"]["issues"] for key in
                    (row.get("name"),(row.get("details") or {}).get("net"),(row.get("details") or {}).get("net2"))}
    def leg(definition, side):
        segments = definition[side]
        series = definition["series"][side]
        check(segments and len(segments) == len(series)+1 and len(set(series)) == len(series), "串联件数目不符")
        for i,ref in enumerate(series):
            item = parts[ref]
            pins = [ref+"."+p["n"] for p in item["pads"]]
            check(re.fullmatch("[CRL][0-9]+",ref) and len(pins)==2 and len(set(pins))==2
                  and set(pins)=={segments[i][2],segments[i+1][1]}
                  and item["part"]==declared[ref]["name"] and item["supplier"]==declared[ref]["supplier"],
                  "串联无源件身份或两端连接不符")
        terminal_names = []
        for pin in (segments[0][1],segments[-1][2]):
            name = intent["pin_names"].get(pin)
            check(name and name==symbol_names.get(pin)
                  and _polarity(name)==("P" if side=="positive" else "M"), "极性未确认或符号与连接表不同")
            terminal_names.append(name)
        readings = []
        for net, a, b in segments:
            check(sorted([a,b]) == expected[net], "子网必须为指定的两个端点")
            readings.append(_trace(net,a,b,copper[net],lines,vias,pads,net in problem_nets,net in shorted,previous))
        return dict(status=_level(readings), segments=readings, series=series, terminal_names=terminal_names,
                    connected=all(r["connected"] for r in readings), vias=sum(r["vias"] for r in readings),
                    total_mm=_sum(readings,"total_mm"), added_mm=_sum(readings,"added_mm"),
                    drawn_mm=_sum(readings,"drawn_mm"),
                    unique_mm=_sum(readings,"unique_mm"), via_vertical_mm=None, pad_internal_mm=None,
                    device_internal_mm=None, electrical_length_mm=None)

    result = []
    for definition in pairs:
        p,m = (leg(definition,side) for side in ("positive","negative"))
        check(len(p["series"])==len(m["series"]) and not set(p["series"]) & set(m["series"]),
              "两腿串联级数不一致或共用同一个两脚无源件")
        item = dict(name=definition["name"], positive=p, negative=m, status=_level([p,m]),
                    via_counts_equal=p["vias"]==m["vias"])
        for key in ("drawn_mm","unique_mm"):
            item["delta_"+key] = None if None in (p[key],m[key]) else round(abs(p[key]-m[key]),6)
        result.append(item)
    readings = [r for pair in result for side in ("positive","negative") for r in pair[side]["segments"]]
    return dict(pairs=result, counts=dict(pairs=len(result), subnets=len(readings),
                tracks=len(lines), vias=len(vias), total_mm=round(fsum(
                    dist(v["start"], v["end"]) for v in lines.values())*MIL,6),
                connected=sum(r["connected"] for r in readings), statuses=dict(Counter(p["status"] for p in result)),
                subnet_statuses=dict(Counter(r["status"] for r in readings))),
                unsupported_other_shapes=len(unsupported), drc_issues=len(board["drc"]["issues"]),
                scope="各子网独立核实铜接触，串联件只核对端子。仅计现有线段中心线，含焊盘覆盖段。"
                      "缺底稿时新增量未知。焊盘内路径、过孔垂直段、器件内部路径及电气长度未知。"
                      "不替代全板短路检查或孔径复核，不能据此判断高频性能。")
