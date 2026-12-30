"""按顺序复验随源码提供的教学记录和样板。全程离线，不启动编辑器。"""
import argparse
from base64 import b64decode
from datetime import datetime
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter, sleep

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.accept import checked_page
from scripts.paired import read, strict

# 原脚本中有两项仅打印面向人的消息。直接调用同一组函数，保留结构化结果。
PLAN = (
    ("accept", "单元测试和核心复算", ("scripts/accept.py",)),
    ("pair", "早期双模型记录", ("scripts/paired.py",)),
    ("guided", "教学提案逐题回放", ("scripts/replay_guided.py",)),
    ("revisions", "五组改版复算", ("-c", "import json; from scripts.replay_revisions import replay; print(json.dumps(replay()))")),
    ("guide", "公开图文手册", ("scripts/handbook.py", "{out}/guide.html")),
    ("compare", "换料范围和双版量测", ("mentor.py", "--out", "{out}", "revision", "--example", "part",
                                      "--only-parts", "D1", "--min-width-mm", ".25400001")),
    ("stack", "多层参考地对照", ("mentor.py", "--out", "{out}", "stack-check")),
    ("graphs", "路径穷举核对", ("-c", "import json; from scripts import path_crosscheck as p; "
                              "print(json.dumps([p.synthetic(), p.randomized(), p.snapshots()]))")),
    ("break", "断线样板", ("mentor.py", "--out", "{out}", "paths", "--example", "break")),
    ("fixed", "补线样板", ("mentor.py", "--out", "{out}", "paths", "--example", "fixed")),
    ("multi", "多层三项限值", ("mentor.py", "--out", "{out}", "paths", "--example", "stack",
                            "--max-mm", "20", "--min-width-mm", ".204", "--max-vias", "0")),
    ("lab", "两种程序复算教学参数", ("scripts/lab_crosscheck.py",)),
    ("astra", "新版同题首答回放", ("scripts/replay_astra.py",)),
    ("training", "生成信号和电源练习", ("mentor.py", "--out", "{out}", "lab", "--input", "examples/lab.json")),
    ("roundtrip", "重新载入并逐文件对照", ("-m", "src.lab", "--out", "{out}", "--input", "{training}/pcb-lab.json")),
    ("rank", "候选排序重训与盲测", ("scripts/train_routes.py", "--check", "--out", "{out}")),
    ("detour", "两层指示板绕行", ("mentor.py", "--out", "{out}", "indicator-plan", "--ma", "2",
                               "--obstacle", "278", "-345", "320", "-305")),
    ("reopened", "已重开指示板的绕行证据", ("scripts/check_detour.py", "--out", "{out}")),
    ("review", "逐题复盘与受阻方案", ("scripts/route_review.py", "--out", "{out}.html")),
    ("advisor", "已有板补线排序与分档", ("scripts/train_advisor.py", "--check", "--out", "{out}")),
    ("wire", "交错障碍的自动补线", ("mentor.py", "--out", "{out}", "wire", "--example", "break", "--assist",
                             "--obstacle", "288", "-694", "338", "-688", "--obstacle", "322", "-733", "599", "-727")),
    ("wires", "五次实机补线复算", ("scripts/verify_wires.py",)),
    ("bench", "预览 6 历史求解 108 题两模式复算", ("scripts/check_wire_bench.py", "--repeat", "1")),
    ("channels", "本地通道重训与逐题报告", ("scripts/train_hints.py", "--check", "--out", "{out}")),
    ("holdout", "独立 144 题双模式复算", ("scripts/holdout_channels.py", "--replay", "--detail")),
    ("demo", "双击体验页来源复核", ("scripts/demo_page.py", "--check")),
    ("changes", "受控改版双模型同题回放", ("scripts/replay_change.py", "--out", "{out}")),
    ("changed", "两次 STM32 局改重开回执", ("scripts/verify_agent_receipts.py",)),
)
LAB_FILES = {"pcb-lab.json", "results.json", "line.csv", "rf.csv", "supply.csv", "使用说明.txt", "index.html"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def complete_file(path):
    require(path.is_file() and not path.is_symlink() and path.resolve() == path and path.stat().st_size,
            f"缺失、链接或空文件 {path.name}")


def page(path):
    complete_file(path)
    html = path.read_text(encoding="utf8")
    require("<body" in html and html.rstrip().endswith("</html>"), f"{path.name} 页面不完整")
    return html


def accepted(log, stage, old):
    # 只接收当前子进程首行报告的独立目录，不能在 runs 里挑一个最近通过的旧报告。
    prefix = "本次独立目录 "
    first = log.splitlines()[0] if log else ""
    require(first.startswith(prefix), "没有收到本次验收目录")
    source = Path(first[len(prefix):])
    require(source.parent == ROOT / "runs" and source.name.startswith("verify-")
            and source not in old and source.resolve() == source, "验收目录不是本次新建")
    checked_page(source / "final")
    tests = (source / "tests.txt").read_text(encoding="utf8")
    match = re.search(r"^Ran ([1-9]\d*) tests? in [\d.]+s\s+OK\s*\Z", tests, re.M)
    require(match and not re.search(r"^Ran |^FAILED|^OK\b", tests[:match.start()], re.M),
            "未收集到测试、测试跳过或未全部通过")
    shutil.copyfile(source / "tests.txt", stage / "tests.txt")
    shutil.copytree(source / "final", stage / "final")
    total = read(stage / "final/summary.json")["passed"]
    return f"单测 {match[1]} 项，核心 {total} 组"


def receipts(key, stage):
    # 临时目录仅指向本阶段。空目录或多组输出均不可作为本轮唯一凭据。
    pattern = {"pair": "PCB-Mentor-pair-*/paired-report.json",
               "guided": "mentor-answers-*/audit.json", "astra": "PCB-Mentor-astra-*/audit.json"}[key]
    files = list(stage.glob(pattern))
    require(len(files) == 1, "未找到唯一一份本轮答卷复算记录")
    data = read(files[0])
    if key == "pair":
        require(data["matched"] is True and data["external_calls"] == 0, "旧答卷复算失败")
        groups = data["runs"]
    else:
        require(data["replay_external_calls"] == 0, "复算出现外部调用")
        groups = data["providers"] if key == "astra" else {"Google": data}
    require(set(groups) == ({"Google"} if key == "guided" else {"OpenAI", "Google"}), "提供方缺失")
    for group in groups.values():
        cases = group["cases"]
        require(set(cases) == {f"M{i:02}" for i in range(1, 7)}
                and len(cases) == group["matched"] == group.get("total", len(cases))
                and all(row["exit"] == 0 and row["matched"] is True and row["executed"] is False
                        and (key == "pair" or row["authorized"] is True) for row in cases.values()),
                "答卷缺题、未经授权、执行了修改或与基准不同")
    return f"{len(groups)} 份答卷各 6 题，未执行修改"


def measurement(out):
    page(out / "paths.html")
    view = read(out / "paths.json")
    row = read(out / "measurement.json")["initial"]
    require(view["nets"] and view["limits"] == row["limits"] and len(row["endpoints"]) == 2,
            "量测网络、端点或限值不全")
    return row


def compare(out):
    page(out / "report.html")
    revision = read(out / "revision.json")
    plan = revision["plan"]
    require(revision["verdict"] == "stop" and plan["unverified"] == ["D1"]
            and any(x.startswith("R1 ") for x in plan["unexpected"])
            and revision["narrow"] == [7, 7], "换料越界或窄线计数不符")
    for side in ("before", "after"):
        row = measurement(out / (side + "-paths"))
        require(row["net"] == "LED_A" and row["over"] == ["width"] and row["status"] == "stop"
                and row["limits"]["width"] == .25400001 and row["minimum_mm"] == .254,
                side + " 的网络或线宽边界错误")
    return "D1 计划外检出 R1 改动，改前改后各 7 段窄线"


def sample(key, out):
    row = measurement(out)
    if key == "multi":
        require(row["net"] == "VCC" and row["kind"] == "unique" and row["via_count"] == 1
                and row["status"] == "stop" and row["over"] == ["length", "width", "vias"], "未检出三项超限")
        return "VCC 长度、线宽、过孔数均超限"
    require(row["net"] == "BUS_B" and [(p["ref"], p["pin"]) for p in row["endpoints"]]
            == [("J1", "2"), ("R3", "2")], "断线、补线量测必须比较同一对端点")
    if key == "break":
        require(row["kind"] == "missing" and row["length_mm"] is None and row["status"] == "stop"
                and len(row["issues"]) == 2 and row["hint"]["distance"] == 2159000, "断线反例未复现")
        return "无完整中心线路径，原生违规 2 条"
    require(row["kind"] == "unique" and row["status"] == "info" and not row["issues"]
            and row["length_mm"] == 15.961577, "补线读数不符")
    return "平面中心线 15.961577 mm"


def lab_files(out, previous=None):
    require({p.name for p in out.iterdir()} == LAB_FILES, "练习文件集不完整")
    for name in sorted(LAB_FILES):
        complete_file(out / name)
        if previous:
            require((out / name).read_bytes() == (previous / name).read_bytes(), "重新载入后内容改变 " + name)
    page(out / "index.html")
    data = read(out / "results.json")
    require(read(ROOT / "examples/lab.json") == read(out / "pcb-lab.json") == data["inputs"]
            and data["line"]["arrivals"] and data["rf"]["samples"] and data["supply"]["samples"],
            "练习参数或计算结果缺失")
    return f"{len(LAB_FILES)} 份文件" + ("逐字节一致" if previous else "已生成")


def canonical(data):
    # Windows 文本文件允许不同换行，但 true、1 和 1.0 不能当作同一项证据。
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))


