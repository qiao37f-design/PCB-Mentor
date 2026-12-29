"""在全离线编辑器的独立副本上，只新增经本轮审核的顶层走线。"""
from hashlib import sha256
import json
from math import isfinite
from pathlib import Path

from src.eda.client import Refusal, check, clone, load, manifest, plain, save
from src.eda.flow import describe, inspect_copy
from src.geometry.contact import connectivity, rectangle
from src.geometry.drill import file_view
from src.optimization.gate import signature
from src.pcb.actions import apply, candidate, policy, rules, validate
from src.schematic.nets import extract, parse_pads


def _digest(value):
    data = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return sha256(data.encode("utf8")).hexdigest()


def _positive(value):
    return type(value) in (int, float) and isfinite(value) and value > 0


def _rules(board):
    # 桥接器只返回线宽、间距和过孔。遇到额外规则集或分层例外不能只拿默认数字布线。
    rule = board["rule"]
    check(set(rule) == {"name", "track", "spacing", "via"} and rule["name"]
          and set(rule["track"]) == set(rule["spacing"])
          and set(rule["via"]) == {"viaSize"}, "未识别的布线规则集")
    active = []
    for key, track in rule["track"].items():
        spacing = rule["spacing"][key]
        check(track["editName"] == spacing["editName"] == key and track["unit"] == spacing["unit"] == "mm"
              and type(track["isSetDefault"]) is bool and track["isSetDefault"] is spacing["isSetDefault"]
              and set(track["form"]) == {"status", "data"} and track["form"]["status"] == 1
              and set(track["form"]["data"]) == {"1"} and set(spacing["tables"]) == {"1"}
              and spacing["status"] == 0 and spacing["tables"]["1"]["status"] == 1,
              "线宽和间距规则不匹配或存在分层例外")
        widths = track["form"]["data"]["1"]
        table = spacing["tables"]["1"]["content"]
        check(set(widths) == {"minValue", "maxValue", "defaultValue"}
              and all(_positive(x) for x in widths.values())
              and widths["minValue"] <= widths["defaultValue"] <= widths["maxValue"]
              and spacing["row"] == spacing["column"] + ["Hole"]
              and len(table) == len(spacing["row"])
              # 板框与自身没有间距单元，最后一行是钻孔对其他全部对象。
              and all(len(row) == (i if i >= len(table)-2 else i+1) and all(_positive(x) for x in row)
                      for i, row in enumerate(table)), "线宽或安全间距表不完整")
        if track["isSetDefault"]:
            active.append(key)
    via = rule["via"]["viaSize"]
    check(len(active) == 1 and via["isSetDefault"] is True and via["unit"] == "mm"
          and all(_positive(x) for x in via["form"].values()), "无法确认唯一活动规则")
    rules(board)


def _spec(sch, board):
    check(sch["drc"] == [], "原理图存在未处理的检查项")
    check(board["schema"] == 1 and board["unit"] == "mil" and board["count"] == 2
          and len(board["frames"]) == 1 and board["frames"][0]["layer"] == 11
          and rectangle(board["frames"][0]["source"]) is not None, "需要双层板与单一闭合矩形板框")
    _rules(board)
    nets = extract(sch["map"], "pins")
    check(nets and sorted(nets) == sorted(board["nets"]) and all(len(v) >= 2 for v in nets.values()),
          "只支持所有网络均有明确连接端点的小板")
    parts = []
    for component in board["components"]:
        part = dict(ref=component["ref"], name=component["part"], supplier=component["supplier"],
                    footprint=component["footprint"]["name"])
        check(all(isinstance(v, str) and v.strip() for v in part.values()), "物料、位号或封装不完整")
        parts.append(part)
    spec = dict(parts=sorted(parts, key=lambda part: part["ref"]), nets=nets)
    mapped = sorted((p["ref"], p["supplier"], p["part"], sorted(pin["n"] for pin in p["pins"]))
                    for p in sch["map"])
    symbols = sorted((p["ref"], p["supplier"], p["part"], sorted(pin["n"] for pin in p["pins"]))
                     for p in sch["parts"])
    pads = sorted((p["ref"], p["supplier"], p["part"], sorted(pin["n"] for pin in p["pads"]))
                  for p in board["components"])
    check(symbols == mapped == pads and sum(map(len, nets.values())) == board["padCount"]
          == sum(len(p["pads"]) for p in board["components"]), "器件引脚、网表与 PCB 焊盘未逐一对应")
    # describe 返回逐份比较结果，不能只以调用未报错作为通过依据。
    checks = describe(spec, sch, board)["checks"]
    check(all(c["ok"] for c in checks.values()), "原理图、导出网表或实际焊盘的网络不一致")
    return spec


