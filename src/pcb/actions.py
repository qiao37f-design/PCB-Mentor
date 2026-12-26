"""有限操作集合。写前核对对象许可，闭窗后从另一会话独立采证。"""
from pathlib import Path
import hashlib
import io
import math
import time
import zipfile
from src.eda.client import check, save, manifest, clone, Client
from src.eda.flow import stable, read_pair, describe

MIL = .0254
INIT = {"frame","layers","fill","pour","legend","label"}


def by_ref(board):
    return {c["ref"]:c for c in board["components"]}


def pins(board):
    return {c["ref"]+"."+p["n"]:p for c in board["components"] for p in c["pads"]}


def xy(p):
    return [p["x"],p["y"]]


def rules(board):
    rule = board["rule"]
    active = [v for v in rule["track"].values() if v.get("isSetDefault")]
    check(len(active)==1 and active[0]["unit"]=="mm","缺少唯一的毫米规则")
    key=active[0]["editName"]
    data=active[0]["form"]["data"]
    check(set(data)=={"1"} and active[0]["form"]["status"]==1,"存在分层线宽或未知配置")
    track=data["1"]
    via=rule["via"]["viaSize"]
    check(via["isSetDefault"] and via["unit"]=="mm","缺少过孔规则")
    table = rule["spacing"][key]
    check(table["isSetDefault"] and table["unit"]=="mm" and table["row"][0]=="Track","缺少间距矩阵")
    spacing=table["tables"]["1"]["content"]
    via_index=table["row"].index("Via")
    return dict(source=rule["name"]+" / "+key,width=round(track["defaultValue"]/MIL,5),
                minimum=track["minValue"]/MIL, maximum=track["maxValue"]/MIL,
                clearance=spacing[0][0]/MIL, pad_clearance=max(spacing[i][0] for i in [1,2])/MIL,
                via_clearance=spacing[via_index][0]/MIL,
                hole=round(via["form"]["viaInnerdiameterDefault"]/MIL,4),
                diameter=round(via["form"]["viaOuterdiameterDefault"]/MIL,4))


def move(board,ref,x,y,rot=None,lock=False):
    op = dict(kind="move",ref=ref,id=by_ref(board)[ref]["id"],to=[x,y],lock=lock)
    if rot is not None:
        op["rot"]=rot
    return op


def line(net,a,b,width,layer=1):
    return dict(kind="line",net=net,layer=layer,start=list(a),end=list(b),width=width)


def via(net,at,rule):
    return dict(kind="via",net=net,at=list(at),hole=rule["hole"],diameter=rule["diameter"])


def trim(segment,**changes):
    return dict(kind="trim",net=segment["net"],id=segment["id"],**changes)


def policy(board,refs=(),nets=(),kinds=(),tracks=(),init=False):
    return dict(inventory=sorted(by_ref(board)),refs=sorted(refs),nets=sorted(nets),
                kinds=sorted(kinds),tracks=sorted(tracks),init=init)


