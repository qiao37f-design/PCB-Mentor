"""分别审核预期网络、铜图元、板框、网表和编辑器原生结果。"""
from itertools import combinations
import json
import math
from src.eda.client import check
from src.geometry.bodies import outlines
from src.geometry.contact import connectivity,rectangle,edges,EPS
from src.pcb.actions import rules, MIL, pins, xy, by_ref
from src.schematic.nets import verify


def arc_length(arc):
    angle=abs(math.radians(arc["angle"]))
    check(0<angle<2*math.pi,"弧角不支持")
    return math.dist(arc["start"],arc["end"])*angle/(2*math.sin(angle/2))


def finding(code,refs,nets,position,actual,source,impact,fix,verify_by,level="错误"):
    return dict(code=code,refs=sorted(set(refs)),nets=sorted(set(nets)),position=position,unit="mil",
                actual=actual,source=source,level=level,impact=impact,fix=fix,verify=verify_by)


def check_shapes(board, bodies):
    results=[]
    parts=by_ref(board)
    frame=rectangle(board["frames"][0]["source"]) if len(board["frames"])==1 else None
    if not frame:
        results.append(finding("FRAME",[],[],None,"未取得唯一闭合矩形","板框层 11","不能证明器件均在板内",
                     "指定正确板框或补充非矩形轮廓算法","用板框导出文件逐边核对","待确认"))
    for ref,c in parts.items():
        box=bodies.get(ref)
        nets=[p["net"] for p in c["pads"] if p["net"]]
        if not box:
            results.append(finding("BODY",[ref],nets,xy(c),"无可信矩形外形","当前封装 COMPONENT_SHAPE",
                           "不能确认实体占位","核对封装与装配图","补充矩形包络或适用的多边形判定","待确认"))
        elif frame:
            margins=[box[0]-frame[0],box[1]-frame[1],frame[2]-box[2],frame[3]-box[3]]
            if min(margins)<-EPS:
                side=["左","下","右","上"][margins.index(min(margins))]
                results.append(finding("OUTSIDE",[ref],nets,box,
                    f"{side}边越界 {-min(margins):.4f} mil","板框层与封装实体层投影","器件可能伸出板外",
                    "核对允许悬边范围，按授权内移并重布","重开并测四边余量，另查装配图"))
    for a,b in combinations(sorted(bodies),2):
        if parts[a]["layer"]!=parts[b]["layer"]:
            continue
        u,v=bodies[a],bodies[b]
        box=[max(u[0],v[0]),max(u[1],v[1]),min(u[2],v[2]),min(u[3],v[3])]
        if box[2]-box[0]>EPS and box[3]-box[1]>EPS:
            nets=[p["net"] for c in (parts[a],parts[b]) for p in c["pads"] if p["net"]]
            results.append(finding("OVERLAP",[a,b],nets,box,
                f"层 {parts[a]['layer']}，重叠 {(box[2]-box[0])*(box[3]-box[1]):.3f} mil²",
                "同侧实体层矩形相交","贴装干涉","分离元件并复核布线","复查重叠面积和装配间距"))
    return results


def issues(board,spec,sch,bodies):
    rows=check_shapes(board,bodies)
    rule=rules(board)
    pinmap=pins(board)
    net_checks=verify(spec,sch,board)
    copper=connectivity(board,spec["nets"])
    def related(net):
        return [p.split(".")[0] for p in spec["nets"].get(net,[])]
    for source,checklist in net_checks.items():
        for name,delta in checklist["errors"].items():
            rows.append(finding("NET",related(name),[name],None,
                         "缺少 "+str(delta["missing"])+"，额外 "+str(delta["extra"]),source+" 比对预期引脚表",
                         "电气连接与设计意图不一致","核实引脚映射与网络命名","重新导出双格式网表并核对实际焊盘"))
    for msg in copper["unknown"]:
        rows.append(finding("EVIDENCE",[],[],None,msg,"铜几何核验支持范围","不能证明物理连通",
                            "核对层、极性和实际制造数据","补齐缺失证据后再测","待确认"))
    if not copper["unknown"]:
        for net,item in copper["nets"].items():
            if len(item["groups"])!=1 or item["missing"]:
                where={p:xy(pinmap[p]) for p in spec["nets"][net] if p in pinmap}
                rows.append(finding("OPEN",related(net),[net],where,
                    f"{len(item['groups'])} 组独立焊盘 {item['groups']}，缺失 {item['missing']}",
                    "预期连接表与同层铜接触、通孔连通分量","同名焊盘实际断开",
                    "沿同网铜线排查悬空端，按间距补线","重开后须为单一连通分量并通过原生检查"))
    for pair in copper["shorts"]:
        refs=[r for net in pair["nets"] for r in related(net)]
        rows.append(finding("SHORT",refs,pair["nets"],pair["at"],
                    f"层 {pair['layers']} 上异网接触，图元 {pair['items']}，几何间隙指标 {pair['gap']} mil",
                    "铜图元的同层相交，点为相交包围盒中心","不同网络短接",
                    "移开冲突铜线并按原规则复核","重开后无异网接触，核对 DRC 的冲突对象"))
    for segment in board["lines"]:
        w=segment["width"]
        if not rule["minimum"]-EPS<=w<=rule["maximum"]+EPS:
            rows.append(finding("WIDTH",related(segment["net"]),[segment["net"]],[segment["start"],segment["end"]],
                f"层 {segment['layer']}，{w:g} mil，允许范围 {rule['minimum']:g} 至 {rule['maximum']:g} mil",
                rule["source"]+" / Track","违反当前板的线宽限制","按原规则修改该段，禁止降低硬性限制",
                "重开后复测线宽及原生检查"))
    for p in sch["drc"]:
        rows.append(finding("SCH",[],[p.get("net") or ""],None,p.get("rule",str(p.get("type"))),
                            "原理图原生检查","逻辑连接需复核","回到原理图定位问题","再次执行原理图检查",
                            "警告" if p.get("type")=="warn" else "错误"))
    for err in board["drc"]["issues"]:
        target=err["objects"]
        related_pins={k:xy(p) for k,p in pinmap.items() if p.get("id") in target}
        segments=[(l["start"],l["end"]) for l in board["lines"] if l["id"] in target]
        rows.append(finding("DRC",[k.split(".")[0] for k in related_pins],[err["name"]],
                   related_pins or segments or None,
                   str(err.get("kind") or err["group"])+" "+str(err.get("ref",""))+" "+str(target),
                   "编辑器 "+str(err.get("rule",""))+" / "+err["group"],"当前规则检查不通过",
                   "依据原生明细定位并修正冲突对象","在同一规则配置下重跑详细和布尔检查"))
        rows[-1]["identity"]=dict(group=err["group"],kind=err.get("kind"),rule=err.get("rule"),
                                  objects=sorted(target),net=err["name"])
    return rows,net_checks,copper


