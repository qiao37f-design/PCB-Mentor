"""参考连续性只检查有实际内层铜图支撑的投影。不了解叠层时不将其记作合格。"""
from collections import Counter
from itertools import pairwise
from zipfile import ZipFile
from pathlib import Path
import math
import re
import hashlib
from src.eda.client import load,check,plain,Refusal
from src.geometry.contact import rectangle,shapes
from src.pcb.actions import pins,xy,MIL

SAMPLE_ORDER=[1,15,16,2]
MONITOR=("U1.10","R1.2")


def gerber_rectangles(text,layer="InnerLayer1"):
    """只支持本版公制、绝对坐标、正片、无转换、单轮廓矩形的指定铜图。"""
    check(layer in ("InnerLayer1","BottomLayer") and f"G04 Layer: {layer}*" in text and "%FSLAX45Y45*%" in text and
          "%MOMM*%" in text and text.strip().endswith("M02*"),"内层铜图缺失、单位或坐标制不符")
    check(not any(tag in text for tag in ("%LPC","%LM","%LR","%LS","%SR","%MOI","%OF","%IPNEG")),
          "铜图负片或变换不支持")
    pairs=re.findall(r"G36\*(.*?)G37\*",text,re.S)
    check(pairs and len(pairs)==text.count("G36*")==text.count("G37*"),"铜区轮廓不完整")
    result=[]
    for group in pairs:
        coords=[]
        for s in group.strip().splitlines():
            m=re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D0([12])\*",s.strip())
            check(m and m[3]==("2" if not coords else "1"),"不支持的内层轮廓")
            coords.append((int(m[1])/2540,int(m[2])/2540))
        check(len(coords)==5 and coords[0]==coords[-1] and len(set(coords))==4 and
              all((a==c) != (b==d) for (a,b),(c,d) in pairwise(coords)),"内层不是闭合矩形")
        x,y=zip(*coords)
        result.append([min(x),min(y),max(x),max(y)])
    return result


def evidence(root):
    archive=plain(Path(root)/"gerber.zip")
    checksum=hashlib.sha256(archive.read_bytes()).hexdigest()
    check(load(root/"export.json")["sha256"]==checksum,"导出文件校验不符")
    with ZipFile(archive) as z:
        names=["Gerber_TopLayer.GTL","Gerber_InnerLayer1.G1","Gerber_InnerLayer2.G2","Gerber_BottomLayer.GBL"]
        check(all(z.namelist().count(s)==1 for s in names),"四份导出铜层不齐")
        check("G04 Layer: InnerLayer2*" in z.read(names[2]).decode("ascii"),"第二内层身份不符")
        inner=z.read(names[1])
        rects=gerber_rectangles(inner.decode("ascii"))
    return dict(copper_files=names,boxes_mil=rects,archive_sha256=checksum,
                g1_sha256=hashlib.sha256(inner).hexdigest(),order=SAMPLE_ORDER,
                basis="本案例明示铜层顺序、编辑器启用层名与四份导出铜图互证")


def interval(a,b,box):
    """计算线段落在闭矩形内的参数范围，平行和端点相切单独处理。"""
    lo,hi=0.,1.
    for start,stop,left,right in zip(a,b,box[:2],box[2:],strict=True):
        step=stop-start
        if abs(step)<1e-10:
            if start<left or start>right:
                return None
        else:
            x,y=sorted(((left-start)/step,(right-start)/step))
            lo,hi=max(lo,x),min(hi,y)
        if lo>hi:
            return None
    return lo,hi


def gaps(a,b,boxes):
    uncovered=[]
    end=0.
    def point(t):
        return [round(x+(y-x)*t,6) for x,y in zip(a,b)]
    for first,last in sorted(p for r in boxes if (p:=interval(a,b,r)) is not None):
        if first>end+1e-9:
            uncovered.append([point(end),point(first)])
        end=max(end,last)
    if end<1-1e-9:
        uncovered.append([point(end),point(1)])
    return uncovered


def anchor(board):
    copper,unsupported=shapes(board)
    check(not unsupported,"存在未知铜几何")
    ground=[v for v in copper if v.net=="GND"]
    needed={r["id"] for r in board["fills"] if r["layer"]==15}
    reached={v.key for v in ground if v.pin=="U1.3"}
    while reached:
        unseen={v.key for v in ground if v.key not in reached and
                any(v.contact(w) for w in ground if w.key in reached)}
        if not unseen:
            break
        reached.update(unseen)
    check(needed and needed<=reached,"存在未连回 U1.3 地脚的铜块")


