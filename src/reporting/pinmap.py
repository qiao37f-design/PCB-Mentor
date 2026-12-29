"""本机工程阅读报告。输入文字只填入转义的表格正文，筛选脚本不接收程序或路径。"""
from base64 import b64encode
from hashlib import sha256
from html import escape


SCRIPT = """const box=document.querySelector('#query'),info=document.querySelector('#count');
const tables=[...document.querySelectorAll('tbody')].map(t=>[...t.rows].map(r=>[r,r.textContent.toLowerCase()]));
function refresh(){
  const q=box.value.trim().toLowerCase();
  const counts=tables.map(rows=>{
    let n=0;
    for(const [row,t] of rows){row.hidden=!t.includes(q);if(!row.hidden)n++}
    return n;
  });
  info.textContent='显示 '+counts[0]+' 组端子和 '+counts[1]+' 个网络';
}
box.oninput=refresh;
document.querySelector('#clear').onclick=()=>{box.value='';refresh();box.focus()};
document.querySelector('#print').onclick=()=>window.print();
refresh();"""

CSS = """
*{box-sizing:border-box}
body{margin:0;background:#f1f5f7;color:#15334b;font:15px/1.65 'Segoe UI','Microsoft YaHei UI',sans-serif}
main{max-width:1100px;margin:auto;padding:28px 30px 45px}
header{color:#006e61;font-weight:700;font-size:14px}
h1{margin:5px 0;font-size:29px}h2{font-size:19px;margin:24px 0 5px}
p{margin:6px 0;color:#466172}.note{background:#fff4dd;border-left:4px solid #cd8421;padding:12px 16px;margin:16px 0}
dl{margin:18px 0 0;display:grid;grid-template-columns:repeat(4,1fr);background:white;border:1px solid #cddbe4;border-radius:10px}
dl div{padding:14px 18px}dd{margin:0;font-size:24px;font-weight:650}dt{font-size:13px}
.search{position:sticky;top:0;display:flex;align-items:center;gap:10px;flex-wrap:wrap;padding-block:12px;background:#f1f5f7}
input,button{font:inherit;padding:7px 12px;color:inherit;background:white;border:1px solid #adc5cc;border-radius:7px}
button{cursor:pointer}button:hover{background:#def4ed}input{flex:1;min-width:160px}#count{font-size:13px}
table{width:100%;border-collapse:collapse;background:white;table-layout:fixed}
th,td{border-bottom:1px solid #dce5e8;padding:9px 12px;text-align:left;overflow-wrap:anywhere;white-space:pre-wrap}
th{background:#17384d;color:white;font-size:14px}
td{font-size:14px;font-variant-numeric:tabular-nums}
.numbers :is(th,td):not(:first-child){text-align:right}
td:first-child{font-weight:650}.numbers th:first-child{width:32%}
.different{background:#fff0ee;color:#982f21}.uncertain{background:#fff6e3}.empty{color:#62798a}
.same td:last-child{color:#086858}tr:hover td{box-shadow:inset 0 -2px #74baab}
ul{padding-left:20px}footer{margin-top:21px;font-size:13px;color:#4b6475}
@media(max-width:620px){main{padding:16px}h1{font-size:23px}dl{grid-template-columns:repeat(2,1fr)}
th,td{padding:6px 4px;font-size:12px}.search{position:static}}
@page{size:A4;margin:15mm}
@media print{body{background:white}main{padding:0}.search{display:none}tr[hidden]{display:table-row!important}
thead{display:table-header-group}tr,dl,.note{break-inside:avoid}h2{break-after:avoid}th{color:#123249;background:#e8eef1}}
"""


def render(data):
    rank = {"different": 0, "uncertain": 1, "same": 2, "empty": 3}
    def cells(seq):
        return "".join(f"<td>{escape(str(t))}</td>" for t in seq)
    def endpoints(row):
        state = row["state"]
        assert state in rank
        return f'<tr class="{state}">' + cells(row[k] for k in ("ref", "pin", "schematic", "pcb", "reason")) + "</tr>"
    records = sorted(data["records"], key=lambda r: rank[r["state"]])
    pin_rows = "".join(endpoints(r) for r in records)
    net_rows = "".join("<tr>" + cells([v["net"], v["pads"], v["vias"], v["segments"], f'{v["mm"]:.3f}']) +
                       "</tr>" for v in data["by_net"])
    differences, pending = len(data["mismatches"]), data["unresolved"]
    message = ("有网名差异，请按位号和编号核对两张图" if differences else
               "请先核对待确认的端子" if pending else
               "可比较端子的网名相同" if data["matched"] else "缺少可比较的端子")
    notes = "".join("<li>"+escape(note)+"</li>" for note in data["issues"])
    digest = b64encode(sha256(SCRIPT.encode("utf8")).digest()).decode("ascii")
    return f"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'sha256-{digest}';base-uri 'none';form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>引脚与焊盘对照　智绘 PCB</title><style>{CSS}</style></head><body>
<main><header>智绘 PCB　{escape(data.get("origin", "工程只读检查"))}</header>
<h1>引脚与焊盘对照</h1><p>{message}。本页对照原理图导出的网表与 PCB 器件焊盘。</p>
<dl><div><dt>网名一致</dt><dd>{data['matched']}</dd></div><div><dt>网名不同</dt><dd>{differences}</dd></div>
<div><dt>待确认</dt><dd>{pending}</dd></div><div><dt>两侧未分网</dt><dd>{data['empty']}</dd></div></dl>
<div class="note"><strong>网名一致仍要检查铜线。</strong>本次读数中，原理图检查项 {data['sch_items']} 条，
PCB 设计规则检查（DRC）明细 {data['drc_items']} 条。断线、短路和电气设计需独立复查。<ul>{notes}</ul></div>
<div class="search"><input type="search" id="query" aria-label="筛选端子与网络" placeholder="输入位号、网名或核对结果">
<button id="clear">清除</button><span id="count" role="status"></span><button id="print">打印全部</button></div>
<h2>按位号和编号核对端子</h2><p>网名逐字比较。重复编号、单侧缺项和网名不同请回图核查。两侧未分网也需确认设计意图。</p>
<table><thead><tr><th>器件</th><th>编号</th><th>原理图网名</th><th>PCB 网名</th><th>核对结果</th></tr></thead><tbody>{pin_rows}</tbody></table>
<h2>按网络查看板上用量</h2><p>仅累计有网名的二维直线段。未计入圆弧、过孔纵深和铜皮，不代表点到点路径或延时。</p>
<table class="numbers"><thead><tr><th>PCB 网名</th><th>器件焊盘</th><th>过孔</th><th>直线段</th><th>直线小计 (mm)</th></tr></thead><tbody>{net_rows}</tbody></table>
<footer>仅在本机生成。本页可能含个人工程网名和器件位号，分享前请核对内容。</footer></main>
<script>{SCRIPT}</script></body></html>"""
