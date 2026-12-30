"""教学用多层几何。通孔贯穿所有铜层，禁止用单层净距代表孔的安全性。"""
from collections import defaultdict
from dataclasses import replace
from itertools import product
from math import dist, floor

from src.eda.client import check
from src.geometry.contact import Copper, EPS, box_pair, rectangle, shapes
from src.pcb.actions import MIL, pins, xy
from src.routing.local_geometry import edge_gap, matrix, number


def kind(obj):
    if obj.pin:
        return "TH Pad" if obj.hole else "SMD Pad"
    return "Via" if obj.hole else "Track"


def hole(obj):
    center = tuple((a+b)/2 for a, b in zip(obj.a, obj.b))
    return Copper(obj.key, obj.net, obj.layers, center, center, obj.hole)


def rules_for(board, width):
    rule, gap = matrix(board)
    width = rule["width"] if width is None else width
    check(number(width) and rule["minimum"] <= width <= rule["maximum"], "线宽不在工程硬限制内")
    data = board["rule"]["via"]["viaSize"]["form"]
    for k, field in (("hole", "viaInnerdiameter"), ("diameter", "viaOuterdiameter")):
        low, normal, high = [data[field+s] for s in ("Min", "Default", "Max")]
        check(all(map(number, (low, normal, high))) and 0 < low <= normal <= high
              and low/MIL <= rule[k] <= high/MIL, "工程通孔尺寸或舍入值超出范围")
    check(rule["diameter"] > rule["hole"], "通孔外径必须大于孔径")
    copper = ("Track", "Via", "TH Pad", "SMD Pad")
    gaps = {(a, b): gap(a, b) for a in (*copper, "Hole") for b in (*copper, "Board Outline")}
    return dict(rule, width=width), gaps


def inspect_board(board, nets):
    count = board["count"]
    check(board["schema"] == 1 and board["unit"] == "mil" and type(count) is int and count in (4, 6, 8),
          "教学入口仅接受 4、6、8 层 mil 读数")
    order = (1, *range(15, 15+count-2), 2)
    check(len(board["layers"]) == count and {r["id"] for r in board["layers"]} == set(order)
          and all(type(r["id"]) is int and r["type"] == "SIGNAL" and r["locked"] is False
                  and r["layerStatus"] != 0 for r in board["layers"]), "信号铜层身份、启用或锁状态不支持")
    check(len(board["frames"]) == 1 and board["frames"][0]["layer"] == 11, "须有唯一板框")
    frame = rectangle(board["frames"][0]["source"])
    check(frame and all(map(number, frame)), "须提供闭合正交矩形板框")
    for key in ("arcs", "polylines", "standalone", "fills", "pours", "poured", "keepouts"):
        check(board[key] == [], "暂不能核对图元 " + key)
    check(0 < len(board["components"]) <= 256 and 0 < board["padCount"] <= 1024
          and len(board["lines"])+len(board["vias"]) <= 2048, "超过教学规模")
    check(len({c["ref"] for c in board["components"]}) == len(board["components"])
          and all(c["ref"] and c["layer"] == 1 and type(c["locked"]) is bool for c in board["components"]),
          "位号重复或元件层、锁状态不明")
    check(type(nets) is dict and nets and set(nets) == {n for n in board["nets"] if n != ""}
          and len(board["nets"]) == len(set(board["nets"])), "必须提供与 PCB 一致的完整网表")
    pads = pins(board)
    check(len(pads) == board["padCount"], "焊盘标识重复或不完整")
    actual = defaultdict(list)
    for label, p in pads.items():
        check(type(p["locked"]) is bool and all(map(number, xy(p))) and number(p["rot"])
              and all(number(v) and v > 0 for v in p["shape"][1:3]), "焊盘几何或锁状态不明 " + label)
        check((p["layer"] == 1 and not p["drill"]) or
              (p["layer"] == 12 and p["plated"] is True and p["drill"] and len(p["drill"]) in (2, 3) and all(map(number, p["drill"][1:]))),
              "仅支持顶层表贴或金属化圆孔焊盘 " + label)
        if p["net"] != "":
            actual[p["net"]].append(label)
    check(set(actual) == set(nets), "存在漏网焊盘或无端点的网络")
    for n, labels in nets.items():
        check(type(n) is str and n.strip() and n.isprintable() and type(labels) is list
              and sorted(labels) == sorted(actual[n]), "网络焊盘不完整 " + str(n))
    for s in board["lines"]+board["vias"]:
        check(type(s["locked"]) is bool and s["net"] in nets, "原铜网络或锁状态不明")
    for s in board["lines"]:
        check(type(s["layer"]) is int and s["layer"] in order and number(s["width"])
              and all(len(a) == 2 and all(map(number, a)) for a in (s["start"], s["end"]))
              and dist(s["start"], s["end"]) > EPS, "原线端点、层或宽度未知")
    for v in board["vias"]:
        check(all(map(number, (*xy(v), v["hole"], v["diameter"]))) and 0 < v["hole"] < v["diameter"],
              "原通孔尺寸不符")
    objects, unknown = shapes(board)
    check(not unknown, "未识别的焊盘、线或孔 " + str(unknown[:2]))
    check(len({o.key for o in objects}) == len(objects) and all(o.key and all(map(number, o.box)) for o in objects),
          "铜图元 id 或坐标不唯一、不完整")
    check(all(obj.box[0] < obj.box[2] and obj.box[1] < obj.box[3] for obj in objects), "无效铜尺寸")
    return order, frame, objects


