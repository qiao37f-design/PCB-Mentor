"""在本机从样板几何绘制交互图。只输出已支持的教学图元，工程原文不会成为网页脚本。"""
from copy import deepcopy
from math import isclose
from src.eda.client import check, load
from src.eda.flow import HOME
from src.geometry.contact import rectangle
from src.inspection.controller import measure
from src.optimization.decoupling import terminal
from src.pcb.actions import by_ref, rules
from src.agent.tasks import QUESTIONS
from .models import instruction

SAMPLES = {
    "base": "01/base", "locked": "01/locked", "modified": "01/modified",
    "gap": "02/gap", "continuous": "02/continuous",
    "F3": "03/F3", "repair": "03/repair", "rejected": "03/rejected",
    "2mA": "04/2mA", "4mA": "04/4mA",
    "six": "05/six", "eight": "05/eight", "slot": "05/gap", "patch": "05/repair"
}


def sample(name):
    if name == "short":
        return load(HOME / "reports/model/capture165.json")
    return load(HOME / "examples" / ("case" + SAMPLES[name] + ".json"))


def view(b):
    check(len(b["frames"]) == 1 and not b["arcs"] and not b["pours"], "示意图不支持这组图元")
    lines = [dict(a=s["start"], b=s["end"], w=s["width"], layer=s["layer"], net=s["net"])
             for s in b["lines"]]
    vias = [dict(x=v["x"], y=v["y"], d=v["diameter"], hole=v["hole"], net=v["net"])
            for v in b["vias"]]
    pads, parts = [], []
    for c in b["components"]:
        terminals = []
        for p in c["pads"]:
            kind, w, h = p["shape"][:3]
            quarter = round(p["rot"] / 90)
            check(isclose(quarter * 90, p["rot"], abs_tol=0.001)
                  and kind in ("RECT", "OVAL", "ELLIPSE"), "焊盘图形超出预览范围")
            if quarter % 2:
                w, h = h, w
            pad = dict(x=p["x"], y=p["y"], w=w, h=h, n=p["n"], round=kind != "RECT",
                       drill=p["drill"][1] if p["drill"] else 0, net=p["net"], ref=c["ref"])
            pads.append(pad)
            terminals.append(pad)
        bounds = [min(p["x"]-p["w"]/2 for p in terminals), min(p["y"]-p["h"]/2 for p in terminals),
                  max(p["x"]+p["w"]/2 for p in terminals), max(p["y"]+p["h"]/2 for p in terminals)]
        parts.append(dict(x=c["x"], y=c["y"], ref=c["ref"], box=bounds, locked=c["locked"]))
    areas = [rectangle(f["source"]) for f in b["fills"] if f["net"] == "GND"]
    box = rectangle(b["frames"][0]["source"])
    check(box and all(areas), "板框或参考地投影未识别")
    return dict(box=box, lines=lines, pads=pads, vias=vias, parts=parts, areas=areas,
                layers=b["count"], nets=sorted(b["nets"]), editor=b["editor"])


def preview(data, plan):
    # 只在内存移动两个末段，再从变化后的几何独立测长。
    b = deepcopy(data["board"])
    target, chosen = plan["target"], plan["chosen"]
    dy = chosen["dy_mil"]
    for n in (".1", ".2"):
        line, field, _, _ = terminal(b, target + n)
        line[field][1] += dy
    c = by_ref(b)[target]
    c["y"] += dy
    for p in c["pads"]:
        p["y"] += dy
    actual = measure(b, data["spec"])["pairs"][target]
    check(actual["total_mm"] == chosen["predicted_mm"], "预览长度与候选不符")
    return view(b), actual


def catalog():
    boards = {}
    for key in [*SAMPLES, "short"]:
        board = sample(key)["board"]
        boards[key] = view(board)
        if key in ("2mA", "4mA"):
            # 和规划器相同的中心线退让值。图示不替代几何搜索。
            rule = rules(board)
            boards[key]["margin_mil"] = rule["width"]/2 + rule["clearance"]
    return dict(boards=boards,
                prompts={k: instruction(k) for k in QUESTIONS}, tasks=QUESTIONS)
