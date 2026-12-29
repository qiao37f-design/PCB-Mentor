"""在可见直线中心线上测两端间路径。图中没有证据的连接不能由距离容差补出。"""
from collections import Counter, defaultdict, deque
from decimal import Decimal
from fractions import Fraction
import math
import re

from src.eda.client import check
from .pinmap import compare, items, named

# 用整数记录百万分之一毫米，仅为避免浏览器和命令行在阈值处走不同分支。
SCALE = 1_000_000
MIL = 25_400
# 每条边以皮米保存。按坐标上限，单边值仍在浏览器安全整数范围内，汇总使用任意精度整数。
PM_PER_MIL = MIL * 1000
# 拒绝将高复杂度网络抽稀后当完整结果。上限是计算开销约束，不是设计规则。
MAX_TESTS = 350_000
MAX_PIECES = 12_000


def numeric(v):
    return type(v) in (float, int) and -10**8 < v < 10**8


def coords(p):
    if type(p) not in (tuple,list) or len(p)!=2 or not all(numeric(v) for v in p):
        return None
    # 对输入十进制值做精确相交，杜绝相近但不相接的两点被舍入到同一节点。
    return tuple(Fraction(str(v)) for v in p)


def where(obj):
    return coords([obj.get("x"),obj.get("y")])


def subtract(a,b):
    return (a[0]-b[0],a[1]-b[1])


def cross(a,b):
    return a[0]*b[1]-a[1]*b[0]


def inside(p,a,b):
    return all(min(x,y)<=t<=max(x,y) for x,y,t in zip(a,b,p))


def intersection(a,b,c,d):
    # 共线重合时保留界点，后续保留平行边，并标出几何重叠。
    v,w,off = subtract(b,a),subtract(d,c),subtract(c,a)
    det = cross(v,w)
    if not det:
        if cross(off,v):
            return set()
        return {p for p in (a,b,c,d) if inside(p,a,b) and inside(p,c,d)}
    t,u = cross(off,w)/det,cross(off,v)/det
    if 0<=t<=1 and 0<=u<=1:
        return {(a[0]+t*v[0],a[1]+t*v[1])}
    return set()


def adjacency(g):
    adj = [[] for _ in g["nodes"]]
    for k,e in enumerate(g["edges"]):
        adj[e["a"]].append((e["b"],k))
        adj[e["b"]].append((e["a"],k))
    return adj


def mark_bridges(g):
    """去掉桥会断开两端。只有全程都是桥的简单路径才唯一。不能把旁支的环误判成主路多解。"""
    adj = adjacency(g)
    at,low = {},{}
    for start in range(len(adj)):
        if start in at:
            continue
        at[start] = low[start] = len(at)
        stack = [(start,-1,-1,iter(adj[start]))]
        while stack:
            u,par,origin,it = stack[-1]
            nxt = next(it,None)
            if nxt is None:
                stack.pop()
                if origin!=-1:
                    g["edges"][origin]["bridge"] = low[u]>at[par]
                    low[par] = min(low[par],low[u])
                continue
            v,edge = nxt
            # 用边编号排除树边，不能跳过平行的另一条边。
            if edge==origin:
                continue
            if v in at:
                low[u] = min(low[u],at[v])
            else:
                at[v] = low[v] = len(at)
                stack.append((v,u,edge,iter(adj[v])))
    for k,p in enumerate(g["nodes"]):
        p["degree"] = len(adj[k])


def segment_breaks(lines, points, warnings):
    """同层相交或端点落在中途时切分。分属不同层的图元没有这种关系。"""
    count = len(lines)
    if count>MAX_PIECES or count*len(points)+count*(count-1)//2>MAX_TESTS:
        return None
    markers = [{a,b} for a,b,layer,w in lines]
    total = 2*count
    for i,(a,b,layer,width) in enumerate(lines):
        for p,plane in points:
            if plane in (layer,None) and inside(p,a,b) and not cross(subtract(b,a),subtract(p,a)):
                markers[i].add(p)
        for j in range(i):
            c,d,other,_ = lines[j]
            if other!=layer or any(max(x,y)<min(u,v) or min(x,y)>max(u,v)
                                  for x,y,u,v in zip(a,b,c,d)):
                continue
            split = intersection(a,b,c,d)
            if len(split)>1:
                warnings.add("同层存在重叠线段。需要核对重复画线及线宽变化。")
            for pt in split:
                for k in (i,j):
                    if pt not in markers[k]:
                        total += 1
                        if total>MAX_PIECES*2:
                            return None
                        markers[k].add(pt)
    return markers if sum(len(s)-1 for s in markers)<=MAX_PIECES else None


def layer_id(v,layers):
    return type(v) is int and v in layers


