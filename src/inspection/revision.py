"""通用只读改版复核。以位号和几何为索引，保留歧义与未覆盖项目，不代替电气验收。"""
from collections import Counter, defaultdict
from decimal import Decimal
import json
import math
import re

from src.eda.client import check
from .pinmap import compare as pin_compare, items, named

MIL = Decimal("0.0254")
PRIORITY = ("stop", "review", "change", "cleared")


def limit_mm(raw):
    if raw is None or type(raw) is str and not raw.strip():
        return None
    check(type(raw) is str and re.fullmatch(r"(?:[0-9]{1,6}(?:\.[0-9]{1,8})?|\.[0-9]{1,8})", raw.strip()),
          "线宽请用毫米填写正数，最多八位小数，不带单位。留空可跳过此项")
    value = Decimal(raw.strip())
    check(value > 0, "线宽必须大于零。留空可跳过此项")
    return value


def planned_refs(text):
    if text is None or type(text) is str and not text.strip():
        return []
    check(type(text) is str and len(text)<=300, "请填写一行换料位号，最多 300 字符")
    refs = re.split(r"[,，、\s]+", text.strip())
    check(all(re.fullmatch(r"[A-Za-z][A-Za-z0-9_.+-]{0,31}", v) for v in refs),
          "换料位号请用逗号或空格分开，如 R1, C2。特殊位号可留空改用普通对比")
    check(len(set(refs))==len(refs), "指定的换料位号重复，请核对")
    return refs


def number(v):
    return type(v) in (float, int) and -1e10 < v < 1e10


def mm(v):
    return Decimal(str(v))*MIL


def label(v):
    return format(v.normalize(), "f") if v else "0"


def xy(point):
    return "(" + ", ".join(label(mm(x)) for x in point) + ") mm"


def position(row):
    p = [row.get("x"), row.get("y")]
    return tuple(p) if all(map(number, p)) else None


def normalized(v):
    if isinstance(v, dict):
        return {k: normalized(x) for k, x in v.items() if k != "id"}
    if isinstance(v, list):
        return [normalized(x) for x in v]
    if type(v) is float and v.is_integer():
        return int(v)
    return v


def serial(v):
    return json.dumps(normalized(v), ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":"))


def index(rows, key):
    by = defaultdict(list)
    for row in rows:
        value = row.get(key)
        by[value if named(value) else ""].append(row)
    return by


def change(level, category, target, old, new, action):
    return dict(level=level, category=category, target=target, before=old, after=new, action=action)


def material(c):
    fp = c.get("footprint")
    return (c.get("supplier"), c.get("part"), fp.get("name") if isinstance(fp, dict) else None,
            c.get("name") if named(c.get("name")) and not c["name"].startswith("={") else None)


def part_name(c):
    return " · ".join(str(s) for s in material(c) if s) or "物料信息不足"


