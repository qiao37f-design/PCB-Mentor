"""用固定种子构造独立局部几何，对候选做精检后训练成对线性排序器。"""
import argparse
from hashlib import sha256
import json
from math import dist, exp
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.geometry.contact import Copper
from src.routing import learned_hints as hints
from src.routing.local_geometry import TOP
from src.routing.local_route import _issue, _length
from src.routing.search import Task

TRAIN = (57391, 480)
VALID = (87617, 192)


def cases(seed, count):
    """只生成局部几何。受阻及封闭案例和成功案例使用同一条评测路径。"""
    rng = Random(seed)
    for idx in range(count):
        width = rng.choice((5, 7.5, 8, 10, 12, 15))
        gap = rng.choice((4, 5.5, 6, 8, 10))
        clearance = width/2+gap
        count_gates = rng.choice((1, 1, 2, 2, 3, 3, 4))
        step = 2*clearance + rng.randint(12, 46)
        span = step*(count_gates+1)
        rise = rng.choice((0, 0, 0, rng.randint(-28, 28)))
        height = rng.randint(70, 142)
        origin = rng.randint(-100000, 100000)/100, rng.randint(-100000, 100000)/100
        swap, reverse = rng.randrange(2), rng.choice((1, -1))

        def at(x, y):
            p = (y, reverse*x) if swap else (reverse*x, y)
            return tuple(round(v+offset, 2) for v, offset in zip(p, origin))

        a, b = at(0, 0), at(span, rise)
        corners = list(zip(at(-80, -height), at(span+80, height)))
        frame = tuple(map(min, corners))+tuple(map(max, corners))
        fixed = []
        side = rng.choice((-1, 1))
        closed = rng.randrange(18) == 0
        for k in range(count_gates):
            x = (k+1)*step + rng.randint(-4, 4)
            w = rng.randint(2, 8)
            y = rng.randint(1, 18)
            lo, hi = -y, rng.randint(1, 18)
            if closed and k == 0:
                lo, hi = -height+1, height-1
            elif rng.randrange(3):
                if side > 0:
                    hi = height-1
                else:
                    lo = -height+1
            side = -side
            if rng.randrange(4) == 0:
                obj = Copper(str(k), "邻铜", TOP, at(x, lo), at(x, hi), w)
            else:
                obj = Copper(str(k), "", TOP, at(x-w, lo), at(x+w, hi), rect=True)
            fixed.append((obj, gap))
        # 邻近焊盘、短线使几何最短的肩部不一定可行。
        for k in range(rng.randrange(4)):
            x = rng.randint(12, int(span)-12)
            y = rng.choice((-1, 1))*rng.randint(15, 47)
            radius = rng.randint(3, 10)
            end = x+rng.choice((0, 0, 10))
            fixed.append((Copper("铜"+str(k), "邻铜", TOP, at(x,y), at(end,y),
                                 radius, pin="引脚" if x==end else ""), gap))
        if idx % 2:
            fixed.append((Copper("左端", "待连", TOP, at(-30,0), a, width/2), gap))
        if idx % 3:
            fixed.append((Copper("右端", "待连", TOP, b, at(span+30,rise), width/2), gap))
        task = Task(frame, (), tuple(fixed), width, gap, rng.choice((5, 8, 10)))
        yield idx, count_gates, task, a, b


def labelled(config):
    for idx, n, task, a, b in cases(*config):
        rows = []
        for path, vector in hints.candidates(task, "待连", a, b):
            issue = _issue(task, "待连", path)
            rows.append((path, vector, issue, round(_length(path)/dist(a,b), 8)))
        yield idx, n, rows


def fit(samples):
    # 仅在同一块板、同一对端点内比较；无合法标签的题不臆造赢家。
    pairs = []
    for _, _, rows in samples:
        valid = [r for r in rows if not r[2]]
        if not valid:
            continue
        best = min(valid, key=lambda r: (r[3], len(r[0])))
        for path, vector, issue, length in rows:
            if issue or (length,len(path)) > (best[3],len(best[0])):
                pairs.append(tuple(a-b for a,b in zip(vector,best[1])))
    weights = [0.0]*len(hints.FEATURES)
    rng = Random(TRAIN[0])
    for epoch in range(32):
        rng.shuffle(pairs)
        for delta in pairs:
            margin = sum(w*x for w,x in zip(weights,delta))
            gain = .15/(1+.1*epoch)/(1+exp(min(60,margin)))
            for i,x in enumerate(delta):
                weights[i] += gain*x
    return tuple(round(x,7) for x in weights), len(pairs)


def report(config, samples, weights):
    result = dict(seed=config[0], tasks=len(samples), candidates=0, eligible=0,
                  shortest_first=0, generated_first=0, ranked_first=0, ranked_eight=0,
                  failed=[], first_miss=[], groups={})
    for idx, n, rows in samples:
        result["candidates"] += len(rows)
        paths, _ = hints.order(((p,v) for p,v,_,_ in rows), weights)
        ok = {p for p, _, issue, _ in rows if not issue}
        group = result["groups"].setdefault(n, [0,0,0])
        group[0] += 1
        result["eligible"] += bool(ok)
        if rows:
            result["generated_first"] += rows[0][0] in ok
            result["shortest_first"] += min(rows,key=lambda r:(r[3],len(r[0]),r[0]))[0] in ok
        if paths and paths[0] in ok:
            result["ranked_first"] += 1
            group[1] += 1
        elif ok:
            result["first_miss"].append(idx)
        if any(p in ok for p in paths):
            result["ranked_eight"] += 1
            group[2] += 1
        else:
            reason = "未生成" if not rows else ("前八条未命中" if ok else "精检均拒绝")
            result["failed"].append([idx,reason])
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check",action="store_true",help="只复算，核对模型与训练、校验记录")
    args = ap.parse_args()
    train = list(labelled(TRAIN))
    weights, count = fit(train)
    model = dict(version=1,features=list(hints.FEATURES),weights=weights,pairs=count,
                 train=report(TRAIN,train,weights),validation=report(VALID,list(labelled(VALID)),weights))
    raw = (json.dumps(model,ensure_ascii=False,indent=2)+"\n").encode()
    digest = sha256(raw).hexdigest()
    print(digest, weights, count)
    for split in ("train", "validation"):
        print(split, {k:v for k,v in model[split].items() if not isinstance(v,list)})
    if args.check:
        if raw != hints.MODEL.read_bytes().replace(b"\r\n",b"\n") or hints.DIGEST!=digest:
            raise SystemExit("模型、摘要或评测记录与复算不一致")
    else:
        hints.MODEL.write_bytes(raw)


if __name__ == "__main__":
    main()
