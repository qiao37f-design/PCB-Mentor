"""实机入口只接受本机窗口选择的路径，写入仅限新建的指示灯教学板。"""
from pathlib import Path
import re
from src.eda.client import Client, check, clone, plain, manifest, load, fresh_dir, run_cli
from src.eda.flow import inspect_copy
from src.pcb.indicator import layout
from src.schematic.indicator import generate
from .cases import led_input, result

STEPS = {
    "lookup": "核对本机器件库", "new": "建立独立底稿", "place": "放置原理图器件",
    "wire": "核对原理图连接", "openPCB": "检查 PCB 画布",
    "pcb": "读取板图和设计规则检查结果", "export": "核对制造文件",
    "view": "保存图纸预览", "close": "核对本次会话已关闭"
}


class DesktopClient(Client):
    def __init__(self, output, exe, progress):
        super().__init__(output, exe)
        self.progress = progress

    def record(self, **event):
        super().record(**event)
        if event.get("action") in STEPS and event.get("received", True):
            self.progress(STEPS[event["action"]])


def doctor(exe):
    help_text = run_cli(exe, ["--help"], timeout=25)
    match = re.search(r"(?:JLCEDA|EasyEDA) Pro ([\w.]+)", help_text)
    check(match and "invoke" in help_text, "请使用带 CLI 的嘉立创 EDA 专业版")
    state = run_cli(exe, ["doctor"], timeout=25)
    connected = state.get("connected") is True
    check(not connected or state.get("versionMatch") is True, "桥接和客户端版本不一致，暂停实机任务")
    return result("找到专业版 " + match[1],
                  "已连接到编辑器。" if connected else "编辑器当前未连接，实机任务会尝试启动独立窗口。",
                  [["客户端", match[1]], ["桥接", "已连接" if connected else "待连接"],
                   ["版本一致性", "一致" if connected else "待连接后检查"]],
                  ["检查仅执行帮助和连接诊断。", "本工具实测版本为 4.1.78。请使用全离线模式与本机器件库。",
                   "生成前请核对全离线默认工程目录。此检查未创建工程。"],
                  title="本机环境检查", scope="本次实机检测 · 只读", agent=None)


def editable(board):
    # 用户可编辑自己的副本，验收时测量的原板及摘要始终留在 board/design 下。
    paths = list((board / "design").glob("*/*.eprj3"))
    check(len(paths) == 1 and plain(paths[0]).is_relative_to(board)
          and re.fullmatch("PM-[a-f0-9]{12}", paths[0].stem) and paths[0].parent.name == paths[0].stem,
          "生成结果未能确认，请先检查运行记录，不要重复创建")
    index = paths[0]
    checks = load(board / "design-hashes.json")
    check(checks["saved"] == checks["reopened"] == manifest(index.parent), "成品已变更，停止复制")
    new = clone(index, board.parent / "editable" / index.stem)
    check(manifest(new.parent) == checks["saved"], "编辑副本与重开读数不一致，请先核对")
    return new


def show_editor(cli, file):
    # 只响应用户在成功任务上点击编辑。可见窗口归用户，此处绝不自动关闭。
    index = plain(file)
    check(index.suffix.lower() == ".eprj3" and index.parent.name == index.stem
          and re.fullmatch("PM-[a-f0-9]{12}", index.stem)
          and index.parent.parent.name == "editable", "只支持本次生成的编辑副本")
    check(load(index).get("name") == index.stem, "编辑副本的项目身份已经改变，请从目录确认")
    cli.check_closed(index)
    row = cli.call("open", "--path", index.as_posix())
    check(isinstance(row, dict) and row.get("sessionId") and row.get("headless") is False
          and row.get("path") and Path(row["path"]).resolve() == index,
          "未能确认可见窗口，请先查看专业版窗口，不要重复打开")
    return result("编辑副本已在专业版中打开", "保存时会同步到编辑副本，验收板和原始记录不受影响。",
                  [["可见窗口", "已交接"], ["验收板", "保留"], ["编辑副本", "独立"]],
                  ["请在专业版中自行保存、关闭此窗口。", "需要再次打开时，从生成任务点“工程目录”。"],
                  title="打开编辑副本", scope="本次 EDA 实机运行", agent=None)



def pin_report(sch, board, directory, source_files=None, sample="break", project=""):
    from .pathways import EXAMPLES, report
    from src.inspection.pinmap import inspect
    m = inspect(sch, board, directory)
    demo = source_files is None
    name,_,*focus = EXAMPLES[sample]
    title = "本地教学读数 · " + name if demo else "只读工程副本 · " + project
    report(sch, board, directory, title, focus if demo else None)
    groups = len(board["drc"]["groups"])
    attention = bool(groups or m["drc_items"] or sch["drc"] or m["pending"] or m["different"] or m["notes"])
    info = (f"复算{name}的实机记录，本次没有启动编辑器。" if demo else
            f"检查前后原件 {source_files} 份文件的摘要一致。")
    return result("有需要回图核对的项目" if attention else "已对照原理图引脚和 PCB 焊盘",
                  info + "网名相同仍可能断线。点“量测走线”选两个焊盘，或用“引脚与焊盘”核对网名。",
                  [["网名一致", str(m["matched"])], ["不同 / 待确认", f'{m["different"]} / {m["pending"]}'],
                   ["PCB 违规明细", str(m["drc_items"])]],
                  ["读到 %d 个器件、%d 个网络、%d 层铜。" %
                   (len(board["components"]), len(board["nets"]), board["count"]),
                   "原理图检查项 %d 条，PCB 规则检查 %d 组。两侧未分网 %d 组，单列且不计入一致。" %
                   (len(sch["drc"]), groups, m["empty"]),
                   "明细包含线段长度小计和过孔数。分支、圆弧、过孔纵深和铜面需要另查，不能推断传播延时。",
                   "本地数据在 inspect 目录，未验证任意工程的完整铜连接、电气功能或可制造性。"],
                  title=("断线样板 · 引脚对照" if sample=="break" else name+" · 走线量测") if demo else "我的工程 · 只读检查",
                  scope="教学板记录复算" if demo else "本次实机检测 · 原件未改动",
                  agent=None, pins=True, paths=True, verdict="warn" if attention else "info")


