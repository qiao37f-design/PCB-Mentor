"""理想模型只收显式教学输入，不从 EDA 名称推断几何或物理参数。"""
from decimal import Decimal
import json
from pathlib import Path

from src.eda.client import plain
from .line import standing, step
from .supply import sweep


DEFAULT = Path(__file__).resolve().parents[2] / "examples" / "lab.json"
CASE = "ideal-training-v1"
# 下限和上限限定演算规模与显示精度，均非器件电气极限或板厂工艺约束。
CAP = {"cap_nf": [0.001, 100000, "电容", "nF"],
       "esr_mohm": [0.1, 10000, "等效串联电阻", "mΩ"],
       "esl_nh": [0.001, 100, "等效串联电感", "nH"]}
LINE = {"step_v": [0.001, 5, "阶跃电压", "V"],
        "z0_ohm": [1, 500, "特性阻抗", "Ω"],
        "source_ohm": [0, 10000, "源电阻", "Ω"],
        "load_ohm": [0, 10000, "负载电阻", "Ω"],
        "delay_ns": [0.001, 1000, "单程延时", "ns"]}
SUPPLY = {"feed_mohm": [0.1, 10000, "供电等效电阻", "mΩ"],
          "feed_nh": [0.001, 1000, "供电等效电感", "nH"],
          "first": CAP, "second": CAP}
FIELDS = {"line": LINE, "supply": SUPPLY}


def unique(pairs):
    if len(pairs) != len(dict(pairs)):
        raise ValueError("输入存在重复字段")
    return dict(pairs)


def number(value, spec, key):
    if key == "load_ohm" and value == "open":
        return value
    low, high, title, unit = spec
    note = f"{title}需在 {low} 到 {high} {unit} 之间，最多六位小数"
    if type(value) not in (int, float, Decimal):
        raise ValueError(note)
    exact = Decimal(str(value))
    if not exact.is_finite() or not Decimal(str(low)) <= exact <= Decimal(str(high)):
        raise ValueError(note)
    if exact.is_zero():
        return 0.0
    if exact.adjusted() < -6 or exact != exact.quantize(Decimal("0.000001")):
        raise ValueError(note)
    return float(exact)


def validate(raw):
    def group(data, schema):
        if type(data) is not dict or data.keys() != schema.keys():
            raise ValueError("模型缺项或多出未定义字段。请核对 examples/lab.json 的参数和单位")
        return {k: group(data[k], v) if type(v) is dict else number(data[k], v, k)
                for k, v in schema.items()}

    if type(raw) is not dict or raw.get("case") != CASE:
        raise ValueError("只接受明确标记的 ideal-training-v1 理想教学模型")
    return {"case": CASE, **group({k: v for k, v in raw.items() if k != "case"}, FIELDS)}


def read(path=DEFAULT):
    file = plain(path)
    if not file.is_file() or file.suffix.lower() != ".json" or file.stat().st_size > 16384:
        raise ValueError("需要 16 KiB 以内的本机教学参数 JSON")
    try:
        raw = json.loads(file.read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                         parse_float=Decimal, parse_constant=Decimal)
    except (RecursionError, ArithmeticError) as exc:
        raise ValueError("模型结构或数值超出支持范围") from exc
    return validate(raw)


def evaluate(data):
    inputs = validate(data)
    line = step(inputs["line"])
    return dict(inputs=inputs, line=line, rf=standing(line["port"]), supply=sweep(inputs["supply"]),
                scope=dict(model="理想无损线、纯电阻端口和集中参数交流模型",
                           input="教学假设", eda_calls=0, external_calls=0,
                           board="未关联实际板卡", hardware="未验证", production="不可用于放行"))