def outputs(out, expected):
    require(out.is_dir() and out.resolve() == out and {p.name for p in out.iterdir()} == set(expected),
            "本轮结果目录或文件集不符")
    for name in expected:
        complete_file(out / name)


def rank(out, log):
    files = ("route_rank.json", "tasks.json", "summary.json", "case04.json")
    outputs(out, files)
    model, tasks, summary, boards = data = [read(out / name) for name in files]
    for name, item in zip(files, data):
        base = ROOT / ("src/learning" if name == "route_rank.json" else "reports/route_learning")
        complete_file(base / name)
        require(canonical(item) == canonical(read(base / name)), "重训证据与随包记录不符 " + name)
    lines = log.splitlines()
    require(len(lines) == 3 and lines[0] == f"本次训练 {out}"
            and lines[2] == "重训参数、全部任务、留出统计和指示板对照均一致"
            and canonical(json.loads(lines[1], object_pairs_hook=strict)) == canonical(summary["heldout"]),
            "未收到本次重训核验或盲测统计不一致")
    training, first, blind = tasks["training"], tasks["testing"], tasks["blind"]
    require(len(model["weights"]) == len(model["features"]) == 5 and model["epochs"] == 60
            and model["pairs"] == summary["comparisons"] == sum(row["comparisons"] for row in training)
            and summary["train_tasks"] == len(training) == 64 and len(first) == len(blind) == 48
            and len({row["geometry"] for row in (*training, *first.values(), *blind.values())}) == 160,
            "参数、训练样本对数或留出数据划分不符")
    require(boards["2mA"] == boards["4mA"] and set(boards["2mA"]) == {"normal", "blocked", "wall"},
            "两份指示板对照缺失或几何发生变化")

    def solved(group, rows, method):
        # 从每题实际有解记录计数。训练过的排序单独统计，不能借用三策略合并成绩。
        n = sum(row["methods"][method]["cost"] is not None for row in rows.values())
        require(group["tasks"] == len(rows) and n == group["scores"][method]["solved"],
                "逐题成绩与汇总不符 " + method)
        return n

    initial = solved(summary["first"], first, "trained")
    trained, fixed, combined = (solved(summary["heldout"], blind, key)
                                for key in ("trained", "fixed", "combined"))
    return (f"{model['pairs']} 对，{model['epochs']} 轮，5 项权重一致。学习排序首轮 {initial}/{len(first)}，"
            f"盲测 {trained}/{len(blind)}，固定规则 {fixed}/{len(blind)}，三策略合并 {combined}/{len(blind)}")


