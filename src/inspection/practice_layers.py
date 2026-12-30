"""对本课题四层地参考和晶振禁区单独验真，保留全铜连通检查。"""
from collections import Counter
from dataclasses import replace

from src.eda.client import check
from src.geometry.contact import Copper, connectivity, rectangle
from src.inspection.practice_keepout import inspect
from src.routing.practice_geometry import Field
from src.routing.practice_return import _plate


def protected_view(real, outlines, *, margin_mil, neck_mil):
    board, nets = real["board"], real["nets"]
    check(board["count"] == 4 and board["fills"] and board["keepouts"], "需要已声明禁区与地参考的四层课题")
    rectangles = []
    for obj in board["fills"]:
        box = rectangle(obj["source"])
        check(box and obj["mode"] == 0 and obj["layer"] == 15 and obj["net"] == "GND"
              and obj["width"] == .2, "只支持已核实的第二铜层矩形地参考")
        rectangles.append(box)
    # 同层另有既有走线，_plate 会逐段检查地块与它们的净距，不能把该层当作整面地。
    # Field 不负责判断地铜的极性或禁区含义。两部分都必须通过独立验证，再使用这个视图。
    tracks = dict(board, fills=[], keepouts=[])
    field = Field(tracks, nets, None, ())
    plates, reference = _plate(field, rectangles, 15, "GND", tracks, .1)
    guard = inspect(tracks, outlines, margin_mil=margin_mil, neck_mil=neck_mil)
    check(guard["clear"], "保护区有器件、异网铜或时钟投影冲突")
    wanted = Counter((layer, flags, tuple(round(x, 2) for x in box))
                     for box in guard["boxes"] for layer, flags in ((2, (2,5)), (16, (5,))))
    actual = Counter()
    for obj in board["keepouts"]:
        box = rectangle(obj["source"])
        check(box and obj["net"] == "" and obj["width"] == .2, "晶振禁区轮廓不符")
        actual[obj["layer"], tuple(sorted(obj["rules"])), box] += 1
    check(wanted == actual, "实测保护区与当前器件范围、所在层或禁用类型不符")
    state = connectivity(board, nets)
    check(state["ok"], "计入地参考后存在未连通、未知铜或短路")
    zones = [Copper("保护区", "", field.active, b[:2], b[2:], rect=True) for b in guard["boxes"]]
    for obj in field.original:
        if obj.net in ("XI","XO") and not obj.pin:
            zones.append(replace(obj, layers=field.active, radius=obj.radius+margin_mil))
    return dict(board=tracks, guard=guard, reference=reference, plates=plates, zones=zones,
                matched=state["matched"], total=state["total"])
