"""用真实的异网支路验证授权范围内无合法直连时的写前拒绝。"""
from src.eda.client import check,load,save,clone,manifest
from src.eda.flow import HOME
from src.pcb.actions import candidate,apply,rules,policy,line,trusted_design
from src.inspection.review import report,audit_board
from .gate import state_delta
from .repair import plan,verify_rollback,RouteBlocked


def exercise(cli,source):
    spec=load(HOME/"examples/case03.json")
    index=trusted_design(source,spec)
    root=cli.output
    spec2=load(HOME/"examples/barrier.json")
    save(root/"fixture.json",spec2)
    prior=load(source/"re-pcb.json")
    plan(prior,"BUS_B","R3.2")
    def build(win,pcb,out):
        check(not state_delta(prior,pcb),"断点样板起点改变")
        op=line(spec2["net"],spec2["from"],spec2["to"],rules(pcb)["width"])
        access=policy(pcb,nets=[spec2["net"]],kinds=["line"])
        apply(win,pcb,[op],access)
    path,pcb=candidate(cli,index,spec,build,render=[-345,945,90,-990])
    check(not state_delta(load(root/"saved.json"),pcb),"支路重开不一致")
    result=audit_board(path,spec,load(root/"re-sch.json"),pcb)
    save(root/"review.json",result)
    report(result,root/"review.md")
    check(result["physical"]["matched"]==1 and not result["physical"]["shorts"] and
          not result["physical"]["unknown"] and not result["physical"]["nets"]["BUS_B"]["connected"]
          and result["drc_details"]==2,"需要真实断点且支路不能引起其他问题")
    base=manifest(path.parent)
    backup=clone(path,root/"blocked-baseline"/path.stem)
    try:
        plan(pcb,"BUS_B","R3.2")
    except RouteBlocked as exc:
        detail=exc.detail
        check(detail["obstacle_net"]==spec2["net"] and detail["gap_mil"]<detail["required_mil"],
              "阻挡位置或规则不符")
        restored=verify_rollback(cli,backup,pcb)
        check(base==manifest(path.parent)==manifest(backup.parent),"原件或备份变动")
        decision=dict(accepted=False,repair_writes=0,fixture_writes=1,scope=spec2["scope"],
                      selected="blocked-baseline",conflict=detail,restored=restored)
        save(root/"decision.json",decision)
        return decision
    check(False,"未拒绝受阻的直线方案，禁止执行")