def build_net(name,group,layers,states,global_notes):
    warnings = set(global_notes)
    if len(group["pads"])+len(group["vias"])>MAX_PIECES or len(group["lines"])>MAX_PIECES:
        warnings.add("此网超出图元数量上限，已跳过全网量测，请在编辑器分段复核。")
        return dict(name=name,nodes=[],edges=[],pins=[],reasons=sorted(warnings),
                    limited=True,issues=group["issues"],tracks=len(group["lines"]))
    hosted = {}
    holes = defaultdict(list)
    anchors = set()
    for via in group["vias"]:
        p = where(via)
        diam,drill = via.get("diameter"),via.get("hole")
        if (not p or type(via.get("type")) is not int or via["type"]!=0 or
                via.get("blind") not in (None,"") or not numeric(diam) or not numeric(drill)
                or not 0<drill<diam):
            warnings.add("存在盲埋孔或信息不全的过孔，没有据此连接图层。")
            continue
        holes[p].append("via")
        anchors.add((p,None))
    pins = []
    for ref,pad in group["pads"]:
        pin = pad.get("n")
        if not named(ref) or not named(pin):
            warnings.add("存在未标位号或编号的焊盘，无法与原理图逐一对应。")
            continue
        p,layer = where(pad),pad.get("layer")
        if not p:
            warnings.add("存在无有效坐标的焊盘。")
            continue
        if type(layer) is int and layer==12:
            drill = pad.get("drill")
            if (pad.get("plated") is not True or type(drill) is not list or len(drill)<3 or
                    not named(drill[0]) or not all(numeric(x) and x>0 for x in drill[1:3])):
                warnings.add("多层焊盘缺少镀孔依据，未用其跨层。")
                continue
            holes[p].append("pad")
            layer = None
        elif not layer_id(layer,layers):
            warnings.add("存在图层不明的焊盘，未将其连到走线。")
            continue
        anchors.add((p,layer))
        state = states.get((ref,pin),"uncertain")
        if state!="same":
            warnings.add("有端子的网名不一致或对应关系不明确，请核对原理图。")
        pins.append((ref,pin,p,layer,state))
    for p, kinds in list(holes.items()):
        if len(kinds)>1:
            warnings.add("多个孔对象重合，未据此跨层。请在编辑器核对重叠和连接方式。")
            del holes[p]
    if group["arcs"]:
        warnings.add("该网有弧线，未纳入直线计算。")
    if group["fills"] or group["pours"]:
        warnings.add("该网有铜区，实际铜连接与电流分布需要另查。")
    if group["standalone"] or group["polylines"]:
        warnings.add("网络含独立焊盘或其他折线，未据此补接。")
    lines = []
    for obj in group["lines"]:
        a,b = (coords(obj.get(k)) for k in ("start","end"))
        layer,w = obj.get("layer"),obj.get("width")
        if not a or not b or a==b or not layer_id(layer,layers):
            warnings.add("有端点或图层不完整的直线，未纳入量测。")
            continue
        if not numeric(w) or w<=0:
            w = None
            warnings.add("存在线宽缺失或非正数的线段。")
        # 用户可填六位小数，宽度用原始十进制换算，不比较显示值。
        lines.append((a,b,layer,float(Decimal(str(w))*Decimal("0.0254")) if w else None))
    nodes,edges,terminals = [],[],[]
    def node(p,layer):
        point = (p,None if p in holes else layer)
        if point not in hosted:
            hosted[point] = len(nodes)
            nodes.append(dict(x=float(p[0]),y=float(p[1]),layer=point[1],
                              kind=holes[p][0] if p in holes else "point"))
        return hosted[point]
    for ref,pin,p,layer,state in sorted(pins,key=lambda r:r[:2]):
        terminals.append(dict(ref=ref,pin=pin,node=node(p,layer),layer=layer,state=state))
    cuts = segment_breaks(lines,anchors,warnings)
    if cuts is None:
        warnings.add("此网超出交点计算上限，已跳过全网量测，请在编辑器分段复核。")
    else:
        for (a,b,layer,w),split in zip(lines,cuts):
            steps = sorted(split)
            for x,y in zip(steps,steps[1:]):
                pm = round(math.hypot(*subtract(x,y))*PM_PER_MIL)
                if pm<1000:
                    warnings.add("局部线段短于计算精度，不能按零长线判断连接质量。")
                edges.append(dict(a=node(x,layer),b=node(y,layer),layer=layer,width=w,
                                  length_pm=pm,bridge=False))
    refs = Counter((p["ref"],p["pin"]) for p in terminals)
    if any(n>1 for n in refs.values()):
        warnings.add("同号焊盘出现多次，无法唯一选择端点。")
        for p in terminals:
            if refs[p["ref"],p["pin"]]>1:
                p["state"]="uncertain"
    net = dict(name=name,nodes=nodes,edges=edges,pins=terminals,reasons=sorted(warnings),
               limited=cuts is None,issues=group["issues"],tracks=len(group["lines"]))
    mark_bridges(net)
    return net

