"""把同一组实际焊盘上的两种方案并排展示。只嵌入数值和经转义的文本。"""
from html import escape

from src.geometry.contact import rectangle
from src.pcb.actions import pins, rules


COLORS = {"VPLUS": "#a54518", "GND": "#155bc0", "LED_A": "#007063"}


def diagram(placed, lines, boxes, caption):
    x, y, u, v = rectangle(placed["frames"][0]["source"])
    width, height = u-x, v-y
    parts = [f'<svg role="img" aria-label="{escape(caption)}" viewBox="{x} {-v} {width} {height}">',
             f'<rect x="{x}" y="{-v}" width="{width}" height="{height}" fill="#f0f5f8"/>']
    for x1, y1, x2, y2 in boxes:
        parts.append(f'<rect x="{x1}" y="{-y2}" width="{x2-x1}" height="{y2-y1}" '
                     'fill="#fae0e3" stroke="#b91948" stroke-dasharray="6 3" stroke-width="2"/>')
    for row in lines:
        a, b = row["start"]
        c, d = row["end"]
        parts.append(f'<line x1="{a}" y1="{-b}" x2="{c}" y2="{-d}" '
                     f'stroke="{COLORS[row["net"]]}" stroke-width="{row["width"]}" stroke-linecap="round"/>')
    for name, pad in sorted(pins(placed).items()):
        a, b = pad["x"], -pad["y"]
        # 错开邻近的两枚焊盘标注，点只表示焊盘中心。
        anchor = "end" if name in ("R1.1", "D1.1", "J1.1") else "start"
        offset = -43 if name.startswith("J1") else 88
        parts.append(f'<circle cx="{a}" cy="{b}" r="16" stroke="#fff" stroke-width="3" '
                     f'fill="{COLORS[pad["net"]]}"/><text x="{a}" y="{b+offset}" '
                     f'text-anchor="{anchor}">{escape(name)}</text>')
    return "".join(parts) + "</svg>"


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f2f6f8;color:#102e44;font:15px/1.6 "Segoe UI","Microsoft YaHei UI",sans-serif;
 font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
