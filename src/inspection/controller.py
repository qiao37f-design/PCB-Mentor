"""从 PCB 上读取明确接到焊盘中心的铜线。只报告受支持的路径，不用直线距离填补断点。"""
from collections import defaultdict
import heapq
from math import dist
from src.eda.client import check
from src.geometry.contact import EPS, distance_point_segment, line_box
from src.pcb.actions import pins,xy,MIL
from .reference import interval


def trace_path(board,begin,end,net):
    """同层直线中心线图。仅在有真实端点的位置分割 T 形支路。"""
    pad=pins(board)
    check(all(k in pad and pad[k]["net"]==net and pad[k]["layer"]==1 for k in (begin,end)),
          "配对端点与预期网络、顶层不符 "+begin+" "+end)
    check(not board["pours"] and not board["poured"] and
          not any(v.get("net")==net and v.get("layer")!=2 for key in ("fills","arcs","polylines") for v in board[key]),
          "存在平面或曲线连接，无法给出纯线段路径")
    segments=[s for s in board["lines"] if s["net"]==net and s["layer"]==1]
    start,stop=(tuple(xy(pad[k])) for k in (begin,end))
    points={tuple(s[k]) for s in segments for k in ("start","end")}|{start,stop}
    check(start!=stop and len(segments)<=350,"路径端点重合或超出教学板规模")
    edges=defaultdict(list)
    for item in segments:
        a,b=item["start"],item["end"]
        check(dist(a,b)>EPS and item["width"]>0,"无效走线")
        nodes=sorted((p for p in points if distance_point_segment(p,a,b)<EPS),key=lambda p:dist(a,p))
        for u,v in zip(nodes,nodes[1:]):
            for p,q in ((u,v),(v,u)):
                edges[p].append((q,item["id"],item["width"]))
    best={start:0.}
    parent={}
    todo=[(0.,start)]
    while todo:
        value,u=heapq.heappop(todo)
        if value!=best[u]:
            continue
        if u==stop:
            break
        for v,key,width in edges[u]:
            length=value+dist(u,v)
            if length<best.get(v,float("inf")):
                best[v]=length
                parent[v]=(u,key,width)
                heapq.heappush(todo,(length,v))
    check(stop in best,"顶层中心线无法追踪至目标，不推测换层或焊盘内走向 "+begin+" "+end)
    parts=[]
    u=stop
    while u!=start:
        v,key,width=parent[u]
        parts.append(dict(id=key,start=list(v),end=list(u),width_mil=width))
        u=v
    return dict(net=net,pins=[begin,end],layer=1,transitions=0,segments=parts[::-1],
                length_mm=round(best[stop]*MIL,6),direct_mm=round(dist(start,stop)*MIL,6))


def decoupling(board,spec):
    groups={}
    for ref,vdd,vss in spec["decoupling"]:
        check(spec["pin_names"][vdd].replace("VDD_","VSS_")==spec["pin_names"][vss],
              "供电脚和地脚并非同一组")
        supply=trace_path(board,ref+".1",vdd,"VDD33")
        ground=trace_path(board,ref+".2",vss,"GND")
        groups[ref]=dict(supply=supply,ground=ground,
                         total_mm=round(supply["length_mm"]+ground["length_mm"],6))
    return groups


def oscillator(board):
    clock={"HSE_IN":("U1.5","X1.1","C8.1"),"HSE_OUT":("U1.6","X1.2","C9.1")}
    pad=pins(board)
    paths=[]
    for net,(pin,x,cap) in clock.items():
        paths.extend([trace_path(board,pin,x,net),trace_path(board,x,cap,net)])
        check(pad[cap[:-1]+"2"]["net"]=="GND","晶体负载电容地脚未确认")
    # 由六个时钟端点的实际包围框定义观察窗。它是定位手段，并非厂家规定的安全净距。
    xs,ys=zip(*(xy(pad[k]) for row in clock.values() for k in row))
    box=[min(xs),min(ys),max(xs),max(ys)]
    neighbors=[]
    for s in board["lines"]:
        if s["net"] in clock or s["net"]=="GND":
            continue
        a,b=s["start"],s["end"]
        d=line_box(a,b,box)-s["width"]/2
        if d>EPS:
            continue
        overlap=interval(a,b,box)
        at=[[round(x+t*(y-x),6) for x,y in zip(a,b)] for t in overlap] if overlap else []
        neighbors.append(dict(id=s["id"],net=s["net"],layer=s["layer"],start=a,end=b,
                              width_mil=s["width"],inside_mil=at))
    return dict(rule="XTAL-01",status="人工复核",box_mil=box,paths=paths,foreign=neighbors,
                source="ST AN2867 第 7.1 和 7.2 节。框由本板时钟端点定义，筛查铜线，不作起振保证。",
                impact="邻近信号可能耦合进振荡网络。观察窗未覆盖全部器件本体、过孔与电场。",
                fix="复核邻近信号、外接电容及地的返回路径，必要时调整相邻布线。",
                verify="复测启动裕量、频偏、驱动功率及温度边界。")


