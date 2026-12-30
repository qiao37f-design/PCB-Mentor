"""教学板差分线距局修。平移折线，保持孔和层。默认固定走线首尾。"""
from collections import defaultdict
from itertools import chain
from math import dist

from src.eda.client import Refusal, check
from src.geometry.contact import Copper, EPS
from src.inspection.differential import distance, gap_hits, inspect, match_drc, signed_delta
from src.pcb.actions import by_ref, pins, policy, trim, validate
from src.routing.local_geometry import number
from src.routing.practice_geometry import Field


def copper(s):
    return Copper(s["id"], s["net"], frozenset([s["layer"]]), s["start"], s["end"], s["width"]/2)


def _line(s):
    (x, y), (u, v) = s["start"], s["end"]
    dx, dy = u - x, v - y
    if dx and dy and abs(abs(dx) - abs(dy)) > EPS:
        return None
    a, b = int(dy > 0) - int(dy < 0), int(dx < 0) - int(dx > 0)
    return a, b, a*x + b*y


def _join(first, second):
    a, b, c = first
    d, e, f = second
    det = a*e - d*b
    if det:
        return [round((c*e - f*b)/det, 9), round((a*f - d*c)/det, 9)]


def _forward(old, new):
    direction = _line(new)
    return direction is not None and _line(old)[:2] == direction[:2] and dist(new["start"], new["end"]) > EPS


def _moves(group, affected, fixed, radius, scale):
    # 以实际端点找邻线。分支点、落孔处和焊盘内拐点都不能当作自由折点。
    ends = defaultdict(list)
    for item in group:
        for key in ("start", "end"):
            ends[item["net"], item["layer"], tuple(item[key])].append((item, key))
    for middle in group:
        trace = _line(middle)
        if middle["locked"] or not trace:
            continue
        touches = []
        for key in ("start", "end"):
            point = tuple(middle[key])
            neighbors = ends[middle["net"], middle["layer"], point]
            anchor = Copper("", middle["net"], frozenset([middle["layer"]]), point, point, middle["width"]/2)
            if len(neighbors) != 2 or any(o.net == middle["net"] and anchor.gap(o) <= EPS
                                          for o in fixed.nearby(anchor)):
                break
            other, = [(s, k) for s, k in neighbors if s is not middle]
            if other[0]["locked"] or not _line(other[0]):
                break
            touches.append(other)
        if len(touches) != 2:
            continue
        (left, name), (right, other) = touches
        triple = left, middle, right
        ids = {s["id"] for s in triple}
        if len(ids) != 3 or not ids & affected:
            continue
        for amount in range(1, radius*scale+1):
            for offset in (amount/scale, -amount/scale):
                moved = (*trace[:2], trace[2]+offset)
                a, b = _join(_line(left), moved), _join(_line(right), moved)
                if a is None or b is None:
                    continue
                changed = (dict(left, **{name:a}), dict(middle, start=a, end=b), dict(right, **{other:b}))
                if all(_forward(old, new) for old, new in zip(triple, changed)):
                    yield {s["id"]:s for s in changed}


