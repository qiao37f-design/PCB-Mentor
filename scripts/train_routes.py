"""用自建平面任务训练候选排序器。只产出新目录，不替换已随库保存的参数。"""
import argparse
from hashlib import sha256
import json
from math import dist
from pathlib import Path
from random import Random
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eda.client import check, load, save
from src.geometry.contact import Copper
from src.learning.route_rank import MODEL, fit, scorer
from src.pcb.actions import MIL
from src.routing.learned import geometry
from src.routing.search import Task, candidates, compatible, cost, legal, solve

TRAIN = (("one", 101, 32), ("parallel", 202, 32))
TEST = (("fan", 303, 24), ("turn", 404, 24))
BUDGET = 8


def generated(family, seed, number):
    """仅由几何构造训练题，不读取工程或现成答卷。"""
    rand = Random(seed)
    for i in range(number):
        # 各族的端点拓扑固定，禁行区、斜度与线宽按独立种子变化。
        if family == "one":
            pairs = [(60, rand.randrange(160, 260), 540, rand.randrange(160, 260))]
        elif family == "parallel":
            pairs = [(60, y, 540, y + rand.randrange(-50, 51)) for y in (110, 300)]
        elif family == "fan":
            pairs = [(75, y, 520, z + rand.randrange(-18, 19))
                     for y, z in ((145, 65), (210, 210), (275, 355))]
        elif family == "turn":
            pairs = [(60, 330, 445, rand.randrange(216, 254)), (90, 220, rand.randrange(248, 364), 50)]
        else:
            raise ValueError(family)
        width = rand.choice([8, 10, 12])
        fixed, nets = [], []
        for j, (x, y, u, v) in enumerate(pairs):
            net, a, b = f"N{j}", (x, y), (u, v)
            nets.append((net, a, b))
            for q in (a, b):
                fixed.append((Copper(str(q), net, frozenset([1]), q, q, 13), 6))
            # 包括无需绕行、居中遮挡和偏置障碍三类。与铜无关的障碍只限线，不能穿过端点。
            for k in range((i + j) % 3):
                t = rand.uniform(.25, .75)
                cx, cy = round(x + (u-x)*t), round(y + (v-y)*t) + rand.randrange(-45, 46)
                w, h = rand.randrange(13, 36), rand.randrange(10, 37)
                fixed.append((Copper(f"Z{j}{k}", "", frozenset([1]), (cx-w, cy-h), (cx+w, cy+h), rect=True), 5))
        yield f"{family}-{i:02}", Task((0, 0, 600, 420), tuple(nets), tuple(fixed), width, 5, 12)


def fingerprint(task):
    value = [task.frame, task.pairs, task.width, task.gap, task.edge,
             [(obj.net, obj.box, obj.rect, gap) for obj, gap in task.fixed]]
    return sha256(json.dumps(value, separators=(",", ":")).encode()).hexdigest()


def oracle(task, rows):
    # 穷举硬条件允许的组合。剩余网络即使都取最短也无望改善时才剪枝。
    feasible = [sorted((p for p in row if legal(task, p)), key=lambda p: (*cost([p]), p.points)) for row in rows]
    if not all(feasible):
        return None
    best = None

    def visit(picked):
        nonlocal best
        if len(picked) == len(feasible):
            if best is None or cost(picked) < cost(best):
                best = picked
            return
        i = len(picked)
        for path in feasible[i]:
            lower = sum(p.length for p in picked) + path.length + sum(row[0].length for row in feasible[i+1:])
            if best and lower > cost(best)[0] + 1e-6:
                break
            if all(compatible(task, x, path) for x in picked):
                visit(picked + (path,))

    visit(())
    return best


def train():
    differences, records = [], []
    for group in TRAIN:
        for name, task in generated(*group):
            rows = candidates(task)
            best = oracle(task, rows)
            start = len(differences)
            if best:
                for winner, row in zip(best, rows):
                    for p in row:
                        # 同代价的可行路线不强行标成负例。
                        if cost([winner]) == cost([p]) and legal(task, p):
                            continue
                        delta = tuple(round(a-b, 10) for a, b in zip(p.features, winner.features))
                        if any(delta):
                            differences.append(delta)
            records.append(dict(name=name, geometry=fingerprint(task), comparisons=len(differences)-start,
                                best=cost(best) if best else None))
    return fit(differences), records


