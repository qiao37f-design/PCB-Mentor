from datetime import datetime
import json
from pathlib import Path
from src.eda.client import Refusal, load, save, check
from src.eda.flow import HOME
from .tasks import QUESTIONS, SCHEMA, authorize, question


def evaluate(record: dict) -> dict:
    """纯内存逐条校验，捕获拒绝并记录原因以供离线复核。"""
    def unique(pairs):
        check(len(dict(pairs))==len(pairs),"Gemini 输出含重复字段")
        return dict(pairs)
    response=record.get("response")
    check(isinstance(response,dict) and response.get("project")=="PCB-Mentor" and
          response.get("model")=="gemini-3.5-flash-lite","桥接项目或模型不符")
    text=record.get("instruction")
    problems="\n\n".join(k+" "+question(k).removesuffix(SCHEMA).strip() for k in QUESTIONS)
    check(isinstance(text,str) and text.endswith(SCHEMA+"\n\n"+problems),"题目或规则已变化")
    raw=response.get("result")
    check(isinstance(raw,str) and 0<len(raw.encode())<=16384,"批量回答格式或大小异常")
    try:
        answers=json.loads(raw,object_pairs_hook=unique)
    except (ValueError,RecursionError):
        raise Refusal("批量回答不是单个 JSON 对象") from None
    check(isinstance(answers,dict) and answers.keys()==QUESTIONS.keys(),"题目集合不完整")
    res, errs = {}, {}
    for k in QUESTIONS:
        try:
            raw = json.dumps(answers[k],ensure_ascii=False,separators=(",",":"),allow_nan=False)
            res[k] = authorize(k, raw)
        except Refusal as e:
            errs[k] = str(e)
    return {"passed": res, "errors": errs}


def replay(out: Path) -> dict:
    """离线复核 Gemini 历史回答，核对 a/b 两份记录并落盘报告。"""
    rep_dir = HOME / "reports" / "gemini"
    a_rec = load(rep_dir / "a.json")
    b_rec = load(rep_dir / "b.json")

    # 两次离线评估，不调用模型及EDA
    res_a = evaluate(a_rec)
    res_b = evaluate(b_rec)

    # 保留第一批未通过的题号，不能把修订题面后的成功覆盖到第一批记录。
    check(set(res_a["errors"])=={"M03","M05"} and not res_b["errors"],"回放与历史判定不同")
    check(a_rec["instruction"]!=b_rec["instruction"],"两轮问题没有区分")
    summary = {
        "model": a_rec["response"]["model"],
        "a": len(res_a["passed"]),
        "b": len(res_b["passed"]),
        "total_per_round": len(QUESTIONS),
        "calls": 0,
        "executed": False,
    }

    # 独占写盘复核报告
    save(
        out / "gemini-replay.json",
        {
            "timestamp": datetime.now().isoformat(),
            "summary": summary,
            "a_audit": res_a,
            "b_audit": res_b,
        },
    )
    return summary
