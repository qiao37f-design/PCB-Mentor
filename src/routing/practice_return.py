"""给专用地参考区选择接地过孔。只输出建议，不移动已布线的铜或推定载流能力。"""
from math import dist, ceil

from src.eda.client import check, Refusal
from src.geometry.contact import Copper, box_pair
from src.pcb.actions import line, MIL
from src.routing.local_geometry import matrix, number
from src.routing.practice_geometry import Field, kind


def _plate(field, shapes, layer, ground, board, edge):
    """为避免把只有边框的铺铜当成完整地，只接受明确几何的独立矩形填充。"""
    from src.routing.practice_search import groups
    _,gap=matrix(board)
    copper="Fill Region/Teardrop"
    targets=[]
    x0,y0,x1,y1=field.frame
    check(0<len(shapes)<=1000 and number(edge) and edge>=0, "地参考区域或边缘参数无效")
    required=gap(copper,"Board Outline")+edge
    for i,box in enumerate(shapes):
        check(len(box)==4 and all(map(number, box)) and x0+required<=box[0]<box[2]<=x1-required
              and y0+required<=box[1]<box[3]<=y1-required, "区域越界或靠近板边")
        targets.append(Copper(f"地块{i}",ground,frozenset([layer]),tuple(box[:2]),tuple(box[2:]),rect=True))
    check(len(groups(targets))==1,"参考铜存在孤岛")
    through=hits=0
    smallest=None
    for obj in field.original:
        if layer not in obj.layers:
            continue
        if obj.net==ground:
            if obj.hole:
                through+=1
                hits+=int(any(p.contact(obj) for p in targets))
            continue
        covered=field.cover.get(obj.pin,obj)
        pairs=[(covered,kind(covered))]
        if obj.hole:
            pairs.append((field.drill(obj),"Hole"))
        for region,role in pairs:
            req=gap(copper,role)+edge
            for block in targets:
                if box_pair(region.box,block.box)>req+10:
                    continue
                margin=block.gap(region)-req
                check(margin>=0, "接地参考区侵入异网净距 "+str(region.pin or region.key))
                if smallest is None or margin<smallest:
                    smallest=margin
    check(through and hits==through, "接地孔尚未全部触及参考区域")
    return targets,dict(anchors=hits,margin_mil=smallest,tiles=len(targets),layer=layer)


def _point(v):
    return (v["x"],v["y"])


def _nearest(signals, ground):
    return [dict(net=s["net"],at=list(_point(s)),nearest_mm=round(MIL*min(
        dist(_point(s),g) for g in ground),6)) for s in signals]


def _extra_via(field, pt, name, ground, regions, masks):
    obj=Copper(name,ground,field.active,pt,pt,field.rule["diameter"]/2,hole=field.rule["hole"]/2)
    if field.problem(obj) or any(obj.gap(v)<=0 for v in masks):
        return None
    if not any(v.contact(obj) for v in regions):
        return None
    # 过孔不能插入旧铜中间诱发编辑器拆线。已有过孔应复用或留够同网钻孔距离。
    for other in field.nearby(obj):
        if other.net==ground and kind(other)=="Track" and obj.gap(other)<.5:
            return None
    return obj


def _candidate_points(at, pitch, radius):
    m=ceil(radius/pitch)
    x,y=at
    choices=[]
    for i in range(-m,m+1):
        for j in range(-m,m+1):
            p=(round(x+i*pitch,6),round(y+j*pitch,6))
            delta=dist(at,p)
            if 0<delta<=radius:
                choices.append((delta,p))
    return sorted(choices)


