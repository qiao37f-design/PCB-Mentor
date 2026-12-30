"""教学读数适配。一个原理图端点可以对应多个实体焊盘，但绝不按编号合并铜。

使用前先核实原理图 PADS 与期望网表，读取已关闭教学副本的唯一 PCB 文档。
proofs_for(board, path) 只读提取原生封装，随后的 adapt(board, sch, nets, proofs=proofs)
要求实际原理图 map 和 parts。原始 nets 只写一次逻辑编号。将返回的 board、nets 一同传给
practice_route.plan；指定局部目标时按 aliases 选择实体。不能向编辑器写入内部编号。

移动后或保存重开后，重新适配读数，用同一逻辑网表、选层、宽度和禁行矩形执行 validate_result。
槽孔在通用连通图中用内切圆标记贯通。仅靠该图不能验收长孔；务必执行完整的教学几何检查。
封装证据不能替代制造钻表、原生 DRC、机械尺寸或实物验证。
"""
from collections import defaultdict
from copy import deepcopy
import json
from math import hypot

from src.eda.client import Refusal, check, plain
from src.geometry.drill import matches_round
from src.routing.local_geometry import number
from src.schematic.nets import extract, normal

# 接口中心、长宽读数分辨率为 0.1 mil，仅作身份核实。净距另计保守包络。
READBACK = .051


def _quarter(angle):
    check(number(angle) and abs(angle-90*round(angle/90)) <= 1e-7, "仅支持正交焊盘或孔旋转")
    return round(angle/90) % 4


def _geometry(item):
    pad = item["defaultPad"]
    slot = item["hole"]
    check(item["layerId"] == 12 and item["plated"] is True and not item.get("specialPad")
          and item.get("padType", "NORMAL") == "NORMAL", "原生通孔层、镀层或形状未知")
    check(not any(pad.get(k) for k in ("radius", "cornerRadius", "roundness")), "圆角矩形待核实")
    w, h = slot["width"], slot["height"]
    if _quarter(item["relativeAngle"]) % 2:
        w, h = h, w
    return [pad["padType"], pad["width"], pad["height"]], [slot["holeType"], w, h]


def _proofs_for(board, path):
    target = plain(path)
    if target.suffix.lower() != ".epcb2":
        docs = list((target if target.is_dir() else target.parent).rglob("*.epcb2"))
        check(len(docs) == 1, "教学工程必须唯一确定一份 PCB 文档")
        target = plain(docs[0])
    check(all(bool(p.get("drill")) == (p["layer"] == 12) for c in board["components"] for p in c["pads"]),
          "金属化焊盘层与通孔清单不一致")
    needed = {c["footprint"]["uuid"] for c in board["components"] if any(p.get("drill") for p in c["pads"])}
    packages = {}
    active = None
    with target.open(encoding="utf-8-sig") as f:
        for line in f:
            if "||" not in line or not line.rstrip().endswith("|"):
                continue
            head, raw = line.rstrip()[:-1].split("||", 1)
            event = json.loads(head)
            if event["type"] == "DOCHEAD":
                doc = json.loads(raw)
                active = doc["uuid"] if doc["docType"] == "FOOTPRINT" else None
                if active in needed:
                    check(active not in packages, "同一封装存在多个定义")
                    packages[active] = {}
            if active in needed and event["type"] == "PAD":
                check(event["id"] not in packages[active], "封装焊盘身份重复")
                packages[active][event["id"]] = json.loads(raw)
    proofs = {}
    for part in board["components"]:
        if not any(p.get("drill") for p in part["pads"]):
            continue
        fp = part["footprint"]["uuid"]
        check(fp in packages and fp, "未找到实体封装 "+part["ref"])
        through = {part["id"]+k for k, v in packages[fp].items() if v.get("hole")}
        check(through == {p["id"] for p in part["pads"] if p.get("drill")}, "原生孔与接口孔清单不同 "+part["ref"])
        for p in part["pads"]:
            if not p.get("drill"):
                continue
            check(p["id"] not in proofs and p["id"].startswith(part["id"]), "实体焊盘未唯一对应")
            key = p["id"][len(part["id"]):]
            native = packages[fp][key]
            check(str(native["num"]) == p["n"], "原生编号与接口不符 "+part["ref"])
            shape, drill = _geometry(native)
            proofs[p["id"]] = dict(source="epcb2/FOOTPRINT/"+fp+"/"+key, shape=shape, drill=drill,
                pad_id=p["id"], component_id=part["id"], footprint=fp, number=p["n"], local=[native["centerX"], native["centerY"]],
                rotation=native["padAngle"], relative_angle=native["relativeAngle"],
                offset=[native["padOffsetX"], native["padOffsetY"]], api_drill=deepcopy(p["drill"]),
                consistent=matches_round(p["drill"], drill[1]) if drill[0] == "ROUND"
                else all(abs(v-w) < READBACK for v, w in zip(p["drill"][1:], drill[1:], strict=True)))
            _verified(part, p, proofs[p["id"]])
    return proofs