def component_changes(a, b, rows):
    x, y = (index(items(d, "components"), "ref") for d in (a, b))
    common, moves, variations = 0, [], []
    for ref in sorted(x.keys() | y.keys()):
        old, new = x[ref], y[ref]
        if not ref or max(len(old), len(new)) != 1:
            rows.append(change("review", "位号不唯一", ref or "未标位号", f"{len(old)} 个", f"{len(new)} 个",
                               "先核对位号，不推断对应器件。"))
            continue
        if not old or not new:
            rows.append(change("stop" if old and old[0].get("locked") else "review",
                               "器件增加" if new else "器件移除", ref,
                               part_name(old[0]) if old else "无", part_name(new[0]) if new else "无",
                               "与变更清单核对，检查是否改名、误删或新增器件。"))
            continue
        p, q = old[0], new[0]
        common += 1
        if material(p) != material(q):
            variations.append(ref)
            rows.append(change("review", "物料或封装", ref, part_name(p), part_name(q),
                               "回查原理图、采购料号、封装和额定值，确认替换在允许范围内。"))
        if not all(any(named(s) for s in material(c)[:2]) and named(material(c)[2]) for c in (p, q)):
            rows.append(change("review", "物料信息不全", ref, part_name(p), part_name(q),
                               "补齐型号、封装或料号。不能仅凭位号相同判定可替代。"))
        locked = p.get("locked") is True
        if not all(type(c.get("locked")) is bool for c in (p,q)):
            rows.append(change("review", "保护信息缺失", ref, str(p.get("locked")), str(q.get("locked")),
                               "锁定状态不明，移动和删除都需要重新确认。"))
        if p.get("locked") != q.get("locked"):
            rows.append(change("review", "器件锁定", ref, str(p.get("locked")), str(q.get("locked")),
                               "检查是否有意更改保护状态。"))
        pa, pb = position(p), position(q)
        known = pa and pb and all(number(v.get("rot")) and v.get("layer") is not None for v in (p,q))
        moved = False
        if not known:
            rows.append(change("review","位置缺失",ref,"待核对","待核对","检查坐标、角度和所在面。"))
        else:
            # 编辑器常将 −90° 回读为 −90.00000000000001°，只对显示角度误差做归并。
            moved = pa != pb or abs(math.remainder(p["rot"]-q["rot"], 360)) > 1e-8 or p["layer"] != q["layer"]
            if moved:
                def loc(c, point):
                    return f'{xy(point)} · {c["rot"]:.10g}° · 图层 ID {c["layer"]}'
                delta = float(MIL)*math.dist(pa,pb)
                moves.append(dict(ref=ref, before=pa, after=pb, mm=round(delta,9), locked=locked))
                rows.append(change("stop" if locked else "change", "锁定件变动" if locked else "位置或朝向",
                                   ref,loc(p,pa),loc(q,pb),
                                   f"平移 {delta:.6g} mm。请核对安装面、对位和周边走线。" +
                                   ("改前已锁定，核实允许范围。" if locked else "")))
        def pads(c):
            keys = ["n","shape","drill","plated","special","locked"]
            if known and not moved:
                keys += ["x","y","layer","rot"]
            return Counter(serial({k:pad.get(k) for k in keys}) for pad in c["pads"])
        if pads(p) != pads(q):
            rows.append(change("review", "焊盘属性", ref, f'{len(p["pads"])} 个', f'{len(q["pads"])} 个',
                               "核对焊盘编号、位置、形状、钻孔和镀层。移动件的位置单列。"))
    if common == 0:
        rows.append(change("review", "对应关系", "整板", str(len(x)), str(len(y)),
                           "没有可唯一匹配的位号。请确认是否选中了同一项目的两个版本。"))
    if len(moves) == common and common > 1:
        offsets = {(round(m["after"][0]-m["before"][0],7), round(m["after"][1]-m["before"][1],7))
                   for m in moves}
        if len(offsets) == 1 and next(iter(offsets)) != (0, 0):
            rows.append(change("review","原点复核","整板","原坐标","共同平移",
                               "全部可比器件同向移动。请先核对坐标原点与板框，未自动对齐。"))
    return moves, variations, common


def pin_changes(first, second, rows):
    old, new = ({(r["ref"],r["pin"]): r for r in data["records"]} for data in (first, second))
    for key in sorted(old.keys() | new.keys()):
        p, q = old.get(key), new.get(key)
        if p == q and q["state"] in {"same","empty"}:
            continue
        def show(entry):
            return (f'原理图 {entry["schematic"]} · PCB {entry["pcb"]}（{entry["reason"]}）'
                    if entry else "无该端子")
        level = "review"
        if q and q["state"]=="different":
            level = "stop"
        elif p and q and q["state"]=="same" and p["state"]=="different" and p["schematic"]==q["schematic"]:
            level = "cleared"
        rows.append(change(level, "端子网名", key[0]+" · "+key[1], show(p), show(q),
                           "回查器件引脚表和网表，核实是否允许改网。网名相同仍需查铜连接。"))
    for note in sorted(set(first["issues"]+second["issues"])):
        rows.append(change("review","覆盖范围","端子与网络","原板" if note in first["issues"] else "—",
                           "改后" if note in second["issues"] else "—", note))

