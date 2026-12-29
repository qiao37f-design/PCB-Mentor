"""局部自动布线。仅精确几何检查可接受路径，排序器只能改变尝试次序。"""
from collections import Counter
from dataclasses import replace
from itertools import combinations, pairwise, product
import json
from math import dist, fsum

from src.eda.client import Refusal, check
from src.geometry.contact import Copper, EPS, box_pair, segments
from src.pcb.actions import MIL, line, pins, policy, validate
from src.routing.clearance import validate_copper
from src.routing.local_geometry import TOP, edge_gap, geometry, groups, number
from src.routing.search import features, templates

BUDGET = 1024


def _length(path):
    return fsum(dist(a, b) for a, b in pairwise(path))


def _ordered(task, net, a, b, summary):
    # 同长时先试最少折点。第一条受阻后才计算其余候选的模型特征。
    # 直连为最短且折点最少，先惰性提交它。受阻时再构造原先完整的有序候选集。
    direct = a[0] == b[0] or a[1] == b[1] or abs(a[0]-b[0]) == abs(a[1]-b[1])
    if direct and a != b:
        yield a,b
    choices = set()
    for raw in templates(a, b, task):
        path = [a]
        for p in raw[1:]:
            q = tuple(round(v, 2) for v in p) if p != b else b
            if q != path[-1]:
                path.append(q)
        if path[-1] == b and len(path) > 1:
            choices.add(tuple(path))
    ordered = sorted(choices, key=lambda p: (round(_length(p), 7), len(p), p))
    if not ordered:
        return
    if not direct:
        yield ordered[0]
    rest = ordered[1:]
    if not summary["assist"]:
        yield from rest
        return

    def rank(path):
        from src.learning.route_advisor import score
        result = score(features(task, net, path, _length(path)))
        check(number(result), "本机辅助排序给出非有限分值")
        summary["ranked"] += 1
        return result

    # 只对当前最短剩余路径长 5% 以内的同档候选排序，避免为少做检查绕很远。
    from src.learning.route_advisor import bands
    next_index = 1
    for lo, hi in bands([_length(path) for path in ordered]):
        check(lo == next_index and lo < hi <= len(ordered), "模型排序范围不完整")
        band = ordered[lo:hi]
        if len(band) > 1:
            band.sort(key=rank)
        yield from band
        next_index = hi
    check(next_index == len(ordered), "模型漏排候选")


def _dot(a, b, c):
    return sum((v-u)*(w-v) for u, v, w in zip(a, b, c))


def _issue(task, net, path, *, terminals=None):
    # 仅同网连接点允许相交。铜圆头也不能在中段搭回原线或其它新段。
    links = list(pairwise(path))
    for i, (a, b) in enumerate(links):
        dx, dy = abs(a[0]-b[0]), abs(a[1]-b[1])
        if not max(dx, dy) or (dx and dy and abs(dx-dy) > EPS):
            return f"非水平、垂直或 45° 线段 {a} 至 {b}"
        if i and _dot(links[i-1][0], a, b) < -EPS:
            return f"回折 {a}"
        if any(segments(a, b, c, d) <= task.width + EPS for c, d in links[:max(i-1, 0)]):
            return f"非相邻线段相交 {a} 至 {b}"
        seg = Copper("", net, TOP, a, b, task.width/2)
        if edge_gap(task.frame, seg) + EPS < task.edge:
            return f"距板边不足 {task.edge:.4f} mil，{a} 至 {b}"
        for old, gap in task.fixed:
            if box_pair(seg.box, old.box) > gap + EPS:
                continue
            actual = seg.gap(old)
            if old.net != net:
                if actual + EPS < gap:
                    return (f"{a} 至 {b} 与 {old.net} {old.pin or old.key} 净距 {actual:.4f} mil，"
                            f"要求 {gap:.4f} mil")
                continue
            if actual > EPS:
                continue
            if old.pin or old.hole:
                # 端点所在焊盘可以覆盖相邻短折线，禁止在途中借第三个焊盘搭接。
                if any(old.gap(Copper("", net, TOP, p, p)) <= EPS for p in (terminals or (path[0], path[-1]))):
                    continue
            else:
                if ((i == 0 and a in (old.a, old.b) and _dot(old.b if a == old.a else old.a, a, b) >= -EPS)
                    or (i == len(links)-1 and b in (old.a, old.b)
                        and _dot(a, b, old.b if b == old.a else old.a) >= -EPS)):
                    continue
            return f"同网中途搭接或回折 {old.pin or old.key}，{a} 至 {b}"
    return None