def detour(out, log):
    from src.pcb.indicator_search import finish
    from src.routing.learned import validate_proposal
    from src.geometry.contact import line_box
    from src.pcb.actions import rules

    outputs(out, ("route-plan.html", "route-plan.json", "route-proposal.json"))
    result, proposal = read(out / "route-plan.json"), read(out / "route-proposal.json")
    header, _, body = log.replace("\r\n", "\n").partition("\n")
    require(header == f"本次输出 {out}" and canonical(json.loads(body, object_pairs_hook=strict)) == canonical(result),
            "预演输出目录或回执不符")
    box = [278., -345., 320., -305.]
    sample = read(ROOT / "examples/case04/2mA.json")
    board = sample["board"]
    baseline, board["lines"] = board["lines"], []
    board.pop("drc")
    # 以真实样板和固定障碍重算，不拿报告自己的坐标、长度或通过标记作依据。
    mm = validate_proposal(board, sample["spec"], proposal, obstacles=[box])
    clearance = rules(board)["clearance"]

    def conflicts(lines):
        return {s["net"] for s in lines if line_box(s["start"], s["end"], box) < s["width"]/2 + clearance}

    require(conflicts(baseline) == {"LED_A"} and not conflicts(proposal["ops"])
            and result["verified"] is False and result["stage"] == "preview"
            and result["original"]["conflicts"] == ["LED_A"] and result["proposed"]["length_mm"] == mm,
            "离线状态、原线冲突或绕行几何不符")
    # 同步核对人能看到的页面。避免 JSON 正确却配了其他电流或禁行区的旧图。
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        expected = finish(Path(temp), board, 2, baseline, proposal, [box])
        require(canonical(result) == canonical(expected), "绕行指标或报告说明与实际线段不符")
        require(page(out / "route-plan.html") == page(Path(temp) / "route-plan.html"), "绕行页面内容不符")
    before, after = result["original"], result["proposed"]
    return (f"2 mA 原线 LED_A 冲突，绕行后无冲突，{before['tracks']} → {after['tracks']} 段，"
            f"{before['length_mm']:.6f} → {mm:.6f} mm，选用 {after['selected']}。未写入工程")


