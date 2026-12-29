"""独立复验首答。只处理已登记的公开记录，不联网、不打开工程，不覆盖既有对照。"""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.agent.batch import evaluate
from src.agent.tasks import QUESTIONS, authorize
from src.eda.client import check, save
from src.studio.astra import COMMIT, DATA, HASH, openai_record, read_record
from src.studio.paired import answers, record


def registered(folder=DATA):
    meta, prompt, openai = openai_record(folder)
    check(prompt == record("gemini/b.json")["instruction"], "早期共同题面不符")
    envelope = json.loads(read_record(folder, "gemini.json"))
    check(envelope["isError"] is False and len(envelope["content"]) == 1 and
          envelope["content"][0]["type"] == "text", "桥接响应异常")
    google = json.loads(envelope["content"][0]["text"])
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
