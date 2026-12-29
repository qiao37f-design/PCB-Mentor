"""将断线、已重开教学板和训练复盘合成独立的离线体验页。"""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
import re
from string import Template
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "双击体验.html"

# 摘要取自公开提交 c4ac2b3 同一次 fault 复算。更新报告时先复核三页，再更新登记。
PAGES = (
    ("diff", "改版图", "搜索 BUS_B，找出补回的线段。", "report.html",
     "94f177fe199eff6b93484e2e0dd62c7dccabb8a537939b012bee026295227706"),
    ("before", "量测改前", "看 J1.2 到 R3.2 的断点。无完整路径时，长度未知。", "before-paths/paths.html",
     "d4e005bd49ece1f87592fac25c03d4c42fb7a40aee76d0a6f5b92c8c8077f31f"),
    ("after", "量测改后", "长度上限先填 16，再改为 15 mm。两者都是练习值。", "after-paths/paths.html",
     "3b59d4b31118131c30625bcd254ff041dc79013d871a9db8977f7de979265eb1"),
)


# 其它两页各有独立的复算入口，这里只嵌入核对过的静态成品。
EXTRA = (
    ("detour", "绕行实测", "reopened/route-plan.html",
     "faab3dffd623805759f0e1a0b088d4d1b912346d134e5a5203509e435ccceed5"),
    ("learning", "训练复盘", "训练复盘.html",
     "abd687863ce3e3a2d20e70258e1e024b392001b41faf1615829a92cd3e2047e6"),
)
BOARD = "e984dc93562a676b9ce2bfe4bdd17d63b161703d7b7670470ccc679800917330"
TRAINED = "8ae624688d6acc61c3e23c85d6da4dc7b899ecc1bc38c41face93cc0b0223474"
WIRES = (
    ("boxes", "双障碍", "09c8fbe7b901b760bdd6c92f79b781ca2e8510fd0991f06571ca9c648857728b"),
    ("channel", "学习绕行", "782941e4503e3f8b8dcc392b115088760055fbf6b536ff5764a3e4c474a49cc9"),
    ("single", "单障碍", "4e45ab040428babe6b87b6df2c0f2f918b52b595ecdf0033c00d645e450743eb"),
    ("multi", "三网整板", "211bc8800ee50c608aea25f6cc7dbf9bfc68cfec4b6719c67f9300ab2415f7be"),
    ("triple", "三网绕行", "cdf5ffd9c57d8c1070ff6cd6faca9dee1aa7d5ab4b801f75af7c44dd1ebd8111"),
)


def approved(relative, expected):
    path = ROOT / "reports/route_learning" / relative
    if path.is_symlink() or path.resolve() != path:
        raise ValueError("体验页只读取登记的普通文件")
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError(f"{relative} 与实际登记记录不一致，请先复核来源")
    return data


def signature(page):
    # srcdoc 继承外层策略，外层也要逐个允许原报告的内联脚本。
    script, = re.findall(r"<script>(.*?)</script>", page, re.S)
    digest = b64encode(sha256(script.encode("utf8")).digest()).decode("ascii")
    return "'sha256-" + digest + "'"


