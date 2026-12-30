"""TUSB8041 教学板的 USB 信号几何筛查。绘制线长不代表电气长度或链路认证。"""
from collections import Counter
from itertools import combinations, pairwise, product
from math import atan2, degrees, dist, fsum, isfinite
import re

from src.eda.client import check
from src.geometry.contact import segments
from src.schematic.nets import extract, normal

TI = "https://www.ti.com/lit/ds/symlink/tusb8041.pdf"
LESSON = "https://wiki.lceda.cn/zh-hans/design-production/pcb-design/moduler-design/usb-moduler.html"
SIDES = ("positive", "negative")
MIL = .0254


def _xy(item):
    return [item["x"], item["y"]]


def _nf(text):
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?|\.\d+)\s*([pnuµμ])F\s*", text or "", re.I)
    if match:
        return float(match[1])*{"p":.001,"n":1,"u":1000,"µ":1000,"μ":1000}[match[2].lower()]
    return None


def _limits(kind, pos, neg):
    ss = kind != "D"
    delta = abs(pos-neg) if pos is not None and neg is not None else None
    return dict(positive_mil=pos, negative_mil=neg, delta_mil=delta,
                ti_delta_limit_mil=5 if ss else 50, ti_operator="<" if ss else "<=",
                ti_drawn_delta_within=None if delta is None else (delta < 5 if ss else delta <= 50),
                ti_drawn_length_within=None if delta is None else max(pos,neg) <= 8000,
                lesson_drawn_delta_within=None if delta is None else delta <= 5,
                lesson_drawn_length_within=None if delta is None else max(pos,neg) <= 1800)


def _turn(a, b, c):
    u, v = b[0]-a[0], b[1]-a[1]
    x, y = c[0]-b[0], c[1]-b[1]
    angle = degrees(atan2(u*y-v*x, u*x+v*y))
    return 180-abs(angle), "左" if angle > 0 else "右"


def _trace(segment, board, ground_vias, chip_pad, socket_pad):
    net = segment["net"]
    lines = [s for s in board["lines"] if s["net"] == net]
    vias = [v for v in board["vias"] if v["net"] == net]
    check(all(v["type"]==0 and not v.get("blind") and 0 < v["hole"] < v["diameter"] for v in vias),
          "信号过孔尺寸或跨层类型不明 "+net)
    check(len(lines) == segment["tracks"] and len(vias) == segment["vias"], "报告与读回图元数不同 "+net)
    check(all(s["width"] > 0 and s["start"] != s["end"] and all(type(v) in (int,float) and isfinite(v)
              for v in (*s["start"],*s["end"],s["width"])) for s in lines), "线段数据不明 "+net)
    ordered = segment["ordered_tracks"]
    observed = Counter((s["layer"], tuple(sorted((tuple(s["start"]),tuple(s["end"]))))) for s in lines)
    reported = Counter((s["layer"], tuple(sorted((tuple(s["start_mil"]),tuple(s["end_mil"]))))) for s in ordered)
    check(not ordered or reported == observed, "报告与板上端点或重数不同 "+net)
    length = fsum(dist(s["start"],s["end"]) for s in lines)
    if segment["drawn_mm"] is not None:
        check(ordered and abs(segment["drawn_mm"]-length*MIL) <= .00000051, "绘制线长与回读不一致 "+net)
    valid = bool(ordered and segment["connected"] and segment["drawn_mm"] is not None and segment["status"]!="stop")
    bends, changes, seen = [], [], set()
    layers = []
    for j, s in enumerate(ordered):
        if not layers or layers[-1] != s["layer"]:
            layers.append(s["layer"])
        if not j:
            continue
        prev = ordered[j-1]
        at = s["start_mil"]
        check(prev["end_mil"] == at, "报告中的有序线段中断 "+net)
        if prev["layer"] == s["layer"]:
            inner,turn = _turn(prev["start_mil"],at,s["end_mil"])
            if inner < 180-1e-7:
                bends.append(dict(net=net, point_mil=at, layer=s["layer"], turn=turn,
                                  inner_deg=round(inner,6), risk=inner < 135-1e-7))
            continue
        match = [v for v in vias if _xy(v) == at]
        check(len(match)==1 and match[0]["id"] not in seen, "换层点无唯一过孔 "+net)
        via, = match
        seen.add(via["id"])
        nearest = min(ground_vias,key=lambda v:(dist(at,_xy(v)),v["id"]),default=None)
        changes.append(dict(net=net, via_id=via["id"], point_mil=at, start_layer=prev["layer"],
                            end_layer=s["layer"], after_track=j, type=via["type"], hole=via["hole"],
                            diameter=via["diameter"], from_chip_mil=dist(at,chip_pad),
                            from_connector_mil=dist(at,socket_pad),
                            nearest_ground_id=nearest["id"] if nearest else None,
                            nearest_ground_mil=dist(at,_xy(nearest)) if nearest else None))
    check([dict(start_layer=v["start_layer"],end_layer=v["end_layer"],after_track=v["after_track"])
           for v in changes] == segment["changes"] and layers == segment["layers"], "换层报告与线段不符 "+net)
    return dict(net=net, pins=segment["pins"], status=segment["status"], connected=segment["connected"],
                drawn_mil=length if valid else None, unique=valid and segment["status"]=="unique",
                layers=layers, changes=changes, via_count=len(vias),
                transitions_known=valid and len(changes)==len(vias),
                turns=Counter(b["turn"] for b in bends), bends=bends), lines