def _landings(group, affected, fixed, radius, allowed, scale):
    """许可焊盘内的落点须完全容纳线端，中心偏差最多为半线宽。"""
    if not allowed:
        return
    for s in group:
        if s["id"] not in affected or s["locked"] or not _line(s):
            continue
        for key, joint in (("start","end"),("end","start")):
            point = s[key]
            vertex = s[joint]
            layer = frozenset([s["layer"]])
            r = s["width"]/2
            anchor = Copper("", s["net"], layer, point, point, r)
            contacts = [o for o in fixed.nearby(anchor) if anchor.gap(o) <= EPS]
            if len(contacts) != 1 or contacts[0].pin not in allowed:
                continue
            pad, = contacts
            if pad.hole or not pad.rect or pad.net != s["net"] or pad.layers != layer:
                continue
            x, y, u, v = pad.box
            center = ((x+u)/2, (y+v)/2)

            def inside(p):
                return x+r < p[0] < u-r and y+r < p[1] < v-r

            pivot = Copper("", s["net"], layer, vertex, vertex, r)
            if not inside(point) or any(pivot.gap(o) <= EPS for o in fixed.nearby(pivot)):
                continue
            around = [(t,k) for t in group if t is not s and t["layer"] == s["layer"] and t["net"] == s["net"]
                      for k in ("start","end") if t[k] in (point,vertex)]
            if len(around) != 1:
                continue
            t, k = around[0]
            if t[k] != vertex or t["locked"] or not _line(t):
                continue
            a, b, _ = _line(s)
            steps = radius * scale
            for dx, dy in ((dx,dy) for dx in range(-steps,steps+1) for dy in range(-steps,steps+1)
                           if 0 < dx*dx + dy*dy <= steps*steps):
                q = [point[0]+dx/scale, point[1]+dy/scale]
                if not inside(q) or dist(q,center) > r + EPS:
                    continue
                bend = _join((a,b,a*q[0]+b*q[1]), _line(t))
                if not bend:
                    continue
                line, tail = dict(s, **{key:q, joint:bend}), dict(t, **{k:bend})
                if _forward(s,line) and _forward(t,tail):
                    yield {s["id"]:line, t["id"]:tail}


def _local_ok(field, original, candidate, changed, blocks):
    moved = [copper(s) for s in candidate if s["id"] in changed]
    unchanged = [copper(s) for s in candidate if s["id"] not in changed]
    for i, obj in enumerate(moved):
        if field.problem(obj, unchanged + moved[:i]) or any(obj.gap(b) <= EPS for b in blocks):
            return False
        # 禁止出现非相邻同网新搭接、意外粘到孔或焊盘。许可延续已有的实体接触。
        old = original[obj.key]
        for other in chain(field.nearby(obj), unchanged, moved[:i]):
            if (other.net == obj.net and obj.contact(other) and
                    not old.contact(original.get(other.key, other))):
                return False
    return True


def _displacement(start, now):
    return max(dist(start[s["id"]][k], s[k]) for s in now for k in ("start", "end"))


def _solve(board, nets, pair, rule, blocks, radius, skew, series, allowed, margin):
    scale = 2 if margin else 1
    p, m = pair["positiveNet"], pair["negativeNet"]
    source = [s for s in board["lines"] if s["net"] in (p, m)]
    others = [s for s in board["lines"] if s["net"] not in (p, m)]
    field = Field(dict(board, lines=others), nets, None, ())
    before = {s["id"]:s for s in source}
    geometry = {k:copper(s) for k,s in before.items()}
    states = [(source, pair["hits"])]
    tested = 0
    # 最多两处连续折线调整。逐步减少违规，若无解则整批拒绝，不留半成品。
    for _ in range(2):
        search = {}
        for current, hits in states:
            targets = {h[k] for h in hits for k in ("positive","negative")}
            for update in chain(_moves(current, targets, field, radius, scale),
                                _landings(current, targets, field, radius, allowed, scale)):
                tested += 1
                lines = [update.get(s["id"], s) for s in current]
                motion = _displacement(before, lines)
                if motion > radius + EPS:
                    continue
                a, b = ([s for s in lines if s["net"] == n] for n in (p,m))
                gaps = gap_hits(a, b, rule["gap"])
                if len(gaps) >= len(hits):
                    continue
                delta = signed_delta(a, b)
                worst = max(abs(delta), abs(delta+series))
                if abs(delta) > rule["skew"] + EPS or worst >= skew - EPS:
                    continue
                edits = {s["id"]:s for s in lines if s != before[s["id"]]}
                key = tuple((k, tuple(s["start"]), tuple(s["end"])) for k, s in sorted(edits.items()))
                if key in search or not _local_ok(field, geometry, lines, edits, blocks):
                    continue
                # 先保留更多原线。只对违规位置争取明确要求的额外余量，不得为此放宽硬净距。
                by_id = {s["id"]:s for s in lines}
                short = sum(distance(by_id[h["positive"]],by_id[h["negative"]]) < rule["gap"]+margin-EPS
                            for h in pair["hits"]) if margin else 0
                score = (len(gaps),len(edits),short,round(motion,7),round(worst,7),key)
                search[key] = score, lines, [dict(positive=x,negative=y) for x,y,_ in gaps]
        if not search:
            break
        pool = sorted(search.values(), key=lambda x:x[0])
        best, chosen, rest = pool[0]
        if not rest:
            return ({s["id"]:s for s in chosen if s != before[s["id"]]},
                    dict(name=pair["name"], tested=tested, moved=best[1], under_goal=best[2],
                         motion_mil=best[3], worst_mil=best[4]))
        states = [(rows, gaps) for _, rows, gaps in pool[:10]]
    raise Refusal("限定范围内未找到合法的局部改法 " + pair["name"])


