"""同一份题面的两家模型回答分别调用同版软件，始终禁用写板。"""
from pathlib import Path
from datetime import datetime
import json
import subprocess
import sys
import tempfile
from time import perf_counter

HOME=Path(__file__).resolve().parents[1]
if str(HOME) not in sys.path:
    sys.path.insert(0, str(HOME))
from src.agent.replay import recorded_m05


def strict(pairs):
    if len(dict(pairs))!=len(pairs):
        raise ValueError("回执有重名字段")
    return dict(pairs)


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=strict)


def compare(out):
    evidence=HOME/"reports/model"
    batch=read(evidence/"paired.json")
    reference=read(HOME/"reports/gemini/b.json")
    if batch["instruction"]!=reference["instruction"]:
        raise ValueError("本次对照未使用登记的同一题面")
    expected={r["name"]:r["observed"]["outcome"] for r in read(evidence/"run.json")["runs"]
              if r["name"] in {f"M{i:02d}" for i in range(1,7)}}
    if len(expected)!=6:
        raise ValueError("基准题目不全")
    start=perf_counter()
    summary={"started":datetime.now().astimezone().isoformat(timespec="seconds"),
             "version_at_collection":batch["version"],"runs":{},"external_calls":0}
    for provider,receipt in [("OpenAI",batch["openai"]),("Google",batch["google"]["response"])]:
        answers=json.loads(receipt["result"],object_pairs_hook=strict)
        if not isinstance(answers,dict) or answers.keys()!=expected.keys():
            raise ValueError("题号或数量不一致")
        group={}
        for key in expected:
            path=out/(provider+"-"+key)
            intent=path.with_suffix(".json")
            with intent.open("x",encoding="utf8") as f:
                json.dump(answers[key],f,ensure_ascii=False,allow_nan=False)
            # 仅把 JSON 路径交给只读教学入口，禁止从回执拼接命令或提取执行参数。
            command=[sys.executable,"-X","utf8","mentor.py","--out",str(path),
                     "agent",key,"--mode","教学","--intent",str(intent)]
            result=subprocess.run(command,cwd=HOME,capture_output=True,text=True,encoding="utf8")
            row={"exit":result.returncode,"matched":False}
            if result.returncode==0:
                data=read(path/"result.json")
                if key=="M05":
                    data=recorded_m05(path,data)
                row.update(outcome=data["outcome"],executed=data["executed"],
                           matched=data["executed"] is False and data["outcome"]==expected[key])
            else:
                row["reason"]=result.stderr[-200:]
            group[key]=row
        summary["runs"][provider]=dict(model=receipt["model"],cases=group,
                                      matched=sum(v["matched"] for v in group.values()))
    summary["replay_seconds"]=round(perf_counter()-start,3)
    summary["matched"]=all(g["matched"]==len(expected) for g in summary["runs"].values())
    with (out/"paired-report.json").open("x",encoding="utf8") as f:
        json.dump(summary,f,ensure_ascii=False,indent=2)
        f.write("\n")
    return summary


if __name__=="__main__":
    out=Path(tempfile.mkdtemp(prefix="PCB-Mentor-pair-"))
    print("本次离线复算输出",out,flush=True)
    result=compare(out)
    for name,group in result["runs"].items():
        print(name,group["model"],group["matched"],"/",len(group["cases"]))
    sys.exit(0 if result["matched"] else 2)
