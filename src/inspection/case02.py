"""用重开记录与制造图对照，主干和接口尾段分别报告。"""
from src.eda.client import check,save,load
from src.eda.flow import HOME
from src.inspection.bundle import read_run
from src.inspection.benchmark import measurements
from src.inspection.reference import analyze,evidence,analog_proximity
from src.optimization.gate import collection


def assess(d,proof):
    b=d["board"]
    review=measurements(d)
    check(review["ok"] and review["physical"]["matched"]==9,"采集板电气基线不成立")
    check(sorted(c["ref"] for c in b["components"] if c["locked"])==d["spec"]["protected"],
          "保护对象不一致")
    assessment=analyze(b,proof)
    return dict(editor=b["editor"],connected=review["physical"]["matched"],
                drc=review["drc_details"],length_mm=review["length_mm"],vias=review["vias"],
                rule_name=b["rule"]["name"],reference=assessment,proximity=analog_proximity(b))


def compare(a,b,*,count=4):
    from src.pcb.acquisition import design
    check(a["spec"]==b["spec"]==design(count),"两版设计意图不符")
    for name in ("components","nets","frames","layers","silk","lines","vias","arcs","pours"):
        def rows(d):
            for row in d["board"][name]:
                if name in ("lines","vias"):
                    row={k:v for k,v in row.items() if k!="id"}
                yield row
        check(collection(rows(a))==collection(rows(b)),name+" 在两组样板间有额外变化")
    check(a["board"]["rule"]==b["board"]["rule"],"规则不同，不能比较")
    def other_copper(d):
        return collection({k:v for k,v in f.items() if k!="id"} for f in d["board"]["fills"] if f["layer"]!=15)
    check(other_copper(a)==other_copper(b),"参考层之外的铜区也发生变化")


def run(out,normal=None,gap=None):
    check((normal is None)==(gap is None),"需同时提供两份实机记录，或均使用内置读数")
    folder=HOME/"examples/case02"
    samples={}
    proofs={}
    results={}
    for label,root in [("continuous",normal),("gap",gap)]:
        d=read_run(root) if root else load(folder/(label+".json"))
        proof=evidence(root) if root else load(folder/(label+"-copper.json"))
        samples[label]=d
        proofs[label]=proof
        results[label]=assess(d,proof)
    compare(samples["continuous"],samples["gap"])
    results["unknown"]=assess(samples["continuous"],None)
    expected=samples["continuous"]["spec"]["expected"]
    verdicts={k:v["reference"]["status"] for k,v in results.items()}
    success=all(expected[k]==v for k,v in verdicts.items())
    result=dict(method="重开记录与制造包复核" if normal else "离线脱敏读数复算",matched=success,records=results)
    save(out/"comparison.json",result)
    check(success,"三组参考投影与预期不一致")
    from .plane_view import render
    render(out/"projection.html",results,proofs)
    return dict(verdicts=verdicts,scope="U1.10 至 R1.2，不含接口尾段",
                gap_mm=results["gap"]["reference"]["uncovered_mm"],
                interface_mil=results["continuous"]["reference"]["interface_uncovered_mil"])