def render(folder):
    template = Path(__file__).with_suffix(".html.in").read_text(encoding="utf8")
    signatures = [signature(template)]
    tabs, panels = [], []
    for i, (key, title, hint, relative, expected) in enumerate(PAGES):
        raw = (folder / relative).read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"{relative} 与登记的教学页不一致，请先复核来源")
        page = raw.decode("utf8")
        signatures.append(signature(page))
        selected, index, hidden = ("false", -1, " hidden") if i else ("true", 0, "")
        tabs.append(
            f'<button id="tab-{key}" role="tab" aria-selected="{selected}" '
            f'aria-controls="panel-{key}" tabindex="{index}" data-hint="{escape(hint)}">'
            f'<span aria-hidden="true">0{i + 1}</span>{title}</button>'
        )
        # 不授予同源、弹窗或顶层跳转。保留页内计算、保存读数与打印所需的能力。
        panels.append(
            f'<section id="panel-{key}" role="tabpanel" aria-labelledby="tab-{key}"{hidden}>'
            f'<iframe id="view-{key}" title="断线补回 · {title}" '
            f'sandbox="allow-scripts allow-downloads allow-modals" '
            f'srcdoc="{escape(page, quote=True)}"></iframe></section>'
        )
    for key, title, relative, expected in EXTRA:
        page = approved(relative, expected).decode("utf8")
        permissions = ""
        if key == "learning":
            signatures.append(signature(page))
            permissions = "allow-scripts allow-modals"
        panels.append(
            f'<section id="panel-{key}" aria-label="{title}" hidden>'
            f'<iframe id="view-{key}" title="{title}" sandbox="{permissions}" '
            f'srcdoc="{escape(page, quote=True)}"></iframe></section>'
        )
    from scripts.wire_pages import build as draw_wires
    with TemporaryDirectory(prefix="独立工程走线复核 ") as tmp:
        cases = draw_wires(Path(tmp))
    for key, title, digest in WIRES:
        raw = cases[key]
        if sha256(raw).hexdigest() != digest:
            raise ValueError("实机补线报告与登记结果不符 " + title)
        panels.append(
            f'<section id="panel-{key}" aria-label="{title}" hidden>'
            f'<iframe id="view-{key}" title="{title}" sandbox="" '
            f'srcdoc="{escape(raw.decode("utf8"), quote=True)}"></iframe></section>'
        )
    # 复算参数与逐题几何后再嵌入，不读取用户自己的训练记录。
    from src.learning.channel_training import train, save_candidate
    with TemporaryDirectory(prefix="通道训练复算 ") as tmp:
        save_candidate(Path(tmp), *train())
        raw = (Path(tmp)/"report.html").read_bytes()
    if sha256(raw).hexdigest() != TRAINED:
        raise ValueError("通道复盘报告与独立训练结果不符")
    page = raw.decode("utf8")
    signatures.append(signature(page))
    panels.append(
        '<section id="panel-channels" aria-label="通道验证" hidden>'
        '<iframe id="view-channels" title="通道验证" sandbox="allow-scripts" '
        f'srcdoc="{escape(page, quote=True)}"></iframe></section>'
    )
    return Template(template).substitute(
        image=b64encode(approved("reopened/board.png", BOARD)).decode("ascii"),
        signatures=" ".join(signatures), tabs="\n".join(tabs),
        hint=escape(PAGES[0][2]), panels="\n".join(panels),
    ).encode("utf8")


def generate():
    # 每次从当前源码独立计算。只接收经过登记的匿名样板，保持所有工程只读。
    with TemporaryDirectory(prefix="PCB 教学样板 ") as temp:
        folder = Path(temp).resolve() / "断线补回"
        subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "mentor.py", "--out", str(folder),
             "revision", "--example", "fault"],
            cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, check=True,
        )
        return render(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    parser.add_argument("--check", action="store_true", help="重新生成并逐字节比对，不修改现有文件")
    args = parser.parse_args()
    if OUTPUT.is_symlink() or (OUTPUT.exists() and not OUTPUT.is_file()):
        parser.error("目标必须是普通文件")
    if args.check and not OUTPUT.is_file():
        parser.error(f"没有可核对的 {OUTPUT.name}")
    if not args.check and OUTPUT.exists():
        parser.error(f"{OUTPUT.name} 已存在。可用 --check 比对，生成前请先另存原文件。")
    try:
        data = generate()
        if args.check:
            if OUTPUT.read_bytes() != data:
                parser.error("体验页与当前复算内容不同，原文件保持不变")
        else:
            with OUTPUT.open("xb") as stream:
                stream.write(data)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
    print("复核一致" if args.check else "生成成功", OUTPUT.name, len(data), sha256(data).hexdigest())


if __name__ == "__main__":
    main()
