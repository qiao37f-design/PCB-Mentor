"""智绘 PCB 的本地命令行入口。"""
import argparse
import json
import os
from pathlib import Path
import sys
from src.eda.client import DEFAULT, Client, fresh_dir, save, Refusal
from src.eda.environment import audit
from src.eda.flow import connection, inspect_copy


def main():
    parser = argparse.ArgumentParser(description="智绘PCB · 用实际工程验证局部改动", allow_abbrev=False)
    parser.add_argument("--exe", type=Path, default=DEFAULT, help="专业版客户端完整路径")
    parser.add_argument("--out", type=Path, help="必须是新目录，默认使用临时目录")
    parser.add_argument("--projects", default=os.environ.get("PCB_MENTOR_PROJECTS"),
                        help="全离线客户端默认工程目录，只用于创建随机命名的空白底稿")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="只读检测版本和命令")
    review = sub.add_parser("review", help="用重开记录或脱敏样本生成中文离线审查报告")
    review.add_argument("source",type=Path)
    sub.add_parser("connection", help="新建离线并联网络，验证保存、重开与六个未连焊盘")
    sub.add_parser("fault-seed", help="创建 Case 03 含测试端子的独立工程")
    control=sub.add_parser("fault-base", help="布通 Case 03 正常对照并锁住 J1")
    control.add_argument("source",type=Path)
    inspect = sub.add_parser("read", help="读取已关闭的授权 .eprj3 副本，输出原始检查结果")
    inspect.add_argument("index",type=Path)
    layout = sub.add_parser("layout", help="把 connection 样板的副本布通，换窗口验证并导出")
    layout.add_argument("source", type=Path, help="connection 输出目录")
    find = sub.add_parser("library", help="在独立隐藏会话查询系统器件库")
    find.add_argument("parts", nargs="+")
    args = parser.parse_args()
    if args.command == "doctor":
        result = audit(args.exe)
        if args.out:
            save(fresh_dir(args.out)/"environment.json", result)
    elif args.command == "review":
        from src.inspection.bundle import review as review_board
        root=fresh_dir(args.out)
        print("本次输出",root,flush=True)
        result=review_board(args.source,root)
    else:
        root = fresh_dir(args.out)
        print("本次输出", root, flush=True)
        cli = Client(root, args.exe)
        cli.prepare()
        if args.command == "connection":
            result = connection(cli,args.projects)
        if args.command == "fault-seed":
            from src.pcb.defects import prototype
            result = prototype(cli,args.projects)
        if args.command == "fault-base":
            from src.pcb.defects import reference
            result = reference(cli,args.source)
        if args.command == "read":
            result = inspect_copy(cli,args.index)
        if args.command == "layout":
            from src.pcb.actions import run_layout
            result = run_layout(cli,args.source)
        if args.command == "library":
            result = {}
            with cli.session() as win:
                for q in args.parts:
                    result[q] = win.step("lookup", query=q)["items"]
            save(root/"catalog.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command=="review" and not result["ok"]:
        sys.exit(3)


if __name__ == "__main__":
    try:
        main()
    except (Refusal, OSError, ValueError) as err:
        print("已停止，保留现场。", err, file=sys.stderr)
        sys.exit(2)
