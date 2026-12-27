"""只有按指纹复核的公开题目可以发给云端。拒绝时不切换来源，不落盘密钥或未校验的响应。"""
from http.client import HTTPSConnection
from src.agent.gemini import google, packet, request
from src.agent.tasks import authorize
from . import paired
from src.eda.client import check, load
from src.eda.flow import HOME

GEMINI = "gemini-3.5-flash-lite"
DEEPSEEK = "deepseek-flash"


def instruction(sample):
    return packet(sample, GEMINI)["instruction"]


def deepseek(text, secret):
    payload = {"model": DEEPSEEK, "messages": [{"role": "user", "content": text}],
               "response_format": {"type": "json_object"}, "max_tokens": 2048,
               "stream": False}
    doc = request(HTTPSConnection("api.deepseek.com", timeout=90), "POST", "/chat/completions",
                  payload, {"Authorization": "Bearer " + secret})
    rows = doc.get("choices")
    check(doc.get("model") == DEEPSEEK and isinstance(rows, list) and len(rows) == 1
          and isinstance(rows[0], dict) and rows[0].get("finish_reason") == "stop"
          and isinstance(rows[0].get("message"), dict), "DeepSeek 返回的型号或内容不完整")
    return rows[0]["message"].get("content"), {"model_version": DEEPSEEK}


def recorded(sample, text):
    src = HOME / "reports/model"
    log = load(src / "run.json")
    rows = [r for r in log["runs"] if r["name"] == sample]
    raw = (src / "replies" / (sample + ".json")).read_text(encoding="utf8").strip()
    check(len(rows) == 1 and rows[0]["returncode"] == 0 and rows[0]["prompt"] == text
          and rows[0]["raw"] == raw, "内置提案与原题或回执不符")
    return raw, log["host"] + " · " + log["model"]


def propose(sample, args):
    source = args.get("mode", "recorded")
    text = instruction(sample)
    if source == "recorded":
        raw, name = recorded(sample, text)
        label = "历史提案复核 · " + name
    elif source in paired.MODES:
        raw, name = paired.selected(sample, source)
        label = "历史同题 · " + name
    elif source == "paste":
        raw, label = args.get("reply"), "手动粘贴 · 未验证来源"
    else:
        check(source in ("gemini", "deepseek") and args.get("consent") is True,
              "实时调用需本人确认本次发送的公开题目")
        secret = args.get("key")
        check(isinstance(secret, str) and 0 < len(secret) <= 512 and secret.isascii()
              and secret.isprintable() and not any(x.isspace() for x in secret),
              "请检查 API 密钥，不能包含空格或换行")
        if source == "gemini":
            raw, meta = google(packet(sample, GEMINI), secret)
        else:
            raw, meta = deepseek(text, secret)
        label = "实时调用 · " + meta["model_version"]
    return dict(sample=sample, source=source, label=label, proposal=authorize(sample, raw))