def signal_path(board):
    p=pins(board)
    u,v=[xy(p[label]) for label in MONITOR]
    check(u[0]<v[0] and all(p[k]["net"]=="SCL" for k in MONITOR),"检查端点已改变")
    lines=[s for s in board["lines"] if s["net"]=="SCL"]
    check(not any(q["net"]=="SCL" for q in board["vias"]) and all(q["layer"]==1 for q in lines),
          "关键线已换层，需重建参考关系")
    oriented=[sorted([q["start"],q["end"]]) for q in lines]
    seq=sorted(oriented)
    check(seq and seq[0][0]==u and seq[-1][1]==xy(p["J3.1"]) and
          all(a[1]==b[0] for a,b in pairwise(seq)),"关键网存在分支、断线或非单调路径")
    split=next((i+1 for i,s in enumerate(seq) if s[1]==v),None)
    check(split,"没有经过 R1.2")
    return seq[:split],seq[split:]


def analyze(board,proof,*,sample_count=4):
    result=dict(rule="REF-01",signal="SCL",pins=list(MONITOR),signal_layer=1,reference="GND",
                layer=15,physical_status="待确认板厂压合参数",status="待确认",ok=False,gaps_mil=None)
    try:
        from .stack import layer_names
        expected=layer_names(sample_count)
        check(proof and proof.get("order")==list(expected) and proof.get("basis"),"缺少可核实的层序")
        check(len(proof.get("copper_files",[]))==sample_count and
              all(re.fullmatch("[a-f0-9]{64}",proof.get(k,"")) for k in ("archive_sha256","g1_sha256")),
              "缺少内层制造图记录")
        names={v["id"]:v["name"] for v in board["layers"] if v["type"]=="SIGNAL"}
        check(board["count"]==len(board["layers"])==sample_count and names==expected,
              "活动铜层与案例指定顺序不一致")
        check(not board["pours"] and not board["poured"] and not board["keepouts"],
              "动态覆铜、禁布区或极性未完成核查")
        fs=[f for f in board["fills"] if f["layer"]==15]
        check(fs and all(f["net"]=="GND" and f["mode"]==0 for f in fs),"参考面非已知实心地铜")
        expected=[rectangle(f["source"]) for f in fs]
        check(all(expected),"不支持的参考面形状")
        boxes=proof.get("boxes_mil",[])
        def normalized(rows):
            return Counter(tuple(round(v,3) for v in box) for box in rows)
        check(normalized(boxes)==normalized(expected),"制造铜区与重开记录不吻合")
        anchor(board)
        path,tail=signal_path(board)
        gaps_for=lambda seq:[span for a,b in seq for span in gaps(a,b,boxes)]
        missing=gaps_for(path)
        result.update(status="跨隙风险" if missing else "连续",ok=not missing,
                      order=proof["order"],basis=proof["basis"],gaps_mil=missing,
                      inspected_mil=path,interface_mil=tail,interface_uncovered_mil=gaps_for(tail),
                      uncovered_mm=round(sum(math.dist(a,b) for a,b in missing)*MIL,6),
                      length_mm=round(sum(math.dist(a,b) for a,b in path)*MIL,6),
                      source="TI SCAA082A 第 12 页图 9、图 10 及 G1 实际矩形投影",
                      impact="缺口可能使高频回流绕行。仅评估信号中心线，不量化噪声或转换精度。",
                      fix="在许可区域补齐参考地或移动信号，重新导出并复核。另查接口尾段。",
                      verify="复核层序、地脚连通、投影区间和原生 DRC")
    except Refusal as exc:
        result["reason"]=str(exc)
    return result


def analog_proximity(board):
    """只给出同层走线间实际边缘间距，不以统一距离推断模拟精度。"""
    items,unknown=shapes(board)
    check(not unknown,"缺少走线几何证据")
    traces={v["id"] for v in board["lines"]}
    analog=[v for v in items if v.net in ("AIN0","AIN1","AIN2","AIN3") and v.key in traces]
    result=[]
    for net in ("SCL","SDA","ALERT"):
        pairs=[(a,d) for a in analog for d in items if d.net==net and d.key in traces and a.layers&d.layers]
        check(pairs,"同层模拟、数字对象缺失")
        a,d=min(pairs,key=lambda pair:pair[0].gap(pair[1]))
        result.append(dict(digital=net,analog=a.net,gap_mil=round(a.gap(d),4),digital_segment=[d.a,d.b],
                           analog_segment=[a.a,a.b],layer=sorted(a.layers&d.layers)))
    return result