def _solve(board, task, objects, pending, summary):
    coords = pins(board)
    for net in sorted(board["nets"]):
        groups(net, objects, coords)
    blocked = []

    stalled = []
    maze_blocked = []
    maze_mode = False

    def choices(active, net, a, b, only):
        if not only:
            yield from _ordered(active, net, a, b, summary)
        if maze_mode and summary["maze_pairs"] < 4:
            from src.routing.local_maze import maze
            summary["maze_pairs"] += 1
            route = maze(active, net, a, b, _issue, summary, maze_blocked)
            if route:
                yield route

    def visit(index, active, copper, ops, only=False):
        if index == len(pending):
            return ops
        net = pending[index]
        parts = groups(net, copper, coords)
        if len(parts) == 1:
            return visit(index+1, active, copper, ops)
        options = []
        for (loose, left), (other, right) in combinations(parts, 2):
            for a, b in product(left, right):
                options.append((not loose, not other, dist(a, b), a, b))
        # 每次只合并两个连通分量。回溯时不改原板；若存在悬空端优先从它接续。
        accepted = False
        for _, _, _, a, b in sorted(options):
            for path in choices(active, net, a, b, only):
                if summary["expanded"] >= BUDGET:
                    raise Refusal(f"{net} 搜索达到 {BUDGET} 次上限，尚未找到可行组合。"+ "；".join(blocked))
                summary["expanded"] += 1
                issue = _issue(active, net, path)
                if issue:
                    if len(blocked) < 3:
                        blocked.append(f"{net} {issue}")
                    continue
                additions = [line(net, p, q, task.width) for p, q in pairwise(path)]
                if len(ops)+len(additions) > 350:
                    continue
                tracks = [Copper(f"预演{len(ops)+i}", net, TOP, p, q, task.width/2)
                          for i, (p, q) in enumerate(pairwise(path))]
                fixed = active.fixed + tuple((obj, task.gap) for obj in tracks)
                accepted = True
                found = visit(index, replace(active, fixed=fixed), copper+tracks, ops+additions)
                if found:
                    return found
        if not maze_mode and not accepted and len(stalled) < 4:
            stalled.append((index, active, copper, ops))
        return None

    result = visit(0, task, objects, [])
    # 保留原整板搜索的每次成功选择。仅在所有旧路径失败后重试首批真正受阻的分支。
    if not result and stalled:
        from src.routing.local_maze import EDGE_LIMIT, NODE_LIMIT
        maze_mode = True
        summary.update(maze_nodes=0, maze_edges=0, maze_pairs=0, maze_runs=0, maze_ranked=0,
                       maze_node_limit=NODE_LIMIT, maze_edge_limit=EDGE_LIMIT)
        for state in stalled:
            result = visit(*state, only=True)
            if result:
                break
    check(result, f"已尝试 {summary['expanded']} 条候选，未找到合规组合。"+ "；".join(blocked+maze_blocked[-2:]))
    return result


def _current_routes(board, task, objects, pending, summary, obstacles):
    from .channel_pass import attempt, difficult, separator
    coords = pins(board)
    reason = separator(task, objects, pending)
    check(not reason, reason)
    if not summary["assist"] or not difficult(task, objects, pending, coords, obstacles):
        return _solve(board, task, objects, pending, summary)

    # 走线提案只在内存里存在。任一网络受阻都丢弃整个暂存方案，规则预算从零开始。
    for net in sorted(board["nets"]):
        groups(net, objects, coords)
    ops = attempt(task, objects, pending, coords, summary, _ordered, _issue)
    trial = summary["channel"]
    trial["fallback"] = ops is None
    if ops is None:
        original = dict(assist=False, expanded=0, ranked=0, budget=BUDGET)
        ops = _solve(board, task, objects, pending, original)
        summary.update(original)
        summary["assist"] = True
        trial["chosen"] = trial["removed_bends"] = 0
        trial["saved_mm"] = 0.
    else:
        summary["expanded"] = trial["checks"]
    summary["ranked"] = trial["ranked"]
    return ops


