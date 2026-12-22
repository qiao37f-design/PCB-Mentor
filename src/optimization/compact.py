"""在 Case 03 的同轴末端做有限搜索，移动 R3 及其两段引线，不改变其余对象。"""
import math
from time import monotonic
from src.eda.client import check,load,save
from src.pcb.defects import locate,standard
from src.pcb.actions import by_ref,move,trim,candidate,apply,policy,validate,MIL
from src.geometry.drill import manufacture
from src.inspection.review import audit_board,report
from src.inspection.silk import project,overlaps,inspect
from .gate import state_delta, compare_change,compare_ops
from .repair import verify_rollback


def proposals(board,bodies,*,limit=120,step=40):
    """只生成同列、同向、有足够装配余量的缩线。搜索上限是演示板的机械许可。"""
    check(0<step<=limit<=120 and limit//step<=12,"搜索范围必须有界")
    part=by_ref(board)["R3"]
    check(part["locked"] is False and part["rot"]==0 and not board["vias"] and not board["keepouts"],
          "末端仅适用无过孔、无禁布区且 R3 未锁定同列的三电阻板")
    leads=[]
    for net in ("BUS_A","BUS_B"):
        s,key,at=locate(board,net,"R2","R3")
        check(s["start"][0]==s["end"][0] and s[key]==at and s["layer"]==1 and
              max(s["start"][1],s["end"][1])>at[1],"仅支持端点重合的垂直引线")
        leads.append((s,key,at))
    access=policy(board,["R3"],[s["net"] for s,_,_ in leads],["move","trim"],
                  [s["id"] for s,_,_ in leads])
    options=[]
    for dy in range(step,limit+1,step):
        margin=bodies["R2"][1]-(bodies["R3"][3]+dy)
        # 仅为本例设定 50 mil 可视间隔，不作为通用生产要求。
        if margin<50:
            continue
        # 4.1.78 会在焊盘落到线段内部时自动分段，导致原线标识失效。先缩两线再平移。
        ops=[trim(s,**{key:[at[0],at[1]+dy]}) for s,key,at in leads]
        ops.append(move(board,"R3",part["x"],part["y"]+dy))
        validate(board,ops,access)
        options.append(dict(dy_mil=dy,body_gap_mil=round(margin,4),
                            reduction_mm=round(2*dy*MIL,6),ops=ops))
    check(options,"无满足本例 50 mil 间距的候选")
    return access,sorted(options,key=lambda x:-x["reduction_mm"])


def compact(cli,source,experiences=None,limit=120):
    started=monotonic()
    spec,index,original=standard(source)
    root=cli.output
    base=audit_board(index,spec,load(source/"re-sch.json"),original)
    access,choices=proposals(original,base["bodies"],limit=limit)
    groups=project(source,index,original)
    check(not overlaps(original,groups),"基线位号已有焊盘遮挡风险，先确认装配图")
    from src.learning.demo import screened
    if experiences:
        from src.learning.store import database,active,SCOPE
        check(original["editor"]=="4.1.78" and original["count"]==2,"经验范围与板卡不符")
        with database(experiences) as db:
            best=screened(db,original,choices,groups)
            save(root/"experience-used.json",[dict(name=v["name"],revision=v["revision"],options=v["options"])
                                                for v in active(db,SCOPE)])
    else:
        best=screened(None,original,choices,groups)
    save(root/"proposal.json",dict(access=access,options=choices,attempt_limit=1))
    check(best,"所有候选均有丝印风险，保留基准")
    def edit(win,board,out):
        check(not state_delta(original,board),"起始读数与对照不一致")
        apply(win,board,best["ops"],access)
    path,after=candidate(cli,index,spec,edit,render=[-345,945,90,-990],gerber=True)
    result=audit_board(path,spec,load(root/"re-sch.json"),after)
    save(root/"review.json",result)
    report(result,root/"review.md")
    decision=compare_change(original,load(root/"saved.json"),after,base,result,access,
                            load(root/"source-hashes.json"),load(root/"before-sch.json"),load(root/"re-sch.json"))
    compare_ops(decision,best["ops"])
    silk=inspect(root,path,after)
    save(root/"silk.json",silk)
    if not silk["ok"]:
        decision["reasons"].append("重开后文字轮廓与焊盘相交")
    decision["silk"]=silk
    if not math.isclose(-decision["length_change_mm"],best["reduction_mm"],abs_tol=1e-5):
        decision["reasons"].append("实测长度变化与方案不一致")
    drills=manufacture(root,path,after)
    save(root/"holes-verified.json",drills)
    if len(drills)!=2 or not all(x["file_match"] for x in drills):
        decision["reasons"].append("通孔数据不完整")
    decision["accepted"]=not decision["reasons"]
    decision["selected"]="design" if decision["accepted"] else "backup"
    if not decision["accepted"]:
        decision["restored"]=verify_rollback(cli,next((root/"backup").rglob("*.eprj3")),original)
    decision["execution_seconds"]=round(monotonic()-started,2)
    save(root/"decision.json",decision)
    check(decision["accepted"],"候选未通过，检查回退读数和 decision.json")
    return dict(selected=decision["selected"],candidates=len(choices),moved=decision["delta"]["moves"],
                changes=len(decision["delta"]["lines"]),delta_mm=decision["length_change_mm"],
                drc=[decision["drc_before"],decision["drc_after"]],new_issues=decision["new_issues"])
