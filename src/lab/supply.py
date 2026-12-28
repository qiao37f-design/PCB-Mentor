"""小信号驱动点阻抗。支路仅含串联的等效元件，频率单位 Hz、阻抗单位 Ω。"""
import math

LOW, HIGH = 1e4, 1e9
STEPS = 600


def resonance(cap):
    return 1e9 / (2*math.pi*math.sqrt(cap["cap_nf"]*cap["esl_nh"]))


def impedance(supply, hz):
    w = 2*math.pi*hz
    feed = complex(supply["feed_mohm"]*1e-3, w*supply["feed_nh"]*1e-9)

    def branch(cap):
        return complex(cap["esr_mohm"]*1e-3, w*cap["esl_nh"]*1e-9-1e9/(w*cap["cap_nf"]))

    first = 1/feed + 1/branch(supply["first"])
    both = first + 1/branch(supply["second"])
    return abs(1/first), abs(1/both)


def landmarks(supply):
    """无损并联的电纳过零点仅用作候选采样位置，实际值必须带回各支路损耗。"""
    a, b = sorted((supply["first"], supply["second"]), key=resonance)
    fa, fb = resonance(a), resonance(b)
    # 令 x = (2πf × 10⁻⁹)²。忽略损耗，清分母后得到 qx² − px + 1。
    # 重合极点可能留下额外根，只作采样提示，不把它当作实测峰。
    u, v, feed = a["cap_nf"], b["cap_nf"], supply["feed_nh"]
    m, n = u*a["esl_nh"], v*b["esl_nh"]
    p = m+n+feed*(u+v)
    q = m*n + feed*(u*n+v*m)
    # 改写判别式避免两个相近大数相减。
    root = math.sqrt((m-n+feed*(u-v))**2 + 4*feed*feed*u*v)
    roots = [2/(p+root), (p+root)/(2*q), 1/(m+u*feed), 1/(n+v*feed)]
    return [fa, fb] + [math.sqrt(x)*1e9/(2*math.pi) for x in roots]


def sweep(supply):
    marks = landmarks(supply)
    # 先对数扫频，再在两只电容的自谐振之间细分。两端点不算作局部峰。
    start, end = max(LOW, marks[0]), min(HIGH, marks[1])
    grid = {LOW*(HIGH/LOW)**(i/STEPS) for i in range(STEPS+1)}
    grid.update(f for f in marks if LOW <= f <= HIGH)
    if start < end:
        grid.update(start*(end/start)**(k/128) for k in range(1, 128))
    table = [(f, *impedance(supply, f)) for f in sorted(grid)]
    candidates = []
    for a, b, c in zip(table, table[1:], table[2:]):
        if not (start < b[0] < end and b[2] > a[2] and b[2] > c[2]):
            continue
        left, right = max(a[0], start), min(c[0], end)
        # 对每个已夹住的峰局部细化。仍不能据有限采样声称不存在更窄的峰。
        for _ in range(44):
            x, y = (2*left+right)/3, (left+2*right)/3
            if impedance(supply, x)[1] < impedance(supply, y)[1]:
                left = x
            else:
                right = y
        f = (left+right)/2
        before, both = impedance(supply, f)
        # 排除由浮点抖动或频带截断制造的假峰。只记录两边都有下降的局部最大值。
        margin = min(f*1e-3, (f-start)*0.5, (end-f)*0.5)
        if margin > 0 and all(both > impedance(supply, f+s*margin)[1]*(1+1e-10) for s in (-1, 1)):
            candidates.append(dict(hz=f, single_ohm=before, both_ohm=both, ratio=both/before))
    peak = max(candidates, key=lambda p: p["both_ohm"], default=None)
    if peak is not None and peak["hz"] not in grid:
        table.append((peak["hz"], peak["single_ohm"], peak["both_ohm"]))
        table.sort()
    return dict(first_hz=resonance(supply["first"]), second_hz=resonance(supply["second"]),
                peak=peak, samples=table, units=["Hz", "Ω 仅第一支路与供电", "Ω 两支路与供电"])
