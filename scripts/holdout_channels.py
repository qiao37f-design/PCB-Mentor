"""独立补线后测。默认只读验证匿名登记与逐题记录，可选重算当前版本的一轮。"""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

FOLDER = ROOT / "reports/channel_eval"
HASHES = {
    "blind55.py": "58bc60718606790d32c1845f6ddf56e0085575cc7a1994879ded36429dde5257",
    "registration.json": "88269636eeae470953bcedc7c039ad2572a56551f13839b86686886ca130a4d9",
    "measured.json": "e4eb858bb3c53fccd7cdc097efbcace24ada0f6cd772531eea4a63bb240b34f7",
}
BASE = "5bfc9f0e12bece3e926b05ecb3ab8a607f80bc2c"
CANDIDATE = "65658f84489983eb9117499ebccb8af7f1501b4d"
SOURCES = ["c155936fe72966fd666506825236b9d29050c3ab1e90971f3bea72b853182f20",
           "dafa5731be9055bd7062a1966232cb0d2148ef45a99010dc10e77e7aa4e6e085"]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def _read(name):
    data = (FOLDER / name).read_bytes().replace(b"\r\n", b"\n")
    require(sha256(data).hexdigest() == HASHES[name], "冻结材料摘要不一致 " + name)
    return data


def verify_records(protocol, report):
    from reports.channel_eval import blind55 as bench
    require(protocol["base_commit"] == BASE and protocol["script"] == HASHES["blind55.py"]
            and protocol["rounds"] == bench.ROUNDS == 3 and protocol["modes"] == list(bench.MODES)
            and report["sources"] == SOURCES and protocol["source"] == SOURCES[0]
            and report["protocol"] == bench.digest(protocol), "版本、顺序或试验协议变化")
    cases = bench.questions(ROOT, protocol["seed"])
    require(len(cases) == len(report["rows"]) == 144 and bench.digest(cases) == protocol["ordered_digest"]
            and protocol["questions"] == [item["key"] for item in cases], "盲测输入变化")
    for n, (case, row) in enumerate(zip(cases, report["rows"], strict=True), 1):
        require(row["key"] == case["key"] and row["group"] == case["group"]
                and row["networks"] == len(case["task"]["nets"]) and len(row["runs"]) == 4,
                f"第 {n} 题的输入标识、分组或模式不符")
        for record in row["runs"]:
            require(len(record["ns"]) == 3 and all(type(t) is int and t > 0 for t in record["ns"]),
                    f"第 {n} 题缺少三轮有效计时")
            require(record["stable"] is True and record["intact"] is True and record["invalid"] is False,
                    f"第 {n} 题发生输入变化、输出漂移或几何失败")
            require(record["ok"] is (case["group"] != "封死"), f"第 {n} 题成功或拒绝状态不符")
    require(bench.summary(report["rows"]) == report["summary"], "逐题数据与汇总不一致")
    return cases


def replay_once(cases, rows):
    from reports.channel_eval import blind55 as bench
    from src.eda.client import Refusal
    from src.routing.local_route import plan
    counters = Counter()
    for n, (case, row) in enumerate(zip(cases, rows, strict=True), 1):
        for mode in (2, 3):
            data = deepcopy(case["task"])
            try:
                proposal = plan(**data, assist=mode == 3)
            except Refusal as exc:
                reason = str(exc)
                require(all(key in reason for key in ("N0", "禁行矩形", "隔断", "线宽", "净距", "mil"))
                        and ("X=" in reason or "Y=" in reason), f"第 {n} 题缺失隔断证据")
                answer = dict(ok=False, why=bench.digest(reason))
                counters["refused"] += 1
            else:
                answer = dict(ok=True, plan=proposal)
                counters["solved"] += 1
                channel = proposal["summary"].get("channel")
                if channel:
                    counters["channel"] += 1
                    for key in ("ranked", "checks", "cleanup_checks", "fallback"):
                        counters[key] += channel[key]
            # 不用机器时间判断几何和拒绝理由。每次复算独立核对完整输入指纹。
            answer.update(ns=None, intact=bench.digest(data) == case["key"])
            result = bench.audit(case["task"], answer, mode)
            del result["ns"]
            expected = {k: v for k, v in row["runs"][mode].items() if k not in ("ns", "stable")}
            require(result == expected, f"第 {n} 题 {bench.MODES[mode]} 动作、几何、计数或拒绝理由不符")
    return dict(counters)


def verify(*, replay=False):
    _read("blind55.py")
    protocol = json.loads(_read("registration.json"))
    measured = json.loads(_read("measured.json"))
    cases = verify_records(protocol, measured)
    result = dict(base=BASE, candidate=CANDIDATE, questions=len(cases), rounds=protocol["rounds"],
                  **measured["summary"], replay=None)
    if replay:
        result["replay"] = replay_once(cases, measured["rows"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--replay", action="store_true", help="当前源码逐题重算规则、辅助各一轮，不比较机器速度")
    parser.add_argument("--detail", action="store_true", help="包含分组统计、两两比较和变化题目摘要")
    args = parser.parse_args()
    result = verify(replay=args.replay)
    if not args.detail:
        result["modes"] = {name: data["overall"] for name, data in result["modes"].items()}
        del result["pairs"]
    print(json.dumps(result, ensure_ascii=False))
