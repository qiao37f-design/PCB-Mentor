"""从实测铜区和重开线段绘制局部投影。缺失的证据不画成实心铜区。"""
from html import escape


def draw(title, record, proof):
    v=record["reference"]
    head=f'<section><h2>{title} · {escape(v["status"])}</h2>'
    if not v.get("order"):
        return head+f'<p>{escape(v["reason"])}。未计算跨隙长度。</p></section>'
    # 全图采用 mil，翻转 Y 轴以匹配 SVG 的方向。各组使用同一观察窗。
    g=['<svg role="img" aria-label="SCL 投影" viewBox="920 420 800 315">']
    for x,y,r,t in proof["boxes_mil"]:
        g.append(f'<rect x="{x}" y="{-t}" width="{r-x}" height="{t-y}" fill="#b0e4d0"/>')
    for group,color,width in (("inspected_mil","#154c77",5),("interface_mil","#5f6980",4),
                             ("gaps_mil","#bc341b",10),("interface_uncovered_mil","#ab5d00",9)):
        for (x,y),(r,t) in v[group]:
            g.append(f'<line x1="{x}" y1="{-y}" x2="{r}" y2="{-t}" stroke="{color}" stroke-width="{width}"/>')
    for label,(x,y) in (("U1.10",v["inspected_mil"][0][0]),("R1.2",v["inspected_mil"][-1][1]),
                        ("J3.1",v["interface_mil"][-1][1])):
        g.append(f'<circle cx="{x}" cy="{-y}" r="7" fill="#12344d"/>'
                 f'<text text-anchor="middle" x="{x}" y="{-y+30}">{label}</text>')
    for (x,y),(r,t) in v["gaps_mil"]:
        g.append(f'<text x="{(x+r)/2}" y="{-y-54}" text-anchor="middle" fill="#8a2417">主干缺口</text>')
    g.append('</svg>')
    return (head+"".join(g)+f'<p>U1.10 至 R1.2 长 {v["length_mm"]:.3f} mm，'
            f'缺少参考铜的投影长 <b>{v["uncovered_mm"]:.3f} mm</b>。'
            f'物理连通 {record["connected"]}/9，原生 DRC {record["drc"]} 项。</p></section>')


def render(path,records,proofs):
    body="".join(draw(name,records[key],proofs.get(key)) for key,name in
                 (("continuous","基准板"),("gap","局部去铜板"),("unknown","移除层序证据")))
    with path.open("x",encoding="utf8") as stream:
        stream.write("""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>智绘 PCB · 参考面投影对照</title><style>
body{max-width:860px;margin:2em auto;padding:0 1em;color:#12344d;background:#f4f7fb;font:16px/1.6 system-ui}
section{background:white;padding:1em 1.4em;margin-top:1.15em;border:1px solid #d2dce7;border-radius:12px;break-inside:avoid}
h1,h2,p{margin:.4em 0}h1{font-size:1.7em}h2{font-size:1.18em}small{letter-spacing:.1em}
svg{display:block;background:#f0f3f7;margin:.6em 0;width:100%}text{font-size:17px;font-weight:600}
@media print{body{font-size:11px;margin:0}svg{max-height:230px}}
</style><main><small>智绘 PCB　/　案例 02　/　ADS1115</small>
<h1>时钟线下方有没有连续的地铜？</h1>
<p>绿色是第一内层地铜，蓝线是顶层 SCL 主干。红色标出主干缺口。灰线通往接口，橙色尾段在两版中都超出地铜范围，需另行复查。</p>
"""+body+"""<p>图按制造铜图与重开坐标绘制，仅显示局部投影。尚未验证物理叠层、实际回流电流或转换精度。</p></main></html>""")
