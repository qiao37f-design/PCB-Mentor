"""复核已关闭教学副本的匿名历史记录。直接运行只读取随包证据。"""
from copy import deepcopy
from hashlib import sha256
import json
from math import dist, fsum
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.eda.client import Refusal, check, plain, load
from src.eda.local_route import _check_after, _digest, _drills, _spec, dry_plan
from src.geometry.contact import line_box
from src.geometry.drill import matches_round
from src.pcb.actions import MIL, pins, policy, rules
from src.schematic.nets import parse_pads

FOLDER = ROOT / "reports/wires"
HASHES = {
    "single": "884ae5153c63d6fa333d468d58e2765702309e0941f474f5ee99e48d1c74d9c1",
    "multi": "a1adf95720ca2fc50d7e4684e7749bc9f6c620b0c578700ee005b390d05a506b",
    "boxes": "9c66019b4efb5bdb6c7ec4813137f77e2d7812f4f14181beddef3912a45321c7",
    "triple": "fe3adf913388f92c7e2ce131ac3609edd588fb15c32126a448c248b9c7136024",
    "channel": "c320158cf14640c868d0535f34d7a6758af8ab8dcdc798855dd00980b016be02",
}
STAGES = ("written", "saved", "reopened")


def _pick(data, fields):
    return {k: data[k] for k in fields.split()}


def _pads(text):
    # 导出头含图纸名称、时刻等。只留下原网表的网络与端点段，并核实未改变成员。
    lines = [s.strip() for s in text.splitlines() if s.strip() and not s.strip().startswith("*REMARK*")]
    result = "\n".join(lines[lines.index("*NET*"):])
    check(parse_pads(result) == parse_pads(text), "去标识后网表变化")
    return result


def _board(raw, alias):
    check(all(v["text"] in ("3V3", "GND", "PCB-MENTOR", "+", "-", "J1", "R1", "D1")
              for v in raw["silk"]) and raw["physical"] is None, "需单独审核丝印或物理层资料")
    b = deepcopy(raw)
    b["nets"] = sorted(raw["nets"])
    b["pads"] = _pads(raw["pads"])
    for c in b["components"]:
        c["footprint"] = _pick(c["footprint"], "name")
        c.pop("name", None)
        c["id"] = alias(c["id"])
        for p in c["pads"]:
            p["id"] = alias(p["id"])
    for obj in b["lines"] + b["frames"] + b["silk"]:
        obj["id"] = alias(obj["id"])
    for i, issue in enumerate(raw["drc"]["issues"]):
        row = _pick(issue, "group name kind rule")
        row["objects"] = [alias(key) for key in issue["objects"]]
        detail = _pick(issue["details"], "net errorType obj1Type position")
        row["details"] = dict(detail, obj1=alias(issue["details"]["obj1"]))
        b["drc"]["issues"][i] = row
    return b


def _retained(board):
    return _digest({k: v for k, v in board.items() if k not in ("lines", "drc")})


def _events(folder):
    # 用窗口分组而非会话标识保存完整动作顺序，保留冷启动失败而不把它计作改板。
    result, current = [], None
    for line in (folder / "events.jsonl").read_text(encoding="utf8").splitlines():
        row = json.loads(line)
        action = row["action"]
        if action.startswith("cold-"):
            check(current is None, "冷启动记录顺序异常")
            result.append(dict(cold=action))
            continue
        if action == "open":
            check(current is None and row["window"], "当前已有未关闭窗口")
            current = row["window"]
            result.append(dict(write=row["write"], steps=[]))
        check(current and (action == "sync" or row["window"] == current), "会话记录不匹配")
        check(not row.get("unconfirmed"), "存在未确认的写入")
        result[-1]["steps"].append(action + ("!" if row.get("received") is False else ""))
        if action == "close":
            current = None
    check(current is None, "有窗口未关闭")
    return result


def _read_hashes(preview, apply, proposal, result):
    digest = sha256((preview / "proposal.json").read_bytes()).hexdigest()
    mark = load(preview / "execution-started.json")
    check(digest == result["proposal_sha256"] == mark["proposal_sha256"]
          and mark["review_digest"] == result["review_digest"] == proposal["review_digest"],
          "实际批准文件与本轮回执不符")
    initial, original = [load(f / "source-hashes.json") for f in (preview, apply)]
    design = load(apply / "design-hashes.json")
    check(initial["before"] == initial["after"] == original["before"] == original["backup"] == original["after"]
          and _digest(original["before"]) == proposal["source_digest"] == result["source_digest"]
          and design["saved"] == design["reopened"], "源文件、备份或成品不一致")
    # 路径不是可公开数据。复算时仍可以比较每组文件摘要的重数。
    return dict(proposal=digest, review=mark["review_digest"],
                **{key: sorted(files.values()) for key, files in {**original, **design}.items()})