def routes(board, minimum):
    """保留重复线段和孔，直线换向不算变更。分段数变化不等于连通性变化。"""
    shapes, narrow, pending = Counter(), Counter(), Counter()
    for kind in ("lines", "arcs", "vias"):
        for obj in items(board, kind):
            net = obj.get("net")
            label_net = net if named(net) else "未分网"
            if not named(net):
                pending["存在未分网的走线或过孔"] += 1
            lay, locked = obj.get("layer"), obj.get("locked")
            if kind == "vias":
                if type(locked) is not bool:
                    pending["过孔锁定状态缺失"] += 1
                pt = position(obj)
                dia, drill = obj.get("diameter"), obj.get("hole")
                if not pt or not all(number(d) and d > 0 for d in (dia,drill)):
                    pending["孔坐标或孔径不可用"] += 1
                    continue
                detail = f"{xy(pt)} · 钻孔 {label(mm(drill))} mm · 外径 {label(mm(dia))} mm"
                if obj.get("blind"):
                    detail += " · " + str(obj["blind"])
                # 钻孔与跨层方式也属于变更，不能仅比较中心和总数。
                shapes[("过孔", label_net, detail, serial(obj), locked is True)] += 1
                continue
            a, b = obj.get("start"), obj.get("end")
            width, angle = obj.get("width"), obj.get("angle")
            if not all(isinstance(p,list) and len(p)==2 and all(map(number,p)) for p in (a,b)):
                pending["线段坐标缺失，未参加几何比对"] += 1
                continue
            if not number(width) or width <= 0:
                pending["宽度缺失或非正数，无法核对线宽"] += 1
                continue
            if lay is None or type(locked) is not bool:
                pending["走线图层或锁定状态缺失"] += 1
            arc = kind == "arcs"
            if arc and not number(angle):
                pending["圆弧角度未知"] += 1
            if not arc and a > b:
                a, b = b, a
            text = f"图层 ID {lay} · {xy(a)} → {xy(b)} · 宽 {label(mm(width))} mm"
            if arc:
                text += f" · 圆弧 {angle}°"
            if minimum is not None and mm(width) < minimum:
                narrow[(label_net,text)] += 1
            sortkey = serial({**obj,"start":a,"end":b})
            shapes[("弧线" if arc else "直线",label_net,text,sortkey,locked is True)] += 1
    return shapes,narrow,pending


def route_changes(a, b, limit, rows, left, right):
    p, u, notes_a = routes(a, limit)
    q, v, notes_b = routes(b, limit)
    diff = {kind: [0,0] for kind in ("直线","弧线","过孔")}
    for index_, changes in enumerate((p-q,q-p)):
        for (kind,net,description,identity,locked), count in sorted(changes.items()):
            diff[kind][index_] += count
            text = description+(" · 已锁定" if locked else "")+(f" × {count}" if count > 1 else "")
            action = ("核对钻径、孔径、所在网络和跨层方式。" if kind=="过孔" else
                      "检查分段、宽度、图层和接入点。请结合另一侧记录与 DRC 判断。")
            rows.append(change("stop" if index_==0 and locked else "change",kind+("增加" if index_ else "移除"),
                               net, "—" if index_ else text, text if index_ else "—",action))
    for note in sorted(notes_a.keys()|notes_b.keys()):
        rows.append(change("review","数据未覆盖","走线及孔",str(notes_a[note]),str(notes_b[note]),note))
    for net, loc in sorted(u.keys()|v.keys()):
        rows.append(change("stop" if v[net,loc] else "cleared","低于指定线宽",net,
                           f"{u[net,loc]} 处" if u[net,loc] else "未见", f"{v[net,loc]} 处" if v[net,loc] else "未见",
                           f"本次指定下限 {label(limit)} mm。{loc}。对照约束来源与实际加工要求。"))
    prior, current = ({r["net"]:r for r in pins["by_net"]} for pins in (left,right))
    for net in sorted(prior.keys()|current.keys()):
        def stats(group):
            if not group:
                return "未见该网"
            return f'{group["pads"]} 焊盘 · {group["vias"]} 个过孔 · {group["segments"]} 段直线 · {group["mm"]} mm'
        if prior.get(net)!=current.get(net):
            rows.append(change("change" if net in prior and net in current else "review",
                               "网络汇总", net, stats(prior.get(net)), stats(current.get(net)),
                               "长度只累计直线。请核对改名、增删或重新分段，不能推断延时与电气连通。"))
    return diff, [sum(u.values()),sum(v.values())]


