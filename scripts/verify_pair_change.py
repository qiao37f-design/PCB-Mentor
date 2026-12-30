"""以两次重开快照复算四层 USB 课题局部改线。不启动 EDA 或模型。"""
import argparse
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from src.eda.client import Refusal, check, load, plain, save
from src.inspection.practice_change import replay


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", type=Path, required=True, help="包含备份、改后工程和动作回执的本地教学目录")
    parser.add_argument("--layout", type=Path, required=True, help="该课题的模块包络、余量和保护条件")
    parser.add_argument("--landing", action="append", default=[], help="当时明确许可调整线端的贴片焊盘，可重复")
    parser.add_argument("--out", type=Path, required=True, help="runs 内的另一个新目录")
    parser.add_argument("--preview", action="store_true",help="只用改前回执和备份求解，不读取改后数据")
    args=parser.parse_args()
    try:
        root=plain(ROOT/"runs")
        stage,layout=plain(args.stage),plain(args.layout)
        out=args.out.absolute()
        check(stage.is_dir() and stage.is_relative_to(root) and layout.is_file() and layout.is_relative_to(root)
              and plain(out.parent).is_relative_to(root) and not out.parent.resolve().is_relative_to(stage)
              and out.name not in (".","..","") and not out.exists(), "只接受本机自建教学目录和独立新输出")
        result=replay(stage,load(layout),allow_landings=args.landing,preview=args.preview)
        out.mkdir(exist_ok=False)
        save(out/("preview.json" if args.preview else "verified.json"),result)
        print("配对",result["groups"],"组，涉及",result["affected"],"组，改前原生间距错误",result["before"],"条。")
        if args.preview:
            print("预计尚有",result["predicted"],"处组内线距不足。未写入，无改后原生结论。")
        else:
            print("改后原生间距错误",result["after"],"条。")
        change=result["change"]
        print("线段",change["segments"],"段中仅微调",change["changed"],"段，保留",change["unchanged"],"段。")
        print("尚存",change["remaining_risks"],"处异对五倍线宽提示。未评估阻抗、信号质量和实物。")
        return 0
    except (Refusal,OSError,ValueError,TypeError,KeyError,AttributeError,ArithmeticError,IndexError) as err:
        print("局部改线复验停止",err,file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
