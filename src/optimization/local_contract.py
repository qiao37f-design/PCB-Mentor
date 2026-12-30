"""受控 STM32 课题的局部改版守卫。把允许的位移与新增铜、器件和晶体的实际边界绑定。"""
from copy import deepcopy
from math import isfinite

from src.eda.client import check
from src.geometry.contact import Copper, shapes
from src.inspection.controller import measure
from src.optimization.decoupling import propose
from src.optimization.gate import freeze
from src.pcb.actions import by_ref

PROTECTED = ("C8","C9","X1")
HSE = ("HSE_IN","HSE_OUT")


def _numeric(v):
    return type(v) in (int,float) and isfinite(v)


def contract(spec, bodies, board, margin, keepouts):
    check(_numeric(margin) and 0 < margin <= 2000, "请指定正的晶振保护余量，单位 mil")
    check(type(keepouts) in (list,tuple) and len(keepouts) <= 16, "局部机械保留区最多 16 个")
    groups = by_ref(board)
    check(len(groups)==len(board["components"]) and set(PROTECTED)<=set(groups)
          and all(ref in bodies for ref in PROTECTED), "缺少晶体模块或器件包络")
    left, bottom, right, top = spec["frame"]
    reserved=[]
    for box in keepouts:
        check(type(box) in (tuple,list) and len(box)==4 and all(map(_numeric,box))
              and left<=box[0]<box[2]<=right and bottom<=box[1]<box[3]<=top,
              "临时保留区必须明确、位于板内")
        reserved.append(list(box))
    check(len({tuple(b) for b in reserved})==len(reserved), "临时保留区重复")
    return dict(crystal_margin_mil=margin, reserved=sorted(reserved),
                clock_module=list(PROTECTED), protected=sorted(set(spec["protected"])|set(PROTECTED)),
                purpose="仅本次对比的附加设计要求，保留区约束移动件的本体和焊盘，不写入系统规则")


def _rect(key, box, layers):
    check(len(box)==4 and all(map(_numeric,box)) and box[0]<box[2] and box[1]<box[3],
          "器件外形或保留区无效 "+key)
    return Copper(key,"",layers,box[:2],box[2:],rect=True)


def _trial(board,bodies,target,step):
    trial=deepcopy(board)
    copied=dict(bodies)
    part=by_ref(trial)[target]
    part["y"]+=step
    for pad in part["pads"]:
        pad["y"]+=step
    x,y,u,v=bodies[target]
    copied[target]=[x,y+step,u,v+step]
    return trial,copied


def _objects(board, bodies, target):
    active=frozenset(z["id"] for z in board["layers"])
    check(active=={1,2}, "只支持已验证的两层主控样板")
    raw, unknown=shapes(board)
    check(not unknown, "时钟邻域有未知铜图元，停止")
    # 观察窗扩展到器件本体、引脚、过孔以及实际线段。地铜维持原有连接。
    protected=[_rect(ref,bodies[ref],active) for ref in PROTECTED]
    moving=[_rect(target,bodies[target],active)]
    for obj in raw:
        ref = obj.pin.split(".")[0] if obj.pin else None
        if ref==target:
            moving.append(obj)
        if ref in PROTECTED or obj.net in HSE:
            protected.append(obj)
    check(len(moving)==3 and set(HSE)<={o.net for o in protected},
          "目标焊盘或晶体网络不完整")
    return active,moving,protected


def check_guard(board,bodies,target,guard):
    layers, movable, oscillator = _objects(board,bodies,target)
    margin=guard["crystal_margin_mil"]
    nearest=min((v.gap(p),v.pin or target,p.pin or p.key) for v in movable for p in oscillator)
    check(nearest[0] >= margin, "移动会侵入晶振保护余量 "+str(nearest[2]))
    for i,box in enumerate(guard["reserved"],1):
        region=_rect(str(i),box,layers)
        check(all(v.gap(region)>0 for v in movable), "移动件进入临时保留区 "+str(i))
    return dict(minimum_mil=round(nearest[0],6),item=nearest[1],clock_object=nearest[2],
                protected_shapes=len(oscillator),reserved=len(guard["reserved"]))


def _limit(board,bodies,target,guard,cap):
    check(type(cap) is int and 0 < cap <= 220,"位移上限需为 1 到 220 的整数 mil")
    layers,movable,fixed=_objects(board,bodies,target)
    reserves=[_rect(str(i),box,layers) for i,box in enumerate(guard["reserved"],1)]

    def blocked(start,end):
        for item in movable:
            x,y,u,v=item.box
            # 沿同一轴平移，连续扫过的矩形恰为起止两位置的包络。圆形焊盘保持原有保守外包。
            sweep=_rect(target,[x,y+start,u,v+end],layers)
            for i,zone in enumerate(reserves,1):
                if sweep.gap(zone)<=0:
                    return dict(reason="临时保留区",index=i)
            for other in fixed:
                if sweep.gap(other)<guard["crystal_margin_mil"]:
                    return dict(reason="晶振保护余量",object=other.pin or other.key)
        return None

    # 末端可放置不代表途中可通过。只对从原位到候选的连续扫掠作二分。
    if not blocked(0,cap):
        return cap,None
    low,high=0,cap
    while high-low>1:
        mid=(low+high)//2
        if blocked(0,mid):
            high=mid
        else:
            low=mid
    reason=blocked(low,high)
    check(reason is not None,"连续扫掠边界未能复核")
    return low,dict(reason,first_blocked_mil=high)


def preview(board,spec,bodies,contours,intent,guard):
    facts=measure(board,spec)
    pairs=facts["pairs"]
    target=max(pairs,key=lambda k:pairs[k]["total_mm"])
    check(target==intent["target"] and target==spec["expected"]["target"],"提案与实测最长的去耦支路不符")
    check(not by_ref(board)[target]["locked"],"目标已锁定 "+target)
    initial=check_guard(board,bodies,target,guard)
    ceiling,boundary=_limit(board,bodies,target,guard,intent["limit_mil"])
    check(ceiling>0,"保留区没有留下可用的移动空间")
    planned=propose(board,spec,bodies,contours,ceiling)
    chosen=planned["chosen"]
    check(chosen, "无候选同时满足几何、锁定和两端缩短")
    test,shapes2=_trial(board,bodies,target,chosen["dy_mil"])
    after=check_guard(test,shapes2,target,guard)
    return dict(target=target, requested_mil=intent["limit_mil"], limit_mil=ceiling,
                dy_mil=chosen["dy_mil"], clipped_by=boundary, operations=chosen["ops"],
                candidate_count=len(planned["options"]),original_mm=pairs[target]["total_mm"],
                predicted_mm=chosen["predicted_mm"],reduction_mm=chosen["reduction_mm"],
                clock_before=initial,clock_after=after,guard=guard)


def recheck(before,after,old_bodies,new_bodies,approved):
    """在原有回滚决定之前运行，失败时仍走旧的备份复验路径。"""
    guard,target=approved["guard"],approved["target"]
    original,changed=by_ref(before),by_ref(after)
    for ref in guard["protected"]:
        check(freeze(original[ref])==freeze(changed[ref]) and freeze(old_bodies[ref])==freeze(new_bodies[ref]),
              "保护器件或封装边界变化 "+ref)
    check(freeze(changed[target]["x"])==freeze(original[target]["x"]) and
          freeze(changed[target]["y"]-original[target]["y"])==approved["dy_mil"],"实际位置不匹配")
    actual=check_guard(after,new_bodies,target,guard)
    check(freeze(actual)==freeze(approved["clock_after"]), "重开后的晶振净距与授权预演不符")
    return actual
