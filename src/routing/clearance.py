"""用工程实际间距矩阵筛选有限候选，编辑器重开后的 DRC 仍须另验。"""
from itertools import combinations
from src.eda.client import check
from src.geometry.contact import shapes,connectivity
from src.pcb.actions import MIL,rules


def spacing(board):
    rules(board)
    tables=[t for t in board["rule"]["spacing"].values() if t.get("isSetDefault")]
    check(len(tables)==1,"需唯一的间距表")
    t=tables[0]
    check(t["unit"]=="mm" and set(t["tables"])=={"1"},"间距单位或分层规则需人工核对")
    data=t["tables"]["1"]["content"]
    ids={s["id"]:"Track" for s in board["lines"]}
    ids.update({v["id"]:"Via" for v in board["vias"]})
    ids.update({f["id"]:"Fill Region/Teardrop" for f in board["fills"]})
    for c in board["components"]:
        for p in c["pads"]:
            ids[p["id"]]="TH Pad" if p["drill"] else "SMD Pad"
    objects,unknown=shapes(board)
    check(not unknown and all(ids.get(o.key) in t["row"] for o in objects),
          "间距检查存在未识别图元 "+str(unknown[:3]))
    conflicts=[]
    for a,b in combinations(objects,2):
        if (a.net and a.net==b.net) or not a.layers&b.layers:
            continue
        i,j=sorted((t["row"].index(ids[a.key]),t["row"].index(ids[b.key])))
        need=data[j][i]/MIL
        gap=a.gap(b)
        if gap<need-1e-6:
            conflicts.append(dict(nets=[a.net,b.net],objects=[a.pin or a.key,b.pin or b.key],
                                  positions_mil=[[a.a,a.b],[b.a,b.b]],actual_mil=round(gap,5),
                                  minimum_mil=round(need,5),layers=sorted(a.layers&b.layers)))
    return conflicts


def validate_copper(board,spec):
    problems=spacing(board)
    check(not problems,"候选铜间距不足 "+str(problems[:3]))
    result=connectivity(board,spec["nets"])
    check(result["ok"],"预检未连通 "+str([k for k,v in result["nets"].items() if not v["connected"]])
          +" "+str(result["shorts"][:2]))
    return result
