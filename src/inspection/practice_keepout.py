"""布线前后共用的晶振保护区。物理范围从实际封装和振荡器引脚重算，不抹掉参考地。"""
from dataclasses import replace
from src.eda.client import check, Refusal
from src.geometry.contact import Copper, shapes, rectangle
from src.pcb.actions import pins, xy
from src.pcb.practice_layout import bounds, finite

OWN = ("Y1", "C1", "C2", "R4")
CLOCK = ("XI", "XO")
PADS = {"U1.61":"XO", "U1.62":"XI", "C1.1":"XI", "C2.1":"XO", "R4.1":"XI", "R4.2":"XO",
        "Y1.1":"XI", "Y1.3":"XO", "Y1.2":"GND", "Y1.4":"GND", "C1.2":"GND","C2.2":"GND"}


def _envelope(values, margin):
    return [min(r[0] for r in values)-margin,min(r[1] for r in values)-margin,
            max(r[2] for r in values)+margin,max(r[3] for r in values)+margin]


def zone(positions, outlines, anchors, layers, *, margin_mil, neck_mil):
    """两个额外机械余量是明确的本次设计参数，不是通用制板阈值。"""
    try:
        check(finite(margin_mil) and finite(neck_mil) and margin_mil>0 and neck_mil>0,
              "必须显式指定晶体区域的有效余量")
        check(isinstance(layers,(list,tuple)) and 1 in layers and 2 in layers
              and len(set(layers))==len(layers) and all(type(i) is int for i in layers), "铜层清单不完整")
        check(set(anchors)==set(CLOCK) and all(len(p)==2 and all(map(finite,p)) for p in anchors.values()),
              "XI/XO 连接坐标不完整")
        boxes = [bounds(outlines[r],positions[r]) for r in OWN]
        area = _envelope(boxes,margin_mil)
        chip = bounds(outlines["U1"],positions["U1"])
        check(not (area[0]<chip[2] and chip[0]<area[2] and area[1]<chip[3] and chip[1]<area[3]),
              "晶体模块侵入主芯片机械范围")
        start = _envelope([[*p,*p] for p in anchors.values()],neck_mil)
        # 保护连接颈部，延伸至晶体模块最近的一边。避开另一侧的既有芯片引脚。
        neck = start.copy()
        for k in (0,1):
            if start[k+2]<area[k]:
                neck[k+2] = area[k]+neck_mil
            elif start[k]>area[k+2]:
                neck[k] = area[k+2]-neck_mil
        return dict(boxes=[area,neck], layers=list(layers), owners=list(OWN), allow=["XI","XO","GND"],
                    margin_mil=margin_mil,neck_mil=neck_mil,anchors=anchors,
                    origin="本机教学设计参数。覆盖振荡器、负载和反馈器件，随实际摆放重算。")
    except (KeyError,TypeError,ValueError,IndexError,ArithmeticError) as exc:
        raise Refusal("晶体保护区参数或器件不完整") from exc


def constraints(protection):
    """用于布局的器件排他区与布线的许可网是两种不同约束。"""
    return [dict(name="晶振保护区"+str(i),box=box,allow_refs=["U1",*OWN])
            for i,box in enumerate(protection["boxes"],1)]


def inspect(board, outlines, *, margin_mil, neck_mil):
    """传入已对同号焊盘逐孔展开的教学读数，检查非本时钟铜、过孔、焊盘和空网。"""
    try:
        check(board["unit"]=="mil" and len(board["frames"])==1,"缺少独立矩形板框")
        box = rectangle(board["frames"][0]["source"])
        check(box is not None, "只支持矩形教学板")
        material, unknown = shapes(board)
        check(not unknown and not board.get("keepouts"), "已有铜或原生区域尚未解析，不能据此判定")
        table = pins(board)
        check(len(table)==board["padCount"] and all(table[k]["net"]==v for k,v in PADS.items()),
              "晶体引脚、反馈、外壳地或实体焊盘身份不符")
        check({k for k,p in table.items() if p["net"] in CLOCK} ==
              {k for k,v in PADS.items() if v in CLOCK}, "时钟网上有未登记的引脚")
        parts={p["ref"]:p for p in board["components"]}
        check(len(parts)==len(board["components"]) and parts["U1"]["part"]=="TUSB8041",
              "仅对已核实的主控建立保护区")
        locations={k:[v["x"],v["y"],round(v["rot"])%360] for k,v in parts.items()}
        check(all(abs(v["rot"]-90*round(v["rot"]/90))<1e-7 for v in parts.values()), "器件存在非正交旋转")
        terminals={PADS[k]:xy(table[k]) for k in ("U1.61","U1.62")}
        layers=[v["id"]for v in board["layers"]]
        check(len(layers)==board["count"], "不完整的铜层读数")
        result=zone(locations,outlines,terminals,layers,margin_mil=margin_mil,neck_mil=neck_mil)
        problems=[]
        boxes=[]
        for i,rect in enumerate(result["boxes"]):
            check(box[0] <= rect[0] < rect[2] <= box[2] and box[1] <= rect[1] < rect[3] <= box[3],
                  "保护区超出板框")
            boxes.append(Copper("区"+str(i+1),"",frozenset(layers),rect[:2],rect[2:],rect=True))
        for ref in sorted(set(parts)-set(OWN)-{"U1"}):
            rect=bounds(outlines[ref],locations[ref])
            hull=Copper(ref,"",frozenset([1]),rect[:2],rect[2:],rect=True)
            if any(hull.gap(area)<=0 for area in boxes):
                problems.append(dict(kind="器件",ref=ref,at=locations[ref][:2]))
        for obj in material:
            if obj.net=="GND":
                continue
            if obj.net in CLOCK and not obj.hole:
                continue
            touching=[area.key for area in boxes if obj.gap(area)<=0]
            if touching:
                kind="焊盘" if obj.pin else "过孔" if obj.hole else "异网铜"
                problems.append(dict(kind=kind,ref=obj.pin or obj.key,net=obj.net,layers=sorted(obj.layers),
                                     zones=touching,at=list(obj.a),end=list(obj.b)))
        # 实际扇出可能暂时绕出矩形。沿两条时钟线再核对每个铜对象，不只检查器件区。
        slots=[]
        clocks=[q for q in material if q.net in CLOCK and not q.pin and not q.hole]
        for line in clocks:
            projected=replace(line,layers=frozenset(layers))
            for other in material:
                if other.net in (*CLOCK,"GND"):
                    continue
                separation=projected.gap(other)
                if separation < margin_mil:
                    slots.append(dict(clock=line.net,clock_at=list(line.a),clock_end=list(line.b),
                                      net=other.net,ref=other.pin or other.key,
                                      same_layer=bool(line.layers & other.layers),layers=sorted(other.layers),
                                      clearance_mil=round(separation,7)))
        slots.sort(key=lambda v:(v["clearance_mil"],v["net"],v["ref"]))
        result.update(issues=problems,path_issues=slots,clear=not problems and not slots,
                      clock_segments=len(clocks),
                      scope="本项目的几何隔离筛查。跨层投影相交不代表短路。地铜允许经过，参考连续性须另验。")
        return result
    except (KeyError,TypeError,ValueError,AttributeError,ArithmeticError,IndexError) as exc:
        raise Refusal("晶体禁区读数不完整") from exc
