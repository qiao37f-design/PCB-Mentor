"""受限双层板的正交可见图。整板模板无解后才会加载，硬约束由调用端再次核验。"""
from dataclasses import replace
from heapq import heappop, heappush
from math import ceil, dist, floor

from src.eda.client import check
from src.geometry.contact import Copper, EPS
from src.routing.local_geometry import TOP, number
from src.routing.search import features

NODE_LIMIT = 384
EDGE_LIMIT = 4096
AXIS_LIMIT = 22


def _axis(task, a, b, i):
    # 坐标向远离铜边的方向量化，避免四舍五入挤占所需间距。起终点保留原读数。
    margin = task.edge + task.width/2
    lo, hi = task.frame[i]+margin, task.frame[i+2]-margin
    coords = {a[i], b[i]}
    for copper, need in task.fixed:
        offset = task.width/2 + need + .5
        left = floor((copper.box[i]-offset)*100)/100
        right = ceil((copper.box[i+2]+offset)*100)/100
        coords.update(v for v in (left, right) if lo <= v <= hi)
    lower, upper = sorted((a[i], b[i]))
    order = sorted(coords, key=lambda x: (x not in (a[i], b[i]), max(0, lower-x, x-upper),
                                          min(abs(x-lower), abs(x-upper)), x))
    return sorted(order[:AXIS_LIMIT])


def _rank(task, net, point, end, summary):
    # 预测剩余折线的拥挤程度，只在同一 A* 下界内改变顺序，不能改变代价或删边。
    from src.learning.route_advisor import score
    x, y = point
    u, v = end
    if x == u or y == v:
        return 0.
    ranks = []
    for elbow in ((x, v), (u, y)):
        value = score(features(task, net, (point, elbow, end), abs(x-u)+abs(y-v)))
        check(number(value), "迷宫辅助排序给出非有限分值")
        summary["ranked"] += 1
        summary["maze_ranked"] += 1
        ranks.append(value)
    return min(ranks)


def _search(task, net, start, end, axes, issue, assisted, summary, blocked):
    queue = []
    best = {}
    scores = {}
    tested = {}
    begin_nodes, begin_edges = summary["maze_nodes"], summary["maze_edges"]

    def push(path, last, cost):
        x, y = p = path[-1]
        state = p, last
        label = (round(cost, 7), len(path))
        if state in best and best[state] <= label:
            return
        best[state] = label
        h = abs(x-end[0])+abs(y-end[1])
        heappush(queue, (round(cost+h, 7), False, 0., len(path), h, path, last, cost))

    push((start,), -1, 0.)
    while queue:
        bound, scored, _, _, h, path, last, cost = heappop(queue)
        p = path[-1]
        if best[p, last] != (round(cost, 7), len(path)):
            continue
        if assisted and not scored and queue and queue[0][0] == bound:
            # 不给将来可能永远不会展开的远端节点打分。同一坐标不同入射方向共享预测。
            if p not in scores:
                scores[p] = _rank(task, net, p, end, summary)
            heappush(queue, (bound, True, scores[p], len(path), h, path, last, cost))
            continue
        if summary["maze_nodes"]-begin_nodes >= NODE_LIMIT:
            blocked.append(f"{net} 在 {p} 达到单轮 {NODE_LIMIT} 节点上限")
            return None
        summary["maze_nodes"] += 1
        if p == end:
            if issue(task, net, path) is None:
                return path
            continue
        # 相邻共线段由一条可见边替代。按入射轴区分状态，允许在同一坐标改换转向。
        for i in (0, 1):
            if i == last:
                continue
            for value in axes[i]:
                if value == p[i]:
                    continue
                q = (value, p[1]) if i == 0 else (p[0], value)
                if q in path or (q != end and len(path) > 1 and dist(p, q) <= task.width+EPS):
                    continue
                new_cost = cost+dist(p, q)
                prior = best.get((q, i))
                if prior is not None and prior <= (round(new_cost, 7), len(path)+1):
                    continue
                edge = min(p, q), max(p, q)
                if edge not in tested:
                    if summary["maze_edges"]-begin_edges >= EDGE_LIMIT:
                        blocked.append(f"{net} 在 {p} 达到单轮 {EDGE_LIMIT} 条边上限")
                        return None
                    summary["maze_edges"] += 1
                    tested[edge] = issue(task, net, (p, q), terminals=(start, end))
                if tested[edge] is None:
                    push((*path, q), i, new_cost)
    blocked.append(f"{net} 从 {start} 到 {end} 的受限可见图未找到路径")
    return None


def _lane_checks(task, issue):
    # 横、竖可见边有一个固定坐标。只复用该轴上可能靠近的对象，不缓存边的检查结果。
    # 同一端点对的规则复试仍逐边重算净距；完整路径复查始终使用全部对象。
    boxes = []
    endpoints = None
    radius = task.width/2
    lanes = {}

    def inspect(active, net, path, *, terminals=None):
        nonlocal endpoints
        if not terminals or active is not task or len(path) != 2:
            return issue(active, net, path, terminals=terminals)
        p, q = path
        i = 0 if p[0] == q[0] else 1
        if p[i] != q[i]:
            return issue(active, net, path, terminals=terminals)
        # 同一对端点搜索期间，原检查允许接触的同网端点焊盘与图边位置无关。
        # 换网或换端点时重新取原始几何，完整路径仍交全部对象核对。
        if endpoints != (net, terminals):
            tips = tuple(Copper("", net, TOP, tuple(v), tuple(v)) for v in terminals)
            lanes.clear()
            boxes.clear()
            for obj, gap in task.fixed:
                if obj.net == net and (obj.pin or obj.hole) and any(obj.gap(t) <= EPS for t in tips):
                    continue
                boxes.append((obj.box, obj, gap))
            endpoints = net, tuple(t.a for t in tips)
        key = i, p[i]
        if key not in lanes:
            lo, hi = p[i]-radius, p[i]+radius
            # 单轴间隔是原包围框欧氏距离的下界。保留原对象顺序与浮点边界。
            fixed = tuple((obj, gap) for box, obj, gap in boxes
                          if max(box[i]-hi, lo-box[i+2], 0) <= gap+EPS)
            lanes[key] = replace(task, fixed=fixed)
        return issue(lanes[key], net, path, terminals=terminals)

    return inspect


def maze(task, net, a, b, issue, summary, blocked):
    axes = [_axis(task, a, b, i) for i in (0, 1)]
    issue = _lane_checks(task, issue)
    # 预留相同的独立规则搜索预算，模型排序失败不能占用规则路径的额度。
    for assisted in ((True, False) if summary["assist"] else (False,)):
        summary["maze_runs"] += 1
        path = _search(task, net, a, b, axes, issue, assisted, summary, blocked)
        if path is not None:
            return path
    return None
