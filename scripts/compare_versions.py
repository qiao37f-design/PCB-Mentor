"""对照两个可信的本地源码版本。使用各自入口、新输出目录和相同教学参数。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    **{name: name for name in ("benchmark", "stm-check", "adc-check", "stack-check",
                                "indicator-check", "learn-demo", "knowledge", "model-check", "verify")},
    **{"path-" + name: "paths --example " + name
       for name in "break fixed clock cap moved four six stack led".split()},
    **{"revision-" + name: "revision --example " + name
       for name in "part move fault open copper".split()},
    "limit": "paths --example stack --max-mm 20 --min-width-mm .204 --max-vias 0",
    "scope": "revision --example part --only-parts D1 --min-width-mm .25400001",
    "lab": "lab --input examples/lab.json",
    "reject-width": "paths --example fixed --min-width-mm -1",
    "reject-missing": "revision",
    "reject-mixed": "revision --example part --before ignored",
}
# 在解析完成时截取注册项，不让成板命令进入客户端。
PROBE = """
import argparse, inspect, json, sys
import mentor
from src.pcb.indicator import full, layout
def forbid(*args, **kwargs):
    raise RuntimeError("离线注册检查不能创建客户端")
mentor.Client = forbid
parse = argparse.ArgumentParser.parse_args
def capture(parser):
    args = parse(parser)
    actions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
    print(json.dumps(dict(commands=sorted(actions[0].choices), strategy=getattr(args,'strategy','template'),
                          defaults=[inspect.signature(f).parameters['strategy'].default
                                    if 'strategy' in inspect.signature(f).parameters else 'template'
                                    for f in (full, layout)])))
    raise SystemExit()
argparse.ArgumentParser.parse_args = capture
sys.argv = ['mentor.py', 'indicator']
mentor.main()
"""
ROUTES = """
import json
from src.pcb.indicator import route, verify_routes, pins, xy, rules, load, HOME
result = {}
for name in ('2mA', '4mA'):
    sample = load(HOME / 'examples/case04' / (name + '.json'))
    board, spec = sample['board'], sample['spec']
    verify_routes(board, spec)
    result[name] = route(spec, {k: xy(p) for k,p in pins(board).items()}, rules(board)['width'])
