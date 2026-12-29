"""4/6/8 层教学试算。只生成内存提案，不连接编辑器，不授予写入权限。"""
from copy import deepcopy
from itertools import chain
from math import dist, fsum

from src.eda.client import Refusal, check
from src.geometry.contact import connectivity
from src.pcb.actions import MIL, pins, policy, validate, xy
from src.routing.practice_audit import validate_result
from src.routing.practice_geometry import Field
from src.routing.practice_search import Limit, Search, groups, merge


def preview(board, proposal):
    """只向新副本加入本轮线与通孔。不得把原有 DRC 状态当成新布线的结果。"""
    out = deepcopy(board)
    out.pop("drc", None)
    ops = proposal["ops"]
    if ops:
        validate(board, ops, policy(board, nets=proposal["nets"], kinds=["line", "via"]))
    for op in deepcopy(ops):
        kind = op.pop("kind")
        if kind == "line":
            check(set(op) == {"net", "layer", "start", "end", "width"}, "走线字段不符")
            out["lines"].append(dict(op, id=f"practice-L{len(out['lines'])}", locked=False))
        else:
            check(kind == "via" and set(op) == {"net", "at", "hole", "diameter"}, "通孔字段不符")
            x, y = op.pop("at")
            out["vias"].append(dict(op, id=f"practice-V{len(out['vias'])}", locked=False, x=x, y=y,
                                    layer=12, type=0, blind="", rot=0))
    return out


def _order(board, nets, selected, pairs):
    check(selected is None or (type(selected) in (tuple, list) and selected and
          len(set(selected)) == len(selected) and set(selected) <= set(nets)), "所选网络为空、重复或不在全网表中")
    chosen = sorted(nets) if selected is None else list(selected)
    priority = []
    check(type(pairs) in (list, tuple), "差分几何组应为成对网名")
    for pair in pairs:
        check(type(pair) in (tuple, list) and len(pair) == 2
              and all(n in chosen and len(nets[n]) == 2 for n in pair), "差分组需要两个已选的双端网络")
        priority.extend(pair)
    check(len(priority) == len(set(priority)), "差分组不能复用网络")
    coords = pins(board)
    if selected is None:
        def span(n):
            pts = [xy(coords[label]) for label in nets[n]]
            return len(pts), dist(pts[0], pts[-1])
        chosen.sort(key=span)
    return priority + [n for n in chosen if n not in priority]


def _stats(ops):
    lines = [s for s in ops if s["kind"] == "line"]
    return dict(tracks=len(lines), vias=len(ops)-len(lines),
                added_mm=round(MIL*fsum(dist(s["start"], s["end"]) for s in lines), 6))


def _components(clusters, labels):
    # 选中的地脚可以通过同网原铜或先前阶段的通孔接入一个公共分量。
    return [group for group in clusters if any(obj.pin in labels for obj in group)]


