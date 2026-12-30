"""TUSB8041 无源晶体专项。只核对本次已识别的器件组合，不做通用起振判定。"""
from math import dist, fsum

from src.eda.client import Refusal, check
from src.geometry.contact import Copper, connectivity, pad, segments
from src.pcb.actions import MIL
from src.schematic.nets import parse_pads, verify_schematic
from .pathnet import build_net, measure, numeric

# 来自当前教学板的物料清单及本地器件目录。更换料号后不能继承这些额定值。
PARTS = {
    "U1": ("PM-RGC64-EP", "TUSB8041"),
    "Y1": ("C91744", "X1E0000210264"),
    "C1": ("C501847", "0603CG300F500NT"),
    "C2": ("C501847", "0603CG300F500NT"),
    "R4": ("C22935", "0603WAF1004T5E"),
}
VALUES = {"Y1":"24 MHz", "C1":"30 pF", "C2":"30 pF", "R4":"1 M"}
SIGNALS = {
    "XI": ("U1.62", "Y1.1", "C1.1", "R4.1"),
    "XO": ("U1.61", "Y1.3", "C2.1", "R4.2"),
}
GROUND = {"U1.EP", "Y1.2", "Y1.4", "C1.2", "C2.2"}
SOURCES = {
    "device": "https://www.ti.com/lit/ds/symlink/tusb8041.pdf",
    "load": "https://www.ti.com/lit/an/slla122/slla122.pdf",
    "lesson": "https://wiki.lceda.cn/zh-hans/design-production/pcb-design/moduler-design/usb-moduler.html",
}


def _point(obj):
    p = (obj["x"], obj["y"])
    check(all(map(numeric, p)), "器件或焊盘坐标无效")
    return p


def _parts(items, field):
    chosen = {}
    for item in items:
        ref = item["ref"]
        if ref in PARTS:
            check(ref not in chosen and (item["supplier"],item[field]) == PARTS[ref],
                  f"{ref} 物料身份不明，拒绝套用晶体参数")
            chosen[ref] = item
    check(chosen.keys() == PARTS.keys(), "晶体专项所需物料不完整")
    return chosen


def _topology(spec, sch, board):
    check(board["unit"] == "mil" and board["schema"] == 1, "仅接受已识别的 mil 读数")
    expected = _parts(spec["parts"], "name")
    symbols = _parts(sch["parts"], "part")
    parts = _parts(board["components"], "part")
    for ref, item in parts.items():
        check(item["footprint"]["name"] == expected[ref]["footprint"], f"{ref} 封装不符")
        if ref != "U1":
            check(item["name"] == expected[ref]["display"] == VALUES[ref], f"{ref} 板上标值与意图不符")
    check(all(t["ok"] for t in verify_schematic(spec, sch).values()), "原理图双网表不符")
    check(sch["drc"] == [] and board["drc"]["pass"] is True and board["drc"]["issues"] == []
          and board["drc"]["groups"] == [],
          "原生 DRC 回执不完整或存在违规")
    names = {"U1.62":"XI", "U1.61":"XO", "U1.EP":"VSS",
             "Y1.1":"OSC1", "Y1.3":"OSC2", "Y1.2":"GND", "Y1.4":"GND"}
    labels = {}
    for ref, part in symbols.items():
        for pin in part["pins"]:
            key = ref+"."+pin["n"]
            check(key not in labels, f"符号重复引脚 {key}")
            labels[key] = pin["name"]
            if key in names or ref != "U1":
                check(pin["unused"] is False, f"时钟或接地端被标为未用 {key}")
    check(all(labels.get(k)==name for k,name in names.items()), "XI、XO、晶体脚位或外壳标识不符")
    targets = {**{k:n for n,keys in SIGNALS.items() for k in keys}, **dict.fromkeys(GROUND,"GND")}
    pads = {}
    actual = {n:[] for n in SIGNALS}
    for item in board["components"]:
        for p in item["pads"]:
            key = item["ref"]+"."+p["n"]
            if p["net"] in SIGNALS:
                actual[p["net"]].append(key)
            if key in targets:
                check(key not in pads and p["net"]==targets[key], f"关键焊盘缺失、重号或网络错误 {key}")
                pads[key] = p
    check(pads.keys()==targets.keys() and targets.keys()<=labels.keys(), "关键引脚或焊盘不完整")
    exported = parse_pads(board["pads"])
    for net, keys in SIGNALS.items():
        check(all(sorted(row)==sorted(keys) for row in (actual[net],spec["nets"][net],exported[net])),
              f"{net} 必须包含晶体、对应负载电容、反馈电阻和芯片端点")
    check(GROUND <= set(spec["nets"]["GND"]) and GROUND <= set(exported["GND"]),
          "外壳、负载电容或芯片裸焊盘的地网未确认")
    return parts, pads, labels


