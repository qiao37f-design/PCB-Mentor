"""每次操作一个隔离工作进程。只接收一条请求，密钥不通过命令行、环境变量或文件传递。"""
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import json
import sys
from src.agent.workflow import LESSONS
from src.eda.client import Refusal, check, fresh_dir, now, save
from src.inspection import case05, suite
from . import cases, eda, models, paired
from .receipt import receipt


def verify(out, progress):
    def started(index, count, label):
        progress("第 %d / %d 组 · %s" % (index, count + 1, label))

    folder = fresh_dir(out / "checks")
    with redirect_stdout(StringIO()):
        summary = suite.collect(folder, progress=started)
    from src.reporting.dashboard import render
    render(folder, summary)
    started(summary["total"] + 1, summary["total"], "复核六层、八层参考地和补铜记录")
    stack = case05.run(fresh_dir(out / "stack"))
    count, total = summary["passed"], summary["total"]
    steps = [("通过 · " if x["passed"] else "失败 · ") + x["title"] for x in summary["tests"].values()]
    return cases.result("核心复核 %d / %d，多层对照 %d 项" % (count, total, stack["checks"]),
                        "只核对内置样板，与当前参数和个人工程无关。未启动编辑器或模型。",
                        [["核心检查", "%d / %d" % (count, total)], ["多层对照", str(stack["checks"])],
                         ["外部调用", "0 次"]], steps + ["六层、八层、开槽、修复四组实机数据的离线对照。"],
                        title="一键验收", scope="本机复算 · 保留失败项", agent=None,
                        verdict="ok" if summary["ok"] else "stop", details=True)


def execute(req, out, progress):
    check(isinstance(req, dict), "需要单条请求")
    op = req.get("op")
    data = req.get("data", {})
    check(isinstance(data, dict), "任务参数格式有误")
    if op == "case":
        progress("检查公开题和模型提案" if data.get("mode") not in models.LIVE_MODES
                 else "等待所选模型返回提案，只发送本次确认的公开题")
        result = cases.run(data, out)
        if result.get("agent"):
            result["lesson"] = LESSONS[result["agent"]["sample"]]
    elif op == "train-local":
        check(set(req) == {"op", "data"} and not data, "本机训练只使用固定自建几何，不能指定工程或模型文件")
        from src.learning.channel_training import desktop
        result = desktop(out, progress)
    elif op in ("wire-example", "wire-plan", "wire-apply"):
        from .wiring import run as wire
        result = wire(req, out, progress)
    elif op == "route-example":
        from .planning import try_routes
        result = try_routes(data, out, progress)
    elif op in ("revision", "revision-example"):
        from .revisions import run as review_versions
        result = review_versions(req, out, progress)
    elif op in ("pin-example", "path-example"):
        from .pathways import example
        key = "break" if op == "pin-example" else data.get("example")
        sample, name, _ = example(key)
        progress("复算" + name + "的引脚、焊盘及走线")
        result = eda.pin_report(sample["sch"], sample["board"], fresh_dir(out / "inspect"), sample=key)
    elif op == "pairs":
        progress("核对同一题面和两家模型的历史提案")
        result = paired.comparison()
    elif op == "verify":
        result = verify(out, progress)
    else:
        check(op in ("doctor", "inspect", "build", "edit"), "不支持的操作")
        result = eda.run(req, out, progress)
    result["time"] = now()
    save(out / "result.json", result)
    if op not in ("revision", "revision-example", "train-local"):
        receipt(out, result)
    return result


def emit(obj):
    # 验收套件会把普通命令行文字重定向，桌面进度只使用最初打开的专用管道。
    print(json.dumps(obj, ensure_ascii=True, allow_nan=False, separators=(",", ":")),
          file=sys.__stdout__, flush=True)


def main():
    out = None
    try:
        record = sys.stdin.buffer.read(32769)
        check(0 < len(record) <= 32768, "请求为空或过长")
        req = json.loads(record.decode("utf-8-sig"))
        if isinstance(req,dict) and req.get("op")=="revision":
            from src.inspection.project_pair import indexes
            check(req.get("approved") is True, "需要确认两个独立副本")
            indexes(req["project"],req["candidate"],Path(sys.argv[1]))
        if isinstance(req, dict) and req.get("op") in ("wire-plan", "wire-apply"):
            from .wiring import request
            request(req, Path(sys.argv[1]))
        out = fresh_dir(Path(sys.argv[1]))
        result = execute(req, out, lambda message: emit({"progress": message}))
        emit({"ok": True, "result": result})
    except Exception as exc:
        # 外部错误可能含有密钥、原始回执或用户路径，不直接串接到诊断。
        if isinstance(exc, Refusal):
            message = str(exc)[:260]
        elif isinstance(exc, FileNotFoundError):
            message = "未找到所选文件或随包资源。请完整解压，并检查设置中的路径。"
        elif isinstance(exc, PermissionError):
            message = "需要本机目录读写权限。请关闭正在使用该副本的程序。"
        else:
            message = "任务未完成，请查看本次记录。错误类型 " + type(exc).__name__
        error = dict(ok=False, error=message, kind=type(exc).__name__)
        if out:
            try:
                save(out / "error.json", error)
            except OSError:
                pass
        emit(error)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
