"""复核样板实际生成的公制正片。只辨认已见过的导出子集，不代替通用 CAM 软件。"""
from hashlib import sha256
from pathlib import Path
import re
from zipfile import ZipFile

from src.eda.client import check,load,plain
from .reference import gerber_rectangles
from .stack import layer_names


def _commands(text):
    rows=[s.strip() for s in text.splitlines() if s.strip()]
    check(rows and rows[-1]=="M02*" and rows.count("M02*")==1,"铜层未正常结束")
    # 只接受本版实际出现的坐标格式及孔径定义。负极性、隐式重定位和多单位均停下复核。
    control=[r for r in rows if r.startswith("%") and not r.startswith("%ADD")]
    check(control==["%FSLAX45Y45*%","%MOMM*%"] and
          not any(r.startswith(("G70","G71","G90","G91")) for r in rows),
          "不支持的坐标、变换、极性或单位")
    return rows


def _block(text,kind):
    rows=_commands(text)
    start,end=f"G04 {kind} Start*",f"G04 {kind} End*"
    check(rows.count(start)==rows.count(end)==1 and rows.index(start)<rows.index(end),
          "操作段缺失或重复 "+kind)
    i,j=rows.index(start),rows.index(end)
    check(rows.index("%MOMM*%")<i,"单位出现太晚")
    apertures={}
    for r in rows[:i]:
        if r.startswith("%ADD"):
            m=re.fullmatch(r"%ADD(\d+)([A-Z]+),(\d+(?:\.\d+)?)(?:X[\d.]+)*\*%",r)
            check(m and m[1] not in apertures,"不支持或重复的孔径定义")
            apertures[m[1]]=float(m[3])/.0254 if m[2]=="C" and "X" not in r else None
    check(not any(r.startswith("%ADD") for r in rows[i:]),"不能在绘制期间重新定义孔径")
    diameter=None
    for cmd in rows[i+1:j]:
        pick=re.fullmatch(r"G54D(\d+)\*",cmd)
        if pick:
            diameter=apertures.get(pick[1])
            check(diameter is not None and 0<diameter<10000,"仅支持已定义的圆形孔径")
            continue
        m=re.fullmatch(r"G01X(-?\d{1,9})Y(-?\d{1,9})D0([123])\*",cmd)
        check(m and diameter,"坐标格式错误或未选择孔径")
        yield (int(m[1])/2540,int(m[2])/2540),m[3],diameter


def tracks_mil(text):
    start=None
    lines=[]
    for point,mode,width in _block(text,"Track"):
        if mode=="1":
            check(start is not None and start!=point,"缺少走线起点或零长度")
            lines.append([*start,*point,width])
        else:
            check(mode=="2","走线段只接受移动或绘制指令")
        start=point
    check(lines,"无走线")
    return lines


def via_flashes(text):
    flashes=[]
    for point,mode,width in _block(text,"Via"):
        check(mode=="3","过孔段只接受闪光")
        flashes.append([*point,width])
    check(flashes,"过孔数据为空")
    return flashes


def drill_points(text,*,vias=False):
    """读取显式小数的通孔钻表，拒绝混入增量单位、槽孔或重复钻位。"""
    source=[s.strip() for s in text.splitlines() if s.strip()]
    layer="PTH_Through_Via" if vias else "PTH_Through"
    check(source[:2]==[";TYPE=PLATED",";Layer: "+layer],"电镀通孔表标识错误")
    rows=[s for s in source if not s.startswith(";")]
    check(rows[:2]==["M48","METRIC,LZ,0000.00000"] and rows[-1]=="M30" and rows.count("%")==1,
          "通孔钻表头或单位不符")
    stop=rows.index("%")
    check(rows[stop+1:stop+3]==["G05","G90"],"钻表须为绝对坐标点钻")
    tools={}
    for s in rows[2:stop]:
        m=re.fullmatch(r"(T\d+)C(\d{1,4}\.\d{1,5})",s)
        check(m and m[1] not in tools and float(m[2])>0,"刀具重复或直径错误")
        tools[m[1]]=float(m[2])
    selected=None
    points={}
    for s in rows[stop+3:-1]:
        if s in tools:
            selected=tools[s]
            continue
        m=re.fullmatch(r"X(-?\d{1,4}\.\d{1,5})Y(-?\d{1,4}\.\d{1,5})",s)
        check(selected and m,"钻表未选刀或坐标不符")
        xy=float(m[1]),float(m[2])
        check(xy not in points,"钻表重复定位")
        points[xy]=selected
    check(points,"空钻表")
    return [[x,y,d] for (x,y),d in points.items()]


def copper_names(count):
    return ["Gerber_TopLayer.GTL",*[f"Gerber_InnerLayer{i}.G{i}" for i in range(1,count-1)],
            "Gerber_BottomLayer.GBL"]


def verify_header(text,filename,count):
    rows=_commands(text)
    tag=filename[7:].split(".")[0]
    check([s for s in rows if s.startswith("G04 Layer:")]==["G04 Layer: "+tag+"*"],"铜图标题错层")
    config=[s for s in rows if s.startswith("G04 Layer Configs:")]
    check(len(config)==1 and re.fullmatch(r"G04 Layer Configs: \d+(?:,\d+)*\*",config[0]),"缺少唯一的层配置")
    ids=[int(t) for t in config[0].split(": ")[1][:-1].split(",")]
    order=list(layer_names(count))
    check(ids[:count]==order and len(ids)==len(set(ids))
          and not set(ids[count:]).intersection(range(15,45)),"导出的铜层顺序与教学配置不符")
    return order


