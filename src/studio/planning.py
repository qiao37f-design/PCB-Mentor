"""指示板试布线和建板使用不同的授权范围。自定义矩形只有离线预览可以接受。"""
from math import inf, nextafter
import re

from src.eda.client import Refusal, check
from .cases import led_input, result


def _ticks(text):
    # 先用万分之一毫米的整数检查边界。1 mil 恰为 254 个刻度。
    check(type(text) is str and re.fullmatch(r"[0-9]{1,2}(?:\.[0-9]{1,4})?", text),
          "请按毫米填写普通正数，最多四位小数")
    whole, _, fraction = text.partition(".")
    value = int(whole) * 10000 + int(fraction.ljust(4, "0"))
    check(value > 0, "两个偏移和宽高都要大于零")
    return value


def _mil(ticks, upper):
    # 1 / 254 往往无法用浮点精确表示。只有舍入落在矩形内部时才向外挪一个浮点间隔。
    value = ticks / 254
    numerator, denominator = value.as_integer_ratio()
    error = numerator * 254 - ticks * denominator
    if upper and error < 0:
        return nextafter(value, inf)
    if not upper and error > 0:
        return nextafter(value, -inf)
    return value


def rectangle(box):
    fields = ("x", "y", "width", "height")
    check(type(box) is dict and set(box) == set(fields), "只接受左边距、上边距、宽度和高度")
    x, y, w, h = (_ticks(box[k]) for k in fields)
    check(x + w < 600 * 254 and y + h < 560 * 254,
          "矩形须在板内，左边距加宽度小于 15.24 mm，上边距加高度小于 14.224 mm")
    # 界面从左上向下量，规划器需要板坐标下的左下、右上，y 为负值。
    return (_mil(x, False), _mil(-(y+h), False), _mil(x+w, True), _mil(-y, True))


def options(data, *, preview=False):
    if not preview and data == {}:
        # 旧版工作进程可明确批准默认 M05，仍只允许旧模板。
        return {}
    check(type(data) is dict and isinstance(data.get("text"), str), "请提供指示板设计要求")
    mode = data.get("routing", "template")
    if mode == "custom":
        check(preview and set(data) == {"text", "routing", "rectangle"},
              "自定义禁行区仅供离线试布线，不能用于桌面新建工程")
        return dict(strategy="learned", obstacles=(rectangle(data["rectangle"]),))
    check(set(data) <= {"text", "routing"}, "只接受指示板需求和已登记的布线方式")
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
    # 只在确认是两份原始样板之一后规范数字表示，使复制命令能逐字节复算。
    current = int(current)
    progress("核对指示板的元件、焊盘与原路线")
    progress("比较候选并检查间距、板边、连通和禁行区")
    obstacles = selected["obstacles"]
    custom = data["routing"] == "custom"
    try:
        plan = preview(out, current, obstacles=obstacles)
    except Refusal as error:
        if custom and "未找到完整布线" in str(error):
            raise Refusal("这块禁行区下，本轮没有找到完整路线。请缩小或移动矩形，尽量避开焊盘，再比较走线。未创建工程。") from error
        raise
    before, after = plan["original"], plan["proposed"]
    check(plan["stage"] == "preview" and plan["verified"] is False and plan["report"] == "route-plan.html"
          and plan["current_ma"] == current and plan["obstacles"] == [list(box) for box in obstacles],
          "预览回执与本次条件不符")
    note = "没有附加禁行区。"
    if obstacles:
        note = ("原路线需绕开禁行区，涉及 " + "、".join(before["conflicts"]) + "。"
                if before["conflicts"] else "原路线已避开本次禁行区。")
    extra = {}
    steps = list(plan["notes"])
    if custom:
        box = data["rectangle"]
        note += "左边距 {x}、上边距 {y}、宽 {width}、高 {height} mm。".format(**box)
        steps.append("本次矩形仅用于离线比较，桌面新建工程不会采用这些自定义条件。")
        # 采用后端实际参与求解的数值，保留足够位数以便原样复算。
        command = "py -3 -B -X utf8 mentor.py indicator-plan --ma %d --obstacle " % current
        extra = dict(rectangle=box, preview_command=command + " ".join(map(str, obstacles[0])))
    else:
        steps.append("本轮试布线不会更改新建工程的默认方式。需落板时在新建窗口明确选择同一条件。")
    return result(
        "已为 %g mA 教学板找到候选走线" % current,
        "本机几何预检。未打开编辑器、未运行新路线的原生 DRC。" + note,
        [["原线长", "%.3f mm" % before["length_mm"]],
         ["候选线长", "%.3f mm" % after["length_mm"]],
         ["折点", "%d → %d" % (before["bends"], after["bends"])]],
        steps, title="指示灯设计 · 自主试布线", scope="离线教学预览", verdict="info", agent=None,
        routing=True, route_profile=data["routing"], **extra)
