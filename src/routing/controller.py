"""主控模板。机械基准固定，按实测焊盘构造短分支，计划、实写和重开分别核对。"""
from src.eda.client import check
from src.pcb.actions import pins,xy,line,via,rules,validate,policy
from .acquisition import preview
from .clearance import validate_copper

GROUND_BOX=[383,-1390,1600,-205]


def tracks(board):
    p=pins(board)
    def x(k):
        return p[k]["x"]
    def y(k):
        return p[k]["y"]
    ops=[]
    rule=rules(board)
    def chain(net,*seq,width=8,layer=1):
        points=[]
        for at in seq:
            if isinstance(at,str):
                check(p[at]["net"]==net,"焊盘网络变化 "+at)
                at=xy(p[at])
            points.append([round(v,6) for v in at])
        for a,b in zip(points,points[1:]):
            dx,dy=(abs(a[i]-b[i]) for i in range(2))
            check(dx<1e-6 or dy<1e-6 or abs(dx-dy)<1e-6,f"非正交或 45 度走线 {a} {b}")
            if max(dx,dy)>1e-6:
                ops.append(line(net,a,b,width,layer))
    def earth(start,at):
        chain("GND",start,at)
        ops.append(via("GND",at,rule))
    # 先处理晶体两路和负载。顶层独立出线，底层在整个振荡器下方保留完整地铜。
    for net,pin,crystal,cap,branch in (("HSE_IN","U1.5","X1.1","C8.1",820),
                                        ("HSE_OUT","U1.6","X1.2","C9.1",840)):
        chain(net,pin,(branch,y(pin)),(branch-abs(y(pin)-y(crystal)),y(crystal)),
              crystal,(x(cap)+abs(y(cap)-y(crystal)),y(crystal)),cap,width=6)
    earth("C8.2",(430,y("C8.2")))
    earth("C9.2",(430,y("C9.2")))
    chain("NRST","U1.7",(845,y("U1.7")),(800,y("U1.7")-45),
          (800,y("C7.1")+800-x("C7.1")),"C7.1",width=6)
    earth("C7.2",(638,y("C7.2")))
    # 模拟电源走电容正端，VSSA 与两个地脚同时通过底层实心铜区连接。
    chain("GND","U1.8",(850,y("U1.8")),(823,y("U1.8")-27),(823,-851),
          (823,-890),(x("C5.2"),-890-x("C5.2")+823),"C5.2")
    ops.append(via("GND",(823,-851),rule))
    chain("VDD33","U1.9",(862,y("U1.9")),(846,y("U1.9")-16),(846,-865),
          (x("C5.1"),-865-x("C5.1")+846),"C5.1",(x("C5.1"),-1016),
          (x("C5.1")+y("C6.1")+1016,y("C6.1")),"C6.1")
    earth("C6.2",(670,y("C6.2")))
    # 两个启动脚均经 10 kΩ 接地，默认从用户 Flash 启动。
    chain("BOOT0","U1.44",(x("U1.44"),-435),(x("U1.44")+435+y("R1.1"),y("R1.1")),"R1.1",width=6)
    earth("R1.2",(1167,y("R1.2")))
    chain("BOOT1","U1.20",(x("U1.20"),y("R2.1")+x("U1.20")-x("R2.1")),"R2.1",width=6)
    earth("R2.2",(x("R2.2"),-1096))
    # SWD 的 VTREF 仅作电平参考。保留 J1 两个数字信号的独立顶层路径。
    chain("SWCLK","U1.37",(x("U1.37"),-543),(x("U1.37")+543+y("J1.4"),y("J1.4")),"J1.4",width=6)
    chain("SWDIO","U1.34",(1268,y("U1.34")),(1268+y("U1.34")-y("J1.2"),y("J1.2")),"J1.2",width=6)
    chain("GND","J1.3",(1550,y("J1.3")),layer=2,width=12)
    # 三组数字供电先扇出再平行直达对应电容。C1 末两段保留作受限改版对象。
    for net,pin,cap in (("VDD33","U1.24","C1.1"),("GND","U1.23","C1.2")):
        joint=(x(cap),-974-abs(x(cap)-x(pin)))
        chain(net,pin,(x(pin),-974),joint,cap)
        if net=="VDD33":
            chain(net,joint,(1260,joint[1]),(1260+y("J1.1")-joint[1],y("J1.1")),"J1.1")
        else:
            earth((x(pin),-974),(1118,-974))
    for net,a,b in (("VDD33","U1.36","C2.1"),("GND","U1.35","C2.2")):
        chain(net,a,(1280,y(a)),(1280+abs(y(a)-y(b)),y(b)),b)
    earth("C2.2",(1430,y("C2.2")))
    for net,a,b in (("VDD33","U1.48","C3.1"),("GND","U1.47","C3.2")):
        chain(net,a,(x(a),-523),(x(b),-523+abs(x(a)-x(b))),b)
    earth("C3.2",(x("C3.2"),-361))
    # 供电树避开高速晶体窗口，所有电源焊盘均要在真实重开后复查。
    chain("VDD33","J2.1",(x("J2.1"),-233),(x("J2.1")+40,-193),
          (x("C4.1")-58,-193),(x("C4.1"),-251),"C4.1",(x("C4.1"),-410),
          (x("C4.1")+118,-528),(x("C10.1")-528-y("C10.1"),-528),"C10.1",width=12)
    earth("C4.2",(664,y("C4.2")))
    earth("C10.2",(x("C10.2"),-447))
    chain("VDD33","C10.1",(x("C10.1"),y("U1.1")+855-x("C10.1")),(855,y("U1.1")),"U1.1")
    left=(x("U1.48"),y("U1.1"))
    right=(x("U1.24"),y("U1.36"))
    lower=(x("U1.24"),y("U1.9"))
    chain("VDD33","U1.1",left,right,"U1.36",width=12)
    chain("VDD33",left,"U1.48",width=12)
    chain("VDD33","U1.9",lower,width=12)
    chain("VDD33","U1.24",lower,right,width=12)
    ops.append(dict(kind="fill",net="GND",layer=2,box=GROUND_BOX,width=0))
    return ops


def plan(board,spec):
    check(not any(board[k] for k in ("lines","vias","fills","arcs","pours","poured","keepouts")),
          "仅接受空白机械基准，不重放布线")
    ops=tracks(board)
    access=policy(board,nets=spec["nets"],kinds=["line","via","fill"],init=True)
    validate(board,ops,access)
    simulated=preview(board,ops)
    validate_copper(simulated,spec)
    return ops,access
