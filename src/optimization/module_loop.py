"""模块优先的本地预演。排序只决定试探顺序，先查可放性，再独立验证时钟网络。"""
from copy import deepcopy
from math import dist, fsum

from src.eda.client import Refusal, check
from src.geometry.contact import rectangle
from src.inspection.practice_keepout import constraints, inspect
from src.learning.clock_rank import FEATURES, VERSION, score
from src.pcb.actions import by_ref, pins, xy
from src.pcb.practice_layout import arrange, rotate, finite
from src.routing.practice_geometry import Field
from src.routing.practice_grid import prepare, verify
from src.routing.practice_route import preview

POINTS = ("U1.62","U1.61","Y1.1","Y1.3","C1.1","C2.1","R4.1","R4.2")


def project(source, positions, frame, count):
    """已有走线、不同板框或存在铜区的项目应走局部改版入口。"""
    check(source["unit"]=="mil" and source["count"] in (2,count) and type(count) is int and count in (4,6,8),
          "需要独立教学空板，目标为 4、6 或 8 个铜层")
    check(not any(source[k] for k in ("lines","vias","arcs","polylines","keepouts",
              "fills","pours","poured","standalone")), "已有铜、约束或未知图元，禁止重新布局")
    check(not source["frames"] or (len(source["frames"])==1 and
          rectangle(source["frames"][0]["source"])==tuple(frame)), "已有板框不能被覆盖")
    check(set(positions)==set(by_ref(source)) and len(positions)==len(source["components"]),
          "布局必须覆盖全部位号")
    check(len(frame)==4 and all(map(finite,frame)) and frame[0]<frame[2] and frame[1]<frame[3], "板框输入不符")
    board=deepcopy(source)
    for part in board["components"]:
        x,y,angle=positions[part["ref"]]
        check(finite(x) and finite(y) and finite(angle) and angle in (0,90,180,270)
              and finite(part["rot"]) and abs(part["rot"]-90*round(part["rot"]/90))<1e-7,
              "器件位姿无效 "+part["ref"])
        before=90*(round(part["rot"]/90)%4)
        check(part["locked"] is False or (part["locked"] is True and
              (part["x"],part["y"],before)==(x,y,angle)), "禁止移动锁定件 "+part["ref"])
        turn=(angle-before)%360
        for pad in part["pads"]:
            u,v=rotate(pad["x"]-part["x"],pad["y"]-part["y"],turn)
            pad.update(x=round(x+u,6),y=round(y+v,6),rot=(pad["rot"]+turn)%360)
        part.update(x=x,y=y,rot=angle)
    x,y,u,v=frame
    if not board["frames"]:
        board["frames"]=[dict(layer=11,source=[x,y,"L",u,y,u,v,x,v,x,y])]
    if source["count"]!=count:
        check({l["id"] for l in source["layers"]}=={1,2} and
              all(not l["locked"] and l["layerStatus"] for l in source["layers"]), "初始层状态不明确")
        board["layers"]=[dict(id=k,layerStatus=1,type="SIGNAL",locked=False) for k in (1,*range(15,13+count),2)]
        board.update(count=count,physical=None)
    board.pop("drc",None)
    return board


def _geometry(field,board):
    sites=pins(board)
    points=[xy(sites[k]) for k in POINTS]
    x,y=zip(*points)
    left,bottom,right,top=min(x)-60,min(y)-60,max(x)+60,max(y)+60
    obstacles=[]
    for item in field.original:
        if item.pin in POINTS or not item.pin or 1 not in item.layers:
            continue
        region=field.cover.get(item.pin,item)
        a,c,u,v=region.box
        if u<left or a>right or v<bottom or c>top:
            continue
        role="TH Pad" if region.hole else "SMD Pad"
        margin=field.gaps[role,"Track"]+field.width/2+.5
        obstacles.append([a-margin,c-margin,u+margin,v+margin])
    return points,obstacles


def _guard(board,plan):
    return inspect(board,plan["outlines"],margin_mil=plan["clock_margin_mil"],neck_mil=plan["neck_mil"])