def propose(board, nets, config, *, zones, skew_mil, series=(), radius=9, allow_landings=(), margin_mil=0):
    """输入经 Field 适配的走线视图。面铜、禁区和受保护路径由调用端核验后显式传入。"""
    check(type(radius) is int and 1 <= radius <= 12 and number(skew_mil) and skew_mil > 0,
          "调整幅度或长度目标无效")
    check(number(margin_mil) and 0 <= margin_mil <= 1 and (not margin_mil or radius <= 4),
          "附加余量只适合小范围局部试走")
    field = Field(board, nets, None, ())
    check(type(zones) in (list,tuple) and len(zones) <= 256 and
          all(isinstance(z,Copper) and z.layers and z.layers <= field.active and
              all(map(number,z.box)) and z.radius >= 0 for z in zones), "禁行区不明")
    initial = inspect(board, config)
    parts, pads = by_ref(board), pins(board)
    targets = {s[k] for s in initial["pairs"] if s["hits"] for k in ("positiveNet","negativeNet")}
    check(type(allow_landings) in (list,tuple) and len(allow_landings) <= 8 and
          all(name in pads and "." in name and name.rsplit(".",1)[0] in parts
              and parts[name.rsplit(".",1)[0]]["locked"] is False and pads[name]["locked"] is False
              and pads[name]["net"] in targets and not pads[name]["drill"] for name in allow_landings),
          "只准在未锁定的目标贴片焊盘内调整落点")
    match_drc(board, initial)
    check(0 < initial["affected"] <= 16, "缺少待修组或超出单次局部改版范围")
    pairs = {p["name"]:p for p in initial["pairs"]}
    mates = {}
    for a, b in series:
        check(a != b and a in pairs and b in pairs and a not in mates and b not in mates,
              "串联关系不正确")
        mates[a], mates[b] = b, a
    current = dict(board)
    changed, steps = {}, []
    for name, pair in pairs.items():
        if not pair["hits"]:
            continue
        mate = mates.get(name)
        offset = pairs[mate]["signed_mil"] if mate else 0
        updates, progress = _solve(current, nets, pair, initial["limit_mil"], zones, radius, skew_mil,
                                   offset, allow_landings, margin_mil)
        changed.update(updates)
        steps.append(progress)
        current["lines"] = [changed.get(s["id"], s) for s in board["lines"]]
    Field(current, nets, None, ())
    result = inspect(current, config)
    final = {p["name"]:p["signed_mil"] for p in result["pairs"]}
    check(not result["issues"] and not result["skew_alerts"] and
          all(abs(v) < skew_mil - EPS and abs(v + final.get(mates.get(k), 0)) < skew_mil - EPS
              for k, v in final.items()), "逐段或整对差值不符合目标")
    ops = [trim(s, **{k:changed[s["id"]][k] for k in ("start", "end") if s[k] != changed[s["id"]][k]})
           for s in board["lines"] if s["id"] in changed]
    grant = policy(board, nets=set(s["net"] for s in ops), tracks=changed, kinds=["trim"])
    validate(board, ops, grant)
    return dict(ops=ops, policy=grant, steps=steps, before=initial, predicted=result, written=False)
