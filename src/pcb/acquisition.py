"""多层采集案例。先在单独底板核对层序和实际焊盘，再生成两份同源对照。"""
from src.eda.client import load,save,check
from src.eda.flow import HOME
from src.optimization.gate import state_delta
from .actions import candidate,by_ref,pins,xy,policy,apply,rules,move,trusted_design

BOUNDS=[-300,2200,85,-1485]
TARGETS={"U1":[900,-700,270],"J1":[890,-160,0],"J2":[210,-800,270],
         "J3":[1660,-610.6,270],"J4":[1390,-1200,0],"J5":[210,-370,270],
         "R1":[1360,-530.9,270],"R2":[1420,-690.3,90],"R3":[510,-350,270],
         "C1":[1120,-700,0]}


def design(count=4):
    check(type(count) is int and count in (4,6,8),"采集教学样板只支持 4、6、8 层")
    spec=load(HOME/"examples/case02.json")
    if count!=4:
        spec.update(title=f"Case 05 · ADS1115 {count} 层布局与约束",
                    request=f"建立 {count} 层独立样板，核实逻辑铜层、锁定接口、网络及制造输出。物理叠层待确认。")
        spec["expected"]["layers"]=count
    return spec


def position(cli,source,count=4):
    spec=design(count)
    # 多层变体共用同一份两层无布线底稿，它的原始意图应保持不变。
    original=trusted_design(source,design())
    previous=load(source/"re-pcb.json")
    check(previous["count"]==2 and not previous["frames"] and not previous["lines"],"采集底稿状态不符合")
    def build(win,board,out):
        check(not state_delta(board,previous),"起点变化")
        ops=[dict(kind="layers",count=count)]
        ops.extend(move(board,k,*v,lock=k in spec["protected"]) for k,v in TARGETS.items())
        ops.append(dict(kind="frame",box=spec["frame"],width=rules(board)["width"]))
        grant=policy(board,refs=TARGETS,kinds=["move","frame","layers"],init=True)
        apply(win,board,ops,grant)
        placed=win.step("pcb")
        locations={"R1":[1410,-558],"R2":[1470,-758],"R3":[385,-372],"U1":[867,-577],"C1":[1090,-655]}
        labels=[dict(kind="label",id=by_ref(placed)[ref]["id"],ref=ref,to=at) for ref,at in locations.items()]
        apply(win,placed,labels,policy(placed,refs=locations,kinds=["label"],init=True))
        save(out/"positions.json",dict(ops=ops,labels=labels))
    path,b=candidate(cli,original,spec,build,render=BOUNDS,gerber=True,
                     expected_source=load(source/"design-hashes.json")["saved"])
    check(not state_delta(load(cli.output/"saved.json"),b),"重开底板变化")
    check(b["count"]==count and len(set(t["id"] for t in b["layers"]))==len(b["layers"])==count
          and sorted(k for k,c in by_ref(b).items() if c["locked"])==spec["protected"],
          "目标层数或锁定清单不符")
    if count!=4:
        from src.inspection.stack import layout
        save(cli.output/"stack-layout.json",layout(b,spec,TARGETS))
    return dict(layers=[t["id"] for t in b["layers"]],pads=b["padCount"],locked=spec["protected"],
                drc=b["drc"]["groups"],purpose=f"未布线 {count} 层机械底板")


def route(cli,source,missing=False,count=4):
    from src.routing.acquisition import plan
    from src.inspection.review import audit_board,report
    from src.geometry.drill import manufacture
    from src.inspection.probe import exported
    from src.inspection.stack import layout,route_policy
    spec=design(count)
    index=trusted_design(source,spec)
    prior=load(source/"re-pcb.json")
    check(not state_delta(load(source/"saved.json"),prior) and prior["count"]==count
          and not prior["lines"] and not prior["fills"] and not prior["vias"],"机械基准不符")
    if count!=4:
        save(cli.output/"stack-baseline.json",layout(prior,spec,TARGETS))
    check(sorted(c["ref"] for c in prior["components"] if c["locked"])==spec["protected"],"保护对象不符")
    ops=plan(prior,spec,missing)
    grant=policy(prior,nets=prior["nets"],kinds=["line","via","fill"],init=True)
    root=cli.output
    save(root/"plan.json",dict(ops=ops,policy=grant,missing=missing))
    def build(win,board,out):
        check(not state_delta(prior,board),"布线前基线变化")
        apply(win,board,ops,grant)
    path,b=candidate(cli,index,spec,build,render=BOUNDS,gerber=True,
                     expected_source=load(source/"design-hashes.json")["saved"])
    if count!=4:
        save(root/"stack-reopen.json",dict(layout=layout(b,spec,TARGETS),routing=route_policy(b,count)))
    result=audit_board(path,spec,load(root/"re-sch.json"),b)
    save(root/"review.json",result)
    report(result,root/"review.md")
    check(not state_delta(load(root/"saved.json"),b),"布线重开结果不一致")
    check(set(state_delta(prior,b))=={"lines","vias","fills"},"布线超出范围")
    save(root/"holes-verified.json",manufacture(root,path,b))
    save(root/"probe-check.json",exported(root,b,spec))
    check(result["ok"],"电气检查未通过，请复核 review.json")
    summary=dict(connected=result["physical"]["matched"],drc=result["drc_details"],missing=missing,
                 length_mm=result["length_mm"],vias=result["vias"],fills=len(b["fills"]))
    if count!=4:
        from src.inspection.case05 import inspect_route
        receipt=inspect_route(root,count,missing)
        save(root/"manufacturing-check.json",receipt)
        summary.update(reference=receipt["reference"]["status"],interface_mm=receipt["reference"]["tail_mm"],
                       physical=receipt["physical"])
    return summary