def proofs_for(board, path):
    """只读提取封装孔，按封装 UUID、实体 ID 和 PAD 原生 ID 交叉定位。"""
    try:
        return _proofs_for(board, path)
    except (KeyError, ValueError, AttributeError, IndexError, ArithmeticError, OSError, TypeError) as exc:
        raise Refusal("原生封装孔资料不完整，已停止核对") from exc


def _verified(part, pad, proof):
    label = part["ref"]+"."+pad["n"]
    shape, drill = proof["shape"], proof["drill"]
    raw, measured = pad["drill"], pad["shape"]
    check(type(proof["source"]) is str and proof["source"].strip() and len(shape) in (3, 4) and not any(shape[3:])
          and len(drill) == len(raw) == 3 and drill[0] == raw[0] in ("SLOT", "ROUND")
          and shape[0] == measured[0] in ("RECT", "OVAL", "OBLONG", "CIRCLE", "ELLIPSE")
          and not any(measured[3:]) and pad["plated"] is True and pad["layer"] == 12
          and not pad.get("special"), "孔证据或接口形状不一致 "+label)
    check(all(number(v) and v > 0 for v in [*shape[1:3], *measured[1:3], *drill[1:], *raw[1:]])
          and all(abs(a-b) <= READBACK for a, b in zip(shape[1:3], measured[1:3], strict=True)),
          "封装与接口外形不符 "+label)
    w, h = shape[1:3]
    u, v = drill[1:]
    check(all(rd <= nd+READBACK for rd, nd in zip(raw[1:], drill[1:])), "接口孔形大于封装记录，需人工核对 "+label)
    check(drill[0] != "ROUND" or u == v, "圆孔直径不一致 "+label)
    check(shape[0] not in ("CIRCLE", "ELLIPSE") or w == h, "非圆椭圆焊盘无法确认 "+label)
    margin = READBACK * 2
    if "local" in proof:
        check(pad["id"] == proof["pad_id"] and part["id"] == proof["component_id"] and part["footprint"]["uuid"] == proof["footprint"]
              and proof["number"] == pad["n"] and proof["api_drill"] == raw, "孔证据与原始实体不符 "+label)
        quarter = _quarter(part["rot"])
        check(_quarter(pad["rot"]) == (_quarter(proof["rotation"])+quarter) % 4,
              "封装焊盘角度与实测不符 "+label)
        x, y = proof["local"]
        dx, dy = ((x,y), (-y,x), (-x,-y), (y,-x))[quarter]
        off = hypot(*proof["offset"])
        ex, ey = abs(part["x"]+dx-pad["x"]), abs(part["y"]+dy-pad["y"])
        check(max(ex, ey) <= READBACK+off, "实体孔与封装坐标不符 "+label)
        margin = max(margin, hypot(ex, ey)+off)
    # 用槽两端半圆圆心判断实际槽是否完整落在焊盘内部；偏心孔再多留实测偏移。
    r = min(u, v)/2
    if shape[0] == "RECT":
        inside = min(w-u, h-v)/2
    else:
        radius = min(w, h)/2
        inside = radius-r-hypot(max(0, u/2-r-(w/2-radius)), max(0, v/2-r-(h/2-radius)))
    check(inside > margin, "封装孔超出焊盘或有效环宽未知 "+label)
    return margin


