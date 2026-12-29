"""按顺序复验随源码提供的教学记录和样板。全程离线，不启动编辑器。"""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.accept import checked_page
from scripts.paired import read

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
)
LAB_FILES = {"pcb-lab.json", "results.json", "line.csv", "rf.csv", "supply.csv", "使用说明.txt", "index.html"}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def complete_file(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size, f"缺失或空文件 {path.name}")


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
    data = json.loads(log)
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
    except (ValueError, OSError, KeyError, TypeError, IndexError) as exc:
        row["error"] = f"{type(exc).__name__} {exc}"
    row["seconds"] = round(perf_counter() - start, 3)
    return row


def report(folder, rows):
    passed = sum(row["passed"] for row in rows)
    ok = [row["key"] for row in rows] == [k for k, _, _ in PLAN] and passed == len(PLAN) > 0
    data = dict(ok=ok, passed=passed, total=len(PLAN), steps=rows)
    lines = [f"# 本机离线复验　{passed}/{len(PLAN)} 项通过", "",
             "结果限于随包记录和教学样板。未启动编辑器，未验证实物。", ""]
    for row in rows:
        status = "通过" if row["passed"] else "未通过"
        lines.append(f"- {status}　[{row['title']}]({row['key']}/log.txt)　{row['seconds']} 秒　"
                     + (row["result"] or row["error"]))
    for name, body in (("summary.json", json.dumps(data, ensure_ascii=False, indent=2)),
                       ("README.md", "\n".join(lines))):
        tmp = folder / (name + ".tmp")
        tmp.write_text(body + "\n", encoding="utf8")
        tmp.replace(folder / name)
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