def _proposal(board, nets, assist, obstacles, *, archive=False):
    check(type(assist) is bool, "辅助排序开关须为布尔值")
    task, objects, pending = geometry(board, nets, obstacles)
    check(pending, "没有需要补线的网络")
    summary = dict(assist=assist, expanded=0, ranked=0, budget=BUDGET, method="规则优先")
    ops = (_solve(board, task, objects, pending, summary) if archive else
           _current_routes(board, task, objects, pending, summary, obstacles))
    validate(board, ops, policy(board, nets=pending, kinds=["line"]))
    simulated = dict(board, lines=board["lines"]+[dict(op, id=f"预演{i}", locked=False) for i, op in enumerate(ops)])
    validate_copper(simulated, dict(nets=nets))
    if summary["ranked"]:
        summary["method"] = "规则优先，本机模型辅助排序"
    channel = summary.get("channel")
    if channel and channel["fallback"]:
        summary["method"] = "通道未能整板通过，改用规则搜索"
    elif channel and channel["chosen"]:
        summary["method"] = "规则首选受阻，本机模型推荐通道"
    if summary.get("maze_nodes"):
        summary["method"] += "，有界 A* 寻路"
    summary.update(tracks=len(ops), added_mm=round(MIL*fsum(dist(s["start"], s["end"]) for s in ops), 6))
    return dict(ops=ops, nets=pending, summary=summary, obstacles=[list(b) for b in obstacles])


def plan(board, nets, *, assist=False, obstacles=()):
    """输入完整原理图网络表和 PCB 读数。仅返回通过整板预检的新增线段。"""
    try:
        return _proposal(board, nets, assist, obstacles)
    except (KeyError, ValueError, IndexError, TypeError, ArithmeticError, AttributeError, ImportError, OSError) as exc:
        raise Refusal(f"布线数据或本机排序器不完整，停止规划。{exc}") from exc


def replay_v6(board, nets, *, assist=False, obstacles=()):
    """仅复算签入的旧证据，不接受桌面请求和实际工程的执行授权。"""
    return _proposal(board, nets, assist, obstacles, archive=True)


def _key(s):
    return s["net"], s["layer"], s["width"], tuple(sorted((tuple(s["start"]), tuple(s["end"]))))


def _verify(before, after, nets, proposal, obstacles, *, archive=False):
    # 不能信任经外部保存或传回的提案。重新检查每条路径、禁行矩形与排序结果。
    replay = (replay_v6 if archive else plan)(before, nets, assist=proposal["summary"]["assist"], obstacles=obstacles)
    def canonical(data):
        return json.dumps(data, sort_keys=True, allow_nan=False)
    check(canonical(replay) == canonical(proposal), "布线提案与原板重算结果不一致")
    for name in ("unit", "count", "padCount", "rule", "frames", "layers", "physical", "components",
                 "silk", "standalone", "arcs", "vias", "polylines", "keepouts", "fills", "pours", "poured"):
        check(before[name] == after[name], "原板数据发生变化 " + name)
    check(sorted(before["nets"]) == sorted(after["nets"]), "原板网络发生变化")
    old = {s["id"]: s for s in before["lines"]}
    by_id = {s["id"]: s for s in after["lines"]}
    check(len(by_id) == len(after["lines"]) and all(by_id.get(k) == s for k, s in old.items()),
          "原有走线被修改、删除或身份重复")
    added = [v for k, v in by_id.items() if k not in old]
    check(all(s["locked"] is False and s["id"] and type(s["layer"]) is int and number(s["width"])
              and all(map(number, s["start"]+s["end"])) for s in added)
          and Counter(map(_key, added)) == Counter(map(_key, replay["ops"])),
          "实际新增线段的重数、端点、层、线宽、锁或网络与提案不一致")
    drc = after["drc"]
    check(drc["pass"] is True and drc["issues"] == [] and drc["groups"] == [], "成板原生 DRC 未通过")
    return validate_copper(after, dict(nets=nets))


def validate_result(before, after, nets, proposal, *, obstacles=()):
    """重演承诺，逐项对照实际铜线，再独立核对全板间距、连接和原生检查。"""
    try:
        return _verify(before, after, nets, proposal, obstacles)
    except (KeyError, ValueError, IndexError, TypeError, ArithmeticError, AttributeError) as exc:
        raise Refusal(f"成板核查数据不完整。{exc}") from exc
