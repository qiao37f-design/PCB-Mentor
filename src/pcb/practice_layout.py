"""分两级安排教学板。模块先决定拓扑与朝向，再让器件在模块内寻找可行位置。

坐标单位为 mil，候选由当前机电题面和物料提供，不从成品学习绝对坐标。
此处为封装包围框预筛，落板必须另验保护区、真实铜形、网表及原生 DRC。
"""
from collections import Counter, defaultdict
from itertools import combinations
from math import isfinite, fsum, dist

from src.eda.client import Refusal, check
from src.geometry.contact import box_pair


def finite(x):
    return type(x) in (int, float) and isfinite(x) and abs(x) < 1e7


def _box(row):
    check(isinstance(row, (list,tuple)) and len(row) == 4 and all(map(finite,row))
          and row[0] < row[2] and row[1] < row[3], "机械包围框不完整")
    return tuple(row)


def _pose(v):
    check(isinstance(v, (tuple,list)) and len(v) == 3 and all(map(finite,v))
          and v[2] in (0,90,180,270), "模块和器件仅支持正交朝向")
    return tuple(v)


def rotate(x, y, angle):
    check(angle in (0,90,180,270), "不支持的角度")
    return ((x,y), (-y,x), (-x,-y), (y,-x))[int(angle)//90]


def compose(origin, offset):
    x,y,rot = _pose(origin)
    a,b,t = _pose(offset)
    u,v = rotate(a,b,rot)
    return x+u,y+v,(t+rot)%360


def bounds(box, placement):
    left,bottom,right,top = _box(box)
    x,y,t = _pose(placement)
    a,b = rotate(left,bottom,t)
    u,v = rotate(right,top,t)
    return x+min(a,u), y+min(b,v), x+max(a,u), y+max(b,v)


def _inside(inner, outer):
    return (outer[0] <= inner[0] and outer[1] <= inner[1] and
            inner[2] <= outer[2] and inner[3] <= outer[3])


def _positive_overlap(a, b):
    return max(0,min(a[2],b[2])-max(a[0],b[0]))*max(0,min(a[3],b[3])-max(a[1],b[1]))


def _blocked(a, b, spacing):
    return bool(_positive_overlap(a,b) or box_pair(a,b)<spacing)


def _collect(board, frame, outlines, modules, overhang):
    frame = _box(frame)
    parts = {c["ref"]:c for c in board["components"]}
    check(0 < len(parts) == len(board["components"]) <= 256 and set(outlines)==set(parts),
          "位号必须唯一，每个器件都需要外形")
    check(set(overhang) <= set(parts), "未知外伸件")
    owners = {}
    byname = {}
    for m in modules:
        name = m["name"]
        check(type(name) is str and name.strip() and name not in byname and m["members"], "空模块或模块重名")
        check(type(m.get("locked",False)) is bool, "模块锁状态不明")
        check(0 < len(m["origins"]) <= 64, name+" 没有可用锚点或候选过多")
        for anchor in m["origins"]:
            _pose(anchor)
        _box(m["area"])
        for ref,rows in m["members"].items():
            check(ref in parts and ref not in owners, "重复分组或未知位号 "+ref)
            owners[ref]=name
            _box(outlines[ref])
            check(type(parts[ref]["locked"]) is bool, ref+" 缺少锁定状态")
            check(0 < len(rows) <= 256, ref+" 缺少器件候选或数量过多")
            for row in rows:
                check(isinstance(row,(tuple,list)) and len(row)==4 and finite(row[3]) and row[3]>=0,
                      ref+" 需要局部坐标、朝向及非负代价")
                _pose(row[:3])
            if ref in overhang:
                allowance=_box(overhang[ref])
                check(_inside(frame,allowance), "外伸区域必须包含原板框")
        byname[name]=m
    check(set(owners)==set(parts),"存在未分组器件")
    return parts,owners,byname


def _connections(parts, owners, weights):
    # 电源与地的扇出度很高，避免它们用重复端点淹没点到点的信号关系。
    producers=defaultdict(set)
    for ref,c in parts.items():
        for p in c["pads"]:
            if p["net"]:
                producers[p["net"]].add(owners[ref])
    relationships=Counter()
    for net,names in producers.items():
        w=weights.get(net,1.)
        check(finite(w) and w>=0,"网络权值无效")
        for a,b in combinations(sorted(names),2):
            relationships[a,b]+=w/max(1,len(names)-1)
    return relationships


def _rough(modules, relationships, beam):
    candidates=[(0.,{}, {})]
    for m in modules:
        name=m["name"]
        following=[]
        for score,anchors,areas in candidates:
            for origin in m["origins"]:
                box=bounds(m["area"],origin)
                # 模块预占区可以相交。最终的器件外形、锁定与敏感区不可冲突。
                extra=fsum(dist(origin[:2],a[:2])*relationships[tuple(sorted([name,k]))]
                           + _positive_overlap(box,areas[k])**.5 for k,a in anchors.items())
                following.append((score+extra,{**anchors,name:tuple(origin)},{**areas,name:box}))
        following.sort(key=lambda q:(q[0],tuple(q[1].values())))
        candidates=following[:beam]
    return candidates


def _detail(parts, modules, frame, boxes, blocks, extension, anchors, areas, spacing, steps):
    sequence=[]
    for module in modules:
        for ref,choices in module["members"].items():
            sequence.append((ref,module,sorted(choices,key=lambda r:r[3])))
    # 先锁定硬定位件，再填模块其余成员。若后续无解，退回上个仍有备选的位置。
    sequence.sort(key=lambda row:not (parts[row[0]]["locked"] or row[1].get("locked",False) or len(row[2])==1))
    placed, occupied = {},{}
    failures=[]
    attempts=Counter()
    counts=Counter()
    def solve(index):
        if index==len(sequence):
            return True
        ref,module,choices=sequence[index]
        group=module["name"]
        part=parts[ref]
        for row in choices:
            check(steps[0]>0,"局部尝试达到本次预算，未发出任何写入")
            steps[0]-=1
            attempts[ref]+=1
            target=compose(anchors[group],row[:3])
            box=bounds(boxes[ref],target)
            why=None
            if part["locked"] or module.get("locked",False):
                if (part["x"],part["y"],part["rot"]%360)!=target:
                    why="锁定状态"
            if not why and not _inside(box,areas[group]):
                why="模块边界"
            if not why and not _inside(box,extension.get(ref,frame)):
                why="板边或机械外伸范围"
            if not why:
                why=next((zone["name"] for zone in blocks if ref not in zone["allow_refs"]
                          and _blocked(box,zone["box"],spacing)),None)
            if not why:
                why=next((k for k,old in occupied.items() if _blocked(box,old,spacing)),None)
            if why:
                counts["conflicts"]+=1
                if len(failures)<100:
                    failures.append(dict(module=group,ref=ref,candidate=list(target),conflict=why))
                continue
            placed[ref],occupied[ref]=target,box
            if solve(index+1):
                return True
            del placed[ref],occupied[ref]
            counts["backtracks"]+=1
        return False
    success=solve(0)
    return dict(complete=success,positions={k:list(v)for k,v in placed.items()},conflicts=failures,
                conflict_count=counts["conflicts"],backtracks=counts["backtracks"],attempts=dict(attempts))


def arrange(board, frame, outlines, modules, *, blocks=(), overhang=None, weights=None,
            spacing=2., beam=16, budget=60_000):
    """不可行时返回空坐标集，只有全部器件可放置才返回提案。"""
    try:
        check(type(beam) is int and 0<beam<=128 and type(budget) is int and 0<budget<=500_000
              and finite(spacing) and spacing>=0, "模块选择上限或净距无效")
        check(type(modules) in (tuple,list) and modules, "必须先划分模块")
        extension={} if overhang is None else overhang
        parts,owners,_=_collect(board,frame,outlines,modules,extension)
        for zone in blocks:
            _box(zone["box"])
            check(zone["name"] and set(zone["allow_refs"])<=set(parts),"敏感区名称或许可清单不符")
        rel=_connections(parts,owners,{} if weights is None else weights)
        rough=_rough(modules,rel,beam)
        steps=[budget]
        rejected=[]
        for score,anchors,areas in rough:
            out=_detail(parts,modules,frame,outlines,blocks,extension,anchors,areas,spacing,steps)
            if out["complete"]:
                return dict(**out,anchors=anchors,areas=areas,modules=owners,
                            rough_cost=round(score,6),coarse_candidates=len(rough),
                            coarse_rejections=rejected,used=budget-steps[0])
            rejected.append(dict(anchors=anchors,conflicts=out["conflicts"][:6]))
        return dict(complete=False,positions={},coarse_rejections=rejected,used=budget-steps[0])
    except (KeyError, TypeError, ValueError, AttributeError, IndexError, ArithmeticError) as exc:
        raise Refusal("模块分组、机电坐标或候选配置缺失") from exc
