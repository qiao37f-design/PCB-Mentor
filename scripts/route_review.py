"""重训并重放训练记录，生成可离线阅读和打印的单文件复盘。"""
import argparse
from base64 import b64encode
from contextlib import redirect_stdout
from hashlib import sha256
from html import escape
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import train_routes as training
from src.eda.client import Refusal, check, load
from src.learning.route_rank import FEATURES, scorer
from src.routing.search import candidates, cost, methods, solve

REPORT = ROOT / "reports/route_learning"
TARGET = REPORT / "训练复盘.html"
FAMILIES = {"fan": "三路扇出", "turn": "两路转向", "nested": "内外嵌套", "split": "上下分流"}
METHODS = {"shortest": ("最短优先", "8"), "fixed": ("固定策略", "8"), "trained": ("学习排序", "8"),
           "fixed24": ("固定策略", "24"), "without_model": ("最短与固定", "2 × 8"), "combined": ("三法择优", "3 × 8")}
WEIGHTS = ("相对绕行量", "折点数 ÷ 4", "靠近包围框", "采样命中", "近邻采样")
EXAMPLES = {
    "nested-06": ("少走一段", "学习方案比固定策略短 4.69 mil，多一个折点。比较时先看总长，所以这次选了学习方案。", "fixed"),
    "split-13": ("多给几次机会", "同限 8 次时，只有学习排序找到解。固定策略放宽到 24 次，第 11 次找到短 56 mil 的路线。", "fixed24"),
    "fan-15": ("学习也会失手", "固定策略第 3 次找到解。学习排序尝试 8 次仍未完成，不能把这题记为板上无路可走。", "fixed"),
    "split-05": ("候选内无解", "穷举本轮候选也未布通。图中只画焊盘和禁行区，不能据此排除别的走法。", "fixed")
}


def ranking(group):
    rows = []
    for key, row in group["scores"].items():
        label, cap = METHODS[key]
        n = row["solved"]
        values = [f"{n} / {group['tasks']}", row["optimal"], row["examined"],
                  f'{row["common_mm"]:.3f}', row["common_bends"]]
        labels = ["完成", "达到最优", "实际尝试", "总长 mm", "总折点"]
        cells = "".join(f'<td data-title="{l}">{v}</td>' for l, v in zip(labels, values))
        rows.append(f'<tr class="{key}"><th scope="row">{label}<span>每题 {cap} 次</span></th>{cells}</tr>')
    return f"""<table class="result"><thead><tr><th>路线选择方式</th><th>完成</th><th>达到最优</th>
<th>实际尝试</th><th>总长 mm</th><th>总折点</th></tr></thead><tbody>{"".join(rows)}</tbody></table>
<p class="note">总长与折点只计上表都完成的 {group['common']} 题。实际尝试累计全部 {group['tasks']} 题。
穷举本轮候选可完成 {group['reference_solved']} 题。最优指其中总长最短、等长时折点最少。</p>"""


def family_rows(stats):
    rows = []
    for name, label in FAMILIES.items():
        group = stats["by_family"][name]
        counts = [group["reference_solved"]] + [group["scores"][k]["solved"] for k in ("fixed", "trained")]
        stage = "首轮" if name in ("fan", "turn") else "盲测"
        rows.append(f"<tr><th>{label} <small>{stage}</small></th>" + "".join(f"<td>{x}</td>" for x in counts) + "</tr>")
    return "".join(rows)


def replay(task, record, rank):
    # 冻结记录只保存代价。按原样重新搜索，图形必须来自同一个实际通过核查的答案。
    check(training.fingerprint(task) == record["geometry"], "几何摘要不符")
    rows = candidates(task)
    strategies = methods(rank)
    strategies["fixed24"] = strategies["fixed"]
    paths = {}
    for key, estimate in strategies.items():
        limit = training.BUDGET * (3 if key == "fixed24" else 1)
        answer, examined = solve(task, rows, estimate, limit)
        if answer:
            training.check_result(task, answer)
        measured = list(cost(answer)) if answer else None
        check(record["methods"][key] == dict(cost=measured, examined=examined), "绘图前复算不同 " + key)
        paths[key] = answer
    return paths


def board_svg(task, paths, label):
    x, y, u, v = task.frame
    # 图中保持真实线宽、板框比例及 Y 轴方向。失败时不补画任何连线。
    result = [f'<svg role="img" aria-label="{escape(label)}" viewBox="{x} {y} {u-x} {v-y}">',
              f'<rect width="{u-x}" height="{v-y}" fill="url(#dots)"/>',
              f'<g transform="translate(0 {v+y}) scale(1 -1)">']
    for obj, _ in task.fixed:
        if not obj.net:
            a, b, c, d = obj.box
            result.append(f'<rect x="{a}" y="{b}" width="{c-a}" height="{d-b}" fill="url(#hatch)" stroke="#ffc077" stroke-width="2"/>')
    for path in paths or ():
        pts = " ".join(f"{a},{b}" for a, b in path.points)
        result.append(f'<polyline class="{path.net}" stroke-width="{task.width}" points="{pts}"/>')
    for obj, _ in task.fixed:
        if obj.net:
            a, b = obj.a
            result.append(f'<circle class="{obj.net}" cx="{a}" cy="{b}" r="{obj.radius}" stroke-width="4"/>')
    return "".join(result) + "</g></svg>"


