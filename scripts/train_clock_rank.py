"""合成晶体模块候选，用独立单层八方向寻路结果训练排序器。无 EDA 依赖。"""
import argparse
from collections import Counter
from heapq import heappush, heappop
from itertools import combinations
import json
from math import dist, exp, sqrt
from pathlib import Path
from random import Random
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.learning.clock_rank import feature, score, FEATURES, VERSION

TRAIN = (752113, 160, (3,5,7))
HOLDOUT = (625017, 72, (4,6,8))
SIZE = 10
GRID = {(x,y) for x in range(-18,24) for y in range(29)}
STEPS = ((1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1))
NEIGHBORS = {p:tuple((q,1414 if dx and dy else 1000,((p[0]+dx,p[1]),(p[0],p[1]+dy)) if dx and dy else ())
                     for dx,dy in STEPS if (q:=(p[0]+dx,p[1]+dy)) in GRID) for p in GRID}


def _area(rect):
    x,y,u,v = rect
    return {(i,j) for i in range(x,u+1) for j in range(y,v+1)}


def _expand(points):
    # 预留一格异网铜间距，包括对角方向。
    return {(x+i,y+j) for x,y in points for i in (-1,0,1) for j in (-1,0,1)}


def _connect(start, goals, blocked):
    """以当前树的包围框为启发下界。对角步不能从被遮挡的格点间穿越。"""
    xs,ys = zip(*goals)
    l,b,r,t = min(xs),min(ys),max(xs),max(ys)
    queue = [(0,0,start)]
    best,prev = {start:0},{}
    while queue:
        _,length,p = heappop(queue)
        if length != best[p]:
            continue
        if p in goals:
            path = [p]
            while p!=start:
                p = prev[p]
                path.append(p)
            return length,path
        for q,step,sides in NEIGHBORS[p]:
            new = length+step
            if q in blocked or new>=best.get(q,10**9) or (sides and (sides[0] in blocked or sides[1] in blocked)):
                continue
            best[q],prev[q] = new,p
            x,y = q
            dx,dy = max(0,l-x,x-r),max(0,b-y,y-t)
            heappush(queue,(new+1000*max(dx,dy)+414*min(dx,dy),new,q))
    return None


def _attempt(one, two, occupied, loads_first):
    total = 0
    for net, other in ((one,two),(two,one)):
        forbidden = occupied | _expand(other)
        chip, xtal, cap, resistor = net
        tree = {xtal}
        for terminal in ((chip,cap,resistor) if loads_first else (chip,resistor,cap)):
            if terminal in forbidden:
                return None
            route = _connect(terminal,tree,forbidden)
            if route is None:
                return None
            length,path = route
            tree.update(path)
            total += length
        occupied = occupied | _expand(tree)
    return total


def label(points, obstacles):
    """两种网序 × 两种支路顺序。返回成功尝试中的最短总绘制长度，不声称全局最短。"""
    left,right = points[::2],points[1::2]
    blocked = set().union(*map(_area,obstacles))
    if not set(points)<=GRID-blocked or _expand(left).intersection(right):
        return None
    values = [_attempt(a,b,blocked,mode) for a,b in ((left,right),(right,left)) for mode in (True,False)]
    return min((v for v in values if v is not None),default=None)


def group(seed, pitches):
    rng = Random(seed)
    pitch = rng.choice(pitches)
    xi,xo = (0,0),(pitch,0)
    half = rng.choice((3,4)),2
    boxes = []
    for _ in range(rng.randrange(1,4)):
        x,y = rng.randint(-10,10),rng.randint(2,14)
        boxes.append((x,y,x+rng.randint(1,6),y+rng.randint(1,4)))
    occupied = set().union(*map(_area,boxes))
    layouts, seen = [], set()
    for _ in range(2000):
        x,y = rng.randint(-8,13), rng.randint(8,21)
        a,b = half
        dx,dy = rng.choice(((a,b),(-b,a),(-a,-b),(b,-a)))
        rx,ry = abs(dx),abs(dy)
        y1,y3 = (x-dx,y-dy),(x+dx,y+dy)
        # 晶体包围盒、两只负载和反馈实体先检查相互冲突。此预筛不依赖学习结果。
        c1 = (x-rx-3,y+rng.randint(-ry,ry))
        c2 = (x+rx+3,y+rng.randint(-ry,ry))
        if rng.randrange(2):
            c1,c2 = c2,c1
        h = y+rng.choice((-1,1))*(ry+3)
        r1,r2 = (x-2,h),(x+2,h)
        if rng.randrange(2):
            r1,r2 = r2,r1
        points = (xi,xo,y1,y3,c1,c2,r1,r2)
        if points in seen:
            continue
        bodies = [_area((x-rx,y-ry,x+rx,y+ry)),_area((x-2,h-1,x+2,h+1)),
                  _expand([c1]),_expand([c2])]
        if any(not part<=GRID or part & occupied for part in bodies) or any(a & b for a,b in combinations(bodies,2)):
            continue
        layouts.append(points)
        seen.add(points)
        if len(layouts)==SIZE:
            return layouts,tuple(boxes)
    raise ValueError(f"几何组 {seed} 未能生成足量布局，停止而非跳题")


def collect(config):
    seed,count,pitches = config
    samples = []
    for index in range(count):
        layouts, boxes = group(seed+index,pitches)
        costs = [label(p,boxes) for p in layouts]
        samples.append((layouts,boxes,costs))
    return samples