def _vias(a,b):
    records = []
    for p,m in zip(a["changes"],b["changes"]):
        records.append(dict(positive=p, negative=m, spacing_mil=dist(p["point_mil"],m["point_mil"]),
                            same_dimensions=all(p[k]==m[k] for k in ("type","hole","diameter")),
                            same_transition=all(p[k]==m[k] for k in ("start_layer","end_layer"))))
    known = a["transitions_known"] and b["transitions_known"]
    alike = len(a["changes"])==len(b["changes"]) and a["layers"]==b["layers"]
    return dict(known=known, equal_count=a["via_count"]==b["via_count"],
                matched_geometry=None if not known else alike and all(r["same_dimensions"] for r in records),
                paired=records, placement_verified=None)


def _five_widths(traces):
    # 只计异对同层直线铜。跨串联件的同一 TX 对不与自身比较；不同线宽时取较宽者。
    result = []
    for (a, left),(b,right) in combinations(traces.items(),2):
        nearest = worst = None
        if a.split("/")[0] == b.split("/")[0]:
            continue
        count = risk = 0
        for s,t in product(left,right):
            if s["layer"] != t["layer"]:
                continue
            count += 1
            gap = segments(s["start"],s["end"],t["start"],t["end"])-(s["width"]+t["width"])/2
            need = 5*max(s["width"],t["width"])
            margin = gap-need
            risk += int(margin < 0)
            if not nearest or gap < nearest["gap_mil"] or margin < worst["margin_mil"]:
                hit = dict(nets=[s["net"],t["net"]], tracks=[s["id"],t["id"]], layer=s["layer"],
                           gap_mil=gap, required_mil=need, margin_mil=margin)
                if not nearest or gap < nearest["gap_mil"]:
                    nearest = hit
                if not worst or margin < worst["margin_mil"]:
                    worst = hit
        result.append(dict(pairs=[a,b], comparisons=count, risks=risk, nearest=nearest, worst=worst))
    return result


def _capacitor(pair, side, legs, parts, expected, mapped, pads):
    first,second = legs
    a,b = first["pins"][1], second["pins"][0]
    ref = a.split(".")[0]
    check(ref.startswith("C") and ref==b.split(".")[0] and a!=b and
          pair[side]["series"]==[ref], "发送链未确认同一串联电容")
    item,declared,symbol = parts[ref],expected[ref],mapped[ref]
    check({p["n"] for p in item["pads"]}=={a.split(".")[1],b.split(".")[1]} and len(item["pads"])==2,
          "串联电容焊盘数量异常 "+ref)
    identity = (item["part"] == declared["name"] == symbol["part"] and
                item["supplier"] == declared["supplier"] == symbol["supplier"])
    pcb_value, intent_value = _nf(item.get("name")), _nf(declared.get("display"))
    value = pcb_value if identity and pcb_value is not None and pcb_value == intent_value else None
    start, end = first["pins"][0], second["pins"][1]
    c = _xy(item)
    to_chip = dist(c,_xy(pads[start]))
    to_usb = dist(c,_xy(pads[end]))
    return dict(pair=pair["name"],side=side,ref=ref,part=item["part"],center_mil=c,layer=item["layer"],
                matched_bom=identity,pcb_nf=pcb_value,intent_nf=intent_value,nominal_nf=value,
                nominal_100nf=None if value is None else value==100,
                chip_pin=start,connector_pin=end,center_to_chip_pin_mil=to_chip,
                center_to_connector_pin_mil=to_usb,closer_to_connector=to_usb < to_chip,
                center_to_chip_center_mil=dist(c,_xy(parts[start.split(".")[0]])),
                center_to_connector_center_mil=dist(c,_xy(parts[end.split(".")[0]])),
                chip_pad_span_mil=dist(_xy(pads[start]),_xy(pads[a])),
                connector_pad_span_mil=dist(_xy(pads[b]),_xy(pads[end])),
                drawn_chip_side_mil=first["drawn_mil"],drawn_connector_side_mil=second["drawn_mil"])


