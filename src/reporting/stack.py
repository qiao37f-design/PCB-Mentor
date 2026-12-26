"""只根据已核验的地铜、信号路径及缺口画投影；显示用线粗与层间距没有物理含义。"""
import html


def projection(record):
    ref=record["reference"]
    main,tail=ref["inspected_mil"],ref["interface_mil"]
    points=[(x,-y) for s in main+tail for x,y in s]
    xs,ys=zip(*points)
    view=f"{min(xs)-60} {min(ys)-70} {max(xs)-min(xs)+120} {max(ys)-min(ys)+140}"
    # 取 SCL 周围的局部视窗。翻转坐标而非整张图，保证标注方向正确。
    shapes=[f'<rect x="{x:g}" y="{-v:g}" width="{u-x:g}" height="{v-y:g}" fill="#b3e6dc"/>'
            for x,y,u,v in record["proof"]["boxes_mil"]]
    def draw(segments,color,width,dash="none"):
        for (x,y),(u,v) in segments:
            shapes.append(f'<line x1="{x:g}" y1="{-y:g}" x2="{u:g}" y2="{-v:g}" stroke="{color}" '
                          f'stroke-width="{width}" stroke-dasharray="{dash}" stroke-linecap="round"/>')
    draw(main,"#113f5b",8)
    draw(tail,"#257c91",6)
    draw(ref["gaps_mil"],"#cc410f",13)
    draw(ref["interface_uncovered_mil"],"#703b9b",8,"10 12")
    for (x,y),label in [(main[0][0],"U1.10"),(main[-1][-1],"R1.2"),(tail[-1][-1],"J3.1")]:
        shapes.append(f'<circle cx="{x:g}" cy="{-y:g}" r="9" fill="#113f5b" stroke="white" stroke-width="3"/>'
                      f'<text x="{x:g}" y="{-y+43:g}" text-anchor="middle" font-size="24" fill="#153454" '
                      f'font-weight="600">{label}</text>')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="SCL 与第一内层 GND 局部投影" '
            f'viewBox="{view}" width="100%">{"".join(shapes)}</svg>')


