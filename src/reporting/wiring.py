"""既有工程补线的本机对照页。图形仅采纳求解器已核对的几何，文本一律转义。"""
from html import escape
from math import dist, fsum

from src.eda.client import check
from src.geometry.contact import shapes, rectangle
from src.pcb.actions import rules, MIL
from src.pcb.indicator_search import minimum_gap


def _chart(board, plan, focus):
    x,y,u,v=rectangle(board["frames"][0]["source"])
    ops=plan["ops"]
    xx,yy=zip(*(op[key] for op in ops for key in ("start","end")))
    margin=max(4*ops[0]["width"],.25*max(max(xx)-min(xx),max(yy)-min(yy)))
    crop=(max(x,min(xx)-margin),max(y,min(yy)-margin),min(u,max(xx)+margin),min(v,max(yy)+margin))
    a,b,c,d=crop if focus else (x,y,u,v)
    r=max(c-a,d-b)*.045
    label="补线细节" if focus else "全板与原有走线"
    svg=[f'<svg viewBox="{a-r} {-d-r} {c-a+2*r} {d-b+2*r}" role="img" aria-label="{label}">',
         f'<rect x="{x}" y="{-v}" width="{u-x}" height="{v-y}" fill="#123943" stroke="#69a7b4" stroke-width="{r*.08}"/>']
    for x1,y1,x2,y2 in plan["obstacles"]:
        svg.append(f'<rect x="{x1}" y="{-y2}" width="{x2-x1}" height="{y2-y1}" fill="#ae3c4c" '
                   f'stroke="#ffac9b" stroke-dasharray="{r*.26} {r*.15}" stroke-width="{r*.09}"/>')
    for line in board["lines"]:
        x1,y1=line["start"]
        x2,y2=line["end"]
        color="#95c8ff" if line["net"] in plan["nets"] else "#668791"
        svg.append(f'<line x1="{x1}" y1="{-y1}" x2="{x2}" y2="{-y2}" stroke="{color}" '
                   f'stroke-width="{line["width"]}" stroke-linecap="round"><title>{escape(line["net"])}</title></line>')
    items, unknown=shapes(board)
    check(not unknown,"无法绘制未识别铜图形")
    for pad in items:
        if not pad.pin:
            continue
        i,j,k,l=pad.box
        radius=0 if pad.rect else pad.radius
        svg.append(f'<rect x="{i}" y="{-l}" width="{k-i}" height="{l-j}" rx="{radius}" fill="#f8c674">'
                   f'<title>{escape(pad.pin)} · {escape(pad.net)}</title></rect>')
    svg.append('<g class="addition" stroke="#47f7b6" stroke-linecap="round">')
    for op in ops:
        x1,y1=op["start"]
        x2,y2=op["end"]
        svg.append(f'<line x1="{x1}" y1="{-y1}" x2="{x2}" y2="{-y2}" stroke-width="{op["width"]}">'
                   f'<title>新增 {escape(op["net"])}</title></line>')
    svg.append('</g>')
    if not focus:
        i,j,k,l=crop
        svg.append(f'<rect x="{i}" y="{-l}" width="{k-i}" height="{l-j}" fill="none" stroke="#f3ffff" '
                   f'stroke-dasharray="{r*.32} {r*.17}" stroke-width="{r*.065}"/>')
    return "".join(svg)+"</svg>"


STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f0f5f7;color:#123449;font:15px/1.6 "Segoe UI","Microsoft YaHei",sans-serif;
font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
header{background:#102b40;color:white;padding:13px 0}main,header div{max-width:1090px;width:94%;margin:auto}
main{padding:20px 0}h1{font-size:clamp(23px,3vw,30px);line-height:1.4;margin:0}h2{margin:0;font-size:18px}
p{margin:5px 0 12px}.cols{display:grid;grid-template-columns:2fr 3fr;gap:14px}
article,section{background:white;border:1px solid #cfdee5;padding:14px 18px;border-radius:14px;min-width:0}
article{background:#0c2535;color:#fff;border:0}svg{display:block;width:100%;height:clamp(225px,32vw,360px)}
label{font-weight:600;cursor:pointer}input{accent-color:#047669;width:17px;height:17px;vertical-align:middle}
#old:checked~.cols .addition{display:none}.key{color:#c5deec;font-size:14px}
section{margin-top:14px}table{width:100%;border-collapse:collapse}th,td{padding:7px 0;text-align:left;border-bottom:1px solid #dce6eb}
strong,a{color:#006960}nav,.metrics{display:flex;gap:8px 20px;align-items:center;flex-wrap:wrap;margin:12px 0}
.metrics span{display:block;padding:6px 12px;background:#dfedee;border-radius:7px}
a{font-weight:600;text-underline-offset:3px}summary{cursor:pointer;font-weight:600}
footer{margin:14px 0;font-size:13px;color:#526674}.scroll{overflow:auto}
@media(max-width:670px){.cols{grid-template-columns:1fr}article,section{padding:12px}.metrics{gap:5px}table{font-size:13px}}
@page{size:A4;margin:12mm}
@media print{body{font-size:10pt;line-height:1.35;background:white}main,header div{width:100%}
*{print-color-adjust:exact}main{padding:8px 0}.cols{grid-template-columns:2fr 3fr}section,article{break-inside:avoid;padding:10px}
nav,input,label{display:none}svg{height:218px}th,td{padding:3px}#old:checked~.cols .addition{display:inline}}
"""


def render(path, stage, before, plan, proof, pages, compared):
    done=stage in ("applied","archive")
    check(stage in ("example","plan","applied","archive"),"未知报告来源")
    s,ops=plan["summary"],plan["ops"]
    check(len(ops)==s["tracks"] and ops and (not done or
          (proof["verified"] is True and proof["accepted"] is True and proof["summary"]==s
           and proof["connected"]==proof["total"] and proof["drc"]==0)), "缺少成品核对证据")
    rule=rules(before)
    old=len(before["lines"])
    label={"example":"离线练习 · 未连接编辑器","plan":"工程副本 · 只读预览","applied":"验收副本 · 已保存重开",
           "archive":"历史教学板 · 保存重开记录"}[stage]
    summary=(f'{proof["connected"]} / {proof["total"]} 个网络连通，原线与器件未变。'
             if done else "只做几何和铜连接预检。新路线未写入工程，尚未运行原生检查。")
    count=str(len(before["drc"]["issues"]))+(" → 0" if done else "（改前）")
    names="、".join(escape(n) for n in plan["nets"])
    q=f'{s["added_mm"]:.6f} mm'
    title="已补齐未连网络" if done else "先核对新增走线"
    legend="绿色为新增线段，浅蓝为目标网原线，金色为焊盘。"
    gap=minimum_gap(ops,plan["obstacles"])
    extra=""
    if gap is not None:
        legend+="红色为本次禁行区。"
        boxes="、".join(escape(str(v)) for v in plan["obstacles"])
        extra=(f'<p>本轮禁行矩形 {boxes} mil。新增铜边距矩形最近 {gap:.5f} mil。'
               '矩形仅作用于本次规划，不写进工程。</p>')
    if plan.get("drill_notes"):
        extra += '<p><strong>请复核通孔尺寸。</strong> ' + "".join(escape(v) for v in plan["drill_notes"]) + '</p>'
    if stage=="archive" and plan.get("history"):
        extra+='<p>'+escape(plan["history"])+'</p>'
    links=[]
    if pages.get("paths"):
        links.append('<a href="inspect/paths.html">量测走线</a>')
    if pages.get("pins"):
        links.append('<a href="inspect/pinmap.html">核对引脚</a>')
    if done and compared:
        links.append('<a href="comparison/report.html">查看版本差异</a>')
    why=("常规候选仅在相近长度内排序，交错障碍下也可辅助决定同代价节点的检查顺序。评分不改变布线规则。"
         if s["ranked"] else "未使用学习评分。第一条可走时不需要辅助排序。")
    if (trial:=s.get("channel")):
        if trial["fallback"]:
            why=(f'通道试探独立检查 {trial["checks"]} 次，未能完成整板。已丢弃试探走线并按原规则重新搜索。')
        elif trial["chosen"]:
            why=(f'采用 {trial["chosen"]} 处学习建议。整理时另外核对 {trial["cleanup_checks"]} 个局部替换，'
                 f'比整理前少 {trial["removed_bends"]} 个折点，缩短 {trial["saved_mm"]:.6f} mm。')
        else:
            why="首选路线通过，无需学习建议。"
    if s.get("maze_nodes"):
        extra += (f'<p>常规路线受阻，转入 A* 绕行。共展开 {s["maze_nodes"]} 个节点，'
                  f'检查 {s["maze_edges"]} 条边，其中剩余走向评分 {s.get("maze_ranked",0)} 次。</p>')
    rows=[]
    for net in plan["nets"]:
        items=[op for op in ops if op["net"]==net]
        length=fsum(dist(op["start"],op["end"]) for op in items)*MIL
        rows.append(f'<tr><th>{escape(net)}</th><td>{len(items)}</td><td>{length:.6f}</td><td>{rule["width"]:g}</td></tr>')
    details="".join(f'<li>{escape(op["net"])}　{escape(str(op["start"]))} → {escape(str(op["end"]))}</li>' for op in ops)
    body=f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>智绘 PCB · 自动补线</title><style>{STYLE}</style></head>
<body><header><div>智绘 PCB　 /　 自动布线　 ·　 {label}</div></header>
<main><h1>{title}</h1><p>目标网络 <strong>{names}</strong>。{summary}</p>
<div class="metrics"><span>保留 {old} 段原线</span><span>新增 {len(ops)} 段</span><span>增加 <strong>{q}</strong></span><span>原生违规 {count}</span></div>
<input type="checkbox" id="old"> <label for="old">只看原板</label>　{legend}
<div class="cols"><article><h2>全板</h2><div class="key">白色虚框表示补线区域</div>{_chart(before,plan,False)}</article>
<article><h2>补线区域</h2><div class="key">顶层铜线 · 焊盘按外形示意</div>{_chart(before,plan,True)}</article></div>
<section><h2>增加了哪些线</h2><table><thead><tr><th>网络</th><th>段数</th><th>长度 mm</th><th>线宽 mil</th></tr></thead>
<tbody>{"".join(rows)}</tbody></table><nav>{"".join(links)}</nav>
<details><summary>逐段核对坐标（mil）</summary><ol>{details}</ol></details></section>
<section><h2>{escape(s["method"])}</h2>
<p>精确检查 {s["expanded"]} 次，上限 {s["budget"]} 次。本机学习模型评分 {s["ranked"]} 次。{why}</p>
<p>采用工程规则 {escape(str(rule["source"]))}。默认线宽 {rule["width"]:g} mil，线间净距至少 {rule["clearance"]:.5f} mil。每种焊盘另查对应间距。</p>{extra}</section>
<footer>板图只示意受支持的顶层线路和焊盘。{'仅展示已存读数，未在本页操作 EDA。' if stage=='archive' else '量测来自此次成品，编辑后须重新检查。' if done else '量测和引脚页为补线前的记录。'} 不包含信号、电源、热或实物验证。</footer>
</main></body></html>"""
    with path.open("x",encoding="utf8",newline="\n") as stream:
        stream.write(body)
