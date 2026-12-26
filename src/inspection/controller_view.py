"""以重开后的实际坐标生成可缩放视图，避免把两组比较画在不同尺度上。"""
from html import escape
from src.eda.client import check


def wires(path,color):
    items=[]
    for seg in path["segments"]:
        (x,y),(a,b)=seg["start"],seg["end"]
        items.append(f'<line x1="{x}" y1="{-y}" x2="{a}" y2="{-b}" stroke="{color}" '
                     f'stroke-width="{seg["width_mil"]}" stroke-linecap="round"/>')
    return "".join(items)


def pair(title,data):
    elements=[]
    for key,color in (("ground","#24688b"),("supply","#ce5324")):
        path=data[key]
        elements.append(wires(path,color))
        for idx,(x,y) in enumerate([path["segments"][0]["start"],path["segments"][-1]["end"]]):
            side=1 if key=="supply" else -1
            anchor="start" if side==1 else "end"
            elements.append(f'<circle cx="{x}" cy="{-y}" r="7" fill="{color}"/>'
                            f'<text x="{x+side*14}" y="{-y+5}" text-anchor="{anchor}">{escape(path["pins"][idx])}</text>')
    return (f'<section><h2>{title}</h2><strong>{data["total_mm"]:.3f} mm</strong>'
            f'<svg viewBox="1000 884 315 406" role="img" aria-label="{title}供电和地线">'
            +''.join(elements)+'</svg>'
            f'<div>供电线 {data["supply"]["length_mm"]:.3f} mm<br>地线 {data["ground"]["length_mm"]:.3f} mm</div></section>')


def clock_view(clock):
    x,y,r,t=clock["box_mil"]
    lines=[]
    labels={}
    for path in clock["paths"]:
        lines.append(wires(path,"#116955" if path["net"]=="HSE_IN" else "#3567a6"))
        labels[path["pins"][0]]=path["segments"][0]["start"]
        labels[path["pins"][1]]=path["segments"][-1]["end"]
    for row in clock["foreign"]:
        lines.append(wires(dict(segments=[row]),"#c97435"))
    for label,(a,b) in labels.items():
        up=label in ("U1.5","X1.1","C8.1")
        # U1 的两只晶振脚间距较小，向右侧留白引出，避免标签压在电源线上。
        offset=32 if label in ("U1.5","U1.6") else 0
        y_label=-b+((-3 if up else 10) if offset else (-14 if up else 24))
        lines.append(f'<circle cx="{a}" cy="{-b}" r="4" fill="#12344d"/>'
                     f'<text x="{a+offset}" y="{y_label}" text-anchor="middle">{escape(label)}</text>')
    nets="、".join(sorted({escape(row["net"]) for row in clock["foreign"]})) or "无"
    return (f'<svg viewBox="{x-54} {-t-45} {r-x+108} {t-y+90}" role="img" aria-label="时钟与相邻异网线段">'
            f'<rect fill="#e2f1eb" x="{x}" y="{-t}" width="{r-x}" height="{t-y}"/>'
            +''.join(lines)+f'</svg><p>蓝绿线为两条时钟网络。浅绿窗口与相邻橙线按实际坐标绘制。'
            f'需复核 {nets}，共 {len(clock["foreign"])} 段。包括仅擦过边界的线段。'
            '此图不反映实际耦合量，不能据此判断起振或频偏。</p>')


def render(path,summary):
    d=summary["decision"]
    check(summary["accepted"],"不能为未通过的改动生成验收图")
    before,after=d["before"],d["after"]
    percent=d["reduction_mm"]/before["total_mm"]*100
    rows="".join(f'<tr><th>{escape(k)}</th><td>{escape(v["supply"]["pins"][1])}</td>'
                 f'<td>{escape(v["ground"]["pins"][1])}</td><td>{v["total_mm"]:.3f}</td>'
                 f'<td>{(after if k==d["target"] else v)["total_mm"]:.3f}</td></tr>'
                 for k,v in summary["pairs"].items())
    with path.open("x",encoding="utf8") as f:
        f.write("""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>智绘 PCB · STM32 去耦改版</title><style>
*{box-sizing:border-box}body{margin:0;background:#f5f7fa;color:#16384c;font:16px/1.6 system-ui;font-variant-numeric:tabular-nums}
main{max-width:880px;margin:auto;padding:24px 16px 44px}h1{font-size:clamp(1.55rem,4vw,2.2rem);margin:12px 0}h2{font-size:1.13em;margin:0}
small{letter-spacing:.12em;color:#21604f}b,strong{color:#096b57}strong{display:block;font-size:1.6em}
section,article{background:white;border:1px solid #d6e0e7;padding:18px 20px;border-radius:12px;break-inside:avoid}
section{text-align:center}.pair{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:1.4em 0}
svg{display:block;margin:1em auto;width:100%;height:auto;max-height:340px;overflow:hidden}text{font:15px system-ui;fill:#193847}
article{margin-top:1em}table{border-collapse:collapse;margin-top:12px;width:100%;font-size:.93em}
td,th{text-align:right;padding:.5em .18em;border-bottom:1px solid #e3e9ee}th:first-child{text-align:left}
summary{cursor:pointer;color:#12634d;font-weight:bold}details{margin-top:1.2em}
@media(max-width:530px){section{padding:10px 3px}strong{font-size:1.24em}body{font-size:14px}}
@media print{body{background:white;font-size:12px}main{padding:0}svg{max-height:215px}}
</style><main><small>智绘 PCB　/　案例 01　/　STM32F103C8T6</small>""")
        f.write(f'<h1>移动 {d["target"]}，两条引线合计缩短 {d["reduction_mm"]:.3f} mm</h1>'
                f'<p>相对基准缩短 <b>{percent:.1f}%</b>。只调整目标电容和两段末端线，主控与两组接口保持锁定。'
                '两图比例相同。橙色为电源，蓝色为地，点为焊盘中心。</p>'
                f'<div class="pair">{pair("改版前",before)}{pair("重开后",after)}</div>'
                '<article><h2>三组数字去耦 · 顶层实际引线合计，单位 mm</h2>'
                f'<table><thead><tr><th>位号</th><th>电源脚</th><th>地脚</th><th>改前</th><th>重开</th></tr></thead><tbody>{rows}</tbody></table>'
                '<p>分别追踪同层导线中心线。此长度用于比较局部布线，不含并联地铜、器件内部和封装引线，无法直接换算成电感或电源噪声。</p>'
                f'<p>物理连通 {summary["connected"][0]} → {summary["connected"][1]} 个网络，DRC 明细 '
                f'{summary["drc"][0]} → {summary["drc"][1]}，目标锁定拒绝 {summary["locked_trials"]} 项。</p></article>'
                '<article><h2>晶体周围仍需复核</h2>'+clock_view(summary["clock"])+
                '<details><summary>复查方法</summary>核对 HSE_IN、HSE_OUT 与 X1、C8、C9，检查返回路径与负载。'
                '实板需测启动裕量、驱动功率和频偏。所有路径端点和邻线坐标见同目录 comparison.json。</details></article></main></html>')
