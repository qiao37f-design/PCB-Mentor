"""复算主控板的三份实机读数。只认本案例的位号、测试板、制造输出和受限改动。"""
from copy import deepcopy
from hashlib import sha256
from zipfile import ZipFile
from src.eda.client import check,load,save,Refusal
from src.eda.flow import HOME
from src.geometry.drill import file_view
from src.optimization.decoupling import propose,verify_gain,locked_copy
from src.optimization.gate import compare_change,compare_ops,state_delta,freeze
from src.pcb.actions import by_ref,validate,trusted_design
from src.pcb.controller import design,protections
from src.routing.clearance import validate_copper
from .benchmark import measurements
from .bundle import read_run
from .controller import measure,bottom_boxes,ground_proof
from .silk import project,designators,overlaps
from .probe import verify_probe,exported


def clean(board):
    for c in board["components"]:
        c["footprint"]={"name":c["footprint"]["name"]}
    return board


def capture(root):
    index=trusted_design(root,design())
    d=read_run(root)
    raw=load(root/"re-pcb.json")
    saved,_=file_view(index,load(root/"saved.json"))
    check(not state_delta(saved,d["board"]),"保存读数与重开状态不一致")
    hashes=load(root/"source-hashes.json")
    check(hashes["before"]==hashes["after"]==hashes["backup"] and hashes["before"],"原件或备份不一致")
    check(load(root/"design-hashes.json")["saved"],"缺少重开工程摘要")
    check(exported(root,raw,d["spec"])["ok"],"未核实飞针文件")
    copper=ground_proof(root,raw)
    with ZipFile(root/"gerber.zip") as z:
        bottom=z.read("Gerber_BottomLayer.GBL").decode("ascii")
    # 仅保留实际对比所需字段，排除工程描述、设备与系统库身份。
    probe=load(root/"probe.json")
    def table(name,columns):
        src=probe[name]
        keys=[src["fields"].index(k) for k in columns]
        return dict(fields=columns,rows=[[r[i] for i in keys] for r in src["rows"]])
    probe=dict(lengthUnit=probe["lengthUnit"],
               components=table("components",["COMPONENT_NAME","LAYER","ANGLE","X_COORDINATE","Y_COORDINATE"]),
               pins=table("pins",["PIN_NAME","NET_NAME","PIN_X","PIN_Y","LAYER","HOLE_SIZE"]))
    # 文件名含本地工程标识，按相对路径排序只保留序号与摘要。
    def ordered(source):
        return {f"file-{i+1}":source[k] for i,k in enumerate(sorted(source))}
    d.update(saved=clean(saved),source_hashes={k:ordered(v) for k,v in hashes.items()},
             disk={k:ordered(v) for k,v in load(root/"design-hashes.json").items()},
             contours=project(root,index,raw),marks=designators(index,raw),probe=probe,
             ground=copper,bottom=bottom,source="实机重开与制造文件读数，已排除本地工程名和库身份")
    clean(d["board"])
    return d


def assess(d):
    b=d["board"]
    check(d["spec"]==design(),"主控设计意图改变")
    check(d["disk"]["saved"]==d["disk"]["reopened"] and d["disk"]["saved"],"重开文件校验失败")
    h=d["source_hashes"]
    check(h["before"] and h["before"]==h["after"]==h["backup"],"来源保护校验失败")
    check(not state_delta(d["saved"],b),"保存后图元发生变化")
    report=measurements(d)
    check(report["ok"] and report["physical"]["matched"]==len(d["spec"]["nets"]),"主控电气或几何条件不符")
    validate_copper(b,d["spec"])
    probe=verify_probe(d["probe"],b,d["spec"])
    check(set(d["marks"])==set(d["contours"]) and all(d["contours"].values())
          and set(by_ref(b))<=set(d["marks"]) and not overlaps(b,d["contours"]),"丝印证据不全或压焊盘")
    check(sha256(d["bottom"].encode("ascii")).hexdigest()==d["ground"]["bottom_sha256"],
          "导出的底铜文件摘要变化")
    check(freeze(bottom_boxes(d["bottom"],b))==freeze([list(d["ground"]["box_mil"])]),"底铜与投影范围不符")
    return report,probe


def evaluate(base,modified,locked,limit=220):
    spec=design()
    original,b,negative=[s["board"] for s in (base,modified,locked)]
    br,bp=assess(base)
    ar,ap=assess(modified)
    assess(locked)
    protections(original,spec)
    protections(b,spec)
    ref=spec["expected"]["target"]
    expected=locked_copy(original,ref)
    check(not state_delta(expected,negative),"负对照有锁定范围外的变动")
    proposal=propose(original,spec,base["bodies"],base["contours"],limit)
    best=proposal["chosen"]
    check(best,"缺少可复现的合格候选")
    reasons=[]
    for verify in (lambda:propose(negative,spec,locked["bodies"],locked["contours"]),
                   lambda:validate(negative,best["ops"],proposal["access"])):
        try:
            verify()
        except Refusal as err:
            check("锁定件禁止移动 "+ref in str(err),"拒绝原因不符")
            reasons.append(str(err))
    check(len(reasons)==2,"锁定目标未被拒绝")
    decision=compare_change(original,modified["saved"],b,br,ar,proposal["access"],
                            modified["source_hashes"],base["sch"],modified["sch"])
    compare_ops(decision,best["ops"])
    actual=measure(b,spec)
    verify_gain(decision,proposal,actual)
    marks=deepcopy(base["marks"])
    marks[ref][1]+=best["dy_mil"]
    check(freeze(marks)==freeze(modified["marks"]),"位号与预期平移不符")
    check(not decision["reasons"],"未接受候选 "+str(decision["reasons"]))
    check(base["disk"]["reopened"]==modified["source_hashes"]["before"]==locked["source_hashes"]["before"],
          "不是同一份基准工程")
    return dict(method="三份实机读数离线复核",editor=b["editor"],accepted=True,decision=decision,
                pairs=proposal["baseline"]["pairs"],clock=actual["clock"],ground=modified["ground"],
                candidates=[{k:v for k,v in item.items() if k!="ops"} for item in proposal["options"]],
                protected=spec["protected"],locked_trials=len(reasons),rejections=reasons,
                connected=[x["physical"]["matched"] for x in (br,ar)],drc=[br["drc_details"],ar["drc_details"]],
                length_mm=[br["length_mm"],ar["length_mm"]],vias=[br["vias"],ar["vias"]],probe=[bp,ap])


def replay(out):
    folder=HOME/"examples/case01"
    samples=[load(folder/(name+".json")) for name in ("base","modified","locked")]
    result=evaluate(*samples)
    save(out/"comparison.json",result)
    from .controller_view import render
    render(out/"controller.html",result)
    return dict(accepted=result["accepted"],connected=result["connected"],drc=result["drc"],
                target=result["decision"]["target"],reduction_mm=result["decision"]["reduction_mm"],
                blocked=result["locked_trials"],clock="需实物复核")
