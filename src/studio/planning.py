"""桌面只把固定的几何条件交给规划器。自由坐标留在有单位校验的命令行入口。"""
from src.eda.client import check
from .cases import led_input, result


def options(data, *, preview=False):
    # 模型或网页不能借模式名传入任意线段、文件位置或布线预算。
    if not preview and data == {}:
        # 旧版工作进程可明确批准默认 M05，仍只允许旧模板。
        return {}
    check(isinstance(data, dict) and set(data) <= {"text", "routing"}
          and isinstance(data.get("text"), str), "只接受指示板需求和已登记的布线方式")
    mode = data.get("routing", "template")
    check(mode in ("template", "learned", "avoid") and (not preview or mode != "template"),
          "请明确选择规划方式")
    if mode == "template":
        return {}
    obstacles = ((278, -345, 320, -305),) if mode == "avoid" else ()
    return dict(strategy="learned", obstacles=obstacles)


def try_routes(data, out, progress):
    from src.pcb.indicator_search import preview
    selected = options(data, preview=True)
    _, spec = led_input(data)
    current = spec["requirements"]["limit_ma"]
    check(current in (2, 4), "仅 2 mA 和 4 mA 有对应的实测教学底板")
    progress("核对指示板的元件、焊盘与原路线")
    progress("比较候选并检查间距、板边、连通和禁行区")
    plan = preview(out, current, obstacles=selected["obstacles"])
    before, after = plan["original"], plan["proposed"]
    check(plan["stage"] == "preview" and plan["verified"] is False and plan["report"] == "route-plan.html",
          "预览回执不完整")
    return result(
        "已为 %g mA 教学板找到候选走线" % current,
        "本机几何预检。未打开编辑器、未运行新路线的原生 DRC。" +
        ("原路线碰到教学禁区，请在对比图中查看绕行。" if before["conflicts"] else "没有附加禁行区。"),
        [["原线长", "%.3f mm" % before["length_mm"]],
         ["候选线长", "%.3f mm" % after["length_mm"]],
         ["折点", "%d → %d" % (before["bends"], after["bends"])]],
        list(plan["notes"]) + ["本轮试布线不会更改新建工程的默认方式。需落板时在新建窗口明确选择同一条件。"],
        title="指示灯设计 · 自主试布线", scope="离线教学预览", verdict="info", agent=None,
        routing=True, route_profile=data["routing"])
