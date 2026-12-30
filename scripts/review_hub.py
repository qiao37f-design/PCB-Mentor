"""复核本课题的已重开四至八层走线稿，写入新的本地待核经验目录。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from src.eda.client import Refusal, check, plain
from src.inspection.practice_review import inspect, record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",type=Path,required=True,help="含 design、intent.json 和重开回执的阶段目录")
    parser.add_argument("--out",type=Path,required=True,help="runs 下的新目录")
    parser.add_argument("--parasitic-pf",type=float,help="可选的等效总寄生假设，单位 pF")
    args = parser.parse_args()
    try:
        stage = plain(args.stage)
        out = args.out.absolute()
        root = plain(ROOT/"runs")
        check(stage.is_dir() and stage.is_relative_to(root) and plain(out.parent).is_relative_to(root)
              and not out.parent.resolve().is_relative_to(stage) and out.name not in ("", ".", ".."),
              "请在本机 runs 中选择走线阶段，并将结果放到另一个新目录")
        check(not out.exists(), "输出路径已存在")
        report = inspect(stage,parasitic_pf=args.parasitic_pf)
        out.mkdir(exist_ok=False)
        record(report,out)
        native = report["native"]
        summary = report["link"]["summary"]
        print(f"走线复核 {native['connected']}/{native['total']} 网，原生 DRC {native['drc']} 项")
        for key in ("XI","XO"):
            point = report["clock"]["signals"][key]
            print(key,"晶体引脚路径",point["path_mm"],"mm，含支路的总绘制长度",point["all_drawn_mm"],"mm")
        print("差分",summary["pairs"],"组，分段提示",summary["ti_subpair_delta_flags"],
              "组，异对间距提示",summary["interpair_risks"],"组")
        print("VBUS 保护待核",len(report["power"]["missing"]),"个端口。尚未验证高频、电气或实物。")
        print("已写入 5 条待核经验，未自动采纳。", out)
        return 0
    except (Refusal, OSError, ValueError, ArithmeticError, KeyError, TypeError, AttributeError) as e:
        print("课程复核已停止",str(e),file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
