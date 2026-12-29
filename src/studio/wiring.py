"""单网或多网补线。预览不授权执行，审批文件、工程路径与目标网络由本机窗口绑定。"""
from decimal import Decimal
from hashlib import sha256
from math import isfinite
import json
from pathlib import Path
import re

from src.eda.client import check, fresh_dir, load, plain, Refusal, save
from src.eda.flow import HOME
from src.eda import local_route
from src.geometry.contact import connectivity
from src.schematic.nets import extract
from .cases import result
from .eda import DesktopClient
from .pathways import side_reports

DETOUR = ((320, -717, 340, -699),)
CHALLENGES = {"double": ((288,-694,338,-688),(322,-733,599,-727)),
              "blocked": ((1,-710,599,-708),)}
OPS = {"wire-example", "wire-plan", "wire-apply"}


def rectangles(rows, *, desktop=True):
    limit = 4 if desktop else 16
    check(type(rows) is list and len(rows) <= limit, f"最多允许 {limit} 个禁行矩形")
    for box in rows:
        check(type(box) is list and len(box) == 4 and all(
            type(v) in (int, float) and abs(v) <= 1000000 and isfinite(v)
            and (not desktop or Decimal(str(v)).normalize().as_tuple().exponent >= -4)
            for v in box), "禁行区须为四个有效的 mil 坐标，桌面最多四位小数")
        check(box[0] < box[2] and box[1] < box[3], "坐标按左下、右上填写，宽高必须大于零")
    return rows


def request(req, destination):
    """必须在建立输出目录前执行，避免向原工程或旧审批目录添加文件。"""
    op = req.get("op")
    data = req.get("data")
    check(op in OPS and type(data) is dict, "布线请求格式不正确")
    if op == "wire-example":
        valid = ((set(data) <= {"assist", "detour"} and type(data.get("detour", False)) is bool)
                 or (set(data) == {"assist", "challenge"} and type(data["challenge"]) is str
                     and data["challenge"] in CHALLENGES))
        check(set(req) == {"op", "data"} and valid and type(data.get("assist")) is bool,
              "离线练习仅可切换辅助排序和已登记的教学障碍")
        return
    common = {"op", "data", "approved", "eda", "project"}
    check(req.get("approved") is True, "需要本人在本机确认使用已关闭的工程副本")
    if op == "wire-plan":
        check(set(req) == common and set(data) <= {"assist", "obstacles"} and type(data.get("assist")) is bool,
              "布线预览选项不符")
        rectangles(data.get("obstacles", []))
    else:
        check(set(req) == common | {"proposal", "proposal_sha256"} and not data
              and type(req["proposal_sha256"]) is str and re.fullmatch("[0-9a-f]{64}", req["proposal_sha256"]),
              "执行时不能替换预览中的设置或缺少审批凭据")
    source = plain(req["project"])
    exe = plain(req["eda"])
    check(exe.is_file() and exe.name.lower() == "lceda-pro.exe", "请使用嘉立创 EDA 专业版程序")
    check(source.is_file() and source.suffix.lower() == ".eprj3"
          and source.parent.name == source.stem, "请先选择目录名与索引一致的 .eprj3 工程副本")
    if destination is not None:
        output = Path(destination).absolute()
        check(output.resolve() == output and not output.resolve().is_relative_to(source.parent)
              and not source.is_relative_to(output.resolve()), "请把新输出目录放在所选工程之外，不能使用目录链接")
    if op == "wire-apply":
        proposal = plain(req["proposal"])
        check(proposal.is_file() and proposal.name == "proposal.json"
              and not proposal.is_relative_to(source.parent)
              and (destination is None or not output.resolve().is_relative_to(proposal.parent))
              and proposal.stat().st_size <= 1024 * 1024
              and sha256(proposal.read_bytes()).hexdigest() == req["proposal_sha256"],
              "原工程、输出目录与上轮审批须相互独立，预览内容不得更改")
        check(not (proposal.parent / "execution-started.json").exists(),
              "此方案已进入写入阶段，请回读该次记录，禁止重发")


def _endpoints(sch, board, names):
    # 优先量测原板不同铜组的引脚，避免默认选中已经连通的邻网。
    physical = connectivity(board, extract(sch["map"], "pins"))
    net = names[0]
    groups = physical["nets"][net]["groups"]
    return net, tuple(groups[0][0].split(".")), tuple(groups[-1][-1].split("."))


def _differences(out, first, last):
    from src.inspection.revision import compare
    from src.reporting.revision import write
    diff = compare(first, last)
    diff.update(case="自动补线 · 改前与成品", reason="按本次确认范围增加顶层线段",
                origin="同一独立副本写前读数与保存重开实测。比较过程未额外打开编辑器。")
    write(fresh_dir(out/"comparison"), diff, [first, last])


