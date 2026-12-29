"""指示板布线的离线预演和写入门槛。只在明确选择搜索时加载规划器。"""
from collections import Counter
from copy import deepcopy
import math

from src.eda.client import Refusal, check, load, save
from src.eda.flow import HOME, check_parts
from src.geometry.contact import line_box
from src.routing.clearance import validate_copper
from src.schematic.indicator import parse, select
from .actions import MIL, pins, policy, rules, validate


def options(strategy, obstacles):
    check(strategy in ("template", "learned"), "未知的指示板布线策略")
    check(type(obstacles) in (tuple, list) and len(obstacles) <= 16, "最多提供 16 个禁行矩形")
    check(strategy == "learned" or not obstacles, "禁行区需要显式选择 learned 布线")
    if not obstacles:
        return []
    left, bottom, right, top = load(HOME / "examples/indicator.json")["mechanical"]["frame"]
    boxes = []
    for box in obstacles:
        check(type(box) in (list, tuple) and len(box) == 4 and
              all(type(v) is int or type(v) is float and math.isfinite(v) for v in box),
              "每个禁行区需要四个有限坐标，单位 mil")
        x, y, u, v = box
        check(left < x < u < right and bottom < y < v < top,
              "禁行区需在板框内部，左下坐标必须小于右上坐标")
        boxes.append(list(box))
    return boxes


def _planner():
    try:
        from src.routing import learned
    except ImportError as exc:
        raise Refusal("搜索组件不完整，已停止，未切换到固定方案") from exc
    return learned


def _length(lines):
    return round(MIL * math.fsum(math.dist(s["start"], s["end"]) for s in lines), 6)


def _conflicts(lines, boxes, clearance):
    return sorted({s["net"] for s in lines for rect in boxes
                   if line_box(s["start"], s["end"], rect) < s["width"]/2 + clearance - 1e-8})


def _geometry(lines):
    # 独立核对每段的几何和重数。规划器还会验证方向、次序和连通性。
    return Counter((s["net"], s["layer"], s["width"],
                    tuple(sorted((tuple(s["start"]), tuple(s["end"]))))) for s in lines)


def check_frame(prior, placed):
    def layers(board):
        return sorted((layer["id"], layer["type"], layer["locked"]) for layer in board["layers"])

    check(prior["rule"] == placed["rule"] and layers(prior) == layers(placed),
          "工程规则、铜层属性或锁定状态发生变化")
    check(len(placed["frames"]) == 1, "板框数量不符")
    frame = placed["frames"][0]
    check(frame["layer"] == 11 and frame["width"] == rules(prior)["width"] and
          frame["locked"] is False and frame["net"] == "", "板框层、线宽或属性与授权计划不符")


def _validate(board, spec, ops, boxes):
    measured = _planner().validate_reopened(board, spec, ops, obstacles=boxes)
    check(_geometry(board["lines"]) == _geometry(ops), "实布线段与承诺的端点、网络或线宽不符")
    check(not _conflicts(board["lines"], boxes, rules(board)["clearance"]), "走线与禁行区净距不足")
    check_parts(spec, board)
    validate_copper(board, spec)
    check(measured == _length(board["lines"]), "逐段重算长度不符")
    return measured


def propose(placed, spec, boxes):
    # 规划器只能提出顶层直线，标签、锁定和移动权限仍由原成板流程掌握。
    check(not placed["lines"], "搜索只接受置件完成、尚未布线的读数")
    check_parts(spec, placed)
    plan = _planner().plan(deepcopy(placed), deepcopy(spec), obstacles=deepcopy(boxes))
    check(isinstance(plan, dict) and isinstance(plan.get("summary"), dict) and "ops" in plan,
          "布线提案或摘要不完整")
    ops, summary = plan["ops"], plan["summary"]
    check(type(ops) is list and all(type(s) is dict and s.get("kind") == "line" and
          set(s) == {"kind", "net", "layer", "width", "start", "end"} and
          s["layer"] == 1 and s["width"] == rules(placed)["width"] for s in ops),
          "搜索提案超出顶层默认线宽的直线权限")
    validate(placed, ops, policy(placed, nets=spec["nets"], kinds=["line"]))
    simulated = dict(placed, lines=[dict(op, id=f"plan-{i}", locked=False) for i, op in enumerate(ops)])
    length = _validate(simulated, spec, ops, boxes)
    # 只在提出动作时重演一次，核对所有分值、排序和落选方案。重开后只核实已承诺的动作。
    check(_planner().validate_proposal(placed, spec, plan, obstacles=boxes) == length,
          "重算提案与实际动作不一致")
    for net in spec["nets"]:
        rows = [s for s in ops if s["net"] == net]
        metrics = summary["nets"][net]
        check(rows and metrics["points"] == [rows[0]["start"], *(s["end"] for s in rows)] and
              metrics["length_mm"] == _length(rows) and metrics["bends"] == len(rows)-1,
              "逐网布线读数与提案不一致 " + net)
    check(summary["length_mm"] == length and summary["tracks"] == len(ops) and
          set(summary["nets"]) == set(summary["candidates"]) == set(spec["nets"]),
          "搜索摘要与提案不一致")
    methods = summary["strategies"]
    chosen = methods[summary["selected"]]
    check(set(methods) == {"shortest", "fixed", "trained"} and
          chosen["length_mm"] == length and chosen["bends"] == summary["bends"] == len(ops)-len(spec["nets"]) and
          sum(item["examined"] for item in methods.values()) == summary["examined"] <= summary["budget"],
          "排序比较与布线结果不一致")
    return plan


