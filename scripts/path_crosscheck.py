"""离线交叉核验。独立枚举简单路径，不用主算法的桥标记作为预期结果。"""
from collections import Counter
from itertools import combinations
from pathlib import Path
from random import Random
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.inspection.pathnet import make_board, measure, limits, mark_bridges


def require(condition, context):
    # 即使 Python 启用了优化，也必须保留断言。
    if not condition:
        raise AssertionError(context)


def enumerate_routes(g, counts, label):
    adj = [[] for _ in g["nodes"]]
    for k, edge in enumerate(g["edges"]):
        a, b = edge["a"], edge["b"]
        adj[a].append((b, k))
        adj[b].append((a, k))
    require(not g["limited"], (label, g["name"], "当前网络无法完整核查"))
    pins = g["pins"]
    for i, j in combinations(range(len(pins)), 2):
        if pins[i]["state"] != "same" or pins[j]["state"] != "same":
            continue
        a, b = pins[i]["node"], pins[j]["node"]
        paths = []

        def dfs(v, vs, es):
            # 按边号区分重叠线。找到两条简单路径，就足以证实结果不唯一。
            if len(paths) >= 2:
                return
            if v == b:
                paths.append((vs, es))
                return
            for w, k in adj[v]:
                if w not in vs:
                    dfs(w, vs + [w], es + [k])

        dfs(a, [a], [])
        target = "coincident" if a == b else ("missing", "unique", "ambiguous")[len(paths)]
        result = measure(g, i, j)
        identity = label, g["name"], i, j
        require(result["kind"] == target, (identity, result["kind"], target))
        if target == "unique":
            vs, es = paths[0]
            require((result["vertices"], result["steps"]) == (vs, es), (identity, "顶点或边顺序"))
            require(result["branches"] == sum(len(adj[v]) > 2 for v in vs), (identity, "分支数"))
            widths = [g["edges"][e]["width"] for e in es]
            require(result["minimum_mm"] == (None if None in widths else min(widths)), (identity, "线宽"))
        else:
            require(result["length_mm"] is None and not result["steps"], (identity, "不能给出唯一路径"))
        counts[target] += 1


def randomized():
    rng, counts = Random(3901), Counter()
    for number in range(1200):
        n = rng.randint(2, 8)
        graph = dict(name="N", nodes=[dict(x=i, y=i*i, layer=1, kind="point") for i in range(n)],
                     pins=[dict(node=i, state="same", layer=1) for i in range(n)],
                     issues=[], limited=False, reasons=[], edges=[])
        for _ in range(rng.randint(0, 14)):
            a, b = rng.sample(range(n), 2)
            graph["edges"].append(dict(a=a, b=b, layer=1, length_pm=567000,
                                      width=rng.choice([.1, .2, .3]), bridge=False))
        mark_bridges(graph)
        enumerate_routes(graph, counts, number)
    require(sum(counts.values()) == 14850, "固定种子的核查规模发生变化")
    return counts


def snapshots():
    counts, boards = Counter(), 0
    for f in sorted((ROOT / "examples").glob("case0[1-5]/*.json")):
        data = json.loads(f.read_text(encoding="utf-8-sig"))
        if not isinstance(data, dict) or "board" not in data or "sch" not in data:
            continue
        boards += 1
        for graph in make_board(data["sch"], data["board"])["nets"]:
            enumerate_routes(graph, counts, f.relative_to(ROOT))
    require(boards >= 24 and sum(counts.values()) >= 1155, "随包样板快照或可核对端点对不足")
    return boards, counts


def fixture(pads, lines, vias=(), wrong=False):
    contacts = []
    for i, (x, y, layer) in enumerate(pads):
        p = dict(n=str(i), x=x, y=y, layer=layer, net="N")
        if layer == 12:
            p.update(plated=True, drill=["ROUND", 10, 10])
        contacts.append(p)
    pins = [dict(n=str(i), net="X" if wrong and not i else "N") for i in range(len(pads))]
    sch = dict(drc=[], map=[dict(ref="A", pins=pins)])
    board = dict(schema=1, unit="mil", nets=["N"], layers=[dict(id=i, type="SIGNAL") for i in (1, 2)],
                 count=2, padCount=len(pads), components=[dict(ref="A", pads=contacts)],
                 arcs=[], fills=[], pours=[], polylines=[], standalone=[],
                 drc={"pass": True, "issues": [], "groups": []},
                 lines=[dict(start=[x, y], end=[a, b], width=5, layer=l, net="N") for x, y, a, b, l in lines],
                 vias=[dict(net="N", type=0, x=x, y=y, diameter=20, hole=8) for x, y in vias])
    return make_board(sch, board)["nets"][0]


