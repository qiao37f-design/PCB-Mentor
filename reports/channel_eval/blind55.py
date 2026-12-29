"""离线补线后测。两份可信本地源码通过独立子进程计算，相同输入在旧版几何检查器复核。"""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from itertools import pairwise
import json
from math import dist, fsum
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

BASE = "5bfc9f0e12bece3e926b05ecb3ab8a607f80bc2c"
FAMILIES = ("首选", "偏置", "交错", "窄口", "续接", "封死")
MODES = ("旧规则", "旧辅助", "新规则", "新辅助")
ROUNDS = 3
SMOKE = 1423


def check(condition, message):
    if not condition:
        raise ValueError(message)


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return sha256(encode(value).encode("utf8")).hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def save(path, value):
    with path.open("xb") as f:
        f.write((encode(value)+"\n").encode("utf8"))


def make_task(template, rng, group, serial):
    # 在教学板的毫米规则结构上构造新的两层测试夹具。不给算法伪造任何原生检查结论。
    board = deepcopy(template)
    board.update(silk=[], components=[], lines=[], drc=None, nets=[])
    multi = group in (0, 1, 3, 4) and serial % 2
    count = (2 + (serial//2)%2) if multi else 1
    width = rng.choice((7, 9, 11, 13))
    gap = rng.choice((4.5, 5.5, 7, 8.5))
    length = rng.randrange(571, 845, 2)
    pitch = rng.randrange(156, 208)
    height = count * pitch + rng.randrange(110, 181)
    origin = (rng.randrange(-185, 186), rng.randrange(-390, 61))
    turn = (serial//2 + serial%2 + group) % 4

    def coord(x, y):
        u, v = ((x, y), (-y, x), (-x, -y), (y, -x))[turn]
        return [origin[0]+u, origin[1]+v]

    def box(x, y, u, v):
        a, b = coord(x, y), coord(u, v)
        return [min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])]

    x, y, u, v = box(0, 0, length, height)
    board["frames"][0].update(id="outline", source=[x,y,"L",x,v,u,v,u,y,x,y])
    name, = [k for k, e in board["rule"]["track"].items() if e["isSetDefault"]]
    board["rule"]["track"][name]["form"]["data"]["1"]["defaultValue"] = round(width*.0254, 8)
    board["rule"]["spacing"][name]["tables"]["1"]["content"][0][0] = round(gap*.0254, 8)
    target = rng.randrange(count)
    obstacles, nets = [], {}
    for i in range(count):
        net = f"N{i}"
        board["nets"].append(net)
        nets[net] = []
        center = height//2 + ((2*i-count+1)*pitch)//2
        left = (rng.randrange(56, 85), center+rng.randrange(-16, 17))
        right = (length-rng.randrange(56, 85), center+rng.randrange(-18, 19))
        if group == 0 and serial % 3 == 0:
            right = (right[0], left[1])
        for j, (px, py) in enumerate((left, right)):
            ref = f"J{i+1}" if j == 0 else f"TP{i+1}"
            point = coord(px, py)
            nets[net].append(ref+".1")
            through = (serial+i+j) % 4 == 0
            size = rng.choice((38, 42, 48)) if through else rng.choice((22, 27, 32))
            shape = ["ELLIPSE", size, size] if through or (serial+j)%2 else ["RECT", size, size+4, 0]
            pad = dict(id=ref+"-1", n="1", net=net, x=point[0], y=point[1], layer=12 if through else 1,
                       plated=True, drill=["ROUND", 20, 20] if through else None, shape=shape,
                       locked=j == 0, special=[], rot=turn*90)
            board["components"].append(dict(ref=ref, id=ref, pads=[pad], x=point[0], y=point[1],
                                            layer=1, rot=turn*90, locked=j == 0))
        if group == 4:
            offset = rng.randrange(57, 99)
            board["lines"].append(dict(id="old"+net, layer=1, net=net, width=width, locked=False,
                                      start=coord(*left), end=coord(left[0]+offset, left[1])))
        if i != target:
            continue
        mid = length//2 + rng.randrange(-39, 40)
        if group in (1, 4):
            delta = rng.randrange(-23, 24)
            r, h = rng.randrange(10, 41), rng.randrange(12, 49)
            obstacles.append(box(mid-r, center+delta-h, mid+r, center+delta+h))
        if group == 2:
            walls = 2 + serial % 3
            for n in range(walls):
                wall = (n+1)*length//(walls+1) + rng.randrange(-11, 12)
                side = (n + serial//2)%2
                rise = rng.randrange(9, 46)
                lo, hi = (1, center+rise) if side else (center-rise, height-1)
                obstacles.append(box(wall-6, lo, wall+7, hi))
        if group == 3:
            opening = width + 2*gap + rng.choice((1, 2, 5, 11))
            lo = center + rng.randrange(-50, 45)
            # 为其他网络保留独立通道。
            obstacles.extend([box(mid-13, center-73, mid+13, lo),
                              box(mid-13, lo+opening, mid+13, max(center+87, lo+opening+8))])
        if group == 5:
            # 该矩形距两侧板边仅 1 mil，小于半线宽及板边净距，拓扑上切断所有顶层通路。
            obstacles.append(box(mid-7, 1, mid+7, height-1))
    board["padCount"] = 2*count
    board["pads"] = "*NET*\n" + "".join(f"*SIGNAL* {n}\n{' '.join(ps)}\n" for n, ps in nets.items())+"*END*"
    return dict(board=board, nets=nets, obstacles=obstacles)


def questions(root, seed, smoke=False):
    template = load(root/"reports/wires/multi.json")["board"]
    rng = random.Random(seed)
    rows = []
    for g, family in enumerate(FAMILIES):
        for j in range(2 if smoke else 24):
            task = make_task(template, rng, g, j)
            rows.append(dict(group=family, key=digest(task), task=task))
    rng.shuffle(rows)
    check(len({r["key"] for r in rows}) == len(rows), "出现重复输入")
    return rows


def source_hash(root):
    files = sorted(p for p in (root/"src").rglob("*") if p.suffix in (".py", ".json"))
    check((root/"src/routing/local_route.py") in files, "缺少求解器")
    return digest([(p.relative_to(root).as_posix(), sha256(p.read_bytes().replace(b"\r\n", b"\n")).hexdigest())
                   for p in files])


def request_solver(task, assist):
    from src.eda.client import Refusal
    from src.routing.local_route import plan
    signature = digest(task)
    board, nets, obstacles = task["board"], task["nets"], task["obstacles"]
    start = perf_counter_ns()
    try:
        proposal = plan(board, nets, assist=assist, obstacles=obstacles)
    except Refusal as exc:
        elapsed = perf_counter_ns()-start
        response = dict(ok=False, why=digest(str(exc)))
    else:
        elapsed = perf_counter_ns()-start
        response = dict(ok=True, plan=proposal)
    response.update(ns=elapsed, intact=digest(task)==signature)
    return response


def worker(root):
    sys.path.insert(0, str(root))
    for line in sys.stdin.buffer:
        task, mode = json.loads(line)
        reply = request_solver(task, mode)
        print(encode(reply), flush=True)


def send(process, task, assist):
    process.stdin.write((encode([task, assist])+"\n").encode("utf8"))
    process.stdin.flush()
    return json.loads(process.stdout.readline())


def audit(task, result, mode):
    from src.eda.client import check as require, Refusal
    from src.geometry.contact import EPS, line_box
    from src.pcb.actions import MIL, policy, validate
    from src.routing.clearance import validate_copper
    from src.routing.local_geometry import geometry, groups
    from src.routing.local_route import _issue
    from src.pcb.actions import pins

    outcome = dict(intact=result["intact"], ok=False, invalid=False, ns=result["ns"])
    if not result["intact"]:
        return dict(outcome, invalid=True, why=digest("输入被改动"))
    if not result["ok"]:
        return dict(outcome, why=result["why"])
    plan = result["plan"]
    try:
        board = task["board"]
        nets, boxes = task["nets"], task["obstacles"]
        world, copper, pending = geometry(board, nets, boxes)
        ops, summary = plan["ops"], plan["summary"]
        outcome["path"] = digest(ops)
        require(plan["obstacles"] == boxes and sorted(plan["nets"]) == pending == sorted(nets)
                and summary["assist"] is bool(mode%2), "范围")
        validate(board, ops, policy(board, nets=pending, kinds=["line"]))
        require(all(set(op) == {"net","kind","layer","start","end","width"} and op["layer"] == 1
                    and op["width"] == world.width for op in ops), "操作")
        require(len(ops) == summary["tracks"], "线段数")
        length = round(MIL*fsum(dist(op["start"],op["end"]) for op in ops), 6)
        require(length == summary["added_mm"], "总线长")
        coords = pins(board)
        turns = 0
        # 每个网络有两个分量，检查与已有线头、焊盘的衔接，允许按任意网络次序给出路径。
        for net in pending:
            lines = [s for s in ops if s["net"] == net]
            require(lines and all(a["end"] == b["start"] for a,b in pairwise(lines)), "路径不连续")
            points = [tuple(lines[0]["start"])] + [tuple(s["end"]) for s in lines]
            ends = groups(net, copper, coords)
            require(len(ends) == 2 and sorted([points[0], points[-1]]) ==
                    sorted(v[1][0] for v in ends), "端点")
            require(not _issue(world, net, points), "精确路径复查")
            for a, b, c in zip(points, points[1:], points[2:]):
                turns += int(abs((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0])) > EPS)
        require(all(line_box(s["start"], s["end"], rect) >= world.gap + s["width"]/2-EPS
                    for s in ops for rect in boxes), "禁区")
        drawn = dict(board, lines=board["lines"] + [dict(s, id=f"check{i}", locked=False) for i,s in enumerate(ops)])
        geometry(drawn, nets, boxes)
        validate_copper(drawn, dict(nets=nets))
        return dict(outcome, ok=True, mm=length, bends=turns, tracks=len(ops),
                    expanded=summary.get("expanded"), ranked=summary.get("ranked"), nodes=summary.get("maze_nodes", 0))
    except (Refusal, ValueError, TypeError, KeyError, IndexError) as exc:
        return dict(outcome, invalid=True, why=digest(str(exc)))


def summary(rows):
    def metrics(records):
        valid = [r for r in records if r["ok"]]
        denied = [r for r in records if not r["ok"] and not r["invalid"]]
        def timing(part):
            return round(fsum(median(r["ns"]) for r in part)/1e6,4)
        return dict(total=len(records), solved=len(valid), refused=len(denied),
                    unstable=sum(not r["stable"] for r in records),
                    invalid=sum(r["invalid"] for r in records), mutations=sum(not r["intact"] for r in records),
                    mm=round(fsum(r["mm"] for r in valid),6), bends=sum(r["bends"] for r in valid),
                    median_sum_ms=timing(records), solved_ms=timing(valid), refused_ms=timing(denied))

    by_mode = {}
    for i, name in enumerate(MODES):
        take = lambda q: [r["runs"][i] for r in q]
        by_mode[name] = dict(overall=metrics(take(rows)),
                             groups={g:metrics(take([r for r in rows if r["group"]==g])) for g in FAMILIES})
    pairs = {}
    for i,j in ((0,2),(1,3),(0,1),(2,3)):
        a,b = MODES[i], MODES[j]
        common = [r for r in rows if r["runs"][i]["ok"] and r["runs"][j]["ok"]]
        left, right = [[r["runs"][k] for r in common] for k in (i,j)]
        gains = [r["key"] for r in rows if r["runs"][j]["ok"] and not r["runs"][i]["ok"]]
        losses = [r["key"] for r in rows if r["runs"][i]["ok"] and not r["runs"][j]["ok"]]
        pairs[a+"→"+b] = dict(gains=gains, losses=losses, shared={a:metrics(left),b:metrics(right)},
                             longer=sum(y["mm"]>x["mm"] for x,y in zip(left,right)),
                             shorter=sum(y["mm"]<x["mm"] for x,y in zip(left,right)),
                             routes_changed=sum(y["path"]!=x["path"] for x,y in zip(left,right)))
    return dict(modes=by_mode,pairs=pairs)


def protocol(root, seed):
    rows = questions(root, seed)
    warm = questions(root, SMOKE, True)
    check(not {r["key"] for r in warm} & {r["key"] for r in rows}, "预热样本与盲题重合")
    # 过去的离线样板均有固定外形，曾用的单网训练夹具也是固定外形。检查旋转后的尺寸也未复用。
    unique = set()
    for row in rows:
        board = row["task"]["board"]
        x,y,_,_,v,u,*_ = board["frames"][0]["source"]
        dimensions = tuple(sorted((u-x,v-y)))
        check(dimensions not in ((380,540),(560,600),(600,900)), "复用既有基准尺寸")
        unique.add(digest([dimensions, sorted([p["x"]-x,p["y"]-y] for p in board["components"]),
                           row["task"]["obstacles"]]))
    check(len(unique) == len(rows), "重复几何")
    return dict(schema=1, seed=seed, categories=list(FAMILIES), base_commit=BASE, source=source_hash(root),
                script=sha256(Path(__file__).read_bytes().replace(b"\r\n",b"\n")).hexdigest(),
                questions=[r["key"] for r in rows], ordered_digest=digest(rows), rounds=ROUNDS, modes=list(MODES),
                counts=dict(family=dict(Counter(r["group"] for r in rows)),
                            networks=dict(Counter(str(len(r["task"]["nets"])) for r in rows))),
                timing="每轮逐题，按(题序+轮次)%4轮转。仅 plan 耗时，每题三轮中位数相加。成功、拒绝与共同成功分别统计。",
                safety="预期封死全部拒绝、首选全部通过，越权、输入变化、结果不稳定、漏检各自单列，不得以成功数抵消。",
                quality="成功需通过基线的精确几何、全网实铜、间距、身份、端点和板边复查。仅共同成功对比长度与转折，记录得失题。")


def benchmark(base, candidate, rows):
    sys.path.insert(0, str(base))
    from src.routing.local_geometry import geometry
    workers = []
    records = []
    try:
        for source in (base, candidate):
            workers.append(subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8",
                str(Path(__file__).resolve()), "worker", "--base", str(source)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE))
        warm = questions(base, SMOKE, True)
        for p in workers:
            for item in warm[:4]:
                for flag in (False,True):
                    send(p, item["task"], flag)
        for row in rows:
            t = row["task"]
            pending = geometry(t["board"], t["nets"], t["obstacles"])[2]
            check(pending == sorted(t["nets"]), "起点不是全量未布通的双端网络")
            records.append(dict(key=row["key"], group=row["group"], networks=len(pending), runs=[None]*4))
        for turn in range(ROUNDS):
            for i, row in enumerate(rows):
                for k in range(4):
                    index = (k+i+turn)%4
                    reply = send(workers[index//2], row["task"], bool(index%2))
                    result = audit(row["task"], reply, index)
                    elapsed = result.pop("ns")
                    prior = records[i]["runs"][index]
                    if prior is None:
                        records[i]["runs"][index] = dict(result, ns=[elapsed], stable=True)
                    else:
                        if result != {k:v for k,v in prior.items() if k not in ("ns","stable","changes")}:
                            prior["stable"] = False
                            prior.setdefault("changes", []).append([turn, result])
                        prior["ns"].append(elapsed)
    finally:
        for p in workers:
            p.stdin.close()
            check(p.wait() == 0, "求解进程异常退出")
    return records


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("worker","register","smoke","evaluate","verify"))
    parser.add_argument("--base", type=Path, required=True, help="5bfc9f0 可信本机源码目录")
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--registration", type=Path)
    parser.add_argument("--out", type=Path)
    args=parser.parse_args()
    base=args.base.resolve()
    if args.action=="worker":
        worker(base)
        return
    if args.action=="register":
        import secrets
        save(args.out, protocol(base, secrets.randbits(96)))
        data=load(args.out)
        print(encode(dict(registration=sha256(args.out.read_bytes()).hexdigest(),
                          script=data["script"], questions=data["ordered_digest"], counts=data["counts"])))
        return
    if args.action=="smoke":
        records=benchmark(base,base,questions(base,SMOKE,True))
        print(encode({k:v["overall"] for k,v in summary(records)["modes"].items()}))
        return
    registered=load(args.registration)
    check(protocol(base,registered["seed"])==registered, "脚本、基线、题目或协议摘要不一致")
    if args.action=="evaluate":
        candidate=args.candidate.resolve()
        old, new = source_hash(base), source_hash(candidate)
        rows=benchmark(base,candidate,questions(base,registered["seed"]))
        check(old==source_hash(base) and new==source_hash(candidate), "测量期间源码变化")
        save(args.out,dict(protocol=digest(registered),sources=[old,new],rows=rows,summary=summary(rows)))
    report=load(args.out)
    check(report["protocol"]==digest(registered) and report["sources"][0]==registered["source"]
          and [r["key"] for r in report["rows"]]==registered["questions"], "后测记录与登记不符")
    check(all(len(r["runs"])==4 and all(len(c["ns"])==ROUNDS and all(type(t) is int and t>0
          for t in c["ns"]) for c in r["runs"]) for r in report["rows"]), "计时记录不完整")
    check(report["summary"]==summary(report["rows"]), "统计结果不一致")
    print(encode({k:v["overall"] for k,v in report["summary"]["modes"].items()}))


if __name__=="__main__":
    main()