def drc(board):
    data = board.get("drc")
    check(type(data) is dict, "缺少 PCB 规则检查记录")
    issues = items(data, "issues")
    counts = Counter()
    for r in issues:
        details = r.get("details")
        details = details if isinstance(details,dict) else {}
        fields = [r.get(k) for k in ("group","name","kind","rule","ref")]
        # 同一网络的另一端也可能变了。只取可读的端点后缀，编辑器内部对象号会漂移。
        for key, field in (("a","obj1Suffix"), ("b","obj2Suffix")):
            obj = r.get(key)
            ref = (obj.get("suffix") if isinstance(obj,dict) else None) or details.get(field)
            if named(ref) and ref not in fields:
                fields.append(ref)
        desc = " · ".join(str(v) for v in fields if v) or "原生违规"
        # 原生错误的坐标未必与 PCB mil 同单位，只显示原生数值，避免错误换算。
        pt = position(r) or (position(details["position"]) if isinstance(details.get("position"),dict) else None)
        if pt:
            desc += " · 原生位置 (" + ", ".join(str(normalized(v)) for v in pt) + ")"
        for key in ("net", "net2", "layerIds"):
            if details.get(key) is not None:
                desc += " · " + str(details[key])
        counts[desc] += 1
    return counts


def checks(first, second, rows):
    a,b = first["board"],second["board"]
    previous,current=drc(a),drc(b)
    for key in sorted(previous.keys()|current.keys()):
        n,m=previous[key],current[key]
        title = "改后新增明细" if m>n else "改后仍有明细" if m else "改后未见原明细"
        rows.append(change("stop" if m else "cleared","原生 DRC",key,str(n),str(m),
                           title+"。依据类型、网络、引用和可用坐标匹配。需在专业版定位，不能据总数推断修复。"))
    for data, tag in ((a["drc"],"改前"),(b["drc"],"改后")):
        groups = items(data,"groups")
        ok = data.get("pass")
        matched = all(type(g.get("count")) is int and g["count"]>=0 for g in groups) and (
            sum(g["count"] for g in groups)==len(data["issues"]))
        if not matched or type(ok) is not bool or (not data["issues"] and (groups or ok is not True)) or (
                data["issues"] and ok is True):
            rows.append(change("stop" if tag=="改后" and ok is False else "review","DRC 状态",tag,"原生组数 "+str(len(groups)),
                               "明细数 "+str(len(data["issues"])),"原生结论缺失或不一致，请重跑规则检查。"))
    old, new = (sample["sch"].get("drc") for sample in (first,second))
    check(isinstance(old,list) and isinstance(new,list), "缺少原理图规则检查记录")
    if old or new:
        rows.append(change("review" if new else "cleared","原理图检查","原理图",str(len(old)),str(len(new)),
                           "原理图以条数汇总，请在原理图编辑器核实明细和未连接端口。"))
    return [sum(previous.values()),sum(current.values())], sum((current-previous).values())


def outline(obj):
    """仅接受坐标与直线组成的闭合轮廓，弧或内孔不可用外包框代替。"""
    raw = obj.get("source")
    if not (isinstance(raw,list) and len(raw)>=9 and raw[2]=="L"):
        return None
    coords = raw[:2]+raw[3:]
    if len(coords)%2 or not all(map(number, coords)) or coords[:2]!=coords[-2:]:
        return None
    return list(zip(coords[::2],coords[1::2]))


def extent(obj):
    pts = outline(obj)
    if not pts:
        return "形状需要在编辑器中核对"
    x,y=zip(*pts)
    desc = xy((min(x),min(y)))+" 至 "+xy((max(x),max(y)))
    if len(pts)==5 and len(set(x))==len(set(y))==2 and len(set(pts))==4 and all(
            p[0]==q[0] or p[1]==q[1] for p,q in zip(pts,pts[1:])):
        area = (mm(max(x))-mm(min(x)))*(mm(max(y))-mm(min(y)))
        desc += " · 矩形面积 "+label(area)+" mm²"
    return desc