def _plan(board, nets, selected, pairs, obstacles, width_mil, budget, allow_partial, routing_layers, targets):
    check(type(allow_partial) is bool and type(budget) is int and 1 <= budget <= 300000, "请核对部分结果开关与预算")
    field = Field(board, nets, width_mil, obstacles)
    layers = field.layers if routing_layers is None else routing_layers
    check(type(layers) in (tuple, list) and layers and all(type(k) is int and k in field.active for k in layers)
          and len(set(layers)) == len(layers), "所选布线层不存在或重复")
    chosen = _order(board, nets, selected, pairs)
    targets = {} if targets is None else targets
    check(type(targets) is dict and set(targets) <= set(chosen), "局部焊盘必须属于目标网络")
    for n, labels in targets.items():
        check(type(labels) is list and len(labels) == len(set(labels)) >= 2
              and set(labels) <= set(nets[n]), "局部目标至少包含两个不同的同网焊盘 "+n)
    search = Search(field, layers, budget)
    actual, ops, failed = [], [], {}
    for net in chosen:
        prior = [o for o in field.original if o.net == net]
        labels = set(targets.get(net, nets[net]))
        clusters = groups(prior)
        components = _components(clusters, labels)
        if len(components) == 1 and all(any(o.pin for o in group) for group in clusters):
            continue
        staged, copper = [], []
        try:
            check(all(any(o.pin for o in group) for group in clusters), f"{net} 含不接焊盘的独立铜组")
            check(not any(v["net"] == net and v["locked"] for v in chain(board["lines"], board["vias"])),
                  f"{net} 含锁定铜线或孔")
            while len(components) > 1:
                additions, objects = search.connect(net, components, copper)
                check(len(ops)+len(staged)+len(additions) <= 350, "单阶段超过 350 项，请分批选择网络")
                staged.extend(additions)
                copper.extend(objects)
                clusters = merge(clusters, objects)
                merged = _components(clusters, labels)
                check(len(merged) < len(components), f"{net} 候选未能合并连通分量")
                components = merged
        except Refusal as exc:
            if not allow_partial:
                raise Refusal(f"{net} 停止，{exc}") from exc
            # 整网提交到预演几何。多端网络中途受阻时，丢弃这个网的所有尝试。
            failed[net] = str(exc)
            if isinstance(exc, Limit):
                break
            continue
        ops.extend(staged)
        actual.append(net)
        for obj in copper:
            field.add(obj)
        field.original.extend(copper)

    proposal = dict(ops=ops, nets=actual)
    after = preview(board, proposal)
    # 再从桥接器格式构建一次几何，不依赖搜索器对连通分量和过孔跨度的判断。

    state = connectivity(after, nets)
    check(not state["unknown"] and not state["shorts"], "预演成板存在短路或未知图元")
    remaining = sorted(n for n, d in state["nets"].items() if not d["connected"])
    unfinished = [n for n in remaining if n in chosen and
                  not any(set(targets.get(n, nets[n])) <= set(g) for g in state["nets"][n]["groups"])]
    check(not set(actual).intersection(unfinished), "预演未能独立证实目标焊盘连通")
    check(allow_partial or not unfinished, "尚有指定网络未连通")
    unselected = sorted(set(nets)-set(chosen))
    stats = {n: _stats([s for s in ops if s["net"] == n]) for n in chosen}
    paired = [dict(nets=list(pair), added_skew_mm=round(abs(stats[pair[0]]["added_mm"]-stats[pair[1]]["added_mm"]), 6)
                   if all(n in actual for n in pair) else None) for pair in pairs]
    proposal["summary"] = dict(**_stats(ops), selected=chosen, targets=deepcopy(targets), unselected=unselected, remaining=remaining,
                               failed=failed, unattempted=sorted(set(unfinished)-set(failed)),
                               complete=not (remaining or failed or unselected), layers=list(layers),
                               width_mil=field.width, expanded=search.expanded, budget=budget,
                               by_net=stats, pairs=paired,
                               scope="离线教学几何，仅计新增走线，不含孔深、阻抗或时延。未做原生 DRC。")
    validate_result(board, after, nets, proposal, obstacles=obstacles, routing_layers=layers,
                    width_mil=width_mil, require_drc=False)
    return proposal


def plan(board, nets, *, selected=None, pairs=(), obstacles=(), width_mil=None,
         budget=30000, allow_partial=False, routing_layers=None, targets=None):
    """nets 为全网表。selected 给定本阶段次序，pairs 优先，默认任一失败即停止。

    targets 可为大网络指定本阶段必须连成一组的焊盘。下一阶段复用至少一个已连焊盘。
    obstacles 每项含 layers 层号列表及 box 左下、右上坐标。width_mil 仅影响新增线宽。
    routing_layers 只限定新增线，通孔始终贯穿全部活动铜层。
    """
    try:
        return _plan(board, nets, selected, pairs, obstacles, width_mil, budget, allow_partial, routing_layers, targets)
    except (KeyError, ValueError, IndexError, TypeError, ArithmeticError, AttributeError) as exc:
        raise Refusal(f"多层几何或规则资料不完整，{exc}") from exc
