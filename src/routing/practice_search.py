"""按已有连通分量尝试短线、绕行、单孔或双孔换层。搜索仅消费离线几何。"""
from heapq import nsmallest
from itertools import combinations, pairwise, product
from math import dist, fsum

from src.eda.client import Refusal
from src.geometry.contact import Copper, EPS, box_pair
from src.pcb.actions import line, via
from src.routing.practice_geometry import kind


def groups(objects):
    """保留已有连接。通孔和通孔焊盘把各信号层纳入同一分量。"""
    root = list(range(len(objects)))

    def find(i):
        while i != root[i]:
            root[i] = root[root[i]]
            i = root[i]
        return i

    for i, a in enumerate(objects):
        for j, b in enumerate(objects[:i]):
            if a.contact(b):
                root[find(i)] = find(j)
    clusters = {}
    for i, obj in enumerate(objects):
        clusters.setdefault(find(i), []).append(obj)
    return list(clusters.values())


def merge(clusters, copper):
    """新线链须自身连通，因而只需重查它与原分量之间的实际接触。"""
    if len(groups(copper)) != 1:
        raise Refusal("新增线与孔之间存在断点")
    result, joined = [], []
    for cluster in clusters:
        if any(old.contact(added) for old in cluster for added in copper):
            joined.extend(cluster)
        else:
            result.append(cluster)
    return [*result, joined+copper]


def ports(cluster, centers):
    result = {}
    loose = {}
    endpoints = {}
    for obj in cluster:
        for p in {obj.a, obj.b}:
            endpoints.setdefault(p, []).append(obj)
    for obj in cluster:
        if obj.pin:
            points = [centers[obj.pin]]
        else:
            points = [obj.a, obj.b]
        for p in points:
            result.setdefault(p, set()).update(obj.layers)
            if kind(obj) == "Track":
                tip = Copper("", obj.net, obj.layers, p, p)
                if any(other is not obj and other.layers & obj.layers and not other.rect
                       for other in endpoints[p]):
                    continue
                if not any(other is not obj and other.gap(tip) <= EPS for other in cluster):
                    loose.setdefault(p, set()).update(obj.layers)
    # 悬空的原线头须优先接续。其他情况可从已经连通的任一端点接出。
    return sorted((p, frozenset(layers)) for p, layers in (loose or result).items())


def links(clusters, centers):
    anchors = [ports(c, centers) for c in clusters]
    for i, j in combinations(range(len(anchors)), 2):
        for a, b in product(anchors[i], anchors[j]):
            yield dist(a[0], b[0]), a, b


def paths(a, b):
    """优先 45° 最短折线。正交转弯留作允许的替代方案。"""
    x, y = a
    u, v = b
    dx, dy = u-x, v-y
    diagonal = min(abs(dx), abs(dy))
    sx = diagonal if dx >= 0 else -diagonal
    sy = diagonal if dy >= 0 else -diagonal
    seen = set()
    if a != b and (not dx or not dy or abs(abs(dx)-abs(dy)) <= EPS):
        seen.add((a, b))
        yield a, b
    for bends in ([(x+sx, y+sy)], [(u-sx, v-sy)], [(x, v)], [(u, y)],
                  [((x+u)/2, y), ((x+u)/2, v)], [(x, (y+v)/2), (u, (y+v)/2)]):
        nodes = [a]
        for p in [*(tuple(round(z, 7) for z in pt) for pt in bends), b]:
            if dist(nodes[-1], p) > EPS:
                nodes.append(p)
        if nodes[-1] == b and len(nodes) > 1 and tuple(nodes) not in seen:
            seen.add(tuple(nodes))
            yield tuple(nodes)


def lanes(a, b, fixed, layer, net, field):
    # 从局部障碍外缘提取绕行坐标。所有候选仍须逐段检查，不能把包围框当作真实铜。
    x, y = a
    u, v = b
    bounds = min(x, u), min(y, v), max(x, u), max(y, v)
    choices = set()
    for obj in fixed:
        if layer not in obj.layers or obj.net == net or box_pair(obj.box, bounds) > field.range+field.width:
            continue
        margin = field.gaps["Track", kind(obj)]+field.width/2+1
        for i in (0, 1):
            if a[1-i] == b[1-i]:
                continue
            for coord in (obj.box[i]-margin, obj.box[i+2]+margin):
                p, q = list(a), list(b)
                p[i] = q[i] = round(coord, 4)
                if tuple(p) != a and tuple(q) != b:
                    choices.add((a, tuple(p), tuple(q), b))
    yield from sorted(choices, key=lambda pts: (length(pts), pts))[:24]


