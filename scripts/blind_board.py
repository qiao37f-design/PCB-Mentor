"""本机盲画登记、收据封存与封存后对照。没有网络或编辑器调用。"""
import argparse
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
import json
from math import dist, fsum, isfinite
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eda.client import Refusal, check, plain, save

RUNS = ROOT / "runs"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _digest(data):
    return sha256(data).hexdigest()


def _unique(items):
    check(len(dict(items)) == len(items), "JSON 字段重复")
    return dict(items)


def _parse(data):
    obj = json.loads(data.decode("utf-8-sig"), object_pairs_hook=_unique)
    check(isinstance(obj, dict), "应为 JSON 对象")
    json.dumps(obj, allow_nan=False)
    return obj


def _local(path, *, new=False):
    # 在查询文件系统前排除 UNC、父级跳转和 Windows 备用数据流。
    p = Path(path)
    check(not str(path).startswith(("//", "\\\\")) and ".." not in p.parts
          and not any(":" in s for s in p.parts if s != p.anchor), "只接受本地 runs 内的路径")
    p = p if p.is_absolute() else ROOT / p
    check(p != RUNS and p.is_relative_to(RUNS) and plain(RUNS) == RUNS, "路径必须在本机项目 runs 子目录内")
    if new:
        check(plain(p.parent) == p.parent and not p.exists() and not p.is_symlink(),
              "输出须为现有目录下的新目录")
    else:
        check(plain(p) == p and (not p.is_file() or p.stat().st_nlink == 1), "禁止链接或非独立文件")
    return p


def _bytes(path):
    p = _local(path)
    check(p.is_file(), "需要独立文件")
    return p.read_bytes()


def _json(path):
    return _parse(_bytes(path))


def _url(value):
    check(isinstance(value, str) and not any(c.isspace() for c in value), "网址格式不符")
    u = urlsplit(value)
    check(u.scheme == "https" and u.hostname and not u.username and not u.password
          and not u.query and not u.fragment, "只登记无凭据、查询串或片段的公开 HTTPS 网址")


def _brief(data):
    fields = {"title", "objective", "layers", "sources", "constraints", "allowed_inputs", "criteria"}
    check(fields <= set(data) <= fields | {"inputs"}, "任务书字段缺失或未登记")
    check(type(data["layers"]) is int and 4 <= data["layers"] <= 8, "任务仅限 4 至 8 层")
    for key in ("constraints", "allowed_inputs", "criteria", "sources", "inputs"):
        values = data.get(key, [])
        check(isinstance(values, list) and (values or key in ("sources", "inputs"))
              and all(isinstance(v, str) and v.strip() for v in values) and len(set(values)) == len(values),
              "任务列表无效 " + key)
    check(all(isinstance(data[k], str) and data[k].strip() for k in ("title", "objective")), "请明确任务目标")
    for url in data["sources"]:
        _url(url)
    for value in data.get("inputs", []):
        check(not Path(value).anchor and Path(value).parts[0] == "runs", "输入文件用 runs 开头的相对路径")


def _write_record(folder, name, record):
    target = folder / (name + ".json")
    save(target, record)
    fingerprint = _digest(_bytes(target))
    with (folder / (name + ".sha256")).open("xb") as f:
        f.write((fingerprint + "\n").encode("ascii"))
    return fingerprint


def _record(folder, name, expected=None):
    data = _bytes(folder / (name + ".json"))
    fingerprint = _digest(data)
    check(_bytes(folder / (name + ".sha256")).strip() == fingerprint.encode()
          and (expected is None or fingerprint == expected), "登记或封存摘要不符")
    return _parse(data), fingerprint


def register(brief, out):
    data = _json(brief)
    _brief(data)
    inputs = {p: _digest(_bytes(p)) for p in data.get("inputs", [])}
    folder = _local(out, new=True)
    folder.mkdir()
    record = dict(schema=1, registered_at=_now(), brief=data, inputs=inputs,
                  location=_digest(folder.relative_to(ROOT).as_posix().encode()))
    fingerprint = _write_record(folder, "registration", record)
    return dict(registration_sha256=fingerprint, registered_at=record["registered_at"], layers=data["layers"])


REQUIRED = {"re-sch.json", "re-pcb.json", "tree.json", "events.jsonl", "design-hashes.json"}
OPTIONAL = {"source-hashes.json", "re-tree.json", "intent.json", "saved.json", "summary.json",
            "result.json", "operations.json", "receipt.json", "wire-result.json", "review.json",
            "before-sch.json", "before-pcb.json", "sch.json", "pcb.json"}
