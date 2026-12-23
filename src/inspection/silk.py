"""分析 4.1.78 导出的顶层位号实绘轮廓，预防被焊盘遮挡。只读支持明确的格式。"""
import hashlib
import json
import math
import re
from zipfile import ZipFile
from src.eda.client import check,load,plain
from src.geometry.contact import shapes
from src.pcb.actions import by_ref


def text_contours(text):
    # 厂商导出中的 Text 注释是本版本分区约定。格式不一致时只报未知，不猜比例或极性。
    start,end="G04 Text Start*","G04 Text End*"
    check(text.count(start)==text.count(end)==1 and "%FSLAX45Y45*%" in text and "%MOMM*%" in text,
          "丝印文件格式或单位不明")
    before,tail=text.split(start)
    region=tail.split(end)[0]
    check("%LPC*%" not in before and "%LM" not in text and "%LR" not in text and "%LS" not in text,
          "丝印极性或变换无法确定")
    contours=[]
    dark=True
    pts=None
    for token in region.splitlines():
        s=token.strip()
        if not s:
            continue
        if s in ("%LPC*%","%LPD*%") and pts is None:
            dark=s=="%LPD*%"
        elif s=="G36*" and pts is None:
            pts=[]
        elif s=="G37*" and pts is not None:
            check(len(pts)>=4 and pts[0]==pts[-1],"有未闭合的丝印轮廓")
            if dark:
                contours.append(pts)
            pts=None
        else:
            m=re.fullmatch(r"G01X(-?\d+)Y(-?\d+)D0([12])\*",s)
            check(m and pts is not None and m[3]==("1" if pts else "2"),"丝印含未知或多重轮廓")
            pts.append([int(m[1])/2540,int(m[2])/2540])
    check(pts is None and dark and contours,"未完整读取正片文字")
    return contours


def contours(root):
    path=plain(root/"gerber.zip")
    check(hashlib.sha256(path.read_bytes()).hexdigest()==load(root/"export.json")["sha256"],
          "制造包来源不明或已变更")
    with ZipFile(path) as bundle:
        name="Gerber_TopSilkscreenLayer.GTO"
        check(bundle.namelist().count(name)==1,"没有唯一顶层丝印输出")
        text=bundle.read(name).decode("utf-8-sig")
    return text_contours(text)


def designators(index,board):
    docs=list(plain(index).parent.rglob("*.epcb2"))
    check(len(docs)==1,"需要单板")
    ids={c["id"]:c["ref"] for c in board["components"]}
    refs={}
    with plain(docs[0]).open(encoding="utf-8-sig") as f:
        for line in f:
            if '"type":"ATTR"' not in line or "||" not in line:
                continue
            head,raw=line.rstrip()[:-1].split("||",1)
            if json.loads(head)["type"]!="ATTR":
                continue
            a=json.loads(raw)
            if a.get("parentId") not in ids or a["key"]!="Designator" or not a["valueVisible"]:
                continue
            ref=ids[a["parentId"]]
            check(a["value"]==ref and ref not in refs,"位号文字或身份不一致")
            check(a["layerId"]==3 and a["origin"]=="LEFT_BOTTOM" and a["angle"]%90==0 and
                  not a["mirror"] and not a["reverse"],"本例只解析正交顶层位号")
            refs[ref]=[a["x"],a["y"],a["fontSize"],a["angle"]]
    check(set(refs)==set(by_ref(board)),"存在隐藏或缺失的位号")
    for v in board["silk"]:
        key="@"+v["text"]
        check(v["layer"]==3 and v["rot"]==0 and key not in refs,"标记重复、朝向异常或处于底层")
        refs[key]=[v["x"],v["y"],v["height"],0]
    return refs


def project(root,index,board):
    """按实际文字锚点分配轮廓。任何歧义都不会自动归给最近邻。"""
    refs=designators(index,board)
    groups={ref:[] for ref in refs}
    def local(ref,points):
        x,y,h,angle=refs[ref]
        c,s=round(math.cos(math.radians(angle))),round(math.sin(math.radians(angle)))
        # 只在归属文字时转回局部坐标，实物相交仍按原始制造坐标。
        # @ 是内部标识。同行正向文字的可归属范围止于下一个独立锚点，
        # 跨过分界的轮廓仍不能靠“最近字符”强行归属。
        end=h*len(ref.lstrip("@"))
        if angle==0:
            for left,baseline,_,rotation in refs.values():
                if rotation==0 and abs(baseline-y)<1e-7 and left>x:
                    end=min(end,left-x)
        return all(-h*.1<=(u-x)*c+(v-y)*s<=end and
                   -h*.1<=(v-y)*c-(u-x)*s<=h*1.1 for u,v in points)
    for lines in contours(root):
        hits=[ref for ref in refs if local(ref,lines)]
        check(len(hits)==1,"无法唯一归属文字图形，需核对丝印源数据")
        groups[hits[0]].append(lines)
    check(all(len(groups[r])>=len(r.lstrip("@")) for r in refs),"位号文字输出不完整")
    return groups


def overlaps(board,groups,shifts=None):
    """以正片外框与焊盘包围盒保守筛查。重叠需要复核，不能由负片内孔推出通过。"""
    offsets=shifts or {}
    copper,unknown=shapes(board)
    check(not unknown,"未识别的焊盘几何不能执行丝印复核")
    pads={k.pin:k for k in copper if k.pin and 1 in k.layers}
    findings=[]
    for ref,letters in groups.items():
        dx,dy=offsets.get(ref,(0,0))
        for pin,pad in pads.items():
            tx,ty=offsets.get(pin.split(".")[0],(0,0))
            a,b,c,d=pad.box
            for letter in letters:
                xs,ys=zip(*letter)
                box=[max(min(xs)+dx,a+tx),max(min(ys)+dy,b+ty),
                     min(max(xs)+dx,c+tx),min(max(ys)+dy,d+ty)]
                if box[0]<box[2] and box[1]<box[3]:
                    count=sum(a+tx<x+dx<c+tx and b+ty<y+dy<d+ty for x,y in letter)
                    findings.append(dict(code="SILK_PAD",ref=ref,pin=pin,layer=3,
                        region_mil=[round(v,4) for v in box],vertices_in_pad_box=count,
                        source="GTO 顶层文字正片轮廓与导出的 PCB 焊盘包围框重叠",
                        impact="位号可能覆盖焊接区或被裁剪",fix="增大间隔或单独移动位号，再导出复核"))
                    break
    return findings


def inspect(root,index,board):
    groups=project(root,index,board)
    problems=overlaps(board,groups)
    return dict(scope="顶层可见正交位号正片与顶面焊盘包围盒，不含其余线条或工厂裁剪",
                refs=sorted(groups),contours=sum(map(len,groups.values())),issues=problems,ok=not problems)
