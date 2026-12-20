"""独立已知缺陷样本。只在本项目生成的离线工程副本中做故障注入。"""
from src.eda.client import check,load,save
from src.eda.flow import HOME, create
from src.schematic.nets import parallel


def header_bus(spec, parts):
    parts_by_ref={c["ref"]:c for c in parts}
    rnet={k:[n for n in group if not n.startswith("J1.")] for k,group in spec["nets"].items()}
    wires=parallel({"nets":rnet},[c for c in parts if c["ref"]!="J1"])
    header={p["n"]:p for p in parts_by_ref["J1"]["pins"]}
    for wire in wires:
        pin=header[next(n.split(".")[1] for n in spec["nets"][wire["net"]] if n.startswith("J1."))]
        check(pin["direction"]==180,"端子方向与设计不符")
        x=parts_by_ref["R3"]["x"]
        y=wire["lines"][0][-1]
        t=(x+pin["x"])/2
        wire["lines"].extend([[x,y,t,y],[t,y,t,pin["y"]],[t,pin["y"],pin["x"],pin["y"]]])
    return wires


def prototype(cli,projects):
    spec=load(HOME/"examples/case03.json")
    save(cli.output/"targets.json",load(HOME/"examples/faults.json"))
    path,result=create(cli,projects,spec,wire_builder=header_bus)
    save(cli.output/"result.json",result)
    return result


from .actions import (apply,by_ref,candidate,line,move,pins,policy,rules,trim,trusted_design,validate,xy)
from src.inspection.review import audit_board,report


def baseline(win,board,out):
    spec=load(HOME/"examples/case03.json")
    check(set(by_ref(board))=={"J1","R1","R2","R3"} and not board["frames"] and not board["lines"],
          "已知缺陷案例需要未布线的指定工程")
    width=rules(board)["width"]
    layout=[move(board,"J1",300,-135,0,True)]
    layout.extend(move(board,"R"+str(i+1),300,-345-i*205,0) for i in range(3))
    layout.append(dict(kind="frame",box=spec["frame"],width=width))
    access=policy(board,refs=by_ref(board),kinds=["move","frame"],init=True)
    apply(win,board,layout,access)
    placed=win.step("pcb")
    save(out/"placed.json",placed)
    check(by_ref(placed)["J1"]["locked"],"端子未锁定")
    pad=pins(placed)
    route=[]
    for pin in ("1","2"):
        targets=[pad[r+"."+pin] for r in ["J1","R1","R2","R3"]]
        net=targets[0]["net"]
        check(all(p["net"]==net for p in targets),"端点网络不明")
        j,a,b,c=map(xy,targets)
        y=j[1]-88
        chain=[j,[j[0],y],[a[0],round(y-abs(j[0]-a[0]),4)],a,b,c]
        route.extend(line(net,p,q,width) for p,q in zip(chain,chain[1:]) if p!=q)
    grant=policy(placed,nets=placed["nets"],kinds=["line"],init=True)
    apply(win,placed,route,grant)
    save(out/"operations.json",[dict(policy=access,ops=layout),dict(policy=grant,ops=route)])


def reference(cli,source):
    spec=load(HOME/"examples/case03.json")
    path=trusted_design(source,spec)
    check(load(source/"targets.json")==load(HOME/"examples/faults.json"),"样本目标与预登记不同")
    save(cli.output/"targets.json",load(source/"targets.json"))
    p,pcb=candidate(cli,path,spec,baseline,render=[-345,945,90,-990],gerber=True)
    result=audit_board(p,spec,load(cli.output/"re-sch.json"),pcb)
    save(cli.output/"review.json",result)
    report(result,cli.output/"review.md")
    check(result["ok"] and by_ref(pcb)["J1"]["locked"],"基准板未通过，不能用作正常对照")
    return dict(ok=True,locked=["J1"],nets=result["physical"]["matched"],length_mm=result["length_mm"])


