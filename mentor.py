"""智绘 PCB 的本地命令行入口。"""
import argparse
import json
import os
from pathlib import Path
import sys
from src.eda.client import DEFAULT, Client, fresh_dir, save, Refusal
from src.eda.environment import audit


def main():
    parser = argparse.ArgumentParser(description="智绘PCB · 用实际工程验证局部改动", allow_abbrev=False)
    parser.add_argument("--exe", type=Path, default=DEFAULT, help="专业版客户端完整路径")
    parser.add_argument("--out", type=Path, help="必须是新目录，默认使用临时目录")
    parser.add_argument("--projects", default=os.environ.get("PCB_MENTOR_PROJECTS"),
                        help="全离线客户端默认工程目录，只用于创建随机命名的空白底稿")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor", help="只读检测版本和命令")
    find = sub.add_parser("library", help="在独立隐藏会话查询系统器件库")
    find.add_argument("parts", nargs="+")
    args = parser.parse_args()
    if args.command == "doctor":
        result = audit(args.exe)
        if args.out:
            save(fresh_dir(args.out)/"environment.json", result)
    else:
        root = fresh_dir(args.out)
        print("本次输出", root, flush=True)
        cli = Client(root, args.exe)
        if args.command == "library":
            result = {}
            with cli.session() as win:
                for q in args.parts:
                    result[q] = win.step("lookup", query=q)["items"]
            save(root/"catalog.json", result)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (Refusal, OSError, ValueError) as err:
        print("已停止，保留现场。", err, file=sys.stderr)
        sys.exit(2)