def extras(a,b,rows):
    def group(d,k):
        return Counter(serial(x) for x in items(d,k))
    for k,name in (("frames","板框"),("fills","填充铜区"),("pours","覆铜边界"),("keepouts","禁布区"),
                   ("silk","丝印"),("standalone","独立焊盘"),("polylines","其他折线")):
        old, new = group(a,k), group(b,k)
        if k=="fills" and old != new:
            for side,board,delta in ((0,a,old-new),(1,b,new-old)):
                raw={serial(o):o for o in board[k]}
                for identity,count in sorted(delta.items()):
                    item=raw[identity]
                    desc=extent(item)+(f" × {count}" if count>1 else "")
                    target=f'{item.get("net") or "未分网"} · 图层 ID {item.get("layer")}'
                    rows.append(change("review",name,target, "—" if side else desc,desc if side else "—",
                                       "核实位置与网络。矩形面积为图元外形，实际覆盖和间距仍以制造输出为准。"))
        elif old != new:
            rows.append(change("review",name,"整板",f"原有 {sum(old.values())}，移除 {sum((old-new).values())}",
                               f"现有 {sum(new.values())}，新增 {sum((new-old).values())}",
                               "存在形状或属性变化。核对图层、网络与几何区域，实际铺铜请查制造输出。"))
    for board,side in ((a,"改前"),(b,"改后")):
        pad_count = sum(len(items(c, "pads")) for c in board["components"]) + len(board["standalone"])
        if type(board.get("padCount")) is not int or board.get("padCount") != pad_count:
            rows.append(change("review","焊盘覆盖",side,"编辑器 "+str(board.get("padCount")),
                               "已列 "+str(pad_count),"焊盘总数无法对齐，可能缺失器件、联排焊盘或独立焊盘。"))
        if len(board["layers"]) != board["count"]:
            rows.append(change("review","铜层覆盖",side,"声明 "+str(board["count"]),
                               "启用 "+str(len(board["layers"])),"请在编辑器中核对实际启用图层与叠层。"))
        if not board.get("frames"):
            rows.append(change("review","缺少板框",side,"未确认","未确认","请先检查闭合板框和机械尺寸。"))
        if not isinstance(board.get("rule"),dict) or not board["rule"]:
            rows.append(change("review","规则配置",side,"未确认","未确认","需补充有效规则，不能推断工艺适用性。"))
    if a.get("poured") or b.get("poured"):
        rows.append(change("review","覆铜结果","整板","单独核对","单独核对",
                           "未计算浇注铜的实际覆盖与回流路径，请在两版分别重铺并对照制造输出。"))
    for k,desc in [("rule","规则配置"),("physical","物理叠层")]:
        if a.get(k)!=b.get(k):
            rows.append(change("review",desc,"整板","原有设置","设置有变",
                               "复核实际工艺和两版规则。规则放宽可能影响错误数量。"))
    def layers(d):
        return sorted(serial([x.get("id"),x.get("name"),x.get("type")]) for x in items(d,"layers"))
    if a.get("count")!=b.get("count") or layers(a)!=layers(b):
        rows.append(change("review","铜层定义","整板",str(a.get("count")),str(b.get("count")),
                           "启用层或层名改变，请确认层序、参考层和工厂叠构。"))

def check_plan(before, after, refs, rows):
    """只换料也是一次待核实的变更。指定范围不应降低任何原有检查等级。"""
    if not refs:
        return None
    a,b = before["board"], after["board"]
    old,new = (index(board["components"], "ref") for board in (a,b))
    expected = set(refs)
    changed, missing, outside = [], [], []
    for ref in refs:
        if len(old[ref])!=1 or len(new[ref])!=1:
            missing.append(ref)
            continue
        p,q = (material(c[ref][0]) for c in (old,new))
        if not any(named(u) and named(v) and u!=v for u,v in zip(p[:2],q[:2])):
            missing.append(ref)
        else:
            changed.append(ref)
        if not named(p[2]) or p[2]!=q[2]:
            outside.append(ref+" 封装变更或信息不全")
    # 仅将可明确判定的板图或网名变化列作超范围。原生违规和数据缺失仍按自身优先级保留。
    geometric = {"器件增加","器件移除","器件锁定","位置或朝向","锁定件变动","焊盘属性",
                 "直线移除","直线增加","弧线移除","弧线增加","过孔移除","过孔增加",
                 "板框","填充铜区","覆铜边界","禁布区","丝印","独立焊盘","其他折线","铜层定义","物理叠层"}
    for r in rows:
        category, ref = r["category"],r["target"]
        if (category in geometric or
                category in {"物料或封装","原理图物料"} and ref not in expected or
                category=="端子网名" and r["before"]!=r["after"]):
            outside.append(ref+" "+category)
    if set(a["nets"])!=set(b["nets"]):
        outside.append("网络清单变更")
    if a.get("rule")!=b.get("rule"):
        outside.append("规则配置变更")
    for ref in missing:
        rows.append(change("stop","未核实指定换料",ref,"指定换料","未能确认",
                           "核对是否选反版本、位号不一致、料号缺失或尚未同步到 PCB。"))
    distinct = sorted(set(outside))
    if distinct:
        examples = "、".join(v[:75] for v in distinct[:4])
        rows.append(change("stop","超出只换料范围","变更计划","只换 "+"、".join(refs),
                           examples+(" 等" if len(distinct)>4 else ""),
                           "先核对计划以外的改动。明细中列出原有各项检查结果，不会自动修改工程。"))
    return dict(requested=refs,changed=changed,unverified=missing,unexpected=distinct)


