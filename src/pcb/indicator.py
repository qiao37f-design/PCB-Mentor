"""三器件指示电路的可审计候选布局、45 度连线和重开验收。"""
import math
from time import monotonic
from src.eda.client import Client,check,fresh_dir,load,save
from src.eda.flow import HOME
from src.geometry.drill import manufacture
from src.geometry.bodies import outlines
from src.geometry.contact import rectangle,shapes,connectivity
from src.inspection.review import audit_board,report
from src.inspection.silk import inspect
from src.optimization.gate import state_delta
from src.schematic.indicator import design,generate
from . import indicator_search as search
from .actions import (MIL,rules,pins,apply,move,by_ref,policy,line,xy,candidate,trusted_design)


def route(spec,points,width):
    """端子两侧各向外展开，中间一根水平线。间距不足时不产生替代细线。"""
    segments=[]
    for net,(p,q) in spec["nets"].items():
        a,b=points[p],points[q]
        if net=="GND":
            a,b=b,a
        if net=="LED_A":
            check(a[1]==b[1] and a[0]<b[0],"阳极未与串联电阻对齐")
            path=[a,b]
        else:
            dx=abs(a[0]-b[0])
            span=(a[1]-b[1]-dx)/2
            check(dx>0 and span>width,"端子空间不足，无法用规定线宽形成折线")
            path=[a,[a[0],round(a[1]-span,4)],[b[0],round(b[1]+span,4)],b]
        segments.extend(line(net,s,t,width) for s,t in zip(path,path[1:]))
    return segments


def projected_pads(board,targets):
    parts=by_ref(board)
    projections={}
    for ref,(x,y0,rot) in targets.items():
        c=parts[ref]
        sign=1 if rot==0 else -1
        for p in c["pads"]:
            # 候选使用放置前有限精度的读数。焊盘实际落点必须在移动后重新读取。
            mid=sum(k["x"] for k in c["pads"])/2
            projections[ref+"."+p["n"]]=[round(x+sign*(p["x"]-mid),1),y0]
    return projections


def verify_routes(board,spec):
    expected=route(spec,{k:xy(p) for k,p in pins(board).items()},rules(board)["width"])
    def key(s):
        return (s["net"],s["layer"],tuple(s["start"]),tuple(s["end"]),s["width"])
    check(not board["vias"] and not board["arcs"] and sorted(map(key,expected))==sorted(map(key,board["lines"])),
          "按重开焊盘复建的走线与实际线段不符")
    return round(MIL*sum(math.dist(s["start"],s["end"]) for s in expected),6)


def choices(board,spec,bodies):
    m=spec["mechanical"]
    parts=by_ref(board)
    check(set(parts)==set(bodies)=={"J1","R1","D1"} and all(c["rot"]==0 and c["layer"]==1
          for c in parts.values()),"机械轮廓或初始姿态不明")
    ps=pins(board)
    check(ps["J1.1"]["x"]<ps["J1.2"]["x"] and ps["R1.1"]["x"]<ps["R1.2"]["x"] and
          ps["D1.1"]["x"]>ps["D1.2"]["x"],"端子或 LED 封装方向已变化，需人工复核")
    width=rules(board)["width"]
    options=[]
    for y in m["axis_y"]:
        targets={**m["fixed"],"R1":[m["component_x"]["R1"],y,0],"D1":[m["component_x"]["D1"],y,180]}
        projections=projected_pads(board,targets)
        boxes={}
        for ref,(x,y0,rot) in targets.items():
            u,v,r,s=bodies[ref]
            boxes[ref]=[x-(r-u)/2,y0-(s-v)/2,x+(r-u)/2,y0+(s-v)/2]
        frame=m["frame"]
        check(all(frame[0]<a<c<frame[2] and frame[1]<b<d<frame[3] for a,b,c,d in boxes.values()),
              "存在越界候选，机械输入需要重新校核")
        check(boxes["R1"][2]<boxes["D1"][0] and
              max(boxes["R1"][3],boxes["D1"][3])<boxes["J1"][1],"器件间发生干涉")
        segments=route(spec,projections,width)
        length=sum(math.dist(s["start"],s["end"]) for s in segments)*MIL
        options.append(dict(targets=targets,predicted_mm=round(length,6),
                            input_gap_mil=round(boxes["J1"][1]-max(boxes["R1"][3],boxes["D1"][3]),5)))
    return sorted(options,key=lambda v:v["predicted_mm"])