def run(req, out, progress):
    op = req["op"]
    check(req.get("approved") is True, "需要本机确认实机操作")
    exe = plain(req["eda"])
    check(exe.is_file() and exe.name.lower() == "lceda-pro.exe", "请先选择官方 lceda-pro.exe")
    if op == "doctor":
        return doctor(exe)
    if op == "edit":
        progress("正在打开独立编辑副本")
        return show_editor(Client(out, exe), req["project"])
    if op == "inspect":
        file = plain(req["project"])
        check(file.is_file() and file.suffix.lower() == ".eprj3" and not out.is_relative_to(file.parent),
              "请选择独立、已关闭的 .eprj3 目录工程")
    else:
        check(op == "build", "未知实机操作")
        from .planning import options
        routing = options(req["data"])
        data, spec = led_input(req["data"])
        if routing:
            from src.pcb.indicator_search import preflight
            progress("用同料号样板检查已知冲突，尚未新建工程")
            preflight(spec["requirements"]["limit_ma"], obstacles=routing["obstacles"])
        root = plain(req["projects"])
        check(root.is_dir(), "全离线工程位置需为已存在的目录")
    cli = DesktopClient(fresh_dir(out / ("inspect" if op == "inspect" else "logic")), exe, progress)
    progress("核对编辑器状态和独立会话")
    cli.prepare()
    if op == "inspect":
        progress("复制工程并核对源文件摘要")
        d = inspect_copy(cli, file)
        progress("按位号和编号核对引脚、焊盘及网名")
        return pin_report(load(cli.output / "sch.json"), load(cli.output / "pcb.json"), cli.output, d["source_files"], project=file.name)
    progress("检查物料、极性和机械约束")
    generate(cli, root, data)
    progress("生成布局和布线候选，准备保存与重开")
    board = fresh_dir(out / "board")
    d = layout(DesktopClient(board, exe, progress), cli.output, **routing)
    if routing:
        routed = d.get("routing", {})
        check(routed.get("verified") is True and routed.get("stage") == "reopened"
              and routed.get("report") == "route-plan.html"
              and routed.get("obstacles") == [list(box) for box in routing["obstacles"]]
              and routed.get("proposed", {}).get("length_mm") == d["length_mm"],
              "无法确认所选条件与成品复验一致，请先核对本次记录，切勿重复建板")
    check(d["accepted"], "成品复验未通过，未创建编辑副本")
    progress("保存验收记录，单独准备可编辑副本")
    editable(board)
    # 只使用已验收、已重开的成品。editable 从交接起可能已被修改。
    from .pathways import EXAMPLES, side_reports
    progress("复用成品重开读数，生成量测和引脚报告")
    title = "生成时重开的验收板 · 编辑副本变更后请重新只读检查"
    pages, failures = side_reports(out, "inspect", title,
        lambda: (load(plain(board / "re-sch.json")), load(plain(board / "re-pcb.json"))),
        focus=EXAMPLES["led"][2:], pins=True)
    followup = "量测和引脚报告来自生成时重开的验收板。编辑后请重新只读检查。"
    if failures:
        missing = "、".join(label for k, label in (("paths","量测"),("pins","引脚")) if not pages[k])
        followup = f"{missing}报告未生成，成品仍可编辑。请对编辑副本做只读检查，无需重新建板。"
    chosen = next(c for c in spec["candidates"] if c["eligible"])
    return result("已生成可编辑的 LED 指示板",
                  "点“在 EDA 中编辑”打开独立副本。" + followup,
                  [["R1", "%g kΩ" % (chosen["ohm"]/1000)], ["连通网络", "%d / 3" % d["connected"]],
                   ["DRC 明细", str(d["drc"])]],
                  ["实测 %d 个器件、%d 个焊盘和 %d 层铜。" % (d["parts"], d["pads"], d["layers"]),
                   "电流保守上界 %g mA。电源、二极管极性、排针钻孔仍需人工核对。" % chosen["i_upper_ma"],
                   "全离线默认工程位置中的 PM- 开头目录为独立空白底稿，请从本次结果打开成品。"]
                  + (["已逐段核对重开走线，总长 %.6f mm、%d 个折点。" %
                      (d["length_mm"], routed["proposed"]["bends"])] + routed["notes"] if routing else []),
                  title="两层指示灯板 · 生成并重开", scope="本次 EDA 实机运行", agent=None, design=True,
                  report_errors=failures, routing=bool(routing), **pages)
