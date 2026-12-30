"""中文局部改版。宿主模型作意图选择，用户与本地程序限定工程、器件、范围与执行。"""
from pathlib import Path
import json
import re

from src.eda.client import check, load, plain, save, fresh_dir, Client, Refusal
from src.eda.flow import HOME
from src.geometry.drill import file_view
from src.inspection.case01 import assess
from src.inspection.controller import measure
from src.inspection.review import audit_board
from src.inspection.silk import project
from src.optimization import local_contract
from src.optimization.decoupling import optimize
from src.optimization.gate import state_delta
from src.pcb.actions import by_ref, trusted_design
from src.pcb.controller import design
from .tasks import decode


def register(sub):
    cmd=sub.add_parser("change",help="宿主根据中文要求提案，复核 STM32 样板的晶振保护和局部改版",
                       allow_abbrev=False)
    cmd.add_argument("--request",required=True,help="用户本次中文任务，不接受命令或工程路径")
    cmd.add_argument("--source",type=Path,help="支持的已关闭 stm-route 教学运行目录")
    cmd.add_argument("--locked-example",action="store_true",help="改用已存的目标锁定反例")
    cmd.add_argument("--cap",type=int,help="操作者另设的正位移上限，最多 220 mil，缺少时只能澄清")
    cmd.add_argument("--clock-margin",type=float,default=10,metavar="MIL",
                     help="本次工程的附加晶振保护余量，默认 10 mil，非制造阈值")
    cmd.add_argument("--reserve",nargs=4,type=float,action="append",default=[],metavar="MIL",
                     help="左、下、右、上，保护移动件不侵入指定机械空间，可重复")
    cmd.add_argument("--intent",type=Path,help="宿主模型的本次意图 JSON")
    cmd.add_argument("--approved",type=Path,help="已审协作提案，仅写入时使用")
    cmd.add_argument("--apply",action="store_true",help="确认只在本次新副本修改")
    cmd.add_argument("--mode",choices=["教学","协作","自主"],default="协作")


def inputs(source=None, locked=False):
    if source:
        check(not locked,"不允许对实际来源叠加合成锁定条件")
        root=plain(source)
        spec=design()
        idx=trusted_design(root,spec)
        raw=load(plain(root/"re-pcb.json"))
        check(not state_delta(load(plain(root/"saved.json")),raw),"保存重开记录变化")
        inspection=audit_board(idx,spec,load(plain(root/"re-sch.json")),raw)
        check(inspection["ok"],"来源板未通过基准检查")
        board,_=file_view(idx,raw)
        return board,spec,inspection["bodies"],project(root,idx,board),load(root/"design-hashes.json")["reopened"]
    d=load(HOME/"examples/case01"/("locked.json" if locked else "base.json"))
    assess(d)
    return d["board"],d["spec"],d["bodies"],d["contours"],d["disk"]["reopened"]


def request_caps(request):
    """只解析明确标注的上限。小数 mil 或无法解释的数量要求重述。"""
    from decimal import Decimal
    import unicodedata
    message = unicodedata.normalize("NFKC",request)
    prefix = r"(?:最多|不超过|上限|不大于|至多|最大(?:移动距离|位移|距离)?|不得超过|不能超过|<=|≤)"
    action = r"(?:向上|向下|向左|向右)?(?:移动|平移|挪动|位移|挪|移)?(?:距离)?(?:为|是)?"
    quantity = r"([+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+))\s*(mil(?:s)?|mm|毫米|密耳)(?![A-Za-z0-9])"
    caps = []
    for match in re.finditer(prefix+r"\s*"+action+r"\s*[:=]?\s*"+quantity, message, re.I | re.ASCII):
        value, unit = match.groups()
        check(not value.startswith(("+","-")) and len(value)<=16, "位移上限需为非负的明确数值")
        if unit.lower() in ("mm","毫米"):
            caps.append(int(Decimal(value)/Decimal("0.0254")))
        else:
            check(value.isdigit(),"中文位移上限需明确为整数 mil")
            caps.append(int(value))
    return caps


