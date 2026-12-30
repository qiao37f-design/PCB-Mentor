"""独立教学网格的文本接口。求解器只见匿名坐标，不能接触工程或签发写入许可。"""
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from math import dist, floor, fsum

from src.eda.client import Refusal, check
from src.geometry.contact import Copper, connectivity
from src.pcb.actions import MIL, line, pins, xy
from src.routing.local_geometry import number
from src.routing.practice_geometry import Field, kind
from src.routing.practice_route import preview


@dataclass(frozen=True)
class Request:
    """数字报文与仅留在本机的网络、端点顺序分开。"""
    data: bytes
    identity: str
    frame: tuple
    layers: tuple
    tasks: tuple
    diameter: float
    hole: float
    pitch: float
    obstacles: tuple


def _fingerprint(board, nets):
    raw = json.dumps([board, nets], sort_keys=True, ensure_ascii=False, allow_nan=False)
    return sha256(raw.encode("utf8")).hexdigest()


def _inside(values, allowed, label):
    check(isinstance(values, (list, tuple)) and values and len(values) == len(set(values)) and
          all(type(i) is int for i in values) and set(values) <= set(allowed), label)
    return tuple(values)


def _write(*items):
    # 防止网名、标签或控制字符进入数值协议。
    check(all(number(x) for x in items), "网格报文只接受有限数值")
    return " ".join(map(str, items))


def _prepare(board, nets, pitch, selected, paths, follows, terminals,
             obstacles, diameter, hole, budget, clock_margin_mil):
    field = Field(board, nets, None, obstacles)
    x0, y0, x1, y1 = field.frame
    wide, high = x1-x0, y1-y0
    check(number(pitch) and 2 <= pitch <= 10 and min(wide, high) > 50 and max(wide, high) <= 8000
          and (floor(wide/pitch)+1)*(floor(high/pitch)+1)*len(field.layers) <= 18_000_000,
          "网格分辨率或板图规模超限")
    check(type(budget) is int and 1 <= budget <= 12_000_000, "每网搜索预算无效")
    rule = field.rule
    check(number(clock_margin_mil) and 0 <= clock_margin_mil <= 1000, "附加时钟净距无效")
    diameter = rule["diameter"] if diameter is None else diameter
    hole = rule["hole"] if hole is None else hole
    values = board["rule"]["via"]["viaSize"]["form"]
    for label, value in (("Outer", diameter), ("Inner", hole)):
        name = "via"+label+"diameter"
        check(number(value) and values[name+"Min"]/MIL <= value <= values[name+"Max"]/MIL,
              "过孔内外径超出板图约束")
    check(diameter > hole > 0, "需要正的过孔环宽")
    check(selected is None or isinstance(selected, (tuple, list)), "请按顺序提供网络清单")
    order = list(sorted(nets) if selected is None else selected)
    check(0 < len(order) <= 512 and len(set(order)) == len(order) and set(order) <= set(nets),
          "网格网络不存在、为空或重复")
    check(set(paths) <= set(order) and set(follows) <= set(order), "选层与引导只能用于所选网络")
    check(not any(v["locked"] and v["net"] in order for v in board["lines"]+board["vias"]),
          "所选网络已有锁定铜")
    check(not clock_margin_mil or set(order)=={"XI","XO"}, "时钟余量仅能用于独立时钟预演")
    ids = {n:i+1 for i,n in enumerate(sorted(nets))}
    check(len(ids) <= 1024, "网格网络过多")
    table = pins(board)
    check(set(terminals) <= {k for n in order for k in nets[n]}, "存在未授权的端口层限制")

    def mask(values):
        return sum(1 << field.layers.index(k) for k in values)

    gaps = field.gaps
    margin = max(.45, .045*pitch*pitch)
    header = _write(pitch, wide, high, len(field.layers), gaps["Track", "Board Outline"],
                    gaps["Via", "Board Outline"], diameter, gaps["Via", "Via"],
                    gaps["Track", "Track"], gaps["Via", "Track"], margin)
    rows = []

    def add(obj, cls, land):
        # 统一转换成左上角原点、Y 向下的匿名网格。矩形须重新排上下边界。
        a, b = obj.a, obj.b
        if obj.rect:
            a, b = (a[0], b[1]), (b[0], a[1])
        rows.append(_write(ids.get(obj.net, 0), mask(obj.layers), int(obj.rect), int(land),
                           a[0]-x0, y1-a[1], b[0]-x0, y1-b[1], obj.radius,
                           max(gaps[cls, "Track"], clock_margin_mil if obj.net not in ("XI","XO","GND") else 0.),
                           gaps[cls, "Via"]))

    for item in field.original:
        add(field.cover.get(item.pin, item), kind(item), bool(item.pin or item.hole))
        if item.hole:
            add(field.drill(item), "Hole", True)
    for block in field.blocks:
        add(block, "Track", True)
    check(len(rows) <= 12_000, "网格障碍数量过多")
    content = ["PMGRID1 "+header, str(len(rows)), *rows, str(len(order))]
    tasks = []
    previous = set()
    for name in order:
        options = paths.get(name, {})
        check(type(options) is dict and set(options) <= {"layers", "prefer", "width_mil", "via_cost",
               "turn_cost", "layer_cost"}, "未知网格策略项")
        allowed = _inside(options.get("layers", field.layers), field.layers, "网络选层错误")
        prefer = _inside(options.get("prefer", allowed[:1]), allowed, "优先层必须实际可用")
        width = options.get("width_mil", rule["width"])
        check(number(width) and rule["minimum"] <= width <= rule["maximum"], "候选线宽越界")
        via, turn, layer = [options.get(k, d) for k, d in
                            (("via_cost", 4200), ("turn_cost", 250), ("layer_cost", 12))]
        check(all(type(v) is int and 0 <= v <= limit for v,limit in
                  ((via, 100_000), (turn, 10_000), (layer, 1_000))), "候选代价系数无效")
        guide = follows.get(name)
        check(guide is None or guide in previous, "引导网必须先求解")
        labels = tuple(nets[name])
        check(2 <= len(labels) <= 1024, "每个待连网络需 2 至 1024 个端点")
        content.append(_write(ids[name], mask(allowed), mask(prefer), width,
                              via, turn, layer, budget, ids.get(guide, 0), len(labels)))
        ports = []
        for label in labels:
            pad = table[label]
            x, y = xy(pad)
            physical = field.layers if pad["layer"] == 12 else (pad["layer"],)
            permitted = _inside(terminals.get(label, physical), physical, "端点限制与实际焊盘层不符")
            check(set(allowed) & set(permitted), "所选层不能到达端点 "+label)
            check(pitch <= x-x0 <= wide-pitch and pitch <= y1-y <= high-pitch, "端点不能落在边界格点")
            content.append(_write(x-x0, y1-y, mask(permitted)))
            ports.append(tuple(sorted(set(permitted) & set(allowed))))
        tasks.append((ids[name], name, labels, allowed, width, budget, tuple(ports)))
        previous.add(name)
    data = ("\n".join(content)+"\n").encode("ascii")
    check(len(data) < 6_000_000, "匿名几何报文过大")
    return Request(data, _fingerprint(board, nets), field.frame, field.layers, tuple(tasks),
                   diameter, hole, pitch, tuple(deepcopy(obstacles)))


