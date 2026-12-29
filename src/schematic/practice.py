"""从新建教学图的实际引脚读数规划接线。仅返回数据，不访问工程或调用编辑器。"""
from collections import Counter
from itertools import combinations
from math import isfinite
import re

from src.eda.client import Refusal, check
from src.schematic.nets import normal, verify_schematic

DIRECTION = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}
# 这些长度使用原理图 API 坐标，不是 PCB 铜线的 mil 间距。
STUBS = (40, 30, 20, 10, 5)
DIRECT = 100


def _text(value):
    return isinstance(value, str) and value.isprintable() and value == value.strip() and bool(value)


def _known(value):
    # 桥接层对引脚号使用 String()，缺失值可能变成普通字符串。
    return _text(value) and value.lower() not in {"?", "null", "undefined"}


def _point(item):
    xy = item["x"], item["y"]
    check(all(type(v) in (float, int) and isfinite(v) for v in xy), "坐标必须是有限数值")
    return xy


def _bounds(points):
    x, y = zip(*points)
    return min(x), min(y), max(x), max(y)


def _touch(a, b):
    # 仅用于正交线段与矩形，端点相切也算接触，防止自动形成结点。
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _inspect(spec, parts, after):
    expected = {}
    for part in spec["parts"]:
        ref = part["ref"]
        check(re.fullmatch(r"[A-Z]+[0-9]+", ref) and ref not in expected, "非法或重复位号")
        check(_known(part["supplier"]) and _known(part["name"]), f"{ref} 缺少物料身份")
        expected[ref] = part
    check(expected and len(parts) == len(expected), "实测器件数量不符")
    names = spec.get("pin_names", {})
    unused = spec.get("unused", [])
    check(isinstance(names, dict) and isinstance(unused, list) and len(set(unused)) == len(unused),
          "引脚名称约束或未用清单不明确")
    nc = set(unused)
    nodes, bodies, seen, ids = {}, {}, set(), set()
    for actual in parts:
        ref = actual["ref"]
        check(ref in expected and ref not in bodies, f"未登记或重复位号 {ref}")
        part = expected[ref]
        check((actual["supplier"], actual["part"]) == (part["supplier"], part["name"]),
              f"{ref} 实测物料与选型不符")
        if "id" in actual:
            check(_text(actual["id"]) and actual["id"] not in ids, f"{ref} 图元标识不唯一")
            ids.add(actual["id"])
        points = [_point(actual)]
        if "x" in part or "y" in part:
            check(points[0] == _point(part), f"{ref} 实测位置不符")
        if "rotation" in part:
            check(type(actual.get("rot")) in (float, int) and type(part["rotation"]) in (float, int)
                  and actual["rot"] % 360 == part["rotation"] % 360, f"{ref} 实测旋转不符")
        check(isinstance(actual["pins"], list) and actual["pins"], f"{ref} 缺少引脚读数")
        for p in actual["pins"]:
            num = p["n"]
            check(_known(num) and re.fullmatch(r"[^.\s]+", num), f"{ref} 引脚编号不能唯一解析")
            key = ref + "." + num
            pos, angle = _point(p), p["direction"]
            check(key not in nodes and pos not in seen, f"{key} 引脚编号或连接点重复")
            check(_known(p["name"]) and names.get(key, p["name"]) == p["name"],
                  f"{key} 引脚名未知或不符")
            check(type(angle) in (int, float) and angle in DIRECTION, f"{key} 出线方向不明")
            # 旧采集格式没有 unused。缺省只表示没有已知标记，不能代替逐脚核准。
            marked = p.get("unused", False)
            check(type(marked) is bool and (not marked or key in nc), f"{key} 未接标记未经批准")
            if after:
                check(marked == (key in nc), f"{key} 未接标记未落实")
            nodes[key] = pos, DIRECTION[angle]
            points.append(pos)
            seen.add(pos)
        # 接口没有提供符号外框，以锚点及全部引脚包围盒保守避开其他器件。
        bodies[ref] = _bounds(points)
    check(names.keys() <= nodes.keys(), "引脚名称约束包含未知编号")
    nets = normal(spec["nets"])
    check(nets and len({n.upper() for n in nets}) == len(nets), "网络为空或名称仅大小写不同")
    owners = {}
    for net, labels in nets.items():
        check(re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", net) and len(labels) >= 2,
              f"{net} 名称不兼容或不足两个端点")
        owners.update(dict.fromkeys(labels, net))
    check(not nc.intersection(owners), "引脚既接线又声明未用")
    check(nodes.keys() == owners.keys() | nc, "实际引脚与网络、明确未用清单不完全对应")
    return nodes, bodies, nets, owners


