"""复核登记的公开首答。使用历史答卷时只读取所选来源，不联网。"""
from hashlib import sha256
import json

from src.agent.gemini import packet
from src.agent.tasks import QUESTIONS, SCHEMA
from src.eda.client import check
from src.eda.flow import HOME
from .paired import answers, record, unique

DATA = HOME / "reports/astra"
COMMIT = "386532530ca782bebbfe832e12928cb38b9a7a7d"
HASH = {
    "instruction.txt": "f49edf338fdd6111c56b34e1a0cf2a46644c0aa3b8a9fb216adf7110de7c4c17",
    "openai.txt": "4009cdd51391fbdf75e1e04049f03a0994cce407945291235317c32965667f3a",
    "gemini.json": "3ea0caced20bacafe77b85e61bc907799141d05cf19b4978c6cd0bb402517b75",
    "collection.json": "374451c43c218e90132adc22c459d875bc40939ff524b6f3766e99107c3bd1b4",
}


def read_record(folder, name):
    raw = (folder / name).read_bytes()
    check(sha256(raw).hexdigest() == HASH[name], "登记摘要不符 " + name)
    return raw.decode("utf8")


def openai_record(folder):
    meta = json.loads(read_record(folder, "collection.json"), object_pairs_hook=unique)
    check(meta["commit"] == COMMIT and meta["openai"]["model"] == "gpt-6.3-astra",
          "采集提交或型号不一致")
    prompt = read_record(folder, "instruction.txt")
    check(prompt == record("model/paired.json")["instruction"], "原始题面不符")
    # 批量首答的边界是当时的六道公开题，不能借用其他任务的新题面。
    body = "\n\n".join(k + " " + packet(k, "gemini-3.5-flash-lite")["instruction"].removesuffix(SCHEMA).strip()
                       for k in QUESTIONS)
    check(prompt.endswith(SCHEMA + "\n\n" + body), "题面与当前公开读数不一致")
    openai = dict(model=meta["openai"]["model"], host=meta["openai"]["host"],
                  at=meta["openai"]["received"], result=read_record(folder, "openai.txt"))
    return meta, prompt, openai


def selected(sample):
    check(sample in QUESTIONS and sample != "M06", "此题只可澄清，不能开始工程操作")
    _, _, response = openai_record(DATA)
    return answers(response)[sample], response["model"]