def propose(board, nets, *, ground, reference_layer, boxes, signal_names, target_mil,
            max_added=24,pitch=5., edge=.1, exclusion=(), thermal_pad=None):
    """target_mil 是本轮几何目标。过孔数与最近地孔属于风险线索，不能据此断言回流合格。"""
    try:
        field=Field(board,nets,None,())
        check(type(ground) is str and ground in nets and type(reference_layer) is int and
              reference_layer in set(field.layers)-{1,2} and type(signal_names) in (list,tuple)
              and signal_names and len(set(signal_names))==len(signal_names)
              and set(signal_names)<=set(nets)-{ground}, "地网、参考层或目标信号无效")
        check(type(max_added) is int and 1<=max_added<=128 and number(pitch) and number(target_mil)
              and 1<=pitch<=target_mil<=300 and target_mil/pitch<=40, "接地过孔目标或预算无效")
        check(all(s["net"]==ground for s in board["lines"] if s["layer"]==reference_layer),
              "只支持专用地参考层，不能覆盖原信号")
        check(not any(v["net"]==ground and v["locked"] for v in board["lines"]+board["vias"]),
              "已有地铜锁定")
        areas,stats=_plate(field,boxes,reference_layer,ground,board,edge)
        masks=[]
        for i,r in enumerate(exclusion):
            check(len(r)==4 and all(map(number,r)) and r[0]<r[2] and r[1]<r[3],"禁止打孔区无效")
            masks.append(Copper(f"禁止打孔{i}","",field.active,r[:2],r[2:],rect=True))
        signals=[v for v in board["vias"] if v["net"] in signal_names]
        anchors=[_point(v) for v in board["vias"] if v["net"]==ground]
        check(anchors, "缺少已有回流过孔")
        before=_nearest(signals,anchors)
        added,ops=[],[]
        def accept(obj):
            field.add(obj)
            added.append(obj.a)
            ops.append(dict(kind="via",net=ground,at=list(obj.a),hole=field.rule["hole"],
                            diameter=field.rule["diameter"]))
        if thermal_pad:
            pad,=[v for v in field.original if v.pin==thermal_pad and v.net==ground]
            check(pad.rect and pad.layers==frozenset([1]) and not pad.hole,"需要顶层矩形接地裸焊盘")
            cx,cy=((a+b)/2 for a,b in zip(pad.a,pad.b))
            for dx,dy in ((0,1),(1,0),(-1,0),(0,-1)):
                if len(added)>=max_added:
                    break
                half=(pad.b[0]-cx if dx else pad.b[1]-cy)
                check(half>field.width,"热焊盘过小")
                done=False
                # 只在裸焊盘外围寻找位置，严禁在焊盘内打孔。
                for off in sorted(range(-100,101,2),key=abs):
                    if abs(off)>half*.72:
                        continue
                    for extra in [19.5,20,18.7,21,21.9,22,22.4,24,26,28,30]:
                        def at(t):
                            return round(cx+dx*t+dy*off,2),round(cy+dy*t+dx*off,2)
                        pt=at(half+extra)
                        if any(dist(pt,k)<40 for k in anchors+added):
                            continue
                        obj=_extra_via(field,pt,"散热"+str(len(added)),ground,areas,masks)
                        if not obj:
                            continue
                        lead=Copper("焊盘引出"+str(len(added)),ground,frozenset([1]),at(half-9),pt,field.width/2)
                        if field.problem(lead) or any(v.net==ground and kind(v)=="Track" and v.gap(lead)<=0
                                                     for v in field.nearby(lead)):
                            continue
                        if not lead.contact(pad) or not lead.contact(obj):
                            continue
                        accept(obj)
                        field.add(lead)
                        ops.append(line(ground,lead.a,lead.b,field.width))
                        done=True
                        break
                    if done:
                        break
        thermal=len(added)
        tried=set()
        while len(added)<max_added:
            unmet=[(_point(v),min(dist(_point(v),p) for p in anchors+added)) for v in signals]
            unmet=[(pt,rad) for pt,rad in unmet if rad>target_mil and pt not in tried]
            if not unmet:
                break
            at,old=max(unmet,key=lambda row:(row[1],row[0]))
            tried.add(at)
            best=None
            for delta,pt in _candidate_points(at,pitch,target_mil):
                affected=sum(dist(pt,pos)<=target_mil for pos,_ in unmet)
                score=(-affected,delta,pt)
                if best and score>=best[0]:
                    continue
                obj=_extra_via(field,pt,"回流"+str(len(added)),ground,areas,masks)
                if obj:
                    best=score,obj
            if best:
                accept(best[1])
        after=_nearest(signals,anchors+added)
        return dict(ops=ops,before=before,after=after,added=len(added),thermal=thermal,
                    unresolved=[v for v in after if v["nearest_mm"]>round(target_mil*MIL,6)],
                    target_mil=target_mil,ground=ground,reference=stats,
                    scope="只有指定接地参考面已生成并独立核验后，新孔才可计入回流。未模拟阻抗、温升与电流。")
    except (ValueError,TypeError,KeyError,IndexError,AttributeError,ArithmeticError) as exc:
        raise Refusal("无法核对过孔或参考铜几何") from exc
