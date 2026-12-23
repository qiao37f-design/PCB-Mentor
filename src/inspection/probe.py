"""将飞针测试表与重开后的焊盘及设计意图比较，识别同孔重复记录与相互矛盾的行。"""
import json
import re
from zipfile import ZipFile
from src.eda.client import check,plain
from src.pcb.actions import by_ref,pins


def unpack(table):
    fields=table["fields"]
    check(len(fields)==len(set(fields)),"飞针表重复字段")
    return [dict(zip(fields,row,strict=True)) for row in table["rows"]]


def verify_probe(probe,board,spec):
    check(probe.get("lengthUnit")=="mil","飞针表坐标单位不支持")
    parts=by_ref(board)
    placements=unpack(probe["components"])
    check(len(placements)==len(parts) and {r["COMPONENT_NAME"] for r in placements}==set(parts),
          "飞针表器件清单不符")
    for row in placements:
        c=parts[row["COMPONENT_NAME"]]
        check(row["LAYER"]=={1:"T",2:"B"}.get(c["layer"]) and
              abs((row["ANGLE"]-c["rot"]+180)%360-180)<1e-4 and
              abs(row["X_COORDINATE"]-c["x"])<.051 and abs(row["Y_COORDINATE"]-c["y"])<.051,
              "飞针表中器件的层、位置或角度不符 "+c["ref"])
    pads=pins(board)
    keys={k.replace(".","_"):k for k in pads}
    check(len(keys)==len(pads)==board["padCount"],"存在复合焊盘或重名，飞针引脚需复核")
    nets={k:net for net,labels in spec["nets"].items() for k in labels}
    seen={}
    unused=set(spec.get("unused",[]))
    assigned={}
    check(not unused.intersection(nets) and unused<=set(pads),"声明未接引脚与网表冲突")
    for row in unpack(probe["pins"]):
        name=keys.get(row["PIN_NAME"])
        check(name,"飞针表有意外端点")
        p=pads[name]
        label=row["NET_NAME"]
        if name in unused:
            # 4.1.78 会为特意悬空的引脚各分配一个飞针名。只允许单脚独占，不可吞掉缺失的信号网。
            check(p["net"]=="" and (label=="" or
                  (isinstance(label,str) and re.fullmatch(r"NET_[1-9][0-9]*",label) and
                   label not in spec["nets"] and assigned.get(label,name)==name)),
                  "未接引脚存在意外网络或共享飞针名 "+name)
            if label:
                assigned[label]=name
        else:
            check(name in nets and label==p["net"]==nets[name],"飞针网络不符 "+name)
        check(abs(row["PIN_X"]-p["x"])<=.051 and abs(row["PIN_Y"]-p["y"])<=.051,"飞针坐标不符 "+name)
        if p["layer"] in (1,2):
            check(row["LAYER"]=={1:"T",2:"B"}[p["layer"]],"贴片焊盘层不一致 "+name)
        key=(row["PIN_X"],row["PIN_Y"],row["NET_NAME"],row["HOLE_SIZE"])
        check(name not in seen or (p["drill"] and key==seen[name]),"飞针数据重复或有冲突 "+name)
        seen[name]=key
    check(set(seen)==set(pads),"飞针表缺少焊盘 "+str(sorted(set(pads)-set(seen))))
    return dict(components=len(parts),pins=len(seen),rows=len(probe["pins"]["rows"]),
                identical_through_repeats=len(probe["pins"]["rows"])-len(seen),ok=True,
                unused=len(unused),isolated_test_labels=len(assigned))


def exported(root,board,spec):
    with ZipFile(plain(root/"gerber.zip")) as z:
        report=json.loads(z.read("FlyingProbeTesting.json"))
    return verify_probe(report,board,spec)
