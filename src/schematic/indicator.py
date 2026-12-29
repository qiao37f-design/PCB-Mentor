"""受限中文指示板需求。拒绝含糊、冲突和超出本例的输入，按最保守压降计算上界。"""
import re
import unicodedata
from decimal import Decimal as D
from src.eda.client import Refusal,check,load,save
from src.eda.flow import create,HOME

RESISTORS = (
    ("C21190","0603WAF1001T5E",1000),
    ("C22975","0603WAF2001T5E",2000),
)


class NoSuitableResistor(Refusal):
    """单独标记确实无合适物料的情况，不能把任意解析失败算作拦截成功。"""


def parse(text):
    """限定全部词块，避免对后半句的否定、第二组电源或额外负载视而不见。"""
    text=re.sub(r"\s+","",unicodedata.normalize("NFKC",text)).upper()
    fields={}
    prompts={"type":"板层和指示灯颜色","power":"直流电压和容差","limit":"电流上限",
             "parts":"指示灯型号和排针规格","plus":"1 脚极性","return":"2 脚接地方式"}
    pieces=re.split("[,。；;、]+",text.rstrip("。,;；"))
    grammar={
        "type":r"(?:请)?(?:画|设计|做|生成)(?:一块)?(?:2|两)层红色(?:LED)?指示灯板",
        "power":r"(?:输入|电源)?(?:直流)?(3\.3)V±(5(?:\.0)?)%(?:直流|DC)?",
        "limit":r"(?:支路)?电流(?:上限|不超过|≤|<=)([0-9]+(?:\.[0-9]+)?)MA",
        "parts":r"(?:使用|采用|用)KT-0603R(?:和|与)2\.54MM(?:双针|2针)排针",
        "plus":r"(?:J1)?1脚(?:接)?(?:正极|电源正极)",
        "return":r"(?:J1)?2脚(?:接地|接GND|负极)"
    }
    for piece in pieces:
        matches=[(k,re.fullmatch(v,piece)) for k,v in grammar.items()]
        found=[(k,m) for k,m in matches if m]
        check(len(found)==1,"存在未识别、否定或超范围要求，请核对指示板输入")
        k,m=found[0]
        check(k not in fields,"需求重复或有冲突，请核对"+prompts[k])
        fields[k]=m.groups()
    check(set(fields)==set(grammar),"请先补充"+"、".join(prompts[k] for k in grammar if k not in fields))
    check("直流" in text or "DC" in text,"必须给出直流电源")
    limit=D(fields["limit"][0])
    check(0<limit<=4,"电流上限应大于 0 且不超过 4 mA")
    # 工程数据使用十进制文本与 JSON 数字往返。不得向上舍入后放行更严的上限。
    check(D(str(float(limit))) == limit, "电流上限精度过高，请明确可表示的 mA 数值再试")
    return dict(v=float(fields["power"][0]),tolerance_percent=float(fields["power"][1]),
                limit_ma=float(limit),layers=2,led="KT-0603R",connector_pitch_mm=2.54,plus="J1.1",ground="J1.2")


def select(req):
    v_max=D(str(req["v"]))*(1+D(str(req["tolerance_percent"]))/100)
    options=[]
    for code,name,ohms in RESISTORS:
        r_min=D(ohms)*D("0.99")
        # 20 mA 的 Vf 不能外推到毫安级。按正向压降至少为零，连 LED 短路也计入。
        imax=1000*v_max/r_min
        power=imax*v_max
        ok=imax<=D(str(req["limit_ma"])) and power<=100
        options.append(dict(supplier=code,name=name,ohm=ohms,part_tolerance_percent=1,rated_mw=100,
                            r_min_ohm=float(r_min),v_max=float(v_max),i_upper_ma=float(imax),
                            p_upper_mw=float(power),eligible=ok,footprint="R0603",
                            source="https://www.lcsc.com/product-detail/"+code+".html"))
    eligible=[row for row in options if row["eligible"]]
    if not eligible:
        raise NoSuitableResistor("两种电阻都不能保证要求的电流上界。可选电阻能保证的最低上界为 %g mA，已停止绘制。" %
                                 min(row["i_upper_ma"] for row in options))
    return options,min(eligible, key=lambda row: row["ohm"])