header{background:#102b40;color:white;padding:12px 0}
main,header div{width:min(1050px,94%);margin:auto}
main{padding:18px 0 36px}
h1{font-size:clamp(22px,4vw,30px);margin:0}
h2{font-size:18px;margin:0}
p{margin:4px 0 10px}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:14px}
article,section{background:white;border:1px solid #d4e0e7;border-radius:12px;padding:14px}
section{margin-top:14px}
article:last-child{border-top:3px solid #007063}
svg{display:block;width:100%;max-height:360px;margin:8px auto}
text{font:600 26px "Segoe UI",sans-serif;fill:#102b40}
strong{color:#00645a;font-size:18px}
small{color:#425e71;font-size:14px}
.key{display:flex;gap:6px 18px;flex-wrap:wrap;margin:6px 0}
.warn{color:#942444;font-weight:600}
table{width:100%;border-collapse:collapse}
th,td{padding:6px;text-align:left;border-bottom:1px solid #d4e0e7}
ul{margin:6px 0;padding-left:1.4em}
@media(max-width:680px){.cards{grid-template-columns:1fr}article,section{padding:10px}td,th{padding:5px 2px}}
@page{size:A4;margin:11mm}
@media print{body{background:white;font-size:9pt;line-height:1.32}main,header div{width:100%}
header{padding:6px}main{padding:6px 0}h1{font-size:16pt}h2,strong{font-size:11pt}small{font-size:8.5pt}
p{margin:3px 0}ul,.key{margin:4px 0}.cards{grid-template-columns:1fr 1fr}
svg{margin:3px auto}
article,section{break-inside:avoid;padding:5px}section{margin-top:6px}th,td{padding:2px}svg{max-height:180px}*{print-color-adjust:exact}}
"""


def ranking(summary):
    names = {"shortest": "短线优先", "fixed": "固定评分", "trained": "学习评分"}
    rows = []
    for key, name in names.items():
        item = summary["strategies"][key]
        if item["length_mm"] is None:
            cells = '<td colspan="2">预算内未找到</td>'
        else:
            cells = f'<td>{item["length_mm"]:.6f}</td><td>{item["bends"]}</td>'
        rows.append(f'<tr><th scope="row">{name}</th><td>{item["examined"]}</td>{cells}</tr>')
    return f"""<section><h2>为什么选用{names[summary["selected"]]}</h2>
<p>每种排序只比较它找到的首个合规整板方案。先比总长，再比折点。平局依次优先短线、固定评分、学习评分。</p>
<table><thead><tr><th>候选排序</th><th>尝试次数</th><th>总长 mm</th><th>折点</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<small>合计尝试 {summary["examined"]} 次，三种排序的总上限为 {summary["budget"]} 次。候选有限，不能保证全局最优。</small></section>"""


def render(target, placed, baseline, ops, data):
    old, new = data["original"], data["proposed"]
    real = data["verified"]
    status = "保存重开复核" if real else "离线预演 · 未写入工程"
    labels = ("固定走线估算", "成品重开读数") if real else ("原板重开读数", "新搜索方案")
    boxes = data["obstacles"]
    warn = "、".join(old["conflicts"])
    details = "；".join("[" + ", ".join(str(x) for x in box) + "]" for box in boxes)
    legend = "".join(f'<b style="color:{color}">● {net}</b>' for net, color in COLORS.items())
    if boxes:
        legend += '<b class="warn">▧ 额外禁行区</b>'
    cards = []
    for i, (title, numbers, lines) in enumerate(zip(labels, (old, new), (baseline, ops))):
        note = "满足本次附加禁行区" if boxes else "未加禁行区"
        if not i and warn:
            note = f'<span class="warn">不满足附加禁行区的网络　{escape(warn)}</span>'
        cards.append(f'<article><h2>{title}</h2><strong>{numbers["length_mm"]:.6f} mm</strong>'
                     f'　{numbers["tracks"]} 段 · {numbers["bends"]} 个折点'
                     f'{diagram(placed,lines,boxes,title)}<small>{note}</small></article>')
    rows = "".join(f'<tr><th scope="row">{net}</th><td>{new["candidates"][net]}</td>'
                   f'<td>{new["nets"][net]["length_mm"]:.6f}</td>'
                   f'<td>{new["nets"][net]["bends"]}</td></tr>' for net in COLORS)
    notes = "".join(f"<li>{escape(s)}</li>" for s in data["notes"])
    ruleset = rules(placed)
    inputs = (f'禁行区坐标（mil，左下至右上）　{escape(details)}。'
              f'按线宽的一半另加工程线间净距 {ruleset["clearance"]:.6f} mil 检查。') if boxes else ""
    if boxes:
        from src.pcb.indicator_search import minimum_gap
        gap = minimum_gap(ops, boxes)
        inputs += (f" 以铜线边缘为准，距禁行区最近 {gap:.6f} mil，"
                   f"比本轮要求多 {gap-ruleset['clearance']:.6f} mil。")
    if warn:
        outcome = f"{escape(warn)} 原走线不满足禁行区，新走线已绕开。"
    elif boxes:
        outcome = "两种走法均满足附加禁行区。"
    else:
        outcome = "按相同板框和焊盘比较线长与折点。"
    scope = ("已核对本次成品重开记录。其它板仍需独立检查。" if real
             else "仅供选择候选路线。实际新板需要重算和原生检查。")
    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>智绘 PCB · 指示板布线对比</title><style>{STYLE}</style></head>
<body><header><div>智绘 PCB　/　两层指示板　·　{status}</div></header>
<main><h1>同一组焊盘，两种走线</h1>
<p>{outcome}电流上限 {data["current_ma"]:g} mA。图中点为焊盘中心，按板框坐标绘制。总长按所有顶层直线的中心线累计。</p>
<div class="key">{legend}</div><div class="cards">{"".join(cards)}</div>
<section><h2>搜索结果</h2>
<p>新方案减去对照的总长差为 <strong>{data["delta_mm"]:+.6f} mm</strong>。长度只用于比较，仍需满足全部布线约束。</p>
<table><thead><tr><th>网络</th><th>候选数</th><th>新长度 mm</th><th>折点</th></tr></thead><tbody>{rows}</tbody></table>
<p>本机学习排序　{escape(str(new["model"]))}　·　线宽 {ruleset["width"]:g} mil。三种排序均在本机执行。</p>
<small>{inputs}</small></section>{ranking(new)}<section><h2>如何判断</h2><ul>{notes}</ul>
<small>双层指示板，仅搜索顶层直线。{scope} 未验证实物与量产条件。</small></section></main></body></html>"""
    with target.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(page)