from src.eda.client import Refusal, Client, fresh_dir, manifest
from src.optimization.gate import state_delta,object_diff,collection,freeze
from src.inspection.bundle import read_run
import math


def locate(board,net,start_ref,end_ref,endpoint=False):
    pads=pins(board)
    a,b=[xy(next(p for key,p in pads.items() if key.startswith(ref+".") and p["net"]==net))
         for ref in (start_ref,end_ref)]
    found=[]
    for s in board["lines"]:
        if s["net"]!=net:
            continue
        for key,other in (("start","end"),("end","start")):
            if math.dist(s[key],a)<0.2 and (math.dist(s[other],b)<0.2 or
                (endpoint and abs(s[other][0]-b[0])<0.2 and b[1]<s[other][1]<a[1])):
                found.append((s,other,b))
    check(len(found)==1,"目标线段不唯一，拒绝修改")
    return found[0]


def fault_op(board,tag):
    if tag=="F1":
        return move(board,"R1",12,-345)
    if tag=="F2":
        return move(board,"R2",300,-355)
    if tag=="F3":
        s,key,end=locate(board,"BUS_B","R2","R3")
        return trim(s,**{key:[end[0],end[1]+85]})
    if tag=="F4":
        p=pins(board)
        mid=(p["R1.1"]["y"]+p["R2.1"]["y"])/2
        return line("BUS_A",[p["R1.1"]["x"],mid],[p["R1.2"]["x"],mid],rules(board)["width"])
    if tag=="F5":
        s,_,_=locate(board,"BUS_A","R1","R2")
        return trim(s,width=rules(board)["minimum"]*.8)
    raise Refusal("非预登记故障")


def grant_for(board,op):
    return policy(board,refs=[op["ref"]] if "ref" in op else [],
                  nets=[op["net"]] if "net" in op else [],kinds=[op["kind"]],
                  tracks=[op["id"]] if op["kind"] in ("trim","remove") else [])


def matches_target(tag,item,board):
    a=next(f for f in load(HOME/"examples/faults.json")["faults"] if f["id"]==tag)
    if item["code"]!=a["rule"] or not set(a.get("refs",[])).issubset(item["refs"]):
        return False
    if a.get("net") and a["net"] not in item["nets"]:
        return False
    pos=item["position"]
    if tag=="F1":
        return pos[0]<0<pos[2]
    if tag=="F2":
        return pos[0]<300<pos[2] and pos[1]<-350<pos[3]
    if tag=="F3":
        return "R3.2" in pos and any(g==["R3.2"] for g in board["physical"]["nets"]["BUS_B"]["groups"])
    if tag=="F4":
        return set(item["nets"])==set(a["nets"]) and -550<pos[1]<-345
    if tag=="F5":
        return {pos[0][1],pos[1][1]}=={-345,-550}
    return False


def evaluate(snapshot):
    data=read_run(snapshot)
    return audit_board(None,data["spec"],data["sch"],data["board"],data["bodies"])


def standard(source):
    spec=load(HOME/"examples/case03.json")
    index=trusted_design(source,spec)
    check(load(source/"targets.json")==load(HOME/"examples/faults.json"),"预期已变")
    board=load(source/"re-pcb.json")
    check(by_ref(board)["J1"]["locked"] is True and evaluate(source)["ok"],"正常对照不合格")
    return spec,index,board


def permission_check(source):
    _,_,board=standard(source)
    test=move(board,"J1",310,-135)
    free=move(board,"R1",310,-345)
    validate(board,[free],grant_for(board,free))
    try:
        validate(board,[test],grant_for(board,test))
    except Refusal as exc:
        check("锁定件" in str(exc),"未命中锁定保护")
        return dict(id="F6",pass_control=True,denied=True,reason=str(exc),writes=0)
    raise Refusal("权限控制未能拒绝锁定件")