def demo(log):
    from scripts.demo_page import BOARD, EXTRA, PAGES, WIRES, TRAINED

    path = ROOT / "双击体验.html"
    html = page(path)
    raw = path.read_bytes()
    require(log.splitlines() == [f"复核一致 {path.name} {len(raw)} {sha256(raw).hexdigest()}"],
            "体验页核验回执缺失或摘要不符")
    panels = re.findall(r'<iframe id="view-(\w+)"[^>]* srcdoc="([^"]*)"', html)
    require([(key, sha256(unescape(content).encode()).hexdigest()) for key, content in panels]
            == [(key, digest) for key, _, _, _, digest in PAGES] +
               [(key, digest) for key, _, _, digest in EXTRA] + [(key, digest) for key, _, digest in WIRES] + [("channels",TRAINED)], "体验页内的教学报告缺失或内容不符")
    images = re.findall(r'<img [^>]*src="data:image/png;base64,([^"]+)"', html)
    require(len(images) == 1 and sha256(b64decode(images[0],validate=True)).hexdigest() == BOARD,
            "体验页内的实机板图不一致")
    return f"改版图、两版量测、绕行、实机板图、五组补线与两种训练复盘一致，共 {len(raw)} 字节"


def evidence(key, stage, log, old):
    out = stage / "result"
    if key == "accept":
        return accepted(log, stage, old)
    if key in ("pair", "guided", "astra"):
        return receipts(key, stage)
    if key == "guide":
        count = len(read(ROOT / "docs/guide/pages.json"))
        ids = re.findall(r'<article id="p(\d+)"', page(out / "guide.html"))
        require(count and ids == list(map(str, range(1, count + 1))), "手册页数或顺序不符")
        return f"公开手册 {count} 页"
    if key == "compare":
        return compare(out)
    if key == "stack":
        page(out / "index.html")
        data = read(out / "summary.json")
        require(set(data["records"]) == {"six", "eight", "gap", "repair"}
                and data["contrast"]["repair_area_mm2"] > 0, "多层板缺少对照")
        return "六层、八层、缺口与补铜复算一致"
    if key in ("break", "fixed", "multi"):
        return sample(key, out)
    if key in ("training", "roundtrip"):
        return lab_files(out, stage.parent / "training/result" if key == "roundtrip" else None)
    if key == "rank":
        return rank(out, log)
    if key == "detour":
        return detour(out, log)
    if key == "advisor":
        outputs(out, ("route_advisor.json", "advisor.json"))
        params = read(out/"route_advisor.json")
        trials = read(out/"advisor.json")
        require(canonical(params) == canonical(read(ROOT/"src/learning/route_advisor.json"))
                and canonical(trials) == canonical(read(ROOT/"reports/route_learning/advisor.json")),
                "本次补线模型或逐题结果不一致")
        expected = {"samples": params["samples"], "pairs": params["pairs"]}
        for group, count in (("validation", 72), ("challenge", 96)):
            data = trials[group]
            require(data["tasks"] == len(data["rows"]) == count, "补线评估缺题")
            for mode in ("rules", "assist", "deployed"):
                values = [item[mode] for item in data["rows"]]
                summary = data["summary"][mode]
                require(summary["checks"] == sum(x["checks"] for x in values) and
                        summary["solved"] == sum(x["mm"] is not None for x in values), "精检计数与逐题记录不符")
            expected[group] = data["summary"]
        require(canonical(expected) == canonical(json.loads(log, object_pairs_hook=strict)), "重训摘要缺失或不一致")
        return "144 题重训，72 题验证，96 题挑战，保留重排前后的长度与成本"
    if key == "wire":
        first, _, body = log.partition("\n")
        info = read(out/"result.json")
        require(first.strip() == "本次输出 " + str(out) and canonical(info) == canonical(json.loads(body,object_pairs_hook=strict)),
                "补线样板输出目录或回执不符")
        boxes = [[288.,-694.,338.,-688.],[322.,-733.,599.,-727.]]
        from src.eda.local_route import dry_plan
        sample_data = read(ROOT/"examples/case03/F3.json")
        official = dry_plan(sample_data["sch"], sample_data["board"], assist=True, obstacles=boxes)
        require(canonical(read(out/"example.json")) == canonical(dict(official,stage="example",verified=False))
                and info["wire"] == "example" and info["wire_verified"] is False
                and info["wire_nets"] == ["BUS_B"] and info["wire_tracks"] == 5 and info["wire_mm"] == 3.682816
                and info["wire_maze_nodes"] == 0 and info["wire_channel_used"] is True
                and official["summary"]["channel"]["chosen"] > 0
                and info["wire_trim_mm"] == official["summary"]["channel"]["saved_mm"] > 0
                and info["wire_shortcuts"] == official["summary"]["channel"]["removed_bends"]
                and info["wire_ranked"] == official["summary"]["ranked"] > 0 and info["wire_obstacles"] == boxes
                and not info["report_errors"] and not (out/"proposal.json").exists(), "交错障碍预演或权限异常")
        require("未连接编辑器" in page(out/"route-plan.html")
                and read(out/"inspect/measurement.json")["initial"]["kind"] == "missing", "缺失原板量测或状态说明")
        page(out/"inspect/pinmap.html")
        return "BUS_B 双障碍学习建议整理后 5 段 3.682816 mm，原板仍断开"
    if key == "wires":
        from scripts.verify_wires import verify
        data = json.loads(log, object_pairs_hook=strict)
        require(canonical(data) == canonical(verify(ROOT/"reports/wires"))
                and len(data) == 5 and all(row["connected"] == row["total"] and row["drc"] == 0 for row in data),
                "实机补线复算缺例、未连或原生检查未通过")
        return "五组实机布线记录均核对原线、新增铜、孔径和重开回执"
    if key == "reopened":
        outputs(out, ("route-plan.html", "verification.json"))
        report = read(out / "verification.json")
        measured = ROOT / "reports/route_learning/reopened/route-plan.html"
        require(canonical(json.loads(log, object_pairs_hook=strict)) == canonical(report)
                and page(out / "route-plan.html") == page(measured)
                and report["connected"] == 3 and report["native_issues"] == report["vias"] == 0
                and report["length_mm"] == 15.860695 and report["tracks"] == 9
                and report["gap_mil"] == 6.7343 and report["required_mil"] == 4.0157
                and report["api_discrepancies"] == ["J1.1", "J1.2"]
                and report["drill_mm"] == [1.0, 1.0], "实机重开证据或报告不符")
        return "3 网连通，9 段一致，禁行区净距 6.7343 mil，2 孔接口读数待核对"
    if key == "review":
        from scripts.demo_page import EXTRA
        rendered = stage / "result.html"
        frozen = ROOT / "reports/route_learning/训练复盘.html"
        require(log.splitlines() == ["重训与 96 道留出和盲测题回放一致 result.html"]
                and page(rendered) == page(frozen)
                and sha256(rendered.read_bytes()).hexdigest() == dict((p[0],p[3]) for p in EXTRA)["learning"],
                "训练复盘页不一致")
        return "96 道题与登记页面一致"
    if key == "bench":
        data = json.loads(log,object_pairs_hook=strict)
        require(data["questions"] == 108 and data["rounds"] == 1 and
                set(data["results"]) == {"rules","assist"} and all(
                x["solved"]==96 and x["current_median_sum_ms"]>0 for x in data["results"].values())
                and data["results"]["rules"]["length_mm"]==644.841916
                and data["results"]["assist"]["length_mm"]==645.159924
                and data["recorded_comparison_ms"]=={"rules":{"baseline":6724.1695,"updated":5169.8878},
                    "assist":{"baseline":9737.3583,"updated":7578.5151}}, "冻结后测的结果或对照证据缺失")
        return "108 题分别按规则及辅助顺序重算，96 道成功、12 道阻断均保持一致"
    if key == "channels":
        from src.learning.channel_training import check_registered
        outputs(out,("candidate.json","validation.json","report.html"))
        raw = (out/"candidate.json").read_bytes()
        check_registered(raw)
        info, records = read(out/"candidate.json"), read(out/"validation.json")
        log_data = json.loads(log,object_pairs_hook=strict)
        require(log_data["sha256"] == sha256(raw).hexdigest() and info["pairs"] == log_data["pairs"] == 2117
                and info["train"]["tasks"] == 480 and len(records) == info["validation"]["tasks"] == 192
                and [v["id"] for v in records] == list(range(1,193)),"本机训练参数或逐题数量不符")
        for k, metric, expected in (("shortest","shortest_first",48),("learned","ranked_first",110)):
            require(sum(1 for v in records if v[k] and v[k]["ok"]) == info["validation"][metric] == expected,
                    "验证题的首选命中明细与摘要不符")
        saved = page(out/"report.html")
        details, = re.findall(r'<script id="data" type="application/json">(.*?)</script>', saved, re.S)
        require(canonical(json.loads(details,object_pairs_hook=strict)["items"]) == canonical(records),
                "逐题报告没有采用本次训练结果")
        return "480 题重训，192 题验证，首选通过 48 → 110，独立保存候选"
    if key == "holdout":
        from scripts.holdout_channels import verify
        data = json.loads(log,object_pairs_hook=strict)
        replay = data.pop("replay")
        known = verify()
        del known["replay"]
        require(canonical(data)==canonical(known) and data["questions"] == 144 and data["rounds"] == 3
                and replay == dict(solved=240,refused=48,channel=48,ranked=256,checks=110,cleanup_checks=673,fallback=3),
                "独立后测资料或当前两模式 288 次复算不完整")
        return "144 题各按当前规则和辅助重算一轮，每种模式完成 120 题，24 道封死均拒绝"
    if key == "demo":
        return demo(log)
    if key == "changes":
        data = read(out/"summary.json")
        require(data["source"] == read(ROOT/"reports/agent_change/answers.json")["commit"]
                and data["edits"] == data["model_requests"] == 0
                and set(data["results"]) == {"astra", "gemini"}, "缺少同版厂商记录或发生副作用")
        for vendor, rows in data["results"].items():
            require([v["key"] for v in rows] == ["t1","t2","t3","t4"] and
                    [v["movement"] for v in rows] == [144,None,None,85] and
                    [v["status"] for v in rows] == ["已预演","拒绝","澄清","已预演"],
                    "约束、锁定或澄清结果异常")
            for row in rows:
                result = read(out/vendor/row["key"]/"result.json")
                require(result["executed"] is False and result["status"] == row["status"], "回放状态不符")
        return "两家各四题，历史首答一致，未写入"
    data = json.loads(log, object_pairs_hook=strict)
    if key == "changed":
        from scripts.verify_agent_receipts import audit
        require(canonical(data) == canonical(audit()) and set(data) == {"104","144"} and
                all(r["connected"] == [9,9] and r["drc"] == [0,0] for r in data.values()),
                "两次独立实机回执复算不符")
        return "两次均 9/9，原生 0→0，分别缩短 7.3152 和 5.2832 mm"
    if key == "revisions":
        require(set(data) == {"move", "part", "fault", "copper", "open"}
                and data["open"]["verdict"] == "stop", "缺少改版样板或未检出反向断线")
        return "5 组，含反向断线"
    if key == "graphs":
        checks, counts, (boards, pairs) = data
        require(checks > 0 and boards > 0 and sum(pairs.values()) > 0
                and all(counts[k] > 0 for k in ("unique", "missing", "ambiguous")), "缺少路径反例")
        return f"随机图 {sum(counts.values())} 对，{boards} 份样板 {sum(pairs.values())} 对"
    require(key == "lab" and data["cases"] == data["with_peak"] + data["no_peak"]
            and all(data[k] > 0 for k in ("cases", "frequency_pairs", "rf_pairs", "arrival_pairs")),
            "教学计算缺少对照数据")
    return f"两种程序共核对 {data['cases']} 组"