def publish(out, stage, plan, proof, before, sch, *, after=None, last_sch=None, digest=""):
    from src.reporting.wiring import render
    stats, targets = plan["summary"], plan["nets"]
    done = stage == "applied"
    count = stats["tracks"]
    if done:
        check(proof.get("verified") is True and proof.get("accepted") is True and proof["drc"] == 0
              and proof["connected"] == proof["total"] and proof["proposal_sha256"] == digest
              and proof["stage"] == "reopened" and proof["summary"] == stats and proof["nets"] == targets
              and after is not None and last_sch is not None,
              "验收结果与本次布线提案不一致，先检查记录，不要重发")
    # 附加报告只使用本次读数。报告失败必须与写入状态分开，避免用户误操作重跑。
    failures, pages = {}, {"paths": False, "pins": False}
    try:
        focus = _endpoints(sch, before, targets)
        pages, failures = side_reports(out, "inspect", "布线后 · 成品重开记录" if done else "补线前 · 原板读数",
            lambda: (last_sch, after) if done else (sch, before), focus=focus, pins=True)
    except Exception as error:
        failures["inspect"] = type(error).__name__
    if done:
        try:
            _differences(out, dict(sch=sch, board=before), dict(sch=last_sch, board=after))
        except Exception as error:
            failures["comparison"] = type(error).__name__
    can_open = False
    try:
        render(out/"route-plan.html", stage, before, plan, proof, pages, done and "comparison" not in failures)
        can_open = True
    except Exception as error:
        if not done:
            raise Refusal("预览图生成失败，请先检查输入和报告目录，暂不批准执行") from error
        failures["routing"] = type(error).__name__
    if done:
        title, scope = "补线完成并通过重开复核", "本次 EDA 实机 · 新副本"
        note = "已保留原工程与备份。点「编辑副本目录」，在专业版打开其中的 .eprj3。编辑后请重新检查。"
    elif stage == "plan":
        title, scope = "已生成可核对的补线方案", "本次 EDA 读数 · 未写入走线"
        note = "先看布线对比。只有本次未改变的预览可经单独确认在新副本执行。"
    else:
        title, scope = "已在 F3 断线样板上找到候选", "离线教学 · 未连接编辑器"
        note = "样板仅用于预演。实际布线请在「我的工程」选择已关闭的副本，再点「预览自动布线」。"
    steps = ["目标网络为 " + "、".join(targets) + "。保留已有器件、焊盘和全部原线。",
             f"检查了 {stats['expanded']} 条候选。"
             + (f"本机排序器给 {stats['ranked']} 条候选评分。" if stats["ranked"] else "本轮没有调用学习排序器。"),
             "已核对全部网络和原生 DRC。请另做电气与实物复核。" if done else
             "量测与引脚页显示补线前的状态。新路线只做几何和连接预检，尚无新板的原生 DRC。"]
    channel = stats.get("channel", {})
    if channel.get("fallback"):
        steps.append(f'通道试算未完成，丢弃临时走线后按完整规则预算重新搜索。试算检查 {channel["checks"]} 次。')
    elif channel.get("chosen"):
        steps.append(f'采用学习模型推荐的通道。另做 {channel["cleanup_checks"]} 次折线复核，'
                     f'比整理前缩短 {channel["saved_mm"]:.6f} mm，减少 {channel["removed_bends"]} 个折点。')
    if stats.get("maze_nodes"):
        steps.append(f"常规路径受阻，A* 搜索展开 {stats['maze_nodes']} 个节点，检查 {stats['maze_edges']} 条边。")
    steps.extend(plan.get("drill_notes", []))
    if plan["obstacles"]:
        steps.append("禁行矩形只限制这次求解，不写为工程规则。")
    if failures:
        steps.append("附加报告未全部生成。请查看本次记录，不要因此重复布线。")
    final = f"{len(before['drc']['issues'])} → {proof['drc']}" if done else str(len(before["drc"]["issues"]))
    return result(title, note, [["新增线段", str(count)], ["新增长度", f"{stats['added_mm']:.6f} mm"],
                   ["原生 DRC" if done else "原板 DRC", final]], steps, title="自动布线 · 只补未连网络",
                  scope=scope, verdict="ok" if done else "info", agent=None, wire=stage, routing=can_open,
                  wire_digest=digest, wire_tracks=count, wire_mm=stats["added_mm"], wire_nets=targets,
                  wire_ai=stats["assist"], wire_ranked=stats["ranked"], wire_examined=stats["expanded"],
                  wire_obstacles=plan["obstacles"], wire_verified=done,
                  wire_maze_nodes=stats.get("maze_nodes", 0),
                  wire_channel_used=bool(channel.get("chosen")), wire_trim_mm=channel.get("saved_mm", 0.),
                  wire_shortcuts=channel.get("removed_bends", 0),
                  report_errors=failures, design=False, **pages)


