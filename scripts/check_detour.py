"""只读复算已关闭的教学板。用 --out 在新目录重绘走线对比，不需要 EDA。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eda.client import check, fresh_dir, load, plain, save
from src.inspection.case04 import assess
from src.pcb.actions import pins, rules, xy
from src.pcb.indicator import route
from src.pcb.indicator_search import minimum_gap
from src.reporting.indicator_search import render

FOLDER = ROOT / "reports/route_learning/reopened"
# 只登记已逐一复核过的自建记录。校验摘要不能代替重新验证具体的走线和规则。
HASHES = {
    "sample.json": "5e5645faf3dce0b10410b6939e28c5a508745aef3d27f943b974807db307a9b1",
    "export.json": "56accec42f92f98a605617cbffc0b60b3a54ab653ce7764843837b3ab00560c2",
    "detour.json": "52dfa0c2d1ab2e9d90540fe9ddd33062ceaada60910f9b32b5a4f3c9ba7dac9b",
    "board.png": "e984dc93562a676b9ce2bfe4bdd17d63b161703d7b7670470ccc679800917330",
}


def verify(folder=FOLDER, *, output=None):
    for name, digest in HASHES.items():
        item = plain(folder / name)
        check(sha256(item.read_bytes()).hexdigest() == digest, "样板记录未登记或已变更 " + name)
    sample, export, detour = (load(folder / name) for name in ("sample.json", "export.json", "detour.json"))
    board, placed, plan = sample["board"], detour["placed"], detour["readout"]
    check(plan["obstacles"] == [[278, -345, 320, -305]] and plan["current_ma"] == 2,
          "仅复核本次 2 mA 实机绕行样板")
    info = assess(sample, export, 2, detour=detour)
    for stage in (export["saved"], board):
        drc = stage["drc"]
        check(drc["pass"] is True and not drc["groups"] and not drc["issues"],
              "保存或重开的原生检查未通过")
    rule = rules(placed)
    gap = minimum_gap(board["lines"], plan["obstacles"])
    check(gap is not None and gap >= rule["clearance"], "最小净距不足")
    result = {
        "case": "Case 04 · 2 mA 教学板绕行", "mode": "已保存实机读数的离线复算",
        "editor": board["editor"], "ohms": info["ohms"], "connected": info["connected"],
        "native_issues": info["drc"], "tracks": len(board["lines"]), "vias": len(board["vias"]),
        "original_mm": plan["original"]["length_mm"], "original_conflicts": plan["original"]["conflicts"],
        "length_mm": info["length_mm"], "delta_mm": plan["delta_mm"], "bends": plan["proposed"]["bends"],
        "selected": plan["proposed"]["selected"], "gap_mil": round(gap, 6),
        "required_mil": rule["clearance"], "probe_pins": info["probe_pins"],
        "drill_mm": info["drill_mm"], "api_discrepancies": sorted(info["api_discrepancies"]),
    }
    baseline = route(sample["spec"], {k: xy(v) for k, v in pins(placed).items()}, rule["width"])
    with TemporaryDirectory(prefix="实机样板复算 ") as tmp:
        chart = Path(tmp) / "route-plan.html"
        render(chart, placed, baseline, detour["proposed"]["ops"], plan)
        if output is None:
            check(plain(folder / chart.name).read_bytes() == chart.read_bytes(), "走线对比页不符")
        else:
            target = fresh_dir(output)
            with (target / chart.name).open("xb") as stream:
                stream.write(chart.read_bytes())
            save(target / "verification.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--out", type=Path, help="可选，使用全新的空路径输出对比图和复核结果")
    args = parser.parse_args()
    try:
        print(json.dumps(verify(output=args.out), ensure_ascii=False))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError) as error:
        parser.error(str(error))