def run_step(spec, folder):
    key, title, args = spec
    stage = folder / key
    row = dict(key=key, title=title, passed=False, result="", error="")
    start = perf_counter()
    try:
        stage.mkdir()
        old = set((ROOT / "runs").glob("verify-*")) if key == "accept" else set()
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONUTF8="1", PYTHONOPTIMIZE="0")
        if key in ("pair", "guided", "astra"):
            env.update(TMPDIR=str(stage), TEMP=str(stage), TMP=str(stage))
        cmd = [sys.executable, "-B", "-X", "utf8"] + [
            a.format(out=stage / "result", training=folder / "training/result") for a in args]
        with (stage / "log.txt").open("xb") as stream:
            if key == "lab":
                require(shutil.which("node"), "缺少 Node.js，请先检查 node 命令能否运行")
            result = subprocess.run(cmd, cwd=ROOT, env=env, stdin=subprocess.DEVNULL, stdout=stream,
                                    stderr=subprocess.STDOUT, timeout=900 if key == "accept" else 300)
        row["exit"] = result.returncode
        require(result.returncode == 0, f"命令退出码 {result.returncode}，请查看日志")
        log = (stage / "log.txt").read_text(encoding="utf8")
        row["result"] = evidence(key, stage, log, old)
        row["passed"] = True
    except subprocess.TimeoutExpired as exc:
        row["error"] = f"超过 {exc.timeout} 秒"
    except (ValueError, OSError, KeyError, TypeError, IndexError, RuntimeError, AttributeError, ImportError) as exc:
        row["error"] = f"{type(exc).__name__} {exc}"
    row["seconds"] = round(perf_counter() - start, 3)
    return row