def selection_note(options):
    qualified = sum(row["eligible"] is True for row in options)
    return (f"{len(options)} 个候选型号中，{qualified} 个满足电流和功耗上限。"
            "从合格型号中选取阻值最小者。无最低亮度或最低电流保证。")


LEGACY_SELECTION = "从满足保守上限的两只电阻中取阻值较小者。无最低亮度或最低电流保证。"


def checked_intent(stored):
    """按当前规则重算。只允许历史版本中已核对的那一句选型说明不同。"""
    check(isinstance(stored, dict) and isinstance(stored.get("request"), str), "指示板需求缺失")
    spec = design(dict(load(HOME/"examples/indicator.json"), request=stored["request"]))
    check(stored == spec or stored == dict(spec, strategy=LEGACY_SELECTION), "输入或物料决策不一致")
    return stored


def design(input_data):
    req=parse(input_data["request"])
    options,res=select(req)
    geometry=input_data["mechanical"]
    check(geometry==load(HOME/"examples/indicator.json")["mechanical"],"机械尺寸暂只支持随附样板，请复核定位和边界")
    return dict(title="Case 04 · 低压红色指示灯",request=input_data["request"],requirements=req,
                mechanical=geometry,frame=geometry["frame"],protected=["J1"],candidates=options,
                strategy=selection_note(options),
                domains={"电源入口":["J1"],"限流":["R1"],"指示":["D1"]},
                parts=[
                    dict(ref="J1",name="B-2100S02P-A110",supplier="C124375",footprint="HDR-TH_2P-P2.54-V-M-1",x=860,y=430),
                    dict(ref="R1",name=res["name"],supplier=res["supplier"],footprint="R0603",x=560,y=490,rotation=90),
                    dict(ref="D1",name="KT-0603R",supplier="C2286",footprint="LED0603-R-RD",x=420,y=380)],
                nets={"VPLUS":["J1.1","R1.1"],"LED_A":["R1.2","D1.1"],"GND":["D1.2","J1.2"]},
                references=["https://item.szlcsc.com/2659.html","https://www.lcsc.com/product-detail/C124375.html"],
                acceptance=input_data["acceptance"],scope=input_data["scope"])


def circuit(spec,parts):
    p={c["ref"]+"."+v["n"]:v for c in parts for v in c["pins"]}
    check(set(p)=={k for keys in spec["nets"].values() for k in keys},"端点数目不符")
    check((p["D1.1"]["name"],p["D1.2"]["name"])==("A","K"),"LED 符号极性不符")
    for k,d in {"D1.1":0,"D1.2":180,"J1.1":180,"J1.2":180,"R1.1":90,"R1.2":270}.items():
        check(p[k]["direction"]==d,"方向不符 "+k)
    result=[]
    for net,(a,b) in spec["nets"].items():
        x,y=p[a]["x"],p[a]["y"]
        u,v=p[b]["x"],p[b]["y"]
        if net=="VPLUS":
            nodes=[(x,y),(x-50,y),(x-50,v+50),(u,v+50),(u,v)]
        elif net=="LED_A":
            nodes=[(x,y),(x,v),(u,v)]
        elif net=="GND":
            nodes=[(x,y),(x-60,y),(x-60,y-85),(u-50,y-85),(u-50,v),(u,v)]
        lines=[[*src,*dest] for src,dest in zip(nodes,nodes[1:])]
        result.append(dict(pin=a,net=net,lines=lines))
    return result


def generate(cli,projects,input_data,blank_from=None):
    spec=design(input_data)
    path,result=create(cli,projects,spec,wire_builder=circuit,blank_from=blank_from)
    check(result["parts"]==3 and result["pads"]==6 and result["layers"]==2 and not result["sch_issues"],
          "重开后原理图检查或板级数量异常")
    save(cli.output/"result.json",result)
    return result