print(json.dumps(result))
"""


def snapshot(root, *, json_lf=False):
    samples = {}
    for path in sorted((root / "examples").rglob("*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        if json_lf and path.suffix == ".json":
            # 早期 Windows 工作树保留 CRLF。只处理 JSON 行结束符，保留空白、精度、顺序等其余字节。
            data = data.replace(b"\r\n", b"\n")
        samples[path.relative_to(root).as_posix()] = hashlib.sha256(data).hexdigest()
    return samples


def verify_samples(base, current):
    old, new = snapshot(base), snapshot(current)
    if not old or old.keys() != new.keys():
        raise ValueError("两份 examples 目录中的样本清单不一致或为空")
    different = sorted(key for key in old if old[key] != new[key])
    if different and snapshot(base, json_lf=True) != snapshot(current, json_lf=True):
        raise ValueError("两份 examples 样板内容不同，请核对基准版本")
    return len(old), different


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def collect(root, stage):
    stage.mkdir()
    env = dict(os.environ, TMP=str(stage), TEMP=str(stage), TMPDIR=str(stage))
    env.pop("PCB_MENTOR_PROJECTS", None)
    env.pop("PYTHONPATH", None)
    results = {}
    commands = {k: ["mentor.py", "--out", str(stage / k), *v.split()] for k, v in CASES.items()}
    commands.update(cli=["-c", PROBE], routes=["-c", ROUTES], astra=["scripts/replay_astra.py"])
    for key, args in commands.items():
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", *args], cwd=root, env=env,
                              timeout=120, capture_output=True, encoding="utf8")
        (stage / (key + ".log")).write_text(proc.stdout + proc.stderr, encoding="utf8")
        denied = key.startswith("reject-")
        folder = stage / key
        if proc.returncode != (2 if denied else 0):
            raise ValueError(f"{stage.name}/{key} 退出码 {proc.returncode}，请查同名日志")
        if denied:
            if not proc.stderr.startswith("已停止，保留现场。") or folder.exists():
                raise ValueError(f"{key} 未在创建输出前拒绝")
            results[key] = proc.stderr.strip()
            continue
        if key == "astra":
            audit, = stage.glob("PCB-Mentor-astra-*/audit.json")
            results[key] = read(audit)
            continue
        # 入口先输出中文进度，最后才输出完整 JSON。
        lines = proc.stdout.splitlines()
        data = json.loads("\n".join(lines[next(i for i, s in enumerate(lines) if s.startswith("{")):]))
        if key == "verify":
            del data["replay_seconds"]
        if key == "lab":
            data = read(folder / "results.json")
        if key == "learn-demo":
            history = read(folder / "history.json")
            data.update(trace=history["trace"], change=history["change"])
        if "paths" in args:
            data.update(measurement=read(folder / "measurement.json"), paths=read(folder / "paths.json"))
        if "revision" in args:
            for side in ("before", "after"):
                data[side + "_reading"] = read(folder / (side + "-paths") / "measurement.json")
        results[key] = data
    (stage / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8")
    return results


def compare(old, new):
    # 新命令允许追加。其余字段保留类型、数组顺序及数字精度。
    added = sorted(set(new["cli"]["commands"]) - set(old["cli"]["commands"]))
    cli = dict(new["cli"], commands=[c for c in new["cli"]["commands"] if c not in added])
    current = dict(new, cli=cli)
    def encode(value):
        return json.dumps(value, sort_keys=True, allow_nan=False)
    changed = sorted(k for k in old.keys() | current.keys()
                     if k not in old or k not in current or encode(old[k]) != encode(current[k]))
    return dict(checked=len(old), added=added, changed=changed)


def compare_usb_upgrade(old, new):
    """保留原始差异，只允许在预览 7 后按登记次序追加五条 USB 课程规则。"""
    strict = compare(old, new)
    source = read(ROOT / "rules/engineering.json")
    expected = ["CLK-8041","USB-AC-8041","USB-PAIR-8041","USB-COURSE","EDA-TEAR"]
    baseline = ["NET-01","WIDTH-01","SILK-01","POWER-01","REF-01","DEC-01","XTAL-01"]
    if ([row["id"] for row in source] != baseline + expected or
            [row["id"] for row in old["knowledge"]["rules"]] != baseline or
            type(old["learn-demo"]["rules"]) is not int or old["learn-demo"]["rules"] != len(baseline)):
        raise ValueError("指定的升级对照仅限原七条及登记的五条规则")
    prior = dict(old, knowledge=dict(old["knowledge"], rules=old["knowledge"]["rules"]+source[len(baseline):]),
                 **{"learn-demo":dict(old["learn-demo"], rules=len(source))})
    result = compare(prior, new)
    result.update(raw_changed=strict["changed"], expected_rule_additions=expected)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path, help="已核实可信的旧版源码目录，将执行其中的 Python")
    parser.add_argument("--expect-usb-rules", action="store_true",
                        help="按预览 7 之后登记的五条 USB 课题知识及计数对照，保留原始差异")
    args = parser.parse_args()
    base = args.baseline.resolve()
    if base == ROOT or not (base / "mentor.py").is_file():
        parser.error("请指定另一份可信源码")
    try:
        samples, line_endings = verify_samples(base, ROOT)
    except ValueError as error:
        parser.error(str(error))
    (ROOT / "runs").mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="compat-", dir=ROOT / "runs"))
    print("本次独立目录", stage, flush=True)
    validator = compare_usb_upgrade if args.expect_usb_rules else compare
    result = validator(collect(base, stage / "old"), collect(ROOT, stage / "new"))
    result.update(samples=samples, newline_only=line_endings)
    (stage / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(result)
    return int(bool(result["changed"]))


if __name__ == "__main__":
    sys.exit(main())