def _targets(board, nets):
    physical = connectivity(board, nets)
    check(not physical["unknown"] and not physical["shorts"] and physical["total"] == len(nets),
          "存在不明铜图元、短路或未核对网络")
    broken = sorted(k for k, v in physical["nets"].items() if not v["connected"])
    drc = board["drc"]
    issues = drc["issues"]
    check(broken and drc["pass"] is False and issues and
          drc["groups"] == [dict(name="Connection Error", count=len(issues))],
          "未找到仅含未连接错误的待布线网络")
    objects = {p["id"]: p["net"] for c in board["components"] for p in c["pads"]}
    objects.update((line["id"], line["net"]) for line in board["lines"])
    for issue in issues:
        data = issue["details"]
        check(issue["group"] == "Connection Error" and issue["kind"] == data["errorType"] == "No Connection"
              and issue["name"] == data["net"] == objects.get(data["obj1"])
              and issue["objects"] == [data["obj1"]], "原生检查含断开以外的问题或对象身份不符")
    check(sorted({i["name"] for i in issues}) == broken, "原生未连接网络与实际铜连接不一致")
    return broken


def dry_plan(sch, board, *, assist=False, obstacles=(), _archive_v6=False):
    """历史读数也通过同一套入口检查，不产生写入资格。"""
    from src.routing.local_route import plan, replay_v6
    try:
        check(type(assist) is bool, "请选择明确的排序方式")
        nets = _spec(sch, board)["nets"]
        targets = _targets(board, nets)
        result = (replay_v6 if _archive_v6 else plan)(board, nets, assist=assist, obstacles=obstacles)
        ops = result["ops"]
        check(result["nets"] == targets and result["summary"]["assist"] is assist
              and result["summary"]["tracks"] == len(ops) and sorted({op["net"] for op in ops}) == targets
              and all(set(op) == {"kind", "net", "layer", "width", "start", "end"}
                      and op["kind"] == "line" and op["layer"] == 1 for op in ops),
              "提案只能为断开网络新增顶层线段")
        validate(board, ops, policy(board, nets=targets, kinds=["line"]))
        return result
    except (KeyError, TypeError, AttributeError, IndexError, ValueError, OverflowError) as exc:
        raise Refusal("图纸、规则或布线提案缺少可核验数据") from exc


def _start(cli, index):
    source = plain(index)
    out = plain(cli.output)
    check(source.is_file() and source.suffix.lower() == ".eprj3"
          and source.parent.name == source.stem == load(source).get("name"),
          "目录名、索引与工程身份不一致")
    check(out.is_dir() and not out.is_relative_to(source.parent) and not source.is_relative_to(out)
          and all(p.name == "events.jsonl" and plain(p).is_file() for p in out.iterdir()),
          "请在原工程之外使用独立的新输出目录")
    cli.check_closed(source)
    files = manifest(source.parent)
    types = [Path(name).suffix.lower() for name in files]
    check(set(types) <= {".eprj3", ".esch2", ".epcb2", ".ecfg", ".epan2"}
          and all(types.count(ext) == 1 for ext in (".eprj3", ".esch2", ".epcb2")),
          "仅支持单张原理图与单块 PCB 的独立目录工程，请检查附件和设计文件")
    return source, out, files


def _drawing(sch, board, tree):
    # 工程窗口可能更换临时项目标识。单个会话内由 bridge 核对它，跨副本核实三张图纸及原件摘要。
    context = tree["context"]
    check(tree["ready"] is True and tree["version"] == board["editor"]
          and all(context[k] for k in ("project", "pcb", "sch", "sheet")), "编辑器或工程图纸身份缺失")
    identity = {k: context[k] for k in ("pcb", "sch", "sheet")}
    return _digest([identity, tree["board"], _schematic(sch), _copper(board)])


