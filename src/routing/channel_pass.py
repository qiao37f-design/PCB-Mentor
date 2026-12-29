"""局部学习提案。只在原板规则已经读全后工作，不包含编辑器或文件写入逻辑。"""
from dataclasses import replace
from itertools import pairwise
from math import dist, fsum

from src.eda.client import check
from src.geometry.contact import EPS, Copper, box_pair
from src.pcb.actions import MIL, line
from .local_geometry import TOP, groups, number

# 试探限额和原求解预算独立。整板任一网没有走通，就放弃全部试探结果。
TRY_LIMIT = 40
CLEAN_LIMIT = 32


def _length(path):
    return fsum(dist(p,q) for p,q in pairwise(path))


def separator(task, objects, nets):
    """仅对确实覆盖可走板宽的矩形作判定，不能因为图搜索失败就宣称通道封死。"""
    for region, gap in task.fixed:
        if region.net or not region.rect:
            continue
        rect = region.box
        edge = task.edge + task.width/2
        radius = gap + task.width/2
        for axis in (0,1):
            # 在矩形内部取一条截线。若板框容许的整条截线均严格落在禁行带内，
            # 连续路径无法由一侧走到另一侧。已有同网铜可能跨过截线，必须单独排除。
            lo, hi = task.frame[axis]+edge, task.frame[axis+2]-edge
            if hi < lo or rect[axis]-lo >= radius-2*EPS or hi-rect[axis+2] >= radius-2*EPS:
                continue
            j = 1-axis
            cut = (rect[j]+rect[j+2])/2
            for net in nets:
                copper = [o for o in objects if o.net == net]
                if any(o.box[j]-EPS <= cut <= o.box[j+2]+EPS for o in copper):
                    continue
                if {o.box[j] > cut for o in copper if o.pin} == {True,False}:
                    return (f"{net} 被{region.key}隔断，{'Y' if j else 'X'}={cut:g} mil 处没有满足"
                            f"线宽 {task.width:g} mil 和净距 {gap:g} mil 的顶层通道。"
                            "已在受限可见图搜索前停止。请核对禁行区的位置与尺寸。")
    return ""


def _links(a, b):
    """原端点不动，只列出二点间至多一次转向的最短正交/45°折线。"""
    dx,dy=b[0]-a[0],b[1]-a[1]
    if not dx or not dy or abs(abs(dx)-abs(dy)) <= EPS:
        yield (a,b)
        return
    size=min(abs(dx),abs(dy))
    u,v=size if dx>0 else -size,size if dy>0 else -size
    for x,y in ((a[0]+u,a[1]+v),(b[0]-u,b[1]-v)):
        p=round(x,2),round(y,2)
        if p!=a and p!=b:
            yield (a,p,b)
    # 正交绕角可能与折线路径等长，但能绕过斜切会碰到的区域并减少一个转角。
    yield a, (a[0], b[1]), b
    yield a, (b[0], a[1]), b


def _straighten(nodes):
    result=[]
    for p in nodes:
        if result and p==result[-1]:
            continue
        if len(result)>=2:
            a,b=result[-2:]
            x,y=b[0]-a[0],b[1]-a[1]
            u,v=p[0]-b[0],p[1]-b[1]
            if x*v==u*y and x*u+y*v>0:
                result.pop()
        result.append(p)
    return tuple(result)