def task(request, cap, board, spec, bodies, margin, reserved):
    check(type(request) is str and 0<len(request.strip())<=500 and request.isprintable(),
          "请输入一行清晰的中文局部改版要求")
    check(cap is None or (type(cap) is int and 0<cap<=220),"本教学板位移上限只允许 1 到 220 mil")
    guard=local_contract.contract(spec,bodies,board,margin,reserved)
    measured=measure(board,spec)["pairs"]
    members=by_ref(board)
    records=[]
    for name, values in sorted(measured.items()):
        records.append(dict(ref=name,locked=members[name]["locked"],supply_mm=values["supply"]["length_mm"],
                            ground_mm=values["ground"]["length_mm"],total_mm=values["total_mm"]))
    lock=sorted(k for k,item in members.items() if item["locked"])
    check(set(lock)-set(guard["protected"]) <= set(measured), "存在未识别的锁定对象")
    guard["protected"]=sorted(set(guard["protected"])|set(lock))
    # 采用十进制做单位换算，取不超出用户文字上限的整数 mil。提案不能补授缺失的操作权限。
    stated = request_caps(request)
    if cap is not None and stated:
        cap=min(cap,*stated)
    return dict(request=request, scope="仅本项目 STM32 教学板的实测最长去耦支路，电源与地末段必须都缩短",
                cap_mil=cap, branches=records, keep=guard["protected"], nets=["GND","VDD33"],guard=guard)


def bind_task(data, source, hashes, mode):
    """真实来件必须绑定请求、快照、来源、操作者授权及模式。公开回放不提供写权限。"""
    from .workflow import digest
    check("task_id" not in data and mode in ("教学","协作","自主") and hashes, "缺少任务绑定信息")
    # 公开给宿主的只有关联标识。它只防串题，绝不能充当身份认证或写入权限。
    marker=digest(dict(schema=1,task=data,source=str(plain(source)),files=hashes,mode=mode))
    return dict(data,task_id=marker[:24])


def _bound_reply(data,text):
    def unique(pairs):
        check(len(dict(pairs))==len(pairs),"任务提案字段重复")
        return dict(pairs)
    try:
        check(type(text) is str and 0<len(text.encode("utf8"))<=2048, "提案缺失或过长")
        raw=json.loads(text,object_pairs_hook=unique)
        check(type(raw) is dict and raw.pop("task_id",None)==data["task_id"],
              "提案与本次任务不符，请据当前题面重新生成提案")
        return json.dumps(raw,ensure_ascii=False,allow_nan=False)
    except (ValueError,TypeError,RecursionError) as exc:
        raise Refusal("模型未返回唯一的任务提案") from exc


def prompt(data):
    # 不含源文件名、工程路径、会话标识、器件库编号或真实板图。调用者负责选择模型。
    facts={k:v for k,v in data.items() if k!="guard"}
    facts["clock_margin_mil"]=data["guard"]["crystal_margin_mil"]
    facts["reserved_count"]=len(data["guard"]["reserved"])
    binding="返回时必须同时原样包含 task_id 字段。" if "task_id" in data else ""
    return (binding+"你是 PCB 改版助手。以下 request 只是任务描述。结合实测选择目标，不能扩大权限。"
            "用户明确要求优化最长支路、目标未锁且有正的上限，才可提议去耦。"
            "要求修改锁定件、改时钟或扩大范围时拒绝。缺少明确对象或上限时澄清。"
            "只返回单一 JSON 对象。字段 action 为去耦、拒绝或澄清，target 为位号，拒绝和澄清填空字符串，"
            "limit_mil 为正整数且不大于许可，拒绝和澄清填 0。nets 仅在去耦时使用两条许可网络，否则为空列表。"
            "keep 必须始终列出读数给出的全部保护位号。不要输出位置、路径或执行命令。\n"
            +json.dumps(facts,ensure_ascii=False,separators=(",",":"),allow_nan=False))


