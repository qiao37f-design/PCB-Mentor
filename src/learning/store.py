"""只在本地保存经验和差异。版本不可覆盖，应用范围与允许调整的参数均受白名单限制。"""
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
from src.eda.client import check,now,plain,load
from src.eda.flow import HOME
from src.optimization.gate import object_diff
from src.schematic.nets import parse_pads

VERSION=1
APP=0x50434D31
KINDS={"工程知识","用户偏好","成功案例","失败案例"}
FIELDS=set("id name scope principle source version section inputs algorithm exceptions severity fix test status".split())
SCOPE="case03:R0603:2L:4.1.78"
SCHEMA="""
CREATE TABLE entry(
 name TEXT NOT NULL, revision INTEGER NOT NULL, scope TEXT NOT NULL, kind TEXT NOT NULL,
 note TEXT NOT NULL, options TEXT NOT NULL, evidence TEXT NOT NULL, created TEXT NOT NULL,
 PRIMARY KEY(name,revision)
);
CREATE TABLE event(
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL, action TEXT NOT NULL,
 reason TEXT NOT NULL, created TEXT NOT NULL, FOREIGN KEY(name,revision) REFERENCES entry
);
CREATE TABLE active(
 name TEXT PRIMARY KEY, revision INTEGER NOT NULL, FOREIGN KEY(name,revision) REFERENCES entry
);
CREATE TABLE change_log(
 id INTEGER PRIMARY KEY, actor TEXT NOT NULL, reason TEXT NOT NULL, payload TEXT NOT NULL, created TEXT NOT NULL
);
"""


def pack(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":"))


def topics(term="",root=HOME):
    index=load(root/"knowledge/topics.json")
    rules=load(root/"rules/engineering.json")
    check(len({v["id"] for v in index})==len(index) and len({v["id"] for v in rules})==len(rules),
          "知识目录或规则编号重复")
    for row in rules:
        check(set(row)==FIELDS and all(row.values()) and row["source"].startswith("https://")
              and isinstance(row["inputs"],list),"工程规则字段缺失或来源不明")
    return {key:[v for v in rows if term.casefold() in pack(v).casefold()]
            for key,rows in (("topics",index),("rules",rules))}


@contextmanager
def database(path,*,create=False,write=False):
    path=Path(path).absolute()
    check(path.suffix.lower() in (".sqlite",".sqlite3",".db"),"数据库扩展名无效")
    plain(path.parent)
    if create:
        with path.open("xb"):
            pass
    path=plain(path)
    check(path.is_file() and path.suffix.lower() in (".sqlite",".sqlite3",".db"),"只能使用本地 SQLite 文件")
    db=sqlite3.connect(path.as_uri()+("?mode=rw" if write or create else "?mode=ro"),uri=True,timeout=4)
    try:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        if create:
            db.executescript("BEGIN IMMEDIATE;\n"+SCHEMA)
            db.execute(f"PRAGMA application_id={APP}")
            db.execute(f"PRAGMA user_version={VERSION}")
        check(db.execute("PRAGMA application_id").fetchone()[0]==APP and
              db.execute("PRAGMA user_version").fetchone()[0]==VERSION,"非项目经验库或版本不兼容")
        if write and not create:
            db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def options_allowed(scope,options):
    # 经验只能缩小本样板的位移搜索空间。绝不直接注入执行指令、额定值或规则覆盖。
    check(isinstance(options,dict),"经验选项必须为对象")
    if options:
        check(scope==SCOPE and set(options)=={"max_shift_mil"} and
              type(options["max_shift_mil"]) is int and options["max_shift_mil"] in (40,80,120),
              "不允许覆盖硬规则、锁定或扩大修改范围")


def propose(db,name,scope,kind,note,options,evidence):
    check(kind in KINDS and all(isinstance(s,str) and s.strip() for s in (name,scope,note,evidence)),
          "类别、适用范围、依据和说明必须明确")
    options_allowed(scope,options)
    old=db.execute("SELECT * FROM entry WHERE name=? ORDER BY revision DESC LIMIT 1",(name,)).fetchone()
    check(not old or (old["scope"],old["kind"])==(scope,kind),"同名经验不可改变范围或类别")
    rev=1 if not old else old["revision"]+1
    db.execute("INSERT INTO entry VALUES(?,?,?,?,?,?,?,?)",(name,rev,scope,kind,note,pack(options),evidence,now()))
    db.execute("INSERT INTO event(name,revision,action,reason,created) VALUES(?,?,?,?,?)",
               (name,rev,"待验证",evidence,now()))
    return rev


