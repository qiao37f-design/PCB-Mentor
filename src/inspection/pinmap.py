"""读出位号、端子和网名，用于平面图与原理图对照。这里不推断铜连通或电气正确性。"""
from collections import Counter, defaultdict
from math import dist, fsum, isfinite
from src.eda.client import check, save


def named(value):
    return isinstance(value, str) and bool(value.strip())


def items(data, field):
    values = data.get(field)
    check(isinstance(values, list) and all(isinstance(v, dict) for v in values), f"缺少可读的 {field} 列表")
    return values


def terminals(devices, field, label, notes):
    refs = Counter()
    endpoints = defaultdict(list)
    for component in devices:
        ref = component.get("ref")
        if not named(ref):
            notes.append(f"{label}存在无有效位号的器件，未计入端点")
            continue
        refs[ref] += 1
        pads = items(component, field)
        if not pads:
            notes.append(f"{label}的 {ref} 没有可读端子")
        for p in pads:
            pin = p.get("n")
            if not named(pin):
                notes.append(f"{label}的 {ref} 存在缺号端子")
                continue
            # 不拼接字符串。含点号的位号与封装端子可能撞名。
            endpoints[ref, pin].append(p.get("net"))
    return refs, endpoints


def resources(board, components, issues):
    pads, vias, lengths = Counter(), Counter(), defaultdict(list)
    for c in components:
        pads.update(p["net"] for p in c["pads"] if named(p.get("net")))
    via_list = items(board, "vias")
    vias.update(v["net"] for v in via_list if named(v.get("net")))
    unknown, missing = 0, 0
    for seg in items(board, "lines"):
        if not named(seg.get("net")):
            missing += 1
            continue
        coords = [seg.get(k) for k in ("start", "end")]
        if not all(isinstance(p, list) and len(p) == 2 and all(
                type(x) in (float, int) and isfinite(x) for x in p) for p in coords):
            unknown += 1
            continue
        length = dist(*coords)
        if not isfinite(length):
            unknown += 1
            continue
        lengths[seg["net"]].append(length)
    if unknown or missing:
        issues.append(f"未计入直线的记录中，缺网名 {missing} 段，坐标不可用 {unknown} 段")
    if len(via_list) > sum(vias.values()):
        issues.append("存在未分配网名的过孔，未计入网络统计")
    names = {v for v in board.get("nets", []) if named(v)} | pads.keys() | vias.keys() | lengths.keys()
    return [dict(net=k, pads=pads[k], vias=vias[k], segments=len(lengths[k]),
                 mm=round(fsum(lengths[k]) * 0.0254, 6)) for k in sorted(names)]


def compare(sch, board):
    check(isinstance(sch, dict) and isinstance(board, dict), "原理图或板图数据不可用")
    check(board.get("unit") == "mil", "读数单位未经核实，不推断线长")
    components = items(board, "components")
    notes, records = [], []
    refs_a, pins = terminals(items(sch, "map"), "pins", "原理图", notes)
    refs_b, pads = terminals(components, "pads", "PCB", notes)
    counts = Counter()
    for ref, pin in sorted(pins.keys() | pads.keys()):
        a, b = pins.get((ref, pin), []), pads.get((ref, pin), [])
        # 同号多焊盘可能为散热片或并接焊盘。保留全部网名，由人工确认映射。
        if refs_a[ref] > 1 or refs_b[ref] > 1:
            state, reason = "uncertain", "位号重复"
        elif len(a) > 1 or len(b) > 1:
            state, reason = "uncertain", "端子编号重复"
        elif not a or not b:
            state, reason = "uncertain", "仅 PCB 有记录" if not a else "仅原理图有记录"
        elif a[0] == b[0] == "":
            state, reason = "empty", "两侧未分网"
        elif not named(a[0]) or not named(b[0]):
            state, reason = "uncertain", "缺少明确网名"
        elif a == b:
            state, reason = "same", "网名一致"
        else:
            state, reason = "different", "网名不同"
        counts[state] += 1
        def display(seq):
            return " / ".join(n if named(n) else "未分网" for n in seq) or "无记录"
        records.append(dict(ref=ref, pin=pin, schematic=display(a), pcb=display(b), state=state, reason=reason))
    if not counts["same"] and not counts["different"]:
        notes.append("没有可双向对照的已命名端子，请先人工核查原理图和 PCB")
    if board.get("standalone"):
        notes.append("有独立焊盘，未将其合并到器件端子")
    if board.get("arcs"):
        notes.append("存在圆弧走线，直线小计不包含弧长")
    by_net = resources(board, components, notes)
    return dict(matched=counts["same"], unresolved=counts["uncertain"], empty=counts["empty"],
                mismatches=[r for r in records if r["state"] == "different"], records=records,
                by_net=by_net, issues=notes)


def inspect(sch, board, out, *, origin=None):
    from src.reporting.pinmap import render
    data = compare(sch, board)
    if origin:
        data["origin"] = origin
    data["drc_items"] = len(items(board["drc"], "issues"))
    data["sch_items"] = len(sch["drc"])
    save(out / "pinmap.json", data)
    with (out / "pinmap.html").open("x", encoding="utf8") as f:
        f.write(render(data))
    return dict(matched=data["matched"], different=len(data["mismatches"]), pending=data["unresolved"],
                empty=data["empty"], notes=len(data["issues"]), drc_items=data["drc_items"])