def extract(root,count):
    root=plain(root)
    archive=plain(Path(root)/"gerber.zip")
    digest=sha256(archive.read_bytes()).hexdigest()
    check(load(root/"export.json")["sha256"]==digest,"制造包摘要变化")
    names=copper_names(count)
    via="Drill_PTH_Through_Via.DRL"
    all_holes="Drill_PTH_Through.DRL"
    files={}
    with ZipFile(archive) as z:
        actual=[n for n in z.namelist() if re.search(r"\.(GTL|GBL|G\d+)$",n,re.I)]
        check(sorted(actual)==sorted(names) and sorted(n for n in z.namelist() if n.upper().endswith(".DRL"))
              ==sorted([via,all_holes]),"铜图或钻表缺少、重复或多出文件")
        for name in names+[via,all_holes]:
            check(z.getinfo(name).file_size<=2_000_000,"样板导出异常大")
            raw=z.read(name)
            s=raw.decode("ascii")
            if name in names:
                order=verify_header(s,name,count)
                # 只留复核所需的坐标数据和摘要，避免把原生工程或完整生产包写入样板。
                files[name]=dict(sha256=sha256(raw).hexdigest(),order=order,via_mil=via_flashes(s))
                if name==names[1]:
                    files[name]["boxes_mil"]=gerber_rectangles(s)
                if name==names[-2]:
                    files[name]["power_mil"]=tracks_mil(s)
                if name in names[1:-2]:
                    check("G04 Track Start*" not in s,"预留内层或参考层出现走线")
            else:
                files[name]=dict(sha256=sha256(raw).hexdigest(),points_mm=drill_points(s,vias=name==via))
    return dict(archive_sha256=digest,files=files)


def canonical_line(row):
    x1,y1,x2,y2,w=row
    return (x1,y1,x2,y2,w) if (x1,y1)<=(x2,y2) else (x2,y2,x1,y1,w)


def compare_features(expected,actual,tolerance,label):
    check(isinstance(actual,list) and expected and len(expected)==len(actual),label+" 数量不符")
    check(all(isinstance(r,(list,tuple)) and len(r)==len(tolerance)
              and all(type(x) in (int,float) and abs(x)<1e7 for x in r)
              for r in (*expected,*actual)),label+" 列数或数值不符")
    # 先对全部候选做唯一性判定，逐项消耗最邻近项会掩盖歧义。
    seen=set()
    for row in expected:
        matches=[j for j,c in enumerate(actual) if all(abs(x-y)<=limit
                 for x,y,limit in zip(row,c,tolerance,strict=True))]
        check(len(matches)==1 and matches[0] not in seen,label+" 匹配缺失、重复或存在歧义")
        seen.add(matches[0])


def verify_files(board,holes,proof):
    count=board["count"]
    order=list(layer_names(count))
    names=copper_names(count)
    via="Drill_PTH_Through_Via.DRL"
    all_holes="Drill_PTH_Through.DRL"
    files=proof["files"]
    check(set(files)==set(names)|{via,all_holes},"铜图和钻表清单不符")
    digests=[proof["archive_sha256"],*[f["sha256"] for f in files.values()]]
    check(all(re.fullmatch(r"[0-9a-f]{64}",v) for v in digests) and len(set(digests))==len(digests),
          "导出摘要缺失或文件重复")
    vs=board["vias"]
    check(vs and all(v["type"]==0 and not v["blind"] for v in vs),"教学样板只支持贯通孔")
    pads=[[v["x"],v["y"],v["diameter"]] for v in vs]
    for f in names:
        check(files[f]["order"]==order and all(type(v) is int for v in files[f]["order"]),
              "铜层配置顺序错误 "+f)
        compare_features(pads,files[f]["via_mil"],[.051]*3,f+" 过孔焊环")
    # EDA 图元读数保留至 0.1 mil。钻表以 mm 表示，换算后预留半个读数单位及末位舍入。
    drills=[[v["x"]*.0254,v["y"]*.0254,v["hole"]*.0254] for v in vs]
    check(holes and all(h.get("library_mil") for h in holes),"缺少封装孔径")
    pins=[[*(v*.0254 for v in h["position_mil"]),h["library_mil"]*.0254] for h in holes]
    compare_features(drills,files[via]["points_mm"],[.00130]*3,"过孔钻表")
    compare_features(drills+pins,files[all_holes]["points_mm"],[.00130]*3,"全通孔钻表")
    actual=files[names[-2]]["power_mil"]
    expected=[canonical_line([*t["start"],*t["end"],t["width"]]) for t in board["lines"]
              if t["layer"]==order[-2] and t["net"]=="VCC"]
    check(isinstance(actual,list) and all(isinstance(r,list) and len(r)==5 and
          all(type(v) in (int,float) for v in r) for r in actual),"电源树坐标格式")
    compare_features(expected,[canonical_line(r) for r in actual],[.051]*5,"末内层 VCC 电源树")
    return dict(copper_files=names,order=order,g1_sha256=files[names[1]]["sha256"],
                archive_sha256=proof["archive_sha256"],boxes_mil=files[names[1]]["boxes_mil"],
                power_segments=len(expected),via_flashes=len(pads)*count,drill_count=len(drills+pins),
                api_diameter_mismatches=sum(not h["consistent"] for h in holes),
                basis="样板指定顺序、启用层名称、每份铜图层配置及重开图元互证")
