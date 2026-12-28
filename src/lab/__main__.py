"""可用 python -m src.lab 单独生成本机教学练习。"""
from argparse import ArgumentParser
from pathlib import Path

from src.eda.client import Refusal
from .report import build


def main():
    parser = ArgumentParser(description="生成可双击的离线信号与电源实验室")
    parser.add_argument("--input", type=Path, help="本机教学参数 JSON，默认使用 examples/lab.json")
    parser.add_argument("--out", type=Path, help="尚不存在的输出目录，默认在 runs 下新建")
    args = parser.parse_args()
    try:
        folder = build(args.input, args.out)
    except (OSError, ValueError, Refusal, RuntimeError) as exc:
        parser.exit(2, f"未生成练习。{exc}\n")
    print(f"请双击 {folder / 'index.html'}\n同目录含输入、复算结果、三份 CSV 和使用说明。")


if __name__ == "__main__":
    main()
