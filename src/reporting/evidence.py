"""为可公开审阅的自建样板提取最少证据，不导出项目身份、库标识或本机路径。"""
from datetime import datetime
import hashlib
import json
from src.eda.client import check,load,manifest,plain,save
from src.inspection.bundle import read_run
from src.inspection.benchmark import measurements
from src.optimization.gate import state_delta


def timeline(root):
    events=[json.loads(row) for row in plain(root/"events.jsonl").read_text(encoding="utf8").splitlines()]
    first,last=events[0]["at"],events[-1]["at"]
    opened=[x["window"] for x in events if x["action"]=="open"]
    closed=[x["window"] for x in events if x["action"]=="close"]
    check(opened and opened==closed and len(set(opened))==len(opened),"不能确认各自建窗口已经关闭")
    check(not any(x.get("unconfirmed") for x in events),"曾有未确认写入，改用独立恢复审查")
    return dict(start=first,end=last,
                interval_s=(datetime.fromisoformat(last)-datetime.fromisoformat(first)).total_seconds(),
                bridge=sorted({x["bridge"] for x in events if "bridge" in x}),
                closed=len(closed),edits=sum(x["action"]=="edit" for x in events),
                calls=[{"action":x["action"],"seconds":x.get("elapsed"),"received":x["received"]}
                       for x in events if "received" in x])


def record(root,command):
    """仅在操作者已指定输入和运行方式后处理。输出要再次人工筛查才可分发。"""
    data=read_run(root)
    result=measurements(data)
    evidence=timeline(root)
    hashes=load(root/"design-hashes.json")
    record=dict(command=command,editor=result["editor"],timing=evidence,
                files=len(hashes["saved"]),stable=hashes["saved"]==hashes["reopened"],
                saved_sha256=sorted(hashes["saved"].values()),
                checks=result["checks"],drc_details=result["drc_details"],
                length_mm=result["length_mm"],vias=result["vias"],
                copper=result["physical"],codes=[i["code"] for i in result["findings"]],
                accepted_by_review=result["ok"])
    if (root/"saved.json").is_file():
        record["reopen_delta"]=state_delta(load(root/"saved.json"),load(root/"re-pcb.json"))
    if (root/"source-hashes.json").is_file():
        sources=load(root/"source-hashes.json")
        backup=next((root/"backup").rglob("*.eprj3"))
        check(sources["before"]==sources["after"]==sources["backup"]==manifest(backup.parent),
              "原件和备份不一致")
        record["unchanged_files"]=len(sources["before"])
        record["source_sha256"]=sorted(sources["before"].values())
    for name in ("proposal","decision","test","holes-verified"):
        if (root/(name+".json")).is_file():
            record[name]=load(root/(name+".json"))
    if (root/"rollback"/"events.jsonl").is_file():
        record["rollback"]=timeline(root/"rollback")
    if (root/"board.png").exists():
        record["image_sha256"]=hashlib.sha256(plain(root/"board.png").read_bytes()).hexdigest()
    return record
