"""课堂采集板的显式逻辑铜层策略。层号只在本案例中使用，不推算压合结构。"""
import math

from src.eda.client import check


def layer_names(count):
    check(type(count) is int and count in (4,6,8),"采集样板层数不受支持")
    return {1:"Top Layer",**{14+i:f"Inner{i}" for i in range(1,count-1)},2:"Bottom Layer"}


def validate_logical(board,count,allowed):
    """允许未布线的预留内层。锁层无法授权写入，缺失锁定标记同样拒绝。"""
    def fail(code):
        return dict(ok=False,codes=[code],used=[],physical="待确认")
    if type(count) is not int or count not in (6,8) or not isinstance(board,dict):
        return fail("INVALID_BOARD_COUNT")
    layers=board.get("layers")
    if (type(board.get("count")) is not int or board["count"]!=count
            or not isinstance(layers,list) or len(layers)!=count):
        return fail("LAYER_COUNT_MISMATCH")
    locks={}
    for row in layers:
        if not isinstance(row,dict) or type(row.get("id")) is not int or row["id"]<=0:
            return fail("INVALID_LAYER_ID")
        if row["id"] in locks:
            return fail("DUPLICATE_LAYER_ID")
        if type(row.get("locked")) is not bool:
            return fail("UNKNOWN_LOCK")
        locks[row["id"]]=row["locked"]
    if locks.keys()!=layer_names(count).keys():
        return fail("LAYER_SET_MISMATCH")
    if not isinstance(allowed,dict) or not allowed:
        return fail("INVALID_POLICY")
    for name,ids in allowed.items():
        if (not isinstance(name,str) or not name.strip() or not isinstance(ids,(set,frozenset))
                or not ids or not all(type(i) is int and i in locks for i in ids)):
            return fail("INVALID_POLICY")
    codes,used=set(),set()
    for key in ("lines","fills"):
        if not isinstance(board.get(key),list):
            return fail("MISSING_PRIMITIVES")
        for item in board[key]:
            if not isinstance(item,dict):
                return fail("INVALID_ITEM")
            lid,net=item.get("layer"),item.get("net")
            if type(lid) is not int or lid not in locks:
                codes.add("UNSUPPORTED_LAYER")
                continue
            if locks[lid]:
                codes.add("LOCKED_LAYER")
            if not isinstance(net,str) or not net.strip():
                codes.add("INVALID_NET")
            elif net not in allowed or lid not in allowed[net]:
                codes.add("NET_LAYER_DISALLOWED")
            used.add(lid)
    if not used:
        codes.add("EMPTY_COPPER")
    return dict(ok=not codes,codes=sorted(codes),used=sorted(used),physical="待确认")


def sample_layers(board,count):
    expected=layer_names(count)
    layers=board["layers"]
    check(type(board["count"]) is int and board["count"]==len(layers)==len(expected)
          and all(type(v["id"]) is int and v["type"]=="SIGNAL" and type(v["layerStatus"]) is int
                  and v["layerStatus"]==1 and v["locked"] is False for v in layers)
          and {v["id"]:v["name"] for v in layers}==expected,"与采集样板指定的活动铜层不匹配")
    return list(expected)


def assignment(count):
    # 只给电源树分配末内层，信号保持顶层，第一内层专供实际的地铜矩形。
    power=list(layer_names(count))[-2]
    return {**{n:{1} for n in ("AIN0","AIN1","AIN2","AIN3","ALERT","SCL","SDA")},
            "GND":{1,15},"VCC":{1,power}}


def check_placement(board,targets,protected):
    """实机可将 270° 重写为 -90°。保留整周等价，拒绝移位、翻面与锁定变化。"""
    errors=set()
    seen=set()
    locked=set()
    comps=board.get("components")
    if not isinstance(comps,list):
        return dict(ok=False,problem_refs=["缺少器件"],locked=[])
    for c in comps:
        if not isinstance(c,dict) or not isinstance(c.get("ref"),str) or not c["ref"]:
            errors.add("未知位号")
            continue
        ref=c["ref"]
        if ref in seen or ref not in targets:
            errors.add(ref)
            continue
        seen.add(ref)
        x,y,rot=(c.get(k) for k in ("x","y","rot"))
        if not all(type(v) in (int,float) and abs(v)<1e8 and math.isfinite(v) for v in (x,y,rot)):
            errors.add(ref)
            continue
        if c.get("locked") is True:
            locked.add(ref)
        tx,ty,tr=targets[ref]
        if (type(c.get("layer")) is not int or c["layer"]!=1 or c.get("locked") is not (ref in protected)
                or max(abs(x-tx),abs(y-ty),abs((rot-tr+180)%360-180))>.001):
            errors.add(ref)
    errors.update(set(targets)-seen)
    errors.update(set(protected)^locked)
    return dict(ok=not errors,problem_refs=sorted(errors),locked=sorted(locked))


def layout(board,spec,targets):
    from src.geometry.contact import rectangle
    order=sample_layers(board,spec["expected"]["layers"])
    pos=check_placement(board,targets,spec["protected"])
    check(pos["ok"],"位置、面别或锁定与授权不一致 "+str(pos["problem_refs"]))
    check(len(board["frames"])==1 and list(rectangle(board["frames"][0]["source"]) or [])==spec["frame"],
          "板框不符")
    check(set(board["nets"])==assignment(len(order)).keys() and len(board["nets"])==9,"样板网络表不一致")
    check(not any(board.get(key) for key in ("arcs","keepouts","poured","pours","standalone","polylines")),
          "存在未验证的图元，停止套用教学样板")
    return dict(order=order,placement=pos,physical="待确认")


def route_policy(board,count):
    logical=validate_logical(board,count,assignment(count))
    check(logical["ok"],"逻辑层约束不通过 "+str(logical["codes"]))
    power=list(layer_names(count))[-2]
    check(logical["used"]==[1,15,power] and all(f["net"]=="GND" and f["layer"]==15 for f in board["fills"])
          and all(t["layer"]!=15 for t in board["lines"]),"参考铜或电源树落层错误")
    return logical