def collect(root):
    """仅供维护者在指定的已完结教学记录上提取，不从命令行传入任意工程。"""
    root = plain(root)
    case = {"wire52-live-a": "single", "wire52-multi-a": "multi", "wire52-boxes-a": "boxes",
            "wire54-triple-a": "triple", "preview7-f3-a":"channel"}.get(root.name)
    check(case and root.parent.name == "runs", "未登记的教学运行目录")
    complete = load(root / "completed.json")
    preview, apply = root / "preview", root / "apply"
    proposal, result = load(preview / "proposal.json"), load(apply / "wire-result.json")
    check(complete["source_unchanged"] is True and complete["connected"] == result["connected"]
          and proposal["summary"] == result["summary"], "验收与审批记录不一致")
    operations = load(apply / "operations.json")
    check(operations["review_digest"] == proposal["review_digest"] and operations["ops"] == proposal["ops"],
          "执行动作与批准文件不符")
    table = {}

    def alias(key):
        check(key, "空图元标识")
        return table.setdefault(key, f"g{len(table)+1:03}")

    original = load(apply / "before-pcb.json")
    board = _board(original, alias)
    sch = load(apply / "before-sch.json")
    for other in (load(preview / "sch.json"), load(apply / "re-sch.json")):
        check(dict(other, pads=_pads(other["pads"])) == dict(sch, pads=_pads(sch["pads"])), "原理图变化")
    sch["pads"] = _pads(sch["pads"])
    for part in sch["parts"]:
        part["id"] = alias(part["id"])
    stages, drills = {}, {}
    for stage, folder, filename, prefix in (
            ("preview", preview, "pcb", ""), ("before", apply, "before-pcb", "before-"),
            ("written", apply, "written", "written-"), ("saved", apply, "saved", "saved-"),
            ("reopened", apply, "re-pcb", "re-")):
        data = load(folder / (filename + ".json"))
        actual = _board(data, alias)
        index, = (folder / "design").glob("*/*.eprj3")
        _, rows = _drills(index, data)
        if case != "single":
            check(rows == load(folder / (prefix + "drills.json"))
                  and _digest(rows) == proposal["drill_digest"] == result["drill_digest"], "阶段钻孔证据变化")
        drills[stage] = rows
        if stage in STAGES:
            stages[stage] = dict(lines=actual["lines"], drc=actual["drc"], retained=_retained(actual))
        else:
            check(board == actual, "只读预览与写前读数不符")
    receipt = load(apply / "receipt.json")
    for row in receipt["results"]:
        row["id"] = alias(row["id"])
    sample = dict(case=case, sch=sch, board=board, drills=drills, stages=stages, receipt=receipt,
                  plan=_pick(proposal, "nets ops obstacles summary"), access=operations["access"],
                  hashes=_read_hashes(preview, apply, proposal, result),
                  events=dict(preview=_events(preview), apply=_events(apply)),
                  result=_pick(result, "stage verified accepted connected total drc nets"))
    verify_case(sample)
    return sample


def _check_events(events):
    for phase in ("preview", "apply"):
        windows = []
        for group in events[phase]:
            if "cold" in group:
                check(group["cold"] in ("cold-read-timeout", "cold-bridge-not-ready"), "未知冷启动动作")
                continue
            steps = group["steps"]
            if steps in (["open", "env", "close"], ["open", "env!", "close"]):
                check(group["write"] is False, "冷启动窗口取得写入权")
                continue
            start = 1
            while steps[start:start+1] == ["tree"]:
                start += 1
            check(start > 1 and steps[0] == "open", "窗口或工程树证据缺失")
            expected = ["openSCH", "sch", "openPCB", "pcb"]
            if group["write"] is True:
                expected += ["edit", "pcb", "saveBoard", "sync", "pcb"]
            check(steps[start:] == expected + ["close"], "动作存在重放、缺失或未关闭")
            windows.append(group["write"])
        check(windows == ([False] if phase == "preview" else [True, False]), "窗口或写入次数不符")


