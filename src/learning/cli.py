"""仅在本机管理经验。人工审核由操作人主动提交，程序不会代为确认。"""
from pathlib import Path
from src.eda.client import check,load
from src.inspection.benchmark import measurements
from .store import KINDS,database,propose,transition,active,difference


def register(sub):
    item=sub.add_parser("memory",help="本地经验库、设计差异与版本管理")
    item.add_argument("db",type=Path)
    child=item.add_subparsers(dest="op",required=True)
    child.add_parser("init",help="新建空库，已存在时拒绝覆盖")
    draft=child.add_parser("propose",help="加入待审经验")
    draft.add_argument("name")
    draft.add_argument("scope")
    draft.add_argument("kind",choices=sorted(KINDS))
    draft.add_argument("note")
    draft.add_argument("evidence")
    draft.add_argument("--max-shift-mil",type=int,choices=[40,80,120])
    review=child.add_parser("review",help="指定版本与审核理由")
    review.add_argument("name")
    review.add_argument("revision",type=int)
    review.add_argument("action",choices=["人工核准","测试核准","禁用","启用","回退","撤销"])
    review.add_argument("reason")
    child.add_parser("recall").add_argument("scope")
    child.add_parser("history")
    diff=child.add_parser("compare",help="记录两次读数的变化和原因")
    diff.add_argument("before",type=Path)
    diff.add_argument("after",type=Path)
    diff.add_argument("actor",choices=["用户","Agent"])
    diff.add_argument("reason")


def manage(args):
    with database(args.db,create=args.op=="init",write=args.op in ("propose","review","compare")) as db:
        if args.op=="init":
            return {"created":True}
        if args.op=="propose":
            opts={"max_shift_mil":args.max_shift_mil} if args.max_shift_mil else {}
            return dict(revision=propose(db,args.name,args.scope,args.kind,args.note,opts,args.evidence),
                        state="待验证")
        if args.op=="review":
            transition(db,args.name,args.revision,args.action,args.reason)
            return dict(action=args.action,revision=args.revision)
        if args.op=="recall":
            return active(db,args.scope)
        if args.op=="history":
            return {k:[dict(v) for v in db.execute("SELECT * FROM "+k+" ORDER BY rowid")]
                    for k in ("entry","event","active","change_log")}
        if args.op=="compare":
            a,b=load(args.before),load(args.after)
            check(a["spec"]==b["spec"],"两份读数须采用相同设计目标")
            return difference(db,a,b,args.actor,args.reason,
                              {label:measurements(sample)["ok"] for label,sample in (("before",a),("after",b))})