def _one(board,nets,plan,variant):
    zones=[]
    failures=[]
    for _ in range(4):
        placement=arrange(board,plan["frame"],plan["outlines"],variant["modules"],
                          blocks=[*plan.get("blocks",[]),*zones],overhang=plan.get("overhang"),
                          weights=plan.get("net_weights"),spacing=plan["part_margin_mil"],
                          budget=plan.get("placement_budget",60000))
        check(placement["complete"], "器件局部冲突且回退后仍无解")
        draft=project(board,placement["positions"],plan["frame"],plan["layers"])
        field=Field(draft,nets,plan["width_mil"],())
        guard=_guard(draft,plan)
        if guard["clear"]:
            placement["prior_exclusions"]=failures
            points,boxes=_geometry(field,draft)
            return placement,draft,points,boxes
        updated=constraints(guard)
        check(updated!=zones,"敏感区内仍有器件或焊盘冲突")
        failures.append(guard["issues"][:8])
        zones=updated
    raise Refusal("敏感区反复变化，未得到稳定的布局")


def _trial(board,nets,plan,solver):
    paths={key:dict(layers=[1],prefer=[1],width_mil=plan["width_mil"]) for key in ("XI","XO")}
    job=prepare(board,nets,pitch=plan["pitch_mil"],paths=paths,selected=["XI","XO"],
                budget=plan.get("grid_budget",1_000_000),clock_margin_mil=plan["clock_margin_mil"])
    # 求解器仅收到匿名几何。回执必须再次按整个板图复核。
    result=verify(board,nets,job,solver(job.data))
    check(not result["failed"] and set(result["by_net"])==set(paths),"两条时钟网未全部找到路径")
    actions=[op for ops in result["by_net"].values() for op in ops]
    check(0<len(actions)<=350 and all(op["kind"]=="line" and op["layer"]==1 for op in actions),
          "时钟网络不允许打孔或跨层")
    candidate=preview(board,dict(nets=list(paths),ops=actions))
    guard=_guard(candidate,plan)
    check(guard["clear"] and guard["clock_segments"]==len(actions),"实际敏感路径与异网间距不符")
    return dict(lines=actions,guard=guard,drawn_mm=result["added_mm"],segments=len(actions))


def choose(board,nets,plan,solver,*,model=None,top=3):
    """首组无解时继续尝试其它合法位置，所有失败都留在返回值中。"""
    try:
        check(type(top) is int and 1<=top<=12 and callable(solver),"候选预算或求解器无效")
        if model is not None:
            check(model["version"]==VERSION and tuple(model["features"])==FEATURES and
                  len(model["weights"])==len(FEATURES) and all(map(finite,model["weights"])),
                  "候选模型版本、特征或权重不符")
        cases=plan["variants"]
        check(type(cases) is list and 0<len(cases)<=128 and
              all(isinstance(v["name"],str) and 0<len(v["name"])<=64 for v in cases) and
              len({v["name"] for v in cases})==len(cases), "模块方案数量或标识错误")
        rejected,possible=[],[]
        for case in cases:
            try:
                layout,draft,points,boxes=_one(board,nets,plan,case)
                direct=fsum(dist(points[i],points[i+2])for i in (0,1))
                rank=score(model["weights"],*points,boxes) if model else direct
                possible.append(dict(name=case["name"],placement=layout,board=draft,rank=rank,direct=direct))
            except Refusal as exc:
                rejected.append(dict(name=case["name"],reason=str(exc)))
        ranked=sorted(possible,key=lambda r:(r["rank"],r["name"]))
        attempts,success=[],[]
        for i,item in enumerate(ranked):
            if i>=top and success:
                break
            row=dict(name=item["name"],rank=item["rank"],direct_mil=round(item["direct"],6))
            try:
                tested=_trial(item["board"],nets,plan,solver)
                row.update(clear=True,drawn_mm=tested["drawn_mm"])
                success.append(dict(name=item["name"],placement=item["placement"],clock=tested))
            except Refusal as exc:
                row.update(clear=False,reason=str(exc))
            attempts.append(row)
        best=min(success,key=lambda r:(r["clock"]["drawn_mm"],r["clock"]["segments"],r["name"]),default=None)
        return dict(schema=1,ranking=VERSION if model else "direct",rejected=rejected,
                    viable=len(ranked),trials=attempts,selected=best,written=False,
                    scope="仅预演模块和时钟走线。未求解整板或执行编辑。")
    except (KeyError,TypeError,AttributeError,IndexError,ValueError,ArithmeticError) as exc:
        raise Refusal("模块输入或模型参数不可核对") from exc
