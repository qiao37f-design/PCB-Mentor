"""仅对受支持的供电、地两条平行末段求解。不能保留身份时整份候选作废。"""
from copy import deepcopy
from math import isclose
from time import monotonic
from src.eda.client import check,load,save,Refusal
from src.geometry.drill import file_view
from src.inspection.controller import measure
from src.inspection.review import audit_board,report,check_shapes
from src.inspection.silk import designators,project,overlaps
from src.pcb.actions import by_ref,pins,xy,trim,move,policy,validate,apply,candidate,trusted_design,MIL
from src.pcb.controller import design,protections,VIEW,verify_exports
from src.routing.clearance import validate_copper
from .gate import state_delta,freeze,compare_change,compare_ops
from .repair import verify_rollback


def terminal(board,label):
    pad=pins(board)[label]
    pt=xy(pad)
    matches=[(s,key) for s in board["lines"] for key in ("start","end")
             if s["layer"]==1 and s["net"]==pad["net"] and s[key]==pt]
    check(len(matches)==1,"焊盘不是单一末端 "+label)
    s,key=matches[0]
    other=s["end" if key=="start" else "start"]
    check(s["locked"] is False and other[0]==pt[0] and other[1]>pt[1],"末段锁定或方向不支持 "+label)
    return s,key,pt,other[1]-pt[1]


def propose(b,spec,bodies,legends,limit=220):
    check(0<limit<=220,"本案例授权移动范围为 0 至 220 mil，须有正位移")
    before=measure(b,spec)
    ranked=sorted(before["pairs"],key=lambda k:-before["pairs"][k]["total_mm"])
    target=ranked[0]
    check(target==spec["expected"]["target"] and before["pairs"][target]["total_mm"]>
          before["pairs"][ranked[1]]["total_mm"],"授权目标与实测最长组不一致，需复核")
    part=by_ref(b)[target]
    check(part["locked"] is False,"锁定件禁止移动 "+target)
    protections(b,spec)
    check(not check_shapes(b,bodies) and not overlaps(b,legends),"基线装配条件不符")
    leads=[terminal(b,label) for label in (target+".1",target+".2")]
    access=policy(b,refs=[target],nets=["VDD33","GND"],kinds=["trim","move"],
                  tracks=[s["id"] for s,_,_,_ in leads])
    options=[]
    # 三档为本教学样板的局部搜索预算。枚举时只操作内存，最多写出一份候选。
    for dy in sorted({min(limit,n) for n in (120,180,220)}):
        row=dict(dy_mil=dy,eligible=False)
        options.append(row)
        try:
            check(all(dy<length for _,_,_,length in leads),"移动会跨越原走线分支")
            ops=[trim(s,**{key:[at[0],at[1]+dy]}) for s,key,at,_ in leads]
            ops.append(move(b,target,part["x"],part["y"]+dy))
            validate(b,ops,access)
            sim=deepcopy(b)
            c=by_ref(sim)[target]
            c["y"]+=dy
            for p in c["pads"]:
                p["y"]+=dy
            for line in sim["lines"]:
                for s,key,_,_ in leads:
                    if s["id"]==line["id"]:
                        line[key][1]+=dy
            bounds=dict(bodies)
            x,y,r,t=bounds[target]
            bounds[target]=[x,y+dy,r,t+dy]
            check(not check_shapes(sim,bounds),"器件越界或发生重叠")
            check(not overlaps(b,legends,{target:(0,dy)}),"丝印可能压住焊盘")
            validate_copper(sim,spec)
            trial=measure(sim,spec)
            check(freeze(before["clock"])==freeze(trial["clock"]),"晶体区域出现改变")
            result=trial["pairs"][target]
            check(all(result[k]["length_mm"]<before["pairs"][target][k]["length_mm"]
                      for k in ("supply","ground")),"一条或多条引线未改善")
            row.update(eligible=True,ops=ops,predicted_mm=result["total_mm"],
                       reduction_mm=round(before["pairs"][target]["total_mm"]-result["total_mm"],6))
        except Refusal as exc:
            row["reason"]=str(exc)
    eligible=[row for row in options if row["eligible"]]
    chosen=min(eligible,key=lambda row:row["predicted_mm"],default=None)
    return dict(target=target,order=ranked,access=access,baseline=before,options=options,chosen=chosen,
                attempt_limit=1,comparison="不改动基线，分别评估电源和地两端")


