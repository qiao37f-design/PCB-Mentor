"""直接从解压目录验证自带的解释器、案例与模型记录。失败项使本次检查失败。"""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def run(folder, out, req):
    assets = folder / "resources"
    p = subprocess.run([str(assets / "runtime/python.exe"), "-I", "-B", "-u", "-X", "utf8", "-m",
                        "src.studio.worker", str(out)], cwd=assets / "engine", capture_output=True,
                       input=json.dumps(req, ensure_ascii=False).encode(), timeout=180)
    if not p.stdout:
        raise RuntimeError("未返回结果 " + str(p.returncode))
    reply = json.loads(p.stdout.splitlines()[-1])
    if not reply.get("ok") or p.returncode:
        raise RuntimeError(reply.get("error") or "工作进程退出异常")
    d = reply["result"]
    if not (out / "report.html").is_file():
        raise RuntimeError("未生成报告")
    print(d["heading"], flush=True)
    return d


def main(folder):
    if not (folder / "智绘PCB.exe").is_file() or (folder / "内部测试.exe").exists():
        raise ValueError("需要正式构建的目录")
    with TemporaryDirectory(prefix="智绘 PCB 复验 ") as tmp:
        root = Path(tmp)
        data = run(folder, root / "复核", {"op": "verify"})
        if data["verdict"] != "ok":
            tests = json.loads((root / "复核/checks/summary.json").read_text(encoding="utf8"))["tests"]
            raise ValueError([v["error"] for v in tests.values() if not v["passed"]])
        pins = run(folder, root / "试读", {"op": "pin-example"})
        if (not (root / "试读/inspect/pinmap.html").is_file() or pins["verdict"] != "warn" or
                [m[1] for m in pins["metrics"]] != ["8", "0 / 0", "2"]):
            raise ValueError("未识别端子同网但仍有断点的反例")
        for i, (key, width, only, expected, drc) in enumerate([
                ("part", "", "R1", "warn", [0,0]), ("part", "", "D1", "stop", [0,0]),
                ("part", ".255", "", "stop", [0,0]), ("move", "", "", "info", [0,0]),
                ("open", "", "", "stop", [0,2]), ("fault", "", "", "info", [2,0]),
                ("copper", "", "", "warn", [0,0])]):
            out = root / f"版本{i}"
            row = run(folder,out,dict(op="revision-example",data=dict(example=key,min_width=width,only_parts=only)))
            detail = json.loads((out/"revision.json").read_text(encoding="utf8"))
            if not (row["revision"] and detail["drc"] == drc and row["verdict"] == expected and
                    (not width or detail["narrow"] == [7,7]) and (not only or detail["plan"]["requested"] == [only])):
                raise ValueError("改版复核未满足条件 " + key)
        pair = run(folder, root / "同题", {"op": "pairs"})
        if pair.get("experiment", {}).get("external_calls") != 0 or pair["metrics"][-1][1] != "2 题":
            raise ValueError("同题复核的调用边界或早期拦截项有变")
        for index, (case, args, key, target) in enumerate([
                ("mcu", {"cap": 165, "mode": "pair-google"}, "reduction", 8.382),
                ("mcu", {"cap": 120}, "measured", False),
                ("mcu", {"cap": 165}, "reduction", 8.382), ("mcu", {"locked": True}, "verdict", "stop"),
                ("adc", {"variant": "unknown"}, "verdict", "info"),
                ("fault", {"variant": "rejected"}, "verdict", "stop"),
                ("led", {}, "ohms", 2000), ("stack", {"variant": "patch"}, "verdict", "ok")]):
            row = run(folder, root / str(index), {"op": "case", "data": dict(args, case=case)})
            if row.get(key) != target:
                raise ValueError("未满足复验条件 " + case)


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve())
