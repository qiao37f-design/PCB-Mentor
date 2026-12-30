"""从编辑器读取已启用的差分约束，按同层线段实宽复算。线长只计绘制段。"""
from collections import defaultdict
from itertools import product
from math import dist, fsum

from src.eda.client import check, Refusal
from src.geometry.contact import EPS, segments
from src.pcb.actions import MIL
from src.routing.local_geometry import number


def limits(config):
    """只认已核实的全板统一毫米表。不得将一般间距或原生文件内部刻度当差分间距。"""
    try:
        group = config["Physics"]["Differential Pair"]
        check(list(group) == ["differentialPair"], "存在未解析的差分规则或自定义分组")
        row = group["differentialPair"]
        form = row["form"]
        check(row["unit"] == form["toleranceUnit"] == "mm" and row["isSetDefault"] is True
              and row["editName"] == "differentialPair", "差分规则单位或启用状态未确认")

        def single(key):
            table = form[key]
            check(type(table["status"]) is int and table["status"] == 1 and list(table["data"]) == ["1"],
                  "尚未支持分层差分规则")
            return table["data"]["1"]

        space, stroke = single("diffPairSpacingTables"), single("strokeWidthTables")
        values = (space["minValue"], stroke["minValue"], stroke["maxValue"], form["differentailPairLenTolerMax"])
        check(all(number(x) and x > 0 for x in values) and values[1] <= values[2]
              and space["maxValue"] is None, "差分间距、线宽或线长要求无法核实")
        return dict(zip(("gap", "low", "high", "skew"), (round(v / MIL, 9) for v in values)))
    except (KeyError, TypeError, ValueError, IndexError, ArithmeticError) as exc:
        raise Refusal("缺少可解析的差分规则表") from exc


def distance(a, b):
    return segments(a["start"], a["end"], b["start"], b["end"]) - (a["width"] + b["width"])/2


def gap_hits(positive, negative, gap):
    return [(a["id"], b["id"], d) for a, b in product(positive, negative)
            if a["layer"] == b["layer"] and (d := distance(a, b)) < gap - EPS]


def signed_delta(positive, negative):
    return fsum(sign * dist(s["start"], s["end"]) for sign, tracks in ((1, positive), (-1, negative))
                for s in tracks)


def inspect(board, config, *, declared=None):
    """缺少配对时必须明确传入设计意图，结果只算预检，不能宣称已注册或原生通过。"""
    try:
        rule = limits(config)
        active = {item["id"] for item in board["layers"]}
        check(board["unit"] == "mil" and len(active) == board["count"] == len(board["layers"])
              and all(type(i) is int for i in active), "铜层身份或线段单位不明")
        native = board.get("pairs")
        if declared is not None and native:
            check(sorted(native, key=lambda row: row["name"]) == sorted(declared, key=lambda row: row["name"]),
                  "原生分组与任务不符")
        groups = native or declared
        check(type(groups) is list and 0 < len(groups) <= 64 and
              len({v["name"] for v in groups}) == len(groups) and
              all(type(v["name"]) is str and v["name"].strip() for v in groups), "需要唯一、完整的差分组")
        targets = [v[k] for v in groups for k in ("positiveNet", "negativeNet")]
        check(all(type(t) is str and t.strip() for t in targets) and
              len(targets) == len(set(targets)) and set(targets) <= set(board["nets"]),
              "差分网络缺失、极性重合或被多次使用")
        for key in ("arcs", "polylines", "fills", "standalone", "pours", "poured"):
            check(not any(x.get("net") in targets for x in board[key]), "目标网络含未支持的图元")
        lines = board["lines"]
        check(len(lines) <= 2048 and len({item["id"] for item in lines}) == len(lines), "线段过多或标识重复")
        buckets = defaultdict(list)
        for s in lines:
            if s["net"] not in targets:
                continue
            check(type(s["id"]) is str and s["id"] and type(s["layer"]) is int and s["layer"] in active
                  and all(len(s[k]) == 2 and all(map(number, s[k])) for k in ("start", "end"))
                  and dist(s["start"], s["end"]) > EPS and number(s["width"])
                  and rule["low"] <= s["width"] <= rule["high"], "差分线身份、线宽或端点不符")
            buckets[s["net"]].append(s)
        results = []
        for pair in sorted(groups, key=lambda row: row["name"]):
            a, b = (buckets[pair[k]] for k in ("positiveNet", "negativeNet"))
            check(a and b, "缺少差分走线 " + pair["name"])
            delta = signed_delta(a, b)
            hits = gap_hits(a, b, rule["gap"])
            results.append(dict(**pair, signed_mil=round(delta, 9), skew_alert=abs(delta) > rule["skew"] + EPS,
                                hits=[dict(positive=x, negative=y, gap_mil=round(d, 9)) for x, y, d in hits]))
        return dict(native=bool(native), limit_mil=rule, pairs=results, issues=sum(len(v["hits"]) for v in results),
                    affected=sum(bool(v["hits"]) for v in results), skew_alerts=sum(v["skew_alert"] for v in results),
                    electrical_length=None)
    except (KeyError, TypeError, AttributeError, IndexError, ValueError, ArithmeticError) as exc:
        raise Refusal("差分实测图元或分组格式不符") from exc


def match_drc(board, review):
    """局部修改必须覆盖全部当前错误。不能把未知项、重复上报或缺少原生声明视作无错。"""
    expected = {tuple(sorted((h["positive"], h["negative"]))) for p in review["pairs"] for h in p["hits"]}
    try:
        drc = board["drc"]
        actual = []
        for item in drc["issues"]:
            d = item["details"]
            check(item["kind"] == item["group"] == "Differential Pair Error"
                  and item["rule"] == "differentialPair" and item["name"] == "Track to Track"
                  and d["obj1Type"] == d["obj2Type"] == "Track" and
                  sorted(item["objects"]) == sorted([d["obj1"], d["obj2"]]), "存在非差分线距错误或身份不符")
            actual.append(tuple(sorted(item["objects"])))
        groups = [{"name":"Differential Pair Error", "count":len(actual)}] if actual else []
        check(review["native"] and not review["skew_alerts"] and drc["pass"] is (not actual)
              and drc["groups"] == groups and len(actual) == len(expected) and set(actual) == expected,
              "原生错误与逐对象差分复算不一致")
    except (KeyError, TypeError, ValueError) as exc:
        raise Refusal("原生错误清单不完整") from exc
