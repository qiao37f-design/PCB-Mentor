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
        data, spec = led_input(req["data"])
        root = plain(req["projects"])
        check(root.is_dir(), "全离线工程位置需为已存在的目录")
    cli = DesktopClient(fresh_dir(out / ("inspect" if op == "inspect" else "logic")), exe, progress)
    progress("核对编辑器状态和独立会话")
    cli.prepare()
    if op == "inspect":
        progress("复制工程并核对源文件摘要")
        d = inspect_copy(cli, file)
        attention = bool(d["drc"] or d["sch_issues"])
        return result("已检查副本并核对原件" if not attention else "已读取副本，存在待复核项",
                      "原始目录的 %d 份文件读前、读后摘要一致。仅对副本打开图纸。" % d["source_files"],
                      [["器件", str(d["parts"])], ["网络", str(len(d["nets"]))], ["铜层", str(d["layers"])]],
                      ["原理图检查项 %d，PCB 规则检查分组 %d。" % (d["sch_issues"], len(d["drc"])),
                       "详细信息在记录目录的 inspect 文件夹内。工程数据只保存在本机。",
                       "只统计可识别对象与编辑器检查项，未验证所有电气连接、走线或可制造性。"],
                      title="我的工程 · 只读检查", scope="本次实机检测 · 原件未改动", agent=None,
                      verdict="warn" if attention else "info")
    progress("检查物料、极性和机械约束")
    generate(cli, root, data)
    progress("生成布局和布线候选，准备保存与重开")
    board = fresh_dir(out / "board")
    d = layout(DesktopClient(board, exe, progress), cli.output)
    check(d["accepted"], "成品复验未通过，未创建编辑副本")
    progress("保存验收记录，单独准备可编辑副本")
    editable(board)
    chosen = next(c for c in spec["candidates"] if c["eligible"])
    return result("已生成可编辑的 LED 指示板",
                  "点“在 EDA 中编辑”打开独立副本。原理图和 PCB 已保存重开，验收板另行保留。",
                  [["R1", "%g kΩ" % (chosen["ohm"]/1000)], ["连通网络", "%d / 3" % d["connected"]],
                   ["DRC 明细", str(d["drc"])]],
                  ["实测 %d 个器件、%d 个焊盘和 %d 层铜。" % (d["parts"], d["pads"], d["layers"]),
                   "电流保守上界 %g mA。电源、二极管极性、排针钻孔仍需人工核对。" % chosen["i_upper_ma"],
                   "全离线默认工程位置中的 PM- 开头目录为独立空白底稿，请从本次结果打开成品。"],
                  title="两层指示灯板 · 生成并重开", scope="本次 EDA 实机运行", agent=None, design=True)
