"""将核过摘要的本机截图和中文使用说明组成可脱机检索、打印的单文件手册。"""
from base64 import b64encode
from hashlib import sha256
from html import escape
from pathlib import Path
import argparse
import json
import re

ROOT = Path(__file__).resolve().parents[1]
TEXT = ROOT / "docs/guide"
IMAGES = ROOT / "reports/guided"
REVISION = ROOT / "reports/revision"
PATHS = ROOT / "reports/paths"
LAB = ROOT / "reports/lab"
WIRES = ROOT / "reports/wires"
VERSION = "v1.1.0-preview.6"


def mark(text):
    text = escape(text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return re.sub("~([^~]+)~", r"<code>\1</code>", text)


def picture(key, caption, known):
    if key not in known or not re.fullmatch("[A-Za-z0-9-]+", key):
        raise ValueError("未登记的教学图")
    source = PATHS if key.startswith("paths-") else REVISION if key.startswith("revision-") else IMAGES
    if key.startswith("wire-"):
        source = WIRES
    image = LAB / (key[4:] + ".png") if key.startswith("lab-") else source / "figures" / (key + ".png")
    raw = image.read_bytes()
    if sha256(raw).hexdigest() != known[key]["sha256"]:
        raise ValueError("画面核对失败 " + key)
    url = "data:image/png;base64," + b64encode(raw).decode("ascii")
    return (f'<figure><button class="shot" aria-label="放大查看　{escape(caption)}">'
            f'<img src="{url}" alt="{escape(caption)}"></button><figcaption>{mark(caption)}</figcaption></figure>')


def table(widths, rows):
    if sum(widths) != 100 or not all(len(row) == len(widths) for row in rows):
        raise ValueError("请核对表格列数及百分比")
    cols = "".join(f'<col style="width:{int(w)}%">' for w in widths)
    header = "".join(f'<th scope="col">{mark(c)}</th>' for c in rows[0])
    lines = ["<tr>" + "".join(f"<td>{mark(c)}</td>" for c in row) + "</tr>" for row in rows[1:]]
    return (f'<table><colgroup>{cols}</colgroup><thead><tr>{header}</tr></thead>'
            '<tbody>' + "".join(lines) + "</tbody></table>")


def block(item, known):
    kind, *args = item
    if kind == "photo":
        return picture(*args, known=known)
    if kind == "table":
        return table(*args)
    if kind == "steps":
        return '<ol>' + "".join(f'<li>{mark(s)}</li>' for s in args) + '</ol>'
    if kind == "refs":
        return '<p class="refs">' + "　".join(
            f'<a href="{escape(url)}" rel="noreferrer noopener">{escape(title)}</a>'
            for title, url in args if url.startswith("https://oshwhub.com/")) + '</p>'
    if kind == "jump":
        return '<p class="jump">' + "　".join(
            f'<a href="#p{int(i)}">{int(i):02}　{escape(title)}</a>' for i, title in args) + '</p>'
    if kind == "key":
        return '<div class="readout">' + "".join(
            f'<div><strong>{escape(number)}</strong><span>{escape(desc)}</span></div>'
            for number, desc in args) + '</div>'
    if kind in {"h2", "p", "aside", "pre"}:
        return f'<{kind}>{mark(args[0])}</{kind}>'
    raise ValueError("未知手册元素 " + kind)


def build(appendix=None):
    pages = json.loads((TEXT / "pages.json").read_text(encoding="utf8"))
    header = "图文使用手册"
    if appendix:
        pages += json.loads(appendix.read_text(encoding="utf8"))
        header = "总功能和使用报告"
    known = json.loads((IMAGES / "window.json").read_text(encoding="utf8"))["figures"]
    known.update(json.loads((REVISION / "window.json").read_text(encoding="utf8"))["figures"])
    known.update(json.loads((PATHS / "window.json").read_text(encoding="utf8"))["figures"])
    known.update(json.loads((WIRES / "window.json").read_text(encoding="utf8"))["figures"])
    lab = json.loads((LAB / "browser.json").read_text(encoding="utf8"))["screenshots"]
    known.update({"lab-"+key: {"sha256": value} for key, value in lab.items()})
    css = (TEXT / "guide.css").read_text(encoding="utf8")
    script = (TEXT / "guide.js").read_text(encoding="utf8")
    approval = b64encode(sha256(script.encode("utf8")).digest()).decode("ascii")
    links, sheets = [], []
    wordmark = (ROOT / "desktop/web/index.html").read_text(encoding="utf8")
    mark_svg = wordmark[wordmark.index('<svg class="mark"'):wordmark.index('</svg>')+6]
    for i, (short, category, title, intro, blocks) in enumerate(pages, start=1):
        contents = "\n".join(block(b, known) for b in blocks)
        links.append(f'<a href="#p{i}"><span>{i:02}</span>{escape(short)}</a>')
        if i == 1:
            title = "智绘 PCB　" + header
        sheets.append(f"""<article id="p{i}" class="sheet">
<header><b>{mark_svg}智绘 PCB</b><span>{escape(category)}</span></header>
<h1>{escape(title)}</h1>
<p class="lead">{mark(intro)}</p>
<section>{contents}</section>
<footer><span>PCB-MENTOR　{VERSION}　　2026 年 12 月 30 日</span>
<span>{header}　 <b>{i:02}</b> / {len(pages):02}</span></footer>
</article>""")
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';img-src data:;style-src 'unsafe-inline';script-src 'sha256-{approval}';base-uri 'none';form-action 'none'">
<title>智绘 PCB　{header}</title><style>{css}</style></head><body>
<nav aria-label="目录"><div class="brand">{mark_svg}<div>智绘 PCB<small>{header}</small></div></div>
<button id="menu" aria-expanded="false" aria-controls="toc">目录</button>
<div id="toc">{"".join(links)}</div>
<button id="print">打印或保存为 PDF</button></nav>
<main>{"".join(sheets)}</main>
<dialog id="zoom" aria-label="查看原图"><button id="exit">关闭大图　Esc</button><img alt=""></dialog>
<script>{script}</script></body></html>
"""


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("target", type=Path)
    p.add_argument("--appendix", type=Path)
    options = p.parse_args()
    doc = build(options.appendix)
    options.target.parent.mkdir(exist_ok=True, parents=True)
    with options.target.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(doc)
    print(options.target.name, doc.count('<article id='), "页")