def make_board(sch,board):
    check(type(board) is dict and type(board.get("schema")) is int and board.get("schema")==1 and
          board.get("unit")=="mil","仅接受已知版本、单位为 mil 的读取记录")
    check(type(board.get("nets")) is list and all(named(s) for s in board["nets"]),
          "网络表缺失或含空网名")
    pinmap = compare(sch,board)
    states = {(r["ref"],r["pin"]):r["state"] for r in pinmap["records"]}
    layers = {l.get("id") for l in items(board,"layers")
              if type(l.get("id")) is int and l.get("type") in ("SIGNAL","PLANE") and l["id"]!=12}
    global_notes = set()
    if not board["nets"]:
        global_notes.add("未读到完整网络清单，请核查工程和端子。")
    if (not layers or type(board.get("count")) is not int or len(layers)!=board["count"]
            or len(layers)!=sum(l.get("type") in ("SIGNAL","PLANE") for l in board["layers"])):
        global_notes.add("层数与可读铜层不一致。不能确认跨层关系。")
    groups = defaultdict(lambda:defaultdict(list))
    for n in board["nets"]:
        groups[n]
    declared = set(groups)
    if len(declared)!=len(board["nets"]):
        global_notes.add("网络清单存在同名项，请核对分网。")
    for k in ("lines","arcs","vias","fills","pours","standalone","polylines"):
        for obj in items(board,k):
            n = obj.get("net")
            if named(n):
                groups[n][k].append(obj)
            elif k in ("lines","arcs","vias"):
                global_notes.add("整板有未分网的走线或过孔，未纳入本次量测。")
    count = len(board["standalone"])
    for c in items(board,"components"):
        for p in items(c,"pads"):
            count += 1
            if named(p.get("net")):
                groups[p["net"]]["pads"].append((c.get("ref"),p))
    if set(groups)!=declared:
        global_notes.add("图元或焊盘所属网络未在网络清单登记。")
    if count!=board.get("padCount"):
        global_notes.add("焊盘清单与编辑器总数不一致。")
    drc = board.get("drc")
    check(type(drc) is dict,"缺少编辑器规则检查记录")
    issues,counts = items(drc,"issues"),items(drc,"groups")
    if (type(drc.get("pass")) is not bool or drc["pass"]!= (not issues)
            or not all(type(g.get("count")) is int and g["count"]>=0 for g in counts)
            or sum(g["count"] for g in counts)!=len(issues)):
        global_notes.add("原生规则检查状态或数量不一致，请回编辑器检查。")
    if not isinstance(sch.get("drc"),list) or sch["drc"]:
        global_notes.add("原理图检查仍需人工确认。")
    other = 0
    for item in issues:
        details = item.get("details")
        details = details if isinstance(details,dict) else {}
        linked = {n for n in (details.get("net"),details.get("net2"),item.get("name"))
                  if named(n) and n in groups}
        if not linked:
            other += 1
        for n in linked:
            groups[n]["issues"].append(" · ".join(str(item[k]) for k in ("group","kind","ref")
                                                 if item.get(k)) or "请查看原生明细")
    if other:
        global_notes.add(f"有 {other} 条 PCB 违规未能确定所属网络，需在编辑器核查。")
    nets = [build_net(name,group,layers,states,global_notes) for name,group in sorted(groups.items())]
    return dict(schema=1,nets=nets,drc=len(issues),layers=sorted(layers),notes=sorted(global_notes),
                unit="mil",scope="仅限可见直线的平面中心线，不验证铜连接、延时、阻抗或生产适用性")


def select(data,name=None,start=None,end=None):
    """默认优先显示有原生问题、且两端可选的网络。显式指定后绝不代选。"""
    nets = data["nets"]
    if name is None:
        check(start is None and end is None, "请先指定网络")
        if not nets:
            return None
        n = min(range(len(nets)),key=lambda i:(len(nets[i]["pins"])<2,not nets[i]["issues"],
                                               bool(nets[i]["reasons"]),i))
    else:
        choices = [i for i,g in enumerate(nets) if g["name"]==name]
        check(len(choices)==1,"未找到指定网络，请核对大小写")
        n = choices[0]
    pins = nets[n]["pins"]
    def pick(pair):
        ids = [i for i,p in enumerate(pins) if (p["ref"],p["pin"])==tuple(pair)]
        check(len(ids)==1,"端点缺失或重号，不能唯一选择")
        return ids[0]
    if start is None and end is None:
        return [n,0,len(pins)-1] if len(pins)>1 else [n,None,None]
    check(start is not None and end is not None,"请同时指定起点与终点")
    a,b = pick(start),pick(end)
    check(a!=b,"请指定两个不同的端点")
    return [n,a,b]


