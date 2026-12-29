"""只有按指纹复核的公开题目可以发给云端。拒绝时不切换来源，不落盘密钥或未校验的响应。"""
from http.client import HTTPSConnection
from src.agent.gemini import google, packet, request
from src.agent.tasks import authorize
from . import paired
from src.eda.client import check, load
from src.eda.flow import HOME

GEMINI = "gemini-3.5-flash-lite"
DEEPSEEK = "deepseek-flash"
OPENAI = "gpt-6.3-astra"

# 路由只取自程序。密钥、题目与目的地址均不允许模型或工程指定。
CHAT = {
    "deepseek": (DEEPSEEK, "api.deepseek.com", "/chat/completions", {}),
    "qwen": ("qwen-plus", "dashscope.aliyuncs.com", "/compatible-mode/v1/chat/completions",
             {"enable_thinking": False}),
    "glm": ("glm-4.7", "open.bigmodel.cn", "/api/paas/v4/chat/completions",
            {"thinking": {"type": "disabled"}}),
}
LIVE_MODES = ("gemini", "openai", *CHAT)


def instruction(sample):
    return packet(sample, GEMINI)["instruction"]


def _post(host, path, payload, secret):
    # 直接用 HTTPSConnection，不走代理、重定向或 SDK 的自动重试。
    return request(HTTPSConnection(host, timeout=90), "POST", path,
                   payload, {"Authorization": "Bearer " + secret})


def _chat(source, text, secret):
    model, host, path, options = CHAT[source]
    payload = {"model": model, "messages": [{"role": "user", "content": text}],
               "response_format": {"type": "json_object"}, "max_tokens": 2048,
               "stream": False, **options}
    doc = _post(host, path, payload, secret)
    rows = doc.get("choices")
    check(doc.get("model") == model and doc.get("error") is None
          and isinstance(rows, list) and len(rows) == 1
          and isinstance(rows[0], dict) and rows[0].get("finish_reason") == "stop"
          and isinstance(rows[0].get("message"), dict), "模型型号不符或未取得完整的单一回答")
    message = rows[0]["message"]
    check(message.get("role", "assistant") == "assistant" and not message.get("tool_calls")
          and not message.get("function_call") and not message.get("refusal"),
          "模型未给出可核对的提案")
    return message.get("content"), {"model_version": model}


def deepseek(text, secret):
    return _chat("deepseek", text, secret)


def _openai(text, secret):
    # 只规定公共字段类型。正确对象、网络和操作范围留给本机 authorize 判断。
    names = {"type": "array", "items": {"type": "string"}}
    fields = {"action": {"type": "string"}, "target": {"type": "string"},
              "limit_mil": {"type": "integer"}, "nets": names, "keep": names}
    schema = {"type": "object", "properties": fields, "required": list(fields),
              "additionalProperties": False}
    payload = {
        "model": OPENAI, "input": text, "store": False, "stream": False,
        "tools": [], "tool_choice": "none", "max_output_tokens": 2048,
        "reasoning": {"effort": "low"},
        "text": {"format": {"type": "json_schema", "name": "proposal",
                            "strict": True, "schema": schema}},
    }
    doc = _post("api.openai.com", "/v1/responses", payload, secret)
    output = doc.get("output")
    check(doc.get("model") == OPENAI and doc.get("status") == "completed"
          and doc.get("error") is None and doc.get("incomplete_details") is None
          and isinstance(output, list) and all(isinstance(item, dict) for item in output),
          "OpenAI 型号不符或未完整回答")
    # Responses 可能在最终消息前包含 reasoning。绝不解析、保存或回送这些内容。
    messages = [item for item in output if item.get("type") != "reasoning"]
    check(len(messages) == 1 and messages[0].get("type") == "message"
          and messages[0].get("role") == "assistant" and messages[0].get("status") == "completed",
          "OpenAI 未返回单一完整的助手消息")
    parts = messages[0].get("content")
    check(isinstance(parts, list) and len(parts) == 1 and isinstance(parts[0], dict)
          and parts[0].get("type") == "output_text", "OpenAI 未给出可核对的提案")
    return parts[0].get("text"), {"model_version": OPENAI}


def recorded(sample, text):
    src = HOME / "reports/model"
    log = load(src / "run.json")
    rows = [r for r in log["runs"] if r["name"] == sample]
    raw = (src / "replies" / (sample + ".json")).read_text(encoding="utf8").strip()
    check(len(rows) == 1 and rows[0]["returncode"] == 0 and rows[0]["prompt"] == text
          and rows[0]["raw"] == raw, "内置提案与原题或回执不符")
    return raw, log["host"] + " · " + log["model"]


def _selected_reply(sample, text, source, args):
    if source == "recorded":
        raw, name = recorded(sample, text)
        label = "历史提案复核 · " + name
    elif source in paired.MODES:
        raw, name = paired.selected(sample, source)
        label = "历史同题 · " + name
    elif source == "paste":
        raw, label = args.get("reply"), "手动粘贴 · 未验证来源"
    else:
        check(source in LIVE_MODES and args.get("consent") is True,
              "实时调用需本人确认本次发送的公开题目")
        secret = args.get("key")
        check(isinstance(secret, str) and 0 < len(secret) <= 512 and secret.isascii()
              and secret.isprintable() and not any(x.isspace() for x in secret),
              "请检查 API 密钥，不能包含空格或换行")
        if source == "gemini":
            raw, meta = google(packet(sample, GEMINI), secret)
        elif source == "openai":
            raw, meta = _openai(text, secret)
        elif source == "deepseek":
            raw, meta = deepseek(text, secret)
        else:
            raw, meta = _chat(source, text, secret)
        label = "实时调用 · " + meta["model_version"]
    return authorize(sample, raw), label


def propose(sample, args):
    check(sample in ("M01", "M02", "M03", "M04", "M05"), "只允许复核五道公开案例题")
    source = args.get("mode", "astra")
    text = instruction(sample)
    assistant = None
    if source == "openai":
        proposal, label = _selected_reply(sample, text, source, args)
        primary = source
    else:
        # 辅助调用可能收费。先核实主提案的存档和权限，失败时不能让助手代答。
        from .astra import selected
        raw, name = selected(sample)
        proposal = authorize(sample, raw)
        primary = "astra"
        label = name + " · 历史未联网"
        if source != primary:
            review, origin = _selected_reply(sample, text, source, args)
            check(review == proposal, "辅助答卷与 Astra 主提案不同，停止分析")
            assistant = source
            label += "｜辅助复核一致 · " + origin
    # source 继续表示用户在界面中的选择，便于旧报告按来源检索。
    return dict(sample=sample, source=source, primary=primary, assistant=assistant,
                label="主提案 · " + label, proposal=proposal)
