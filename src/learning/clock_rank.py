"""无源晶体局部布局评分。调用方先检查器件冲突、禁区与电气约束，低分优先。"""
from itertools import combinations
from math import dist, hypot, isfinite


FEATURES = ("center", "oscillator", "loads", "feedback", "tree", "tree_balance",
            "crossings", "occlusion", "clearance", "interleaving", "load_span", "max_leg")
VERSION = "clock-pair-v1"


def _vector(values, count):
    if not isinstance(values, (tuple, list)) or len(values) != count or not all(
            type(x) in (int, float) and isfinite(x) for x in values):
        raise ValueError("坐标、包围框或模型参数不完整")
    return tuple(values)


def _tree(points):
    # 四点最小生成树仅是廉价估计，不参与训练标签的计算。
    edges = sorted((dist(a,b), i,j) for (i,a),(j,b) in combinations(enumerate(points),2))
    components = list(range(4))
    length = 0
    for size,i,j in edges:
        left,right = components[i],components[j]
        if left != right:
            length += size
            components = [left if v==right else v for v in components]
    return length


def _orientation(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])


def _cross(a,b,c,d):
    return (_orientation(a,b,c)*_orientation(a,b,d)<0 and
            _orientation(c,d,a)*_orientation(c,d,b)<0)


def _cuts(a,b,box):
    lo,hi = 0.,1.
    for k in (0,1):
        step = b[k]-a[k]
        if step == 0:
            if not box[k] <= a[k] <= box[k+2]:
                return False
            continue
        x,y = (box[k]-a[k])/step, (box[k+2]-a[k])/step
        lo,hi = max(lo,min(x,y)), min(hi,max(x,y))
    return lo <= hi


def feature(xi, xo, y1, y3, c1, c2, r1, r2, obstacles=()):
    """同一单位的实际旋转后坐标。C、R 仅传信号端，障碍为已含退让的闭合矩形。"""
    points = [_vector(p,2) for p in (xi,xo,y1,y3,c1,c2,r1,r2)]
    if len(set(points)) != 8:
        raise ValueError("时钟模块信号端点重合")
    boxes = [_vector(b,4) for b in obstacles]
    if any(x>=u or y>=v for x,y,u,v in boxes):
        raise ValueError("障碍坐标应从左下至右上")
    xi,xo,y1,y3,c1,c2,r1,r2 = points
    pitch = dist(xi,xo)
    left,right = points[::2],points[1::2]
    a,b = _tree(left)/pitch, _tree(right)/pitch
    legs = [(p,y1) for p in (xi,c1,r1)] + [(p,y3) for p in (xo,c2,r2)]
    lengths = [dist(p,q)/pitch for p,q in legs]
    center = hypot(xi[0]+xo[0]-y1[0]-y3[0],xi[1]+xo[1]-y1[1]-y3[1])/(2*pitch)
    crossings = sum(_cross(p,q,r,s) for p,q in legs[:3] for r,s in legs[3:])
    blocked = sum(_cuts(p,q,box) for p,q in legs for box in boxes)
    nearest = min(dist(p,q) for p in left for q in right)/pitch
    # 端点的交错程度在任意等比缩放、旋转或镜像后保持不变。
    mix = sum(dist(p,q) < dist(p,own) for p,own,other in
              ((xi,y1,right),(xo,y3,left),(c1,y1,right),(c2,y3,left),(r1,y1,right),(r2,y3,left))
              for q in other)
    result = (center, lengths[0]+lengths[3], lengths[1]+lengths[4], lengths[2]+lengths[5],
              a+b,abs(a-b),crossings,blocked,1/(nearest+.1),mix,dist(c1,c2)/pitch,max(lengths))
    return _vector(result,len(FEATURES))


def score(weights, xi, xo, y1, y3, c1, c2, r1, r2, obstacles=()):
    """仅应用显式传入的候选权重，不读取文件、不产生硬规则通过结论。"""
    w = _vector(weights,len(FEATURES))
    values = feature(xi,xo,y1,y3,c1,c2,r1,r2,obstacles)
    prediction = sum(x*y for x,y in zip(w,values))
    if not isfinite(prediction):
        raise ValueError("时钟候选评分非有限值")
    return round(prediction,9)
