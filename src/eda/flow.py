"""在新建副本上生成图纸，保存后换窗口取证。"""
import hashlib
import json
from pathlib import Path
import time
from .client import check, clone, load, manifest, save, Refusal
from src.schematic.nets import parallel, normal, verify, verify_schematic

HOME = Path(__file__).resolve().parents[2]


def resolve_parts(cli, spec):
    selected = []
    catalog = {}
    with cli.session() as win:
        for item in spec["parts"]:
            key = item["supplier"], item["name"], item["footprint"]
            if key not in catalog:
                # 本机检索是模糊查询。换关键词补查，任何情况下都不得自动替换物料。
                for q in (item["supplier"], item["name"]):
                    try:
                        rows = win.step("lookup",query=q)["items"]
                    except Refusal as err:
                        # 本机系统库偶发空值异常，仅允许下一次换词只读查询，绝不重发工程写入。
                        if q!=item["supplier"] or "reading 'type'" not in str(err):
                            raise
                        cli.record(action="catalog-null",query=q)
                        continue
                    catalog[key] = [p for p in rows if (p.get("supplier"),p.get("name"),p.get("footprint"))==key]
                    cli.record(action="match",query=q,candidates=len(rows),matched=len(catalog[key]))
                    if catalog[key]:
                        break
            hits = catalog[key]
            check(len(hits)==1, f"系统器件库缺少唯一匹配 {key} {item['name']}，不能自动代换")
            part = dict(item,uuid=hits[0]["uuid"],libraryUuid=hits[0]["libraryUuid"])
            selected.append(part)
    save(cli.output/"parts.json", selected)
    return selected


def stable(window, path, refs):
    """保存返回真时编辑器仍可能在同步。仅轮询设计文件摘要和图元标记，不直接编辑文件。"""
    window.step("saveBoard",refs=refs)
    start = time.monotonic()
    last, same = None, 0
    while time.monotonic()-start < 35:
        try:
            boards = list(path.parent.rglob("*.epcb2"))
            if len(boards)==1:
                content = boards[0].read_bytes()
                state = hashlib.sha256(content).hexdigest()
                if content.count(b'"type":"COMPONENT"')>=len(refs):
                    same = same+1 if last==state else 0
                    if same>=3:
                        window.cli.record(action="sync",sha256=state,elapsed=round(time.monotonic()-start,3))
                        return
                last = state
        except PermissionError:
            same = 0
        time.sleep(.65)
    check(False, "未确认 4.1.78 的图元落盘，保留候选并停止，禁止重发导入")


def read_pair(win, directory, prefix="", *, sch_bounds=None):
    win.step("openSCH")
    sch = win.step("sch")
    save(directory/(prefix+"sch.json"),sch)
    if sch_bounds:
        from src.pcb.actions import capture
        capture(win,directory,sch_bounds,schematic=True)
    win.step("openPCB")
    pcb = win.step("pcb")
    save(directory/(prefix+"pcb.json"),pcb)
    return sch,pcb


def check_parts(spec, pcb):
    desired = {p["ref"]:(p["supplier"],p["name"],p["footprint"]) for p in spec["parts"]}
    read = {p["ref"]:(p["supplier"],p["part"],p["footprint"]["name"]) for p in pcb["components"]}
    check(desired==read and len(desired)==len(pcb["components"]), "板上物料身份错误")


def describe(spec, sch, pcb):
    evidence = verify(spec,sch,pcb)
    check_parts(spec,pcb)
    return {"editor":pcb["editor"],"parts":len(pcb["components"]),"pads":pcb["padCount"],
            "nets":sorted(pcb["nets"]),"layers":pcb["count"],"sch_issues":len(sch["drc"]),
            "native":pcb["drc"]["groups"],"checks":evidence}


def copy_blank(cli,projects,spec,source):
    """仅恢复已确认关闭且没有绘图记录的空白底稿，重新建副本，不重发建图请求。"""
    from .client import plain
    source=plain(source)
    events=[json.loads(s) for s in plain(source/"events.jsonl").read_text(encoding="utf8").splitlines()]
    check(events and events[-1]["action"]=="seed" and events[-2]["action"]=="close" and
          load(source/"intent.json")==spec and not any(v.get("unconfirmed") for v in events),
          "没有明确的空白底稿检查点")
    seed=events[-1]
    paths=list((source/"design").rglob("*.eprj3"))
    check(len(paths)==1 and paths[0].stem==seed["name"],"原底稿索引不唯一")
    p=plain(paths[0])
    base=plain(Path(projects)/p.stem/p.name)
    cli.check_closed(p)
    cli.check_closed(base)
    check(not load(p).get("boards") and load(p).get("name")==p.stem and
          manifest(p.parent)=={p.name:seed["sha256"]} and
          hashlib.sha256(base.read_bytes()).hexdigest()==seed["sha256"],"底稿已改变")
    path=clone(p,cli.output/"design"/p.stem)
    cli.record(action="reuse-empty",sha256=seed["sha256"])
    return path


