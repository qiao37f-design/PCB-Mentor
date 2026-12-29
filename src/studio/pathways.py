"""端点量测的本机入口。用户条件只影响本次报告，不能作为自动修改指令。"""
from pathlib import Path

from src.eda.client import Client, check, load, fresh_dir, plain
from src.eda.flow import HOME, inspect_copy
from src.inspection.pathnet import limits, make_board, measure, select
from src.reporting.pathview import write


EXAMPLES = {
    "break": ("断线板", "case03/F3", "BUS_B", ("J1","2"), ("R3","2")),
    "fixed": ("补线板", "case03/repair", "BUS_B", ("J1","2"), ("R3","2")),
    "clock": ("主控晶振", "case01/base", "HSE_IN", ("U1","5"), ("X1","1")),
    "cap": ("去耦调整前", "case01/base", "VDD33", ("U1","24"), ("C1","1")),
    "moved": ("去耦调整后", "case01/modified", "VDD33", ("U1","24"), ("C1","1")),
    "four": ("四层电源", "case02/continuous", "VCC", ("J1","1"), ("U1","8")),
    "six": ("六层电源", "case05/six", "VCC", ("J1","1"), ("U1","8")),
    "stack": ("八层电源", "case05/repair", "VCC", ("J1","1"), ("U1","8")),
    "led": ("指示灯", "case04/2mA", "LED_A", ("R1","2"), ("D1","1")),
}


def example(key):
    check(type(key) is str and key in EXAMPLES,"请选择内置路径样板")
    title,source,net,a,b = EXAMPLES[key]
    return load(HOME/"examples"/(source+".json")),title,(net,a,b)


def report(sch,board,folder,title,focus=None,bounds=None):
    data = make_board(sch,board)
    picked = select(data,*(focus or ()))
    condition = bounds or limits()
    reading = None
    if picked:
        n,a,b = picked
        reading = measure(data["nets"][n],a,b,condition)
    data.update(title=title,initial=picked,limits=condition)
    write(folder,data,reading)
    return reading


def side_reports(base, destination, title, source, *, width=None, focus=None, pins=False):
    """从本次任务取一次读数。附加页单独记录失败，不能诱导用户重做已完成的实机操作。"""
    pages = {"paths": False}
    if pins:
        pages["pins"] = False
    failures = {}
    try:
        folder = plain(base) / destination
        # 新目录独占创建，即使已有同名目录或联接也不跟随或覆盖。
        folder.mkdir()
        sch, board = source()
    except Exception as error:
        return pages, {"source": type(error).__name__}
    for key in pages:
        try:
            if key == "paths":
                report(sch, board, folder, title, focus, limits(width=width))
            else:
                from src.inspection.pinmap import inspect
                inspect(sch, board, folder, origin=title)
            pages[key] = True
        except Exception as error:
            # 记录失败阶段和类型，不把路径或私有工程数据放进摘要。
            failures[key] = type(error).__name__
    return pages, failures


def register(sub):
    p = sub.add_parser("paths",help="在离线图中选择两个焊盘测平面走线")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--example", choices=list(EXAMPLES))
    source.add_argument("--project",type=Path,help="已关闭并授权只读的独立 .eprj3 副本")
    p.add_argument("--net",help="精确网名")
    p.add_argument("--start",nargs=2,metavar=("位号","端子号"))
    p.add_argument("--end",nargs=2,metavar=("位号","端子号"))
    p.add_argument("--max-mm",help="可选的平面走线长度上限（mm）")
    p.add_argument("--min-width-mm",help="可选的路径最小线宽下限（mm）")
    p.add_argument("--max-vias",help="可选的跨层过孔数上限")


def command(args):
    bounds = limits(args.max_mm,args.min_width_mm,args.max_vias)
    check((args.start is None and args.end is None) or (args.net and args.start and args.end),
          "指定端点时，请同时提供网络、起点与终点")
    focus = (args.net,args.start,args.end) if args.net is not None else None
    if args.project:
        source = plain(args.project)
        check(source.is_file() and source.suffix.lower()==".eprj3","请选择已关闭的目录工程副本")
        check(not args.out or not Path(args.out).resolve().is_relative_to(source.parent),
              "结果目录不得放在来源工程内")
        folder = fresh_dir(args.out)
        cli = Client(folder,args.exe)
        cli.check_closed(source)
        cli.prepare()
        verified = inspect_copy(cli,source)
        title = f"工程副本只读 · {source.name} · 来源 {verified['source_files']} 份文件摘要未变"
        sch,board = load(folder/"sch.json"),load(folder/"pcb.json")
    else:
        sample,name,default = example(args.example)
        title = "本地教学读数 · "+name
        focus = focus or default
        sch,board = sample["sch"],sample["board"]
        folder = fresh_dir(args.out)
    print("本次量测",folder,flush=True)
    initial = report(sch,board,folder,title,focus,bounds)
    return dict(page="paths.html",initial=initial,external_calls=0)