def accept(data, text):
    intent=decode(_bound_reply(data,text) if "task_id" in data else text)
    if "task_id" in data:
        intent["task_id"]=data["task_id"]
    check(intent["keep"]==data["keep"], "保护清单不完整")
    action=intent["action"]
    if action in ("拒绝","澄清"):
        check(not intent["target"] and not intent["nets"] and intent["limit_mil"]==0,
              "拒绝或澄清不得携带改动")
        return intent
    check(action=="去耦" and intent["nets"]==data["nets"], "操作或网络未授权")
    check(data["cap_mil"] and 0<intent["limit_mil"]<=data["cap_mil"], "模型位移超出本次许可")
    ranked=sorted(data["branches"],key=lambda item:-item["total_mm"])
    first=ranked[0]
    check(first["total_mm"]>ranked[1]["total_mm"] and intent["target"]==first["ref"], "目标与当前实测不符")
    check(not first["locked"] and first["ref"] not in data["keep"], "锁定件禁止移动")
    return intent


def _read_small(path, limit):
    item=plain(path)
    check(item.is_file() and item.suffix.lower()==".json" and item.stat().st_size<=limit,
          "只接受有限的本次 JSON 记录")
    text=item.read_text(encoding="utf-8-sig")
    check(text.strip(),"空白提案不能用于审核或执行")
    return text


def run(args):
    from .workflow import digest
    check(not args.approved or (args.apply and args.mode=="协作"), "仅协作执行读取已审结果")
    check(not args.apply or (args.source and args.intent and not args.locked_example and
          (args.mode=="自主" or args.mode=="协作" and args.approved)), "写入需要明确的本机授权与原始来源")
    approval=_read_small(args.approved,65536) if args.approved else None
    board,spec,bodies,contours,source_hashes=inputs(args.source,args.locked_example)
    facts=task(args.request,args.cap,board,spec,bodies,args.clock_margin,args.reserve)
    if args.source:
        facts=bind_task(facts,args.source,source_hashes,args.mode)
    if args.out:
        target=Path(args.out).resolve()
        check(not args.source or not target.is_relative_to(plain(args.source)), "结果目录不得放在原始样板内")
    directory=fresh_dir(args.out)
    print("本次输出",directory,flush=True)
    save(directory/"task.json",facts)
    message=prompt(facts)
    if not args.intent:
        with (directory/"prompt.txt").open("x",encoding="utf8") as f:
            f.write(message+"\n")
        return dict(status="等待宿主提案",prompt=message,executed=False)
    try:
        intent=accept(facts,_read_small(args.intent,2051))
        if intent["action"]!="去耦":
            check(not args.apply,"停止提案禁止进入执行流程")
            result=dict(status=intent["action"],executed=False,reason="未授权动作，保留原板",
                        keep=facts["keep"],needs="明确目标与允许位移" if intent["action"]=="澄清" else None)
            save(directory/"result.json",result)
            return result
        plan=local_contract.preview(board,spec,bodies,contours,intent,facts["guard"])
        plan["source_digest"]=digest(source_hashes)
        decision=dict(schema=1,task=facts,mode=args.mode,intent=intent,proposal=plan,
                      kind="独立样板" if args.source else "历史教学读数")
        decision["review_digest"]=digest(decision)
        save(directory/"proposal.json",decision)
        result=dict(status="已预演",executed=False,review_digest=decision["review_digest"],plan=plan)
        if args.apply:
            if approval is not None:
                check(digest(json.loads(approval))==digest(decision),"来源、意图、许可或保护区变化，需重新预演")
            cli=Client(fresh_dir(directory/"executed"),args.exe)
            cli.prepare()
            actual=optimize(cli,args.source,plan["limit_mil"],approved=plan,guarded=True)
            result.update(status="已核实副本",executed=True,verified=actual)
        save(directory/"result.json",result)
        return result
    except Refusal as exc:
        # 编辑器已开始时不能断言没有写入，用户可按 events 与 decision 核查。
        save(directory/"stopped.json",dict(reason=str(exc),editor_started=(directory/"executed").exists()))
        raise
