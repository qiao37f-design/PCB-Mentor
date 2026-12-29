"""用独立的单网障碍练习训练补线路径排序，仅学习检查顺序，不替代几何验证。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eda.client import check, fresh_dir, load, save
from src.geometry.contact import Copper
from src.learning.route_rank import fit
from src.routing.search import Task, candidates, legal
from scripts.train_routes import fingerprint

# 三份数据的生成种子与规模共同冻结，后两份只允许评估。
SETS = {"train": (184201, 144), "validation": (195626, 72), "challenge": (730195, 96)}
MODEL = ROOT / "src/learning/route_advisor.json"
REPORT = ROOT / "reports/route_learning/advisor.json"


def generate(group):
    seed, count = SETS[group]
    rng = Random(seed)
    for i in range(count):
        w, gap = rng.choice((8,10,12)), rng.choice((4,5,6))
        y = rng.randrange(110,270)
        z = y if i%3==0 else y + rng.randrange(-74,75)
        a, b = (50,y), (490,z)
        fixed = []
        # 居中遮挡、偏置遮挡、无障碍和完全堵塞都保留。新场景另含异网线段。
        if i%12 == 0:
            fixed.append((Copper("wall","",frozenset([1]),(226,0),(270,380),rect=True),gap))
        elif i%12 != 1:
            for n in range(1+(i%4)):
                x = rng.randrange(100,438)
                cy = round(y+(z-y)*(x-50)/440) + rng.randrange(-13 if n==0 else -84,14 if n==0 else 85)
                dx, dy = rng.randrange(8,32), rng.randrange(7,44)
                if group=="challenge" and n==1:
                    copper = Copper(str(n),"B",frozenset([1]),(x-dx,cy-dy),(x+dx,cy+dy),w/2)
                elif i%3 == 2 and n>0:
                    copper = Copper(str(n),"B",frozenset([1]),(x,cy),(x,cy),min(dx,dy))
                else:
                    copper = Copper(str(n),"",frozenset([1]),(x-dx,cy-dy),(x+dx,cy+dy),rect=True)
                fixed.append((copper,gap))
        task = Task((0,0,540,380),(("A",a,b),),tuple(fixed),w,gap,10)
        rows = sorted(candidates(task)[0],key=lambda p:(p.length,p.bends,p.points))
        yield i, task, rows, [legal(task,p) for p in rows]


def training():
    pairs, ids = [], []
    for _, task, rows, valid in generate("train"):
        ids.append(fingerprint(task))
        if not any(valid):
            continue
        best = rows[valid.index(True)]
        for other in rows:
            if other != best:
                pairs.append([round(b-a,9) for a,b in zip(best.features,other.features,strict=True)])
    model = fit(pairs, epochs=40)
    model.update(task="partial-track-1", samples=len(ids),
                 input_sha256=sha256("".join(ids).encode()).hexdigest())
    return model, ids


def evaluate(group, rank, seen):
    from src.learning.route_advisor import bands
    result=[]
    for i,task,rows,valid in generate(group):
        key=fingerprint(task)
        check(key not in seen,"练习重复或评估数据与训练样本重合")
        seen.add(key)
        plain=list(range(len(rows)))
        # 尝试第一条最短路线，只有受阻才考虑重新排序。每一次精确检查都计入预算。
        assist=plain[:1]+sorted(plain[1:], key=lambda k:(rank(rows[k].features),k))
        # 实际使用时，模型只在同一长度档内重排。保留未分档的初次结果，便于量化代价。
        lengths=[r.length for r in rows]
        fixed=sorted(plain,key=lambda k:(round(rows[k].length,7),len(rows[k].points),rows[k].points))
        grouped=fixed[:1]
        for lo,hi in bands([lengths[k] for k in fixed]):
            grouped.extend(sorted(fixed[lo:hi],key=lambda k:rank(rows[k].features)))
        def find(order):
            for steps,k in enumerate(order,1):
                if valid[k]:
                    return {"checks":steps,"mm":round(rows[k].length*.0254,6)}
            return {"checks":len(order),"mm":None}
        result.append(dict(number=i+1,geometry=key,candidates=len(rows),rules=find(plain),assist=find(assist),deployed=find(grouped)))
    summary={}
    for key in ("rules","assist","deployed"):
        answers=[item[key] for item in result]
        solved=[a for a in answers if a["mm"] is not None]
        summary[key]=dict(solved=len(solved),within4=sum(a["checks"]<=4 for a in solved),
                          checks=sum(a["checks"] for a in answers),
                          total_mm=round(sum(a["mm"] for a in solved),6))
    summary.update(better=sum(r["assist"]["checks"] < r["rules"]["checks"] for r in result),
                   worse=sum(r["assist"]["checks"] > r["rules"]["checks"] for r in result))
    summary.update(deployed_better=sum(r["deployed"]["checks"] < r["rules"]["checks"] for r in result),
                   deployed_worse=sum(r["deployed"]["checks"] > r["rules"]["checks"] for r in result))
    return dict(tasks=len(result),summary=summary,rows=result)


def compute():
    model, ids=training()
    check(len(set(ids))==len(ids),"训练任务重复")
    from src.learning.route_advisor import scoring
    rank=scoring(model)
    seen=set(ids)
    groups={name:evaluate(name, rank, seen) for name in ("validation","challenge")}
    return model,groups


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,help="另存到一个新目录")
    parser.add_argument("--check",action="store_true",help="比对登记的参数和逐题结果")
    args=parser.parse_args()
    model,groups=compute()
    if args.check:
        for obj,path in ((model,MODEL),(groups,REPORT)):
            check(json.dumps(obj,sort_keys=True)==json.dumps(load(path),sort_keys=True),"重算差异 "+path.name)
    if args.out:
        target=fresh_dir(args.out)
        save(target/MODEL.name,model)
        save(target/REPORT.name,groups)
    print(json.dumps({"samples":model["samples"],"pairs":model["pairs"],
                      **{k:v["summary"] for k,v in groups.items()}},ensure_ascii=False))


if __name__=="__main__":
    main()
