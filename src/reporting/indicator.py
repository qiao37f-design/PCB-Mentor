"""从实际选型、候选和复验结果出具报告，缺少任一证据则停止。"""
from src.eda.client import load,check
from src.schematic.indicator import checked_intent, selection_note


def route_note(root, result, paths, spec):
    estimates = "、".join(f"{v['predicted_mm']:.6f}" for v in paths)
    initial = (f"{len(paths)} 组布局按固定走法估算中心线长，分别为 {estimates} mm。"
               "先用估值选择合格布局，再按实测焊盘规划走线。")
    observed = (f"重开测得 {result['tracks']} 段，{result['length_mm']:.6f} mm，"
                f"{result['vias']} 个过孔。")
    if "routing" not in result:
        check(not (root/"route-plan.json").exists() and not (root/"route-proposal.json").exists(),
              "缺少自主布线复核记录")
        return initial + observed + "布局估值受焊盘坐标取整影响。"

    from src.pcb.indicator_search import confirm, minimum_gap, options, propose, summarize
    from src.pcb.indicator import route
    from src.pcb.actions import pins, rules, xy
    r = result["routing"]
    placed, after = load(root/"placed.json"), load(root/"re-pcb.json")
    plan = load(root/"route-proposal.json")
    boxes = options("learned", r["obstacles"])
    profile = rules(placed)
    baseline = route(spec, {k: xy(v) for k,v in pins(placed).items()}, profile["width"])
    check(propose(placed, spec, boxes) == plan and r == load(root/"route-plan.json") ==
          summarize(placed, spec["requirements"]["limit_ma"], baseline, plan, boxes, reopened=True)
          and (root/"route-plan.html").is_file() and len(plan["ops"]) == result["tracks"]
          and confirm(placed, after, spec, plan, boxes) == result["length_mm"],
          "重开读数、走线报告或提案不符")
    note = (f"同一组实测焊盘按固定走法为 {r['original']['length_mm']:.6f} mm。"
            f"{observed}相对固定走法变化 {r['delta_mm']:+.6f} mm。")
    if boxes:
        blocked = "、".join(r["original"]["conflicts"])
        if blocked:
            note += f"固定走法中的 {blocked} 不满足本次附加禁行区。"
        gap = minimum_gap(after["lines"], boxes)
        note += (f"新走线铜边离禁行区最近 {gap:.6f} mil，要求至少 {profile['clearance']:.6f} mil。"
                 "禁行区仅在本次规划时生效，未写为工程规则。")
    return initial + "\n\n" + note + "详见[两种走线与排序依据](route-plan.html)。"


def hole_note(holes):
    check(len(holes) == 2 and {h["pin"] for h in holes} == {"J1.1", "J1.2"}
          and all(h["file_match"] is True for h in holes), "钻表或飞针证据不完整")
    differences = []
    for h in holes:
        if h["consistent"] is not True:
            differences.append(f"{h['pin']} 接口原值 {h['api_raw']}，封装 {h['library_mil']:g} mil，"
                               f"飞针 {h['probe_mil']:g} mil，钻表 {h['drill_mm']:g} mm")
    note = "两个通孔的封装孔径、飞针导出和钻表一致。"
    if differences:
        note += "\n\n**孔径接口读数需人工核对。** " + "。".join(differences) + "。不按固定倍数修正原值。"
    return note


