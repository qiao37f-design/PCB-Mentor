"""从两次已关闭的真实指示板工程核对选型、连接与制造输出。"""
from copy import deepcopy
from zipfile import ZipFile
import json
from src.eda.client import check,load,save
from src.eda.flow import HOME,describe
from src.geometry.drill import file_view,reconcile,matches_round
from src.optimization.gate import state_delta
from src.pcb.actions import trusted_design,pins
from src.geometry.bodies import outlines
from src.pcb.indicator import verify_placement,choices,projected_pads,verify_routes
from src.schematic.indicator import checked_intent
from .benchmark import measurements
from .bundle import read_run
from .probe import verify_probe
from .silk import project,overlaps


def capture(root,sample):
    data=read_run(root)
    spec=data["spec"]
    idx=trusted_design(root,spec)
    b=load(root/"re-pcb.json")
    saved=file_view(idx,load(root/"saved.json"))[0]
    check(not state_delta(saved,data["board"]),"保存与重开读数不一致")
    for board in (data["board"],saved):
        for c in board["components"]:
            c["footprint"]={"name":c["footprint"]["name"]}
    check(all(v==sample[k] for k,v in data.items()),"脱敏副本与本地工程不符")
    with ZipFile(root/"gerber.zip") as z:
        drill=z.read("Drill_PTH_Through.DRL").decode("ascii")
        raw=json.loads(z.read("FlyingProbeTesting.json"))
    probe={"lengthUnit":raw["lengthUnit"]}
    for key,fields in [("components",["COMPONENT_NAME","LAYER","ANGLE","X_COORDINATE","Y_COORDINATE"]),
                       ("pins",["PIN_NAME","NET_NAME","PIN_X","PIN_Y","LAYER","HOLE_SIZE"])]:
        choices=[raw[key]["fields"].index(k) for k in fields]
        probe[key]={"fields":fields,"rows":[[r[i] for i in choices] for r in raw[key]["rows"]]}
    def anonymous(filename):
        return {k:[v[q] for q in sorted(v)] for k,v in load(root/filename).items()}
    return dict(probe=probe,drill=drill,contours=project(root,idx,b),saved=saved,
                disk=anonymous("design-hashes.json"),original=anonymous("source-hashes.json"),
                options=load(root/"options.json"))


def placement(root):
    before=load(root/"before-pcb.json")
    idx=next((root/"backup").rglob("*.eprj3"))
    check(before["rule"]==load(root/"re-pcb.json")["rule"],"放置前后布线规则变化")
    parts=[{"ref":c["ref"],"rot":c["rot"],"layer":c["layer"],
            "pads":[{k:p[k] for k in ("n","x","y")} for p in c["pads"]]} for c in before["components"]]
    return dict(components=parts,bodies=outlines(idx,before))


