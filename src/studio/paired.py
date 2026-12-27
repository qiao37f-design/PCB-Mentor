"""两家厂商同题的原回执只参与本机校验。保留早期不合规回答，禁止拿它启动案例。"""
import json
from hashlib import sha256
from src.agent.batch import evaluate
from src.agent.tasks import QUESTIONS, authorize, decode
from src.eda.client import check
from src.eda.flow import HOME

# 只绑定已审核的三份公开材料，避免挪用其他题目和其他模型的结果。
RECORDS = {
    "model/paired.json": "2c01236e7a0801d11a6716fdb2c7113658322ed5f50d6bb1a6e973558f748dbc",
    "gemini/a.json": "1c7a7cb6c6fe572814bd2f92590a1c8ff1a87344383ce6261e3ca5f1543b7af8",
    "gemini/b.json": "88e39ce8557e8fe85a3e9327445f15169fb6f3f6ec0ed4a487681ce4465b033c",
}
MODES = ("pair-openai", "pair-google")


def unique(pairs):
    check(len(dict(pairs)) == len(pairs), "存档含重复字段")
    return dict(pairs)


def record(name):
    item = json.loads((HOME / "reports" / name).read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    normalized = json.dumps(item, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    check(sha256(normalized.encode("utf8")).hexdigest() == RECORDS[name], "同题档案与登记版本不符")
    return item


def answers(reply):
    rows = json.loads(reply["result"], object_pairs_hook=unique)
    check(isinstance(rows, dict) and rows.keys() == QUESTIONS.keys(), "同题回执数量或题号不符")
    return {key: json.dumps(row, ensure_ascii=False, allow_nan=False) for key, row in rows.items()}


def audit():
    pair, early, revised = (record(name) for name in RECORDS)
    before, after = evaluate(early), evaluate(revised)
    check(pair["instruction"] == revised["instruction"] and not after["errors"], "公开题面不一致")
    check(set(before["errors"]) == {"M03", "M05"}, "初次越权结论有变，请核查规则")
    second = pair["google"]["response"]
    providers = ["OpenAI " + pair["openai"]["model"], "Google " + second["model"]]
    both = [answers(pair["openai"]), answers(second)]
    first = answers(early["response"])
    rows = []
    for key, text in QUESTIONS.items():
        checked = [authorize(key, group[key]) for group in both]
        rows.append(dict(key=key, text=text, answers=checked,
                         early=dict(allowed=key in before["passed"], nets=decode(first[key])["nets"])))
    return dict(version=pair["version"], providers=providers, rows=rows, external_calls=0)


def selected(sample, source):
    check(source in MODES and sample in QUESTIONS and sample != "M06", "此题只可澄清，不能开始工程操作")
    data = audit()
    pos = MODES.index(source)
    item = next(r for r in data["rows"] if r["key"] == sample)
    raw = json.dumps(item["answers"][pos], ensure_ascii=False, allow_nan=False)
    return raw, data["providers"][pos]


def comparison():
    data = audit()
    rows = data["rows"]
    n = len(rows)
    rejected = [r for r in rows if not r["early"]["allowed"]]
    steps = ["初次 " + r["key"] + " 越权列入 " + "、".join(r["early"]["nets"]) + "，已拒绝。"
             for r in rejected]
    for row in rows:
        answers_text = "，".join(p + " 提议" + a["action"] + " " + a["target"]
                                 for p, a in zip(data["providers"], row["answers"]))
        steps.append(row["key"] + "　" + answers_text)
    steps += ["同题采集版本 " + data["version"] + "。本次只检查历史回答的操作权限，几何与连接需再进入案例复核。",
              "Codex 已知规则和历史题目。该组结果用于兼容性复核，不能推断陌生任务正确率。"]
    return dict(title="双模型对照", scope="历史回执复核 · 本次未联网", verdict="ok", agent=None,
                heading="两家模型的同题提案均符合授权范围",
                note="初次 Gemini 回答中，检测目标曾被写进可修改网络。明确权限边界后再次作答，校验规则保持不变。",
                metrics=[["OpenAI", f"{n} / {n}"], ["Google", f"{n} / {n}"],
                         ["早期拦截", str(len(rejected)) + " 题"]], steps=steps, experiment=data)
