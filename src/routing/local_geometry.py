"""从实际铜和间距矩阵建立只读约束。仅支持双层矩形板上的顶层直线。"""
from itertools import combinations
from math import dist, isfinite

from src.eda.client import check
from src.geometry.contact import Copper, EPS, connectivity, rectangle, shapes
from src.pcb.actions import MIL, pins, rules, xy
from src.routing.clearance import spacing
from src.routing.search import Task

TOP = frozenset([1])


def number(x):
    return type(x) in (int, float) and isfinite(x)


def edge_gap(frame, obj):
    x, y, u, v = obj.box
    return min(x-frame[0], y-frame[1], frame[2]-u, frame[3]-v)


def matrix(board):
    rule = rules(board)
    table, = [t for t in board["rule"]["spacing"].values() if t["isSetDefault"]]
    names = table["row"]
    check(names[:3] == ["Track", "SMD Pad", "TH Pad"] and len(names) == len(set(names))
          and table["column"] == names[:-1] and set(table["tables"]) == {"1"}
          and table["tables"]["1"]["status"] == 1, "间距表名称、分层或状态不支持")
    data = table["tables"]["1"]["content"]

    check([len(row) for row in data] == list(range(1, 12)) + [11, 12], "不支持的间距矩阵维度")

    def gap(a, b):
        i, j = sorted((names.index(a), names.index(b)))
        value = data[j][i]
        check(number(value) and value > 0, f"间距值无效 {a} / {b}")
        return value / MIL

    for a in ("Track", "SMD Pad", "TH Pad", "Hole"):
        for b in ("Track", "SMD Pad", "TH Pad", "Board Outline"):
            gap(a, b)
    check(0 < rule["minimum"] <= rule["width"] <= rule["maximum"] < float("inf"), "默认线宽超出工程规则")
    return rule, gap


