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