def compare(before, after, min_width=None, only_parts=None):
    """所有差异都是复核线索。没有发现变更也不等于电气正确或可以生产。"""
    limit = limit_mm(min_width)
    planned = planned_refs(only_parts)
    for sample in (before,after):
        check(type(sample) is dict and type(sample.get("board")) is dict and type(sample.get("sch")) is dict,
              "需要改前与改后的原理图及 PCB 配对记录")
        b = sample["board"]
        check(type(b.get("schema")) is int and b.get("schema")==1 and b.get("unit")=="mil","板图版本或尺寸单位无法复核")
        check(type(b.get("count")) is int and b["count"]>0, "铜层数量缺失")
        items(b, "layers")
        for c in items(b, "components"):
            items(c, "pads")
        check(isinstance(b.get("nets"),list) and all(isinstance(n,str) for n in b["nets"]), "网络列表缺失或无效")
    a,b = before["board"],after["board"]
    left,right = pin_compare(before["sch"],a),pin_compare(after["sch"],b)
    rows=[]
    moves, variations, common = component_changes(a,b,rows)
    pin_changes(left,right,rows)
    # 原理图已换料但 PCB 尚未同步时，不能只比较 PCB 位号。
    sch_a,sch_b=(index(items(d["sch"],"map"),"ref") for d in (before,after))
    for ref in sorted(sch_b):
        if not ref or len(sch_b[ref])!=1:
            continue
        ca,cb=sch_a.get(ref,[]),sch_b[ref][0]
        if len(ca)==1 and material(ca[0])[:2]!=material(cb)[:2] and ref not in variations:
            rows.append(change("review","原理图物料",ref,part_name(ca[0]),part_name(cb),
                               "核对物料是否已同步到 PCB。"))
    parts=index(b["components"], "ref")
    for ref in sorted(sch_b.keys() & parts.keys()):
        if not ref or len(sch_b[ref])!=1 or len(parts[ref])!=1:
            continue
        g,c = sch_b[ref][0],parts[ref][0]
        if any(named(g.get(k)) and named(c.get(k)) and g[k]!=c[k] for k in ("part","supplier")):
            rows.append(change("review","改后两侧物料",ref,"原理图 "+part_name(g),"PCB "+part_name(c),
                               "改后原理图和 PCB 物料不一致，请确认变更同步与实际封装。"))
    diff, narrow = route_changes(a,b,limit,rows,left,right)
    counts, introduced=checks(before,after,rows)
    extras(a,b,rows)
    if a.get("editor") != b.get("editor"):
        rows.append(change("review","编辑器版本","工程",str(a.get("editor")),str(b.get("editor")),
                           "建议用相同编辑器和工艺配置复核。"))
    plan = check_plan(before, after, planned, rows)
    rows.sort(key=lambda r:(PRIORITY.index(r["level"]),r["category"],r["target"],r["before"],r["after"]))
    levels=Counter(r["level"] for r in rows)
    status = "stop" if levels["stop"] else "warn" if levels["review"] else "info"
    return dict(verdict=status, plan=plan, levels=dict(levels), rows=rows, moves=moves, materials=variations,
                comparable=common, drc=counts, added_issues=introduced, geometry=diff,
                min_width_mm=label(limit) if limit is not None else None, narrow=narrow,
                pins=[{"matched":p["matched"],"uncertain":p["unresolved"],"different":len(p["mismatches"]),
                       "empty":p["empty"]} for p in (left,right)],
                boards=[dict(parts=len(d["components"]),nets=len(d["nets"]),layers=d["count"],
                             tracks=len(d["lines"]),vias=len(d["vias"]),editor=d.get("editor")) for d in (a,b)])