UNITS = {"layers": "count", "parts": "count", "pins": "count", "tracks": "count",
         "length": "mm", "vias": "count", "drc": "count"}


def _time(value):
    stamp = datetime.fromisoformat(value)
    check(stamp.tzinfo is not None, "回执时间缺少时区")
    return stamp


def _events(text, start):
    from src.eda.client import READS
    current = None
    closed = set()
    writes = []
    saved = reopened = False
    latest = start
    for line in text.splitlines():
        row = _parse(line.encode())
        at, action = _time(row["at"]), row["action"]
        check(latest <= at and not row.get("unconfirmed"), "时间倒置或写入状态未明")
        latest = at
        if action == "open":
            current_id = row["window"]
            check(current is None and current_id and current_id not in closed
                  and type(row["write"]) is bool, "会话身份重复或未关闭")
            current, writable, steps = current_id, row["write"], []
        elif action == "close":
            check(current and current == row["window"], "关闭回执不属于本次会话")
            if writable and "saveBoard" in steps:
                check(not saved and ("edit" in steps or "import" in steps), "重复写入或缺少实际改板")
                saved = True
            elif not writable and saved and all(k in steps for k in ("tree", "sch", "pcb")):
                reopened = True
            closed.add(current)
            current = None
        elif action in ("cold-read-timeout", "cold-bridge-not-ready", "seed-intent", "seed",
                        "reuse-empty", "netlist-partial", "original-checked", "sync"):
            continue
        else:
            check(current and current == row["window"], "操作缺少本次会话身份")
            if action not in READS:
                check(writable and not saved and action in ("new", "extraSheet", "place", "wire", "import",
                      "edit", "saveBoard") and action not in writes, "未知操作、重复写入或越权")
                writes.append(action)
            if row["received"] is not True:
                check(action == "env" and not writable, "操作缺少有效回执")
                continue
            steps.append(action)
    check(current is None and saved and reopened, "必须先保存关闭、独立重开读回并确认关闭")
    return latest


def _manifest(folder):
    # 逐层检查，发现链接时不进入其目标目录。
    result = {}
    def visit(p):
        for item in p.iterdir():
            _local(item)
            if item.is_dir():
                visit(item)
            else:
                result[item.relative_to(folder).as_posix()] = _digest(_bytes(item))
    visit(_local(folder))
    return result


def _capture(folder):
    folder = _local(folder)
    design = _local(folder / "design")
    entries = list(design.iterdir())
    check(len(entries) == 1, "阶段必须只有一个成品目录")
    project = _local(entries[0])
    manifest = _manifest(project)
    indexes = [p for p in manifest if p.lower().endswith(".eprj3")]
    check(len(indexes) == 1 and Path(indexes[0]).stem == project.name
          and _json(project / indexes[0])["name"] == project.name
          and any(k.lower().endswith(".epcb2") for k in manifest)
          and any(k.lower().endswith(".esch2") for k in manifest), "实际成品索引或图纸缺失")
    names = REQUIRED | ({p.name for p in folder.iterdir()} & OPTIONAL)
    files = {name: _bytes(folder/name).decode("utf8") for name in sorted(names)}
    check(_manifest(project) == manifest, "读取回执期间设计文件变化")
    return dict(project=project.name, actual=manifest, files=files)


def _metrics(board):
    check(board["unit"] == "mil" and type(board["count"]) is int and board["count"] > 0
          and len({v["id"] for v in board["layers"]}) == len(board["layers"]) == board["count"],
          "实际层数或板图单位未知")
    check(len({p["ref"] for p in board["components"]}) == len(board["components"])
          and all(p["ref"] for p in board["components"]), "器件身份重复或缺失")
    check(board["padCount"] == len(board.get("standalone", [])) +
          sum(len(c["pads"]) for c in board["components"]), "焊盘总数与实际读数矛盾")
    drc = board["drc"]
    check(type(drc["pass"]) is bool and sum(g["count"] for g in drc["groups"]) == len(drc["issues"]),
          "原生检查项数量无法核实")
    result = dict(layers=board["count"], parts=len(board["components"]), pins=board["padCount"],
                  vias=len(board["vias"]), drc=len(drc["issues"]))
    if not board["arcs"] and not board["polylines"]:
        result.update(tracks=len(board["lines"]),
                      length=round(.0254*fsum(dist(v["start"], v["end"]) for v in board["lines"]), 6))
    return result


