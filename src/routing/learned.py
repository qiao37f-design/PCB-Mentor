"""Case04 放置后的顶层走线。所有输入均为本机读数，本模块不连接编辑器。"""
from collections import Counter
import json
from itertools import pairwise
from math import dist, isfinite

from src.eda.client import Refusal, check
from src.geometry.contact import Copper, rectangle, segments, shapes
from src.learning.route_rank import FEATURES, VERSION, scorer
from src.pcb.actions import MIL, line, pins, policy, rules, validate, xy
from src.routing.acquisition import preview
from src.routing.clearance import validate_copper
from src.routing.search import Path, Task, candidates, choose, legal, methods, solve

NETS = {"VPLUS": ["J1.1", "R1.1"], "LED_A": ["R1.2", "D1.1"], "GND": ["D1.2", "J1.2"]}
BUDGET = 128


def _number(x):
    return type(x) in (int, float) and isfinite(x)


def geometry(board, spec, obstacles):
    # 限制适用域。已有铜和不认识的禁布数据不能由本次搜索覆盖。
    check(board["unit"] == "mil" and board["count"] == 2 and spec["nets"] == NETS
          and len(board["nets"]) == 3 and set(board["nets"]) == set(NETS)
          and len(board["components"]) == 3 and len(board["frames"]) == 1
          and set(v["id"] for v in board["layers"]) == {1, 2}
          and not any(board[k] for k in ("lines", "arcs", "vias", "standalone", "polylines",
                                         "keepouts", "fills", "pours", "poured")), "仅支持放置后未布线的双层指示灯样板")
    frame = rectangle(board["frames"][0]["source"])
    check(frame == (0, -560, 600, 0) == tuple(spec["frame"]) and board["frames"][0]["layer"] == 11,
          "指示板板框不符")
    coords = pins(board)
    parts = {c["ref"]: c for c in board["components"]}
    check(set(parts) == {"J1", "R1", "D1"} and parts["J1"]["locked"] is True
          and xy(parts["J1"]) == [300, -135] and parts["J1"]["rot"] == 0
          and all(c["layer"] == 1 for c in parts.values()), "J1 位置、锁定或元件层不符")
    check(set(coords) == {k for pair in NETS.values() for k in pair}
          and all(coords[k]["net"] == n for n, pair in NETS.items() for k in pair)
          and coords["D1.1"]["x"] < coords["D1.2"]["x"], "焊盘身份或极性不符")
    objs, unknown = shapes(board)
    check(not unknown and len(objs) == 6 and all(1 in obj.layers and all(map(_number, obj.box))
          and obj.box[0] < obj.box[2] and obj.box[1] < obj.box[3] for obj in objs), "焊盘或层几何不明")
    rule = rules(board)
    tables = [t for t in board["rule"]["spacing"].values() if t.get("isSetDefault")]
    check(len(tables) == 1 and tables[0]["row"][:3] == ["Track", "SMD Pad", "TH Pad"], "规则矩阵不明")
    table = tables[0]
    names = table["row"]
    check(len(names) == len(set(names)), "间距对象重名")
    matrix = table["tables"]["1"]["content"]

    def clearance(a, b):
        i, j = sorted((names.index(a), names.index(b)))
        value = matrix[j][i]
        check(_number(value) and value >= 0, "无效间距 " + a + " / " + b)
        return value / MIL

    edge = clearance("Track", "Board Outline")
    # 已放置不代表既有焊盘距板边合格。按实际旋转后的铜外缘检查，孔单独取板边规则。
    for obj in objs:
        x, y, u, v = obj.box
        gap_to_frame = min(x-frame[0], y-frame[1], frame[2]-u, frame[3]-v)
        kind = "TH Pad" if obj.hole else "SMD Pad"
        check(gap_to_frame + 1e-8 >= clearance(kind, "Board Outline"), "焊盘距板边不足 " + obj.pin)
        if obj.hole:
            cx, cy = xy(coords[obj.pin])
            hole_edge = min(cx-frame[0], cy-frame[1], frame[2]-cx, frame[3]-cy) - obj.hole
            check(hole_edge + 1e-8 >= clearance("Hole", "Board Outline"), "孔距板边不足 " + obj.pin)
    for i in range(3):
        for j in range(i + 1):
            clearance(names[i], names[j])
    width, gap = rule["width"], rule["clearance"]
    check(all(_number(v) and v > 0 for v in (width, gap, rule["pad_clearance"], edge))
          and rule["minimum"] <= width <= rule["maximum"], "线宽、板边或间距规则无效")
    fixed = [(obj, rule["pad_clearance"]) for obj in objs]
    check(isinstance(obstacles, (tuple, list)) and len(obstacles) <= 16, "最多接受 16 个矩形禁行区")
    for i, box in enumerate(obstacles):
        check(isinstance(box, (tuple, list)) and len(box) == 4 and all(map(_number, box))
              and frame[0] < box[0] < box[2] < frame[2] and frame[1] < box[1] < box[3] < frame[3],
              "禁行矩形必须位于板内，坐标按左下和右上排列")
        fixed.append((Copper("block"+str(i), "", frozenset([1]), tuple(box[:2]), tuple(box[2:]), rect=True), gap))
    pairs = tuple((n, tuple(xy(coords[a])), tuple(xy(coords[b]))) for n, (a, b) in NETS.items())
    return Task(frame, pairs, tuple(fixed), width, gap, edge)


