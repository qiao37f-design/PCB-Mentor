from datetime import datetime
from html import escape
import json
from pathlib import Path


def receipt(out: Path, data: dict) -> None:
    v = escape(str(data.get("verdict", "info")).lower())
    title = escape(str(data.get("title", "PCB 验收报告")))
    heading = escape(str(data.get("heading", "无结论")))
    note = escape(str(data.get("note", "无")))

    colors = {
        "ok": ("#155724", "#d4edda", "#c3e6cb", "本项通过"),
        "warn": ("#856404", "#fff3cd", "#ffeeba", "存在警告"),
        "stop": ("#721c24", "#f8d7da", "#f5c6cb", "停止执行"),
        "info": ("#0c5460", "#d1ecf1", "#bee5eb", "提示信息"),
    }
    color = colors.get(v, colors["info"])

    metrics_html = "".join(
        f"<tr><td>{escape(str(m[0]))}</td><td>{escape(str(m[1]))}</td></tr>"
        for m in data.get("metrics", [])
    )
    steps_html = "".join(
        f"<li>{escape(str(s))}</li>" for s in data.get("steps", [])
    )

    agent = data.get("agent")
    agent_html = ""
    if agent:
        prop = escape(
            json.dumps(agent.get("proposal", {}), ensure_ascii=False, indent=2)
        )
        agent_html = f"""
        <div class="box">
            <h3>提案来源 · {escape(str(agent.get("label", "")))} (公开题 {escape(str(agent.get("sample", "")) )})</h3>
            <pre><code>{prop}</code></pre>
        </div>"""

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
  body {{ overflow-wrap: anywhere; font-family: "Microsoft YaHei UI", BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; color:  #102d48; margin: 0; padding: 20px; line-height: 1.5; }}
  .container {{ max-width: 800px; margin: 0 auto; padding-left: 20px; }}
  header {{ border-bottom: 2px solid #333; padding-bottom: 10px; margin-bottom: 20px; }}
  h1 {{ font-size: 24px; margin: 0 0 5px 0; }}
  .badge {{ display: inline-block; padding: 4px 12px; font-weight: bold; background: {color[1]}; color: {color[0]}; border: 1px solid {color[2]}; border-radius: 4px; margin-bottom: 15px; }}
  .heading {{ font-size: 18px; font-weight: bold; margin-bottom: 15px; }}
  .box {{ background: #f8f9fa; border: 1px solid #dee2e6; padding: 15px; margin-bottom: 15px; border-radius: 4px; }}
  table {{ width: 100%; border-collapse: collapse; margin-bottom: 15px; }}
  th, td {{ border: 1px solid #dee2e6; padding: 8px 12px; text-align: left; font-size: 14px; }}
  th {{ background: #f1f3f5; }}
  ul {{ margin: 0; padding-left: 20px; }}
  pre {{ margin: 0; white-space: pre-wrap; font-family: monospace; font-size: 12px; }}
  footer {{ margin-top: 30px; border-top: 1px solid #dee2e6; padding-top: 10px; font-size: 12px; color: #6c757d; text-align: right; }}
  @media print {{ body {{ padding: 0; }} .container {{ padding-left: 40px; }} }}
</style>
</head>
<body>
<div class="container">
  <header>
    <h1>{title}</h1>
    <div style="font-size: 12px; color: #6c757d;">{escape(data['scope'])} · {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>
  </header>
  <div class="badge">{color[3]}</div>
  <div class="heading">{heading}</div>
  <div class="box"><strong>工程建议</strong><br>{note}</div>
  {f"<table><tr><th>指标</th><th>值</th></tr>{metrics_html}</table>" if metrics_html else ""}
  {f"<div class='box'><strong>复核依据</strong><ul>{steps_html}</ul></div>" if steps_html else ""}
  {agent_html}
  <footer>智绘 PCB · 工程教学复核 / 未验证实物或量产能力</footer>
</div>
</body>
</html>
"""
    with (out / "report.html").open("x", encoding="utf8", newline="\n") as f:
        f.write(html)