def _adapt(board, sch, nets, proofs):
    expected = normal(nets)
    check(extract(sch["map"], "pins") == expected, "实测原理图网表与期望不一致")
    by_pin = {p: n for n, pins in expected.items() for p in pins}
    refs = {c["ref"]: c for c in sch["parts"]}
    measured = {c["ref"]: c for c in sch["map"]}
    result = deepcopy(board)
    components = result["components"]
    check(set(refs) == set(measured) == {c["ref"] for c in components}
          and len(refs) == len(sch["parts"]) == len(components), "原理图与 PCB 位号不对应")
    check(set(expected) == {n for n in board["nets"] if n}, "PCB 网络名称不符")
    identities, aliases = {}, {}
    expanded = {n: [] for n in expected}
    used = set()
    drilled = set()
    for part in components:
        ref = part["ref"]
        for key in ("supplier", "part"):
            if part.get(key):
                check(part[key] == refs[ref][key] == measured[ref][key], "原理图物料不符 "+ref)
        labels = defaultdict(list)
        for p in part["pads"]:
            check(p["id"] and p["id"] not in used and type(p["n"]) is str and p["n"]
                  and "#" not in p["n"] and "." not in p["n"], "原始焊盘身份重复或编号不明")
            used.add(p["id"])
            labels[p["n"]].append(p)
        symbols = {p["n"]:p for p in refs[ref]["pins"]}
        mapped = {p["n"]:p for p in measured[ref]["pins"]}
        check(len(symbols) == len(refs[ref]["pins"]) and len(mapped) == len(measured[ref]["pins"])
              and set(mapped) <= set(symbols) == set(labels)
              and all(symbols[k].get("unused") is True for k in symbols.keys()-mapped.keys()), "原理图与实体引脚不一致 "+ref)
        for number_, pads in labels.items():
            logical = ref+"."+number_
            net = by_pin.get(logical, "")
            check(not (net and symbols[number_].get("unused")) and all(p["net"] == net for p in pads),
                  "同号焊盘网络不一致或原理图标为未接 "+logical)
            aliases[logical] = []
            for i, p in enumerate(sorted(pads, key=lambda item: item["id"]), 1):
                original = deepcopy(p)
                if len(pads) > 1:
                    p["n"] = number_+"#"+str(i)
                name = ref+"."+p["n"]
                check(name not in identities, "内部焊盘标识冲突")
                if p.get("drill"):
                    drilled.add(p["id"])
                    proof = proofs[p["id"]]
                    margin = _verified(part, original, proof)
                    p["shape"] = list(proof["shape"])
                    drill = list(proof["drill"])
                    p["practice_hole"] = dict(native=drill, margin=margin, raw=original["drill"], source=proof["source"])
                    # 通用连通器以圆孔标记贯通层。孔距另由 Field 按完整槽包络复核。
                    p["drill"] = ["ROUND", min(drill[1:]), min(drill[1:])]
                aliases[logical].append(name)
                identities[name] = dict(logical=logical, id=p["id"], component=part["id"], raw=original)
                if net:
                    expanded[net].append(name)
        part["pads"].sort(key=lambda pin: pin["id"])
    check(len(used) == board["padCount"] and drilled == set(proofs), "实测焊盘或孔证据数量不符")
    return dict(board=result, nets=normal(expanded), aliases=aliases, identity=identities)


def adapt(board, sch, nets, *, proofs):
    """nets 仍按原理图逻辑编号传入。同号焊盘在副本上按原生 ID 稳定展开。"""
    try:
        return _adapt(board, sch, nets, proofs)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, ArithmeticError) as exc:
        raise Refusal(f"身份、原理图网表或孔证据不完整。{exc}") from exc
