"""受阻后按局部几何推荐通道。只给出候选，不决定通路合法性。"""
from functools import lru_cache
from hashlib import sha256
from itertools import pairwise, product
import json
from math import ceil, dist, floor, isfinite
from pathlib import Path

from src.eda.client import Refusal, check

FEATURES = ("detour", "bends", "crossings", "pinches", "short_legs", "edge_load", "touches")
MODEL = Path(__file__).resolve().parents[1] / "learning" / "hint_rank.json"
DIGEST = "7491c6dda7794495e8f3cf7612b905462232bbdb20ec51c0ff61f173beab4541"


@lru_cache(maxsize=1)
def _weights():
    try:
        raw = MODEL.read_bytes().replace(b"\r\n", b"\n")
        check(sha256(raw).hexdigest() == DIGEST, "通道排序模型摘要不符")
        data = json.loads(raw)
        weights = tuple(data["weights"])
        check(data["features"] == list(FEATURES) and data["version"] == 1
              and len(weights) == len(FEATURES)
              and all(type(w) in (float, int) and isfinite(w) for w in weights),
              "通道排序模型结构无效")
        return weights
    except (OSError, ValueError, KeyError, TypeError, OverflowError) as exc:
        raise Refusal("缺少有效的本机通道排序模型") from exc


def _join(points, end, style, final=False):
    """在两个通道之间过渡。狭窄窗口也保留正交候选，避免斜切擦过障碍角。"""
    x, y = points[-1]
    u, v = end
    if v != y:
        if style == 0:
            size = min(u-x, abs(v-y))
            delta = size if v > y else -size
            if size == abs(v-y):
                # 首尾优先从端点直接切出，避免极短线头在旧铜附近再次搭接。
                start = u-size if final else x if len(points)==1 else (x+u-size)//2
                points.extend(((start, y), (start+size, v)))
            else:
                if final:
                    points.append((x, v-delta))
                else:
                    points.append((u, y+delta))
        else:
            t = ((x+u)//2, x, u)[style-1]
            points.extend(((t, y), (t, v)))
    points.append(end)


def _clean(points):
    result = []
    for p in points:
        if result and p == result[-1]:
            continue
        if len(result) > 1:
            (x, y), (u, v) = result[-2:]
            if (u-x)*(p[1]-v) == (v-y)*(p[0]-u):
                result.pop()
        result.append(p)
    return tuple(result)


def _features(path, boxes, width, low, high, tips):
    # 用包围框及其斜向投影估计风险，不在候选生成阶段做逐铜精检。
    length = crossings = pinches = short = touches = 0
    for i, (a, b) in enumerate(pairwise(path)):
        x, y = a
        u, v = b
        size = dist(a, b)
        length += size
        # 只允许相邻线段在悬空端搭接。端点接续的第一段也可能过短。
        if (0 < i < len(path)-2 and size <= width or i == 0 and size <= tips[0]
                or i == len(path)-2 and size <= tips[1]):
            short += 1
        left, right = min(y, v), max(y, v)
        for l, r, bottom, top in boxes:
            if u < l or x > r or right < bottom or left > top:
                continue
            if x != u and y != v:
                # 45° 线段的法向投影与矩形不交时可跳过。
                if v > y and not bottom-r <= y-x <= top-l:
                    continue
                if v < y and not bottom+l <= y+x <= top+r:
                    continue
            if u == l or x == r or right == bottom or left == top:
                touches += 1
            else:
                crossings += 1
            if min(u-l, r-x, right-bottom, top-left) > width/2:
                pinches += 1
    edge = min(min(p[1]-low, high-p[1]) for p in path)
    return (min(8, length/dist(path[0], path[-1])-1), (len(path)-2)/4,
            min(4, crossings), min(4, pinches), min(4, short),
            max(0, 1-edge/width), min(8, touches)/4)


def candidates(task, net, a, b):
    """统一为沿正 X 推进。以百分之一 mil 作整数，放大障碍时向外取整。"""
    if a == b or any(abs(v*100-round(v*100)) > 1e-6 for v in (*a, *b)):
        return
    i = int(abs(b[1]-a[1]) > abs(b[0]-a[0]))
    j = 1-i
    sign = 1 if b[i] > a[i] else -1
    begin = sign*round(100*a[i]), round(100*a[j])
    end = sign*round(100*b[i]), round(100*b[j])
    x, y = begin
    u, v = end
    width = task.width*100
    margin = task.edge+task.width/2
    low, high = ceil(100*(task.frame[j]+margin)), floor(100*(task.frame[j+2]-margin))
    boxes, gates, tips = [], [], [0, 0]
    for obj, gap in task.fixed:
        bounds = obj.box
        if obj.net == net and not obj.pin:
            for index, p in enumerate((a,b)):
                if p in (obj.a, obj.b):
                    tips[index] = max(tips[index], 100*(obj.radius+task.width/2))
        if obj.net == net and any(bounds[0] <= p[0] <= bounds[2] and bounds[1] <= p[1] <= bounds[3]
                                  for p in (a, b)):
            continue
        extra = task.width/2 + (gap if obj.net != net else .01)
        l, r = (bounds[i], bounds[i+2]) if sign > 0 else (-bounds[i+2], -bounds[i])
        if r+extra < x/100 or l-extra > u/100:
            continue
        l, r = floor(100*(l-extra)), ceil(100*(r+extra))
        bottom, top = floor(100*(bounds[j]-extra)), ceil(100*(bounds[j+2]+extra))
        boxes.append((l, r, bottom, top))
        # 只在端点之间的主障碍创建通道。周边铜仍参与风险估计。
        if x <= l < r <= u and bottom < max(y,v) and top > min(y,v):
            gates.append((l, r, bottom, top))
    merged = []
    for l, r, bottom, top in sorted(gates):
        if merged and l < merged[-1][1]:
            start, stop, lo, hi = merged.pop()
            l, r, bottom, top = start, max(stop,r), min(lo,bottom), max(hi,top)
        merged.append((l, r, bottom, top))
    if not 1 <= len(merged) <= 4:
        return
    lanes = [tuple(t for t in (lo, hi) if low <= t <= high) for _, _, lo, hi in merged]
    seen = set()
    for ys in product(*lanes):
        for style in range(4):
            points = [begin]
            for (l, r, _, _), lane in zip(merged, ys):
                _join(points, (l, lane), style)
                points.append((r, lane))
            _join(points, end, style, final=True)
            path = _clean(points)
            if path in seen:
                continue
            seen.add(path)
            mid = tuple((q/100, sign*p/100) if i else (sign*p/100, q/100) for p, q in path[1:-1])
            yield (a, *mid, b), _features(path, boxes, width, low, high, tips)


def order(rows, weights):
    scored = [(round(sum(x*w for x, w in zip(features, weights, strict=True)), 8), path)
              for path, features in rows]
    return tuple(path for _, path in sorted(scored)[:8]), len(scored)


def suggest(task, net, a, b):
    return order(candidates(task, net, a, b), _weights())