def _schematic(sch):
    # PADS 的备注含导出时刻，改用完整端点集合比较。
    return [parse_pads(sch["pads"]), *[sorted(map(signature, sch[k])) for k in ("parts", "map", "wires")]]


def _copper(board):
    return {k: sorted(map(signature, v)) if isinstance(v, list) else v
            for k, v in board.items() if k not in ("pads", "drc")}


def _packages(index):
    # file_view 从 API 标成有孔的引脚出发。反查封装的每个焊盘，才能发现 API 漏孔、重号及偏心孔。
    docs = list(plain(index).parent.rglob("*.epcb2"))
    check(len(docs) == 1, "无法唯一确定封装来源")
    parts = {}
    pads = None
    with plain(docs[0]).open(encoding="utf-8-sig") as stream:
        for line in stream:
            if "||" not in line or not line.rstrip().endswith("|"):
                continue
            head, raw = line.rstrip()[:-1].split("||", 1)
            kind = json.loads(head)["type"]
            if kind == "DOCHEAD":
                doc = json.loads(raw)
                pads = None
                if doc["docType"] == "FOOTPRINT":
                    fp = doc["uuid"]
                    check(fp and fp not in parts, "封装来源重复或缺失")
                    parts[fp] = pads = {}
            elif kind == "PAD" and pads is not None:
                data = json.loads(raw)
                number = str(data["num"])
                check(number and number not in pads, "同一封装出现重复焊盘")
                pads[number] = data
    return parts


