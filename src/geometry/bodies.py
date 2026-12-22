"""只读、关闭后的 EPRJ3 封装外形补充。仅读取明确标为 COMPONENT_SHAPE 的矩形轮廓。"""
import json
import math
from src.eda.client import check, plain
from .contact import rectangle


def transform(box,c):
    if c["layer"]!=1 or abs(c["rot"]-90*round(c["rot"]/90))>1e-7:
        return None
    angle=math.radians(c["rot"])
    cos,sin=round(math.cos(angle)),round(math.sin(angle))
    a,b,u,v=box
    pts=[(c["x"]+x*cos-y*sin,c["y"]+x*sin+y*cos) for x in (a,u) for y in (b,v)]
    xs,ys=zip(*pts)
    return min(xs),min(ys),max(xs),max(ys)


def outlines(index, board):
    docs=list(plain(index).parent.rglob("*.epcb2"))
    check(len(docs)==1, "仅支持一个板文件的封装外形复核")
    fp=None
    found={}
    marked=set()
    with plain(docs[0]).open(encoding="utf-8-sig") as stream:
        for line in stream:
            if "||" not in line:
                continue
            header,values=line.rstrip("\n").split("||",1)
            if not values.endswith("|"):
                continue
            meta=json.loads(header)
            kind=meta.get("type")
            if kind not in ("DOCHEAD","LAYER","POLY"):
                continue
            data=json.loads(values[:-1])
            if not isinstance(data,dict):
                continue
            if kind=="DOCHEAD":
                fp=data["uuid"] if data.get("docType")=="FOOTPRINT" else None
            elif fp and kind=="LAYER" and data.get("layerType")=="COMPONENT_SHAPE":
                layer=json.loads(meta["id"])[1]
                marked.add((fp,layer))
            elif fp and kind=="POLY":
                found.setdefault((fp,data.get("layerId")),[]).append(rectangle(data["path"]))
    result={}
    for c in board["components"]:
        fp=c["footprint"]["uuid"]
        rects=[r for key in marked if key[0]==fp for r in found.get(key,[])]
        if len(rects)==1 and rects[0]:
            box=transform(rects[0],c)
            if box:
                result[c["ref"]]=list(box)
    return result