def single_effect(before,after,tag):
    """验证实际变化等于单次预登记操作。只对支路起点允许同网干线原地等宽拆分。"""
    from copy import deepcopy
    expected=deepcopy(before)
    op=fault_op(before,tag)
    if op["kind"]=="move":
        c=by_ref(expected)[op["ref"]]
        dx,dy=op["to"][0]-c["x"],op["to"][1]-c["y"]
        c["x"],c["y"]=op["to"]
        for p in c["pads"]:
            p["x"]+=dx
            p["y"]+=dy
    elif op["kind"]=="trim":
        seg=next(s for s in expected["lines"] if s["id"]==op["id"])
        seg.update({k:v for k,v in op.items() if k in ("start","end","width")})
    elif tag=="F4":
        if state_delta(before,after)!=["lines"]:
            return False
        original=locate(before,op["net"],"R1","R2")[0]
        same={s["id"]:s for s in before["lines"] if s!=original}
        unchanged={s["id"]:s for s in after["lines"] if s["id"] in same}
        if freeze(same)!=freeze(unchanged):
            return False
        def as_tracks(items):
            return collection([{k:v for k,v in s.items() if k not in ("id","kind")} for s in items])
        changed=as_tracks([s for s in after["lines"] if s["id"] not in same])
        branch=dict(op,locked=False)
        split=[dict(original,end=op["start"]),dict(original,start=op["start"])]
        return changed in (as_tracks([branch,original]),as_tracks([branch,*split]))
    else:
        return False
    return not state_delta(expected,after)


def inject(cli,source,tag):
    spec,index,reference_board=standard(source)
    save(cli.output/"targets.json",load(source/"targets.json"))
    def build(win,board,out):
        check(not state_delta(reference_board,board),"注入前副本状态不一致")
        op=fault_op(board,tag)
        access=grant_for(board,op)
        save(out/"injection.json",dict(case=tag,operation=op,access=access))
        apply(win,board,[op],access,fault=True)
    p,board=candidate(cli,index,spec,build,render=[-345,945,90,-990])
    measured=audit_board(p,spec,load(cli.output/"re-sch.json"),board)
    save(cli.output/"review.json",measured)
    report(measured,cli.output/"review.md")
    changes=state_delta(load(cli.output/"saved.json"),board)
    delta=object_diff(reference_board,board)
    hits=[x for x in measured["findings"] if matches_target(tag,x,measured)]
    single=single_effect(reference_board,board,tag)
    passed=(len(hits)>0 and not changes and not measured["ok"] and single and
            freeze(by_ref(board)["J1"])==freeze(by_ref(load(cli.output/"before-pcb.json"))["J1"]))
    result=dict(id=tag,detected=passed,matches=hits,changed_on_reopen=changes,only_expected_change=single,
                codes=[e["code"] for e in measured["findings"]],drc=board["drc"]["groups"],diff=delta)
    save(cli.output/"test.json",result)
    print(tag,"已检出" if passed else "未通过",result["codes"],flush=True)
    check(passed,"检测或重开不符，检查 test.json")
    return result


def suite(cli,source,tags):
    order=tags or ["F3","F1","F2","F4","F5"]
    check(len(order)==len(set(order)), "存在重复注入命令")
    response={"protection":permission_check(source),"cases":{}}
    baseline=evaluate(source)
    bad={row["code"] for row in baseline["findings"]}
    response["negative"]={r["id"]:r["rule"] not in bad for r in load(source/"targets.json")["faults"][:5]}
    response["negative"]["F6"]=response["protection"]["pass_control"]
    for tag in order:
        sub=Client(fresh_dir(cli.output/tag),cli.exe)
        try:
            response["cases"][tag]=inject(sub,source,tag)["detected"]
        except (Refusal,ValueError,OSError) as err:
            print(tag,"已中止",str(err)[:190],flush=True)
            response["cases"][tag]=False
    save(cli.output/"suite.json",response)
    check(all(response["cases"].values()) and all(response["negative"].values()),"存在未通过对照")
    return response