def audit_board(index,spec,sch,board,bodies=None):
    from src.geometry.drill import file_view
    holes=[]
    if index:
        board,holes=file_view(index,board)
    if bodies is None:
        bodies=outlines(index,board)
    items,checks,copper=issues(board,spec,sch,bodies)
    tracks=[x for x in board["lines"] if x["layer"] in {l["id"] for l in board["layers"]}]
    length=sum(math.dist(t["start"],t["end"]) for t in tracks)+sum(arc_length(a) for a in board["arcs"])
    drc=board["drc"]
    valid=drc["pass"] is True and not drc["groups"] and not drc["issues"]
    allowed=valid and all(c["ok"] for c in checks.values()) and copper["ok"] and not items
    return dict(editor=board["editor"],unit="mil",checks=checks,physical=copper,bodies=bodies,holes=holes,
                drc_ok=valid,drc_details=len(drc["issues"]),drc_groups=len(drc["groups"]),
                length_mm=round(length*MIL,6),vias=len(board["vias"]),findings=items,ok=allowed)


def report(result,target):
    def present(o):
        return json.dumps(o,ensure_ascii=False).replace("|","/") if o else "待核或不适用"
    c=result["physical"]
    head="样板范围内通过" if result["ok"] else "未通过，保留原件"
    lines=["# 智绘PCB · 工程检查", "", f"**{head}**　｜　EDA {result['editor']}　｜　原始坐标为 mil", "",
           f"物理布通 {c['matched']}/{c['total']} 个必连网络，异网接触 {len(c['shorts'])} 处。"
           f"原生 DRC {result['drc_groups']} 组、{result['drc_details']} 条明细。"
           f"中心线总长 {result['length_mm']:g} mm，过孔 {result['vias']} 个。", "",
           "## 连接表核对","", "| 证据 | 完全匹配的网络 |","|---|---|"]
    names={"schematic":"原理图引脚","sch_pads":"原理图 PADS","board_pads":"PCB PADS","pad_membership":"焊盘归属"}
    for name,t in result["checks"].items():
        lines.append(f"| {names[name]} | {t['matched']}/{t['total']} |")
    lines.extend(["","## 问题与复查",""])
    for i,v in enumerate(result["findings"],1):
        lines.extend([f"### {i}　{v['level']} · {v['code']}　{', '.join(v['refs'])}　{' / '.join(v['nets'])}",
                      "",v["actual"],"",f"- 位置 {present(v['position'])}，长度单位 mil。",
                      f"- 依据为{v['source']}。{v['impact']}。",f"- {v['fix']}。{v['verify']}。",""])
    if not result["findings"]:
        lines.extend(["本次已实现且有充分输入的检查没有发现问题。",""])
    for drill in result.get("holes",[]):
        if not drill["consistent"]:
            lines.extend([f"孔径复核 · {drill['pin']} 接口原值 {drill['api_raw']}，"
                          f"封装孔径 {drill['library_mil']} mil。计算采用已关闭文件中的封装数据，制板前另核钻孔表。",""])
    lines.extend(["范围限于给定连接表、可识别铜几何、矩形板框与器件外形、当前规则及原生检查。"
                  "此结论未评估全部电气参数、热设计、信号完整性或量产可行性。",""])
    with target.open("x",encoding="utf-8") as f:
        f.write("\n".join(row.rstrip() for row in lines))
