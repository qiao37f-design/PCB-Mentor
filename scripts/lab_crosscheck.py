"""在开发机用 Node.js 和 Python 对照两套独立实现。不连接编辑器。"""
import json
import math
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.lab.model import read, evaluate, validate
from src.lab.supply import impedance

BROWSER = ROOT / "src/lab/web/solve.js"
COMPARE = """
const {waves,standing,profile,impedanceAt}=require(process.argv[1]);
const inputs=JSON.parse(require("fs").readFileSync(0,"utf8"));
process.stdout.write(JSON.stringify(inputs.map(p=>{
    const {peak,first_hz,second_hz}=profile(p.supply);
    const curve=Array.from({length:101},(_,i)=>impedanceAt(p.supply,10**(4+i*.05)));
    const wave=waves(p.line);
    return {wave,rf:standing(wave.port.gamma),curve,first_hz,second_hz,peak};
})));
"""


def cases():
    yield read()
    for rs in [0, 50, 10000]:
        for rl in ["open", 0, 1, 50, 150]:
            d = read()
            d["line"].update(load_ohm=rl, source_ohm=rs)
            yield validate(d)
    for load in [.000001, 499.999999, 500.000001, 10000]:
        d = read()
        d["line"].update(z0_ohm=500, load_ohm=load, source_ohm=.000001)
        yield validate(d)
    for resistance in [.1, 250, 10000]:
        d = read()
        d["supply"]["first"]["esr_mohm"] = .1
        d["supply"]["second"]["esr_mohm"] = resistance
        yield validate(d)
    d = read()
    d["supply"]["second"] = d["supply"]["first"]
    yield d
    rnd = random.Random(41078)
    for _ in range(180):
        d = read()
        d["line"].update(step_v=rnd.randint(1, 5000)/1000, z0_ohm=rnd.randint(1, 500),
                         source_ohm=rnd.randint(0, 2000), load_ohm=rnd.randint(0, 9000),
                         delay_ns=rnd.randint(1, 50000)/1000)
        d["supply"].update(feed_mohm=rnd.randint(1, 1500)/10, feed_nh=rnd.randint(1, 10000)/100)
        for cap in ("first", "second"):
            d["supply"][cap].update(cap_nf=round(10**rnd.uniform(-2.5, 4.5), 6),
                                    esr_mohm=round(10**rnd.uniform(-1, 3.7), 6),
                                    esl_nh=round(10**rnd.uniform(-2, 1.8), 6))
        yield validate(d)


def compare():
    samples = list(cases())
    cmd = subprocess.run(["node", "-e", COMPARE, str(BROWSER)], input=json.dumps(samples),
                         encoding="utf8", capture_output=True, check=True, timeout=60)
    results = json.loads(cmd.stdout)
    gaps, peaks, points = {}, 0, 0

    def close(field, value, expected, tol=1e-9):
        if not math.isclose(value, expected, abs_tol=1e-11, rel_tol=tol):
            raise ValueError(f"第 {index} 组 {field} 复算不一致。{value} / {expected}")
        gaps[field] = max(gaps.get(field, 0), abs(value-expected))

    for index, (p, actual) in enumerate(zip(samples, results, strict=True), 1):
        reference = evaluate(p)
        for a, b in zip(actual["wave"]["arrivals"], reference["line"]["arrivals"], strict=True):
            for key in ("ns", "near_v", "far_v"):
                close(key, a[key], b[key])
        for key, v in reference["line"]["port"].items():
            result = actual["wave"]["port"][key]
            if v is None or type(v) is bool:
                if v is not result:
                    raise ValueError(f"第 {index} 组 {key} 状态不符")
            else:
                close(key, result, v)
        for key in ("launch_v", "source_gamma", "round_trip", "limit_v", "converges"):
            expected, value = reference["line"][key], actual["wave"][key]
            if expected is None or type(expected) is bool:
                if expected is not value:
                    raise ValueError(f"第 {index} 组 {key} 稳态或极限有误")
            else:
                close(key, value, expected)
        for a, b in zip(actual["rf"], reference["rf"]["samples"], strict=True):
            close("distance_lambda", a[0], b[0])
            close("standing_wave", a[1], b[1])
        for f, z1, z2 in actual["curve"]:
            a, b = impedance(p["supply"], f)
            close("single_ohm", z1, a)
            close("both_ohm", z2, b)
            points += 1
        for key in ("first_hz", "second_hz"):
            close(key, actual[key], reference["supply"][key])
        a, b = actual["peak"], reference["supply"]["peak"]
        if bool(a) != bool(b):
            raise ValueError(f"第 {index} 组局部峰不一致，请核对输入 {p} 和两种结果 {a}、{b}")
        if a:
            peaks += 1
            # 两种搜索的终止误差不同，分别检查峰值频率、阻抗和同频比。
            for key, tol in [("hz", 3e-6), ("single_ohm", 1e-5), ("both_ohm", 1e-7), ("ratio", 1e-5)]:
                close("peak_"+key, a[key], b[key], tol)
    return dict(cases=len(samples), arrival_pairs=13*len(samples), rf_pairs=401*len(samples), frequency_pairs=points,
                with_peak=peaks, no_peak=len(samples)-peaks, max_abs_difference=gaps,
                hardware="未验证", scope="教学参数，两个程序的数值核对")


if __name__ == "__main__":
    print(json.dumps(compare(), ensure_ascii=False, indent=2))