def length(points):
    return fsum(dist(a, b) for a, b in pairwise(points))


class Limit(Refusal):
    pass


class Search:
    def __init__(self, field, layers, budget):
        self.field = field
        self.layers = layers
        self.budget = budget
        self.expanded = 0
        self.reasons = []

    def test(self, ops, prior):
        if self.expanded >= self.budget:
            raise Limit(f"已达到 {self.budget} 次候选上限")
        self.expanded += 1
        result = []
        for op in ops:
            net = op["net"]
            key = f"试算{self.expanded}-{len(result)}"
            if op["kind"] == "via":
                p = tuple(op["at"])
                obj = Copper(key, net, self.field.active, p, p, op["diameter"]/2, hole=op["hole"]/2)
            else:
                a, b = tuple(op["start"]), tuple(op["end"])
                dx, dy = abs(a[0]-b[0]), abs(a[1]-b[1])
                if not max(dx, dy) or (dx and dy and abs(dx-dy) > EPS):
                    return None
                obj = Copper(key, net, frozenset([op["layer"]]), a, b, op["width"]/2)
            reason = self.field.problem(obj, [*prior, *result])
            if reason:
                if len(self.reasons) < 3:
                    self.reasons.append(f"{obj.a} 至 {obj.b} {reason}")
                return None
            result.append(obj)
        return result

    def escapes(self, net, port, target, prior):
        a, layers = port
        layer = next((k for k in self.layers if k in layers), None)
        if layer is None:
            return []
        # 优先沿焊盘短引出方向；过孔外缘与本焊盘也必须分开。尝试多个距离以错开密脚。
        width, rule = self.field.width, self.field.rule
        unit = rule["diameter"]+self.field.gaps["Via", "Via"]
        options = []
        for dx, dy in product((-1, 0, 1), repeat=2):
            if not dx and not dy:
                continue
            for factor in (.8, 1.15, 1.55, 2.1, 3, 4):
                p = tuple(round(z+d*round(unit*factor, 2), 7) if d else z for z, d in zip(a, (dx, dy)))
                options.append((dist(a, p)+dist(p, target)+.3*dist(a, p), p))
        allowed = []
        for _, p in sorted(options):
            ops = [line(net, a, p, width, layer), via(net, p, rule)]
            if self.test(ops, prior):
                allowed.append((p, ops))
            if len(allowed) == 12:
                break
        return allowed

    def connect(self, net, clusters, prior):
        self.reasons.clear()
        nearest = nsmallest(12, links(clusters, self.field.centers), key=lambda z: (z[0], z[1][0], z[2][0]))
        exits = {}
        for vias in range(3):
            for _, source, target in nearest:
                a, left = source
                b, right = target
                layers = [k for k in self.layers if int(k not in left)+int(k not in right) == vias]
                if not layers:
                    continue
                if vias:
                    for port, dest in ((source, b), (target, a)):
                        if any(k not in port[1] for k in layers) and port not in exits:
                            exits[port] = self.escapes(net, port, dest, prior)
                for layer in layers:
                    starts = [(a, [])] if layer in left else exits[source]
                    ends = [(b, [])] if layer in right else exits[target]
                    choices = sorted(product(starts, ends),
                                     key=lambda pair: dist(a, pair[0][0])+dist(pair[0][0], pair[1][0])+dist(pair[1][0], b))
                    for i, ((u, head), (v, tail)) in enumerate(choices[:16]):
                        direct = list(paths(u, v))
                        if i == 0:
                            direct.extend(lanes(u, v, [*self.field.original, *self.field.blocks, *prior],
                                                layer, net, self.field))
                        for pts in direct:
                            middle = [line(net, x, y, self.field.width, layer) for x, y in pairwise(pts)]
                            ops = head+middle+tail
                            copper = self.test(ops, prior)
                            if copper:
                                return ops, copper
        reason = "；".join(self.reasons) or "无共用信号层或无可用引出孔"
        raise Refusal(f"{net} 未找到满足条件的有限路径。{reason}")
