"""以冻结的目标清单复算单次对照。只统计本组读数，不向其他设计外推。"""
from src.eda.client import check,load,save,Refusal
from src.eda.flow import HOME
from src.optimization.gate import issue_keys,state_delta
from src.optimization.repair import plan,RouteBlocked
from .silk import overlaps
from src.pcb.defects import matches_target,single_effect,grant_for,validate,move
from .review import audit_board


def measurements(data):
    report=audit_board(None,data["spec"],data["sch"],data["board"],data["bodies"])
    report["holes"]=data["holes"]
    return report


def evaluate(path,protocol):
    def read(k):
        d=load(path/(k+".json"))
        check(d["spec"]==load(HOME/"examples/case03.json") and len(d["holes"])==2,
              "需要一致的设计意图和通孔资料")
        return d
    base=read("base")
    normal=measurements(base)
    check(normal["ok"],"正常样板缺少通过证据，不能统计真阴性")
    results={}
    negatives={}
    for target in protocol["faults"][:5]:
        k=target["id"]
        data=read(k)
        actual=measurements(data)
        matches=[v for v in actual["findings"] if matches_target(k,v,actual)]
        precise=single_effect(base["board"],data["board"],k)
        results[k]=dict(rule=target["rule"],detected=bool(matches) and precise and not actual["ok"],
                        hits=matches,only_expected_change=precise,
                        drc=actual["drc_details"],other_codes=[v["code"] for v in actual["findings"]
                                                             if v not in matches])
        negatives[k]=not any(r["code"]==target["rule"] for r in normal["findings"])
    board=base["board"]
    proposal=move(board,"R1",310,-345)
    negatives["F6"]=validate(board,[proposal],grant_for(board,proposal))
    test=move(board,"J1",310,-135)
    denied=False
    try:
        validate(board,[test],grant_for(board,test))
    except Refusal as e:
        denied="锁定件" in str(e)
    fault=measurements(read("F3"))
    restored=read("repair")
    repaired=measurements(restored)
    check(fault["physical"]["matched"]==1,"没有预期的基线断点")
    partial=measurements(read("rejected"))
    hit_count=sum(x["detected"] for x in results.values())
    fixed=(repaired["ok"] and not state_delta(restored["board"],board))
    added=len(issue_keys(repaired)-issue_keys(fault))
    blocked=False
    try:
        plan(read("barrier")["board"],"BUS_B","R3.2")
    except RouteBlocked as exc:
        blocked=exc.detail["obstacle_net"]=="BUS_A" and exc.detail["gap_mil"]<exc.detail["required_mil"]
    groups=load(path/"base-text.json")
    labels=overlaps(board,groups,{"R3":[0,120]})
    new=read("compact")
    verified=measurements(new)
    from src.optimization.gate import object_diff
    diff=object_diff(board,new["board"])
    moved=diff["moves"]
    check(len(moved)==1 and moved[0]["ref"]=="R3" and not moved[0]["locked"],"预期只移动 R3")
    dx,dy=[moved[0]["after"][i]-moved[0]["before"][i] for i in [0,1]]
    safe=not overlaps(board,groups,{"R3":[dx,dy]})
    shifted=bool(labels and safe and verified["ok"] and verified["length_mm"]<normal["length_mm"]
                 and len(diff["lines"])==2 and not diff["vias"])
    trial={"accepted":fixed,"new":added,"change_mm":round(repaired["length_mm"]-fault["length_mm"],6),
           "drc":[fault["drc_details"],repaired["drc_details"]],
           "partial_drc":partial["drc_details"],"partial_rejected":not partial["ok"],
           "partial_new":len(issue_keys(partial)-issue_keys(fault))}
    return dict(method="实机快照离线复算，未调用 EDA",editor=board["editor"],tests=results,
                hits=hit_count,total=len(results),missed=len(results)-hit_count,
                negatives=negatives,false_positive=sum(not x for x in negatives.values()),
                locked_refused=denied,repair=trial,barrier_refused=blocked,placement_ok=shifted,
                length_saved_mm=round(normal["length_mm"]-verified["length_mm"],6),
                ok=hit_count==5 and len(negatives)==6 and all(negatives.values()) and denied and fixed
                   and added==0 and not partial["ok"] and blocked and shifted)


def replay(out):
    result=evaluate(HOME/"examples/case03",load(HOME/"examples/faults.json"))
    save(out/"metrics.json",result)
    check(result["ok"],"复算结果不符合预登记条件")
    return {k:v for k,v in result.items() if k!="tests"}