def _by_ref(items):
    rows = {r["ref"]:r for r in items}
    check(len(rows)==len(items),"重复位号")
    return rows


def audit(board, sch, intent, pair_report, *, ground="GND"):
    """使用同一次 measure_pairs 结果和原始只读板，区分整体信号与隔直电容两侧的子对。"""
    check(board["unit"]=="mil","板坐标须为 mil")
    expected = normal(intent["nets"])
    check(extract(sch["map"],"pins")==expected,"原理图与设计意图网络不同")
    parts, declared, mapped = _by_ref(board["components"]), _by_ref(intent["parts"]), _by_ref(sch["map"])
    pads = {}
    for ref,c in parts.items():
        for p in c["pads"]:
            pads.setdefault(ref+"."+p["n"],[]).append(p)
    pin_names = {c["ref"]+"."+p["n"]:p["name"] for c in sch["parts"] for p in c["pins"]}
    check(len(pin_names)==sum(len(c["pins"]) for c in sch["parts"]), "原理图引脚编号重复")
    layers = {l["id"] for l in board["layers"]}
    check(len(layers) == board["count"] == len(board["layers"]), "活动层记录不完整")
    check(len({o["id"] for o in board["lines"]+board["vias"]}) == len(board["lines"])+len(board["vias"]),
          "走线或过孔身份重复")
    ground_vias = [v for v in board["vias"] if v["net"]==ground and not v.get("blind") and v.get("type")==0]
    pairs, subpairs, caps, bends, transitions, traces = [], [], [], [], [], {}
    used = set()
    subtraces = {}
    for pair in pair_report["pairs"]:
        name = pair["name"]
        port, kind = name.rsplit("_",1)
        check(port in ("UP", "D1", "D2", "D3", "D4") and kind in ("TX","RX","D") and name not in traces,"未知或重复差分对 "+name)
        traces[name] = []
        sides = {}
        for side in SIDES:
            legs = pair[side]["segments"]
            check(len(legs)==(2 if kind=="TX" else 1), "差分子段数量不符 "+name)
            for leg in legs:
                net = leg["net"]
                check(net not in used and sorted(leg["pins"])==expected[net] and len(leg["pins"])==2,
                      "重复网络或子段端点不符 "+net)
                used.add(net)
                check(all(len(pads[k])==1 and pads[k][0]["net"]==net for k in leg["pins"]),
                      "板上焊盘重复、缺失或网名不符 "+net)
            endpoints = {k:pads[k][0] for leg in legs for k in leg["pins"]}
            start, end = legs[0]["pins"][0], legs[-1]["pins"][1]
            chip, socket = start.split(".")[0],end.split(".")[0]
            check(parts[chip]["part"]=="TUSB8041" and socket.startswith("J"),"主控或接口未核实 "+name)
            signal = "D" if kind == "D" else "SS"+kind
            code = "UP" if port == "UP" else "DN"+port[1:]
            suffix, sign = ("P","+") if side=="positive" else ("M","-")
            check(pin_names[start]==intent["pin_names"][start]==f"USB_{signal}{suffix}_{code}"
                  and pin_names[end]==intent["pin_names"][end] and pin_names[end].endswith(signal+sign),
                  "控制器端口或连接器极性无法核实 "+name)
            chip_pad, socket_pad = _xy(endpoints[start]),_xy(endpoints[end])
            items = []
            for index,leg in enumerate(legs):
                info, lines = _trace(leg,board,ground_vias,chip_pad,socket_pad)
                if leg.get("pad_offsets_mil") is not None:
                    first,last = leg["pins"]
                    ordered = leg["ordered_tracks"]
                    check(ordered and leg["pad_offsets_mil"] == [
                        round(dist(_xy(endpoints[first]),ordered[0]["start_mil"]),6),
                        round(dist(_xy(endpoints[last]),ordered[-1]["end_mil"]),6)],
                        "端点至焊盘中心的偏移发生变化 "+leg["net"])
                items.append(info)
                bends.extend(info["bends"])
                transitions.extend(info["changes"])
                check(all(line["layer"] in layers for line in lines), "走线层不在活动范围")
                traces[name].extend(lines)
                section = ("chip","connector")[index] if kind=="TX" else "direct"
                subtraces.setdefault(name+"/"+section,[]).extend(lines)
            sides[side] = dict(chip=start,connector=end,chip_to_connector_mil=dist(chip_pad,socket_pad),
                               chip_center_to_connector_center_mil=dist(_xy(parts[chip]),_xy(parts[socket])),
                               drawn_mil=fsum(i["drawn_mil"] for i in items)
                               if all(i["drawn_mil"] is not None for i in items) else None,
                               unique=all(i["unique"] for i in items),segments=items)
            if kind=="TX":
                caps.append(_capacitor(pair,side,items,parts,declared,mapped,endpoints))
        pos,neg = (sides[k] for k in SIDES)
        check(pos["chip"].split(".")[0]==neg["chip"].split(".")[0]
              and pos["connector"].split(".")[0]==neg["connector"].split(".")[0], "两侧接口身份不同")
        for index,(a,b) in enumerate(zip(pos["segments"],neg["segments"],strict=True)):
            label = ("chip","connector")[index] if kind=="TX" else "direct"
            subpairs.append(dict(pair=name,section=label,nets=[a["net"],b["net"]],unique=a["unique"] and b["unique"],
                                 drawn=_limits(kind,a["drawn_mil"],b["drawn_mil"]),vias=_vias(a,b)))
        pairs.append(dict(name=name,port=port,group=kind,positive=pos,negative=neg,
                          unique=pos["unique"] and neg["unique"],
                          drawn=_limits(kind,pos["drawn_mil"],neg["drawn_mil"])))
    check(pairs, "未提供差分对")
    check(not any(o.get("net") in used for key in ("standalone","arcs","polylines","fills","pours")
                  for o in board.get(key,[])), "存在未覆盖的信号图元")
    spacing = _five_widths(traces)
    subspacing = _five_widths(subtraces)
    via_pairs = [v for r in subpairs for v in r["vias"]["paired"]]
    return dict(summary=dict(pairs=len(pairs),subpairs=len(subpairs),signals=len(used),
                full_set=set(traces)=={p+"_"+k for p in ("UP","D1","D2","D3","D4") for k in ("TX","RX","D")},
                unique_pairs=sum(p["unique"] for p in pairs),unique_subpairs=sum(p["unique"] for p in subpairs),
                nonunique_pairs=sum(not p["unique"] for p in pairs),
                ti_delta_risks=sum(p["drawn"]["ti_drawn_delta_within"] is False for p in pairs),
                lesson_length_risks=sum(p["drawn"]["lesson_drawn_length_within"] is False for p in pairs),
                ti_subpair_delta_flags=sum(p["drawn"]["ti_drawn_delta_within"] is False for p in subpairs),
                capacitors=len(caps),nominal_100nf=sum(c["nominal_100nf"] is True for c in caps),
                nearer_connector=sum(c["closer_to_connector"] for c in caps),
                signal_vias=sum(v["net"] in used for v in board["vias"]),verified_transitions=len(transitions),
                via_pairs=len(via_pairs),bend_count=len(bends),
                bend_risks=sum(t["risk"] for t in bends),interpair_risks=sum(p["risks"]>0 for p in spacing),
                inter_subpair_risks=sum(p["risks"]>0 for p in subspacing),
                five_width_hits=sum(p["risks"] for p in spacing)),
                pairs=pairs,subpairs=subpairs,capacitors=caps,via_pairs=via_pairs,interpair=spacing,inter_subpair=subspacing,bends=bends,
                ground=dict(net=ground,named_through_vias=len(ground_vias),connected=None,return_path_verified=None,
                            tracks=sum(v["net"]==ground for v in board["lines"]),
                            native_drc_pass=board.get("drc",{}).get("pass"),
                            fills=sum(v.get("net")==ground for v in board.get("fills",[])),
                            pours=sum(v.get("net")==ground for v in board.get("pours",[]))),
                unknown=["介质与材料参数","90 Ω 差分阻抗","时延与电气长度","完整连续地平面与跨缝",
                         "地网连通及回流路径","隔直电容实际有效值","换层位置是否对称"],
                sources=dict(ti=dict(url=TI,sections=["11.1.1","11.1.3"],impedance_ohm=90,tolerance_percent=10,
                    ss_delta_lt_mil=5,usb2_delta_le_mil=50,max_recommended_mil=8000,
                    capacitor_nf=100,placement="TX 隔直电容靠 USB 接口，换层过孔靠控制器",
                    min_angle_deg=135,interpair_widths=5),
                    lesson=dict(url=LESSON,sections=["3.4–3.7","4.1–4.3"],controller="VL812",
                                recommended_mil=1800,delta_mil=5,return_via="换层处加回流地孔")),
                assumptions=["差分线长只计平面铜线中心线，跨电容按两侧相加，复核项不视作唯一电流路径。",
                    "电容两侧子对分别应用数值只作筛查；不把分段差直接定作整条链路不合格。",
                    "5W 取不同逻辑对同层直线铜边距和两线中较大宽度，不含泪滴、焊盘、过孔。",
                    "位置按器件中心或对应焊盘中心直线距离筛查，无厂家近距数值门槛。",
                    "换层孔按沿程顺序对照，matched_geometry 仅指层序、孔型、孔径及外径相同，不代表位置对称。",
                    "地孔仅按同名通孔找最近中心。回流有效性、地网连通和换层位置匹配须另验。"],
                electrical_pass=None)
