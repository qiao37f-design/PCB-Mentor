"""离线验证两次不同边界下的 STM32 实机改版。只使用脱敏的保存、重开和制造回执。"""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from src.agent.local_change import accept, task
from src.eda.client import Refusal, check, load
from src.inspection.case01 import evaluate
from src.optimization.local_contract import preview, recheck

LANDINGS={
    144:("b32a5ebeb9f68defe40740332744e8f63d8e51a94a86296c106dbad808676372","临时保留区",7.3152),
    104:("cdf322991ec84507d0cb2ddb847112235e6851836a8245aae2329a098ba4ca4c","晶振保护余量",5.2832)
}


def audit():
    base=load(ROOT/"examples/case01/base.json")
    locked=load(ROOT/"examples/case01/locked.json")
    folder=ROOT/"reports/agent_change"
    model=load(folder/"answers.json")
    extra=load(folder/"bound.json")
    one=model["cases"][0]
    primary,=[r for r in model["providers"] if r["key"]=="astra"]
    reply=json.loads(primary["reply"])["t1"]
    results={}
    for limit,case,proposal in ((144,one,reply),(104,extra["case"],extra["answer"])):
        expected,reason,reduction=LANDINGS[limit]
        path=folder/f"observed-{limit}.json"
        check(sha256(path.read_bytes().replace(b"\r\n",b"\n")).hexdigest()==expected,"实测记录变化")
        actual=load(path)
        intent=task(case["request"],case["cap"],base["board"],base["spec"],base["bodies"],
                    case["clock_margin"],case["reserve"])
        if limit==104:
            # 这里仅核对当时的公开关联标识。没有把历史提案换绑到当前目录，也不授予写入权限。
            intent["task_id"]=extra["task_id"]
        parsed=accept(intent,json.dumps(proposal,ensure_ascii=False))
        plan=preview(base["board"],base["spec"],base["bodies"],base["contours"],parsed,intent["guard"])
        check(plan["dy_mil"]==limit and plan["clipped_by"]["reason"]==reason and
              plan["clipped_by"]["first_blocked_mil"]==limit+1,"移动范围与登记案例不符")
        prior=evaluate(base,actual,locked,limit)
        guard=recheck(base["board"],actual["board"],base["bodies"],actual["bodies"],plan)
        check(prior["accepted"] and prior["connected"]==[9,9] and prior["drc"]==[0,0]
              and prior["decision"]["reduction_mm"]==plan["reduction_mm"]==reduction,
              "铜连通、原生检查或实测收益变化")
        results[str(limit)]=dict(stopped_by=reason,guard=guard,mm=reduction,
                                 drc=prior["drc"],connected=prior["connected"],
                                 lock_rejections=prior["locked_trials"])
    return results


if __name__=="__main__":
    try:
        print(json.dumps(audit(),ensure_ascii=False,indent=2))
    except (Refusal, ValueError, TypeError, KeyError, OSError) as exc:
        print("未通过",exc,file=sys.stderr)
        raise SystemExit(1)
