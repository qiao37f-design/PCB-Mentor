"""通孔径分来源核实。所有读数保留，不能根据单一版本的异常乘固定倍率。"""
import json
import re
from pathlib import Path
from copy import deepcopy
from zipfile import ZipFile
from src.eda.client import check,plain


def package_holes(index):
    doc=list(plain(index).parent.rglob("*.epcb2"))
    check(len(doc)==1,"必须唯一确定 PCB 文档")
    lib={}
    fp=None
    with plain(doc[0]).open(encoding="utf-8-sig") as f:
        for line in f:
            if "||" not in line or not line.rstrip().endswith("|"):
                continue
            head,raw=line.rstrip()[:-1].split("||",1)
            kind=json.loads(head)["type"]
            if kind=="DOCHEAD":
                data=json.loads(raw)
                fp=data["uuid"] if data["docType"]=="FOOTPRINT" else None
            if kind=="PAD" and fp:
                p=json.loads(raw)
                if p.get("hole"):
                    lib.setdefault((fp,str(p["num"])),[]).append(p["hole"])
    return lib


def matches_round(raw, width):
    # 圆孔的两个直径都要复核，防止只看第一项漏掉不一致的读数。
    return (isinstance(raw, list) and len(raw)==3 and raw[0]=="ROUND"
            and type(width) in (int, float) and width>0
            and all(type(v) in (int,float) and v>0 and abs(v-width)<.05 for v in raw[1:]))


def file_view(index,board):
    copy=deepcopy(board)
    if not any(p.get("drill") for c in copy["components"] for p in c["pads"]):
        return copy,[]
    library=package_holes(index)
    records=[]
    for part in copy["components"]:
        for pin in part["pads"]:
            if not pin.get("drill"):
                continue
            raw=pin["drill"]
            holes=library.get((part["footprint"]["uuid"],pin["n"]),[])
            good=(len(holes)==1 and holes[0]["holeType"]=="ROUND" and
                  holes[0]["width"]==holes[0]["height"] and holes[0]["width"]>0)
            label=part["ref"]+"."+pin["n"]
            width=holes[0]["width"] if good else None
            row={"pin":label,"api_raw":raw,"library_mil":width,
                 "position_mil":[pin["x"],pin["y"]],"consistent":matches_round(raw,width)}
            if good:
                pin["drill"]=["ROUND",holes[0]["width"],holes[0]["height"]]
            else:
                pin["drill"]=["UNKNOWN"]
            records.append(row)
    return copy,records


def manufacture(root,index,board):
    """仅识别本版本导出的公制、绝对坐标、显式小数点圆孔钻表。"""
    _,pins=file_view(index,board)
    if not pins:
        return []
    with ZipFile(Path(root)/"gerber.zip") as z:
        probe=json.loads(z.read("FlyingProbeTesting.json"))
        text=z.read("Drill_PTH_Through.DRL").decode("ascii")
    return reconcile(pins,probe,text)


def reconcile(pins,probe,text,*,exact=False):
    """已授权样板可在不包含完整工程的情况下重新核对封装孔与钻孔表。"""
    check(probe["lengthUnit"]=="mil" and "METRIC," in text and "G90" in text,"导出单位或格式未知")
    rows=probe["pins"]
    data=[dict(zip(rows["fields"],row,strict=True)) for row in rows["rows"]]
    tools={n:float(d) for n,d in re.findall(r"^T(\d+)C([\d.]+)",text,re.M)}
    holes=[]
    selected=None
    for raw in text.splitlines():
        if re.fullmatch(r"T\d+",raw):
            selected=tools.get(raw[1:])
        elif raw.startswith("X"):
            m=re.fullmatch(r"X(-?\d+(?:\.\d+)?)Y(-?\d+(?:\.\d+)?)",raw)
            check(m and selected,"钻孔表中有不支持的指令")
            holes.append((float(m[1]),float(m[2]),selected))
    if exact:
        check(len(holes)==len(pins) and len({(x,y) for x,y,d in holes})==len(holes),
              "钻表有多余、重叠或缺失的孔")
    for pin in pins:
        selected=[p for p in data if p["PIN_NAME"]==pin["pin"].replace(".","_")]
        check(selected and len({(p["PIN_X"],p["PIN_Y"],p["HOLE_SIZE"]) for p in selected})==1,
              "飞针孔位有歧义")
        row=selected[0]
        # 编辑器引脚读数为 0.1 mil 分辨率，制造数据保留更多有效位。
        check(all(abs(row[k]-v)<=.051 for k,v in zip(("PIN_X","PIN_Y"),pin["position_mil"])),
              "飞针与编辑器孔位不一致")
        ds=[d for x,y,d in holes if abs(x-row["PIN_X"]*.0254)<.0001 and abs(y-row["PIN_Y"]*.0254)<.0001]
        check(len(ds)==1,"钻孔位置未唯一匹配")
        pin.update(probe_mil=row["HOLE_SIZE"],drill_mm=ds[0],probe_rows=len(selected),
                   file_match=pin["library_mil"] is not None and abs(row["HOLE_SIZE"]-pin["library_mil"])<.001
                   and abs(row["HOLE_SIZE"]*.0254-ds[0])<.0001)
    return pins