def _physical(board):
    # 一个逻辑键可以拥有多个铜图元。只有图元 ID 可以作为逐孔核验的身份。
    physical = {}
    for c in [*board["components"], {"ref": None, "pads": board.get("standalone", [])}]:
        for pad in c["pads"]:
            uid = pad.get("id")
            check(isinstance(uid, str) and uid.strip() and uid not in physical, "实体焊盘图元标识缺失或重复")
            label = None if c["ref"] is None else c["ref"] + "." + pad["n"]
            if pad.get("layer") == 12:
                check(pad.get("drill"), "通孔焊盘缺少钻孔记录")
            physical[uid] = (label, pad["net"], bool(pad.get("drill")))
    check(len(physical) == board["padCount"], "实体焊盘数量与原生读数不符")
    return physical


def _network_report(sch, board, physical):
    from src.schematic.nets import extract, parse_pads
    counts = Counter(label for label, _, _ in physical.values() if label is not None)
    repeated = {k: v for k, v in counts.items() if v > 1}
    report = dict(logical_pins=len(counts), physical_pads=len(physical), repeated=repeated,
                  schematic_pads=False, board_pads=False, physical_membership=False, copper_verified=False)
    if repeated:
        report["review"] = "同号实体焊盘须逐一按图元标识检查每个物理孔的铜连通。网名一致不能证明连通。"
    try:
        nets = extract(sch["map"], "pins")
        rows = [(c["ref"] + "." + p["n"], p["net"]) for c in sch["map"] for p in c["pins"]]
        expected = dict(rows)
        check(nets and len(rows) == len(expected) and all(isinstance(v, str) for _,v in rows),
              "原理图逻辑引脚缺失或重复")
        report["physical_membership"] = (set(counts) == set(expected) and
            all(label is not None and net == expected[label] for label,net,_ in physical.values()))
    except (Refusal, KeyError, TypeError, AttributeError):
        return report
    # 两份 PADS 是逻辑导出，每个接网引脚在每份导出仍须恰好一次，不能对导出内容去重。
    for name, doc in (("schematic_pads", sch), ("board_pads", board)):
        try:
            report[name] = parse_pads(doc["pads"]) == nets
        except (Refusal, KeyError, TypeError, AttributeError):
            report[name] = False
    return report


def _inspect(registration, stages, stamp):
    _brief(registration["brief"])
    check(stages, "至少提供一个实机阶段")
    previous = None
    prior_pads = None
    # 现有编辑器日志只精确到秒。比较时保留同一秒内的任务。
    earliest = _time(registration["registered_at"]).replace(microsecond=0)
    for item in stages:
        files = item["files"]
        check(REQUIRED <= set(files) <= REQUIRED | OPTIONAL, "阶段回执清单不全")
        data = {name: _parse(text.encode()) for name, text in files.items() if name != "events.jsonl"}
        earliest = _events(files["events.jsonl"], earliest)
        disk = data["design-hashes.json"]
        check(item["actual"] == disk["saved"] == disk["reopened"], "成品文件与保存重开摘要不一致")
        origin = data.get("source-hashes.json")
        if origin is not None:
            check(origin["before"] == origin["after"] == origin["backup"], "原件或备份变化")
        tree, board, sch = data["tree.json"], data["re-pcb.json"], data["re-sch.json"]
        check(tree["ready"] is True and tree["version"] == board["editor"], "编辑器或图纸身份不符")
        identity = [item["project"], *(tree["context"][k] for k in ("sch", "sheet", "pcb"))]
        check(all(identity) and all(tree["context"][k] == data.get("re-tree.json", tree)["context"][k]
              for k in ("sch", "sheet", "pcb")), "重开图纸身份不一致")
        if previous:
            check(origin and previous == (identity, origin["before"]), "阶段并非前一成品的同源副本")
        previous = identity, item["actual"]
        metrics = _metrics(board)
        physical = _physical(board)
        # 导入、候选写入与重开均应保留所有实体，即使漏掉一孔后逻辑网表仍能完全一致。
        for name in ("pcb.json", "before-pcb.json", "saved.json"):
            if name in data:
                check(_physical(data[name]) == physical, "保存或重开前后焊盘身份、网络或钻孔发生变化")
        check(prior_pads is None or prior_pads == physical, "前后阶段焊盘身份、网络或钻孔发生变化")
        prior_pads = physical
    check(earliest <= _time(stamp), "成品回执时间晚于封存")
    issues = []
    if metrics["layers"] != registration["brief"]["layers"]:
        issues.append("成品层数不符")
    if not board["frames"]:
        issues.append("未读到板框")
    if not metrics["parts"] or not board["lines"]:
        issues.append("缺少器件或直线走线")
    if sch["drc"]:
        issues.append("原理图检查存在问题")
    if not board["drc"]["pass"] or metrics["drc"]:
        issues.append("原生 PCB 检查未通过")
    network = _network_report(sch, board, physical)
    if not all(network[key] for key in ("schematic_pads", "board_pads", "physical_membership")):
        issues.append("图纸、两份 PADS 或逐颗实体焊盘网络不一致或未能核实")
    return dict(metrics=metrics, network=network, hard_issues=issues, status="partial" if issues else "manual_review",
                pending=registration["brief"]["criteria"], stages=len(stages))