def _drills(index, board):
    try:
        packages = _packages(index)
        checked, readings = file_view(index, board)
        records = {r["pin"]: r for r in readings}
        check(len(records) == len(readings), "引脚孔径记录重复")
        seen = set()
        for part, copy in zip(board["components"], checked["components"], strict=True):
            fp = part["footprint"]["uuid"]
            pads = packages[fp]
            check(set(pads) == {p["n"] for p in part["pads"]}, "封装与编辑器引脚不完全对应")
            for pin, target in zip(part["pads"], copy["pads"], strict=True):
                label = part["ref"] + "." + pin["n"]
                original = pin["drill"]
                data = pads[pin["n"]]
                hole = data["hole"]
                if original is None and hole is None:
                    check(pin["layer"] == data["layerId"] == 1, "非顶层焊盘缺少钻孔信息")
                    continue
                check(pin["layer"] == data["layerId"] == 12 and pin["plated"] is data["plated"] is True
                      and data["padOffsetX"] == data["padOffsetY"] == 0
                      and isinstance(original, list) and len(original) == 3 and original[0] == "ROUND"
                      and all(_positive(x) for x in original[1:]) and original[1] == original[2]
                      and hole and hole["holeType"] == "ROUND" and _positive(hole["width"])
                      and _positive(hole["height"]) and hole["width"] == hole["height"],
                      "无法确认两份同心金属化圆孔读数 " + label)
                row = records[label]
                diameter = max(original[1], hole["width"])
                shape = data["defaultPad"]
                check(row["api_raw"] == original and row["library_mil"] == hole["width"]
                      and target["drill"] == ["ROUND", hole["width"], hole["height"]]
                      and diameter < min(*pin["shape"][1:3], shape["width"], shape["height"])
                      and tuple(row["position_mil"]) not in seen, "孔重叠、越出焊盘或复核不一致 " + label)
                seen.add(tuple(row["position_mil"]))
                row["checked_mil"] = diameter
                target["drill"] = ["ROUND", diameter, diameter]
        check(len(seen) == len(readings), "存在未能对应的钻孔")
        return checked, sorted(readings, key=lambda row: row["pin"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise Refusal("无法从独立副本唯一核对全部封装孔，停止布线") from exc


def _notes(drills):
    return [f"{r['pin']} 接口 {r['api_raw'][1]} mil，封装 {r['library_mil']} mil，"
            f"按较大孔径 {r['checked_mil']} mil 检查。制板前另核钻孔表。"
            for r in drills if r["api_raw"][1] != r["library_mil"]]


def _review(source, files, tree, sch, board, plan, folder, drills):
    data = dict(plan, stage="preview", verified=False, total=len(board["nets"]),
                drc=len(board["drc"]["issues"]), source_digest=_digest(files),
                origin=_digest(str(source)), preview_folder=_digest(str(folder)),
                drawing_digest=_drawing(sch, board, tree), drill_digest=_digest(drills), drill_notes=_notes(drills))
    return dict(data, review_digest=_digest(data))


def preview(cli, index, *, assist=False, obstacles=()):
    source, out, files = _start(cli, index)
    inspect_copy(cli, source)
    sch, board = load(out / "sch.json"), load(out / "pcb.json")
    checked, drills = _drills(out / "design" / source.stem / source.name, board)
    save(out / "drills.json", drills)
    plan = dry_plan(sch, checked, assist=assist, obstacles=obstacles)
    data = _review(source, files, load(out / "tree.json"), sch, board, plan, out, drills)
    cli.check_closed(source)
    check(files == manifest(source.parent) == load(out / "source-hashes.json")["before"]
          == manifest(out / "design" / source.stem), "只读检查期间原件或副本发生变化")
    save(out / "proposal.json", data)
    return data


def _unique(pairs):
    check(len(dict(pairs)) == len(pairs), "审批记录出现重复字段")
    return dict(pairs)


def _approval(approved, expected, source, out, files):
    try:
        path = plain(approved)
        check(path.is_file() and path.name == "proposal.json" and path.stat().st_size <= 1024 * 1024
              and not path.is_relative_to(source.parent) and not path.is_relative_to(out),
              "请提供上一次预览保存的独立审批文件")
        raw = path.read_bytes()
        digest = sha256(raw).hexdigest()
        check(expected is None or digest == expected, "确认后提案文件发生变化，请重新审阅")
        envelope = json.loads(raw, object_pairs_hook=_unique)
        previous = envelope.pop("review_digest")
        check(previous == _digest(envelope) and envelope["source_digest"] == _digest(files)
              and envelope["preview_folder"] == _digest(str(path.parent))
              and type(envelope["summary"]["assist"]) is bool and isinstance(envelope["obstacles"], list)
              and envelope["origin"] == _digest(str(source)) and envelope["verified"] is False
              and envelope["stage"] == "preview", "提案或原工程已变化，请重新预览")
        # 审批必须来自完整预览，独立拷贝一份 JSON 不能成为第二次执行许可。
        folder = path.parent
        check("drill_digest" in envelope and _digest(load(plain(folder / "drills.json"))) == envelope["drill_digest"],
              "缺少有效封装孔径复核记录，请重新预览")
        sch, board = load(plain(folder / "sch.json")), load(plain(folder / "pcb.json"))
        tree, hashes = load(plain(folder / "tree.json")), load(plain(folder / "source-hashes.json"))
        check(hashes["before"] == hashes["after"] == files
              and _drawing(sch, board, tree) == envelope["drawing_digest"], "预览来源记录与审批不符")
        return path, digest, previous, envelope, _spec(sch, board)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        raise Refusal("请提供上次完整预览生成的审批文件") from exc


def _check_after(before, actual, spec, plan, receipts, *, _archive_v6=False):
    from src.routing.local_route import validate_result
    nets = spec["nets"]
    check(sorted(actual["nets"]) == sorted(nets) and parse_pads(actual["pads"]) == nets
          and extract(actual["components"], "pads") == nets, "写后全量网表不一致")
    check(actual["drc"]["pass"] is True and actual["drc"]["issues"] == actual["drc"]["groups"] == [],
          "写后原生检查未通过")
    old = {x["id"] for x in before["lines"]}
    added = [x for x in actual["lines"] if x["id"] not in old]
    check(len(added) == len(receipts) and {x["id"] for x in added} == set(receipts),
          "写入回执和新增走线身份不一致")
    if _archive_v6:
        from src.routing.local_route import _verify
        _verify(before, actual, nets, plan, plan["obstacles"], archive=True)
    else:
        validate_result(before, actual, nets, plan, obstacles=plan["obstacles"])
    physical = connectivity(actual, nets)
    check(physical["ok"] and physical["matched"] == len(nets), "重算实际铜连接未通过")
    return physical


def execute(cli, index, approved, *, proposal_sha256=None):
    source, out, files = _start(cli, index)
    path, digest, review, envelope, spec = _approval(approved, proposal_sha256, source, out, files)
    marker = path.parent / "execution-started.json"
    check(not marker.exists(), "此提案已经进入写入流程，请先回读原任务，禁止重发")
    receipts = []
    plan = {}
    before = None

    def checked_board(index, raw, prefix):
        checked, drills = _drills(index, raw)
        save(out / (prefix + "-drills.json"), drills)
        check(_digest(drills) == envelope["drill_digest"], "原始钻孔读数或封装孔变化，停止交付")
        return checked, drills

    def build(win, board, root):
        nonlocal before
        sch = load(root / "before-sch.json")
        check(spec == _spec(sch, board), "写前器件或网络变化")
        before, drills = checked_board(win.index, board, "before")
        plan.update(dry_plan(sch, before, assist=envelope["summary"]["assist"], obstacles=envelope["obstacles"]))
        current = _review(source, files, load(root / "tree.json"), sch, board, plan, path.parent, drills)
        check(review == current["review_digest"], "重新生成的走线、规则或图纸与批准内容不同")
        access = policy(board, nets=plan["nets"], kinds=["line"])
        save(root / "operations.json", dict(review_digest=review, access=access, ops=plan["ops"]))
        cli.check_closed(source)
        check(manifest(source.parent) == files and plain(path) == path and sha256(path.read_bytes()).hexdigest() == digest,
              "写前原工程或已审文件变化")
        # 排他创建，写入超时或进程中断也保留标记，不能用原审批再次尝试。
        try:
            save(marker, dict(review_digest=review, proposal_sha256=digest))
        except FileExistsError as exc:
            raise Refusal("此提案已开始执行，禁止重复写入") from exc
        receipt = apply(win, board, plan["ops"], access)
        save(root / "receipt.json", receipt)
        check(receipt["saved"] is True and all(r["kind"] == "line" and r["id"] for r in receipt["results"]),
              "未确认本次走线写入，请先回读")
        receipts.extend(r["id"] for r in receipt["results"])
        actual = win.step("pcb")
        save(root / "written.json", actual)
        written, _ = checked_board(win.index, actual, "written")
        _check_after(before, written, spec, plan, receipts)

    design, reopened = candidate(cli, source, spec, build, expected_source=files)
    # candidate 已逐文件核对保存与重开后的副本字节相同，分别用各次 API 原值复核同一份封装。
    saved, _ = checked_board(design, load(out / "saved.json"), "saved")
    reopened, _ = checked_board(design, reopened, "re")
    schematic = load(out / "re-sch.json")
    check(_schematic(schematic) == _schematic(load(out / "before-sch.json"))
          and _spec(schematic, reopened) == spec, "保存重开后原理图或物料发生变化")
    _check_after(before, saved, spec, plan, receipts)
    physical = _check_after(before, reopened, spec, plan, receipts)
    cli.check_closed(source)
    cli.check_closed(design)
    checks = load(out / "design-hashes.json")
    check(checks["saved"] == checks["reopened"] == manifest(design.parent)
          and files == manifest(source.parent) == manifest(out / "backup" / source.stem),
          "成品、备份或原件摘要核查失败")
    editable = clone(design, out / "editable" / source.stem)
    check(manifest(editable.parent) == checks["reopened"] and files == manifest(source.parent),
          "交付副本或源工程发生变化")
    result = dict(stage="reopened", verified=True, accepted=True, nets=plan["nets"], summary=plan["summary"],
                  connected=physical["matched"], total=physical["total"], drc=len(reopened["drc"]["issues"]),
                  source_digest=envelope["source_digest"], review_digest=review, proposal_sha256=digest,
                  drill_digest=envelope["drill_digest"], drill_notes=envelope["drill_notes"],
                  editable=editable.relative_to(out).as_posix())
    save(out / "wire-result.json", result)
    return result
