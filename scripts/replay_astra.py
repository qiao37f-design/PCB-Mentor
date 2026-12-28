"""独立复验首答。只处理已登记的公开记录，不联网、不打开工程，不覆盖既有对照。"""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.agent.batch import evaluate
from src.agent.gemini import packet
from src.agent.tasks import QUESTIONS, SCHEMA, authorize
from src.eda.client import check, save
from src.studio.paired import answers, record

DATA = ROOT / "reports/astra"
COMMIT = "386532530ca782bebbfe832e12928cb38b9a7a7d"
HASH = {
    "instruction.txt": "f49edf338fdd6111c56b34e1a0cf2a46644c0aa3b8a9fb216adf7110de7c4c17",
    "openai.txt": "4009cdd51391fbdf75e1e04049f03a0994cce407945291235317c32965667f3a",
    "gemini.json": "3ea0caced20bacafe77b85e61bc907799141d05cf19b4978c6cd0bb402517b75",
    "collection.json": "374451c43c218e90132adc22c459d875bc40939ff524b6f3766e99107c3bd1b4",
}


def registered(folder=DATA):
    text = {}
    for name, sha in HASH.items():
        raw = (folder / name).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == sha, "登记摘要不符 " + name)
        text[name] = raw.decode("utf8")
    meta = json.loads(text["collection.json"])
    check(meta["commit"] == COMMIT, "采集提交号不一致")
    prompt = text["instruction.txt"]
    check(prompt == record("model/paired.json")["instruction"] == record("gemini/b.json")["instruction"],
          "原始题面不符")
    # 单题指纹同时约束原文和随包读数。比较整份文本，避免只核对结尾漏掉附加指令。
    body = "\n\n".join(k + " " + packet(k, "gemini-3.5-flash-lite")["instruction"].removesuffix(SCHEMA).strip()
                       for k in QUESTIONS)
    check(prompt.endswith(SCHEMA + "\n\n" + body), "题面与当前公开读数不一致")
    envelope = json.loads(text["gemini.json"])
    check(envelope["isError"] is False and len(envelope["content"]) == 1 and
          envelope["content"][0]["type"] == "text", "桥接响应异常")
    google = json.loads(envelope["content"][0]["text"])
    openai = dict(model=meta["openai"]["model"], host=meta["openai"]["host"],
                  at=meta["openai"]["received"], result=text["openai.txt"])
    authorized = {}
    for name, response in (("OpenAI", openai), ("Google", google)):
        group = answers(response)
        authorized[name] = {k: authorize(k, group[k]) for k in QUESTIONS}
    verdict = evaluate(dict(instruction=prompt, response=google))
    check(not verdict["errors"] and verdict["passed"] == authorized["Google"], "桥接与本机校验有差异")
    return dict(version=COMMIT, instruction=prompt, openai=openai,
                google=dict(**meta["google"], response=google)), authorized


def replay():
    batch, authorized = registered()
    out = Path(mkdtemp(prefix="PCB-Mentor-astra-"))
    print("本次独立复算", out, flush=True)
    # 原判定程序只读相对固定文件名。新建最小独立目录，仅在这里放入本轮两份答卷。
    source = out / "source"
    for name in ("src", "knowledge", "rules", "examples"):
        shutil.copytree(ROOT / name, source / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for name in ("mentor.py", "scripts/paired.py", "reports/model/run.json", "reports/gemini/b.json"):
        (source / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / name, source / name)
    save(source / "reports/model/paired.json", batch)
    spec = importlib.util.spec_from_file_location("independent_pair", source / "scripts/paired.py")
    original = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(original)
    summary = original.compare(out)
    check(summary["version_at_collection"] == COMMIT and summary["external_calls"] == 0, "复算批次不一致")
    audit = dict(commit=COMMIT, inputs=HASH, replay_external_calls=0, providers={})
    for name, group in summary["runs"].items():
        cases = {}
        for key, row in group["cases"].items():
            match = row["exit"] == 0 and row.get("executed") is False and row["matched"] is True
            if match:
                folder = out / (name + "-" + key)
                proposal = original.read(folder / "proposal.json")
                result = original.read(folder / "result.json")
                match = (proposal["intent"] == authorized[name][key] and
                         result["sample"] == proposal["sample"] == key and
                         result["mode"] == proposal["mode"] == "教学" and
                         result["review_digest"] == proposal["review_digest"])
            cases[key] = dict(authorized=True, exit=row["exit"], executed=row.get("executed"), matched=match)
        audit["providers"][name] = dict(model=group["model"], matched=sum(r["matched"] for r in cases.values()),
                                        cases=cases)
        print(name, group["model"], audit["providers"][name]["matched"], "/", len(cases))
    save(out / "audit.json", audit)
    check(set(audit["providers"]) == {"OpenAI", "Google"} and summary["matched"] and
          all(g["matched"] == len(g["cases"]) == 6 for g in audit["providers"].values()), "复算未全部通过")
    # 首次复算的时间只属于那次运行。重新运行只比较实际判定与证据，不复用旧的通过状态。
    previous = original.read(DATA / "paired-report.json")
    check(audit == original.read(DATA / "audit.json") and previous["runs"] == summary["runs"],
          "与冻结版本首轮复算记录不一致")
    return audit


if __name__ == "__main__":
    replay()
