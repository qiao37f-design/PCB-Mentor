"""只允许在已证明同源的八层缺口对照上补一块 GND。其他板不套用这组坐标。"""
from src.eda.client import check,load,save,plain
from src.inspection.case05 import capture,assess,compare_variants,require_fills
from src.inspection.review import audit_board,report
from src.inspection.probe import exported
from src.geometry.drill import manufacture
from src.optimization.gate import state_delta
from src.pcb.actions import candidate,apply,policy,trusted_design
from src.pcb.acquisition import BOUNDS,design
from src.routing.acquisition import SLOT,boxes
from src.routing.clearance import validate_copper


def prepare(normal,gap):
    baseline=assess(normal,8)
    prior=assess(gap,8)
    compare_variants(normal,gap)
    a,b=baseline["reference"],prior["reference"]
    check(a["ok"] and b["status"]=="跨隙风险" and len(b["gaps_mil"])==1
          and a["interface_uncovered_mil"]==b["interface_uncovered_mil"],"缺少唯一且可复现的主干缺口")
    x,y,u,v=SLOT
    (p,q),=b["gaps_mil"]
    check(sorted((p[0],q[0]))==[x,u] and y<p[1]==q[1]<v,"缺口投影不在允许补铜位置")
    board=gap["board"]
    simulated=dict(board,fills=[*board["fills"],dict(id="preview",net="GND",layer=15,mode=0,
                    width=0,locked=False,source=[x,y,"L",u,y,u,v,x,v,x,y])])
    require_fills(simulated,boxes(True)+[SLOT])
    validate_copper(simulated,gap["spec"])
    op=dict(kind="patch-reference",layer=15,net="GND",box=list(SLOT),width=0)
    grant=policy(board,nets=["GND"],kinds=[op["kind"]])
    grant["ground_ids"]=sorted(f["id"] for f in board["fills"])
    return op,grant


def patch(cli,source,normal):
    source=plain(source)
    spec=design(8)
    index=trusted_design(source,spec)
    approved=load(source/"design-hashes.json")["saved"]
    baseline=capture(normal,8)
    gap=capture(source,8)
    op,grant=prepare(baseline,gap)
    root=cli.output
    prior=load(source/"re-pcb.json")
    save(root/"plan.json",dict(ops=[op],policy=grant))
    def build(win,board,out):
        check(not state_delta(prior,board),"写入前的缺口样板已改变")
        save(out/"receipt.json",apply(win,board,[op],grant))
    path,b=candidate(cli,index,spec,build,render=BOUNDS,gerber=True,expected_source=approved)
    review=audit_board(path,spec,load(root/"re-sch.json"),b)
    save(root/"review.json",review)
    report(review,root/"review.md")
    save(root/"holes-verified.json",manufacture(root,path,b))
    save(root/"probe-check.json",exported(root,b,spec))
    # 必须先重开、读取导出及核对精确写入范围，才能报告修复结果。
    data=capture(root,8)
    scope=compare_variants(baseline,gap,data)
    actual=assess(data,8)
    ref=actual["reference"]
    check(ref["ok"] and ref["interface_uncovered_mil"]==assess(gap,8)["reference"]["interface_uncovered_mil"],
          "修复后主干或尾段不符合预期，保留原副本")
    save(root/"acceptance.json",dict(scope=scope,result=actual))
    return dict(scope=scope,connected=actual["connected"],drc=actual["drc"],status=ref["status"],
                uncovered_mm=ref["uncovered_mm"],interface_mm=ref["tail_mm"])
