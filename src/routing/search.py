"""两端网络的有限几何搜索。估价、实际碰撞检查与整板回溯分开。"""
from dataclasses import dataclass
from itertools import pairwise
from math import dist

from src.eda.client import check
from src.geometry.contact import Copper, box_pair, segments


@dataclass(frozen=True)
class Task:
    frame: tuple
    pairs: tuple  # (网名, 起点, 终点)，坐标和距离统一用 mil
    fixed: tuple  # (异网焊盘或禁行矩形, 要求边距)
    width: float
    gap: float
    edge: float


@dataclass(frozen=True)
class Path:
    net: str
    points: tuple
    length: float
    features: tuple

    @property
    def bends(self):
        return len(self.points) - 2


def templates(a, b, task):
    """直走或分摊斜段，也在障碍物两边试探带切角的通道。"""
    def interpolate(i, t):
        return a[i] + (b[i] - a[i]) * t

    dx, dy = b[0] - a[0], b[1] - a[1]
    if not dx or not dy or abs(dx) == abs(dy):
        yield a, b
    else:
        major = int(abs(dy) > abs(dx))
        spare = abs(abs(dx) - abs(dy))
        step = spare if a[major] < b[major] else -spare
        for t in (.5, .25, .75, 0, 1):
            u, v = list(a), list(b)
            u[major] += step * t
            v[major] -= step * (1 - t)
            yield a, tuple(u), tuple(v), b
    for i in (0, 1):
        j = 1 - i
        if a[j] == b[j]:
            continue
        lanes = {interpolate(i, t) for t in (.25, .5, .75)}
        for obj, gap in task.fixed:
            border = gap + task.width
            lanes.update((obj.box[i] - border, obj.box[i + 2] + border))
        for lane in sorted(lanes):
            size = min(abs(a[i] - lane), abs(b[i] - lane), abs(a[j] - b[j]) / 2, task.width * 2)
            if size < task.width:
                continue
            def shoulder(q, sign):
                p, r = list(q), list(q)
                p[i] = lane + (size if q[i] > lane else -size)
                r[i] = lane
                r[j] += size * sign
                return tuple(p), tuple(r)
            sign = 1 if a[j] < b[j] else -1
            yield a, *shoulder(a, sign), *reversed(shoulder(b, -sign)), b


def features(task, net, points, length):
    # 只看廉价的包围框与采样位置。模型不读取精确间距、合法标签或网络名称。
    broad = hit = near = 0
    for obj, gap in task.fixed:
        if obj.net == net:
            continue
        extra = gap + task.width / 2
        x, y, u, v = obj.box
        for a, b in pairwise(points):
            if box_pair((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])),
                        (x, y, u, v)) > extra + task.width:
                continue
            broad += 1
            for t in (.125, .375, .625, .875):
                px, py = (a[i] + (b[i] - a[i]) * t for i in (0, 1))
                delta = max(x - px, px - u, y - py, py - v)
                hit += int(delta < extra)
                near += int(delta < extra + task.width)
    return (length / dist(points[0], points[-1]) - 1, (len(points) - 2) / 4, broad, hit, near)


def candidates(task):
    check(1 <= len(task.pairs) <= 3 and len(task.fixed) <= 22, "超出有限搜索范围")
    result = []
    for net, a, b in task.pairs:
        check(dist(a, b) > 0, "焊盘中心重合")
        unique = {}
        for path in templates(a, b, task):
            # 仅将新增折点量化。编辑器读回的端点不能用预测值代替。
            nodes = [a]
            for point in (*[tuple(round(x, 4) for x in p) for p in path[1:-1]], b):
                if point != nodes[-1]:
                    nodes.append(point)
            pts = tuple(nodes)
            if pts not in unique:
                length = sum(dist(u, v) for u, v in pairwise(pts))
                unique[pts] = Path(net, pts, length, features(task, net, pts, length))
        result.append(tuple(unique.values()))
    return tuple(result)


def legal(task, path):
    """几何硬条件与排序权重无关；板框取线宽半径后的内缩范围。"""
    x, y, u, v = task.frame
    for a, b in path.points:
        if min(a - x, b - y, u - a, v - b) < task.edge + task.width / 2:
            return False
    for a, b in pairwise(path.points):
        dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
        if (not dx and not dy) or (dx and dy and abs(dx - dy) > 1e-7):
            return False
        segment = Copper("", path.net, frozenset([1]), a, b, task.width / 2)
        for other, need in task.fixed:
            if other.net != path.net and box_pair(segment.box, other.box) <= need:
                if segment.gap(other) < need:
                    return False
    return True


def compatible(task, p, q):
    threshold = task.width + task.gap
    return all(segments(a, b, c, d) >= threshold for a, b in pairwise(p.points) for c, d in pairwise(q.points))


def cost(paths):
    return round(sum(p.length for p in paths), 7), sum(p.bends for p in paths)


def solve(task, rows, score, budget):
    """按固定网络顺序回溯。每次展开一条候选都计费，超过预算不声称无解。"""
    check(type(budget) is int and 0 < budget <= 4096, "搜索预算超出范围")
    ordered = [sorted(row, key=lambda p: (score(p), *cost([p]), p.points)) for row in rows]
    tested = {}
    count = 0

    def visit(chosen):
        nonlocal count
        if len(chosen) == len(ordered):
            return chosen
        for path in ordered[len(chosen)]:
            if count >= budget:
                break
            count += 1
            if path not in tested:
                tested[path] = legal(task, path)
            if tested[path] and all(compatible(task, q, path) for q in chosen):
                result = visit(chosen + (path,))
                if result:
                    return result
        return None

    answer = visit(())
    return answer, count


def methods(rank):
    # 固定策略不读取权重。三法有相同的单路展开预算，不能把混合的三倍预算藏起来。
    return {"shortest": lambda p: 0, "fixed": lambda p: p.features[0] + .1*p.features[1] + p.features[3],
            "trained": rank}


def choose(answers):
    # 整板同时通过并同代价时，按预先声明的顺序保留最简单的策略。
    return min((k for k, value in answers.items() if value), key=lambda k: cost(answers[k]), default=None)