def limits(length=None,width=None,vias=None):
    # 对比页和量测页使用同一线宽规则，保持用户给出的八位小数边界。
    from .revision import limit_mm
    def val(text,is_via=False):
        if text is None or (isinstance(text,str) and not text.strip()):
            return None
        pattern = r"[0-9]{1,6}" if is_via else r"(?:[0-9]{1,6}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})"
        check(type(text) is str and re.fullmatch(pattern,text.strip()),"请用普通十进制数字填写量测条件")
        v = Decimal(text.strip())
        check(is_via or v>0,"长度和线宽限制必须为正，跨层过孔数量可填零")
        return int(v) if is_via else float(v)
    threshold = limit_mm(width)
    return dict(length=val(length),width=float(threshold) if threshold is not None else None,vias=val(vias,True))


def distance_hint(nodes,adj,first,second):
    """查同层两组已读顶点的最近点对，仅帮助人回图定位。焊盘外形、铜皮和线边缘不在此模型内。"""
    right = {second}
    q = deque([second])
    while q:
        for y,k in adj[q.popleft()]:
            if y not in right:
                right.add(y)
                q.append(y)
    if len(first)*len(right)>100_000:
        return None
    candidate = None
    for i in sorted(first):
        for j in sorted(right):
            u,v = nodes[i],nodes[j]
            if u["layer"] is not None and v["layer"] is not None and u["layer"]!=v["layer"]:
                continue
            nm = math.floor(math.hypot(u["x"]-v["x"],u["y"]-v["y"])*MIL+.5)
            if not nm:
                return None  # 距离不足显示精度时，不能跳过去改报更远的点。
            if candidate is None or nm<candidate["distance"]:
                candidate = dict(a=i,b=j,distance=nm)
    return candidate


def measure(g,a,b,bounds=None):
    """对外提供确定性复算。分支可以存在，环路导致多条两端路径时不选最短的一条。"""
    pins,nodes,edges = g["pins"],g["nodes"],g["edges"]
    result = dict(status="stop" if g["issues"] else "review",kind="unknown",net=g["name"],
                  reasons=g["reasons"],issues=g["issues"],limits=bounds or limits(),over=[],
                  hint=None,steps=[],length_mm=None,minimum_mm=None,via_count=None,changes=None,branches=None)
    if a is None or b is None or a==b or g["limited"]:
        return result
    check(all(type(i) is int and 0<=i<len(pins) for i in (a,b)),"端点序号无效")
    pair = [pins[a],pins[b]]
    result["endpoints"] = pair
    if any(p["state"]!="same" for p in pair):
        if any(p["state"]=="different" for p in pair):
            result["status"]="stop"
        result["kind"]="pin"
        return result
    u,v = (p["node"] for p in pair)
    if u==v:
        result["kind"]="coincident"
        return result
    adj = adjacency(g)
    prev = {u:(-1,-1)}
    todo = deque([u])
    while todo:
        x = todo.popleft()
        for y,k in adj[x]:
            if y not in prev:
                prev[y]=(x,k)
                todo.append(y)
    if v not in prev:
        result["kind"]="missing"
        result["hint"]=distance_hint(nodes,adj,prev,v)
        return result
    vertices,route = [v],[]
    while v!=u:
        v,k = prev[v]
        if not edges[k]["bridge"]:
            result["kind"]="ambiguous"
            return result
        vertices.append(v)
        route.append(k)
    route.reverse()
    vertices.reverse()
    path = [edges[k] for k in route]
    length = ((sum(e["length_pm"] for e in path)+500)//1000)/SCALE
    widths = [e["width"] for e in path]
    minimum = min(widths) if None not in widths else None
    turns = [vertex for vertex,x,y in zip(vertices[1:-1],path,path[1:]) if x["layer"]!=y["layer"]]
    # 单层焊盘中心恰有通孔时，第一段和最后一段也可能需要跨层。
    for pin,edge in zip(pair,(path[0],path[-1])):
        if pin["layer"] is not None and pin["layer"]!=edge["layer"]:
            turns.append(pin["node"])
    holes = sum(nodes[k]["kind"]=="via" for k in turns)
    branches = sum(len(adj[k])>2 for k in vertices)
    result.update(kind="unique",steps=route,vertices=vertices,length_mm=length,minimum_mm=minimum,
                  via_count=holes,changes=len(turns),branches=branches)
    for name,value in (("length",length),("width",min((w for w in widths if w is not None),default=None)),("vias",holes)):
        target = result["limits"][name]
        if value is not None and target is not None and (value<target if name=="width" else value>target):
            result["over"].append(name)
    if result["over"]:
        result["status"]="stop"
    elif not result["issues"] and not result["reasons"]:
        result["status"]="info"
    return result