def _key(op):
    return op["net"], op["layer"], op["width"], tuple(op["start"]), tuple(op["end"])


def _simple(points, width):
    # 中心点不重复仍可能在一段的中间搭回旧线。圆头走线的两侧边缘相触也会形成捷径。
    links = list(pairwise(points))
    for (a, b), (_, c) in pairwise(links):
        check(sum((v-u)*(w-v) for u, v, w in zip(a, b, c)) >= -1e-7, "相邻线段回折")
    for i, (a, b) in enumerate(links):
        for c, d in links[i+2:]:
            check(segments(a, b, c, d) > width + 1e-8, "非相邻同网走线相接")


def _audit(board, spec, ops, task):
    # 重建所有链，禁止跳段、孤铜、多余环路。不得仅凭模型分数或网名认定连通。
    check(isinstance(ops, list) and 3 <= len(ops) <= 15, "走线指令数量不符")
    check(all(set(op) == {"kind", "net", "width", "layer", "start", "end"}
              and op["kind"] == "line" and op["layer"] == 1 and op["width"] == task.width
              and all(map(_number, [*op["start"], *op["end"]])) for op in ops), "存在越权或异常指令")
    validate(board, ops, policy(board, nets=NETS, kinds=["line"], init=True))
    for net, a, b in task.pairs:
        lines = [s for s in ops if s["net"] == net]
        check(lines and tuple(lines[0]["start"]) == a and tuple(lines[-1]["end"]) == b
              and all(s["end"] == t["start"] for s, t in pairwise(lines)), "端点或走线次序不符 " + net)
        points = (a, *(tuple(s["end"]) for s in lines))
        check(len(set(points)) == len(points) and legal(task, Path(net, points, 0, ())),
              "中心线方向、板边或间距不足 " + net)
        _simple(points, task.width)
    validate_copper(preview(board, ops), spec)
    return round(sum(dist(s["start"], s["end"]) for s in ops) * MIL, 6)


def _plan(board, spec, obstacles):
    task = geometry(board, spec, obstacles)
    rows = candidates(task)
    score = scorer()
    answers, costs, paths = {}, {}, {}
    count = 0
    for key, estimate in methods(score).items():
        route, trials = solve(task, rows, estimate, BUDGET)
        count += trials
        if route:
            ops = [line(p.net, a, b, task.width) for p in route for a, b in pairwise(p.points)]
            mm = _audit(board, spec, ops, task)
            paths[key] = ops
            costs[key] = dict(examined=trials, length_mm=mm, bends=len(ops)-len(route))
        else:
            costs[key] = dict(examined=trials, length_mm=None, bends=None)
        answers[key] = route
    selected = choose(answers)
    check(selected, "在本轮候选和预算内未找到完整布线，保留原版")
    ops, chosen, mm = paths[selected], answers[selected], costs[selected]["length_mm"]
    detail = {p.net: dict(points=list(map(list, p.points)), length_mm=round(p.length*MIL, 6),
                          bends=p.bends, score=score(p), features=dict(zip(FEATURES, p.features))) for p in chosen}
    return dict(ops=ops, summary=dict(length_mm=mm, tracks=len(ops), bends=len(ops)-len(chosen),
                model=VERSION, candidates={r[0].net: len(r) for r in rows}, examined=count, budget=BUDGET*3,
                strategies=costs, selected=selected,
                reason="各策略首条合规整板按总长、折点数择优；平局依次优先最短、固定、学习。",
                nets=detail, scope="双层指示灯教学板，仅搜索顶层直线。矩形只限制本次走线，原生检查须另验。"))


def plan(board, spec, *, obstacles=()):
    try:
        return _plan(board, spec, obstacles)
    except (TypeError, ValueError, KeyError, IndexError, AttributeError, OSError, ArithmeticError) as exc:
        raise Refusal("读数、规则或模型资料不完整，无法规划") from exc


def validate_reopened(board, spec, planned_ops, *, obstacles=()):
    """严格比较已有图元和事前承诺，原生 DRC、制造输出和备份由调用者核验。"""
    try:
        empty = dict(board, lines=[])
        task = geometry(empty, spec, obstacles)
        length = _audit(empty, spec, planned_ops, task)
        check(len(board["lines"]) == len(planned_ops)
              and all(s["locked"] is False for s in board["lines"])
              and Counter(map(_key, board["lines"])) == Counter(map(_key, planned_ops)),
              "实际布线与事前承诺不一致，保留原版")
        validate_copper(board, spec)
        return length
    except (TypeError, ValueError, KeyError, IndexError, AttributeError, ArithmeticError) as exc:
        raise Refusal("实际布线、规则或事前承诺记录不完整") from exc


def validate_proposal(board, spec, proposal, *, obstacles=()):
    """基于相同放置读数独立重跑，防止只篡改选中策略、候选统计或解释数据。"""
    def canonical(value):
        return json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))

    try:
        expected = _plan(board, spec, obstacles)
        check(canonical(expected) == canonical(proposal), "路由提案或摘要与独立复算不同，禁止使用")
        return expected["summary"]["length_mm"]
    except (TypeError, ValueError, KeyError, IndexError, AttributeError, OSError, ArithmeticError, RecursionError) as exc:
        raise Refusal("路由提案或复算输入异常，禁止使用") from exc
