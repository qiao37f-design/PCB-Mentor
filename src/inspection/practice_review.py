"""把集线器课题的规则接入实测审核。只处理本课题约定的供电、管脚及双网表，不控制编辑器。"""
from math import dist, fsum

from src.eda.client import check, load, manifest, plain, save
from src.eda.flow import check_parts
from src.geometry.contact import connectivity
from src.inspection.practice_clock import audit as clock
from src.inspection.practice_pairs import hub_pairs, measure_pairs
from src.inspection.practice_drills import native_records
from src.inspection.practice_layers import protected_view
from src.inspection.differential import inspect as check_spacing, match_drc
from src.routing.practice_precision import bind_native
from src.inspection.practice_usb import audit as usb
from src.learning.store import database, propose, topics
from src.pcb.actions import MIL, xy
from src.routing.practice_adapter import adapt, proofs_for
from src.routing.practice_geometry import Field
from src.routing.practice_teardrop import audit as tears
from src.routing.practice_tear_copper import audit as neighbors
from src.schematic.nets import normal, parse_pads, verify_schematic

RULES = ("CLK-8041", "USB-AC-8041", "USB-PAIR-8041", "USB-COURSE", "EDA-TEAR")
DEVICE = ("PM-RGC64-EP", "TUSB8041")
PROTECTOR = ("C48260", "TPD1E10B06DPYR", "X1SON-2_L1.0-W0.6-P0.65-BI")
SOURCES = {
    "chip": "https://www.ti.com/lit/ds/symlink/tusb8041.pdf",
    "clamp": "https://www.ti.com/lit/ds/symlink/tpd1e10b06.pdf",
    "switch": "https://www.richtek.com/assets/product_file/RT9742/DS9742-10.pdf",
    "lesson": "https://wiki.lceda.cn/zh-hans/design-production/pcb-design/moduler-design/usb-moduler.html",
}


def power(board, intent):
    """器件和焊盘身份须在调用前按读回记录校验，保护件只认可明确的双端料号。"""
    parts = {c["ref"]:c for c in board["components"]}
    check(len(parts) == len(board["components"]) and
          (parts["U1"]["supplier"], parts["U1"]["part"]) == DEVICE, "主控型号与实际读数不符")
    pads = {}
    for ref, c in parts.items():
        for p in c["pads"]:
            pads.setdefault(ref+"."+p["n"], []).append(p)
    owners = {p:k for k, labels in normal(intent["nets"]).items() for p in labels}

    def require(pin, net):
        check(len(pads.get(pin, ())) == 1 and pads[pin][0]["net"] == owners.get(pin) == net,
              "电源、控制或反馈网络不符 "+pin)
        return pads[pin][0]

    for name, keys in {
        "HOST":["J1.1","R2.1"], "SENSE":["R2.2","R3.1","U1.48"],
        "GND":["R3.2","U1.EP","R1.2","R17.2"], "RBIAS":["R1.1","U1.64"],
        "CORE":["J6.9","J6.11"], "IO33":["J6.13"],
        "RESET_N":["U1.50","J6.15","R17.1"],
    }.items():
        for key in keys:
            require(key, name)
    for ref, code, part in [("R1","C23127","0603WAF9531T5E"), ("R2","C23129","0603WAF9092T5E"),
                            ("R3","C25804","0603WAF1002T5E")]:
        check((parts[ref]["supplier"], parts[ref]["part"]) == (code,part), "不能继承其他物料的阻值 "+ref)
    for i, (en, oc) in enumerate(zip((36,35,33,32),(46,47,44,43)),1):
        switch = "U"+str(i+1)
        check((parts[switch]["supplier"], parts[switch]["part"]) == ("C250546","RT9742CGJ5"),
              "未经确认的电源开关 "+switch)
        for suffix, net in enumerate((f"VOUT{i}","GND",f"OC{i}_N",f"EN{i}",f"IN{i}"),1):
            require(switch+"."+str(suffix), net)
        for pin,net in [(f"U1.{en}",f"EN{i}"), (f"U1.{oc}",f"OC{i}_N"),
                        (f"J6.{i*2-1}",f"IN{i}"), (f"J{i+1}.1",f"VOUT{i}"),
                        (f"C{26+2*i}.1",f"VOUT{i}"),(f"C{26+2*i}.2","GND"),
                        (f"C{34+i}.1",f"VOUT{i}"),(f"C{34+i}.2","GND")]:
            require(pin, net)
    # 监测引脚的分压取本电路的 90.9 kΩ / 10 kΩ，不能套另一款主控的 3.4 V 输入。
    positive = ("HOST", "VOUT1", "VOUT2", "VOUT3", "VOUT4")
    ports = {net:[] for net in positive}
    other = []
    for ref, c in parts.items():
        if not ref.startswith("D"):
            continue
        proof = c["supplier"], c["part"], c["footprint"]["name"]
        if proof != PROTECTOR:
            other.append(ref)
            continue
        check(len(c["pads"]) == 2 and {p["n"] for p in c["pads"]} == {"1","2"}, "保护件引脚异常 "+ref)
        p, g = sorted(c["pads"],key=lambda v:v["n"])
        if g["net"] != "GND":
            p,g = g,p
        net = p["net"]
        check(g["net"] == "GND" and net in ports, "专用 VBUS 保护件接到数据线或未接地 "+ref)
        require(ref+"."+g["n"], "GND")
        require(ref+"."+p["n"], net)
        jack = require("J"+str(positive.index(net)+1)+".1", net)
        ports[net].append(dict(ref=ref, connector_gap_mm=round(MIL*dist(xy(jack),xy(p)),6),
                               role="仅核对 VBUS 并联支路", reverse_standoff_v=5.5))
    return dict(ports=ports, missing=[n for n in positive if not ports[n]], unclassified_diodes=other,
                switch_count=4, sense_at_5v_nominal_v=round(5*10000/(90900+10000),6),
                supply_assurance=None, data_esd_verified=None,
                review=["J6 需提供独立稳压及有效复位驱动，两路电源稳定至少 3 ms 后才可释放复位。",
                        "端口电流、开关限流、浪涌和热条件不能由网络连接推断。",
                        "VBUS 钳位不能证明数据线受保护，未评估动态钳位电压和静电抗扰度。"])