def html_report(summary: dict) -> str:
    records = summary.get('records', {})
    mode = html.escape(str(summary.get('mode', '离线复核')))

    css = """
    body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; background: #ffffff; color: #0b2545; margin: 0; padding: 12px; font-size: 13px; line-height: 1.4; }
    h1 { font-size: 18px; color: #0b2545; border-bottom: 2px solid #134074; padding-bottom: 4px; margin: 0 0 12px 0; display: flex; justify-content: space-between; align-items: center; }
    .badge { font-size: 11px; background: #0f586b; color: #ffffff; padding: 2px 6px; border-radius: 3px; font-weight: normal; }
    .container { display: flex; flex-direction: column; gap: 12px; }
    @media(min-width: 900px) { .container { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; } }
    .card { border: 1px solid #dae5e8; border-top: 3px solid #134074; border-radius: 4px; padding: 10px; background: #ffffff; box-shadow: 0 1px 3px rgba(0,0,0,0.05); }
    .card-title { font-size: 14px; font-weight: bold; color: #134074; margin-bottom: 8px; border-bottom: 1px solid #dae5e8; padding-bottom: 4px; }
    .grid { display: grid; grid-template-columns: repeat(2, 1fr); gap: 4px 12px; margin-bottom: 8px; }
    .label { color: #4c5c68; }
    .val { font-weight: 500; text-align: right; }
    .stack { margin: 8px 0; border: 1px solid #dae5e8; border-radius: 3px; overflow: hidden; }
    .layer-bar { padding: 4px 8px; font-size: 11px; display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid rgba(0,0,0,0.03); }
    .layer-bar:last-child { border-bottom: none; }
    .section-title { font-size: 12px; font-weight: bold; color: #134074; margin: 8px 0 4px 0; border-left: 3px solid #dae5e8; padding-left: 4px; }
    .row { display: flex; justify-content: space-between; padding: 2px 0; border-bottom: 1px dashed #dae5e8; }
    .row:last-child { border-bottom: none; }
    .status-ok { color: #016955; font-weight: bold; }
    .status-risk { color: #b4360a; font-weight: bold; }
    .status-warn { color: #885200; font-weight: bold; }
    body { max-width: 1050px; margin: 0 auto; padding: 24px 16px; background: #f4f8fa; font-family: "Segoe UI","Microsoft YaHei",sans-serif; font-variant-numeric: tabular-nums; font-size: 14px; }
    h1 { font-size: 25px; flex-wrap: wrap; gap: 8px; border: none; margin: 4px 0; }
    h2 { font-size: 18px; margin: 16px 0 8px; }
    p { margin: 8px 0 14px; color: #3e5669; line-height: 1.6; }
    .card { padding: 14px 16px; border-radius: 8px; min-width: 0; }
    .card-title { font-size: 17px; }
    .layer-bar,.section-title,.badge { font-size: 13px; }
    .row { gap: 8px; padding: 4px 0; }
    svg { display: block; background: #f4f8fa; border-radius: 5px; overflow: hidden; }
    .compare { margin-bottom: 16px; }
    .compare .card { border-top-color: #157563; }
    .compare .risk { border-top-color: #cc410f; }
    .focus { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px; }
    .muted { font-size: 13px; color: #495f74; margin-top: 8px; }
    .pill { color: #694288; font-weight: 600; }
    .legend { margin-top: 8px; }
    @media(max-width: 530px) { .grid { grid-template-columns: 1fr; } h1 { font-size: 20px; } body { padding: 12px; } }
    @media print { .container { display: grid; grid-template-columns: 1fr 1fr; } .card { break-inside: avoid; } body { padding: 0; font-size: 12px; } .card { box-shadow: none; border-color: #0b2545; } }
    """

    def render_record(title: str, rec: dict) -> str:
        if not rec:
            return ""
        count = html.escape(str(rec.get('count', '待确认')))
        connected = html.escape(str(rec.get('connected', '待确认')))
        pads = html.escape(str(rec.get('pads', '待确认')))
        drc = html.escape(str(rec.get('drc', '待确认')))
        vias = html.escape(str(rec.get('vias', '待确认')))
        length = html.escape(str(rec.get('length_mm', '待确认')))
        power_seg = html.escape(str(rec.get('power_segments', '待确认')))
        via_flash = html.escape(str(rec.get('via_flashes', '待确认')))
        drill = html.escape(str(rec.get('drill_count', '待确认')))
        api_mismatch = html.escape(str(rec.get('api_diameter_mismatches', '待确认')))
        power_id = rec.get('power')

        order = rec.get('order', [])
        stack_html = ""
        for i, lid in enumerate(order):
            lid_str = html.escape(str(lid))
            if i == 0:
                l_type = "顶层信号"
                bg = "#e0fbfc"
            elif i == len(order) - 1:
                l_type = "底层 · 无信号线"
                bg = "#e0fbfc"
            elif lid == power_id or i == 1:
                l_type = "第一内层 · GND 实心铜" if i == 1 else "末内层 · VCC 走线"
                bg = "#c2dfef"
            else:
                l_type = "预留内层"
                bg = "#f4f6f8"
            stack_html += f'<div class="layer-bar" style="background-color: {bg};"><span>第 {i+1} 层 · ID {lid_str}</span><span>{l_type}</span></div>'

        ref = rec.get('reference')
        ref_html = ""
        if ref:
            status = str(ref.get('status', '待确认'))
            status_class = "status-ok" if status == "连续" else ("status-risk" if "风险" in status else "status-warn")
            uncovered = html.escape(str(ref.get('uncovered_mm', '待确认')))
            ref_len = html.escape(str(ref.get('length_mm', '待确认')))
            tail_mm = html.escape(str(ref.get('tail_mm', '待确认')))
            ref_html = f"""
            <div class="section-title">SCL 参考地投影</div>
            <div class="row"><span class="label">SCL 主干</span><span class="{status_class}">{html.escape(status)}</span></div>
            <div class="row"><span class="label">主干未覆盖段</span><span class="val">{uncovered} mm</span></div>
            <div class="row"><span class="label">主干长度</span><span class="val">{ref_len} mm</span></div>
            <div class="row"><span class="label">接口未覆盖尾段</span><span class="val">{tail_mm} mm</span></div>
            """

        return f"""
        <div class="card">
            <div class="card-title">{html.escape(title)}</div>
            <div class="grid">
                <div class="row"><span class="label">层数</span><span class="val">{count}</span></div>
                <div class="row"><span class="label">网络数</span><span class="val">{connected}</span></div>
                <div class="row"><span class="label">焊盘数</span><span class="val">{pads}</span></div>
                <div class="row"><span class="label">DRC 明细</span><span class="val">{drc}</span></div>
                <div class="row"><span class="label">过孔数</span><span class="val">{vias}</span></div>
                <div class="row"><span class="label">走线总长</span><span class="val">{length} mm</span></div>
                <div class="row"><span class="label">电源段数</span><span class="val">{power_seg}</span></div>
                <div class="row"><span class="label">焊环核对</span><span class="val">{via_flash}</span></div>
                <div class="row"><span class="label">通孔总数</span><span class="val">{drill}</span></div>
                <div class="row"><span class="label">接口孔径差异</span><span class="val">{api_mismatch}</span></div>
            </div>
            <div class="section-title">层序结构示意</div>
            <div class="stack">{stack_html}</div>
            {ref_html}
        </div>
        """

    def render_extra(title,rec):
        if not rec:
            return ""
        ref=rec["reference"]
        status=ref["status"]
        style="ok" if status=="连续" else "risk" if status=="跨隙风险" else "warn"
        return f"""
        <section class="card {style}">
            <div class="focus card-title">{html.escape(title)}
                <span class="status-{style}">{html.escape(status)}</span></div>
            {projection(rec)}
            <div class="row"><span>主干未覆盖</span><b>{ref['uncovered_mm']:g} mm</b></div>
            <div class="row"><span>接口尾段未覆盖</span><b class="pill">{ref['tail_mm']:g} mm</b></div>
            <div class="muted">DRC {rec['drc']:d} 条 · {rec['connected']:d} 网连通 · 第一内层 {len(rec['proof']['boxes_mil'])} 块地铜</div>
        </section>"""

    comparison=""
    if "gap" in records:
        left=render_extra("八层 · 缺口对照",records["gap"])
        right=render_extra("八层 · 补铜后",records.get("repair"))
        comparison=f"""
        <h2>同一条 SCL，补铜前后</h2>
        <div class="container compare">{left}{right}</div>
        <p class="legend">浅绿为导出地铜，深蓝为时钟主干。<strong class="status-risk">橙色</strong>标出主干跨隙，
        <span class="pill">紫色虚线</span>标出仍需复核的接口尾段。按中心线投影，显示线宽只用于辨认。</p>"""

    page=f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>智绘 PCB · 六层与八层采集板复核</title><style>{css}</style></head>
<body>
<h1>六层与八层采集板复核 <span class="badge">{mode}</span></h1>
<p>智绘 PCB · Case 05　ADS1115 低压教学板。按编辑器重开读数和制造图复核逻辑铜层、布线及参考地。</p>
{comparison}
<h2>正常样板的层序与制造输出</h2>
<div class="container">
    {render_record("六层采集板", records.get("six"))}
    {render_record("八层采集板", records.get("eight"))}
</div>
<h2>还需要确认什么</h2>
<p>预留层仍有贯通孔焊环。接口读出的插件孔径与封装库不同，已另核飞针和钻表。工程沿用双层板命名的规则。
图中顺序表示逻辑层，实际介质、层距、阻抗、回流噪声和板厂压合仍需工程复核。本页未包含仿真或实物测试。</p>
</body></html>"""
    return "\n".join(row.rstrip() for row in page.splitlines())+"\n"