def run(req, out, progress, *, obstacles=None):
    request(req, out)
    op, data = req["op"], req["data"]
    if op == "wire-example":
        progress("读取 F3 断线样板，复核未连网络和规则")
        sample = load(HOME/"examples/case03/F3.json")
        sch, board = sample["sch"], sample["board"]
        default = CHALLENGES.get(data.get("challenge"), DETOUR if data.get("detour") else ())
        boxes = obstacles if obstacles is not None else default
        plan = local_route.dry_plan(sch, board, assist=data["assist"], obstacles=boxes)
        save(out/"example.json", dict(plan, stage="example", verified=False))
        return publish(out, "example", plan, None, board, sch)
    cli = DesktopClient(out, plain(req["eda"]), progress)
    source = plain(req["project"])
    progress("确认专业版环境与已关闭的来源工程")
    cli.check_closed(source)
    cli.prepare()
    if op == "wire-plan":
        progress("只读独立副本，确认规则、网表、断点与候选")
        boxes = data.get("obstacles", []) if obstacles is None else obstacles
        plan = local_route.preview(cli, source, assist=data["assist"], obstacles=boxes)
        check(plan["obstacles"] == boxes and plan["summary"]["assist"] is data["assist"],
              "预览方案不符合所选布线条件，停止审批")
        digest = sha256(plain(out/"proposal.json").read_bytes()).hexdigest()
        return publish(out, "plan", plan, None, load(out/"pcb.json"), load(out/"sch.json"), digest=digest)
    doc = plain(req["proposal"])
    raw = doc.read_bytes()
    digest = req["proposal_sha256"]
    check(sha256(raw).hexdigest() == digest, "审批已改变，停止布线")
    plan = json.loads(raw)
    progress("在新副本复算原提案，确认一致后只增加顶层线段")
    try:
        proof = local_route.execute(cli, source, doc, proposal_sha256=digest)
    except Exception as exc:
        if (doc.parent/"execution-started.json").exists():
            raise Refusal("布线已进入写入阶段，当前未完成验收。请保留日志并回读副本，禁止重发。"
                          + (str(exc) if isinstance(exc, Refusal) else type(exc).__name__)) from exc
        raise
    progress("复用重开记录，生成补线对照、量测和引脚报告")
    return publish(out, "applied", plan, proof, load(out/"before-pcb.json"), load(out/"before-sch.json"),
                   after=load(out/"re-pcb.json"), last_sch=load(out/"re-sch.json"), digest=digest)


def register(sub):
    p = sub.add_parser("wire", allow_abbrev=False, help="先预览已有双层板的补线，再单独批准写入独立副本")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--example", choices=("break",), help="用 F3 样板离线试布线")
    src.add_argument("--project", type=Path, help="已关闭的授权 .eprj3 工程副本")
    p.add_argument("--assist", action="store_true", help="直连受阻时允许本地学习模型在相近线长内排序")
    p.add_argument("--obstacle", type=float, nargs=4, action="append", default=[],
                   metavar=("X1", "Y1", "X2", "Y2"), help="本次补线的附加禁行矩形，板坐标 mil，左下和右上")
    p.add_argument("--apply", action="store_true", help="确认在新副本执行，必须同时提供 --approved")
    p.add_argument("--approved", type=Path, help="上一次真实工程预览中的 proposal.json")


def command(args):
    from .receipt import receipt
    check(args.apply == bool(args.approved), "实际写入需要 --apply 和上轮 --approved 提案路径")
    rectangles(args.obstacle, desktop=False)
    if args.apply:
        check(args.project and not args.assist and not args.obstacle, "工程执行只用原预览条件，不能修改方案或使用练习题")
        doc = plain(args.approved)
        check(doc.is_file() and doc.name == "proposal.json" and doc.stat().st_size <= 1024*1024,
              "须明确提供实机预览的 proposal.json")
        req = dict(op="wire-apply", approved=True, project=args.project, eda=args.exe, proposal=doc,
                   proposal_sha256=sha256(doc.read_bytes()).hexdigest(), data={})
    else:
        req = dict(op="wire-example" if args.example else "wire-plan", data=dict(assist=args.assist))
        if args.project:
            req.update(approved=True, project=args.project, eda=args.exe)
    request(req, args.out)
    root = fresh_dir(args.out)
    print("本次输出", root, flush=True)
    value = run(req, root, lambda msg: None, obstacles=args.obstacle)
    save(root/"result.json", value)
    receipt(root, value)
    return value