class Field:
    """索引只排除不可能靠近的对象。候选与附近铜的距离仍按实际形状计算。"""

    def __init__(self, board, nets, width, obstacles):
        self.layers, self.frame, self.original = inspect_board(board, nets)
        self.rule, self.gaps = rules_for(board, width)
        self.width = self.rule["width"]
        self.centers = {name: tuple(xy(p)) for name, p in pins(board).items()}
        self.active = frozenset(self.layers)
        self.cell = max(100., max(self.gaps.values()), (self.frame[2]-self.frame[0])/64, (self.frame[3]-self.frame[1])/64)
        self.range = max(self.gaps.values())
        self.bins = defaultdict(list)
        self._profiles(board)
        self.blocks = []
        check(type(obstacles) in (tuple, list) and len(obstacles) <= 128, "最多接受 128 个分层禁行区")
        for i, item in enumerate(obstacles, 1):
            box, layers = item["box"], item["layers"]
            check(set(item) == {"box", "layers"} and type(layers) in (tuple, list) and layers
                  and all(type(k) is int and k in self.active for k in layers)
                  and len(layers) == len(set(layers)) and len(box) == 4 and all(map(number, box))
                  and self.frame[0] <= box[0] < box[2] <= self.frame[2]
                  and self.frame[1] <= box[1] < box[3] <= self.frame[3], f"第 {i} 个禁行矩形或层不符")
            self.blocks.append(Copper(f"禁行区{i}", "", frozenset(layers), tuple(box[:2]), tuple(box[2:]), rect=True))
        via = board["rule"]["via"]["viaSize"]["form"]
        for s in board["lines"]:
            check(self.rule["minimum"] <= s["width"] <= self.rule["maximum"], "原线宽不符 "+s["id"])
        for v in board["vias"]:
            for k, name in (("hole", "viaInnerdiameter"), ("diameter", "viaOuterdiameter")):
                check(via[name+"Min"]/MIL <= v[k] <= via[name+"Max"]/MIL, "原通孔超出规则 "+v["id"])
        for obj in self.original:
            reason = self.problem(obj, original=True)
            check(not reason, f"原铜 {obj.pin or obj.key} 不符，{reason}")
            self.add(obj)
        for block in self.blocks:
            self.add(block)

    def _profiles(self, board):
        # 通用连通器使用原生焊盘外形。净距额外包住接口坐标取整、微小偏心和整个槽孔。
        self.cover = {}
        self.drilled = {}
        parts = pins(board)
        for obj in self.original:
            if not obj.pin:
                continue
            p = parts[obj.pin]
            profile = p.get("practice_hole")
            if profile is None:
                continue
            t, w, h = profile["native"]
            extra = profile["margin"]
            check(t in ("ROUND", "SLOT") and all(number(v) and v > 0 for v in (w, h, extra))
                  and obj.hole == min(w, h)/2 and (t == "SLOT" or w == h), "教学孔证据不符 "+obj.pin)
            x, y = xy(p)
            if round(p["rot"]/90) % 2:
                w, h = h, w
            if t == "SLOT":
                self.drilled[obj.pin] = Copper(obj.key, obj.net, obj.layers,
                    (x-w/2-extra, y-h/2-extra), (x+w/2+extra, y+h/2+extra), rect=True)
            else:
                self.drilled[obj.pin] = Copper(obj.key, obj.net, obj.layers, (x, y), (x, y), w/2+extra)
            if obj.rect:
                self.cover[obj.pin] = replace(obj, a=tuple(v-extra for v in obj.a), b=tuple(v+extra for v in obj.b))
            else:
                self.cover[obj.pin] = replace(obj, radius=obj.radius+extra)

    def drill(self, obj):
        return self.drilled[obj.pin] if obj.pin in self.drilled else hole(obj)

    def cells(self, box, extra=0):
        x, y, u, v = box
        return product(range(floor((x-extra)/self.cell), floor((u+extra)/self.cell)+1),
                       range(floor((y-extra)/self.cell), floor((v+extra)/self.cell)+1))

    def add(self, obj):
        obj = self.cover.get(obj.pin, obj)
        for cell in self.cells(obj.box):
            self.bins[cell].append(obj)

    def nearby(self, obj):
        seen = set()
        for cell in self.cells(obj.box, self.range):
            for old in self.bins.get(cell, ()):
                if id(old) not in seen:
                    seen.add(id(old))
                    if old.layers & obj.layers and box_pair(old.box, obj.box) <= self.range+EPS:
                        yield old

    def problem(self, obj, extra=(), *, original=False):
        obj = self.cover.get(obj.pin, obj)
        k = kind(obj)
        if edge_gap(self.frame, obj) < self.gaps[k, "Board Outline"]:
            return "铜距板边不足"
        if obj.hole and edge_gap(self.frame, self.drill(obj)) < self.gaps["Hole", "Board Outline"]:
            return "圆孔距板边不足"
        for old in (*self.nearby(obj), *extra):
            if not old.layers & obj.layers:
                continue
            other = kind(old)
            same = obj.net and obj.net == old.net
            # 同网线可在端点引入孔，不能把新过孔叠在同网焊盘或另一孔上。
            if obj.hole and old.hole and self.drill(obj).gap(self.drill(old)) <= 0:
                return f"钻孔重叠 {old.pin or old.key}"
            if same and (obj.pin in self.drilled or old.pin in self.drilled):
                for pad, track in ((obj, old), (old, obj)):
                    region = self.drilled.get(pad.pin)
                    if region and region.rect and kind(track) == "Track":
                        x, y, u, v = region.box
                        if all(x <= px <= u and y <= py <= v for px, py in (track.a, track.b)):
                            return "整段线位于长槽孔包络内部，不能证明连通 "+pad.pin
            if same and not ("Via" in (k, other) and "Track" not in (k, other)):
                if not original and k == other == "Track" and overlap(obj, old):
                    return f"已有同网重叠线段 {old.key}"
                continue
            gap = obj.gap(old)
            need = self.gaps[k, other]
            if gap < need:
                return (f"层 {sorted(obj.layers & old.layers)} 与 {old.net or '无网'} {old.pin or old.key} "
                        f"净距 {gap:.6f} mil，需 {need:.6f} mil")
            for drilled, copper, copper_kind in ((obj, old, other), (old, obj, k)):
                if drilled.hole and self.drill(drilled).gap(copper) < self.gaps["Hole", copper_kind]:
                    return "孔与铜净距不足 "+(old.pin or old.key)
        return None


def overlap(a, b):
    dx, dy = a.b[0]-a.a[0], a.b[1]-a.a[1]
    if any(abs(dx*(p[1]-a.a[1])-dy*(p[0]-a.a[0])) > EPS for p in (b.a, b.b)):
        return False
    i = int(abs(dy) > abs(dx))
    return min(max(a.a[i], a.b[i]), max(b.a[i], b.b[i])) > max(min(a.a[i], a.b[i]), min(b.a[i], b.b[i])) + EPS
