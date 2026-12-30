"""复算课题内一次已保存的局部改线。只核验旧回执，无编辑器或模型写权限。"""
from itertools import combinations
from math import dist

from src.eda.client import check, load, manifest, plain
from src.eda.flow import check_parts
from src.geometry.contact import EPS
from src.inspection.differential import distance
from src.inspection.practice_drills import native_records
from src.inspection.practice_layers import protected_view
from src.inspection.practice_pairs import measure_pairs
from src.inspection.practice_usb import audit as usb
from src.pcb.actions import validate
from src.routing.practice_adapter import adapt, proofs_for
from src.routing.practice_precision import bind_native
from src.routing.practice_shift import propose
from src.schematic.nets import normal, verify_schematic


def predictions(board, ops, *, radius):
    """用旧 ID 重建预期线。求解器漏报、越界或夹带其他字段均判失败。"""
    prior = {s["id"]:s for s in board["lines"]}
    check(len(prior)==len(board["lines"]) and 0<len(ops)<=350 and len({op["id"] for op in ops})==len(ops),
          "授予的动作或原走线 ID 不唯一")
    for op in ops:
        old=prior[op["id"]]
        check(op["kind"]=="trim" and old["net"]==op["net"] and old["layer"] in (1,16,2)
              and old["locked"] is False and set(op)<={"kind","net","id","start","end"},
              "修改了未许可的铜、图层或线宽")
        changes={k:op[k] for k in ("start","end") if k in op}
        check(changes and all(0 < dist(old[k],p) <= radius+EPS for k,p in changes.items()), "端点偏移越界")
        prior[op["id"]]=dict(old,**changes)
    return prior


def risk_pairs(board):
    """按实体对保留五倍线宽提示。即使总数相同也不能把风险移到另一处。"""
    roles={n:p["name"] for p in board["pairs"] for n in (p["positiveNet"],p["negativeNet"])}
    for net,group in roles.items():
        if group.endswith("_C"):
            roles[net]=group[:-1]+"T"
    traces=sorted((s for s in board["lines"] if s["net"] in roles), key=lambda s:s["id"])
    return {(a["id"],b["id"]) for a,b in combinations(traces,2)
            if a["layer"]==b["layer"] and roles[a["net"]]!=roles[b["net"]]
            and distance(a,b)<5*max(a["width"],b["width"])}


def check_change(before, after, ops, *, radius):
    wanted=predictions(before,ops,radius=radius)
    result={s["id"]:s for s in after["lines"]}
    check(len(result)==len(after["lines"]) and result==wanted, "实际走线不符合逐段动作，或存在额外改动")
    for key in ("unit","count","nets","rule","pair_cfg","layers","physical","frames","padCount",
                "arcs","polylines","standalone","pours","poured"):
        check(before[key]==after[key], "不可修改的设计条件发生变化 "+key)
    for key in ("fills","keepouts","vias","components","silk","pairs"):
        attr="name" if key=="pairs" else "id"
        check(sorted(before[key],key=lambda x:x[attr])==sorted(after[key],key=lambda x:x[attr]),
              "保护对象发生变化 "+key)
    old, new = risk_pairs(before), risk_pairs(after)
    check(new<=old,"有新的异对近距组合")
    return dict(segments=len(result),changed=len(ops),unchanged=len(result)-len(ops),
                old_risks=len(old),remaining_risks=len(new),new_risks=len(new-old))


def _evidence(root, stage, approved):
    docs=list(plain(root/stage).rglob("*.eprj3"))
    check(len(docs)==1, "需唯一的已关闭课题副本")
    index=plain(docs[0])
    check(index.is_relative_to(root) and index.parent.name==index.stem and manifest(index.parent)==approved,
          "设计文件与当时摘要不相符")
    return index


