"""按端点集合比较三种网表和实际焊盘。缺失、重复及额外成员分别记录。"""
from collections import defaultdict
import re
from src.eda.client import check


def parse_pads(text):
    record, active, in_net, ended = {}, None, False, False
    for original in text.splitlines():
        line = original.strip()
        if not line or line.startswith("*REMARK*"):
            continue
        check(not ended, "网表结束后还有内容")
        if line == "*NET*":
            check(not in_net, "重复 NET 区块")
            in_net = True
        elif line.startswith("*END*"):
            ended = True
        elif line.startswith("*SIGNAL*"):
            check(in_net and len(line.split())==2, "非法 SIGNAL 区块")
            active = line.split()[1]
            check(active not in record, "重复网络名")
            record[active] = []
        elif in_net:
            check(active and not line.startswith("*"), "网络端点没有名称")
            record[active].extend(line.split())
    check(in_net and ended, "导出不完整")
    return normal(record)


def normal(nets):
    seen = set()
    result = {}
    for name, pins in nets.items():
        check(isinstance(name,str) and name.strip() and isinstance(pins,list) and pins, "缺少网络或引脚")
        for pin in pins:
            check(re.fullmatch(r"[^.\s]+\.[^.\s]+",pin), "端点格式不正确")
            check(pin not in seen, f"端点重复或属于多个网络 {pin}")
            seen.add(pin)
        result[name] = sorted(pins)
    return dict(sorted(result.items()))


def extract(items, field):
    out = defaultdict(list)
    refs = set()
    for item in items:
        ref = item["ref"]
        check(ref and ref not in refs, "重复位号或空位号")
        refs.add(ref)
        for p in item[field]:
            if p["net"]:
                out[p["net"]].append(ref+"."+p["n"])
    return normal(out)


def compare(expected, actual):
    wanted, got = normal(expected), normal(actual)
    keys = sorted(set(wanted)|set(got))
    errors = {}
    for net in keys:
        a,b = set(wanted.get(net, [])),set(got.get(net, []))
        if a!=b:
            errors[net] = {"missing":sorted(a-b), "extra":sorted(b-a)}
    return {"ok":bool(keys) and not errors, "matched":len(keys)-len(errors),
            "total":len(keys), "errors":errors}


def verify_schematic(spec, sch):
    if spec.get("pin_names"):
        pins={c["ref"]+"."+v["n"]:v.get("name") for c in sch["parts"] for v in c["pins"]}
        check(all(pins.get(label)==name for label,name in spec["pin_names"].items()),"重读符号引脚名称不符")
    if spec.get("unused"):
        unused=[c["ref"]+"."+p["n"] for c in sch["parts"] for p in c["pins"] if p.get("unused")]
        check(sorted(unused)==sorted(spec["unused"]), "未使用引脚标记不一致，保留图纸复核")
    checks = {"schematic":compare(spec["nets"], extract(sch["map"], "pins")),
              "sch_pads":compare(spec["nets"],parse_pads(sch["pads"]))}
    parts = {p["ref"]:(p["supplier"],p["name"]) for p in spec["parts"]}
    actual = {p["ref"]:(p["supplier"],p["part"]) for p in sch["map"]}
    check(len(sch["map"])==len(parts)==len(spec["parts"]), "原生网表器件数量不符")
    check(parts==actual,"原理图物料与选型不符")
    return checks


def verify(spec, sch, pcb):
    result = verify_schematic(spec,sch)
    if spec.get("unused"):
        actual=[c["ref"]+"."+p["n"] for c in pcb["components"] for p in c["pads"] if not p["net"]]
        check(sorted(actual)==sorted(spec["unused"]), "未用引脚与 PCB 空网焊盘不符")
    result.update({"board_pads":compare(spec["nets"], parse_pads(pcb["pads"])),
                   "pad_membership":compare(spec["nets"],extract(pcb["components"],"pads"))})
    return result


def parallel(spec, parts):
    """按实际引脚出线方向生成并联母线。一次创建同一网络，避免多次命名引发 ONENETNAME。"""
    nodes = {c["ref"]+"."+p["n"]:p for c in parts for p in c["pins"]}
    wires = []
    for net,pins in spec["nets"].items():
        points = sorted((nodes[n] for n in pins),key=lambda p:p["x"])
        angles = {p["direction"] for p in points}
        check(len(angles)==1 and angles<={90,270} and len({p["y"] for p in points})==1,"母线引脚未对齐")
        end_y = points[0]["y"] + (60 if angles=={90} else -60)
        lines = []
        for i,p in enumerate(points):
            lines.append([p["x"],p["y"],p["x"],end_y])
            if i:
                lines.append([points[i-1]["x"],end_y,p["x"],end_y])
        first = next(n for n in pins if nodes[n]==points[0])
        wires.append(dict(pin=first, lines=lines, net=net))
    return wires
