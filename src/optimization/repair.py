"""在明确允许的网络上恢复单一共线间断。真实候选不合格时切回校验过的基准副本。"""
from pathlib import Path
import math
from src.eda.client import Client,Refusal,check,load,save,fresh_dir,manifest
from src.eda.flow import HOME,inspect_copy
from src.pcb.actions import apply,policy,by_ref,pins,xy,trim,candidate,trusted_design,rules
from src.geometry.contact import shapes,Copper
from src.inspection.review import audit_board,report
from .gate import state_delta,compare_change,compare_ops


class RouteBlocked(Refusal):
    def __init__(self,detail):
        self.detail=detail
        super().__init__("许可内直线路径与异网铜间距不足 "+str(detail))


def plan(board,net,pin,limit_mil=150):
    """按用户选择的目标焊盘找共线悬空端。遇到多解直接停止，禁止替用户猜测。"""
    target=pins(board).get(pin)
    check(target and target["net"]==net,"目标引脚与授权网络冲突")
    check(target["layer"] in {1,2} and not target["locked"],"仅能补接未锁定的外层焊盘")
    geom,unknown=shapes(board)
    check(not unknown and not board["keepouts"],"存在未知铜区或禁布区，无法安全延长")
    hits=[]
    p=xy(target)
    for s in board["lines"]:
        if s["net"]!=net or s["layer"]!=target["layer"] or s["locked"] is not False:
            continue
        for a,b in [("start","end"),("end","start")]:
            remote,tip=s[a],s[b]
            length=math.dist(tip,p)
            if not 0<length<=limit_mil:
                continue
            dx,dy=tip[0]-remote[0],tip[1]-remote[1]
            ux,uy=p[0]-tip[0],p[1]-tip[1]
            if abs(dx*uy-dy*ux)>1e-6 or dx*ux+dy*uy<=0:
                continue
            cap=Copper("tip",net,frozenset([s["layer"]]),tuple(tip),tuple(tip),s["width"]/2)
            if any(k.key!=s["id"] and cap.contact(k) for k in geom):
                continue
            extension=Copper("extension",net,cap.layers,tuple(tip),tuple(p),s["width"]/2)
            rule=rules(board)
            for k in geom:
                if k.net==net:
                    continue
                clearance=rule["pad_clearance"] if k.pin else rule["clearance"]
                gap=k.gap(extension)
                if gap<clearance-1e-7:
                    raise RouteBlocked(dict(net=net,pin=pin,layer=s["layer"],path_mil=[tip,p],
                                       obstacle_net=k.net,obstacle=k.pin or k.key,obstacle_mil=[k.a,k.b],
                                       gap_mil=round(gap,6),required_mil=round(clearance,6),source=rule["source"]))
            hits.append((s,b,p,length))
    check(len(hits)==1,"未找到唯一合法共线悬空端，请指定或人工复核")
    s,b,p,length=hits[0]
    access=policy(board,nets=[net],kinds=["trim"],tracks=[s["id"]])
    return trim(s,**{b:p}),access,length


def verify_rollback(cli,index,baseline):
    proof=Client(fresh_dir(cli.output/"rollback"),cli.exe)
    result=inspect_copy(proof,index)
    restored=load(proof.output/"pcb.json")
    delta=state_delta(baseline,restored)
    check(not delta and baseline["drc"]["groups"]==restored["drc"]["groups"]
          and baseline["drc"]["pass"]==restored["drc"]["pass"],"回退复核不一致")
    return dict(files=result["source_files"],drc=result["drc"],geometry_changes=delta)


def try_one(cli,source,*,short_trial=False):
    spec=load(HOME/"examples/case03.json")
    index=trusted_design(source,spec)
    prior=load(source/"re-pcb.json")
    base=audit_board(index,spec,load(source/"re-sch.json"),prior)
    check(not base["ok"] and not base["physical"]["unknown"] and not base["physical"]["shorts"]
          and base["physical"]["matched"]==1 and not base["physical"]["nets"]["BUS_B"]["connected"]
          and by_ref(prior)["J1"]["locked"] is True,"只适用 J1 已锁定、BUS_B 单处断开的 Case 03")
    net,pin="BUS_B","R3.2"
    operation,access,length=plan(prior,net,pin)
    if short_trial:
        # 此分支是故障注入测试，仅在自建测试板上故意留半程间隙。真实修复不得走此分支。
        s=next(l for l in prior["lines"] if l["id"]==operation["id"])
        key=next(k for k in ["start","end"] if k in operation)
        operation[key]=[(a+b)/2 for a,b in zip(s[key],operation[key])]
    out=cli.output
    save(out/"proposal.json",dict(net=net,pin=pin,access=access,op=operation,
                                  required_length_mil=length,incomplete_test=short_trial))
    before=manifest(index.parent)
    def edit(win,board,root):
        check(not state_delta(prior,board),"写入起点变化")
        apply(win,board,[operation],access)
    path,board=candidate(cli,index,spec,edit,render=[-345,945,90,-990])
    calculated=audit_board(path,spec,load(out/"re-sch.json"),board)
    save(out/"review.json",calculated)
    report(calculated,out/"review.md")
    outcome=compare_change(prior,load(out/"saved.json"),board,base,calculated,access,
                           load(out/"source-hashes.json"),load(out/"before-sch.json"),load(out/"re-sch.json"))
    compare_ops(outcome,[operation])
    check(before==manifest(index.parent),"原件未保持")
    if outcome["accepted"]:
        outcome["selected"]="design"
    else:
        outcome["selected"]="backup"
        backup=next((out/"backup").rglob("*.eprj3"))
        outcome["restored"]=verify_rollback(cli,backup,prior)
    save(out/"decision.json",outcome)
    check(outcome["accepted"] is not short_trial, "候选结论与测试目标不符，请复查 decision.json")
    return dict(accepted=outcome["accepted"],selected=outcome["selected"],
                delta_mm=outcome["length_change_mm"],drc=[outcome["drc_before"],outcome["drc_after"]],
                new=len(outcome["new_issues"]),reasons=outcome["reasons"])