def replay(folder, layout, *, allow_landings, preview=False):
    """先复算改前快照，再读取当时动作及改后结果。输入仅限自建的四层 USB 课题。"""
    # 延迟导入，以便常规读数复核不会启动任何候选搜索。
    from src.inspection.practice_review import inspect, spacing_review
    root=plain(folder)
    def read(name):
        return load(plain(root/name))
    source=read("source-hashes.json")
    check(source["before"]==source["after"]==source["backup"], "原件或备份记录不一致")
    origin=_evidence(root,"backup",source["before"])
    spec,sch,raw=(read(f) for f in ("intent.json","before-sch.json","before-pcb.json"))
    check_parts(spec,raw)
    check(not sch["drc"] and all(v["ok"] for v in verify_schematic(spec,sch).values()), "改前原理连接不符")
    documents=list(origin.parent.rglob("*.epcb2"))
    check(len(documents)==1,"缺少原生过孔文件")
    board,_=bind_native(raw,native_records(documents[0])["VIA"])
    real=adapt(board,sch,normal(spec["nets"]),proofs=proofs_for(board,origin))
    checked=protected_view(real,layout["outlines"],margin_mil=layout["clock_margin_mil"],neck_mil=layout["neck_mil"])
    before=spacing_review(board,spec)
    check(before and before["native"] and before["issues"],"改前没有原生差分间距题目")
    legs=measure_pairs(sch,board,spec)
    check(all(r["drawn_mm"] is not None and not r["branches"] for p in legs["pairs"]
              for side in ("positive","negative") for r in p[side]["segments"]), "走线未组成完整链")
    ports=["UP","D1","D2","D3","D4"]
    series=[("PM_"+p+"_T","PM_"+p+"_C") for p in ports]
    plan=propose(checked["board"],real["nets"],{"Physics":{"Differential Pair":board["pair_cfg"]}},
                 zones=checked["zones"],skew_mil=5,series=series,radius=3,margin_mil=.25,
                 allow_landings=allow_landings)
    ops=plan["ops"]
    validate(raw,ops,plan["policy"])
    if preview:
        # 预演只读取改前实物几何及相应约束。绝不为候选填写原生 DRC 或保存回执。
        lines=list(predictions(board,ops,radius=3).values())
        sim=dict(board,lines=lines)
        change=check_change(board,sim,ops,radius=3)
        view=protected_view(dict(real,board=dict(real["board"],lines=lines)),layout["outlines"],
                            margin_mil=layout["clock_margin_mil"],neck_mil=layout["neck_mil"])
        nxt=measure_pairs(sch,sim,spec)
        prior,proposed=usb(board,sch,spec,legs)["summary"],usb(sim,sch,spec,nxt)["summary"]
        check(all(proposed[k]<=prior[k] for k in ("bend_risks","interpair_risks","nonunique_pairs",
                  "ti_delta_risks","ti_subpair_delta_flags")) and proposed["full_set"],
              "几何预演出现令其他信号退步的调整")
        check(manifest(origin.parent)==source["backup"],"预演期间来源变化")
        return dict(change=change,before=before["issues"],after=None,native=None,
                    predicted=plan["predicted"]["issues"],affected=before["affected"],
                    groups=len(before["pairs"]),protected_regions=len(board["keepouts"]),
                    connected=view["matched"],total=view["total"],steps=plan["steps"],
                    allow_landings=allow_landings,actions=ops,written=False,electrical_pass=None)
    disk=read("design-hashes.json")
    check(disk["saved"]==disk["reopened"], "改版保存、重开记录不一致")
    changed=_evidence(root,"design",disk["reopened"])
    check(read("ops.json")==dict(ops=ops,policy=plan["policy"]), "实际授权动作与复算不一致")
    receipt=read("edit-receipt.json")
    check(receipt["saved"] is True and receipt["results"]==[dict(id=v["id"],kind="trim") for v in ops],
          "实际编辑 ID 或确认结果不符")
    saved,after=read("saved.json"),read("re-pcb.json")
    change=check_change(raw,after,ops,radius=3)
    check(saved["drc"]==after["drc"] and check_change(raw,saved,ops,radius=3)==change, "保存与重开不一致")
    report=inspect(root,layout=layout)
    current=report["link"]["summary"]
    previous=usb(board,sch,spec,legs)["summary"]
    check(report["spacing"]==plan["predicted"] and not report["spacing"]["issues"]
          and current["five_width_hits"]==change["remaining_risks"]
          and all(current[k]<=previous[k] for k in ("bend_risks","interpair_risks","nonunique_pairs",
                                                      "ti_delta_risks","ti_subpair_delta_flags")),
          "重开后存在新增间距、等长、折角或非唯一性问题")
    check(manifest(origin.parent)==source["backup"] and manifest(changed.parent)==disk["reopened"],
          "只读回放期间工程有改动")
    return dict(change=change,before=before["issues"],after=report["spacing"]["issues"],
                affected=before["affected"],groups=len(before["pairs"]),protected_regions=report["protected"]["regions"],
                native=report["native"],steps=plan["steps"],allow_landings=allow_landings,actions=ops,
                written=False,electrical_pass=None)
