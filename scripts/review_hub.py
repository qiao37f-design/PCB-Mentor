"""复核本课题的已重开四至八层走线稿，写入新的本地待核经验目录。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

from src.eda.client import Refusal, check, plain, load
from src.inspection.practice_review import inspect, record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage",type=Path,required=True,help="含 design、intent.json 和重开回执的阶段目录")
    parser.add_argument("--out",type=Path,required=True,help="runs 下的新目录")
    parser.add_argument("--parasitic-pf",type=float,help="可选的等效总寄生假设，单位 pF")
    parser.add_argument("--layout",type=Path,help="带地参考的四层稿需提供同题模块外形及晶振余量")
    parser.add_argument("--spacing-from",type=Path,help="未配对稿可传入另一份重开 PCB 记录，借用其差分间距预检")
    args = parser.parse_args()
    try:
        stage = plain(args.stage)
        out = args.out.absolute()
        root = plain(ROOT/"runs")
        check(stage.is_dir() and stage.is_relative_to(root) and plain(out.parent).is_relative_to(root)
              and not out.parent.resolve().is_relative_to(stage) and out.name not in ("", ".", ".."),
              "请在本机 runs 中选择走线阶段，并将结果放到另一个新目录")
        check(not out.exists(), "输出路径已存在")
        def read_input(path):
            target = plain(path)
            check(target.is_file() and target.is_relative_to(root), "仅接受 runs 内的教学记录")
            return load(target)
        layout = read_input(args.layout) if args.layout else None
        comparison = read_input(args.spacing_from)["pair_cfg"] if args.spacing_from else None
        report = inspect(stage,parasitic_pf=args.parasitic_pf, layout=layout, comparison=comparison)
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
        if report["spacing"]:
            result = report["spacing"]
            print("原生差分组复算" if result["native"] else "借用另一稿规则预检，未声明配对",
                  len(result["pairs"]),"子组，组内线距不足", result["issues"],"处，长度提示",result["skew_alerts"],"组")
        else:
            print("未核对同对线距，请勿把常规 DRC 通过当作差分配对验收。")
        if report["protected"]:
            data = report["protected"]
            print("原生晶振禁区",data["regions"],"处，地铜",data["ground"]["tiles"],"块")
        print("VBUS 保护待核",len(report["power"]["missing"]),"个端口。尚未验证高频、电气或实物。")
        print("已写入 5 条待核经验，未自动采纳。", out)
        return 0
    except (Refusal, OSError, ValueError, ArithmeticError, KeyError, TypeError, AttributeError) as e:
        print("课程复核已停止",str(e),file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
