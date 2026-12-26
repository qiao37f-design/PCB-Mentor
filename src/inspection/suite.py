"""聚合真实重开记录。单项失败时保留错误，继续其他独立检查，不给失败项综合分。"""
from time import perf_counter
import platform
from src.eda.client import save,fresh_dir,check,now
from src.inspection.case01 import replay as controller
from src.inspection.case02 import run as adc
from src.inspection.benchmark import replay as benchmark
from src.inspection.case04 import replay as led
from src.learning.demo import exercise
from src.agent.replay import verify as model


SUITE=[
    ("case01","STM32 去耦与锁定",controller),
    ("case02","四层参考铜",adc),
    ("case03","植入缺陷与修复",benchmark),
    ("case04","两版指示板",led),
    ("model","宿主记录及收紧范围",model),
    ("learning","工程经验回退",exercise),
]


def collect(root,suite=SUITE,*,progress=None):
    if (root/"summary.json").exists():
        raise FileExistsError("已有验收记录，请使用新目录")
    check(len({k for k,_,_ in suite})==len(suite),"验收项编号重复")
    start=perf_counter()
    data=dict(started=now(),python=platform.python_version(),platform=platform.system(),
              type="读取既有实机快照并重新计算，不调用编辑器或模型。经验库为隔离的本机演练。",
              external_calls=0,tests={})
    for index,(key,title,task) in enumerate(suite,1):
        if progress is not None:
            progress(index,len(suite),title)
        row={"title":title,"passed":False}
        data["tests"][key]=row
        t=perf_counter()
        try:
            result=task(fresh_dir(root/key))
            check(isinstance(result,dict) and result and result.get("ok",True) is True
                  and result.get("accepted",True) is True,
                  str(result.get("reason","子任务没有通过")) if isinstance(result,dict) else "子任务没有通过")
            row.update(result=result,passed=True)
        except Exception as exc:
            # 只截获普通错误。用户中止时不应继续写后续报告。
            row["error"]=type(exc).__name__+" · "+str(exc)[:280]
        row["seconds"]=round(perf_counter()-t,3)
        print("通过" if row["passed"] else "失败",title,row["seconds"],"秒",flush=True)
    count=sum(row["passed"] for row in data["tests"].values())
    data.update(finished=now(),total=len(suite),passed=count,ok=bool(suite) and count==len(suite),
                replay_seconds=round(perf_counter()-start,3))
    save(root/"summary.json",data)
    return data


def verify(root):
    from src.reporting.dashboard import render
    data=collect(root)
    render(root,data)
    check(data["ok"],"部分复核失败，详见本次输出 index.html 和 summary.json")
    return dict(offline=True,groups=data["total"],passed=data["passed"],replay_seconds=data["replay_seconds"],
                report="index.html",details="summary.json",external_calls=0)