def _physical(board):
    check(not any(board[k] for k in ("arcs","polylines","standalone","pours","poured","fills")),
          "存在未覆盖的铜对象，需另核时钟区域")
    layers = {l["id"] for l in board["layers"] if l["type"]=="SIGNAL"}
    check(len(layers)==board["count"] and layers, "信号层信息不完整")
    for s in board["lines"]:
        check(s["layer"] in layers and numeric(s["width"]) and s["width"]>0
              and len(s["start"])==len(s["end"])==2 and all(map(numeric,(*s["start"], *s["end"])))
              and dist(s["start"],s["end"])>0, "铜线读数不完整")
    state = connectivity(board,{**SIGNALS, "GND": sorted(GROUND)})
    # 连接器槽孔可能无法建模。只采信已识别铜上确实存在的连接，不能反推出整板通过。
    check(all(m.startswith("焊盘形状或层未知 ") for m in state["unknown"]), "存在未确认的铜层或跨层信息")
    for net, required in {**SIGNALS,"GND":GROUND}.items():
        info = state["nets"][net]
        check(not info["shorted"] and any(set(required)<=set(g) for g in info["groups"]),
              f"{net} 关键铜端点未连通或短路")
    return layers, state["unknown"]


def _path(board, net, pads, layers):
    lines = [s for s in board["lines"] if s["net"]==net]
    vias = [v for v in board["vias"] if v["net"]==net]
    check(lines, f"{net} 没有实测走线")
    anchors, states, offsets = [], {}, {}
    for label in SIGNALS[net]:
        item = pads[label]
        obj = pad(item, label, layers)
        check(obj and not obj.hole and item["layer"] in layers, f"{label} 焊盘形状不支持")
        center = _point(item)
        # 编辑器栅格使线端未必正中焊盘。只选中心线端点确实落在焊盘铜面内的最近点。
        hits = {tuple(p) for s in lines if s["layer"]==item["layer"] for p in (s["start"],s["end"])
                if obj.gap(Copper("",net,obj.layers,tuple(p),tuple(p)))<=0}
        check(hits, f"{label} 缺少可核实的铜面内线端")
        pos = min(hits,key=lambda p:(dist(center,p),p))
        ref, pin = label.split(".")
        anchors.append((ref,dict(item,x=pos[0],y=pos[1])))
        states[ref,pin] = "same"
        offsets[label] = dict(anchor_mil=list(pos),offset_mm=round(dist(center,pos)*MIL,6))
    group = {k:[] for k in ("arcs","fills","pours","polylines","standalone","issues")}
    group.update(pads=anchors,lines=lines,vias=vias)
    graph = build_net(net,group,layers,states,[])
    check(not graph["limited"] and not graph["reasons"], f"{net} 无法完整量测")
    ids = {p["ref"]+"."+p["pin"]:i for i,p in enumerate(graph["pins"])}
    start, end, *_ = SIGNALS[net]
    route = measure(graph,ids[start],ids[end])
    check(route["kind"]=="unique" and route["status"]=="info", f"{net} 端点路径缺失或不唯一")
    return dict(start=start,end=end,anchors=offsets,
                pad_centers_mm=round(dist(_point(pads[start]),_point(pads[end]))*MIL,6),
                path_mm=route["length_mm"],path_layer_changes=route["changes"],
                path_vias=route["via_count"],layers=sorted({s["layer"] for s in lines}),
                all_segments=len(lines),all_vias=len(vias),
                all_drawn_mm=round(fsum(dist(s["start"],s["end"]) for s in lines)*MIL,6))