def source_design(source):
    data=load(HOME/"examples/indicator.json")
    intent=load(source/"intent.json")
    check(isinstance(intent,dict) and isinstance(intent.get("request"),str),"请提供指示板的原始底稿目录")
    data["request"]=intent["request"]
    return design(data)


def layout(cli,source,*,strategy="template",obstacles=()):
    start=monotonic()
    boxes=search.options(strategy,obstacles)
    learned=strategy=="learned"
    spec=source_design(source)
    if learned:
        # 单独从已确认的底稿进入时也要先拒绝已知无解条件。
        search.preflight(spec["requirements"]["limit_ma"],obstacles=boxes)
    index=trusted_design(source,spec)
    prior=load(source/"re-pcb.json")
    check(not prior["frames"] and not prior["lines"] and not prior["vias"] and prior["count"]==2,
          "工程并非未布线的指示板")
    rows=choices(prior,spec,outlines(index,prior))
    root=cli.output
    save(root/"options.json",rows)
    target=rows[0]["targets"]
    plan=None
    def build(win,board,out):
        nonlocal plan
        check(not state_delta(prior,board),"布线起点发生变化")
        rule=rules(board)
        width=rule["width"]
        ops=[move(board,ref,*at,lock=ref=="J1") for ref,at in target.items()]
        ops.append(dict(kind="frame",box=spec["frame"],width=width))
        access=policy(board,refs=by_ref(board),kinds=["move","frame"],init=True)
        apply(win,board,ops,access)
        placed=win.step("pcb")
        save(out/"placed.json",placed)
        verify_placement(placed,spec,target)
        points={label:xy(pin) for label,pin in pins(placed).items()}
        baseline=route(spec,points,width)
        if learned:
            search.check_frame(board,placed)
            plan=search.propose(placed,spec,boxes)
            save(out/"route-proposal.json",plan)
            paths=plan["ops"]
        else:
            paths=baseline
        # 文字统一正向并置于器件下方。D1 封装本身必须保持真实引脚所需的 180 度。
        labels=[dict(kind="label",ref=r,id=by_ref(placed)[r]["id"],to=[target[r][0]-28,target[r][1]-100])
                for r in ("R1","D1")]
        labels.extend(dict(kind="legend",text=t,to=at) for t,at in
                      [("3V3",[64,-157]),("GND",[450,-157]),("PCB-MENTOR",[160,-515])])
        permit=policy(placed,refs=["D1","R1"],nets=spec["nets"],kinds=["line","label","legend"],init=True)
        save(out/"operations.json",[dict(policy=access,ops=ops),dict(policy=permit,ops=paths+labels)])
        # 模拟同层路径只用于写前排障，验收仍要使用实际保存重开的图元。
        simulated=dict(placed,lines=[dict(s,id="test"+str(i)) for i,s in enumerate(paths)])
        check(connectivity(simulated,spec["nets"])["ok"],"布线预检未通过")
        copper,unknown=shapes(simulated)
        check(not unknown,"预检存在未知实体")
        for a in copper:
            if not a.key.startswith("test"):
                continue
            for b in copper:
                if a.net!=b.net:
                    clearance=rule["pad_clearance"] if b.pin else rule["clearance"]
                    check(a.gap(b)>=clearance-1e-7,f"{a.net} 从 {a.a} 到 {a.b} 与 {b.pin or b.net} 间距不足")
        apply(win,placed,paths+labels,permit)
        if learned:
            # 回执不足或当前读数不符时在保存前停止，不重发 edit。
            drawn=win.step("pcb")
            save(out/"drawn.json",drawn)
            verify_placement(drawn,spec,target)
            search.confirm(placed,drawn,spec,plan,boxes)
    expected=load(source/"design-hashes.json")["reopened"] if learned else None
    path,after=candidate(cli,index,spec,build,render=[-185,785,80,-640],gerber=True,
                         expected_source=expected)
    review=audit_board(path,spec,load(root/"re-sch.json"),after)
    source_hash=load(root/"source-hashes.json")
    drills=manufacture(root,path,after)
    save(root/"holes-verified.json",drills)
    save(root/"review.json",review)
    report(review,root/"review.md")
    verify_placement(after,spec,target)
    if learned:
        placed=load(root/"placed.json")
        check(plan==load(root/"route-proposal.json"),"保存的布线提案与本次操作不符")
        for actual in (load(root/"saved.json"),after):
            verify_placement(actual,spec,target)
            check(search.confirm(placed,actual,spec,plan,boxes)==review["length_mm"],
                  "重开后的实测长度复核不符")
    else:
        check(verify_routes(after,spec)==review["length_mm"],"重开后的实测长度复核不符")
    silk=inspect(root,path,after)
    save(root/"silk.json",silk)
    check(silk["ok"] and sorted(v["text"] for v in after["silk"])==["3V3","GND","PCB-MENTOR"],
          "标注或丝印未通过，请保持基准不动")
    from src.inspection.probe import exported
    probe=exported(root,after,spec)
    save(root/"probe-check.json",probe)
    delta=state_delta(load(root/"saved.json"),after)
    check(review["ok"] and review["physical"]["matched"]==3 and after["count"]==2 and
          len(drills)==2 and all(r["file_match"] for r in drills) and not delta and
          source_hash["before"]==source_hash["after"]==source_hash["backup"],
          "指示板没有满足全部复验条件，保留基准")
    result=dict(editor=review["editor"],accepted=True,parts=len(after["components"]),pads=after["padCount"],
                layers=after["count"],connected=review["physical"]["matched"],shorts=len(review["physical"]["shorts"]),
                drc=review["drc_details"],locked=["J1"],led_pin_1=pins(after)["D1.1"]["net"],
                led_pin_2=pins(after)["D1.2"]["net"],candidates=len(rows),length_mm=review["length_mm"],
                vias=review["vias"],tracks=len(after["lines"]),reopen_changes=delta,
                elapsed_s=round(monotonic()-start,2),resistor=next(p["supplier"] for p in spec["parts"] if p["ref"]=="R1"))
    if learned:
        # 只有所有原验收项和新策略核对均通过，才标记为实机重开成功。
        baseline=route(spec,{k:xy(p) for k,p in pins(placed).items()},rules(placed)["width"])
        result["routing"]=search.finish(root,placed,spec["requirements"]["limit_ma"],
                                        baseline,plan,boxes,reopened=True)
    save(root/"result.json",result)
    from src.reporting.indicator import render
    render(root,root/"indicator.md",probe)
    return result


def verify_placement(board,spec,target):
    for ref,c in by_ref(board).items():
        check(all(abs(a-b)<.001 for a,b in zip([c["x"],c["y"],c["rot"]],target[ref])) and
              c["locked"]==(ref=="J1") and c["layer"]==1,"定位或保护状态不符 "+ref)
    check(len(board["frames"])==1 and list(rectangle(board["frames"][0]["source"]) or ())==spec["frame"],
          "机械边界与输入不符")
    actual=pins(board)
    check(len(actual)==6 and all(actual[k]["net"]==n for n,ids in spec["nets"].items() for k in ids)
          and actual["D1.1"]["x"]<actual["D1.2"]["x"],"极性或焊盘网络不符")


def full(cli,projects,data,*,strategy="template",obstacles=()):
    boxes=search.options(strategy,obstacles)
    if strategy=="learned":
        search.preflight(design(data)["requirements"]["limit_ma"],obstacles=boxes)
    seed=Client(fresh_dir(cli.output/"logic"),cli.exe)
    generate(seed,projects,data)
    return layout(Client(fresh_dir(cli.output/"board"),cli.exe),seed.output,
                  strategy=strategy,obstacles=boxes)
