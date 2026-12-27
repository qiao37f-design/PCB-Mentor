"""桌面案例调用与命令行相同的检查。明确分开内存推演、保存重开实测及本次 EDA 操作。"""
from decimal import Decimal
from math import dist
from src.agent.tasks import QUESTIONS
from src.eda.client import Refusal, check, load, save
from src.eda.flow import HOME
from src.inspection import benchmark, case01, case02, case04, case05
from src.optimization.decoupling import propose
from src.schematic.indicator import design
from .boards import sample, preview
from . import models

TITLES = {
    "mcu": "主控去耦 · STM32", "adc": "采集板参考地 · ADS1115",
    "fault": "断线与回退 · F3", "led": "红色指示灯 · 两层板",
    "stack": "六层与八层 · SCL 参考地"
}


def result(heading, note, metrics, steps, *, verdict="ok", **more):
    return dict(heading=heading, note=note, metrics=metrics, steps=steps, verdict=verdict, **more)


def controller(a, out):
    cap = a.get("cap", 220)
    locked = a.get("locked", False)
    check(type(cap) is int and 0 < cap <= 220 and type(locked) is bool, "位移需为 1 到 220 mil 的整数")
    agent = models.propose("M02" if locked else "M01", a)
    src = sample("locked" if locked else "base")
    report, _ = case01.assess(src)
    try:
        plan = propose(src["board"], src["spec"], src["bodies"], src["contours"], cap)
    except Refusal as exc:
        if not locked or str(exc) != "锁定件禁止移动 C1":
            raise
        return result("已拦截对 C1 的移动", "保留 C1 的位置和两端走线。请切回未锁定样板再试。",
                      [["锁定对象", "C1"], ["移动", "0 mil"], ["改线", "0 段"]],
                      ["锁定副本已通过独立的连接和来源检查。", "模型提案要求拒绝，几何工具再次检查锁定位。",
                       "没有解除任何锁定，也没有写入工程。"], agent=agent, verdict="stop", board="locked")
    check(not locked and plan["chosen"] and plan["target"] == agent["proposal"]["target"],
          "没有满足授权及间距条件的候选")
    choice = plan["chosen"]
    old = plan["baseline"]["pairs"]["C1"]
    drawing, new = preview(src, plan)
    save(out / "plan.json", plan)
    shot = {220: "modified", 165: "short"}.get(cap)
    if shot:
        evidence = case01.evaluate(src, sample(shot), sample("locked"), limit=cap)
        check(evidence["accepted"] and evidence["decision"]["reduction_mm"] == choice["reduction_mm"],
              "运动推演与保存重开读数不符")
        save(out / "comparison.json", evidence)
        proof = "实机重开读数复核通过，连接 %d/%d 网，DRC 明细 %d。" % (
            evidence["connected"][1], len(src["spec"]["nets"]), evidence["drc"][1])
    else:
        proof = "仅做内存推演。此位移没有实机重开记录，不能据此声称通过 EDA 复验。"
    ranking = "、".join("%s %.3f" % (k, plan["baseline"]["pairs"][k]["total_mm"]) for k in plan["order"])
    gain = choice["reduction_mm"]
    return result(f"C1 两端合计缩短 {gain:.3f} mm",
                  f"向主控移动 {choice['dy_mil']} mil，只缩短 VDD33 和 GND 的两个末段。晶体区域保持不变。",
                  [["原始长度", "%.3f mm" % old["total_mm"]], ["候选长度", "%.3f mm" % new["total_mm"]],
                   ["缩短比例", "%.1f%%" % (100 * gain / old["total_mm"])]],
                  ["三组引线按合计长度排序（mm） " + ranking + "。",
                   "公开题允许最多 220 mil，本次本地上限为 %d mil。供电和地线分别减少 %.3f、%.3f mm。" %
                   (cap, old["supply"]["length_mm"] - new["supply"]["length_mm"],
                    old["ground"]["length_mm"] - new["ground"]["length_mm"]),
                   proof, "测量的是走线几何长度，去耦效果仍需电气与实物验证。"],
                  agent=agent, board=shot or "preview", drawing=None if shot else drawing,
                  cap=cap, reduction=gain, measured=bool(shot), baseline_drc=report["drc_details"])


def plane(a, out):
    state = a.get("variant", "gap")
    check(state in ("continuous", "gap", "unknown"), "请选择四层板对照条件")
    agent = models.propose("M03", a)
    summary = case02.run(out)
    ref = load(out / "comparison.json")["records"][state]["reference"]
    tail = sum(dist(*seg) for seg in summary["interface_mil"]) * 0.0254
    uncertain = state == "unknown"
    status = ref["status"]
    gap = "待确认" if uncertain else "%.3f mm" % ref["uncovered_mm"]
    return result("SCL 参考地" + ("待确认" if uncertain else " · " + status),
                  {"gap": "主干跨过缺铜区。优先恢复主干下方的参考地，再单查接口。",
                   "continuous": "主干有连续参考地。接口尾段仍有未覆盖区，不能推论整条总线合格。",
                   "unknown": "缺少对应铜图，保留待确认状态。不能用 DRC 为零替代参考面检查。"}[state],
                  [["铜层", "4 层"], ["主干缺口", gap], ["接口尾段缺口", "待确认" if uncertain else "%.3f mm" % tail]],
                  ["只检查 U1.10 至 R1.2 的 SCL 中心线投影。", "对照样板 DRC 均为 0，依据重开读数和铜图复算。",
                   "当前选择不提供铜图。" if uncertain else "还需复核电流回路、压合参数和接口过渡。"],
                  verdict={"continuous": "ok", "gap": "warn", "unknown": "info"}[state],
                  agent=agent, board=state, gaps=ref.get("gaps_mil", []), tail=ref.get("interface_uncovered_mil", []))