def prepare(board, nets, *, pitch=4, selected=None, paths=None, follows=None, terminals=None,
            obstacles=(), diameter=None, hole=None, budget=1_000_000, clock_margin_mil=0.):
    """生成本地求解输入。临时禁区与已有铜线保持只读。"""
    try:
        return _prepare(board, nets, pitch, selected, {} if paths is None else paths,
                        {} if follows is None else follows, {} if terminals is None else terminals,
                        obstacles, diameter, hole, budget, clock_margin_mil)
    except (KeyError, TypeError, AttributeError, ValueError, ArithmeticError, IndexError) as exc:
        raise Refusal("网格边界、网络或求解参数不可核对") from exc


def _parse(request, reply):
    check(isinstance(request, Request) and type(reply) is bytes and len(reply) < 2_000_000,
          "必须提供本轮请求和受限的网格回执")
    rows = iter(reply.decode("ascii").splitlines())
    x0, y0, x1, y1 = request.frame
    groups, failed, visited = {}, {}, {}

    def point(x, y):
        u, v = float(x), float(y)
        check(0 <= u <= x1-x0 and 0 <= v <= y1-y0 and
              all(abs(a-round(a/request.pitch)*request.pitch) <= .00001 for a in (u, v)),
              "回执坐标未落在原板合法格点上")
        return round(x0+u, 7), round(y1-v, 7)

    for code, name, labels, allowed, width, budget, ports in request.tasks:
        tag, target, count, *fields = next(rows).split()
        check(int(target) == code and 0 <= int(count) <= budget+len(labels), "任务顺序或预算与回执不一致")
        visited[name] = int(count)
        if tag == "F":
            indices = [int(k) for k in fields]
            check(indices and len(set(indices)) == len(indices) and
                  all(0 < i < len(labels) for i in indices), "未知或重复的受阻端点")
            failed[name] = [labels[i] for i in indices]
            continue
        check(tag == "N" and len(fields) == 1 and 0 <= int(fields[0]) <= 2048,
              "网格回执类型或新增图元数不符")
        added = []
        for _ in range(int(fields[0])):
            values = next(rows).split()
            if values[0] == "V":
                check(len(values) == 3 and len(allowed) > 1, "不允许的换层孔")
                added.append(dict(kind="via", net=name, at=list(point(*values[1:])),
                                  hole=request.hole, diameter=request.diameter))
            else:
                check(values[0] == "L" and len(values) == 6, "只允许直线或通孔")
                layer = int(values[1])
                check(0 <= layer < len(request.layers) and request.layers[layer] in allowed, "走线超出所选铜层")
                a, b = point(*values[2:4]), point(*values[4:])
                dx, dy = [abs(u-v) for u, v in zip(a, b)]
                check(a != b and (not dx or not dy or abs(dx-dy) < 1e-6), "非八向线段")
                added.append(line(name, a, b, width, request.layers[layer]))
        groups[name] = added
    check(next(rows, None) is None, "网格回执包含额外网络或数据")
    return groups, failed, visited