def _separate(out, sources):
    check(all(not out.is_relative_to(f) and not f.is_relative_to(out) for f in sources),
          "请分别使用独立目录")


def seal(registration, stage, out, registration_sha256=None):
    folder, target = _local(registration), _local(out, new=True)
    paths = [_local(p) for p in stage]
    _separate(target, [folder, *paths])
    for i, path in enumerate(paths):
        _separate(path, [folder, *paths[:i]])
    original, digest = _record(folder, "registration", registration_sha256)
    check(original["location"] == _digest(folder.relative_to(ROOT).as_posix().encode())
          and not (folder/"sealed.json").exists(), "登记目录被替换或已开始封存")
    check(original["inputs"] == {p: _digest(_bytes(p)) for p in original["brief"].get("inputs", [])},
          "已登记输入发生变化")
    stages = [_capture(path) for path in paths]
    at = _now()
    summary = _inspect(original, stages, at)
    check(stages == [_capture(path) for path in paths] and _record(folder, "registration")[1] == digest,
          "封存前回执或登记变化")
    # 先以独占方式占用本次登记。若中断须回读现场，不自动重试。
    target.mkdir()
    save(folder/"sealed.json", dict(registration_sha256=digest, started_at=at))
    raw = _bytes(folder/"registration.json").decode()
    check(_digest(raw.encode()) == digest, "登记内容变化，停止封存")
    record = dict(schema=1, sealed_at=at, registration=raw, registration_sha256=digest,
                  stages=stages, summary=summary)
    fingerprint = _write_record(target, "seal", record)
    return verify(target, fingerprint)


def _verified(seal, seal_sha256=None):
    folder = _local(seal)
    record, digest = _record(folder, "seal", seal_sha256)
    raw = record["registration"].encode()
    check(record["schema"] == 1 and _digest(raw) == record["registration_sha256"], "封存内的任务书不符")
    summary = _inspect(_parse(raw), record["stages"], record["sealed_at"])
    check(summary == record["summary"], "独立重算与封存摘要不符")
    return record, digest


def verify(seal, seal_sha256=None):
    record, digest = _verified(seal, seal_sha256)
    return dict(record["summary"], seal_sha256=digest, sealed_at=record["sealed_at"])


def _features(board, other, aligned):

    def components(b):
        return {c["ref"]: c for c in b["components"]}

    def part(c):
        return (c.get("supplier"), c.get("part"), c.get("footprint", {}).get("name"))

    def placement(c):
        return tuple(c[k] for k in ("x", "y", "rot", "layer"))

    def tracks(b):
        return Counter((s["net"], s["layer"], s["width"], tuple(sorted((tuple(s["start"]), tuple(s["end"])))))
                       for s in b["lines"])

    left, right = components(board), components(other)
    same = [ref for ref in sorted(left.keys() & right.keys()) if all(part(left[ref])) and
            part(left[ref]) == part(right[ref])]
    result = dict(matched_parts=same, placement=None, pin_networks=None, straight_segments=None)
    if same:
        a, b = [Counter((label,net) for label,net,_ in _physical(board_data).values()
                        if label and label.split(".", 1)[0] in same) for board_data in (board, other)]
        if a and b:
            result["pin_networks"] = dict(same_labels=sum((a & b).values()), own_only=sum((a-b).values()),
                                          reference_only=sum((b-a).values()))
    frame = lambda b: [v.get("source") for v in b["frames"]]
    if aligned and frame(board) == frame(other) and frame(board) and all(frame(board)):
        if same:
            result["placement"] = dict(matched=len(same),
                                       changed=[ref for ref in same if placement(left[ref]) != placement(right[ref])])
        a, b = tracks(board), tracks(other)
        if a and b:
            result["straight_segments"] = dict(common=sum((a & b).values()), own_only=sum((a-b).values()),
                                               reference_only=sum((b-a).values()))
    return result