def spacing_review(board, spec, *, reference=None):
    """分段组来自已检查的芯片与接口顺序。无声明时可用另一稿的规则作预警。"""
    if not board.get("pairs") and reference is None:
        return None
    declarations = []
    for pair in hub_pairs(spec):
        for p, m in zip(pair["positive"], pair["negative"], strict=True):
            check(p[0].endswith("P") and m[0] == p[0][:-1]+"M", "发送或接收差分极性不符")
            declarations.append(dict(name="PM_"+p[0][:-1], positiveNet=p[0], negativeNet=m[0]))
    check(len(declarations)==20, "差分子组不完整")
    if board.get("pairs"):
        check(reference is None and board.get("pair_cfg"), "已声明的差分组须使用本次现场规则")
        raw = board["pair_cfg"]
    else:
        raw = reference
    result = check_spacing(board, {"Physics":{"Differential Pair":raw}}, declared=declarations)
    if result["native"]:
        match_drc(board, result)
    return result


def inspect(stage, *, parasitic_pf=None, layout=None, comparison=None):
    """输入为封存或另建的只读走线阶段目录，复核时不启动 EDA。"""
    root = plain(stage)
    indexes = list(plain(root/"design").rglob("*.eprj3"))
    check(len(indexes) == 1, "需要一份独立工程")
    index = plain(indexes[0])
    check(index.is_relative_to(root) and index.stem == index.parent.name, "索引路径不符")
    expected = load(plain(root/"design-hashes.json"))
    check(manifest(index.parent) == expected["saved"] == expected["reopened"], "保存重开后文件已变化")
    spec, sch, board = (load(plain(root/f)) for f in ("intent.json","re-sch.json","re-pcb.json"))
    details = None
    has_regions = bool(board["fills"] or board["keepouts"])
    if has_regions:
        check(layout and board.get("pairs"), "有地铜的课题需要模块外形、原生禁区和差分组")
        documents = list(index.parent.rglob("*.epcb2"))
        check(len(documents)==1, "需核实单板原生孔径")
        board, diffs = bind_native(board, native_records(documents[0])["VIA"])
    check_parts(spec, board)
    check(all(r["ok"] for r in verify_schematic(spec, sch).values()), "原理图与意图不符")
    nets = normal(spec["nets"])
    check(parse_pads(board["pads"]) == nets, "PCB 网表与原理图不符")
    proofs = proofs_for(board, index)
    real = adapt(board, sch, nets, proofs=proofs)
    clock_view = board
    if has_regions:
        view = protected_view(real, layout["outlines"], margin_mil=layout["clock_margin_mil"],
                              neck_mil=layout["neck_mil"])
        field = Field(view["board"], real["nets"], None, ())
        details = dict(guard=view["guard"], ground=view["reference"], regions=len(board["keepouts"]),
                       via_corrections=len({v["id"] for v in diffs}))
        clock_view = dict(board, fills=[], keepouts=[])
    else:
        field = Field(real["board"], real["nets"], None, ())
    state = connectivity(real["board"], real["nets"])
    check(state["ok"] and not sch["drc"] and board["drc"]["pass"] and not board["drc"]["issues"],
          "先解决原生违规、短路、未连或未知图元")
    t = tears(board,index.parent,compact=True)
    n = neighbors(board,index.parent)
    check(t["ok"] and n["ok"], "泪滴边距有冲突或尚未证实")
    oscillator = clock(spec, sch, clock_view, parasitic_pf=parasitic_pf)
    spacing = spacing_review(board, spec, reference=comparison)
    pairs = measure_pairs(sch, board, spec)
    link = usb(board, sch, spec, pairs)
    check(link["summary"]["full_set"], "信号组不完整")
    ports = power(board,spec)
    check(manifest(index.parent) == expected["reopened"], "复核期间原件发生变化")
    rules = {r["id"]:r for r in topics()["rules"] if r["id"] in RULES}
    check(set(rules) == set(RULES), "课程规则未完整登记")
    lengths = [v["center_to_connector_pin_mil"]*MIL for v in link["capacitors"]]
    holes = [r[k]["nearest_ground_mil"] for r in link["via_pairs"] for k in ("positive","negative")]
    known = [v*MIL for v in holes if v is not None]
    return dict(status="review", evidence="离线复核已保存的教学走线。不执行写板或联网。",
                native=dict(layers=list(field.layers),physical=board.get("physical") is not None,
                            rule=field.rule["source"],parts=len(board["components"]),pads=board["padCount"],
                            through=len(proofs),tracks=len(board["lines"]),vias=len(board["vias"]),
                            connected=state["matched"],total=state["total"],drc=0,tears=t["active"],
                            interaction_count=t["pairs"]+n["pairs"]),
                clock=oscillator, differential=pairs, link=link, power=ports, rules=rules,
                spacing=spacing, protected=details,
                placement=dict(mean_cap_to_connector_mm=round(fsum(lengths)/len(lengths),6),
                               max_return_gap_mm=round(max(known),6) if known else None,
                               return_unknown=len(holes)-len(known)),
                sources=SOURCES,electrical_pass=None,physical_test=None)


