"""复核已发生的宿主交互和候选证据。记录里的命令只作展示，禁止拼入进程执行。"""
from contextlib import redirect_stdout
from io import StringIO
from types import SimpleNamespace
from src.eda.client import load,save,check
from src.eda.flow import HOME
from src.inspection.case01 import evaluate
from .tasks import QUESTIONS,question
from .workflow import run


def verify(out):
    src=HOME/"reports/model"
    log=load(src/"run.json")
    runs={r["name"]:r for r in log["runs"]}
    check(len(runs)==len(log["runs"]) and set(runs)==set(QUESTIONS)|{"stale","auto165"},"模型记录不全或重复")
    cases={}
    for key in QUESTIONS:
        record=runs[key]
        reply=src/"replies"/(key+".json")
        check(record["returncode"]==0 and record["raw"]==reply.read_text(encoding="utf8").strip()
              and record["prompt"]==question(key),"原题或作答有变化 "+key)
        mode=record["observed"]["mode"]
        check(mode in ["教学","协作","自主"],"未知模式")
        opts=SimpleNamespace(sample=key,source=None,intent=reply,mode=mode,
                             approved=None,apply=False,cap=None,out=out/key)
        with redirect_stdout(StringIO()):
            result=run(opts)
        check(result==record["observed"] and not result["executed"],"复算与记录不符 "+key)
        cases[key]=dict(mode=mode,rule=result["rule"],matched=True)
    old=runs["stale"]
    check(old["returncode"]==2 and old["observed"]["started_eda"] is False and
          old["observed"]["refused"]=="已审提案与当前工程、规则或动作不符","过期审批拒绝记录不符")
    r=runs["auto165"]
    obs=r["observed"]
    check(r["returncode"]==0 and obs["executed"] is True and obs["mode"]=="自主","缺少执行记录")
    base=load(HOME/"examples/case01/base.json")
    lock=load(HOME/"examples/case01/locked.json")
    real=evaluate(base,load(src/"capture165.json"),lock,limit=165)
    decision=real["decision"]
    v=obs["verified"]
    check(real["accepted"] and v["selected"]=="design" and v["moved"]==decision["delta"]["moves"]
          and v["lines"]==len(decision["delta"]["lines"])==2
          and v["reduction_mm"]==decision["reduction_mm"] and real["drc"]==v["drc"]
          and not v["new_issues"] and obs["outcome"]["limit_mil"]==165
          and obs["outcome"]["predicted_mm"]==decision["after"]["total_mm"],"模型方案与实机副本不符")
    save(out/"comparison165.json",real)
    result=dict(provider=log["provider"],host=log["host"],model=log["model"],replayed=cases,
                stale="已有拒绝记录，未重放写命令",connected=real["connected"],drc=real["drc"],
                length_mm=real["length_mm"],reduction_mm=v["reduction_mm"],model_calls=0,
                method="既有宿主回答及真实板图离线复算，不表示模型再次作答")
    from .batch import replay as gemini_replay
    result["gemini"]=gemini_replay(out)
    save(out/"replay.json",result)
    return result
