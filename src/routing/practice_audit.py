"""从原始板与成板独立重建铜，核对新增图元的几何重数。此模块不操作编辑器。"""
from collections import Counter
from math import dist, fsum

from src.eda.client import Refusal, check
from src.geometry.contact import EPS, connectivity
from src.pcb.actions import MIL
from src.routing.practice_geometry import Field, kind


def _difference(old, new, label):
    ordered = {row["id"]: row for row in new}
    previous = {row["id"]: row for row in old}
    check(len(ordered) == len(new) and len(previous) == len(old), label+"标识重复")
    check(all(ordered.get(k) == row for k, row in previous.items()), "原"+label+"被修改或删除")
    added = [row for k, row in ordered.items() if k not in previous]
    check(all(s["locked"] is False for s in added), "新增"+label+"锁状态不符")
    return added


def _segment(line):
    return line["net"], line["layer"], line["width"], tuple(sorted((tuple(line["start"]), tuple(line["end"]))))


def _via(v):
    return v["net"], v["x"], v["y"], v["hole"], v["diameter"]


def _readback(before, after, nets, proposal, obstacles, routing_layers, width_mil, require_drc):
    check(type(require_drc) is bool, "请明确是否要求原生 DRC")
    for key in ("schema", "unit", "count", "rule", "frames", "padCount", "physical", "silk",
                "standalone", "arcs", "polylines", "keepouts", "fills", "pours", "poured"):
        check(before.get(key) == after.get(key), "成板原有属性改变 "+key)
    for key, identity in (("components", "ref"), ("layers", "id")):
        check(sorted(before[key], key=lambda r: r[identity]) == sorted(after[key], key=lambda r: r[identity]),
              "成板器件、焊盘或层发生变化 "+key)
    check(sorted(before["nets"]) == sorted(after["nets"]), "板上网络改变")
    lines = _difference(before["lines"], after["lines"], "线段")
    vias = _difference(before["vias"], after["vias"], "通孔")
    ops = proposal["ops"]
    check(type(ops) is list and len(ops) <= 350 and all(o["kind"] in ("line", "via") for o in ops), "提案越权")
    check(Counter(map(_segment, lines)) == Counter(_segment(o) for o in ops if o["kind"] == "line"),
          "新增线段的层、线宽、网络、端点或重数不符")
    check(Counter(map(_via, vias)) == Counter((o["net"], *o["at"], o["hole"], o["diameter"])
          for o in ops if o["kind"] == "via"), "新增通孔的位置、孔径或重数不符")
    actual = set(proposal["nets"])
    check(len(actual) == len(proposal["nets"]) and actual == {o["net"] for o in ops} <= set(nets), "实际改网范围不符")
    check(not any(s["net"] in actual and s["locked"] for s in before["lines"]+before["vias"]),
          "原网含锁定走线或孔")
    field = Field(after, nets, width_mil, obstacles)
    layers = field.layers if routing_layers is None else routing_layers
    check(layers and set(layers) <= field.active and all(s["layer"] in layers and
          s["width"] == field.width for s in lines), "新增走线超出层或线宽范围")
    for s in lines:
        dx, dy = (abs(x-y) for x, y in zip(s["start"], s["end"]))
        check(not dx or not dy or abs(dx-dy) <= EPS, "新增线段角度不符")
    check(all(v["hole"] == field.rule["hole"] and v["diameter"] == field.rule["diameter"]
              for v in vias), "新增通孔未使用工程规则值")
    added = {s["id"] for s in lines+vias}
    for obj in field.original:
        if obj.key in added:
            for block in field.blocks:
                check(obj.gap(block) >= field.gaps[kind(obj), "Track"], "新增图元违反分层禁行区 "+block.key)
    state = connectivity(after, nets)
    check(not state["unknown"] and not state["shorts"], "成板存在短路或未知铜")
    remaining = sorted(n for n, d in state["nets"].items() if not d["connected"])
    summary = proposal["summary"]
    selected = set(summary["selected"])
    check(actual <= selected <= set(nets), "所选网络不符")
    for n in actual:
        required = summary["targets"].get(n, nets[n])
        check(len(set(required)) >= 2 and set(required) <= set(nets[n]) and
              any(set(required) <= set(group) for group in state["nets"][n]["groups"]),
              "成板指定焊盘未连通 "+n)
    length = round(MIL*fsum(dist(s["start"], s["end"]) for s in lines), 6)
    check(summary["remaining"] == remaining and summary["tracks"] == len(lines)
          and summary["vias"] == len(vias) and summary["added_mm"] == length
          and summary["unselected"] == sorted(set(nets)-selected)
          and summary["complete"] is (not remaining and selected == set(nets) and not summary["failed"]),
          "成板独立复核与摘要不符")
    drc = after.get("drc") or {}
    native = drc.get("pass") is True and drc.get("issues") == [] and drc.get("groups") == []
    check(not require_drc or native, "成板原生 DRC 未提供或尚未通过")
    return dict(connected=state["matched"], total=state["total"], remaining=remaining,
                tracks=len(lines), vias=len(vias), added_mm=length, native_pass=native,
                complete=summary["complete"], scope="仅几何和所提供的读数，不含仿真或实物")


def validate_result(before, after, nets, proposal, *, obstacles=(), routing_layers=None,
                    width_mil=None, require_drc=True):
    """按调用者提供的原始规则检查成板；require_drc=False 只用于阶段几何读数。"""
    try:
        return _readback(before, after, nets, proposal, obstacles, routing_layers, width_mil, require_drc)
    except (ValueError, TypeError, KeyError, IndexError, ArithmeticError, AttributeError) as exc:
        raise Refusal(f"成板复核资料不完整，{exc}") from exc
