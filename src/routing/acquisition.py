"""采集模块的布线模板。坐标是本案例输入，按实际焊盘与现有设计规则复核。"""
from src.eda.client import check
from src.pcb.actions import pins,xy,line,via,rules
from src.geometry.contact import connectivity,shapes
from itertools import combinations

# 参考岛覆盖主控至时钟上拉端的整段信号。为异网通孔让位，避免把实心填充当成自动避让的覆铜。
GROUND=(345,-1070,1580,-460)
SLOT=(1190,-603,1270,-525)
POWER_VIAS=[(1053,-700),(1420,-800),(510,-255),(1360,-422)]


def boxes(missing):
    x0,y0,x1,y1=GROUND
    holes=[(x-32,y-32,x+32,y+32) for x,y in POWER_VIAS if y0<y<y1]
    if missing:
        holes.append(SLOT)
    # 竖向分片，仅在相邻铜区边缘重合。开口两端仍连在同一地平面。
    start=x0
    result=[]
    for a,b,c,d in sorted(holes):
        check(start<a<c<x1 and y0<b<d<y1,"参考铜避让区重合")
        result.extend([[start,y0,a,y1],[a,y0,c,b],[a,d,c,y1]])
        start=c
    result.append([start,y0,x1,y1])
    return result


def tracks(board,power=16):
    p=pins(board)
    check(all(round(p[k]["y"],1)==y for k,y in
              [("U1.10",-660.6),("J3.1",-560.6),("R2.2",-660.6)]),"引脚朝向变化")
    rule=rules(board)
    ops=[]
    def chain(net,*labels,layer=1,width=6):
        points=[]
        for key in labels:
            if isinstance(key,str):
                check(p[key]["net"]==net,"网络不符 "+key)
                key=xy(p[key])
            points.append(key)
        for a,b in zip(points,points[1:]):
            dx,dy=(abs(a[i]-b[i]) for i in range(2))
            check(dx<.001 or dy<.001 or abs(dx-dy)<.001,f"非正交或 45 度路径 {a} {b}")
            ops.append(line(net,a,b,width,layer))
    chain("SCL","U1.10",(1025,-660.6),(1125,-560.6),"R1.2","J3.1")
    chain("SDA","U1.9",(1040,-680.3),(1059.7,-660.6),"R2.2","J3.2")
    chain("AIN0","U1.4",(785,-719.7),(754.7,-750),"J2.1")
    chain("AIN1","U1.5",(780,-739.4),(669.4,-850),"J2.2")
    chain("AIN3","U1.7",(1040,-719.7),(1440,-1119.7),"J4.2")
    chain("AIN2","U1.6",(1025,-739.4),(1340,-1054.4),"J4.1")
    chain("ALERT","U1.2",(725,-680.3),(510,-465.3),"R3.2",(269.7,-379.7),"J5.1")
    for seq in [("J1.2",(940,-510)),("J5.2",(295,-420),(405,-530)),
                ("U1.1",(765,-660.6),(765,-610)),("U1.3",(700,-700)),("C1.2",(1200,-700))]:
        chain("GND",*seq,width=8)
        ops.append(via("GND",seq[-1],rule))
    for pin,pt in zip(("U1.8","R2.1","R3.1","R1.1"),POWER_VIAS,strict=True):
        chain("VCC",pin,pt,width=8)
        ops.append(via("VCC",pt,rule))
    chain("VCC",POWER_VIAS[0],"C1.1",width=8)
    # 电源树走指定内层。内层编号表明逻辑分配，无法证明物理介质或阻抗。
    for seq in [("J1.1",(840,-255),(840,-422),(840,-700),POWER_VIAS[0],(1150,-700),(1250,-800),POWER_VIAS[1]),
                (POWER_VIAS[2],(840,-255)),((840,-422),POWER_VIAS[3])]:
        chain("VCC",*seq,layer=power,width=10)
    return ops


def preview(board,ops):
    fake=dict(board,lines=[],fills=[],vias=[])
    for i,o in enumerate(ops):
        row=dict(o,id="plan"+str(i))
        if o["kind"]=="via":
            fake["vias"].append(dict(row,x=o["at"][0],y=o["at"][1]))
        elif o["kind"]=="fill":
            x,y,u,v=o["box"]
            fake["fills"].append(dict(row,mode=0,source=[x,y,"L",u,y,u,v,x,v,x,y]))
        else:
            fake["lines"].append(row)
    return fake


def plan(board,spec,missing):
    from src.inspection.stack import sample_layers,route_policy
    count=spec["expected"]["layers"]
    order=sample_layers(board,count)
    ops=tracks(board,order[-2])
    ops.extend(dict(kind="fill",net="GND",box=b,layer=15,width=0) for b in boxes(missing))
    board2=preview(board,ops)
    if count!=4:
        route_policy(board2,count)
    network=connectivity(board2,spec["nets"])
    check(network["ok"],"预检未布通 "+str(network["shorts"][:3])+" "+str(network["unknown"][:2])+
          str([k for k,v in network["nets"].items() if not v["connected"]]))
    objs,_=shapes(board2)
    rule=rules(board)
    vias={v["id"] for v in board2["vias"]}
    tracks_by_id={t["id"] for t in board2["lines"]}
    for a,b in combinations(objs,2):
        if a.net==b.net:
            continue
        threshold=rule["pad_clearance"] if a.pin or b.pin else rule["clearance"]
        if {a.key,b.key}&vias and {a.key,b.key}&tracks_by_id:
            threshold=rule["via_clearance"]
        gap=a.gap(b)
        check(gap>=threshold-1e-6,f"{a.net} {a.a} 与 {b.net} {b.a} 间距 {gap:g} 小于 {threshold:g} mil")
    return ops
