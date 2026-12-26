"""在无服务器、无外部字体的本地页面查看复验读数，图像均为本项目实机编辑器导出。"""
from html import escape
from pathlib import Path
from math import dist
from shutil import copyfile
from src.eda.client import load,check
from src.eda.flow import HOME
from src.inspection.plane_view import draw


def fact(label,value):
    return f'<div class="fact"><dt>{escape(label)}</dt><dd>{escape(str(value))}</dd></div>'


def item(label,asset,title,description,stats,link,cta,*,visual=""):
    if not visual:
        visual=(f'<a class="board" href="media/{asset}" target="_blank" rel="noopener">'
                f'<img src="media/{asset}" alt="{escape(title)}的编辑器导出图"></a>')
    return label,(f'<div class="visual">{visual}</div><div class="detail"><h3>{escape(title)}</h3>'
                  f'<p>{escape(description)}</p><dl>{"".join(fact(k,v) for k,v in stats)}</dl>'
                  f'<a class="more" href="{link}">{escape(cta)} <span>↗</span></a></div>')


def panel(index,title,subtitle,variants,active=0):
    controls=[]
    sections=[]
    for j,(label,content) in enumerate(variants):
        key=f"case{index}-{j}"
        controls.append(f'<button type="button" data-view="{key}" aria-controls="{key}" '
                        f'aria-pressed="{str(j==active).lower()}">{escape(label)}</button>')
        sections.append(f'<div class="view" id="{key}"{"" if active==j else " hidden"}>{content}</div>')
    return (f'<article id="case{index}"><div class="heading"><div><span class="num">0{index}</span>'
            f'<h2>{escape(title)}</h2></div><div class="toggle" role="group" aria-label="{escape(title)}">'
            f'{"".join(controls)}</div></div>{"".join(sections)}<p class="foot">{escape(subtitle)}</p></article>')


def records(root,data):
    result={k:row["result"] for k,row in data["tests"].items()}
    assets={"base.png":"case01/base.png","165.png":"model/board165.png","220.png":"case01/modified.png",
            "open.png":"case03/F3.png","partial.png":"case03/rejected.png","repair.png":"case03/repair.png",
            "2mA.png":"case04/2mA/board.png","4mA.png":"case04/4mA/board.png"}
    media=root/"media"
    media.mkdir()
    for name,source in assets.items():
        copyfile(HOME/"reports"/source,media/name)
    primary=load(root/"case01/comparison.json")
    limited=load(root/"model/comparison165.json")
    ref=primary["decision"]["before"]["total_mm"]
    stages=[]
    for n,row,idx in [(0,primary,0),(165,limited,1),(220,primary,1)]:
        decision=row["decision"]
        length=decision["after" if idx else "before"]["total_mm"]
        saved=ref-length
        name="基准" if not n else f"{n} mil"
        title="C1 供电与地线" if not n else f"两端合计缩短 {saved:.3f} mm"
        label=("三个候选中，C1 的供电线与地线合计最长。切换上方位移，对照 U1 右下方的 C1。" if not n else
               f"仅移动 C1 {n*.0254:g} mm，并同步缩短两条线的末端。J1、J2 与 U1 均保持锁定。")
        stages.append(item(name,f"{n}.png" if n else "base.png",title,label,
                 [("两端路径",f"{length:.3f} mm"),("相对基准",f"缩短 {saved/ref:.1%}" if n else "原始板"),
                  ("全板线长",f'{row["length_mm"][idx]:.3f} mm'),("过孔",row["vias"][idx]),
                  ("连通",f'{row["connected"][idx]}/9'),("DRC",f'{row["drc"][idx]} 项')],
                 "model/comparison165.json" if n==165 else "case01/controller.html",
                 "查看 165 mil 证据" if n==165 else "看去耦与时钟局部图"))
    cases=[panel(1,"STM32 主控板",f'锁定 C1 后拦截 {primary["locked_trials"]} 种修改。时钟区有 '
                 f'{len(primary["clock"]["foreign"])} 段邻线需要复核。几何缩短无法证明电源噪声已经降低。',stages,2)]
    refdata=load(root/"case02/comparison.json")["records"]
    sheets=[]
    for name,label in [("continuous","连续对照"),("gap","缺口对照"),("unknown","缺少证据")]:
        row=refdata[name]
        r=row["reference"]
        proof=load(HOME/"examples/case02"/(name+"-copper.json")) if name!="unknown" else None
        length=f'{r["uncovered_mm"]:.3f} mm' if name!="unknown" else "待确认"
        graph=draw("SCL 参考铜投影",row,proof)
        note=("须先补充层序和参考铜证据，不能把缺失数据按零缺口计算。" if name=="unknown" else
              "浅绿色为参考铜，蓝色为 SCL 主干，灰色为接口尾段。红色标出主干失去参考铜的区间。")
        sheets.append(item(label,None,"参考地"+r["status"],note,
                      [("主干缺口",length),("接口尾段未覆盖","待确认" if not proof else f'{sum(dist(a,b) for a,b in r["interface_uncovered_mil"]):g} mil'),
                       ("连通",f'{row["connected"]}/9'),("DRC",f'{row["drc"]} 项')],
                      "case02/projection.html","查看三组对照",visual=graph))
    cases.append(panel(2,"ADS1115 模拟采集板","复核 U1.10 到 R1.2，接口尾段单列。四个启用铜层有记录，物理压合顺序仍待确认。",sheets,1))
    summary=result["case03"]
    trial=summary["repair"]
    fault=load(root/"case03/metrics.json")["tests"]
    stages=[]
    for key,label,stat,description,verdict in [
        ("open","断线板",trial["drc"][0],"BUS_B 末段断开，R3.2 独立成组。网名相同仍需核对实际铜连接。","待修复"),
        ("partial","只修一半",trial["partial_drc"],"走线延长了一半，端点仍未相接。候选被拒绝，保留原始故障板。","拒绝"),
        ("repair","完整补线",trial["drc"][1],f'补齐 {trial["change_mm"]:.3f} mm，保存重开后复核连通与新增问题。',"接受")]:
        stages.append(item(label,key+".png","F3 · "+verdict,description,
                      [("DRC",f"{stat} 项"),("新增问题",{"open":"基准","partial":trial["partial_new"],"repair":trial["new"]}[key]),
                       ("缺陷检出",f'{summary["hits"]}/{len(fault)}'),("阴性误报",f'{summary["false_positive"]}/{len(summary["negatives"])}')],
                      "case03/metrics.json","查看所有故障读数"))
    cases.append(panel(3,"断线修复与回退","检出率和误报率只统计这一组人为植入的缺陷与对照。半修和完整修复使用两份独立副本。",stages,1))
    boards=[]
    for name in ["4mA","2mA"]:
        r=result["case04"][name]
        boards.append(item(name.replace("mA"," mA"),name+".png",f'R1 选用 {r["ohms"]/1000:g} kΩ',
                      f'输入 3.3 V ±5%，要求支路不超过 {r["limit_ma"]} mA。按最高电压、最小阻值和零正向压降校核上界。',
                      [("电流上界",f'{r["upper_ma"]:g} mA'),("电阻料号",r["resistor"]),
                       ("飞针端点",r["probe_pins"]),("钻孔",f'{len(r["drill_mm"])} × {r["drill_mm"][0]:g} mm'),
                       ("连通",f'{r["connected"]}/3'),("DRC",f'{r["drc"]} 项')],
                      "case04/indicator-check.json","查看选型与位置差异"))
    cases.append(panel(4,"中文需求生成指示板","计算电流上界不保证亮度。两版孔径均按封装、飞针及钻表核实，仍记录编辑器接口的直径差异。",boards))
    return "".join(cases)


