"""在固定的合成几何上做真实训练和一次独立校验。训练不能改写运行模型。"""
from hashlib import sha256
import json
from math import dist, exp
from random import Random

from src.eda.client import check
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


def train(progress=lambda _: None):
    progress("构造 480 道几何题并精确检查每条候选")
    teaching = list(labelled(TRAIN))
    progress("比较可行性、线长和转角，学习七个排序系数")
    weights, count = fit(teaching)
    progress("使用另一组 192 题复算，保留每道未通过的原因")
    validation = list(labelled(VALID))
    model = dict(version=1,features=list(hints.FEATURES),weights=weights,pairs=count,
                 train=report(TRAIN,teaching,weights),validation=report(VALID,validation,weights))
    raw=(json.dumps(model,ensure_ascii=False,indent=2)+"\n").encode()
    return model, raw, validation


def check_registered(raw):
    # 即使模型主体与摘要同时变化，重新生成的训练与校验细目也必须逐字节一致。
    check(sha256(raw).hexdigest()==hints.DIGEST and raw==hints.MODEL.read_bytes().replace(b"\r\n", b"\n"),
          "本次重训与登记记录不同。保留本次候选，运行参数未替换。")


def examples(model, validation):
    def reading(candidate):
        if not candidate:
            return None
        path, _, error, _ = candidate
        return dict(points=path, mm=round(_length(path)*.0254,6),
                    bends=len(path)-2,ok=error is None,reason=error or "")

    results=[]
    for (idx,n,task,a,b),(number,groups,rows) in zip(cases(*VALID),validation,strict=True):
        check((idx,n)==(number,groups),"验证题次序异常")
        accepted=[r for r in rows if r[2] is None]
        paths,_=hints.order(((p,x) for p,x,_,_ in rows),model["weights"])
        best=next((r for r in rows if paths and r[0]==paths[0]),None)
        by_length=min(rows,key=lambda r:(r[3],len(r[0]),r[0])) if rows else None
        def compact(obj, distance):
            return dict(a=obj.a,b=obj.b,radius=obj.radius,rect=obj.rect,
                        connection=obj.net=="待连",gap=distance)
        results.append(dict(id=idx+1,groups=n,frame=task.frame,width=task.width,edge=task.edge,
                            start=a,end=b,fixed=[compact(obj,gap) for obj,gap in task.fixed],
                            count=len(rows),valid=len(accepted),
                            shortest=reading(by_length),learned=reading(best)))
    summary=model["validation"]
    for field,metric in (("shortest","shortest_first"),("learned","ranked_first")):
        check(sum(1 for x in results if x[field] and x[field]["ok"])==summary[metric],
              "逐题结果与模型记录不一致")
    return results


def save_candidate(folder, model, raw, validation):
    with (folder/"candidate.json").open("xb") as f:
        f.write(raw)
    check_registered(raw)
    from src.reporting.channel_training import render
    items=examples(model, validation)
    with (folder/"validation.json").open("x",encoding="utf8",newline="\n") as f:
        json.dump(items,f,ensure_ascii=False,allow_nan=False,separators=(",",":"))
        f.write("\n")
    render(folder/"report.html", model, items)


def desktop(out, progress):
    model, raw, validation=train(progress)
    progress("另存候选参数，绘制 192 道对照，不修改现有模型")
    save_candidate(out,model,raw,validation)
    s=model["validation"]
    return dict(title="本机训练 · 通道排序",scope="自建几何 · 只在本机",
        heading="本次训练与已登记模型一致",verdict="info",
        note="新参数已另存为 candidate.json。当前模型没有改变。打开训练报告可逐题对照，也能看未命中的路线。",
        metrics=[["训练题数",str(model["train"]["tasks"])],
                 ["最短优先通过",f'{s["shortest_first"]} / {s["tasks"]}'],
                 ["模型首选通过",f'{s["ranked_first"]} / {s["tasks"]}']],
        steps=[f'从 {model["pairs"]} 对候选中训练 32 轮，模型只预测先检查哪条路径。',
               f'验证时 {s["eligible"]} 道题至少有一条合规建议，其余题仍计入分母。',
               "样本不含个人工程。这里只比较局部建议，不能据此断言真实整板的布通率。"],
        training=True,train_count=model["train"]["tasks"],validation_count=s["tasks"],
        first_hits=s["ranked_first"],agent=None)
