"""识别编辑器在分叉处对新直线的等价切分。旧铜的身份与属性仍须独立保护。"""
from collections import Counter
from fractions import Fraction

from src.eda.client import Refusal, check
from src.routing.local_geometry import number


def _coordinate(value):
    check(number(value), "走线坐标或宽度必须有限")
    # 按回执十进制值做精确区间运算。不借助容差合并缺口或异网位置。
    return Fraction(str(value))


def _point(pair):
    check(isinstance(pair, (tuple, list)) and len(pair) == 2, "缺少线段端点")
    return tuple(map(_coordinate, pair))


def _inventory(lines):
    changes = Counter()
    endpoints = Counter()
    exact = Counter()
    for row in lines:
        net, layer, width = row["net"], row["layer"], _coordinate(row["width"])
        check(isinstance(net, str) and net.strip() and type(layer) is int and layer > 0 and width > 0,
              "走线网络、层或宽度未知")
        a, b = sorted((_point(row["start"]), _point(row["end"])))
        x, y = a
        u, v = b
        check(a != b, "零长度走线")
        if x == u:
            key = net, layer, width, "V", x
        elif y == v:
            key = net, layer, width, "H", y
        elif u-x == v-y:
            key = net, layer, width, "D+", y-x
        else:
            check(u-x == y-v, "不是水平、垂直或 45 度线")
            key = net, layer, width, "D-", y+x
        # 同一条直线上，某位置的起点数减终点数决定其后区间的重数。
        changes[key, a] += 1
        changes[key, b] -= 1
        endpoints[key, a] += 1
        endpoints[key, b] += 1
        exact[key, a, b] += 1
    return changes, endpoints, exact


def compare_segments(expected, observed):
    """允许增加分割点，不接受吞并原始端点、重复区间、位移或改变层宽。"""
    try:
        check(type(expected) is list and type(observed) is list, "缺少可核对的线段清单")
        change_a, ends_a, original = _inventory(expected)
        change_b, ends_b, actual = _inventory(observed)
        check(change_a == change_b, "线段的层、网、宽度、覆盖范围或覆盖重数不同")
        check(ends_a <= ends_b, "原走线端点缺失")
        return dict(planned=len(expected), observed=len(observed), exact=original == actual,
                    splits=len(observed)-len(expected))
    except (TypeError, ValueError, KeyError, ArithmeticError, AttributeError) as exc:
        raise Refusal("线段清单不完整或数值无法核对") from exc


def verify_additions(before, after, actions):
    """对照独立副本中的新增线段与过孔，同时保证先前铜对象逐项原样保留。"""
    try:
        check(type(actions) is list and actions and all(s["kind"] in ("line", "via") for s in actions),
              "只允许核对新增走线和通孔")
        added = {}
        for key in ("lines", "vias"):
            previous = {s["id"]:s for s in before[key]}
            now = {s["id"]:s for s in after[key]}
            check(len(previous) == len(before[key]) and len(now) == len(after[key])
                  and all(type(k) is str and k for k in previous.keys() | now.keys()), "图元编号缺失或重复")
            check(all(now.get(k) == item for k, item in previous.items()), "旧铜被改写、拆分或删除")
            added[key] = [v for k,v in now.items() if k not in previous]
            check(all(item["locked"] is False for item in added[key]), "新增铜的锁定状态不符")
        check(not {s["id"] for s in after["lines"]}.intersection(s["id"] for s in after["vias"]),
              "不同图元复用编号")
        record = compare_segments([op for op in actions if op["kind"] == "line"], added["lines"])

        def via(row, requested):
            loc = _point(row["at"] if requested else [row["x"], row["y"]])
            hole, diameter = map(_coordinate, (row["hole"], row["diameter"]))
            check(0 < hole < diameter and isinstance(row["net"], str) and row["net"].strip(),
                  "无效的过孔尺寸或网络")
            check(not row.get("blind") and row.get("type") in (None, 0, "THROUGH", "Through", "through"),
                  "过孔类型或层范围不明")
            return row["net"], loc, hole, diameter

        wanted = Counter(via(op, True) for op in actions if op["kind"] == "via")
        got = Counter(via(v, False) for v in added["vias"])
        check(wanted == got, "新增通孔的坐标、网络、尺寸或重数不同")
        return dict(lines=record, vias=len(added["vias"]), kept=len(before["lines"])+len(before["vias"]))
    except (TypeError, ValueError, KeyError, ArithmeticError, AttributeError) as exc:
        raise Refusal("无法核查新增铜的身份或几何") from exc
