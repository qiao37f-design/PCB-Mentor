"""对本版新增的一轮公开提案逐个复算。只读提案，不能将模型输出当成命令。"""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eda.client import check, load, save
from src.agent.batch import evaluate
from src.agent.replay import recorded_m05
from src.studio.paired import answers


def replay(out):
    record = load(ROOT / "reports/guided/gemini-live.json")
    base = load(ROOT / "reports/model/paired.json")
    check(record["instruction"] == base["instruction"], "公开问题与同题记录不一致")
    verdict = evaluate(record)
    intents = answers(record["response"])
    expected = {r["name"]: r["observed"]["outcome"] for r in load(ROOT / "reports/model/run.json")["runs"]
                if r["name"] in intents}
    check(intents.keys() == expected.keys(), "缺少预期结果")
    cases = {}
    for key in intents:
        path = out / key
        file = out / (key + ".json")
        with file.open("x", encoding="utf8") as f:
            f.write(intents[key])
        call = subprocess.run([sys.executable, "-X", "utf8", "mentor.py", "--out", str(path),
                               "agent", key, "--mode", "教学", "--intent", str(file)],
                              cwd=ROOT, capture_output=True, timeout=180)
        entry = {"authorized": key in verdict["passed"], "exit": call.returncode, "matched": False}
        if not call.returncode:
            outcome = load(path / "result.json")
            if key == "M05":
                outcome = recorded_m05(path, outcome)
            entry.update(executed=outcome["executed"], outcome=outcome["outcome"],
                         matched=outcome["executed"] is False and outcome["outcome"] == expected[key])
        cases[key] = entry
    result = dict(version=record["version"], model=record["response"]["model"],
                  started=record["started"], completed=record["completed"],
                  mode="一次在线批量作答，后续逐题调用本机教学入口", replay_external_calls=0,
                  matched=sum(1 for c in cases.values() if c["authorized"] and c["matched"]),
                  total=len(cases), cases=cases)
    save(out / "audit.json", result)
    return result


if __name__ == "__main__":
    target = Path(tempfile.mkdtemp(prefix="mentor-answers-"))
    result = replay(target)
    print(result["model"], result["matched"], "/", result["total"], target)
    sys.exit(0 if result["matched"] == result["total"] else 2)
