"""对已关闭的集线器空板做只读分区、晶体候选排序和路径复验。"""
from hashlib import sha256
from pathlib import Path
import argparse
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.check_practice_grid import _compile, _run
from src.eda.client import Refusal, check, plain, save, manifest, load
from src.eda.flow import check_parts
from src.optimization.module_loop import choose
from src.routing.practice_adapter import adapt, proofs_for
from src.schematic.nets import verify_schematic, parse_pads, normal


def source(folder):
    stage=plain(folder)
    indexes=list(plain(stage/"design").rglob("*.eprj3"))
    check(len(indexes)==1, "需要一个独立的教学副本")
    index=plain(indexes[0])
    check(index.is_relative_to(stage) and index.stem==index.parent.name, "入口工程不匹配")
    disk=load(plain(stage/"design-hashes.json"))
    check(manifest(index.parent)==disk["saved"]==disk["reopened"], "工程变化，须重新采集")
    spec,sch,board=(load(plain(stage/f)) for f in ("intent.json","re-sch.json","re-pcb.json"))
    check_parts(spec,board)
    check(not sch["drc"] and all(x["ok"] for x in verify_schematic(spec,sch).values()), "原理连接未通过")
    check(parse_pads(board["pads"])==normal(spec["nets"]), "铜板网表不符")
    check(all(x["kind"]=="No Connection" for x in board["drc"]["issues"]), "底板存在非断线违规")
    raw=adapt(board,sch,spec["nets"],proofs=proofs_for(board,index))
    return index.parent,disk["saved"],raw


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",type=Path,required=True,help="有保存与重开证据的教学空板")
    parser.add_argument("--problem",type=Path,required=True,help="候选模块、旋转、板框及附加保护条件")
    parser.add_argument("--model",type=Path,help="可选，只接受 train_clock_rank 产出的显式数字权重")
    parser.add_argument("--out",type=Path,required=True,help="本仓库 runs 下的新文件夹")
    parser.add_argument("--top",type=int,default=3)
    args=parser.parse_args()
    try:
        root=plain(ROOT/"runs")
        stage=plain(args.stage)
        out=args.out.absolute()
        check(stage.is_relative_to(root) and plain(out.parent).is_relative_to(root)
              and not out.parent.resolve().is_relative_to(stage) and out.name not in ("",".",".."),
              "只允许本次实验区中独立的来源和输出文件夹")
        inputs={}
        for key,value in (("problem",args.problem),("model",args.model)):
            if value is None:
                continue
            item=plain(value)
            check(item.is_relative_to(root) and item.is_file() and item.suffix==".json"
                  and item.stat().st_size<=8_000_000, "只读本机实验区中受限的 JSON 输入")
            inputs[key]=load(item)
        directory,history,raw=source(stage)
        out.mkdir(exist_ok=False)
        core,build=_compile(plain(out))

        def solve(geometry):
            check(sha256(plain(core).read_bytes()).hexdigest()==build["executable"],"求解程序变化")
            return _run([str(core)],out,geometry)

        result=choose(raw["board"],raw["nets"],inputs["problem"],solve,model=inputs.get("model"),top=args.top)
        check(history==manifest(directory), "只读任务期间源文件发生变化")
        result["build"]=build
        save(out/"module-plan.json",result)
        if result["selected"] is None:
            print("所有选择均被拒绝，请查看 module-plan.json")
            return 3
        chosen=result["selected"]
        print("候选",result["viable"],"实际预演",len(result["trials"]),"选中",chosen["name"],
              "时钟走线含支路合计",chosen["clock"]["drawn_mm"],"mm，未写板")
        return 0
    except (Refusal, OSError, TypeError, KeyError, ValueError, subprocess.SubprocessError) as exc:
        print("停止预演",str(exc),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
