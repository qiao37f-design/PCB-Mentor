"""限定改动范围。任何硬性失败优先于打分和长度收益。"""
from collections import Counter
import json
from src.pcb.actions import by_ref
from src.schematic.nets import parse_pads


def freeze(value):
    if isinstance(value,float):
        # 编辑器重开时可能把极小尾差的整坐标从 11.999999999999993 写成 12。
        # 仅消除七位小数后的噪声和 JSON 中的 12.0 / 12 差异，保留布尔类型。
        rounded=round(value,7)
        return int(rounded) if rounded.is_integer() else rounded
    if isinstance(value,dict):
        # 同方向可能分别记为 270 和 -90，只有旋转角做周期归一化。
        return {k:(freeze(v)%360 if k=="rot" and type(v) in (int,float) else freeze(v))
                for k,v in sorted(value.items()) if k!="libraryUuid"}
    if isinstance(value,list):
        return [freeze(v) for v in value]
    return value


def signature(obj):
    return json.dumps(freeze(obj),ensure_ascii=False,sort_keys=True,separators=(",",":"))


def collection(rows):
    return Counter(signature(x) for x in rows)


def state_delta(a,b):
    """只忽略网表生成时间、工程本地库标识、集合枚举次序和浮点尾差。"""
    result=[]
    for key in ["unit","editor","count","padCount","physical","rule"]:
        if freeze(a.get(key))!=freeze(b.get(key)):
            result.append(key)
    if parse_pads(a["pads"])!=parse_pads(b["pads"]):
        result.append("pads")
    for key in ("components","standalone","layers","nets","lines","arcs","vias","frames",
                "polylines","keepouts","fills","pours","poured","silk"):
        if collection(a[key])!=collection(b[key]):
            result.append(key)
    return result


def object_diff(before,after):
    parts0,parts1=map(by_ref,(before,after))
    moved=[]
    for ref in sorted(parts0.keys() & parts1.keys()):
        a,b=parts0[ref],parts1[ref]
        old=[freeze(a)[k] for k in ("x","y","rot","layer")]
        new=[freeze(b)[k] for k in ("x","y","rot","layer")]
        if freeze(old)!=freeze(new):
            moved.append({"ref":ref,"before":old,"after":new,"locked":a["locked"]})
    def changed(key):
        old={s["id"]:s for s in before[key]}
        new={s["id"]:s for s in after[key]}
        return [dict(id=k,before=old.get(k),after=new.get(k)) for k in sorted(old.keys()|new.keys())
                if freeze(old.get(k))!=freeze(new.get(k))]
    return dict(moves=moved,lines=changed("lines"),vias=changed("vias"),fields=state_delta(before,after))


def issue_keys(review):
    # 同一原生错误的位置会随线段长度移动，按规则、网络和对象标识判断是否新增。
    return {signature({"code":i["code"],"identity":i["identity"]} if i.get("identity",{}).get("objects")
                      else {k:i[k] for k in ("code","refs","nets","position","actual")})
            for i in review["findings"]}


def compare_change(before,saved,after,base_review,new_review,access,hashes,sch1,sch2):
    reasons=[]
    diff=object_diff(before,after)
    changed=state_delta(saved,after)
    if changed:
        reasons.append("重开后图元变化 "+str(changed))
    design={k:v for k,v in hashes["before"].items()
            if not k.lower().endswith((".txt",".pdf",".md",".html"))}
    if not design or hashes["before"]!=hashes["after"] or hashes["backup"]!=design:
        reasons.append("原件或备份未经证实")
    if parse_pads(sch1["pads"])!=parse_pads(sch2["pads"]) or any(
            collection(sch1[k])!=collection(sch2[k]) for k in ["map","parts","wires","drc"]):
        reasons.append("原理图变更")
    old,new=by_ref(before),by_ref(after)
    if set(old)!=set(new) or len(old)!=len(before["components"]) or len(new)!=len(after["components"]):
        reasons.append("器件清单变化")
    for ref in old.keys()&new.keys():
        a,b=old[ref],new[ref]
        if freeze(a)==freeze(b):
            continue
        if a["locked"] is not False or b["locked"]!=a["locked"]:
            reasons.append("锁定对象变化 "+ref)
        if ref not in access["refs"] or "move" not in access["kinds"]:
            reasons.append("未授权器件变化 "+ref)
        identity=lambda p: [(k,p.get(k)) for k in ("ref","id","supplier","part","layer","footprint","name")]
        if freeze(dict(identity(a)))!=freeze(dict(identity(b))):
            reasons.append("器件身份变化 "+ref)
        def pads(c):
            # 本轮许可只容许整体平移，同一焊盘的封装内相对坐标不能变化。
            return collection([dict(p,x=p["x"]-c["x"],y=p["y"]-c["y"]) for p in c["pads"]])
        if freeze(a)["rot"]!=freeze(b)["rot"]:
            reasons.append("未授权旋转 "+ref)
        if pads(a)!=pads(b):
            reasons.append("焊盘身份或连接变化 "+ref)
    for item in diff["lines"]:
        a,b=item["before"],item["after"]
        if any(s and (s["net"] not in access["nets"] or s["locked"] is not False) for s in (a,b)):
            reasons.append("未授权或锁定走线变化 "+item["id"])
        if a and item["id"] not in access["tracks"]:
            reasons.append("未授权原始线段 "+item["id"])
        kind="trim" if a and b else ("remove" if a else "line")
        if kind not in access["kinds"] or (a and b and (a["net"],a["layer"])!=(b["net"],b["layer"])):
            reasons.append("走线操作超出范围 "+item["id"])
    for k in diff["fields"]:
        if k not in ("lines","components"):
            reasons.append("禁止变更项 "+k)
    if not new_review["ok"]:
        reasons.append("候选电气、几何、原生检查或证据条件不满足")
    added=sorted(issue_keys(new_review)-issue_keys(base_review))
    if added:
        reasons.append("新增问题 "+str(len(added)))
    return {"accepted":not reasons,"reasons":reasons,"delta":diff,"reopen_changes":changed,
            "new_issues":[json.loads(v) for v in added],"length_change_mm":round(new_review["length_mm"]-
            base_review["length_mm"],6),"drc_before":base_review["drc_details"],"drc_after":new_review["drc_details"]}


def compare_ops(decision,ops):
    """即使同一对象在授权表里，也要确认只执行了明确提出的平移和端点变更。"""
    expect_move={o["ref"]:o["to"] for o in ops if o["kind"]=="move"}
    actual={m["ref"]:m["after"][:2] for m in decision["delta"]["moves"]}
    if freeze(expect_move)!=freeze(actual):
        decision["reasons"].append("位移与预告不符")
    trims={o["id"]:o for o in ops if o["kind"]=="trim"}
    lines=decision["delta"]["lines"]
    if {s["id"] for s in lines}!=set(trims):
        decision["reasons"].append("变化线段与计划不符")
    for s in lines:
        if not (s["before"] and s["after"]):
            decision["reasons"].append("新增或删除了原始线段")
            continue
        before=dict(s["before"])
        before.update({k:v for k,v in trims.get(s["id"],{}).items() if k in {"start","end","width"}})
        if freeze(before)!=freeze(s["after"]):
            decision["reasons"].append("线段与提案不一致 "+s["id"])
    decision["accepted"]=not decision["reasons"]
