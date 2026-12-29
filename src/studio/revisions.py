"""教学快照与本机双工程走同一个比较器。只有手工选择实机任务时才接触编辑器。"""
from pathlib import Path
from src.eda.client import check, fresh_dir, load, plain
from src.eda.flow import HOME
from src.inspection.project_pair import collect, indexes
from src.inspection.revision import compare, limit_mm, planned_refs
from src.reporting.revision import write
from .eda import DesktopClient
from .cases import result
from .pathways import EXAMPLES, side_reports

SAMPLES = {
    "part": ("指示板换料", "case04/2mA", "case04/4mA"),
    "move": ("主控去耦调整", "case01/base", "case01/modified"),
    "fault": ("断线补回", "case03/F3", "case03/repair"),
    "open": ("人为断线", "case03/repair", "case03/F3"),
    "copper": ("八层地铜修补", "case05/gap", "case05/repair"),
}

# 每组教学板选同一对端点，倒序比较时仍使用同一对。实读工程不按网名猜测对应端点。
SAMPLE_PATHS = {"part":"led", "move":"cap", "fault":"break", "open":"break", "copper":"stack"}


def change_reason(raw):
    if raw is None:
        return ""
    check(type(raw) is str and len(raw)<=200 and all(ch.isprintable() or ch=="　" for ch in raw),
          "修改原因可留空，最多填写一行 200 字的普通文字")
    return raw.strip()


def deliver(samples, proof, out, title, width, only_parts=None, reason="", *, labels=None, focus=None):
    report = compare(*samples, min_width=width, only_parts=only_parts)
    evidence = (f"实机读取两份独立副本，改前 {proof[0]['files']} 份、改后 {proof[1]['files']} 份来源文件摘要均未变。"
                if proof else "复算已保存的编辑器重开记录。本次未连接编辑器。")
    report.update(case=title, reason=change_reason(reason), origin=evidence, sources=proof, scope="只读改版对照，不构成量产或电气放行")
    write(out, report, samples)
    # 差异报告已独立完成。两侧量测仅读本次配对，目录名和身份不由工程名称决定。
    pages, failures = {}, {}
    for i, (key, side) in enumerate((("before","改前"),("after","改后"))):
        origin = "本次只读快照" if proof else "教学样板"
        page_title = f"{side} · {origin} · {labels[i] if labels else title}"
        sample = samples[i]
        made, errors = side_reports(out, key+"-paths", page_title,
            lambda s=sample: (s["sch"], s["board"]), width=width, focus=focus)
        pages[key] = made["paths"]
        if errors:
            failures[key] = errors
    a,b=report["drc"]
    summary=report["levels"]
    steps=[f"核对 {report['comparable']} 个可比位号。先处理 {summary.get('stop',0)} 条，需确认 {summary.get('review',0)} 条。"]
    if report["min_width_mm"]:
        steps.append("指定线宽下限 "+report["min_width_mm"]+" mm。低于下限的线段数 %d → %d。" % tuple(report["narrow"]))
    if plan := report["plan"]:
        steps.append("计划仅换料 "+"、".join(plan["requested"])+"。核实到 "+str(len(plan["changed"]))+
                     " 个型号或料号变化，未确认 "+str(len(plan["unverified"]))+
                     " 个，另有 "+str(len(plan["unexpected"]))+" 类对象或操作超出范围。")
    for r in report["rows"][:3]:
        detail = (r["action"] if r["category"]=="低于指定线宽" else
                  f'{r["before"]} → {r["after"]}')
        steps.append(f'{r["target"]} · {r["category"]}　{detail}'[:235])
    steps.append("在差异表中搜索位号或网络。改前独有的图元为橙色，改后独有的图元为绿色。")
    if all(pages.values()):
        steps.append("两版量测来自本次比较。请选同一网络和同一对焊盘再比较路径。")
    elif failures:
        missing = "、".join(label for k,label in (("before","改前"),("after","改后")) if not pages[k])
        steps.append(f"{missing}量测页未生成，已保留差异表。可在记录目录核对失败项。")
    heading = ("改后仍有需要处理的问题" if report["verdict"]=="stop" else
               "请核对物料、封装或相关变化" if report["materials"] else
               "请确认这些变更" if report["verdict"]=="warn" else
               "已生成两版差异表" if report["rows"] else "可比范围内未发现差异")
    return result(heading, evidence+"本次不写入工程。请结合原理图和实际铜连接判断。",
                  [["PCB 违规明细",f"{a} → {b}"],["位置或朝向",str(len(report["moves"]))],
                   ["PCB 物料或封装",str(len(report["materials"]))]], steps,
                  title="版本对比 · "+title, scope="两份副本实机只读" if proof else "版本样板复算",
                  verdict=report["verdict"], revision=True, agent=None, path_pages=pages, report_errors=failures)


