"""可离线核查的通道首选对照。只接受随本次教学训练产生的结构化读数。"""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path

from src.eda.client import check


def render(path, model, items):
    body=Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    dataset=dict(train=model["train"]["tasks"],pairs=model["pairs"],weights=model["weights"],
                 shortest=model["validation"]["shortest_first"],first=model["validation"]["ranked_first"],
                 eight=model["validation"]["ranked_eight"],items=items)
    # 不把网名、坐标或拒绝原因拼成可执行脚本或 HTML 标签。
    data=json.dumps(dataset,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    check(body.count("@@DATA@@")==1 and body.count("@@SHA@@")==1 and body.count("<script>")==1,
          "训练报告模板不完整")
    js=body.split("<script>",1)[1].split("</script>",1)[0]
    signed=b64encode(sha256(js.encode("utf8")).digest()).decode("ascii")
    body=body.replace("@@SHA@@",signed).replace("@@DATA@@",data.replace("<","\\u003c"))
    with path.open("x",encoding="utf8",newline="\n") as output:
        output.write(body)
