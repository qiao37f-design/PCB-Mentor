"""从实际选型、候选和复验结果出具报告，缺少任一证据则停止。"""
from src.eda.client import load,check


def render(root,target,probe):
    spec=load(root/"intent.json")
    req=spec["requirements"]
    result=load(root/"result.json")
    measurement=load(root/"review.json")
    paths=load(root/"options.json")
    holes=load(root/"holes-verified.json")
    silk=load(root/"silk.json")
    source=load(root/"source-hashes.json")
    check(result["accepted"] and measurement["ok"] and silk["ok"] and probe["ok"] and
          source["before"]==source["after"]==source["backup"],"缺少完成证据，不生成通过结论")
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
    rows+=["",spec["strategy"]+"两种电阻的标称功率均为 100 mW、阻值容差 ±1%。实际功率需另核温升和降额。"
           f"[KT-0603R]({spec['references'][0]}) 的 1.8 至 2.4 V 正向压降对应 20 mA 测试点，"
           f"没有直接套用于本电流范围。[J1 物料]({spec['references'][1]})采用双针直插。",
           "","## 网络和改版证据","","| 网络 | 预期引脚 | 实际铜连通分组 |","|---|---|---|"]
    for net,labels in spec["nets"].items():
        nodes=measurement["physical"]["nets"][net]["groups"]
        rows.append(f"| {net} | {', '.join(labels)} | {' / '.join(', '.join(g) for g in nodes)} |")
    options="、".join(f"{v['predicted_mm']:.6f}" for v in paths)
    rows+=["",f"三组候选中心线估算分别为 {options} mm。按估算最短的合格候选布线，再读取真实焊盘坐标。"
           f"重开测得 {result['tracks']} 段，{result['length_mm']:.6f} mm，{result['vias']} 个过孔。"
           "预测值只用于候选排序，0.1 mil 分辨率下的焊盘取整会使估值有差别。","",
           f"飞针测试表的 {probe['rows']} 行还原为 {probe['pins']} 个独立引脚，"
           f"其中 {probe['identical_through_repeats']} 行为一致的同孔重复记录。"
           f"{len(holes)} 个通孔的封装孔径、飞针和钻表一致。"
           f"实际核对了 {silk['contours']} 个正片文字轮廓，未发现与顶面焊盘包围框相交。","",
           f"{len(source['before'])} 个未布线来源文件及备份内容摘要相同。"
           "原理图、PADS、焊盘归属、铜连通及原生结果见 [review.json](review.json)。"
           "这是自建教学样板，未包括热仿真、反接保护、实物测试或批量生产验收。",""]
    with target.open("x",encoding="utf8") as f:
        f.write("\n".join(rows))