def publish(path, body):
    """只重试本轮报告文件的原子改名。禁止因此重新运行任一项测试或 EDA 操作。"""
    tmp = path.with_name(path.name + ".tmp")
    payload = (body + "\n").encode("utf8")
    with tmp.open("xb") as stream:
        stream.write(payload)
    # Windows 上读者短暂持有不共享删除的句柄时无法替换。先回读，永久拒绝须保留两份现场。
    delays = iter((.04, .08, .16, .28, .48, .8, 1.2))
    while True:
        try:
            tmp.replace(path)
            return
        except PermissionError as exc:
            if getattr(exc, "winerror", None) not in (5, 32, 33):
                raise
            if not tmp.exists():
                if path.is_file() and not path.is_symlink() and path.read_bytes() == payload:
                    return
                raise
            wait = next(delays, None)
            if wait is None or tmp.is_symlink() or tmp.read_bytes() != payload:
                raise
            sleep(wait)


def report(folder, rows):
    rows = [row.copy() for row in rows]
    for row in rows:
        if not (row["passed"] is True and type(row.get("exit")) is int and row["exit"] == 0
                and row["result"] and not row["error"]):
            row.update(passed=False, result="", error=row["error"] or "本步回执不完整")
    passed = sum(row["passed"] for row in rows)
    ok = [row["key"] for row in rows] == [k for k, _, _ in PLAN] and passed == len(PLAN) > 0
    data = dict(ok=ok, passed=passed, total=len(PLAN), steps=rows)
    lines = [f"# 本机离线复验　{passed}/{len(PLAN)} 项通过", "",
             "结果限于随包记录和教学样板。未启动编辑器，未验证实物。", ""]
    for row in rows:
        status = "通过" if row["passed"] else "未通过"
        lines.append(f"- {status}　[{row['title']}]({row['key']}/log.txt)　{row['seconds']} 秒　"
                     + (row["result"] or row["error"]))
    for name, body in (("README.md", "\n".join(lines)),
                       ("summary.json", json.dumps(data, ensure_ascii=False, indent=2))):
        publish(folder / name, body)
    return ok


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    require(sys.version_info >= (3, 12), "请使用 Python 3.12 或更高版本")
    base = ROOT / "runs"
    require(not base.is_symlink() and not base.is_junction(), "输出目录不能为链接")
    base.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(dir=base, prefix=datetime.now().strftime("regression-%Y%m%d-%H%M%S-")))
    print("本次离线复验", folder, flush=True)
    rows = []
    ok = report(folder, rows)
    for i, step in enumerate(PLAN, 1):
        print(f"[{i}/{len(PLAN)}] {step[1]}", flush=True)
        row = run_step(step, folder)
        rows.append(row)
        ok = report(folder, rows)
        print("通过" if row["passed"] else "未通过", row["result"] or row["error"], flush=True)
    print("全部通过" if ok else "复验未通过", folder / "README.md")
    return 0 if ok else 2


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError) as err:
        sys.exit(f"无法完成复验。{err}")