def render(root,target,probe):
    spec=checked_intent(load(root/"intent.json"))
    req=spec["requirements"]
    result=load(root/"result.json")
    measurement=load(root/"review.json")
    paths=load(root/"options.json")
    holes=load(root/"holes-verified.json")
    silk=load(root/"silk.json")
    source=load(root/"source-hashes.json")
    hashes=load(root/"design-hashes.json")
    chosen=min((v for v in spec["candidates"] if v["eligible"]),key=lambda v:v["ohm"])
    check(result["accepted"] is True and measurement["ok"] is True
          and silk["ok"] is True and probe["ok"] is True and paths
          and result["resistor"] == chosen["supplier"] and result["length_mm"] == measurement["length_mm"]
          and result["shorts"] == len(measurement["physical"]["shorts"]) == 0
          and result["connected"] == measurement["physical"]["matched"] == 3
          and result["drc"] == measurement["drc_details"] == 0 and not result["reopen_changes"]
          and hashes["saved"] and hashes["saved"]==hashes["reopened"]
          and source["before"] and source["before"]==source["after"]==source["backup"],
          "缺少完成证据，不生成通过结论")
    rows=["# Case 04　低压红色指示板","",spec["request"],"",
          f"**编辑器重开验证通过。** 嘉立创 EDA {result['editor']}，{result['layers']} 层，"
          f"{result['parts']} 件，{result['pads']} 个焊盘，{result['connected']}/3 个预期网络全部布通。"
          f"异网接触 {result['shorts']} 处，原生设计规则检查（DRC）{result['drc']} 条明细。","",
          "![编辑器导出的板图](board.png)","","## 引脚和限流设计","",
          "输入 J1.1 经 R1 至红灯 D1.1 阳极，D1.2 阴极接 J1.2。J1 固定不动，左正右地。"
          "以全离线库符号的 A、K 和引脚编号核对电气方向，装配前还要复核实物极性。","",
          f"按 {req['v']:g} V ±{req['tolerance_percent']:g}% 与电流上限 {req['limit_ma']:g} mA 选型。"
          "将 LED 正向压降的下界取为 0 V，电流上界为最高供电电压除以最小电阻，"
          "电阻耗散上界为最高电压的平方除以最小电阻。这里的上界同时覆盖理想短路的 LED，未含供电瞬变。",
          "","| 候选 0603 电阻 | 阻值 | 最小阻值 | 电流上界 | 功耗上界 | 判定 |",
          "|---|---:|---:|---:|---:|---|"]
    for v in spec["candidates"]:
        verdict="选中" if v["supplier"]==result["resistor"] else ("备选" if v["eligible"] else "超过要求")
        rows.append(f"| [{v['name']}]({v['source']}) | {v['ohm']} Ω | {v['r_min_ohm']:g} Ω | "
                    f"{v['i_upper_ma']:g} mA | {v['p_upper_mw']:g} mW | {verdict} |")
    rows+=["",selection_note(spec["candidates"])+"两种电阻的标称功率均为 100 mW、阻值容差 ±1%。实际功率需另核温升和降额。"
           f"[KT-0603R]({spec['references'][0]}) 的 1.8 至 2.4 V 正向压降对应 20 mA 测试点，"
           f"没有直接套用于本电流范围。[J1 物料]({spec['references'][1]})采用双针直插。",
           "","## 网络和改版证据","","| 网络 | 预期引脚 | 实际铜连通分组 |","|---|---|---|"]
    for net,labels in spec["nets"].items():
        nodes=measurement["physical"]["nets"][net]["groups"]
        rows.append(f"| {net} | {', '.join(labels)} | {' / '.join(', '.join(g) for g in nodes)} |")
    rows+=["",route_note(root,result,paths,spec),"",
           f"飞针测试表的 {probe['rows']} 行还原为 {probe['pins']} 个独立引脚，"
           f"其中 {probe['identical_through_repeats']} 行为一致的同孔重复记录。"
           + hole_note(holes),"",
           f"实际核对了 {silk['contours']} 个正片文字轮廓，未发现与顶面焊盘包围框相交。","",
           f"{len(source['before'])} 个未布线来源文件及备份内容摘要相同。"
           "原理图、PADS、焊盘归属、铜连通及原生结果见 [review.json](review.json)。"
           "这是自建教学样板，未包括热仿真、反接保护、实物测试或批量生产验收。",""]
    with target.open("x",encoding="utf8") as f:
        f.write("\n".join(rows))
