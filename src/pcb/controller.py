"""STM32 双层独立教学板。先核对实测焊盘，固定主控和接口，再生成基准布线。"""
from src.eda.client import check,load,save
from src.eda.flow import HOME
from src.geometry.bodies import outlines
from src.geometry.drill import manufacture
from src.inspection.silk import inspect
from src.optimization.gate import state_delta
from .actions import apply,by_ref,candidate,move,pins,policy,rules,trusted_design,xy

VIEW=[-100,2200,70,-1570]
# 机械输入为本案例选定的封装原点与旋转角，单位 mil、度。布线必须再读取各引脚。
TARGETS={
    "U1":[1060,-750,270],"J1":[1750,-680,90],"J2":[365,-315,0],
    "X1":[675,-730,270],"C8":[505,-660,180],"C9":[505,-805,180],
    "C1":[1158.4,-1250,180],"C2":[1385,-651.6,270],"C3":[961.6,-415,0],
    "C4":[585,-315,0],"C5":[875,-973,180],"C6":[745,-1080,180],
    "C10":[805,-492,180],"C7":[714,-920,180],"R1":[1120,-410,270],"R2":[1010,-1050,180],
}
LABELS={"C10":[752,-441],"U1":[1272,-932],"J1":[1717,-953],"J2":[328,-222],"X1":[645,-555],"C1":[1127,-1330],
        "C2":[1445,-675],"C3":[930,-362],"C4":[555,-262],
        "C5":[850,-1054],"C6":[714,-1160],"C7":[683,-1000],
        "C8":[477,-608],"C9":[473,-885],"R1":[1189,-434],"R2":[979,-1130]}


def design():
    return load(HOME/"examples/case01.json")


def protections(board,spec):
    check(board["count"]==2 and sorted(c["ref"] for c in board["components"] if c["locked"])==spec["protected"],
          "层数或受保护器件不符")


def position(cli,source):
    spec=design()
    original=trusted_design(source,spec)
    prior=load(source/"re-pcb.json")
    check(prior["count"]==2 and not any(prior[k] for k in ("frames","lines","vias","fills","pours")),
          "主控案例只接收未布线底稿")
    check(set(by_ref(prior))==set(TARGETS),"底稿器件清单不符")
    def build(win,board,out):
        check(not state_delta(board,prior),"重开底稿与输入不同")
        ops=[move(board,k,*v) for k,v in TARGETS.items()]
        ops.append(dict(kind="frame",box=spec["frame"],width=rules(board)["width"]))
        apply(win,board,ops,policy(board,refs=TARGETS,kinds=["move","frame"],init=True))
        placed=win.step("pcb")
        check(not any(c["locked"] for c in placed["components"]),"新底板预期尚未锁定")
        save(out/"placed.json",placed)
        labels=[dict(kind="label",id=by_ref(placed)[k]["id"],ref=k,to=v) for k,v in LABELS.items()]
        # 以连接器实测引脚位置确定标注，避免把自定义 SWD 丝印贴到相反的引脚。
        p=pins(placed)
        for n,net,title in [(1,"VDD33","VTREF"),(2,"SWDIO","SWDIO"),(3,"GND","GND"),(4,"SWCLK","SWCLK")]:
            pad=p["J1."+str(n)]
            check(pad["net"]==net,"J1 调试接口不符")
            labels.append(dict(kind="legend",text=title,to=[pad["x"]+110,pad["y"]-20]))
        for n,net,title in [(1,"VDD33","3V3"),(2,"GND","0V")]:
            pad=p["J2."+str(n)]
            check(pad["net"]==net,"J2 电源接口不符")
            labels.append(dict(kind="legend",text=title,to=[pad["x"]-42,pad["y"]-134]))
        labels.append(dict(kind="legend",text="PCB-MENTOR",to=[887,-181]))
        apply(win,placed,labels,policy(placed,refs=LABELS,kinds=["label","legend"],init=True))
        # 保护件一经锁定，关联位号同样禁止移动。仅在本次新建的未锁底板完成标注后锁定。
        locks=[move(placed,k,*xy(by_ref(placed)[k]),lock=True) for k in spec["protected"]]
        apply(win,placed,locks,policy(placed,refs=spec["protected"],kinds=["move"],init=True))
        protections(win.step("pcb"),spec)
        save(out/"positions.json",dict(ops=ops,labels=labels,locks=locks))
    root=cli.output
    path,b=candidate(cli,original,spec,build,render=VIEW,gerber=True)
    check(not state_delta(load(root/"saved.json"),b),"机械基准重开不一致")
    protections(b,spec)
    boxes=outlines(path,b)
    save(root/"bodies.json",boxes)
    save(root/"holes-verified.json",manufacture(root,path,b))
    legends=inspect(root,path,b)
    save(root/"legends.json",legends)
    check(set(boxes)==set(TARGETS) and legends["ok"],"封装外形或位号需复核")
    return dict(purpose="未布线主控机械基准",parts=len(boxes),locked=spec["protected"],
                pads=b["padCount"],drc=b["drc"]["groups"])


def verify_exports(root,index,b,spec):
    from src.inspection.probe import exported
    from src.inspection.controller import ground_proof
    evidence={}
    for name,obtain in [("silk",lambda:inspect(root,index,b)),
                        ("holes-verified",lambda:manufacture(root,index,b)),
                        ("probe-check",lambda:exported(root,b,spec)),
                        ("ground",lambda:ground_proof(root,b))]:
        evidence[name]=obtain()
        save(root/(name+".json"),evidence[name])
    holes=evidence["holes-verified"]
    check(len(holes)==6 and all(row["file_match"] for row in holes),"两组排针的实际钻孔证据不全")
    check(evidence["silk"]["ok"],"位号或接口标记与焊盘重叠")
    return evidence


def route(cli,source):
    from src.geometry.drill import file_view
    from src.routing.controller import plan
    from src.inspection.review import audit_board,report
    from src.inspection.controller import measure
    from src.routing.clearance import validate_copper
    spec=design()
    index=trusted_design(source,spec)
    prior=load(source/"re-pcb.json")
    protections(prior,spec)
    check(not state_delta(load(source/"saved.json"),prior),"底板重开不一致")
    check(inspect(source,index,prior)["ok"] and set(outlines(index,prior))==set(TARGETS),"外形或位号未核实")
    ops,access=plan(file_view(index,prior)[0],spec)
    root=cli.output
    save(root/"plan.json",dict(ops=ops,policy=access))
    def build(win,board,out):
        check(not state_delta(board,prior),"布线起点变化")
        apply(win,board,ops,access)
    path,b=candidate(cli,index,spec,build,render=VIEW,gerber=True)
    protections(b,spec)
    check(not state_delta(load(root/"saved.json"),b),"布线持久化复核失败")
    check(set(state_delta(prior,b))=={"lines","vias","fills"},"布线超出许可范围")
    result=audit_board(path,spec,load(root/"re-sch.json"),b)
    save(root/"review.json",result)
    report(result,root/"review.md")
    check(result["ok"],"电气或几何检查未通过，请复核 review.json")
    validate_copper(file_view(path,b)[0],spec)
    analysis=measure(b,spec)
    save(root/"paths.json",analysis)
    verify_exports(root,path,b,spec)
    return dict(connected=result["physical"]["matched"],drc=result["drc_details"],
                length_mm=result["length_mm"],vias=result["vias"],
                decoupling_mm={k:v["total_mm"] for k,v in analysis["pairs"].items()})