def geometry(board, nets, obstacles):
    check(board["schema"] == 1 and board["unit"] == "mil" and board["count"] == 2 and len(board["layers"]) == 2
          and {v["id"] for v in board["layers"]} == {1, 2}
          and all(v["type"] == "SIGNAL" and v["layerStatus"] != 0 and v["locked"] is False for v in board["layers"]),
          "只支持未锁定的双层信号板")
    check(all(type(c["locked"]) is bool and c["layer"] == 1 for c in board["components"]), "元件不在顶层或锁状态未知")
    for key in ("vias", "arcs", "polylines", "standalone", "fills", "pours", "poured", "keepouts"):
        check(not board[key], "暂不能核对板上图元 " + key)
    check(len(board["frames"]) == 1 and board["frames"][0]["layer"] == 11, "需要唯一板框")
    frame = rectangle(board["frames"][0]["source"])
    check(frame and all(map(number, frame)), "板框须为闭合正交矩形")
    check(type(nets) is dict and nets and len(nets) == len(board["nets"]) <= 32
          and set(nets) == set(board["nets"]), "原理图网名与板上不符或超过 32 网")
    check(0 < board["padCount"] <= 96 and len(board["lines"]) <= 256, "局部布线最多 96 焊盘、256 条原线")
    coords = pins(board)
    check(len(coords) == board["padCount"] and len({c["ref"] for c in board["components"]}) == len(board["components"]),
          "存在重复位号、焊盘或焊盘数量不符")
    for net, required in nets.items():
        check(type(net) is str and net.strip() and len(net) <= 64 and net.isprintable()
              and type(required) is list and required
              and sorted(required) == sorted(k for k, p in coords.items() if p["net"] == net),
              f"网络 {net} 的焊盘与原理图不符")
    for name, p in coords.items():
        check(type(p["locked"]) is bool and p["net"] in nets and all(map(number, xy(p))) and all(number(x) and x > 0 for x in p["shape"][1:3])
              and ((p["layer"] == 1 and not p["drill"]) or
                   (p["layer"] == 12 and p["drill"] and p["plated"] is True)), "焊盘、网络或层不支持 " + name)
    rule, gap = matrix(board)
    for s in board["lines"]:
        check(s["layer"] == 1 and s["net"] in nets and type(s["locked"]) is bool
              and number(s["width"]) and rule["minimum"] <= s["width"] <= rule["maximum"]
              and all(len(p) == 2 and all(map(number, p)) for p in [s["start"], s["end"]])
              and dist(s["start"], s["end"]) > EPS, "原线层、网络、坐标或宽度不符 " + str(s["id"]))
    objs, unknown = shapes(board)
    check(not unknown, "存在未识别铜图元 " + str(unknown[:3]))
    check(all(o.key and all(map(number, o.box)) and o.box[0] < o.box[2] and o.box[1] < o.box[3] for o in objs),
          "铜图元的标识、尺寸或位置无效")
    state = connectivity(board, nets)
    check(not state["shorts"], "原板已有短路 " + str(state["shorts"][:2]))
    conflicts = spacing(board)
    check(not conflicts, "原板间距不足 " + str(conflicts[:2]))
    fixed = []
    holes = []
    for obj in objs:
        kind = "Track" if not obj.pin else ("TH Pad" if obj.hole else "SMD Pad")
        check(edge_gap(frame, obj) + EPS >= gap(kind, "Board Outline"), "距板边不足 " + (obj.pin or obj.key))
        fixed.append((obj, gap(kind, "Track")))
        if obj.hole:
            center = tuple(xy(coords[obj.pin]))
            hole = Copper("孔 " + obj.pin, obj.net, TOP, center, center, obj.hole)
            check(edge_gap(frame, hole) + EPS >= gap("Hole", "Board Outline"), "孔距板边不足 " + obj.pin)
            holes.append(hole)
            for copper in objs:
                if obj.net != copper.net:
                    other = "Track" if not copper.pin else ("TH Pad" if copper.hole else "SMD Pad")
                    check(hole.gap(copper) + EPS >= gap("Hole", other), "孔与邻铜间距不足 " + obj.pin)
            fixed.append((hole, gap("Hole", "Track")))
    for a, b in combinations(holes, 2):
        # 工程表没有孔对孔列。原孔必须不交叠，其他孔约束仍以原生 DRC 为准。
        check(a.gap(b) > EPS, "原孔交叠 " + a.key + " / " + b.key)
    check(type(obstacles) in (tuple, list) and len(obstacles) <= 16, "最多接受 16 个禁行矩形")
    for i, box in enumerate(obstacles, 1):
        check(type(box) in (tuple, list) and len(box) == 4 and all(map(number, box))
              and frame[0] < box[0] < box[2] < frame[2] and frame[1] < box[1] < box[3] < frame[3],
              f"禁行矩形 {i} 需要板内左下、右上坐标，单位 mil")
        fixed.append((Copper(f"禁行矩形 {i} {list(box)}", "", TOP, tuple(box[:2]), tuple(box[2:]), rect=True),
                      gap("Track", "Track")))
    pending = sorted(net for net, row in state["nets"].items() if not row["connected"])
    check(len(pending) <= 12, "本次最多补 12 个网络")
    check(not any(s["locked"] and s["net"] in pending for s in board["lines"]), "待补网络含锁定线段")
    task = Task(frame, (), tuple(fixed), rule["width"], gap("Track", "Track"), gap("Track", "Board Outline"))
    return task, objs, pending


def groups(net, objects, coords):
    """同网按铜接触分组。存在未接线头时必须从该线头继续，不能从较早的焊盘另走一条。"""
    items = [o for o in objects if o.net == net]
    root = {o.key: o.key for o in items}

    def find(k):
        while root[k] != k:
            k = root[k]
        return k

    for a, b in combinations(items, 2):
        if a.contact(b):
            root[find(b.key)] = find(a.key)
    parts = {}
    for obj in items:
        parts.setdefault(find(obj.key), []).append(obj)
    groups = []
    for part in parts.values():
        pads = [tuple(xy(coords[o.pin])) for o in part if o.pin]
        check(pads, f"{net} 含与任何焊盘均不相连的孤立铜线 {part[0].key}")
        ends = []
        for s in part:
            if not s.pin:
                for p in (s.a, s.b):
                    tip = Copper("", net, TOP, p, p)
                    if not any(o != s and o.gap(tip) <= EPS for o in part):
                        ends.append(p)
        check(len(ends) <= 1 and not (ends and len(parts) == 1), f"{net} 含无法安全消除的悬空线头 {ends}")
        groups.append((bool(ends), sorted(ends or pads)))
    return sorted(groups, key=lambda item: (not item[0], item[1]))