def render(root,data):
    if (root/"index.html").exists():
        raise FileExistsError("已有验收页面，请使用新目录")
    here=Path(__file__).parent
    ok=data["ok"]
    cases=records(root,data) if ok else ""
    nav='<nav><a href="#case1">主控去耦</a><a href="#case2">参考地</a><a href="#case3">断线修复</a><a href="#case4">指示板</a><a href="#log">验收记录</a></nav>' if ok else ""
    rows=[]
    links={"case01":"case01/comparison.json","case02":"case02/comparison.json","case03":"case03/metrics.json",
           "case04":"case04/indicator-check.json","model":"model/replay.json","learning":"learning/history.json"}
    for key,row in data["tests"].items():
        item=(f'<a href="{links[key]}">通过 ↗</a>' if row["passed"] else '<em>失败</em> '+escape(row["error"]))
        rows.append(f'<tr><th>{escape(row["title"])}</th><td>{row["seconds"]:.3f} s</td><td>{item}</td></tr>')
    info="请先查看下方失败项，未通过验收。" if not ok else "编辑器重开读数 · 每组可切换对照"
    subtitle=""
    if ok:
        model=data["tests"]["model"]["result"]
        db=data["tests"]["learning"]["result"]
        subtitle=(f'本次核对 {len(model["replayed"])} 份 Codex 回答。Gemini 首轮合规 {model["gemini"]["a"]}/6，明确只读权限后 {model["gemini"]["b"]}/6。经验回退演练涉及 {db["topics"]} 个资料主题和 '
                  f'{db["rules"]} 条工程规则，禁止偏好覆盖硬性约束。')
    template=(here/"dashboard.html").read_text(encoding="utf8")
    content=template.replace("{{NAV}}",nav).replace("{{CASES}}",cases).replace("{{LOG}}","".join(rows))
    for k,v in {"COUNT":f'{data["passed"]}/{data["total"]}',"SCOPE":info,
                "STATE":"复验通过" if ok else "请复查","KIND":"ok" if ok else "fail",
                "WHEN":data["finished"][:19].replace("T"," "),"TIME":data["replay_seconds"],
                "SUMMARY":subtitle}.items():
        content=content.replace("{{"+k+"}}",escape(str(v)))
    check("{{" not in content,"页面模板未填完")
    with (root/"index.html").open("x",encoding="utf8") as f:
        f.write(content)