def assess(sample,export,ma,*,detour=None):
    spec=checked_intent(sample["spec"])
    check(spec["requirements"]["limit_ma"]==ma,"输入或物料决策不一致")
    b=sample["board"]
    sch=sample["sch"]
    disk=export["disk"]
    orig=export["original"]
    check(disk["saved"] and disk["saved"]==disk["reopened"] and orig["before"] and
          orig["before"]==orig["backup"]==orig["after"],"备份或重开摘要不符")
    check(not state_delta(export["saved"],b),"重开后板图变化")
    summary=describe(spec,sch,b)
    check(summary["layers"]==2 and not summary["sch_issues"] and summary["pads"]==6,"层数、原理图或焊盘异常")
    check({p["ref"]:(p["supplier"],p["part"]) for p in sch["parts"]}==
          {p["ref"]:(p["supplier"],p["name"]) for p in spec["parts"]},"原理图物料不符")
    out=measurements(sample)
    check(out["ok"] and out["physical"]["matched"]==3 and not out["drc_details"],"连通或规则验收未通过")
    options=export["options"]
    source=export["placement"]
    prior={"components":source["components"],"rule":b["rule"]}
    check(choices(prior,spec,source["bodies"])==options,"从初始焊盘计算的布局不符")
    chosen=min(options,key=lambda v:v["predicted_mm"])
    verify_placement(b,spec,chosen["targets"])
    estimate=projected_pads(prior,chosen["targets"])
    shifts={k:{"predicted":estimate[k],"actual":[p["x"],p["y"]]} for k,p in pins(b).items()
            if estimate[k]!=[p["x"],p["y"]]}
    if detour is None:
        actual=verify_routes(b,spec)
    else:
        # 三个阶段都须与同一提案吻合，不能借用另一份模板工程的重开结果。
        from src.pcb import indicator_search as search
        from src.pcb.indicator import route
        from src.pcb.actions import rules,xy
        placed=detour["placed"]
        verify_placement(placed,spec,chosen["targets"])
        boxes=search.options("learned",detour["readout"]["obstacles"])
        proposal=search.propose(placed,spec,boxes)
        check(proposal==detour["proposed"],"实机提案与离线重算不一致")
        baseline=route(spec,{k:xy(p) for k,p in pins(placed).items()},rules(placed)["width"])
        check(detour["readout"]==search.summarize(placed,ma,baseline,proposal,boxes,reopened=True),
              "实机绕行对照与读数不一致")
        for stage in (dict(placed,lines=detour["drawn"]),export["saved"],b):
            actual=search.confirm(placed,stage,spec,proposal,boxes)
            check(actual==out["length_mm"],"实机布线与保存重开不符")
    check(actual==out["length_mm"],"按重开焊盘复算的长度不一致")
    groups=export["contours"]
    check(set(groups)=={"@3V3","@GND","@PCB-MENTOR","R1","D1","J1"} and all(groups.values())
          and not overlaps(b,groups),"丝印检查不通过")
    probe=verify_probe(export["probe"],b,spec)
    holes=deepcopy(sample["holes"])
    check({k["pin"] for k in holes}=={"J1.1","J1.2"} and len(holes)==2,"钻孔身份或数量不符")
    for row in holes:
        pad=pins(b)[row["pin"]]
        raw=row["api_raw"]
        agrees=matches_round(raw,row["library_mil"])
        check(row["consistent"] is agrees, "接口与封装孔径的差异标记不符")
        check(row["position_mil"]==[pad["x"],pad["y"]] and
              pad["drill"]==["ROUND",row["library_mil"],row["library_mil"]],"封装与焊盘孔径或位置不符")
    records=reconcile(holes,export["probe"],export["drill"],exact=True)
    check(all(v["file_match"] for v in records),"钻孔表与封装、飞针不符")
    supplier=next(p["supplier"] for p in spec["parts"] if p["ref"]=="R1")
    part=next(k for k in spec["candidates"] if k["supplier"]==supplier)
    return dict(resistor=supplier,ohms=part["ohm"],upper_ma=part["i_upper_ma"],limit_ma=ma,
                connected=out["physical"]["matched"],drc=out["drc_details"],length_mm=out["length_mm"],
                predicted_mm=chosen["predicted_mm"],difference_mm=round(actual-chosen["predicted_mm"],6),
                pad_changes=shifts,probe_pins=probe["pins"],drill_mm=[v["drill_mm"] for v in records],
                api_discrepancies=[v["pin"] for v in records if not v["consistent"]],
                verification="保存、重开及来源摘要一致，钻表、飞针和封装核对")


def replay(out):
    samples=HOME/"examples/case04"
    pair={}
    for ma in (4,2):
        name=str(ma)+"mA"
        export=load(samples/(name+"-export.json"))
        export["placement"]=load(samples/(name+"-layout.json"))
        pair[name]=assess(load(samples/(name+".json")),export,ma)
    check(pair["4mA"]["ohms"]==1000 and pair["2mA"]["ohms"]==2000,"改变需求后选型不符")
    save(out/"indicator-check.json",pair)
    return pair