def check_result(task, result):
    # 不接受未完成的多网答案。实际 EDA 入口还会走独立铜连通及规则矩阵检查。
    check(len(result) == len(task.pairs), "网络不全")
    for i, (path, (net, a, b)) in enumerate(zip(result, task.pairs)):
        check((path.net, path.points[0], path.points[-1]) == (net, a, b) and legal(task, path)
              and all(compatible(task, path, prev) for prev in result[:i]), "结果违反几何约束")


def evaluate(task, rank):
    rows = candidates(task)
    best = oracle(task, rows)
    record = dict(geometry=fingerprint(task), reference=cost(best) if best else None, methods={})
    for name, score in (("shortest", lambda p: 0),
                        ("fixed", lambda p: p.features[0] + .1*p.features[1] + p.features[3]),
                        ("trained", rank)):
        result, count = solve(task, rows, score, BUDGET)
        if result:
            check_result(task, result)
            check(best and cost(result) >= cost(best), "搜索与穷举不一致")
        record["methods"][name] = dict(examined=count, cost=cost(result) if result else None)
    return record


def run(out, check_model=False):
    model, training = train()
    save(out / "route_rank.json", model)
    if check_model:
        check(load(MODEL) == model, "重训参数不符，未覆盖随包模型")
    rank = scorer(model)
    testing = {name: evaluate(task, rank) for group in TEST for name, task in generated(*group)}
    fingerprints = [d["geometry"] for d in [*training, *testing.values()]]
    check(len(set(fingerprints)) == len(fingerprints), "训练和测试出现重复任务")
    scores = {}
    for method in ("shortest", "fixed", "trained"):
        rows = [r["methods"][method] for r in testing.values()]
        scores[method] = dict(solved=sum(bool(r["cost"]) for r in rows),
                              examined=sum(r["examined"] for r in rows),
                              optimal=sum(bool(r["reference"]) and r["methods"][method]["cost"] == r["reference"]
                                          for r in testing.values()))
    common = [r for r in testing.values() if all(x["cost"] for x in r["methods"].values())]
    for method in scores:
        metrics = [v["methods"][method]["cost"] for v in common]
        scores[method].update(common_mm=round(sum(v[0] for v in metrics)*MIL, 6),
                              common_bends=sum(v[1] for v in metrics))
    result = dict(train=TRAIN, test=TEST, budget=BUDGET, train_tasks=len(training), test_tasks=len(testing),
                  comparisons=model["pairs"], reference_solved=sum(bool(r["reference"]) for r in testing.values()),
                  common=len(common), scores=scores)
    save(out / "tasks.json", dict(training=training, testing=testing))
    save(out / "summary.json", result)
    print(json.dumps(result, ensure_ascii=False), flush=True)
    # 两份既有样板同拓扑，单独列出，绝不把电阻差异算作独立测试拓扑。
    real = {}
    for current in ("2mA", "4mA"):
        source = load(ROOT / "examples/case04" / (current + ".json"))
        board = dict(source["board"], lines=[])
        real[current] = {}
        for variant, obstacles in (("normal", []), ("blocked", [[278, -345, 320, -305]]),
                                   ("wall", [[10, -290, 590, -280]])):
            task = geometry(board, source["spec"], obstacles)
            real[current][variant] = evaluate(task, rank)
    check(real["2mA"] == real["4mA"], "两版焊盘几何或结果已不同，必须重新划分")
    save(out / "case04.json", real)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", action="store_true", help="核对随包参数是否可复现")
    args = parser.parse_args()
    if args.out:
        target = args.out
        target.mkdir(parents=True)
    else:
        base = ROOT / "runs"
        check(not base.is_symlink() and not base.is_junction(), "输出路径不能是链接")
        base.mkdir(exist_ok=True)
        target = Path(tempfile.mkdtemp(dir=base, prefix="route-training-"))
    print("本次训练", target, flush=True)
    run(target, args.check)
