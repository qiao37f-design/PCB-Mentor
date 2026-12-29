"""真实铜几何相交。矩形、圆、圆头直线和长圆焊盘精确计算，拒绝把未知形状当成已连通。"""
from dataclasses import dataclass
from functools import cached_property
from itertools import combinations
from math import dist, hypot, isclose
from src.eda.client import check

EPS = 1e-8  # 仅用于浮点尾差，不能作为放宽设计规则的公差。


def distance_point_segment(p,a,b):
    dx,dy=b[0]-a[0],b[1]-a[1]
    if dx==dy==0:
        return dist(a,p)
    t=max(0,min(1,((p[0]-a[0])*dx+(p[1]-a[1])*dy)/(dx*dx+dy*dy)))
    return hypot(p[0]-a[0]-t*dx,p[1]-a[1]-t*dy)


def cross(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def axis_box(a, b):
    """水平线、竖线和点恰好等于自身的零厚度闭包围框。斜线不能用此近似。"""
    x, y = a
    u, v = b
    return (x if x <= u else u, y if y <= v else v, u if x <= u else x, v if y <= v else y)


def segments(a,b,c,d):
    if (a[0] == b[0] or a[1] == b[1]) and (c[0] == d[0] or c[1] == d[1]):
        return box_pair(axis_box(a,b), axis_box(c,d))
    if a == b:
        return distance_point_segment(a,c,d)
    if c == d:
        return distance_point_segment(c,a,b)
    if cross(a,b,c)*cross(a,b,d)<0 and cross(c,d,a)*cross(c,d,b)<0:
        return 0.
    return min(distance_point_segment(p,u,v) for p,u,v in
               [(a,c,d),(b,c,d),(c,a,b),(d,a,b)])


def intersects(a,b):
    # 包围盒只用来排除不可能的候选。斜线与圆角仍需精确距离。
    return a[0]<=b[2]+EPS and b[0]<=a[2]+EPS and a[1]<=b[3]+EPS and b[1]<=a[3]+EPS


def edges(box):
    x,y,u,v=box
    return [((x,y),(u,y)),((u,y),(u,v)),((u,v),(x,v)),((x,v),(x,y))]


def rectangle(source):
    """仅接受无洞、四边正交、显式闭合的轮廓，拒绝用外接矩形填补缺口。"""
    while isinstance(source,list) and len(source)==1:
        source=source[0]
    if not isinstance(source,list):
        return None
    raw=[n for n in source if n!="L"]
    if len(raw)!=10 or not all(isinstance(n,(int,float)) for n in raw):
        return None
    pts=list(zip(raw[::2],raw[1::2]))
    if pts[0]!=pts[-1] or len(set(pts))!=4:
        return None
    if any(a!=c and b!=d for (a,b),(c,d) in zip(pts,pts[1:])):
        return None
    xs,ys=zip(*pts)
    if len(set(xs))!=2 or len(set(ys))!=2:
        return None
    return min(xs),min(ys),max(xs),max(ys)


def box_pair(a,b):
    return hypot(max(a[0]-b[2],b[0]-a[2],0),max(a[1]-b[3],b[1]-a[3],0))


def line_box(a,b,rect):
    if a[0] == b[0] or a[1] == b[1]:
        # 两轴分别取不重叠距离，再求欧氏距离，仍能区分矩形角部的圆头净距。
        return box_pair(axis_box(a,b), rect)
    if any(rect[0]<=p[0]<=rect[2] and rect[1]<=p[1]<=rect[3] for p in (a,b)):
        return 0.
    return min(segments(a,b,c,d) for c,d in edges(rect))


@dataclass(frozen=True)
class Copper:
    key: str
    net: str
    layers: frozenset
    a: tuple
    b: tuple
    radius: float=0.
    rect: bool=False
    pin: str=""
    hole: float=0.

    def __post_init__(self):
        # 缓存只属于这个图元。外部列表稍后改值不能留下过期的包围框。
        if not isinstance(self.a, tuple):
            object.__setattr__(self, "a", tuple(self.a))
        if not isinstance(self.b, tuple):
            object.__setattr__(self, "b", tuple(self.b))

    @cached_property
    def box(self):
        x,y=self.a
        u,v=self.b
        r=self.radius
        return min(x,u)-r,min(y,v)-r,max(x,u)+r,max(y,v)+r

    def gap(self,other):
        if not self.layers & other.layers:
            return float("inf")
        if self.rect and other.rect:
            return box_pair(self.box,other.box)
        if self.rect:
            return line_box(other.a,other.b,self.box)-other.radius
        if other.rect:
            return line_box(self.a,self.b,other.box)-self.radius
        return segments(self.a,self.b,other.a,other.b)-self.radius-other.radius

    def contact(self,other):
        if not intersects(self.box,other.box) or self.gap(other)>EPS:
            return False
        # 圆孔内部没有铜。完全落在钻孔内的孤立对象不能借孔壁产生假连通。
        for via,item in ((self,other),(other,self)):
            center=tuple((a+b)/2 for a,b in zip(via.a,via.b))
            if via.hole and max(dist(center,p) for p,q in edges(item.box)) < via.hole-EPS:
                return False
        return True


def pad(item, label, active):
    key=item["id"]
    shape=item.get("shape") or []
    if item.get("special") or len(shape)<3:
        return None
    x,y=item["x"],item["y"]
    kind,w,h=shape[:3]
    rot=item.get("rot") or 0
    # 旋转 180 度后的焊盘可返回 -90.00000000000001。对负数取模会把尾差变成近 90 度。
    quarter=round(rot/90)
    if not isclose(rot,quarter*90,rel_tol=0,abs_tol=EPS):
        return None
    if quarter%2:
        w,h=h,w
    layer=item["layer"]
    if layer in active:
        layers=frozenset([layer])
    elif item.get("plated") and item.get("drill"):
        layers=frozenset(active)
    else:
        return None
    drill=item.get("drill")
    if drill and (len(drill)<2 or drill[0] not in ("ROUND","CIRCLE","ELLIPSE") or
                  (len(drill)>2 and drill[1]!=drill[2]) or not 0<drill[1]<min(w,h)):
        return None
    hole=drill[1]/2 if drill else 0
    args=(key,item["net"],layers)
    if kind=="RECT" and not any(shape[3:]):
        return Copper(*args,(x-w/2,y-h/2),(x+w/2,y+h/2),rect=True,pin=label,hole=hole)
    if kind in ("ROUND","ELLIPSE","CIRCLE") and w==h:
        return Copper(*args,(x,y),(x,y),w/2,pin=label,hole=hole)
    if kind in ("OVAL","OBLONG"):
        r=min(w,h)/2
        return Copper(*args,(x-w/2+r,y-h/2+r),(x+w/2-r,y+h/2-r),r,pin=label,hole=hole)
    return None


def shapes(board):
    active={l["id"] for l in board["layers"]}
    unsupported=[]
    items=[]
    if len(active)!=board["count"]:
        unsupported.append("启用铜层与板层数不一致")
    pads=[(p,c["ref"]+"."+p["n"]) for c in board["components"] for p in c["pads"]]
    pads.extend((p,"") for p in board["standalone"])
    if len(pads)!=board["padCount"]:
        unsupported.append("焊盘总数与逐件读取不符")
    for p,label in pads:
        obj=pad(p,label,active)
        if obj is None:
            unsupported.append("焊盘形状或层未知 "+(label or p["id"]))
        else:
            items.append(obj)
    for s in board["lines"]:
        if s["layer"] in active:
            items.append(Copper(s["id"],s["net"],frozenset([s["layer"]]),tuple(s["start"]),
                                tuple(s["end"]),s["width"]/2))
        else:
            unsupported.append("非活动铜层线段 "+s["id"])
    for v in board["vias"]:
        if v.get("blind") or v.get("type") not in (0,"THROUGH","Through","through",None):
            unsupported.append("跨层范围需确认 "+v["id"])
            continue
        a=v["x"],v["y"]
        items.append(Copper(v["id"],v["net"],frozenset(active),a,a,v["diameter"]/2,hole=v["hole"]/2))
    for f in board["fills"]:
        if f["layer"] not in active:
            continue
        rect=rectangle(f["source"])
        if rect is None or f["mode"]!=0:
            unsupported.append("非矩形实心铜区 "+f["id"])
            continue
        items.append(Copper(f["id"],f["net"],frozenset([f["layer"]]),rect[:2],rect[2:],rect=True))
    if any(v["layer"] in active for v in board["arcs"]+board["polylines"]):
        unsupported.append("含铜层圆弧或多段线，当前几何核验不完整")
    if board["pours"] or board["poured"]:
        unsupported.append("需独立验证动态覆铜的实际填充和极性")
    return items,unsupported


def connectivity(board,expected):
    objs,unknown=shapes(board)
    lookup={v.key:v for v in objs}
    check(len(lookup)==len(objs),"铜图元身份不唯一")
    roots={k:k for k in lookup}
    def find(k):
        while k!=roots[k]:
            roots[k]=roots[roots[k]]
            k=roots[k]
        return k
    shorts=[]
    broken=set()
    for a,b in combinations(objs,2):
        if not a.contact(b):
            continue
        if a.net!=b.net:
            r,s=a.box,b.box
            at=[(max(r[0],s[0])+min(r[2],s[2]))/2,(max(r[1],s[1])+min(r[3],s[3]))/2]
            shorts.append(dict(nets=[a.net,b.net],items=[a.pin or a.key,b.pin or b.key],
                               at=at,layers=sorted(a.layers&b.layers),gap=round(a.gap(b),6)))
            broken.update((a.net,b.net))
        elif a.net:
            roots[find(b.key)]=find(a.key)
    outputs={}
    for net,required in expected.items():
        if len(required)<2:
            continue
        groups={}
        for obj in objs:
            if obj.net==net and obj.pin:
                groups.setdefault(find(obj.key),[]).append(obj.pin)
        actual=[p for pins in groups.values() for p in pins]
        missing=sorted(set(required)-set(actual))
        ok=sorted(actual)==sorted(required) and len(groups)==1 and net not in broken and not unknown
        outputs[net]=dict(groups=sorted(sorted(v) for v in groups.values()),missing=missing,
                          shorted=net in broken,connected=ok)
    count=sum(v["connected"] for v in outputs.values())
    return dict(nets=outputs,shorts=shorts,unknown=unknown,matched=count,total=len(outputs),
                ok=bool(outputs) and count==len(outputs) and not shorts and not unknown)