def fit(samples):
    # 只在同组比较，标签先判断是否实测连通，再按独立寻路的总绘制长度。失败不填造长度。
    pairs = []
    for layouts,boxes,costs in samples:
        vectors = [feature(*p,boxes) for p in layouts]
        for i,j in combinations(range(len(costs)),2):
            if costs[i]==costs[j]:
                continue
            if costs[i] is None or (costs[j] is not None and costs[i]>costs[j]):
                i,j = j,i
            pairs.append([b-a for a,b in zip(vectors[i],vectors[j])])
    if not pairs:
        raise ValueError("缺少可用于训练的成对标签")
    scales = [max(.1,sqrt(sum(x*x for x in col)/len(pairs))) for col in zip(*pairs)]
    examples = [tuple(x/s for x,s in zip(row,scales)) for row in pairs]
    rng = Random(TRAIN[0])
    w = [0.]*len(FEATURES)
    for epoch in range(20):
        rng.shuffle(examples)
        for row in examples:
            gap = sum(x*y for x,y in zip(w,row))
            gain = .04/(1+epoch)/(1+exp(min(gap,50)))
            for i,x in enumerate(row):
                w[i] += gain*x
    return [round(x/s,9) for x,s in zip(w,scales)],len(pairs)



def baseline_center(p):
    return dist(tuple(x+y for x,y in zip(*p[:2])),tuple(x+y for x,y in zip(*p[2:4])))/2


def baseline_direct(p):
    return dist(p[0],p[2])+dist(p[1],p[3])


def baseline_branches(p):
    return sum(dist(leg[1],q) for leg in (p[::2],p[1::2]) for q in (leg[0],leg[2],leg[3]))


def evaluate(config, groups, weights):
    methods = {"center":baseline_center, "direct":baseline_direct, "branches":baseline_branches,
               "learned":None}
    results,elapsed,records = {},{},[]
    for i,(_,_,costs) in enumerate(groups):
        records.append(dict(seed=config[0]+i,costs=costs,orders={}))
    for key, baseline in methods.items():
        counts = Counter({k:0 for k in ("top1","top3","failed_first","failed_three","first_feasible")})
        failed = []
        start = perf_counter()
        for record,(layouts,boxes,costs) in zip(records,groups):
            values = [baseline(p) if baseline else score(weights,*p,boxes) for p in layouts]
            order = sorted(range(len(values)),key=values.__getitem__)
            record["orders"][key] = order
            valid = [v for v in costs if v is not None]
            first = costs[order[0]]
            top = [costs[i] for i in order[:3]]
            counts["top1"] += bool(valid) and first==min(valid)
            counts["top3"] += bool(valid) and min(valid) in top
            counts["first_feasible"] += first is not None
            counts["failed_first"] += first is None
            counts["failed_three"] += all(x is None for x in top)
            if first is None:
                failed.append(record["seed"])
        elapsed[key+"_ms"] = round(1000*(perf_counter()-start),3)
        results[key] = dict(counts,first_failed_seeds=failed)
    return dict(groups=len(groups),pitches=config[2],candidates=len(groups)*SIZE,
                failed_candidates=sum(v is None for _,_,rows in groups for v in rows),
                failed_groups=[r["seed"] for r in records if all(c is None for c in r["costs"])],
                methods=results,records=records),elapsed


def run():
    timing, groups = {},{}
    # 在读取留出组前完成全部拟合。不同间隔和端距之比仍可区分旋转、平移或缩放后的题族。
    start = perf_counter()
    samples = collect(TRAIN)
    timing["train_geometry_s"] = round(perf_counter()-start,4)
    start = perf_counter()
    weights,pairs = fit(samples)
    timing["fit_s"] = round(perf_counter()-start,4)
    for key, config in (("train",TRAIN),("validation",HOLDOUT)):
        if key=="validation":
            start = perf_counter()
            samples = collect(config)
            timing["validation_geometry_s"] = round(perf_counter()-start,4)
        groups[key],timing[key] = evaluate(config,samples,weights)
    return dict(version=VERSION,features=FEATURES,weights=weights,pairs=pairs,
                unit="单层格点，正交步1000、斜步1414；失败为null，首选和前三按整组最短可行者计",
                **groups,timing=timing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--out",type=Path,help="只在 runs 下新建候选参数与逐组结果")
    target.add_argument("--check",type=Path,help="重训并逐组对照原始结果，计时除外")
    args = parser.parse_args()
    path = (args.out or args.check).resolve()
    root = ROOT/"runs"
    if root.resolve()!=root or not path.is_relative_to(root) or path.suffix!=".json":
        parser.error("仅支持本树 runs 下的 JSON")
    if args.out and path.exists():
        parser.error("保留已有记录，请选择新文件")
    report = run()
    raw = json.dumps(report,ensure_ascii=False,allow_nan=False,sort_keys=True)
    if args.check:
        old = json.loads(path.read_text(encoding="utf8"))
        now = json.loads(raw)
        if not old.pop("timing",None) or not now.pop("timing",None) or old!=now:
            raise SystemExit("重训结果或逐题记录不一致")
        print("模型和全部逐组结果复算一致")
    else:
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("x",encoding="utf8") as f:
            f.write(raw)
    print("权重",report["weights"],"偏好对",report["pairs"])
    print("秒与毫秒",report["timing"])
    for key in ("train","validation"):
        data = report[key]
        print(key,data["groups"],"组；未布通候选",data["failed_candidates"],"整组失败",data["failed_groups"])
        for name,result in data["methods"].items():
            print(name,{k:v for k,v in result.items() if k!="first_failed_seeds"})


if __name__ == "__main__":
    main()