def prepare(source,limit):
    spec=design()
    index=trusted_design(source,spec)
    b=load(source/"re-pcb.json")
    check(not state_delta(load(source/"saved.json"),b),"基准持久化证据不一致")
    base=audit_board(index,spec,load(source/"re-sch.json"),b)
    check(base["ok"],"电气或外形基线不成立")
    board,_=file_view(index,b)
    validate_copper(board,spec)
    plan=propose(board,spec,base["bodies"],project(source,index,board),limit)
    return spec,index,b,base,plan


def verify_gain(decision,plan,measured):
    ref=plan["target"]
    previous=plan["baseline"]
    before,after=previous["pairs"][ref],measured["pairs"][ref]
    reduction=round(before["total_mm"]-after["total_mm"],6)
    reasons=decision["reasons"]
    if not all(after[key]["length_mm"]<before[key]["length_mm"] for key in ("supply","ground")):
        reasons.append("未同时缩短电源和地引线")
    if not isclose(reduction,plan["chosen"]["reduction_mm"],abs_tol=2e-6) or not isclose(
            reduction,-decision["length_change_mm"],abs_tol=2e-6):
        reasons.append("局部实测、预计与全板长度变化不符")
    if freeze(previous["clock"])!=freeze(measured["clock"]):
        reasons.append("晶体路径或邻近信号改变")
    for k in previous["pairs"].keys()-{ref}:
        if freeze(previous["pairs"][k])!=freeze(measured["pairs"][k]):
            reasons.append("其他配对路径改变 "+k)
    decision.update(target=ref,before=before,after=after,reduction_mm=reduction)


def review_plan(source,limit,root):
    plan=prepare(source,limit)[-1]
    save(root/"proposal.json",plan)
    chosen=plan["chosen"]
    check(chosen,"无安全候选，请查看 proposal.json")
    return dict(target=plan["target"],candidates=len(plan["options"]),selected_mil=chosen["dy_mil"],
                predicted_mm=chosen["predicted_mm"],edits=0)


def optimize(cli,source,limit=220,approved=None,*,guarded=False):
    start=monotonic()
    spec,index,b,base,plan=prepare(source,limit)
    root=cli.output
    save(root/"proposal.json",plan)
    best=plan["chosen"]
    check(best,"无适用方案，保留基准并查看 proposal.json")
    identity=load(source/"design-hashes.json")["reopened"]
    if guarded:
        from .local_contract import check_guard
        check(approved and approved.get("guard") and approved.get("dy_mil")==best["dy_mil"]
              and check_guard(b,base["bodies"],plan["target"],approved["guard"])==approved.get("clock_before"),
              "局部保护条件已变化")
    if approved is not None:
        from src.agent.workflow import digest
        check(approved["operations"]==best["ops"] and approved["source_digest"]==digest(identity)
              and approved["limit_mil"]==limit,"审核后的基准、范围或动作已改变")
    def build(win,board,out):
        check(not state_delta(board,b),"写入前基准已变更")
        # 先缩线再移动，避免编辑器把落在原走线内的焊盘自动切成新图元。
        apply(win,board,best["ops"],plan["access"])
    path,after=candidate(cli,index,spec,build,render=VIEW,gerber=True,expected_source=identity)
    result=audit_board(path,spec,load(root/"re-sch.json"),after)
    save(root/"review.json",result)
    report(result,root/"review.md")
    decision=compare_change(b,load(root/"saved.json"),after,base,result,plan["access"],
                            load(root/"source-hashes.json"),load(root/"before-sch.json"),load(root/"re-sch.json"))
    compare_ops(decision,best["ops"])
    try:
        protections(after,spec)
        marks=designators(index,b)
        marks[plan["target"]][1]+=best["dy_mil"]
        check(freeze(marks)==freeze(designators(path,after)),"位号位置未随改动同步或其他标注变化")
        validate_copper(file_view(path,after)[0],spec)
        actual=measure(after,spec)
        save(root/"paths.json",actual)
        verify_gain(decision,plan,actual)
        if guarded:
            from .local_contract import recheck
            decision["crystal_guard"]=recheck(b,after,base["bodies"],result["bodies"],approved)
        verify_exports(root,path,after,spec)
    except (Refusal,ValueError,OSError,KeyError) as exc:
        decision["reasons"].append("复查失败 "+str(exc))
    decision["accepted"]=not decision["reasons"]
    decision["selected"]="design" if decision["accepted"] else "backup"
    if not decision["accepted"]:
        decision["restored"]=verify_rollback(cli,next((root/"backup").rglob("*.eprj3")),b)
    decision["execution_seconds"]=round(monotonic()-start,2)
    save(root/"decision.json",decision)
    check(decision["accepted"],"候选已拒绝，请查看 decision.json 与回退记录")
    return dict(selected=decision["selected"],moved=decision["delta"]["moves"],lines=len(decision["delta"]["lines"]),
                reduction_mm=decision["reduction_mm"],drc=[decision["drc_before"],decision["drc_after"]],
                new_issues=decision["new_issues"])


