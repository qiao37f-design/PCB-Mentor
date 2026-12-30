"""用机器已有 rustc 编译本仓库的离线搜索内核，先验正反例，再给出本轮实测。"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.eda.client import Refusal, check, plain, save
from src.routing.practice_grid import prepare, verify
from tests.test_practice_route import simple, radial, ledger


def _run(args, here, data=None):
    env = dict(os.environ, RUSTUP_NO_UPDATE_CHECK="1", RUSTUP_AUTO_INSTALL="0")
    return subprocess.run(args, input=data, cwd=here, capture_output=True, check=True,
                          timeout=120, env=env).stdout


def _compile(folder):
    tool = shutil.which("rustc")
    check(tool, "未找到 Rust 编译器，保留普通 Python 规划器入口")
    compiler = Path(tool).resolve()
    check(not compiler.is_relative_to(ROOT.resolve()), "不使用项目里的同名编译器")
    code = plain(ROOT/"src/routing/practice_grid.rs")
    check(code.parent == ROOT/"src/routing", "求解器来源未知")
    target = folder/("practice-grid.exe" if os.name == "nt" else "practice-grid")
    check(not target.exists(), "目标程序已存在")
    compiler_version = _run([str(compiler), "--version"], folder).decode("utf8").strip()
    source_hash = sha256(code.read_bytes()).hexdigest()
    _run([str(compiler), "-O", "-Dwarnings", "--edition=2021", str(code), "-o", str(target)], folder)
    check(source_hash == sha256(code.read_bytes()).hexdigest(), "编译输入改变")
    return target, dict(compiler=compiler_version, source=source_hash,
                        executable=sha256(plain(target).read_bytes()).hexdigest())


def examples(count):
    board = simple(count)
    wall = [dict(box=[720,0,800,2000],layers=[1])]
    yield "direct", board, {}, 1
    yield "via", board, dict(obstacles=wall), 1
    yield "blocked", board, dict(obstacles=[dict(box=wall[0]["box"],
                                                   layers=[r["id"] for r in board["layers"]])]), 0
    dense = radial(count)
    yield "dense", dense, dict(paths={n:{"width_mil":6} for n in dense["nets"]}), 64


def run(folder):
    engine, meta = _compile(folder)
    scores = []
    for depth in (4, 6, 8):
        for tag, board, options, expected in examples(depth):
            nets = ledger(board)
            request = prepare(board, nets, **options)
            check(sha256(plain(engine).read_bytes()).hexdigest() == meta["executable"], "求解内核有变化")
            start = time.perf_counter()
            raw = _run([str(engine)], folder, request.data)
            elapsed = time.perf_counter()-start
            result = verify(board, nets, request, raw)
            check(result["connected"] == expected and result["total"] == len(nets),
                  f"{depth} 层 {tag} 归网不符")
            check(result["complete"] == (expected == len(nets)), "完整性判断错误")
            if tag == "via":
                check(result["vias"] >= 2, "没有跨越指定的单层障碍")
            if tag == "blocked":
                check(result["failed"] and not result["by_net"], "封死时不允许留下孤立铜")
            name = f"layers-{depth}-{tag}"
            save(folder/(name+".json"), result)
            row = dict(example=name, connected=result["connected"], total=result["total"],
                       vias=result["vias"], elapsed_s=round(elapsed,6), reply=sha256(raw).hexdigest())
            scores.append(row)
            print(name, str(row["connected"])+"/"+str(row["total"]), "孔", row["vias"])
    data = dict(heading="仅合成几何", built=meta, checks=scores,
                note="三道全层封闭题应拒绝。未写入工程，未包含原生 DRC、信号仿真或实物。")
    save(folder/"summary.json", data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    try:
        target = args.out.absolute()
        check(target.name not in ("", ".", ".."), "请指定新的结果目录")
        runs = ROOT/"runs"
        runs.mkdir(exist_ok=True)
        check(plain(target.parent).is_relative_to(plain(runs)), "结果须放在本仓库 runs 的新子目录")
        target.mkdir(exist_ok=False)
        data = run(plain(target))
        print("合成几何复核通过", len(data["checks"]), "项")
        return 0
    except (Refusal, OSError, ValueError, subprocess.SubprocessError) as exc:
        if isinstance(exc, subprocess.CalledProcessError):
            print(exc.stderr.decode("utf8", "replace")[:500], file=sys.stderr)
        print("复核未通过", str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