def validate(board,ops,access,*,fault=False):
    members = by_ref(board)
    segs={s["id"]:s for s in board["lines"]}
    check(sorted(members)==access["inventory"] and len(members)==len(board["components"]), "实际物料不一致")
    check(ops and len(ops)<=350,"无操作或超出操作上限")
    rule=rules(board)
    for op in ops:
        k=op["kind"]
        check(k in access["kinds"],"操作类型超出范围 "+k)
        check(k not in INIT or access["init"],"不允许更换板框或叠层")
        if k in ("move","label"):
            c=members.get(op["ref"])
            check(c and c["id"]==op["id"] and c["ref"] in access["refs"],"位号或标识超出范围")
            check(c["locked"] is False,"锁定件禁止移动 "+c["ref"])
            check(not op.get("lock") or access["init"],"不可更改锁定状态")
        elif k=="legend":
            check(op.get("text") in ("3V3","GND","PCB-MENTOR","SWCLK","SWDIO","VTREF","0V") and "to" in op,
                  "只允许样板上已声明的标记")
        elif k=="layers":
            check(type(op.get("count")) is int and op["count"] in (4,6,8)
                  and board.get("count")==2 and not any(board.get(key) for key in ("lines","vias","fills","pours","frames"))
                  and sum(x["kind"]=="layers" for x in ops)==1 and op is ops[0],
                  "仅允许在空白双层底板起始时设置一次铜层数")
        elif k!="frame":
            check(op["net"] in access["nets"] and op["net"] in board["nets"], "网络越权")
            if k in ("trim","remove"):
                seg=segs.get(op["id"])
                check(seg and op["id"] in access["tracks"] and seg["net"]==op["net"]
                      and seg["locked"] is False,"走线锁定或身份不符")
            if k in ("line","trim") and "width" in op and not fault:
                check(rule["minimum"]<=op["width"]<=rule["maximum"],"禁止放宽线宽硬规则")
            if k=="patch-reference":
                from src.routing.acquisition import SLOT
                check(not access["init"] and access["kinds"]==[k] and access["nets"]==["GND"]
                      and len(ops)==1 and board["count"]==8 and len(board["fills"])==10
                      and access.get("ground_ids")==sorted(f["id"] for f in board["fills"])
                      and all(f["net"]=="GND" and f["layer"]==15 and f["locked"] is False for f in board["fills"])
                      and type(op.get("width")) is int and op==dict(kind=k,net="GND",layer=15,box=list(SLOT),width=0),
                      "修复只授权八层样板一个已核验缺口")
            if k in ("line","fill","pour","patch-reference"):
                check(type(op.get("layer")) is int and op["layer"] in
                      {l["id"] for l in board["layers"] if l["locked"] is False},"图层未启用或已锁")
            if k=="line":
                check(math.dist(op["start"],op["end"])>0,"零长度走线")
        for name in ("to","start","end","at","box"):
            if name in op:
                check(len(op[name])==(4 if name=="box" else 2) and all(math.isfinite(n) for n in op[name]),
                      "坐标非法")
    return True


def apply(win,board,ops,access,*,fault=False):
    validate(board,ops,access,fault=fault)
    receipt=win.step("edit",ops=ops,policy=access)
    check(len(receipt["results"])==len(ops),"操作回执不完整，停止")
    return receipt


def export(win, directory):
    bundle=win.step("export")
    content=bytes(bundle.pop("bytes"))
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        check(z.testzip() is None,"制造文件校验失败")
        bundle["sizes"]={name:z.getinfo(name).file_size for name in z.namelist()}
        if "FlyingProbeTesting.json" in z.namelist():
            with (directory/"probe.json").open("xb") as fp:
                fp.write(z.read("FlyingProbeTesting.json"))
    bundle["sha256"]=hashlib.sha256(content).hexdigest()
    with (directory/"gerber.zip").open("xb") as fp:
        fp.write(content)
    save(directory/"export.json",bundle)
    return bundle["sizes"]


def capture(win,directory,bounds=None,*,schematic=False):
    blob=win.step("schematicView" if schematic else "view",bounds=bounds)
    raw=bytes(blob["bytes"])
    check(raw[:8]==b"\x89PNG\r\n\x1a\n","视图不是 PNG")
    with (directory/("schematic.png" if schematic else "board.png")).open("xb") as f:
        f.write(raw)


def candidate(cli,index,spec,build,*,render=False,gerber=False,raw=False,expected_source=None):
    """build 只接触新创建的临时副本。返回路径保留用于复核，不覆盖来源。"""
    index=Path(index)
    out=cli.output
    cli.check_closed(index)
    old=manifest(index.parent)
    base=clone(index,out/"backup"/index.stem)
    backup=manifest(base.parent)
    # 复制时再次核对审核过的版本，避免用户审完后来源已换成另一份设计。
    check(expected_source is None or old==backup==expected_source,"备份与批准的来源版本不符")
    path=clone(base,out/"design"/index.stem)
    save(out/"intent.json",spec)
    try:
        with cli.session(path,write=True) as win:
            tree=win.attach()
            save(out/"tree.json",tree)
            sch,board=read_pair(win,out,"before-")
            describe(spec,sch,board)
            build(win,board,out)
            stable(win,path,sorted(by_ref(board)))
            provisional=win.step("pcb")
            save(out/"saved.json",provisional)
        disk=manifest(path.parent)
        with cli.session(path) as read:
            after=read.attach()
            check(all(after["context"][k]==tree["context"][k] for k in ("sch","sheet","pcb")),
                  "重开图纸身份变化")
            sch,pcb=read_pair(read,out,"re-")
            if gerber:
                export(read,out)
            if render:
                capture(read,out,None if render is True else render)
        reopened=manifest(path.parent)
        save(out/"design-hashes.json",dict(saved=disk,reopened=reopened))
        check(reopened==disk,"重新打开改变了候选文件")
        result=describe(spec,sch,pcb)
        save(out/"summary.json",result)
        return path,pcb
    finally:
        source=manifest(index.parent)
        check(backup==manifest(base.parent),"备用副本发生变化，已停止")
        save(out/"source-hashes.json",dict(before=old,after=source,backup=backup))
        check(source==old,"源工程发生变化，已停止")


