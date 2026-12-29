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
        def initial(folder):
            base = folder / "inspect"
            if not (base/"paths.html").is_file():
                raise ValueError("走线图缺失")
            return json.loads((base/"measurement.json").read_text(encoding="utf8"))["initial"]
        gap = initial(root / "试读")
        if gap["kind"]!="missing" or gap["status"]!="stop" or gap["hint"]["distance"]!=2159000:
            raise ValueError("断线板定位错误")
        for key, value in [("fixed",15.961577), ("cap",8.636802), ("moved",3.048802),
                           ("clock",6.278677), ("four",20.90166), ("six",20.90166), ("stack",20.90166), ("led",3.47472)]:
            row = run(folder,root/key,dict(op="path-example",data=dict(example=key)))
            r = initial(root/key)
            if not row["paths"] or r["length_mm"]!=value or r["via_count"]!=int(key in ("four","six","stack")):
                raise ValueError("随包量测复算不一致 " + key)
        for i, (key, width, only, expected, drc) in enumerate([
                ("part", "", "R1", "warn", [0,0]), ("part", "", "D1", "stop", [0,0]),
                ("part", ".25400001", "", "stop", [0,0]), ("move", "", "", "info", [0,0]),
                ("open", "", "", "stop", [0,2]), ("fault", "", "", "info", [2,0]),
                ("copper", "", "", "warn", [0,0])]):
            out = root / f"版本{i}"
            row = run(folder,out,dict(op="revision-example",data=dict(example=key,min_width=width,only_parts=only)))
            detail = json.loads((out/"revision.json").read_text(encoding="utf8"))
            if not (row["revision"] and detail["drc"] == drc and row["verdict"] == expected and
                    (not width or detail["narrow"] == [7,7]) and (not only or detail["plan"]["requested"] == [only])):
                raise ValueError("改版复核未满足条件 " + key)
            for n, (side, label) in enumerate((("before","改前"),("after","改后"))):
                sub = out / (side + "-paths")
                view = json.loads((sub / "paths.json").read_text(encoding="utf8"))
                first = json.loads((sub / "measurement.json").read_text(encoding="utf8"))["initial"]
                if not (row["path_pages"][side] and (sub / "paths.html").is_file() and
                        view["title"].startswith(label + " · 教学样板") and view["drc"] == drc[n] and
                        (not width or first["limits"]["width"] == float(width) and first["over"] == ["width"]) and
                        (key not in ("fault","open") or first["net"] == "BUS_B" and
                         first["kind"] == ("missing" if drc[n] else "unique"))):
                    raise ValueError("版本量测方向或条件不符 " + key + side)
        # 只调用历史首答和本地规划器。离线预检不可标记为已完成实机重开。
        archived = run(folder, root / "首答", {"op": "case", "data": {"case":"mcu", "mode":"astra", "locked":True}})
        if archived["agent"]["source"] != "astra" or archived["verdict"] != "stop":
            raise ValueError("历史首答或锁定保护没有生效")
        catalog = json.loads((folder / "resources/web/catalog.json").read_text(encoding="utf8"))
        for mode, conflicts, bends in (("learned", [], 2), ("avoid", ["LED_A"], 6)):
            dest = root / mode
            sample = dict(text=catalog["tasks"]["M05"], routing=mode)
            trial = run(folder, dest, {"op":"route-example", "data":sample})
            info = json.loads((dest / "route-plan.json").read_text(encoding="utf8"))
            if (trial.get("routing") is not True or trial["verdict"] != "info" or info["verified"] is not False
                    or info["original"]["conflicts"] != conflicts or info["proposed"]["bends"] != bends
                    or not (dest / "route-plan.html").is_file()):
                raise ValueError("指示板路线预览不符 " + mode)
        for tag, assist, box, length in (("直补", False, False, 2.159), ("绕行", True, True, 2.55922)):
            dest = root / ("已有板" + tag)
            trial = run(folder, dest, dict(op="wire-example", data=dict(assist=assist, detour=box)))
            if (trial.get("wire") != "example" or trial["wire_verified"] is not False
                    or trial["wire_nets"] != ["BUS_B"] or trial["wire_mm"] != length
                    or trial["wire_ai"] is not assist or bool(trial["wire_ranked"]) != box
                    or not trial["routing"] or not trial["paths"] or not trial["pins"]
                    or trial["report_errors"] or (dest/"proposal.json").exists()):
                raise ValueError("自动补线样板未通过 " + tag)
        difficult = run(folder,root/"交错障碍",dict(op="wire-example",data=dict(assist=True,challenge="double")))
        if (not difficult.get("wire_channel_used") or difficult["wire_mm"] != 3.682816
                or difficult["wire_ranked"] <= 0 or difficult["wire_trim_mm"] <= 0):
            raise ValueError("新通道排序或折点整理没有按预演生效")
        training = run(folder,root/"本机训练",dict(op="train-local",data={}))
        if (not training.get("training") or training["train_count"] != 480 or training["first_hits"] != 110
                or (root/"本机训练/candidate.json").read_bytes() !=
                    (folder/"resources/engine/src/learning/hint_rank.json").read_bytes().replace(b"\r\n",b"\n")):
            raise ValueError("打包后本机训练复算不一致")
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