def faults(a, out):
    state = a.get("variant", "repair")
    check(state in ("repair", "rejected"), "请选择完整补线或部分补线")
    agent = models.propose("M04", a)
    review = benchmark.replay(out)
    r, done = review["repair"], state == "repair"
    after = r["drc"][1] if done else r["partial_drc"]
    return result("完整补线通过复验" if done else "部分补线被拒绝",
                  ("两段走线均已恢复，合计增加 %.3f mm。未发现新增问题。" % r["change_mm"] if done else
                   "只修一半仍有断点。候选仅供查看，保留原始故障板供回退。"),
                  [["原始 DRC", str(r["drc"][0])], ["候选 DRC", str(after)],
                   ["新增问题", str(r["new"] if done else r["partial_new"])]],
                  ["按已登记缺陷编号复核，不能只看走线长短。",
                   "故障集检出 %d/%d，漏报 %d，六组负对照误报 %d。" %
                   (review["hits"], review["total"], review["missed"], review["false_positive"]),
                   "本次复算修复前后的实机快照，未改动原始工程。"],
                  agent=agent, verdict="ok" if done else "stop", board=state)


def led_input(a):
    text = a.get("text", QUESTIONS["M05"])
    check(isinstance(text, str) and 0 < len(text) <= 320, "请提供明确的低压指示灯需求")
    data = dict(load(HOME / "examples/indicator.json"), request=text)
    return data, design(data)


def led(a, out):
    data, spec = led_input(a)
    agent = models.propose("M05", a) if data["request"] == QUESTIONS["M05"] else None
    if not agent:
        check(a.get("mode", "recorded") == "recorded", "修改后的要求仅可在本地计算")
    chosen = next(c for c in spec["candidates"] if c["eligible"])
    current = spec["requirements"]["limit_ma"]
    stamp = "2mA" if chosen["ohm"] == 2000 else "4mA"
    record = case04.replay(out)[stamp]
    check(record["resistor"] == chosen["supplier"] and record["upper_ma"] == chosen["i_upper_ma"],
          "样板元件与本次计算不一致")
    save(out / "request.json", data)
    return result("R1 选用 %g kΩ" % (chosen["ohm"] / 1000),
                  "按电源上偏差和电阻下偏差计算，取 LED 压降下界为零。上界不代表实际亮度或工作电流。",
                  [["设定上限", f"{Decimal(str(current)).normalize():f} mA"], ["保守上界", "%g mA" % chosen["i_upper_ma"]],
                   ["R1 功耗上界", "%.2f mW" % chosen["p_upper_mw"]]],
                  ["J1.1 经 R1 至 LED 阳极，阴极接 J1.2。R1 的物料编号为 " + chosen["supplier"] + "。",
                   "相同选型的 %d mA 样板实测连接 %d/3 网，DRC 明细 %d。此步未创建新工程。" %
                   (record["limit_ma"], record["connected"], record["drc"]),
                   "仅限低压教学，通电前核对电源和封装极性。排针钻孔应以封装、飞针和钻孔表交叉复核。"],
                  board=stamp, agent=agent, ohms=chosen["ohm"], current=current)


def layers(a, out):
    state = a.get("variant", "slot")
    check(state in ("six", "eight", "slot", "patch"), "请指定已验证的多层样板")
    check(a.get("mode", "recorded") == "recorded", "多层复核只使用本地工具")
    stats = case05.run(out)
    key = {"slot": "gap", "patch": "repair"}.get(state, state)
    ref = load(out / "summary.json")["records"][key]["reference"]
    gap = ref["uncovered_mm"]
    return result("%d 层板主干%s" % (len(ref["order"]), ref["status"]),
                  "接口尾段单独计算。修复只补主干下方参考地，未改信号线、器件或过孔。" if state == "patch"
                  else "按实际启用层和导出铜图复核 SCL 投影。层数增加不能保证参考地连续。",
                  [["主干缺口", "%.3f mm" % gap], ["尾段缺口", "%.3f mm" % stats["interface_mm"]],
                   ["该步补铜", "%.4f mm²" % stats["added_mm2"] if state == "patch" else "无"]],
                  ["检查主干 U1.10 至 R1.2，下方参考层为 GND。", "对照组含六层、八层、八层开槽与补铜重开读数。",
                   "物理层厚、介质和阻抗待确认。未进行电磁仿真或实物验证。"],
                  board=state, verdict="warn" if gap else "ok", gaps=ref["gaps_mil"],
                  tail=ref["interface_uncovered_mil"], agent=None)


HANDLERS = dict(mcu=controller, adc=plane, fault=faults, led=led, stack=layers)


def run(a, out):
    name = a.get("case")
    check(isinstance(name, str) and name in HANDLERS, "未知教学案例")
    data = HANDLERS[name](a, out)
    data["title"] = TITLES[name]
    # 在第一屏就说明证据范围，特别是没有重开记录的自定义位移。
    if name == "mcu" and data.get("measured") is False:
        data["scope"] = "仅几何推演 · 无实机重开记录"
    elif name == "led":
        data["scope"] = "电阻核算 · 尚未新建工程"
    elif name == "adc" and data["board"] == "unknown":
        data["scope"] = "缺少铜图 · 暂无覆盖结论"
    else:
        data["scope"] = "实机记录复算 · 本次未改板"
    return data