def confirm(placed, actual, spec, plan, boxes):
    check_frame(placed, actual)
    check(placed["frames"] == actual["frames"] and pins(placed) == pins(actual),
          "置件后板框或焊盘发生变化，保留基准")
    length = _validate(actual, spec, plan["ops"], boxes)
    check(length == plan["summary"]["length_mm"], "读回长度偏离布线提案")
    return length


def _sample(current_ma, boxes):
    from src.inspection.case04 import assess

    check(type(current_ma) in (int, float) and current_ma in (2, 4), "离线样板仅有 2 或 4 mA")
    case = HOME / "examples/case04"
    name = f"{int(current_ma)}mA"
    sample = load(case / (name + ".json"))
    export = load(case / (name + "-export.json"))
    export["placement"] = load(case / (name + "-layout.json"))
    # 原验收器只验历史方案。清除旧线和原生 DRC 后才搜索，绝不借用原有通过结论。
    assess(sample, export, current_ma)
    placed = deepcopy(sample["board"])
    old = placed.pop("lines")
    placed["lines"] = []
    placed.pop("drc")
    return placed, old, propose(placed, sample["spec"], boxes)


def preflight(current_ma, *, obstacles=()):
    """实机创建前只排查已知无解条件。真实焊盘读回后必须重新计算。"""
    boxes = options("learned", obstacles)
    check(type(current_ma) in (int, float) and 0 < current_ma <= 4, "请先核对指示板电流上限")
    req = parse(load(HOME / "examples/indicator.json")["request"])
    req["limit_ma"] = current_ma
    _, selected = select(req)
    same_part = 2 if selected["ohm"] == 2000 else 4
    _sample(same_part, boxes)


def minimum_gap(lines, boxes):
    """从线中心到矩形的最短距离减去该段半线宽，单位 mil。"""
    return min((line_box(s["start"], s["end"], box) - s["width"]/2
                for s in lines for box in boxes), default=None)


def summarize(placed, current_ma, baseline, plan, boxes, *, reopened=False):
    summary = plan["summary"]
    original = dict(length_mm=_length(baseline), tracks=len(baseline),
                    bends=len(baseline) - len(summary["nets"]),
                    conflicts=_conflicts(baseline, boxes, rules(placed)["clearance"]))
    notes = ["固定 J1，保持器件位置、极性和原规则，只在顶层布直线，不使用过孔。"]
    if boxes:
        notes.append("禁行矩形是附加走线约束，不向工程写入图元，也不表示机械高度或实际元件。")
    if original["conflicts"]:
        notes.append("原路线不满足所加禁行区，仅作对照，不可直接采用。")
    notes.append("验收板保存重开后逐段比对，原理图、连通与原生检查通过。" if reopened else
                 "新方案只做几何与铜连接预检，未写入工程、未运行新方案的原生 DRC。")
    return dict(stage="reopened" if reopened else "preview", strategy="learned",
                  current_ma=current_ma, obstacles=boxes, original=original, proposed=summary,
                  delta_mm=round(summary["length_mm"] - original["length_mm"], 6),
                  notes=notes, report="route-plan.html", verified=reopened)


def finish(root, placed, current_ma, baseline, plan, boxes, *, reopened=False):
    from src.reporting.indicator_search import render
    result = summarize(placed, current_ma, baseline, plan, boxes, reopened=reopened)
    render(root / result["report"], placed, baseline, plan["ops"], result)
    save(root / "route-plan.json", result)
    return result


def preview(root, current_ma, *, obstacles=()):
    """输出目录由调用者独立新建。失败时上抛拒绝原因，不提供假定的替代路线。"""
    boxes = options("learned", obstacles)
    placed, old, plan = _sample(current_ma, boxes)
    save(root / "route-proposal.json", plan)
    return finish(root, placed, current_ma, old, plan, boxes)