def parallel_layout(win,board,out):
    # 位置是此教学样板的自定义机械输入。尺寸和走线规则分开处理。
    parts = sorted(by_ref(board))
    check(parts==["R1","R2","R3"] and not board["lines"] and not board["frames"],"非空白三电阻板")
    rule=rules(board)
    w=rule["width"]
    ops=[move(board,ref,200,-150-i*180,0,lock=ref=="R3") for i,ref in enumerate(parts)]
    ops.append(dict(kind="frame",box=[0,-680,400,0],width=w))
    grant=policy(board,refs=parts,kinds=["move","frame"],init=True)
    apply(win,board,ops,grant)
    placed=win.step("pcb")
    save(out/"placed.json",placed)
    check(by_ref(placed)["R3"]["locked"] is True, "基准件未锁定")
    pads=pins(placed)
    paths=[]
    for net in sorted(placed["nets"]):
        nodes = sorted([xy(p) for p in pads.values() if p["net"]==net])
        check(len(nodes)==3 and len({p[0] for p in nodes})==1,"焊盘未对齐")
        paths.extend(line(net,a,b,w) for a,b in zip(nodes,nodes[1:]))
    t=paths[0]
    mid=[(a+b)/2 for a,b in zip(t["start"],t["end"])]
    paths.append(via(t["net"],mid,rule))
    change=policy(placed,nets=placed["nets"],kinds=["line","via"],init=True)
    apply(win,placed,paths,change)
    save(out/"ops.json",[dict(policy=grant,ops=ops),dict(policy=change,ops=paths)])


def trusted_design(source, spec):
    from src.eda.client import load,plain
    source=plain(source)
    files=list((source/"design").rglob("*.eprj3"))
    check(len(files)==1 and load(source/"intent.json")==spec,"此命令仅适用指定样板")
    hashes=load(source/"design-hashes.json")
    check(manifest(files[0].parent)==hashes["saved"]==hashes["reopened"],"设计已变更，请重新审核")
    return files[0]


def run_layout(cli,source):
    from src.eda.client import load
    from src.eda.flow import HOME
    from src.geometry.contact import connectivity,rectangle
    spec=load(HOME/"examples/connection.json")
    index=trusted_design(source,spec)
    p,b=candidate(cli,index,spec,parallel_layout,render=[-350,750,100,-750],gerber=True)
    res=describe(spec,load(cli.output/"re-sch.json"),b)
    res.update(copper=connectivity(b,spec["nets"]),tracks=len(b["lines"]),vias=len(b["vias"]),
               locked=sorted(c["ref"] for c in b["components"] if c["locked"]),
               length_mm=round(MIL*sum(math.dist(l["start"],l["end"]) for l in b["lines"]),5))
    check(all(t["ok"] for t in res["checks"].values()) and res["copper"]["ok"] and
          b["drc"]["pass"] is True and not b["drc"]["groups"] and not b["drc"]["issues"]
          and res["tracks"]==4 and res["vias"]==1 and res["locked"]==["R3"]
          and len(b["frames"])==1 and rectangle(b["frames"][0]["source"])==(0,-680,400,0),
          "布线对照不符，禁止采纳")
    save(cli.output/"result.json",res)
    return res