def active(db,scope):
    rows=db.execute("SELECT e.* FROM entry e JOIN active a USING(name,revision) WHERE scope=? ORDER BY e.name",
                    (scope,)).fetchall()
    result=[]
    for row in rows:
        opts=json.loads(row["options"])
        options_allowed(scope,opts)
        result.append(dict(dict(row),options=opts))
    return result


def transition(db,name,rev,action,reason):
    check(reason.strip() and action in ("人工核准","测试核准","禁用","启用","回退","撤销"),"需明确审核动作与理由")
    row=db.execute("SELECT * FROM entry WHERE name=? AND revision=?",(name,rev)).fetchone()
    check(row,"经验版本不存在")
    hist=[e[0] for e in db.execute("SELECT action FROM event WHERE name=? AND revision=? ORDER BY id",(name,rev))]
    check("撤销" not in hist,"该版本已经撤销")
    current=db.execute("SELECT revision FROM active WHERE name=?",(name,)).fetchone()
    approved=any(x in hist for x in ("测试核准","人工核准"))
    if action in ("撤销","禁用"):
        check(action=="撤销" or current and current[0]==rev,"只能禁用已生效版本")
        db.execute("DELETE FROM active WHERE name=? AND revision=?",(name,rev))
    else:
        if action in ("人工核准","测试核准"):
            check(not approved and (not current or rev>current[0]),"应使用启用或回退操作")
            if action=="测试核准":
                validate_evidence(row)
        else:
            check(approved,"未核准版本禁止启用或回退")
            if action=="回退":
                check(current and current[0]>rev,"只允许从活动版本回退到更早的核准版本")
            else:
                check(not current,"已有活动版本，请先核对并禁用")
        config=json.loads(row["options"])
        options_allowed(row["scope"],config)
        for other in active(db,row["scope"]):
            check(other["name"]==name or not config.keys()&other["options"].keys(),
                  "同一范围存在活动参数冲突")
        db.execute("INSERT INTO active VALUES(?,?) ON CONFLICT(name) DO UPDATE SET revision=excluded.revision",
                   (name,rev))
    db.execute("INSERT INTO event(name,revision,action,reason,created) VALUES(?,?,?,?,?)",
               (name,rev,action,reason,now()))


def validate_evidence(row):
    from src.inspection.benchmark import evaluate
    # 自动核准只用于已登记的案例及确切结论。任意文字、偏好或证据路径不能借测试背书。
    admitted={
        40:("compact40",2.032,"本样板 40 mil 方案保留位号间距并缩短 2.032 mm"),
        80:("compact",4.064,"本样板 80 mil 方案保留位号间距并缩短 4.064 mm")}
    shift=json.loads(row["options"]).get("max_shift_mil")
    check(shift in admitted,"此内容需人工审核")
    label,length,note=admitted[shift]
    check((row["name"],row["scope"],row["kind"],row["note"],row["evidence"])==
          ("case03.shift",SCOPE,"成功案例",note,"reports/case03/"+label+".json"),"此内容需人工审核")
    report=load(HOME/row["evidence"])
    decision=report["decision"]
    folder=HOME/"examples/case03"
    live=evaluate(folder,load(HOME/"examples/faults.json"))
    from src.inspection.benchmark import measurements
    from src.inspection.silk import overlaps
    base,new=load(folder/"base.json"),load(folder/(label+".json"))
    delta=object_diff(base["board"],new["board"])
    check(live["ok"] and measurements(new)["ok"] and decision["accepted"] and delta==decision["delta"]
          and delta["moves"][0]["after"][1]-delta["moves"][0]["before"][1]==shift
          and not overlaps(base["board"],load(folder/"base-text.json"),{"R3":[0,shift]})
          and round(measurements(base)["length_mm"]-measurements(new)["length_mm"],6)==length
          and decision["silk"]["ok"] and decision["length_change_mm"]==-length
          and not decision["new_issues"] and not report["reopen_delta"] and report["stable"],
          "复验不符，保留待验证状态")


def difference(db,old,new,actor,reason,tests):
    check(actor in ("用户","Agent") and reason.strip() and tests,"请记录改版来源、原因及测试")
    a,b=old["board"],new["board"]
    payload=object_diff(a,b)
    payload.update(nets=[parse_pads(v["pads"]) for v in (a,b)],
                   drc=[v["drc"]["groups"] for v in (a,b)],tests=tests)
    db.execute("INSERT INTO change_log(actor,reason,payload,created) VALUES(?,?,?,?)",
               (actor,reason,pack(payload),now()))
    return payload