def refine(task, net, path, issue, stats):
    """比较局部替换，线长和线段数都不能变差。只对可行的新候选做简化。"""
    original=path
    # 一次只替换同一路径内的连续子段，不跨接点也不穿越其它新增网。
    # 先试端点附近能消掉冗余折点的替换，再试较长的斜切。预算内不重复试相同图形。
    attempted=set()
    for _ in range(3):
        n=len(path)
        current=_length(path)
        eligible={}
        for span in range(2, min(n, 6)):
            for i in range(n-span):
                for mid in _links(path[i],path[i+span]):
                    p=_straighten(path[:i]+mid+path[i+span+1:])
                    if p==path or len(p)>n or p in attempted or p in eligible:
                        continue
                    length=_length(p)
                    if length>current or (length>=current-EPS and len(p)==n):
                        continue
                    edge = i==0 or i+span==n-1
                    eligible[p]=(not (edge and len(p)<n),span>2,len(p),round(length,7),p)
        for candidate in sorted(eligible, key=eligible.get):
            if stats["cleanup_checks"]>=CLEAN_LIMIT:
                break
            stats["cleanup_checks"]+=1
            attempted.add(candidate)
            if issue(task,net,candidate) is None:
                path=candidate
                break
        else:
            break
        if stats["cleanup_checks"]>=CLEAN_LIMIT:
            break
    if path!=original:
        stats["removed_bends"]+=len(original)-len(path)
        stats["saved_mm"]=round(stats["saved_mm"]+MIL*(_length(original)-_length(path)),6)
    return path


def _check_hints(proposals, n, a, b):
    check(type(n) is int and 0<=n<=64 and isinstance(proposals, tuple) and len(proposals)==min(n,8),
          "通道评分或建议数量不符")
    for path in proposals:
        check(isinstance(path,tuple) and 2<=len(path)<=32 and path[0]==a and path[-1]==b and
              all(isinstance(p,tuple) and len(p)==2 and all(map(number,p)) for p in path) and
              all(round(v,2)==v for p in path[1:-1] for v in p), "通道建议的端点、单位或精度不符")


def attempt(task, objects, pending, coords, summary, first, issue):
    """每次只选一个可行分支，失败不继承任何图元，原有规则搜索得到完整预算。"""
    from .learned_hints import suggest
    active=task
    operations=[]
    stats=dict(checks=0, ranked=0, proposed=0, chosen=0, cleanup_checks=0, removed_bends=0, saved_mm=0.)
    summary["channel"]=stats
    for net in pending:
        parts=groups(net, objects, coords)
        if len(parts)!=2:
            return None
        (_,left),(_,right)=parts
        _,a,b=min((dist(p,q),p,q) for p in left for q in right)
        route=next(first(active,net,a,b,dict(assist=False)),None)
        if route is None or stats["checks"]>=TRY_LIMIT:
            return None
        stats["checks"]+=1
        if issue(active,net,route):
            # 与原有 A* 相同，建议阶段在异网铜外多留 0.5 mil。原规则不变。
            reserve=replace(active,fixed=tuple((o,gap+.5 if o.net!=net else gap) for o,gap in active.fixed))
            proposals,n=suggest(reserve,net,a,b)
            _check_hints(proposals,n,a,b)
            stats["ranked"]+=n
            stats["proposed"]+=len(proposals)
            route=None
            for path in proposals:
                if stats["checks"]>=TRY_LIMIT:
                    break
                stats["checks"]+=1
                if issue(reserve,net,path) is None:
                    route=refine(reserve,net,path,issue,stats)
                    check(issue(active,net,route) is None, "整理后的通道未通过原始几何约束")
                    stats["chosen"]+=1
                    break
            if route is None:
                return None
        additions=tuple(pairwise(route))
        if len(operations)+len(additions)>350:
            return None
        new=tuple((Copper(f"预演{len(operations)+i}",net,TOP,p,q,task.width/2),task.gap)
                  for i,(p,q) in enumerate(additions))
        active=replace(active,fixed=active.fixed+new)
        operations.extend(line(net,p,q,task.width) for p,q in additions)
    return operations


def difficult(task, objects, pending, coords, boxes):
    """两块以上附加障碍，或者首选通路附近有至少两个异网铜对象。"""
    if len(boxes)>=2:
        return True
    for net in pending:
        parts=groups(net,objects,coords)
        if len(parts)!=2:
            continue
        (_,left),(_,right)=parts
        _,a,b=min((dist(p,q),p,q) for p in left for q in right)
        first=Copper("",net,TOP,a,b,task.width/2)
        count=0
        for obj,gap in task.fixed:
            if obj.net==net or obj.key.startswith("孔 "):
                continue
            if box_pair(first.box,obj.box)<=gap+EPS and first.gap(obj)<gap-EPS:
                count+=1
                if count==2:
                    return True
    return False