def synthetic():
    count = 0

    def verify(name, graph, bounds=None, **expected):
        nonlocal count
        actual = measure(graph, 0, 1, bounds)
        for k, value in expected.items():
            require(actual[k] == value, (name, k, actual[k], value))
        count += 1

    for x, y, holes in [(1, 2, [(0, 0)]), (2, 1, [(100, 0)]), (1, 1, [(0, 0), (100, 0)])]:
        g = fixture([(0, 0, x), (100, 0, y)], [(0, 0, 100, 0, 2)], holes)
        verify(f"单层焊盘处出入过孔 {x}→{y}", g, limits(vias="0"), status="stop",
               changes=len(holes), via_count=len(holes), over=["vias"])
    g = fixture([(0, 0, 1), (22, 0, 1)], [(0, 0, 11, 11, 1), (11, 11, 22, 0, 1)])
    verify("斜线合计后舍入", g, limits(length=".790262"), length_mm=.790263, over=["length"])
    g = fixture([(0, 0, 1), (100, 0, 1)], [(0, 0, 100, 0, 1)])
    verify("等于阈值", g, limits("2.54", ".127", "0"), status="info", over=[])
    verify("各差一个最小输入单位", g, limits("2.539999", ".127001"), status="stop", over=["length", "width"])
    arms = [(-10, 0, 10, 0, 1), (0, -10, 0, 10, 1)]
    pads = [(-10, 0, 1), (0, 10, 1)]
    verify("十字", fixture(pads, arms), kind="unique", branches=1, length_mm=.508)
    verify("端子异网", fixture(pads, arms, wrong=True), kind="pin", status="stop", length_mm=None)
    arms[1], pads[1] = (0, -10, 0, 10, 2), (0, 10, 2)
    verify("异层投影重合", fixture(pads, arms), kind="missing", hint=None)
    verify("跨层过孔", fixture(pads, arms, [(0, 0)]), kind="unique", changes=1, via_count=1)
    verify("镀孔焊盘", fixture(pads+[(0, 0, 12)], arms), kind="unique", changes=1, via_count=0)
    flat = [(0, 0, 1), (10, 0, 1)]
    verify("共线重合", fixture(flat, [(0, 0, 8, 0, 1), (10, 0, 5, 0, 1)]), kind="ambiguous")
    verify("极小间隙", fixture(flat, [(0, 0, 4, 0, 1), (4.0000001, 0, 10, 0, 1)]), kind="missing", hint=None)
    verify("邻近顶点", fixture(flat, [(0, 0, 4, 0, 1), (5, 0, 10, 0, 1)]),
           kind="missing", hint=dict(a=2, b=3, distance=25400))
    g = fixture([(0, 0, 1), (1, 0, 1)], [(0, 0, 0, 2, 1), (0, 2, 1, 2, 1), (1, 2, 1, 0, 1)])
    verify("迂回折线", g, limits(length=".1"), kind="unique", length_mm=.127, over=["length"])
    g = fixture([(0, 0, 1), (0, 1, 1)], [(0, 0, 2, 1, 1), (0, 1, 1, 0, 1)])
    verify("分数交点", g, kind="unique", branches=1, length_mm=.042879)
    loop = [(1, 0, 2, 1, 1), (2, 1, 1, 1, 1), (1, 1, 1, 0, 1)]
    verify("旁支成环", fixture([(0, 0, 1), (3, 0, 1)], [(0, 0, 3, 0, 1)] + loop),
           kind="unique", branches=1, length_mm=.0762)
    verify("主路成环", fixture([(1, 0, 1), (2, 1, 1)], loop), kind="ambiguous", length_mm=None)
    return count


if __name__ == "__main__":
    print("合成断言组数", synthetic())
    graphs = randomized()
    print("固定种子 3901，1200 张多重图，端点对", sum(graphs.values()), dict(graphs))
    boards, examples = snapshots()
    print("教学快照", boards, "可复核端点对", sum(examples.values()), dict(examples))
    print("仅复核中心线图。图中缺少路径不能单独证明物理断路。")