def _plan(spec, parts, after=False):
    nodes, bodies, nets, owners = _inspect(spec, parts, after)

    def stub(key, size):
        (x, y), (dx, dy) = nodes[key]
        return (x, y), (round(x+dx*size, 6), round(y+dy*size, 6))

    # 先给每个活动端点预留最短引线，防止早处理的网络堵住其余引脚。
    reserved = {k: _bounds(stub(k, STUBS[-1])) for k in owners}

    def clear(segment, labels):
        box = _bounds(segment)
        refs = {k.split(".")[0] for k in labels}
        if any(ref not in refs and _touch(box, rect) for ref, rect in bodies.items()):
            return False
        if any(k not in labels and _touch(box, (*pos, *pos)) for k, (pos, _) in nodes.items()):
            return False
        return not any(k not in labels and _touch(box, rect) for k, rect in reserved.items())

    lines, paired = {}, set()
    for labels in nets.values():
        for first, second in combinations(labels, 2):
            if first in paired or second in paired or first.split(".")[0] == second.split(".")[0]:
                continue
            a, da = nodes[first]
            b, db = nodes[second]
            length = abs(a[0]-b[0])+abs(a[1]-b[1])
            if (length <= DIRECT and da == (-db[0], -db[1])
                    and stub(first, length)[1] == b and clear((a,b), (first,second))):
                lines[first] = a, b
                reserved[first] = _bounds((a,b))
                del reserved[second]
                paired.update((first,second))
    for key in sorted(owners.keys()-paired):
        for size in STUBS:
            segment = stub(key, size)
            if segment[0] != segment[1] and clear(segment, (key,)):
                lines[key] = segment
                reserved[key] = _bounds(segment)
                break
        else:
            raise Refusal(f"{key} 没有无交叉的出线空间，请调整教学图布局")
    return [dict(pin=key, net=owners[key], lines=[[*a, *b]]) for key, (a,b) in sorted(lines.items())]


def wire_builder(spec, parts):
    """供 flow.create 调用。每个物理连通段单独命名，远端逻辑连接需查两份导出网表。"""
    try:
        return _plan(spec, parts)
    except (TypeError, KeyError, ValueError, AttributeError, OverflowError) as exc:
        raise Refusal("教学接线输入不完整或存在不明确的引脚") from exc


def _segments(line):
    check(isinstance(line, list) and line, "空导线回执")
    if not isinstance(line[0], list):
        check(len(line)%4 == 0, "无法解析导线坐标")
        line = [line[i:i+4] for i in range(0, len(line), 4)]
    for piece in line:
        check(isinstance(piece, list) and len(piece)==4 and
              all(type(v) in (int,float) and isfinite(v) for v in piece), "导线段格式不符")
        yield tuple(sorted((tuple(piece[:2]), tuple(piece[2:]))))


def verify_receipt(spec, sch):
    """比较实际几何、网表和明示未接标记。失败抛 Refusal，调用方不得重发写入。"""
    try:
        plan = _plan(spec, sch["parts"], after=True)
        expected = Counter((w["net"], s) for w in plan for s in _segments(w["lines"]))
        actual = Counter((w["net"], s) for w in sch["wires"] for s in _segments(w["line"]))
        check(expected == actual, "实际导线有缺失、重复、错名或几何变化")
        # 普通网络比较跳过了空网引脚。额外确认没有在导出时漏掉未用端口或混入重号。
        pins = Counter((c["ref"], p["n"]) for c in sch["parts"] for p in c["pins"])
        exported = Counter((c["ref"], p["n"]) for c in sch["map"] for p in c["pins"])
        check(pins == exported, "原生网表的完整引脚集合与符号不符")
        checks = verify_schematic(spec, sch)
        check(all(row["ok"] for row in checks.values()), "两份原理图网表与意图不符")
        check(sch["drc"] == [], "原理图 DRC 未确认通过")
        return dict(checks=checks, segments=sum(actual.values()))
    except (TypeError, KeyError, ValueError, AttributeError, OverflowError) as exc:
        raise Refusal("原理图回执不完整，不能确认接线") from exc
