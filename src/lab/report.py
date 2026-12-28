"""发布只含参数的独立离线练习，并保留另一份算法复算的明细。"""
from base64 import b64encode
import csv
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from uuid import uuid4

from src.eda.client import Refusal, save
from .model import DEFAULT, FIELDS, evaluate, read, validate

WEB = Path(__file__).parent / "web"
ROOT = WEB.parents[2]


def _js(value):
    raw = json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def render(inputs):
    """只内嵌已验证的参数，浏览器在本机独立计算，无需网络或本地服务。"""
    data = validate(inputs)
    template = (WEB / "index.html").read_text(encoding="utf-8")
    style = (WEB / "view.css").read_text(encoding="utf-8")
    logo = (ROOT / "desktop/web/index.html").read_text(encoding="utf-8")
    mark = re.search(r'<svg class="mark"[^>]*>.*?</svg>', logo, re.S)
    if not mark:
        raise Refusal("缺少本机程序图标，请检查源码是否完整")
    code = "\n".join(['"use strict";', "const initial=" + _js(data) + ",schema=" + _js(FIELDS) + ";",
                      (WEB / "solve.js").read_text(encoding="utf-8"),
                      (WEB / "app.js").read_text(encoding="utf-8")])
    signature = b64encode(sha256(code.encode("utf-8")).digest()).decode("ascii")
    for name, value in (("MARK", mark.group()), ("STYLE", style), ("SIGNATURE", signature), ("CODE", code)):
        token = f"__{name}__"
        if template.count(token) != 1:
            raise Refusal("离线模板不完整")
        template = template.replace(token, value)
    return template


def _csv(file, columns, rows):
    with file.open("x", newline="", encoding="utf-8-sig") as target:
        writer = csv.writer(target)
        writer.writerow(columns)
        writer.writerows(rows)


def _new_folder(out):
    if out is None:
        label = datetime.now().strftime("%Y%m%d-%H%M%S")
        out = ROOT / "runs" / f"lab-{label}-{uuid4().hex[:6]}"
    folder = Path(out).absolute()
    # 先查所有上级再建新目录。既有文件、链接或工程中的报告不能被覆盖。
    for item in (folder, *folder.parents):
        if item.is_symlink() or getattr(item, "is_junction", lambda: False)():
            raise Refusal("请选没有符号链接或目录联接的新目录")
        if item.is_dir() and any(item.glob("*.eprj3")):
            raise Refusal("请在 EDA 工程以外新建练习目录")
    try:
        folder.mkdir(parents=True, exist_ok=False)
    except FileExistsError as exc:
        raise Refusal("输出目录已经存在，请更换新目录。原文件保持不变") from exc
    return folder.resolve(strict=True)


def build(input_path=None, out=None):
    result = evaluate(read(DEFAULT if input_path is None else input_path))
    page = render(result["inputs"])
    folder = _new_folder(out)
    save(folder / "pcb-lab.json", result["inputs"])
    save(folder / "results.json", result)
    arrivals = result["line"]["arrivals"]
    _csv(folder / "line.csv", ["时刻 (ns)", "端口", "入射增量 (V)", "源端 (V)", "负载 (V)"],
         ((row["ns"], "负载" if row["end"] == "load" else "源端", row["incident_v"],
           row["near_v"], row["far_v"]) for row in arrivals))
    _csv(folder / "rf.csv", result["rf"]["units"], result["rf"]["samples"])
    _csv(folder / "supply.csv", result["supply"]["units"], result["supply"]["samples"])
    for name, content in (("使用说明.txt", HELP), ("index.html", page)):
        with (folder / name).open("x", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
    return folder


HELP = """智绘 PCB · 信号与电源实验室
双击 index.html，选择传输线、射频反射或电源去耦。先点预设，再改一个数值，拖动曲线读数。
传输线与射频共用特性阻抗和负载。0 Ω 表示理想短路，开路请勾选。所有范围只为教学演算设置。
恢复初始值只重置当前页的字段。「保存参数」保存三页的参数。浏览器内的改动不会改写旁边的文件。
「打印本页」保留当前参数、图表和读数。更多公式与假设见页内「模型说明」。

同目录文件是生成时的独立复算结果。pcb-lab.json 为输入，results.json 为结果与模型边界。
line.csv 记录 13 个时刻（第 0 行为源端首发），rf.csv 为相距 1/400 波长的 401 个电压幅度比。
supply.csv 列出供电与第一支路并联、再加入第二支路后的阻抗幅值。频率间隔不均匀。
在开发版源码根目录执行以下命令，参数文件路径按实际修改，省略 --out 会自动新建目录。
py -3 -X utf8 -m src.lab --input pcb-lab.json

所有条件均为教学假设。未读取工程，未做电磁场仿真或实物验证，不可据此进行工程放行。
"""
