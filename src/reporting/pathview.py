"""把几何与量测条件封装为可单独打开的本地网页，工程文本始终作为数据。"""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import json

from src.eda.client import save


def render(data):
    here = Path(__file__)
    base = here.with_suffix(".html").read_text(encoding="utf8")
    source = here.with_suffix(".js").read_text(encoding="utf8")
    raw = json.dumps(data,ensure_ascii=True,separators=(",",":"),allow_nan=False)
    # 先消除脚本结束符，再以 JSON 数据恢复，避免工程文本改变程序结构或原型。
    raw = raw.replace("<","\\u003c").replace(">","\\u003e").replace("&","\\u0026")
    code = '"use strict";\nconst snapshot=JSON.parse('+json.dumps(raw)+');\n'+source
    digest = b64encode(sha256(code.encode("utf8")).digest()).decode("ascii")
    return base.replace("__SIGNATURE__",digest).replace("__SCRIPT__",code)


def write(folder,data,initial):
    page = render(data)
    save(folder/"paths.json",data)
    save(folder/"measurement.json",dict(initial=initial,scope=data["scope"]))
    with (folder/"paths.html").open("x",encoding="utf8",newline="\n") as handle:
        handle.write(page)