def scene(name, task, record, paths):
    family, index = name.split("-")
    default = EXAMPLES.get(name, ("", "", "fixed"))[2]
    panels = []
    for k in ("fixed", "fixed24", "shortest", "trained"):
        label, limit = METHODS[k]
        title = f"{label} · 上限 {limit} 次"
        method = record["methods"][k]
        metrics = method["cost"]
        text = f"{metrics[0]:.2f} mil · {metrics[1]} 折" if metrics else "未找到完整方案"
        svg = board_svg(task, paths[k], name+" "+title+" "+text)
        panels.append(f'<figure data-method="{k}"><h4>{title}</h4>{svg}'
                      f'<figcaption>{text}<span>试 {method["examined"]} 次</span></figcaption></figure>')
    ref = record["reference"]
    text = f'{FAMILIES[family]} · {index}'
    selection = record["methods"]["combined"]["selected"]
    chosen = METHODS[selection][0] if selection else "未采用"
    bound = f'{ref[0]:.2f} mil · {ref[1]} 折' if ref else "候选内无解"
    detail = EXAMPLES.get(name, ("", "两图使用相同的焊盘、禁行区和规则。对照各自实际尝试次数与路线。"))[1]
    return f"""<article class="sample" data-key="{name}" data-choice="{default}" data-view="{default}" hidden>
<div class="maps">{''.join(panels)}</div><div class="analysis"><small>{name}　/　{"首轮留出" if family in ("fan","turn") else "新增盲测"}</small>
<h3>{text}</h3><p>{detail}</p><dl><dt>候选最优</dt><dd>{bound}</dd>
<dt>三法择优</dt><dd>{chosen}</dd><dt>走线宽度</dt><dd>{task.width} mil</dd></dl></div></article>"""


def build():
    # 严格核对训练记录、逐题状态及两个旧样板。临时输出不写回输入目录。
    with TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()):
        root = Path(tmp)
        training.run(root, check_model=True)
        stats, data, model = [load(root / name) for name in ("summary.json", "tasks.json", "route_rank.json")]
    # 下文四个案例的中文解读对应已冻结的一批数据。换题、调参后必须重新核对说明。
    proof = sha256(json.dumps([stats, data, model], sort_keys=True).encode()).hexdigest()
    check(proof == "b30c05a8b72e1f23ed6a26889c218a0d8ca1b4edb9757bc7a2b608ec62b13d03",
          "原始任务或指标已变，请核对复盘中的中文说明")
    rank = scorer(model)
    panels, options = [], []
    counts = set()
    hero = None
    for source, groups in (("testing", training.TEST), ("blind", training.BLIND)):
        for family, seed, n in groups:
            options.append(f'<optgroup label="{FAMILIES[family]}">')
            for name, task in training.generated(family, seed, n):
                record = data[source][name]
                paths = replay(task, record, rank)
                panels.append(scene(name, task, record, paths))
                options.append(f'<option value="{name}">{FAMILIES[family]}　{name}</option>')
                if name == "split-13":
                    hero = board_svg(task, paths["trained"], "上下分流第 13 题的学习方案")
                if name in EXAMPLES:
                    counts.add(name)
            options.append("</optgroup>")
    check(counts == EXAMPLES.keys() and hero and len(panels) == 96, "缺少示例或测试记录")
    shortcuts = "".join(f'<button data-case="{k}">{v[0]}</button>' for k, v in EXAMPLES.items())
    weights = "".join(f'<tr><th>{label}</th><td>{weight:.6f}</td></tr>'
                      for label, weight in zip(WEIGHTS, model["weights"], strict=True))
    check(model["features"] == list(FEATURES), "模型特征顺序异常")
    replacements = dict(heldout=ranking(stats["heldout"]), first=ranking(stats["first"]),
                        families=family_rows(stats), options="".join(options), examples=shortcuts,
                        panels="".join(panels), hero=hero, weights=weights)
    html = Path(__file__).with_suffix(".html.in").read_text(encoding="utf8")
    for key, value in replacements.items():
        token = "@@" + key.upper() + "@@"
        check(html.count(token) == 1, "页面模板缺项 " + key)
        html = html.replace(token, value)
    js = html.split("<script>")[1].split("</script>")[0]
    digest = b64encode(sha256(js.encode()).digest()).decode()
    return html.replace("@@HASH@@", digest)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true", help="重算和比较随包页面，不覆盖")
    p.add_argument("--out", type=Path, default=TARGET, help="自定义输出时须使用新文件名")
    args = p.parse_args()
    target = args.out
    if args.check:
        check(target.read_text(encoding="utf8") == build(), "复盘页与重新计算的结果不同")
    else:
        check(not target.is_symlink() and not target.parent.is_symlink(), "不写入链接路径")
        text = build()
        with target.open("w" if target == TARGET else "x", encoding="utf8", newline="\n") as f:
            f.write(text)
    print("重训与 96 道留出和盲测题回放一致", target.name)


if __name__ == "__main__":
    try:
        main()
    except (OSError, Refusal, ValueError, KeyError, IndexError, TypeError) as exc:
        sys.exit(f"无法核对复盘页。{exc}")
