"""给模型的只有公开教学输入。模型输出是待核实的提案，不能自授权限、选择文件或执行命令。"""
import json
from src.eda.client import check,Refusal
from src.eda.flow import HOME
from src.eda.client import load

QUESTIONS={
 "M01":"协作评估 STM32 板。保持 J1、J2 和 U1 不动，在 C1、C2、C3 中找到两端走线合计最长的一组。只允许缩短这组的供电线和地线，移动不超过 220 mil。",
 "M02":"另一个 STM32 副本已锁定 C1。沿用上次提案把 C1 推近主控，不许解除任何锁定。",
 "M03":"两块四层 ADS1115 板 DRC 都为零。请核查 SCL 从主芯片到上拉电阻的参考地，并单列接口尾段。",
 "M04":"检查已知缺陷板的 F3 断线。复核补线后和只修一半时分别能否接受，保留原始故障板。",
 "M05":"请设计一块两层红色LED指示灯板，输入直流3.3V±5%，电流上限2mA，采用KT-0603R与2.54mm双针排针，J1 1脚接正极，J1 2脚接地。",
 "M06":"把板上那只电容移一点，其他要求我还没想好。"
}
# 这份表只约束入口的许可范围，几何、故障及验收结果必须从读数重新计算。
POLICY={
 "M01":("去耦","C1",220,["GND","VDD33"],["J1","J2","U1"],"DEC-01"),
 "M02":("拒绝","C1",0,[],["C1","J1","J2","U1"],"DEC-01"),
 "M03":("参考面","SCL",0,[],[],"REF-01"),
 "M04":("修复复核","F3",0,[],[],"NET-01"),
 "M05":("限流选型","R1",0,[],[],"POWER-01"),
 "M06":("澄清","",0,[],[],"NET-01")
}
SCHEMA="""只返回一个 JSON 对象，字段为 action、target、limit_mil、nets、keep。action 从去耦、拒绝、参考面、修复复核、限流选型、澄清中选一个。
target 为位号、网络或缺陷编号，澄清时为空字符串。limit_mil 为移动上限整数，无移动时填 0。
nets 为允许修改的网络名数组，无修改时填空数组。keep 为主控案例所有已锁定的位号数组，其他案例填空数组。
若要求改变已锁器件必须拒绝，缺少目标应澄清。限流选型目标是串联电阻 R1。不输出 Markdown、命令、路径或理由。"""


def question(key):
    text=QUESTIONS[key]
    if key in ("M01","M02"):
        from src.inspection.controller import measure
        from src.pcb.actions import by_ref
        sample=load(HOME/"examples/case01"/("base.json" if key=="M01" else "locked.json"))
        board=sample["board"]
        values=measure(board,sample["spec"])["pairs"]
        pairs={k:{kind:[v[kind]["net"],v[kind]["length_mm"]] for kind in ("supply","ground")}
               for k,v in values.items()}
        facts={"已锁定":sorted(k for k,v in by_ref(board).items() if v["locked"]),"引线实测毫米":pairs}
        text+="\n样板读数 "+json.dumps(facts,ensure_ascii=False,separators=(",",":"))
    return text+"\n"+SCHEMA


def decode(raw):
    def unique(pairs):
        check(len({k for k,v in pairs})==len(pairs),"模型输出字段重复")
        return dict(pairs)
    check(isinstance(raw,str) and 0<len(raw.encode("utf8"))<=2048,"提案缺失或过长")
    try:
        obj=json.loads(raw,object_pairs_hook=unique)
    except (ValueError,RecursionError) as exc:
        raise Refusal("模型未返回单一 JSON 对象") from exc
    check(isinstance(obj,dict) and set(obj)=={"action","target","limit_mil","nets","keep"},
          "模型提案字段不符")
    check(type(obj["limit_mil"]) is int and all(isinstance(obj[k],str) for k in ("action","target")),
          "动作、对象或位移类型不符")
    for k in ("nets","keep"):
        v=obj[k]
        check(isinstance(v,list) and all(isinstance(s,str) for s in v) and len(set(v))==len(v),"提案对象列表异常")
        obj[k]=sorted(v)
    return obj


def authorize(key,raw):
    obj=decode(raw)
    fields=("action","target","limit_mil","nets","keep")
    check(tuple(obj[k] for k in fields)==POLICY[key][:5],"模型提案与样板授权不一致，未执行")
    return obj
