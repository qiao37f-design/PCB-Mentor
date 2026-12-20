"""中断后从有落盘与关闭证据的 Case 03 候选回读。没有写入或补发接口。"""
import json
from src.eda.client import check,load,save,manifest,plain
from src.eda.flow import HOME,inspect_copy
from src.pcb.actions import trusted_design
from src.inspection.review import audit_board,report
from .gate import compare_change,compare_ops,state_delta
from .repair import verify_rollback,plan


def reconcile(cli,source,trial):
    spec=load(HOME/"examples/case03.json")
    original=trusted_design(source,spec)
    trial=plain(trial)
    prior=load(source/"re-pcb.json")
    history=[json.loads(s) for s in plain(trial/"events.jsonl").read_text(encoding="utf8").splitlines()]
    check(history[-1]["action"]=="close" and history[-2]["action"]=="pcb"
          and not any(v.get("unconfirmed") for v in history),"中断点不满足已保存且已关闭的回读条件")
    checkpoints=[e for e in history if e["action"]=="sync"]
    check(len(checkpoints)==1,"需要唯一的保存摘要")
    proposal=load(trial/"proposal.json")
    op,access,_=plan(prior,"BUS_B","R3.2")
    check(access==proposal["access"] and proposal["incomplete_test"] is True,
          "只恢复本例未完成复核的负对照")
    check(spec==load(trial/"intent.json") and not state_delta(prior,load(trial/"before-pcb.json")),
          "中断时的起点不匹配")
    paths=[]
    for kind in ("design","backup"):
        items=list(plain(trial/kind).rglob("*.eprj3"))
        check(len(items)==1 and items[0].name==original.name,"索引冲突")
        paths.append(plain(items[0]))
    candidate,backup=paths
    before=manifest(original.parent)
    saved=manifest(candidate.parent)
    check(before==manifest(backup.parent) and
          [v for k,v in saved.items() if k.endswith(".epcb2")]==[checkpoints[0]["sha256"]],
          "备份或保存摘要不符")
    root=cli.output
    inspect_copy(cli,candidate)
    index=next((root/"design").rglob("*.eprj3"))
    observed=load(root/"pcb.json")
    check(saved==manifest(index.parent) and not state_delta(observed,load(trial/"saved.json")),
          "只读恢复的图元或文件不一致")
    result=audit_board(index,spec,load(root/"sch.json"),observed)
    save(root/"review.json",result)
    report(result,root/"review.md")
    base=audit_board(original,spec,load(source/"re-sch.json"),prior)
    hashes=dict(before=before,after=manifest(original.parent),backup=manifest(backup.parent))
    decision=compare_change(prior,load(trial/"saved.json"),observed,base,result,access,hashes,
                            load(trial/"before-sch.json"),load(root/"sch.json"))
    compare_ops(decision,[proposal["op"]])
    check(not decision["accepted"],"负对照出现异常通过，不能选择")
    decision.update(selected="backup",restored=verify_rollback(cli,backup,prior),
                    recovery="关闭后的中断点，只读副本重开",writes=0)
    check(before==manifest(backup.parent)==manifest(original.parent) and saved==manifest(candidate.parent),
          "回读时来源改变")
    save(root/"base-hashes.json",hashes)
    save(root/"decision.json",decision)
    return {k:v for k,v in decision.items() if k!="delta"}