def _nearest(board, labels):
    # 按 U1 的接口引脚识别可能切换的线，不能从网名或图形推断实际活动频率。
    dynamic = {p["net"] for c in board["components"] if c["ref"]=="U1" for p in c["pads"]
               if labels.get("U1."+p["n"],"").startswith(("USB_D","USB_SS","SCL/","SDA/","PWRCTL1/","PWRCTL2/","PWRCTL3/","PWRCTL4/","OVERCUR"))}
    targets = [s for s in board["lines"] if s["net"] in SIGNALS]
    best = {}
    for other in board["lines"]:
        if not other["net"] or other["net"] not in dynamic:
            continue
        for s in targets:
            key = "same_layer" if s["layer"]==other["layer"] else "other_layer_projection"
            gap = segments(s["start"],s["end"],other["start"],other["end"])-(s["width"]+other["width"])/2
            if key not in best or gap < best[key][0]:
                best[key] = gap, s, other
    return {k:dict(clock=s["net"],clock_line=s["id"],clock_layer=s["layer"],net=o["net"],
                   other_line=o["id"],other_layer=o["layer"],edge_gap_mm=round(max(0,g)*MIL,6))
            for k,(g,s,o) in best.items()}


def audit(spec, sch, pcb, *, parasitic_pf=None, enabled=True):
    """parasitic_pf 是 Cboard+Cdevice 总等效寄生假设，缺省时不估计有效 CL。"""
    check(enabled is True,"本次未启用无源晶体检查")
    check(parasitic_pf is None or numeric(parasitic_pf) and parasitic_pf>=0,"寄生假设无效")
    try:
        parts, pads, names = _topology(spec,sch,pcb)
        layers, skipped = _physical(pcb)
        paths = {net:_path(pcb,net,pads,layers) for net in SIGNALS}
        center = dist(_point(parts["U1"]),_point(parts["Y1"]))
        # 目录标称值，仅对上面已核对的五个物料有效。频率公差不能代替全温稳定度。
        c1, c2 = 30, 30
        series = c1*c2/(c1+c2)
        return dict(status="review",device=PARTS["U1"][1],crystal=PARTS["Y1"][1],
                    nominal_mhz=24,feedback_ohm=1000000,ground_pads=sorted(GROUND),
                    load=dict(capacitors_pf=[c1,c2],rated_pf=18,series_pf=series,
                              assumed_parasitic_pf=parasitic_pf,required_parasitic_pf=18-series,
                              effective_pf=None if parasitic_pf is None else series+parasitic_pf,
                              delta_pf=None if parasitic_pf is None else series+parasitic_pf-18),
                    catalog=dict(tolerance_ppm=10,esr_ohm=40,frequency_stability_ppm=None,
                                 worst_case_esr_ohm=None,fundamental_mode_confirmed=None),
                    limits=dict(frequency_stability_abs_ppm_max=100,recommended_esr_max_ohm=50,
                                crystal_load_pf=[12,24],mode="基频"),
                    center_mm=round(center*MIL,6),signals=paths,nearby=_nearest(pcb,names),
                    unsupported_pads=skipped,sources=dict(SOURCES),physical_test=None,
                    notes=["TI §8.3.4–6、§11 要求靠近、短线、避开切换线，未设定本检查的毫米阈值。",
                           "负载是假设总寄生与两只标称电容串联等效值之和。教学示例不替代芯片与晶体规格。",
                           "SLLA122 第4页用于负载估算。目录 ESR 未确认最坏值，公差不能替代频稳。寄生、起振与实物均待核。",
                           "路径仅计实测焊盘内线端之间的平面走线，支路全部计入绘制总长，不计过孔桶长。",
                           "邻线仅筛选 U1 的 USB 数据、串行、端口控制与过流线段，不含焊盘与过孔。跨层仅为投影。"])
    except (KeyError, TypeError, IndexError, AttributeError, ValueError, ArithmeticError) as exc:
        raise Refusal("晶体专项输入不完整，停止核验") from exc