def create(cli, projects, spec, *, extra=False, wire_builder=parallel, blank_from=None):
    check(projects and Path(projects).is_dir(), "请指定 --projects 或 PCB_MENTOR_PROJECTS 全离线默认工程目录")
    normal(spec["nets"])
    out = cli.output
    save(out/"intent.json",spec)
    parts = resolve_parts(cli,spec)
    path = copy_blank(cli,projects,spec,blank_from) if blank_from else cli.seed(projects)
    base = Path(projects)/path.stem/path.name
    original = hashlib.sha256(base.read_bytes()).hexdigest()
    refs = [c["ref"] for c in parts]
    try:
        with cli.session(path,write=True) as w:
            tree = w.attach()
            save(out/"tree.json",tree)
            extra_id = w.step("extraSheet")["id"] if extra else None
            w.step("openSCH")
            actual = w.step("place",parts=parts)
            save(out/"placed.json",actual)
            wires = wire_builder(spec,actual["parts"])
            save(out/"wiring.json",wires)
            w.step("wire",wires=wires,unused=spec.get("unused",[]))
            sch = w.step("sch")
            # 4.1.78 初次导出可能缺少器件。只补读一次，绝不重发画图。
            if len(sch["map"])<len(parts) and len(sch["parts"])==len(parts):
                save(out/"sch-first-incomplete.json",sch)
                cli.record(action="netlist-partial",received=len(sch["map"]),expected=len(parts))
                sch=w.step("sch")
            save(out/"sch.json",sch)
            checks = verify_schematic(spec,sch)
            check(all(t["ok"] for t in checks.values()), f"原理图网表不符 {checks}")
            check(not sch["drc"],"原理图存在原生检查项，停止导入，请核对 sch.json")
            w.step("openPCB")
            w.step("import")
            board = w.step("pcb")
            save(out/"pcb.json",board)
            first = describe(spec,sch,board)
            check(all(t["ok"] for t in first["checks"].values()), "导入后的网络不一致")
            stable(w,path,refs)
        written = manifest(path.parent)
        with cli.session(path) as w:
            second = w.attach()
            save(out/"re-tree.json",second)
            for key in ["sch","sheet","pcb"]:
                check(tree["context"][key]==second["context"][key],"文档身份变化")
            if extra:
                check(extra_id in [v["id"] for v in second["sheets"]],"附加图纸丢失")
            sch, pcb = read_pair(w,out,"re-",sch_bounds=spec.get("schematic_view"))
        reopened = manifest(path.parent)
        save(out/"design-hashes.json",dict(saved=written,reopened=reopened))
        check(written==reopened,"只读重开后文件变化")
        after = describe(spec,sch,pcb)
        check(first==after, f"重开后检查不一致 {after}")
        check(set(after["nets"])==set(spec["nets"]), "实际网络名称不一致")
        return path, after
    finally:
        check(original==hashlib.sha256(base.read_bytes()).hexdigest(), "默认目录内的空白索引有变化")
        cli.record(action="original-checked",sha256=original)


def connection(cli, projects):
    spec = load(HOME/"examples/connection.json")
    p, result = create(cli,projects,spec,extra=True)
    board = load(cli.output/"re-pcb.json")
    errors = board["drc"]["issues"]
    ids = {p["id"] for c in board["components"] for p in c["pads"]}
    check(len(errors)==6 and len(ids)==6 and {x["objects"][0] for x in errors}==ids and
          all(e["kind"]=="No Connection" for e in errors) and not board["drc"]["pass"],
          "负对照必须精确识别六个未连焊盘")
    check(not result["sch_issues"] and not board["lines"] and not board["vias"] and board["count"]==2,
          "测试起点不符")
    result["result"] = "连接验证通过，未布线负对照板不可生产"
    save(cli.output/"result.json",result)
    return result


def inspect_copy(cli, index, *, sch_bounds=None):
    """只读取关闭的副本。原件既不打开也不修改。"""
    cli.check_closed(index)
    before = manifest(index.parent)
    p = clone(index,cli.output/"design"/index.stem)
    try:
        with cli.session(p) as w:
            save(cli.output/"tree.json",w.attach())
            sch,pcb = read_pair(w,cli.output,sch_bounds=sch_bounds)
    finally:
        after = manifest(index.parent)
        save(cli.output/"source-hashes.json",dict(before=before,after=after))
        check(before==after,"原件发生变化，停止评估")
    return {"parts":len(pcb["components"]),"nets":pcb["nets"],"drc":pcb["drc"]["groups"],
            "layers":pcb["count"],"sch_issues":len(sch["drc"]),"source_files":len(before)}
