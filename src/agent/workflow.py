"""同一份工程证据供教学、审核及有限自主执行使用。只有操作者能提供工程路径和写入许可。"""
from hashlib import sha256
import json
from pathlib import Path
from src.eda.client import Client,Refusal,check,fresh_dir,load,plain,save
from src.eda.flow import HOME
from src.learning.store import topics
from .tasks import POLICY,QUESTIONS,question,authorize

LESSONS={
    "M01":("同一网名不能证明铜线相连。先追踪供电线和地线，再比较可移动的末段。","为什么移动 220 mil 后，两条平行线段合计能缩短 440 mil？"),
    "M02":("保护状态以最新工程为准。上次可行的移动量也可能已经失效。","列出新提案和旧提案都要重新核对的对象。"),
    "M03":("参考面缺口可能迫使回流绕行。将主干和连接器尾段分开检查。","如果没有确认层序，能否由 DRC 零错误推断回流连续？"),
    "M04":("物理断口不能靠相同的网络标签弥补。修复后仍有断点就回退。","为什么增加一半铜线后，原先两个端点仍然分组？"),
    "M05":("按最高供电电压、最小电阻及零正向压降估算支路电流上界。","电流上限降低时，原来的 1 kΩ 候选为何被排除？"),
    "M06":("器件、对应引脚和允许范围不明确时先澄清。","需要哪些信息才能把‘更近’变成可以复核的要求？")
}


def register(sub):
    cmd=sub.add_parser("agent",help="模型读取公开任务，校验提案并复核工程证据",allow_abbrev=False)
    cmd.add_argument("sample",choices=sorted(QUESTIONS))
    cmd.add_argument("--intent",type=Path,help="模型输出的单一 JSON 文件，不提供时只输出任务")
    cmd.add_argument("--mode",choices=["教学","协作","自主"],default="协作")
    cmd.add_argument("--source",type=Path,help="仅 M01 接受已关闭的 stm-route 本机样板目录")
    cmd.add_argument("--cap",type=int,help="本人缩小 M01 允许的移动量，单位 mil")
    cmd.add_argument("--apply",action="store_true",help="明确允许另建本地副本并写入")
    cmd.add_argument("--approved",type=Path,help="协作时本人审过的 proposal.json 路径")


def details(key,args):
    if key in ("M01","M02"):
        from src.optimization.decoupling import propose,prepare
        from src.inspection.case01 import assess
        limit=args.cap or 220
        if args.source:
            plan=prepare(args.source,limit)[-1]
            identity=load(args.source/"design-hashes.json")["reopened"]
        else:
            base=HOME/"examples/case01"/("base.json" if key=="M01" else "locked.json")
            d=load(base)
            assess(d)
            identity=d["disk"]["reopened"]
            try:
                plan=propose(d["board"],d["spec"],d["bodies"],d["contours"],limit)
            except Refusal as err:
                check(key=="M02" and "锁定件禁止移动 C1" in str(err),"没有明确命中预期的锁定状态")
                return dict(result="拒绝",reason=str(err),writes=0)
        check(key=="M01" and plan["chosen"],"未拒绝锁定件或无合格方案")
        best=plan["chosen"]
        return dict(result="可审核",baseline=plan["baseline"]["pairs"][plan["target"]]["total_mm"],
                    limit_mil=limit,candidate_count=len(plan["options"]),dy_mil=best["dy_mil"],predicted_mm=best["predicted_mm"],
                    operations=best["ops"],source_digest=digest(identity),scope="只允许两条线段端点和一个器件")
    if key=="M03":
        from src.inspection.case02 import run
        return run(args.root)
    if key=="M04":
        from src.inspection.benchmark import replay
        return replay(args.root)["repair"]
    if key=="M05":
        from src.schematic.indicator import design
        spec=design(dict(load(HOME/"examples/indicator.json"),request=QUESTIONS[key]))
        save(args.root/"design.json",spec)
        return dict(result="可审核",resistor=spec["parts"][1]["supplier"],candidates=spec["candidates"],
                    spec_digest=digest(spec))
    return dict(result="澄清",writes=0,question="请明确工程、目标电容、对应引脚和可移动范围。")


def digest(data):
    return sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()).hexdigest()


def validate_flags(args):
    key=args.sample
    check(args.cap is None or (key=="M01" and 0<args.cap<=220),"仅可收紧 M01 的正位移上限")
    check(not args.source or key=="M01","此入口只有 M01 可选现有本地样板")
    check(not args.approved or (args.apply and args.mode=="协作"),"审核文件仅用于协作执行")
    if args.apply:
        check(args.intent and args.mode!="教学" and key in ("M01","M05"),"此项不允许写入")
        check(args.mode=="自主" or args.approved,"协作写入需要已审提案")
        check(args.source if key=="M01" else args.projects,"没有明确的本地工程或全离线目录")


def run(args):
    validate_flags(args)
    key=args.sample
    if not args.intent:
        check(not args.cap and not args.source,"请先提供提案，再指定移动量或工程")
        return dict(sample=key,prompt=question(key),mode=args.mode)
    p=plain(args.intent)
    check(p.is_file() and p.suffix.lower()==".json" and p.stat().st_size<=2051,"提案必须是小型 JSON 文件")
    intent=authorize(key,p.read_text(encoding="utf-8-sig"))
    # 必须先读上一次的审核文件，否则本轮新生成的提案可能变成自己的批准依据。
    if args.approved:
        try:
            reviewed=load(plain(args.approved))
        except (OSError,ValueError,RecursionError) as exc:
            raise Refusal("请提供本次运行前已存在的已审提案") from exc
    args.root=fresh_dir(args.out)
    print("本次输出",args.root,flush=True)
    rule=POLICY[key][-1]
    source=next((v for v in topics(rule)["rules"] if v["id"]==rule),None)
    check(source,"对应工程规则缺失")
    facts=details(key,args)
    proposal=dict(sample=key,mode=args.mode,request=QUESTIONS[key],intent=intent,facts=facts,
                  input_kind="本地基准" if args.source else "内置教学样板",rule=source)
    approval=dict(proposal,review_digest=digest(proposal))
    save(args.root/"proposal.json",approval)
    report=dict(sample=key,mode=args.mode,rule=rule,review_digest=approval["review_digest"],
                outcome=facts,executed=False)
    if args.mode=="教学":
        report.update(explanation=LESSONS[key][0],exercise=LESSONS[key][1],source=source["source"])
    if args.apply:
        if args.mode=="协作":
            check(reviewed==approval,"已审提案与当前工程、规则或动作不符")
        cli=Client(fresh_dir(args.root/"executed"),args.exe)
        cli.prepare()
        if key=="M01":
            from src.optimization.decoupling import optimize
            result=optimize(cli,args.source,facts["limit_mil"],approved=facts)
        else:
            from src.pcb.indicator import full
            data=dict(load(HOME/"examples/indicator.json"),request=QUESTIONS[key])
            from src.schematic.indicator import design
            check(digest(design(data))==facts["spec_digest"],"写入前指示板需求已变化")
            result=full(cli,args.projects,data)
        report.update(executed=True,verified=result)
    save(args.root/"result.json",report)
    return report
