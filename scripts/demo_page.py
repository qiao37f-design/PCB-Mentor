"""从固定断线教学记录生成根目录的离线体验页。只需 Python 标准库。"""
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
    return Template(template).substitute(
        signatures=" ".join(signatures), tabs="\n".join(tabs),
        hint=escape(PAGES[0][2]), panels="\n".join(panels),
    ).encode("utf8")


def generate():
    # 每次从当前源码独立计算。禁止从已有运行目录、外部网页或工程中导入内容。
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