def measure(board,spec):
    return dict(rule="DEC-01",pairs=decoupling(board,spec),clock=oscillator(board),
                unit="mm",scope="顶层供电线与地线各自沿已连接线段的中心线长度。两者相加仅作比较，未把底层并联地铜、寄生参数或芯片内部当作可测线段。",
                source="ST AN2586 去耦布局建议，配对见设计输入及 DS5319 具体封装引脚图。")


def bottom_boxes(text,board):
    """4.1.78 将 J1.3 的补强泪滴另列。只接受该接地脚附近独立、闭合、纯正片的已知轮廓。"""
    import re
    from .reference import gerber_rectangles
    head,end="G04 TearDrop Start*","G04 TearDrop End*"
    if head in text or end in text:
        check(text.count(head)==text.count(end)==1 and text.index(head)<text.index(end),
              "底层泪滴分区有歧义")
        left,other=text.split(head)
        extra,right=other.split(end)
        lines=extra.strip().splitlines()
        check(len(lines)>5 and lines[0]=="G36*" and lines[-1]=="G37*","非单一泪滴")
        center=pins(board).get("J1.3")
        tracks=[s for s in board["lines"] if s["layer"]==2]
        check(center and center["net"]=="GND" and len(tracks)==1 and tracks[0]["net"]=="GND"
              and xy(center) in (tracks[0]["start"],tracks[0]["end"]),"底层泪滴没有唯一的接地引线")
        x,y=xy(center)
        radius=center["shape"][1]/2
        points=[]
        for line in lines[1:-1]:
            m=re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D0([12])\*",line)
            check(m and m[3]==("2" if not points else "1"),"泪滴含变换、极性或未知指令")
            u,v=int(m[1])/2540,int(m[2])/2540
            check(x-2*radius<=u<=x and abs(v-y)<=radius,"泪滴超出接地引线复核范围")
            points.append((u,v))
        check(points[0]==points[-1] and len(set(points))>=4 and
              any(distance_point_segment((x,y),a,b)<radius for a,b in zip(points,points[1:])),
              "未确认泪滴闭合或与接地焊盘相交")
        text=left+right
    return gerber_rectangles(text,layer="BottomLayer")


def ground_proof(root,board):
    """用独立的底层制造图核对振荡网络下方的正片实心地铜。"""
    from zipfile import ZipFile
    from hashlib import sha256
    from src.eda.client import load,plain
    from src.geometry.contact import rectangle
    z=plain(root/"gerber.zip")
    digest=sha256(z.read_bytes()).hexdigest()
    check(load(root/"export.json")["sha256"]==digest,"制造包摘要不符")
    with ZipFile(z) as archive:
        name="Gerber_BottomLayer.GBL"
        check(archive.namelist().count(name)==1,"底层铜图缺失或重复")
        data=archive.read(name)
    boxes=bottom_boxes(data.decode("ascii"),board)
    check(len(board["fills"])==1 and not board["pours"] and not board["poured"] and not board["keepouts"],
          "不支持额外覆铜、区域或禁布对象")
    f=board["fills"][0]
    box=rectangle(f["source"])
    check(f["layer"]==2 and f["mode"]==0 and f["net"]=="GND" and box and len(boxes)==1 and
          all(abs(a-b)<.001 for a,b in zip(boxes[0],box,strict=True)),"导出底铜与重开地铜不符")
    x,y,r,t=box
    a,b,c,d=oscillator(board)["box_mil"]
    check(x<a<c<r and y<b<d<t,"晶体走线窗口没有完整参考铜")
    check(board["vias"] and all(v["net"]=="GND" and x<v["x"]<r and y<v["y"]<t for v in board["vias"]),
          "存在未落在参考地上的过孔")
    return dict(ok=True,box_mil=box,clock_window_mil=[a,b,c,d],ground_vias=len(board["vias"]),
                gerber_sha256=digest,bottom_sha256=sha256(data).hexdigest(),
                scope="底层地铜正片外轮廓、晶体窗口与过孔中心。未计算回流密度或寄生电感。")