def _checked_board(board, proofs):
    checked = deepcopy(board)
    pads = pins(checked)
    holes = {label for label, pad in pads.items() if pad["drill"]}
    rows = proofs["before"]
    check(all(proofs[phase] == rows for phase in ("preview", *STAGES)), "阶段孔径证据不同")
    check(len(rows) == len(holes) and {r["pin"] for r in rows} == holes, "孔记录重复或缺少")
    for row in rows:
        pad = pads[row["pin"]]
        raw, lib = row["api_raw"], row["library_mil"]
        check(raw == pad["drill"] and raw[0] == "ROUND" and raw[1] == raw[2]
              and row["position_mil"] == [pad["x"], pad["y"]]
              and row["consistent"] is matches_round(raw, lib)
              and 0 < min(raw[1], lib) <= max(raw[1], lib) == row["checked_mil"] < min(pad["shape"][1:3]),
              "孔径、孔位或保守值不符")
        pad["drill"] = ["ROUND", row["checked_mil"], row["checked_mil"]]
    return checked


def verify_case(sample):
    case, raw, sch = sample["case"], sample["board"], sample["sch"]
    check(case in ("single", "multi", "boxes", "triple", "channel"), "未知样板")
    _check_events(sample["events"])
    h = sample["hashes"]
    check(h["before"] == h["after"] == h["backup"] and h["saved"] == h["reopened"]
          and h["before"] != h["saved"] and len(h["before"]) == len(h["saved"]) > 0
          and all(re.fullmatch("[a-f0-9]{64}", k) for k in [h["proposal"], h["review"], *h["before"], *h["saved"]]),
          "来源、备份或保存重开摘要不符")
    plan, receipt = sample["plan"], sample["receipt"]
    check(receipt["saved"] is True and len(receipt["results"]) == len(plan["ops"])
          and all(r["kind"] == "line" for r in receipt["results"])
          and sample["access"] == policy(raw, nets=plan["nets"], kinds=["line"]), "回执或操作范围不符")
    ids = [r["id"] for r in receipt["results"]]
    board = _checked_board(raw, sample["drills"])
    options = dict(assist=plan["summary"]["assist"], obstacles=plan["obstacles"])
    historical_version=case in {"single", "multi", "boxes", "triple"}
    replay = dry_plan(sch, board, _archive_v6=historical_version, **options)
    # 首次试验先读到 API 小孔。保留当时的精检次数，再独立重算保守孔径下的路线和次数。
    historical = dry_plan(sch, raw, _archive_v6=True, **options) if case == "single" else replay
    check(_digest(historical) == _digest(plan) and replay["ops"] == plan["ops"]
          and replay["nets"] == plan["nets"], "实测提案、精检统计或保守复算不一致")
    spec = _spec(sch, board)
    retained = _retained(raw)
    for stage in STAGES:
        snapshot = sample["stages"][stage]
        check(snapshot["retained"] == retained, "阶段物料、网络、板框或规则变化")
        actual = dict(board, lines=snapshot["lines"], drc=snapshot["drc"])
        physical = _check_after(board, actual, spec, replay, ids, _archive_v6=historical_version)
    result = sample["result"]
    check(result == dict(stage="reopened", verified=True, accepted=True, connected=physical["matched"],
                         total=physical["total"], drc=len(actual["drc"]["issues"]), nets=plan["nets"]),
          "验收结论与重开复算不一致")
    added = [s for s in actual["lines"] if s["id"] in ids]
    length = round(fsum(dist(s["start"], s["end"]) for s in added) * MIL, 6)
    gap = min((line_box(s["start"], s["end"], box) - s["width"]/2
               for s in added for box in plan["obstacles"]), default=None)
    need = rules(board)["clearance"]
    check((gap is None or gap >= need-1e-6) and length == plan["summary"]["added_mm"], "净距或实际长度不符")
    return dict(case=case, mode="历史实机记录的离线复算", added_mm=length, tracks=len(added),
                retained=len(board["lines"]), connected=physical["matched"], total=physical["total"],
                drc_before=len(board["drc"]["issues"]), drc=result["drc"], nets=result["nets"],
                required_mil=round(need, 6), gap_mil=None if gap is None else round(gap, 6),
                historical=plan["summary"], recalculated=replay["summary"])


def verify(folder=FOLDER):
    results = []
    for case, expected in HASHES.items():
        data = plain(folder / (case + ".json")).read_bytes()
        check(sha256(data).hexdigest() == expected, "匿名样板摘要变化 " + case)
        sample = json.loads(data)
        check(sample["case"] == case, "样板身份不符")
        results.append(verify_case(sample))
    check(results, "尚未登记实机样板")
    return results


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