def proposals(report):
    native, clock_report = report["native"], report["clock"]
    scope = "TUSB8041:USB3HUB:"+str(len(native["layers"]))+"L:4.1.78"
    data = report["link"]["summary"]
    xi,xo = (clock_report["signals"][net]["path_mm"] for net in ("XI","XO"))
    notes = {
        "CLK-8041":f"晶体线端路径 XI {xi} mm、XO {xo} mm。频稳、实际负载及起振另验。",
        "USB-AC-8041":f"隔直电容 {data['nearer_connector']}/{data['capacitors']} 只按距离比较更靠接口，检查发送链两侧。",
        "USB-PAIR-8041":f"绘制总差有 {data['ti_delta_risks']} 组提示，分段筛查 {data['ti_subpair_delta_flags']} 组提示。仍需核实异对隔离与回流。",
        "USB-COURSE":f"需复核 VBUS 保护的端口数为 {len(report['power']['missing'])}。数据静电与供电能力另验。",
        "EDA-TEAR":f"实读 {native['tears']} 个有效泪滴，核对 {native['interaction_count']} 对。原生回读仍须独立检查。",
    }
    spacing = report.get("spacing")
    if spacing:
        role = "原生分组复核" if spacing["native"] else "借用同题规则的预检"
        notes["USB-PAIR-8041"] += f" {role}发现 {spacing['issues']} 处同对线距不足。"
    else:
        notes["USB-PAIR-8041"] += " 本稿缺少差分间距专项复核。"
    return [dict(name=k,scope=scope,kind="工程知识",note=v,options={},
                 evidence=report["rules"][k]["source"]) for k,v in notes.items()]


def record(report, folder):
    """每次生成独立待核经验，绝不自动升为对其他板生效的规则。"""
    base = plain(folder)
    save(base/"review.json",report)
    rows = proposals(report)
    save(base/"proposals.json",rows)
    with database(base/"experience.sqlite",create=True) as db:
        for row in rows:
            propose(db,**row)
    with database(base/"experience.sqlite") as db:
        check(db.execute("SELECT COUNT(*) FROM active").fetchone()[0] == 0 and
              db.execute("SELECT COUNT(*) FROM entry").fetchone()[0] == len(rows), "待核记录数量不符")
