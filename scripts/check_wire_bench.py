"""复核冻结版本的 108 道补线题和保留的计时。可在信任的本机源码目录重新运行。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import random
import statistics
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eda.client import check, Refusal, load
from src.learning.route_advisor import score
from src.pcb.actions import pins
# 这些冻结结果是预览 6 提案。当前策略有独立的交叉测试，不能冒充旧版计数。
from src.routing.local_route import replay_v6 as plan

SEED = 539143
DATA = ROOT / "reports/route_learning/production-bench.json"
DIGEST = "7212c20c8b2f31c8623da754c34c404d8c85dd07dbd6fff80b4e155d247db99e"


def cases():
    rng = random.Random(SEED)
    rows = []

    def q(lo, hi):
        return rng.randint(10*lo, 10*hi)/10

    def add(group, obstacles, idx):
        board = "case03/F3" if group.startswith("F3") else "case04/"+("2mA" if idx%2 == 0 else "4mA")
        rows.append(dict(id=len(rows), group=group, board=board, boxes=obstacles))

    for i in range(36):
        x, y = q(314, 346), q(-725, -698)
        w, h = q(4, 21), q(4, 13)
        add("F3单障碍", [[round(x-w,1), round(y-h,1), round(x+w,1), round(y+h,1)]], i)
    for i in range(24):
        y1, y2 = q(-697,-691), q(-737,-729)
        x1, x2 = q(333,352), q(316,327)
        u, v = [1, y1, x1, round(y1+q(3,6),1)], [x2, y2, 599, round(y2+q(3,6),1)]
        if i%2:
            u[0],u[2],v[0],v[2] = x2,599,1,x1
        add("F3双障碍", [u,v], i)
    for i in range(24):
        x, y = q(277, 318), q(-335,-315)
        w, h = q(5, 19), q(6, 22)
        add("指示板三网单障碍", [[round(x-w,1),round(y-h,1),round(x+w,1),round(y+h,1)]], i)
    for i in range(12):
        boxes = []
        for j, x0 in enumerate([255,297,337]):
            x = round(x0+q(-3,3),1)
            u = round(x+q(3,6),1)
            boxes.append([x,-559,u,q(-321,-306)] if (i+j)%2 == 0 else [x,q(-344,-330),u,-1])
        add("指示板局部三障碍", boxes, i)
    for i in range(12):
        y = q(-730,-699)
        add("F3封死", [[q(1,5),y,q(595,599),round(y+q(2,8),1)]], i)
    check(len(rows) == 108 and len(set(str(t["boxes"]) for t in rows)) == len(rows), "障碍集合重复或缺失")
    return rows


def recorded_comparison(rows):
    path=DATA.with_name("lane-bench.json")
    check(sha256(path.read_bytes()).hexdigest()=="e788fded3a3f110dd92c7246b0168bdf1c36c91a761cba5b46d2ffc107a1d8ca",
          "几何预筛交叉测量记录已变化")
    data=load(path)
    items=data["comparisons"]
    check(data["unit"]=="ns" and data["rounds"]==3 and len(items)==216
          and {(r["id"],r["assist"]) for r in items}=={(i,a) for i in range(108) for a in (True,False)},
          "交叉对照组缺失")
    result={}
    for name in ("rules","assist"):
        current=[r for r in items if r["assist"] is (name=="assist")]
        check(len(current)==108 and all(rows[r["id"]][name]["success"] is r["accepted"] for r in current),
              "求解或拒绝结果不一致")
        result[name]={}
        for mode in ("baseline","updated"):
            check(all(len(x[mode])==3 and all(type(t) is int and t>0 for t in x[mode]) for x in current),
                  "交叉对照没有每题三次完整耗时")
            result[name][mode]=round(sum(statistics.median(x[mode]) for x in current)/1e6,4)
    return result


def run(repeat):
    check(sha256(DATA.read_bytes()).hexdigest()==DIGEST, "后测数据已变化")
    proof=load(DATA)
    questions=cases()
    rows=proof["cases"]
    check(len(rows)==len(questions)==108 and proof["seed"]==SEED and proof["rounds"]==3
          and all(all(row[k]==v for k,v in q.items()) for row,q in zip(rows,questions)),
          "样本数量或构造参数改变")
    times={tag:[[] for _ in questions] for tag in ("rules","assist")}
    score((0.,)*5)
    for turn in range(repeat):
        for i,q in enumerate(questions):
            board=load(ROOT/"examples"/(q["board"]+".json"))["board"]
            if q["group"].startswith("指示板三网"):
                board["lines"]=[]
            elif q["group"].startswith("指示板局部"):
                board["lines"]=[t for t in board["lines"] if t["net"]!="LED_A"]
            nets={n:sorted(k for k,p in pins(board).items() if p["net"]==n) for n in board["nets"]}
            for j in range(2):
                assist=bool((turn+i+j)%2)
                mode="assist" if assist else "rules"
                ref=rows[i][mode]
                error=None
                start=perf_counter_ns()
                try:
                    answer=plan(board,nets,assist=assist,obstacles=q["boxes"])
                except Refusal as exc:
                    elapsed=perf_counter_ns()-start
                    error,ops=str(exc),[]
                else:
                    elapsed=perf_counter_ns()-start
                    ops=answer["ops"]
                    check(all(answer["summary"].get(k,0)==ref[k] for k in
                              ("expanded","ranked","maze_nodes","maze_edges","tracks","added_mm")),
                          f"题 {i} {mode} 的计数不符")
                signature=sha256(json.dumps(dict(ops=ops,refusal=error),sort_keys=True,
                                              separators=(",",":"),allow_nan=False).encode()).hexdigest()
                check(signature==ref["signature"] and bool(ops) is ref["success"],f"题 {i} {mode} 结果变化")
                times[mode][i].append(elapsed)
    summary={}
    for key in times:
        records=[r[key] for r in rows]
        check(all(len(r["ns"])==3 and all(type(ns) is int and ns>0 for ns in r["ns"]) for r in records),
              "每题需要三次真实计时")
        summary[key]=dict(solved=sum(r["success"] for r in records),
                          original_median_sum_ms=round(sum(statistics.median(r["ns"]) for r in records)/1e6,4),
                          length_mm=round(sum(r["added_mm"] for r in records),6))
        if repeat:
            summary[key]["current_median_sum_ms"]=round(sum(map(statistics.median,times[key]))/1e6,4)
    print(json.dumps(dict(questions=len(rows),rounds=repeat,results=summary,
                          recorded_comparison_ms=recorded_comparison(rows)),ensure_ascii=False))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat",type=int,choices=(0,1,3),default=0,help="0 为只核对原始记录，1 或 3 为重新求解的轮数")
    run(parser.parse_args().repeat)