def _copper(field, op, index):
    label = "grid-"+str(index)
    if op["kind"] == "line":
        return Copper(label, op["net"], frozenset([op["layer"]]),
                      op["start"], op["end"], op["width"]/2)
    return Copper(label, op["net"], field.active, op["at"], op["at"],
                  op["diameter"]/2, hole=op["hole"]/2)


def _verify(board, nets, request, reply):
    from src.routing.practice_search import groups as components
    check(request.identity == _fingerprint(board, nets), "布线期间图元、规则或网表发生了变化")
    actions, failed, visits = _parse(request, reply)
    field = Field(board, nets, None, request.obstacles)
    check(field.layers == request.layers and field.frame == request.frame, "板框或层序发生变化")
    current = deepcopy(board)
    added = []
    total = len(board["lines"]) + len(board["vias"])
    for _, name, labels, _, _, _, ports in request.tasks:
        if name in failed:
            continue
        changes = actions[name]
        total += len(changes)
        check(total <= 2048, "超出独立教学核验的图元上限")
        prior = [item for item in field.original if item.net == name]
        for change in changes:
            item = _copper(field, change, len(added))
            reason = field.problem(item)
            check(not reason, f"{name} {item.a} 到 {item.b}，{reason}")
            field.add(item)
            prior.append(item)
            added.append(change)
        # 不接受只接上主要端点、却遗留独立线段或孤孔的回执。
        check(len(components(prior)) == 1, name+" 存在分离的铜组")
        pads = {v.pin:v for v in prior if v.pin}
        for label, allowed in zip(labels, ports, strict=True):
            pad = pads[label]
            check(any(pad is not other and other.layers.intersection(allowed) and
                      pad.contact(other) for other in prior), label+" 未在允许的图层上接入")
        for offset in range(0, len(changes), 350):
            current = preview(current, dict(nets=[name], ops=changes[offset:offset+350]))
    actual = connectivity(current, nets)
    check(not actual["shorts"] and not actual["unknown"] and
          all(actual["nets"][n]["connected"] for n in actions), "候选存在异网接触、未知图元或漏连")
    length = fsum(dist(o["start"], o["end"]) for o in added if o["kind"] == "line")
    vias = sum(o["kind"] == "via" for o in added)
    return dict(by_net=actions, failed=failed, visits=visits, connected=actual["matched"],
                total=actual["total"], tracks=len(added)-vias, vias=vias, added_mm=round(length*MIL, 6),
                complete=actual["ok"] and not failed, written=False, native_drc=False,
                scope="离线几何预演。编辑器自动产生的泪滴、铜区、信号质量和实物另验。")


def verify(board, nets, request, reply):
    """复核本轮求解器输出。拒绝遇阻网残片和混入的其他图元。"""
    try:
        check(isinstance(request, Request), "缺少网格请求")
        return _verify(board, nets, request, reply)
    except (StopIteration, KeyError, TypeError, AttributeError, ValueError, ArithmeticError, IndexError) as exc:
        raise Refusal("无法解读网格回执，保留输入供复核") from exc
