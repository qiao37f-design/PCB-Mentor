"""独立复算六、八层教学板。分开报告电气检查、信号主干投影和未知物理叠层。"""
from collections import Counter
import json
import math
import re
from zipfile import ZipFile

from src.eda.client import check,load,save,plain,Refusal
from src.eda.flow import HOME
from src.geometry.contact import rectangle
from src.geometry.drill import file_view
from src.optimization.gate import state_delta,collection
from src.pcb.acquisition import TARGETS,design
from src.pcb.actions import trusted_design,pins,MIL
from src.routing.acquisition import boxes,SLOT
from .benchmark import measurements
from .bundle import read_run
from .case01 import clean
from .case02 import compare
from .probe import unpack,verify_probe
from .reference import analyze
from .stack import layout,route_policy
from .stack_export import extract,verify_files


def ordered(data):
    return {f"file-{i+1}":data[k] for i,k in enumerate(sorted(data))}


def capture(root,count):
    """仅提取已关闭的样板副本。保留哈希及尺寸读数，不收录本机工程和封装库身份。"""
    root=plain(root)
    path=trusted_design(root,design(count))
    data=read_run(root)
    board=data["board"]
    saved,_=file_view(path,load(root/"saved.json"))
    check(not state_delta(saved,board),"保存与重开图元不一致")
    with ZipFile(plain(root/"gerber.zip")) as z:
        check(z.namelist().count("FlyingProbeTesting.json")==1,"飞针文件缺失或重复")
        probe=json.loads(z.read("FlyingProbeTesting.json"))
    check(probe==load(root/"probe.json"),"飞针文件与归档不一致")
    def table(name,fields):
        rows=unpack(probe[name])
        return dict(fields=fields,rows=[[r[k] for k in fields] for r in rows])
    compact=dict(lengthUnit=probe["lengthUnit"],
                 components=table("components",["COMPONENT_NAME","LAYER","ANGLE","X_COORDINATE","Y_COORDINATE"]),
                 pins=table("pins",["PIN_NAME","NET_NAME","PIN_X","PIN_Y","LAYER","HOLE_SIZE"]))
    def hashes(filename):
        return {k:ordered(v) for k,v in load(root/filename).items()}
    data.update(saved=clean(saved),probe=compact,source_hashes=hashes("source-hashes.json"),
                disk=hashes("design-hashes.json"),copper=extract(root,count),
                source="嘉立创 EDA 专业版独立副本保存与重开读数、铜图特征、飞针及钻表")
    clean(board)
    return data


def verify_holes(d):
    table=unpack(d["probe"]["pins"])
    contacts=pins(d["board"])
    hs=d["holes"]
    ids={k for k,p in contacts.items() if p["drill"]}
    check(len(hs)==len(ids)==10 and {h["pin"] for h in hs}==ids,"通孔清单不一致")
    for h in hs:
        key=h["pin"]
        pad=contacts[key]
        rows=[r for r in table if r["PIN_NAME"]==key.replace(".","_")]
        lib=h["library_mil"]
        check(lib and pad["drill"]==["ROUND",lib,lib] and h["position_mil"]==[pad["x"],pad["y"]]
              and rows and all(abs(row["HOLE_SIZE"]-lib)<.001 for row in rows),
              "封装、重开焊盘或飞针孔径不符 "+key)
        raw=h["api_raw"]
        check(raw[0]=="ROUND" and h["consistent"] is (abs(raw[1]-lib)<.05),
              "原始孔径差异未被正确记录 "+key)


def assess(d,count):
    check(type(count) is int and count in (6,8),"仅接收六、八层教学样板")
    try:
        return _assess(d,count)
    except (KeyError,IndexError,TypeError,ValueError,AttributeError,OverflowError) as exc:
        raise Refusal("多层证据缺项或格式不支持，请核对输入") from exc


def _assess(d,count):
    check(d["spec"]==design(count),"样板与指定层数或设计意图不符")
    disk=d["disk"]
    src=d["source_hashes"]
    check(src["before"]==src["after"]==src["backup"] and disk["saved"]==disk["reopened"],
          "来源、备份或保存重开校验失败")
    for manifest in (src["before"],disk["saved"]):
        check(manifest and all(re.fullmatch("[0-9a-f]{64}",v) for v in manifest.values()),"工程摘要不完整")
    b=d["board"]
    check(not state_delta(d["saved"],b),"重开图元变化")
    info=layout(b,d["spec"],TARGETS)
    routing=route_policy(b,count)
    review=measurements(d)
    check(review["ok"] and review["physical"]["matched"]==len(d["spec"]["nets"])==9,
          "电气、铜连接、几何或原生 DRC 检查不通过")
    probe=verify_probe(d["probe"],b,d["spec"])
    verify_holes(d)
    proof=verify_files(b,d["holes"],d["copper"])
    ref=analyze(b,proof,sample_count=count)
    check(ref["status"] in ("连续","跨隙风险"),ref.get("reason","缺少参考地证据"))
    ref["tail_mm"]=round(sum(math.dist(*s) for s in ref["interface_uncovered_mil"])*MIL,6)
    return dict(editor=b["editor"],count=count,order=info["order"],power=info["order"][-2],
                locked=info["placement"]["locked"],physical=info["physical"],routing=routing,
                connected=review["physical"]["matched"],drc=review["drc_details"],probe=probe,
                pads=b["padCount"],vias=review["vias"],length_mm=review["length_mm"],
                power_segments=proof["power_segments"],via_flashes=proof["via_flashes"],
                drill_count=proof["drill_count"],api_diameter_mismatches=proof["api_diameter_mismatches"],
                rule=b["rule"]["name"],reference=ref,proof=proof)