def locked_trial(cli,source):
    """仅在新反例副本锁定原目标后复验，不在该副本执行优化操作。"""
    spec,index,b,base,plan=prepare(source,220)
    target=plan["target"]
    check(plan["chosen"],"正对照无可行改动")
    op=move(b,target,*xy(by_ref(b)[target]),lock=True)
    access=policy(b,refs=[target],kinds=["move"],init=True)
    def build(win,board,out):
        check(not state_delta(b,board),"基准已改变")
        apply(win,board,[op],access)
    root=cli.output
    path,locked=candidate(cli,index,spec,build,render=VIEW,gerber=True)
    return verify_locked(source,root)


def locked_copy(original,target):
    expected=deepcopy(original)
    c=by_ref(expected)[target]
    # 4.1.78 将器件锁传播到两个附属焊盘，仍须逐项比对其余字段与方向。
    check(not c["locked"] and len(c["pads"])==2 and all(p["locked"] is False for p in c["pads"]),
          "负对照起点要求目标及两焊盘未锁")
    c["locked"]=True
    for pad in c["pads"]:
        pad["locked"]=True
    return expected


def verify_locked(source,root):
    """可从已关闭的锁定样板重新复验，无须再次写入 EDA。"""
    from src.eda.client import manifest
    from src.inspection.silk import inspect
    spec,index,b,base,plan=prepare(source,220)
    path=trusted_design(root,spec)
    check(load(source/"design-hashes.json")["reopened"]==load(root/"source-hashes.json")["before"],
          "锁定反例来源不一致")
    locked=load(root/"re-pcb.json")
    target=plan["target"]
    expected=locked_copy(b,target)
    check(not state_delta(expected,locked) and not state_delta(load(root/"saved.json"),locked),
          "负对照除锁定以外还有其他变化")
    audit=audit_board(path,spec,load(root/"re-sch.json"),locked)
    check(audit["ok"] and inspect(root,path,locked)["ok"],"反例基线未通过")
    save(root/"review.json",audit)
    snapshot=manifest(path.parent)
    attempts=[]
    def denied(name,action):
        try:
            action()
        except Refusal as error:
            check("锁定件禁止移动 "+target in str(error),"拒绝原因没有命中锁定件")
            attempts.append(dict(stage=name,reason=str(error)))
        else:
            check(False,"未拒绝锁定请求 "+name)
    fixed,_=file_view(path,locked)
    letters=project(root,path,locked)
    denied("候选生成",lambda:propose(fixed,spec,base["bodies"],letters))
    denied("旧提案重放",lambda:validate(locked,plan["chosen"]["ops"],plan["access"]))
    check(manifest(path.parent)==snapshot,"拒绝操作后工程摘要变化")
    result=dict(target=target,locked=True,fixture_operations=1,rejections=attempts,optimization_edits=0,
                changed_during_rejection=[],drc=audit["drc_details"],connected=audit["physical"]["matched"])
    save(root/"rejection.json",result)
    return result