def run(req, out, progress):
    data = req.get("data", {})
    check(type(data) is dict and not data.keys()-{"example","min_width","only_parts","reason"}, "只接受比较样例、线宽下限、计划换料位号和修改原因")
    width = data.get("min_width")
    limit_mm(width)
    reason = change_reason(data.get("reason"))
    only_parts = data.get("only_parts")
    planned_refs(only_parts)
    if req.get("op") == "revision-example":
        key = data.get("example")
        check(type(key) is str and key in SAMPLES, "请先选择对比样板")
        title, left, right = SAMPLES[key]
        progress("根据两版编辑器记录检查位号、网络、走线及原生违规")
        return deliver([load(HOME/"examples"/(n+".json")) for n in (left,right)],None,out,title,width,only_parts,reason,
                       labels=(left,right), focus=EXAMPLES[SAMPLE_PATHS[key]][2:])
    check(req.get("op")=="revision" and req.get("approved") is True and "example" not in data,
          "比较实际副本需要本人选择并确认两份工程")
    binary = plain(req["eda"])
    check(binary.is_file() and binary.name.lower()=="lceda-pro.exe", "请先选择专业版 lceda-pro.exe")
    samples,proof=collect(req["project"],req["candidate"],out,
                          lambda p: DesktopClient(p, binary, progress), progress)
    # 仅将最后一级目录名和文件名写入本机对照，便于找回两版方向。
    names = [Path(req[k]) for k in ("project", "candidate")]
    titles = [p.parent.name + "/" + p.name for p in names]
    return deliver(samples, proof, out, "改前 " + titles[0] + " → 改后 " + titles[1], width, only_parts, reason,
                   labels=titles)


def register(sub):
    p = sub.add_parser("revision", help="只读对比两份改版工程。使用 --example 可直接复算样板")
    p.add_argument("--example",choices=list(SAMPLES))
    p.add_argument("--before",type=Path,help="授权且已关闭的改前 .eprj3 副本")
    p.add_argument("--after",type=Path,help="授权且已关闭的改后 .eprj3 副本")
    p.add_argument("--reason",help="可选的改版原因，仅作本机记录，不改变检查条件")
    p.add_argument("--only-parts",help="只换料时的位号清单，如 R1,C2。默认不限制改版范围")
    p.add_argument("--min-width-mm",help="可选的用户线宽下限，单位 mm")


def command(args):
    data=dict(min_width=args.min_width_mm,only_parts=args.only_parts,reason=change_reason(args.reason))
    planned_refs(args.only_parts)
    limit_mm(args.min_width_mm)
    if args.example:
        check(not args.before and not args.after,"教学样板和实际工程不可混用")
        data["example"]=args.example
        req=dict(op="revision-example",data=data)
    else:
        check(args.before and args.after,"请同时提供 --before 与 --after，或用 --example 复算样板")
        if args.out:
            indexes(args.before,args.after,args.out)
        req=dict(op="revision",project=args.before,candidate=args.after,eda=args.exe,data=data,approved=True)
    root=fresh_dir(args.out)
    print("本次对比",root,flush=True)
    summary = run(req,root,lambda text:print(text,flush=True))
    for key, label in (("before","改前"),("after","改后")):
        print(label+"量测", root/(key+"-paths")/"paths.html" if summary["path_pages"][key] else "未生成",flush=True)
    return summary