def require_fills(board,expected):
    """按几何清单核对，避免重复铜块和遗漏区域靠总面积互相抵消。"""
    rows=board["fills"]
    keys=set()
    actual=[]
    for f in rows:
        rect=rectangle(f["source"])
        # 本版编辑器把创建参数 0 回读为 0.2。实心区边界另由 G1 闭合矩形逐点复核。
        check(rect and f["net"]=="GND" and f["layer"]==15 and f["mode"]==0 and f["width"] in (0,.2)
              and f["locked"] is False and f["id"] not in keys,"地铜形状、身份、层别或锁定异常")
        keys.add(f["id"])
        actual.append(tuple(round(v,3) for v in rect))
    check(Counter(actual)==Counter(tuple(round(v,3) for v in box) for box in expected),
          "实际地铜与样板预期范围不同")
    return len(rows)


def compare_variants(normal,gap,repair=None):
    check(normal["source_hashes"]["before"]==gap["source_hashes"]["before"],"正常与缺口两版来源不同")
    compare(normal,gap,count=8)
    result=dict(normal_count=require_fills(normal["board"],boxes(False)),
                gap_count=require_fills(gap["board"],boxes(True)))
    if repair is not None:
        check(repair["source_hashes"]["before"]==gap["disk"]["reopened"],"修复副本来源不符")
        before,after=gap["board"],repair["board"]
        check(state_delta(before,after)==["fills"],"修复改动超出地铜")
        prior,current=collection(before["fills"]),collection(after["fills"])
        check(not prior-current and sum((current-prior).values())==1,"未完全保留原地铜或新增不止一块")
        result.update(repair_count=require_fills(after,boxes(True)+[SLOT]),
                      repair_area_mm2=round((SLOT[2]-SLOT[0])*(SLOT[3]-SLOT[1])*MIL**2,8))
    return result


def inspect_route(root,count,missing):
    data=capture(root,count)
    receipt=assess(data,count)
    require_fills(data["board"],boxes(missing))
    expected=data["spec"]["expected"]["gap" if missing else "continuous"]
    check(receipt["reference"]["status"]==expected,"实际投影与所选对照条件不一致")
    return receipt


def run(out,six=None,eight=None,gap=None,repair=None):
    """指定完整四组实机目录时重新提取，默认仅复算随包的脱敏读数。"""
    from src.reporting.stack import html_report
    roots={"six":six,"eight":eight,"gap":gap,"repair":repair}
    local=any(roots.values())
    check(not local or all(roots.values()),"请同时指定六层、八层、缺口、修复四份来源，避免不同批次混用")
    samples={}
    records={}
    for name,root in roots.items():
        count=6 if name=="six" else 8
        d=capture(root,count) if local else load(HOME/"examples"/"case05"/(name+".json"))
        records[name]=assess(d,count)
        samples[name]=d
        ref=records[name]["reference"]
        expected=d["spec"]["expected"]["gap" if name=="gap" else "continuous"]
        check(ref["status"]==expected,"参考地结果与设计意图不符 "+name)
        check(analyze(d["board"],None,sample_count=count)["status"]=="待确认","缺铜图时必须拒绝判定")
    require_fills(samples["six"]["board"],boxes(False))
    contrast=compare_variants(samples["eight"],samples["gap"],samples["repair"])
    check(len({v["editor"] for v in records.values()})==1,"编辑器版本不一致")
    refs=[v["reference"] for v in records.values()]
    check(all(r["inspected_mil"]==refs[0]["inspected_mil"] and
              r["interface_uncovered_mil"]==refs[0]["interface_uncovered_mil"] for r in refs),
          "主干路径或接口尾段发生附带变化")
    summary=dict(mode="工程目录与制造输出复核" if local else "脱敏重开读数复算",records=records,
                 contrast=contrast,physical="待确认",simulation="未进行",hardware="未验证")
    save(out/"summary.json",summary)
    with (out/"index.html").open("x",encoding="utf8",newline="\n") as fp:
        fp.write(html_report(summary))
    return dict(mode=summary["mode"],report="index.html",checks=len(records),
                statuses={k:v["reference"]["status"] for k,v in records.items()},
                added_mm2=contrast["repair_area_mm2"],interface_mm=refs[0]["tail_mm"],
                stack=summary["physical"],hardware=summary["hardware"])