def compare(seal, out, reference=None, seal_sha256=None):
    # 必须在读取甚至解析参考路径之前验证封存，避免无效封存触碰答案文件。
    record, digest = _verified(seal, seal_sha256)
    target = _local(out, new=True)
    _separate(target, [_local(seal)])
    board = _parse(record["stages"][-1]["files"]["re-pcb.json"].encode())
    mine = record["summary"]["metrics"]
    descriptor = _bytes(reference) if reference else None
    ref = _parse(descriptor) if descriptor is not None else {}
    check(set(ref) <= {"source", "measurements", "pcb", "same_frame"}, "参考记录字段不符")
    details, other_hash, source = None, None, ref.get("source")
    if ref:
        _url(source)
    if "pcb" in ref:
        check("measurements" not in ref and type(ref.get("same_frame", False)) is bool,
              "参考板和手工指标请分别核对")
        raw = _bytes(ref["pcb"])
        other_hash = _digest(raw)
        other = _parse(raw)
        values = {k: dict(value=v, unit=UNITS[k]) for k,v in _metrics(other).items()}
        details = _features(board, other, ref.get("same_frame", False))
    else:
        values = ref.get("measurements", {})
        check(isinstance(values, dict) and set(values) <= set(UNITS), "参考指标未登记")
    rows = {}
    for key, unit in UNITS.items():
        entry = values.get(key)
        status, delta = "缺少参考", None
        if entry is not None:
            check(type(entry) is dict and set(entry) == {"value", "unit"}, "参考指标需要数值与单位")
            value = entry["value"]
            check(type(value) in (int, float) and isfinite(value) and value >= 0
                  and (entry["unit"] != "count" or type(value) is int), "参考读数无效")
            if unit != entry["unit"]:
                status = "单位不一致"
            elif key not in mine:
                status = "自身读数不足"
            else:
                status, delta = "仅作差异对照", round(mine[key]-value, 6)
        rows[key] = dict(own=mine.get(key), unit=unit, reference=entry, delta=delta, status=status)
    usable = [k for k, v in rows.items() if v["delta"] is not None]
    report = dict(checked_at=_now(), seal_sha256=digest, source=source, reference_pcb_sha256=other_hash,
                  reference_json_sha256=_digest(descriptor) if descriptor is not None else None,
                  self_review=record["summary"], comparable=usable, measures=rows, details=details,
                  conclusion="只记录可比差异，验收仍待独立核对" if usable else "无可比参考，暂不判断")
    check(_verified(seal, digest)[1] == digest, "封存发生变化")
    target.mkdir()
    _write_record(target, "comparison", report)
    # 候选经验不写入模型或规则库，也不自动外发。
    save(target/"candidate-lesson.json", dict(status="待人工复核", seal_sha256=digest, source=source,
                                            differences=[k for k in usable if rows[k]["delta"] != 0],
                                            missing=[k for k in rows if k not in usable], adopted=False))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="action", required=True)
    register_cmd = commands.add_parser("register", allow_abbrev=False)
    register_cmd.add_argument("--brief", required=True)
    register_cmd.add_argument("--out", required=True)
    seal_cmd = commands.add_parser("seal", allow_abbrev=False)
    seal_cmd.add_argument("--registration", required=True)
    seal_cmd.add_argument("--registration-sha256")
    seal_cmd.add_argument("--stage", action="append", required=True)
    seal_cmd.add_argument("--out", required=True)
    verify_cmd = commands.add_parser("verify", allow_abbrev=False)
    verify_cmd.add_argument("--seal", required=True)
    verify_cmd.add_argument("--seal-sha256")
    compare_cmd = commands.add_parser("compare", allow_abbrev=False)
    compare_cmd.add_argument("--seal", required=True)
    compare_cmd.add_argument("--seal-sha256")
    compare_cmd.add_argument("--reference")
    compare_cmd.add_argument("--out", required=True)
    args = vars(parser.parse_args())
    try:
        result = {"register": register, "seal": seal, "verify": verify, "compare": compare}[args.pop("action")](**args)
    except (Refusal, OSError, ValueError, TypeError, KeyError, IndexError, AttributeError) as exc:
        parser.error(str(exc) if isinstance(exc, Refusal) else "输入或回执无效，请核对本机文件。")
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
