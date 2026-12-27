"""改版差异在脱机 HTML 中浏览。工程字段只以转义后的文本出现。"""
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from html import escape
from pathlib import Path
from string import Template

from src.eda.client import save
from src.inspection.revision import PRIORITY, number, outline, position, serial

TITLES = dict(stop="先处理",review="需确认",change="变动",cleared="改后未见")


def e(v):
    return escape(str(v), quote=True)


def icons(board):
    for key in ["frames","fills"]:
        for shape in board[key]:
            pts=outline(shape)
            if pts:
                yield key, serial(shape), shape.get("net") or "板框", pts
    for part in board["components"]:
        p = position(part)
        if p:
            name=str(part.get("ref") or "未标位号")
            yield "part",serial([name,p,part.get("layer"),part.get("rot")]),name,[p]
    for seg in board["lines"]:
        pts=[seg.get("start"),seg.get("end")]
        if all(isinstance(p,list) and len(p)==2 and all(map(number,p)) for p in pts):
            a,b=sorted(pts)
            yield "line",serial({**seg,"start":a,"end":b}),seg.get("net") or "未分网",[a,b]
    for via in board["vias"]:
        p=position(via)
        if p:
            yield "via",serial(via),via.get("net") or "未分网",[p]


def figure(data, samples):
    # 对大板不做随机抽样。表格保留全部记录，图形断言仅限实际画出的对象。
    groups = [[*icons(s["board"])] for s in samples]
    if sum(map(len,groups))>30000 or sum(len(o[3]) for group in groups for o in group)>150000:
        return '<p class="notice">图元较多，略过示意图。请在下方查阅完整差异表。</p>'
    points = [p for group in groups for k,identity,ref,pts in group for p in pts]
    if not points:
        return '<p class="notice">缺少可绘制的几何数据，请按表格回到编辑器复核。</p>'
    xs,ys=zip(*points)
    lo,hi=min(xs),max(ys)
    width,height=max(max(xs)-lo,1),max(hi-min(ys),1)
    scale=min(750/width,345/height)
    def project(p):
        return 450+(p[0]-lo-width/2)*scale, 202+(hi-p[1]-height/2)*scale
    layers={"same":[], "old":[], "new":[]}
    common=Counter((c,s) for c,s,_,_ in groups[0]) & Counter((c,s) for c,s,_,_ in groups[1])
    affected = set(data["materials"]) | {r["ref"] for r in data["moves"]}
    affected.update(r["target"].split(" · ")[0] for r in data["rows"]
                    if r["category"] in ("端子网名","原理图物料","焊盘属性","改后两侧物料","器件增加","器件移除"))
    for side,group in zip(("old","new"),groups):
        carry=common.copy()
        for k,s,name,pts in group:
            mode=side
            if carry[k,s]:
                carry[k,s]-=1
                if side=="new":
                    continue
                mode="same"
            coords=[project(pt) for pt in pts]
            x,y=coords[0]
            flag=k=="part" and name in affected
            text = f'<g class="piece {k} {mode}{" focus" if flag else ""}" data-key="{e(name)}"><title>{e(name)}</title>'
            if k in ("part","via"):
                radius=8 if flag else 4 if k=="part" else 2.9
                text+=f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{radius}"/>'
                if flag:
                    text+=f'<text x="{x+11:.3f}" y="{y-8:.3f}">{e(str(name)[:16])}</text>'
            else:
                points=" ".join(f"{u:.3f},{v:.3f}" for u,v in coords)
                text+=f'<polyline points="{points}"/>'
            layers[mode].append(text+"</g>")
    return ('<svg viewBox="0 0 900 405" role="img" aria-label="改前改后在同一坐标系中的简化投影">'
            + "".join("".join(g) for g in layers.values())+"</svg>")


def render(data,samples):
    body=Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    script=body.split("<script>",1)[1].split("</script>",1)[0]
    digest=b64encode(sha256(script.encode("utf8")).digest()).decode("ascii")
    table=[]
    for item in data["rows"]:
        level=item["level"]
        table.append(f'<tr data-level="{level}"><td><b class="{level}">{TITLES[level]}</b></td>'+
                     "".join("<td>"+e(item[key])+"</td>" for key in ("category","target","before","after","action"))+"</tr>")
    title={"stop":"改后仍有需要处理的问题","warn":"请先确认这些变更","info":"逐项核对改版范围"}[data["verdict"]]
    filters="".join(f'<button data-group="{key}" aria-pressed="false">{TITLES[key]} {data["levels"].get(key,0)}</button>'
                    for key in PRIORITY)
    info=[]
    for b,p in zip(data["boards"],data["pins"]):
        info.append(f'{b["layers"]} 层 · {b["parts"]} 个器件 · {b["nets"]} 个网 · {b["tracks"]} 条直线 · {b["vias"]} 个过孔'
                    f'<br>端子网名一致 {p["matched"]}，不同 {p["different"]}，待确认 {p["uncertain"]}，两侧未分网 {p["empty"]}')
    width=data["min_width_mm"]
    width_note=(f'自定最小线宽 {e(width)} mm。低于下限的线段数由 {data["narrow"][0]} 变为 {data["narrow"][1]}。'
                if width else '本次未指定最小线宽，未执行用户线宽下限检查。')
    if plan := data.get("plan"):
        width_note += ("<br>计划只换料 "+e("、".join(plan["requested"]))+
                       "。已见料号或型号变化 "+str(len(plan["changed"]))+" 个，未确认 "+
                       str(len(plan["unverified"]))+" 个，超出计划的对象或操作 "+
                       str(len(plan["unexpected"]))+" 类。仍需人工核对额定值和可替代性。")
    limits=data["geometry"]
    delta=limits["直线"]
    stats=[("改前 → 改后 DRC",f'{data["drc"][0]} → {data["drc"][1]}'),
           ("位置或朝向变动",len(data["moves"])), ("PCB 物料或封装",len(data["materials"])),
           ("直线移除 / 增加",f"{delta[0]} / {delta[1]}")]
    return Template(body).substitute(signature=digest,title=title,case=e(data["case"]),note=e(data["origin"])+(
            "<br>填写的修改原因（待核实）　"+e(data["reason"]) if data.get("reason") else ""),
        cards="".join(f"<div><span>{e(key)}</span><strong>{e(value)}</strong></div>" for key,value in stats),
        old=info[0],new=info[1],width=width_note,common=data["comparable"],map=figure(data,samples),
        table="".join(table),total=len(table),filters=filters,added=data["added_issues"])


def write(directory, data, samples):
    html=render(data,samples)
    save(directory/"revision.json",data)
    with (directory/"report.html").open("x",encoding="utf8",newline="\n") as stream:
        stream.write(html)
