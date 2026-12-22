"""用真实改版的两组记录复验知识检索和保守搜索；演示中的偏好不属于用户。"""
from src.eda.client import check,load,save,Refusal
from src.eda.flow import HOME
from src.inspection.benchmark import measurements
from src.inspection.silk import overlaps
from src.optimization.compact import proposals
from .store import SCOPE,active,database,propose,transition,difference,topics


def screened(db,board,choices,groups):
    rows=active(db,SCOPE) if db is not None else []
    limit=min([120]+[r["options"]["max_shift_mil"] for r in rows if "max_shift_mil" in r["options"]])
    for option in choices:
        option["silk_risks"]=overlaps(board,groups,{"R3":[0,option["dy_mil"]]})
        option["in_scope"]=option["dy_mil"]<=limit
    return next((o for o in choices if o["in_scope"] and not o["silk_risks"]),None)


def exercise(out):
    path=out/"experience.sqlite"
    folder=HOME/"examples/case03"
    a,b=load(folder/"base.json"),load(folder/"compact.json")
    _,choices=proposals(a["board"],a["bodies"])
    groups=load(folder/"base-text.json")
    before,after=measurements(a),measurements(b)
    trace=[]
    with database(path,create=True) as db:
        def sample(action):
            best=screened(db,a["board"],choices,groups)
            trace.append(dict(action=action,selected_mil=best["dy_mil"],
                              active=[(v["name"],v["revision"]) for v in active(db,SCOPE)]))
        def draft(limit):
            return propose(db,"case03.shift",SCOPE,"成功案例",
                "本样板 80 mil 方案保留位号间距并缩短 4.064 mm" if limit==80 else "本样板 40 mil 方案保留位号间距并缩短 2.032 mm",
                {"max_shift_mil":limit},"reports/case03/compact.json" if limit==80 else "reports/case03/compact40.json")
        change=difference(db,a,b,"Agent","缩短末端铜线并避开位号干涉",
                          {"before":before["ok"],"after":after["ok"],"length_saved_mm":
                           round(before["length_mm"]-after["length_mm"],6)})
        v1=draft(80)
        sample("待验证")
        transition(db,"case03.shift",v1,"测试核准","重新执行 Case 03 离线检查并比对实机决定")
        sample("测试核准")
        v2=draft(40)
        sample("新版本待验证")
        transition(db,"case03.shift",v2,"测试核准","校验独立 40 mil 实机版本")
        sample("新核准版本")
        transition(db,"case03.shift",v2,"禁用","验证禁用后不隐式启用其他版本")
        sample("禁用")
        transition(db,"case03.shift",v2,"启用","恢复经验证的限制")
        sample("重新启用")
        transition(db,"case03.shift",v1,"回退","回退到最早已通过相同测试的记录")
        sample("回退")
        try:
            propose(db,"非法覆盖",SCOPE,"用户偏好","试图取消最小线宽",{"min_width":0},"负测试")
        except Refusal as err:
            check("硬规则" in str(err),"拒绝类型不符")
        else:
            check(False,"硬规则被覆盖")
        check(not active(db,"其他器件或工艺"),"泄漏到其他范围")
    check([r["selected_mil"] for r in trace]==[80,80,80,40,80,40,80],"记录没有正确约束选择")
    with database(path) as db:
        check(active(db,SCOPE)[0]["revision"]==v1 and
              db.execute("PRAGMA integrity_check").fetchone()[0]=="ok","重开经验库校验失败")
        events=[dict(v) for v in db.execute("SELECT * FROM event ORDER BY id")]
    data=dict(scope=SCOPE,trace=trace,events=events,change=change,hard_override_denied=True,
              evidence="从样板重开数据复算，不代表用户审核或模型训练")
    save(out/"history.json",data)
    return dict(events=len(events),revision=v1,hard_override_denied=True,
                topics=len(topics()["topics"]),rules=len(topics()["rules"]))
