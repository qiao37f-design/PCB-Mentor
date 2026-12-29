"""在固定合成题上重训局部通道排序。只写新目录，绝不替换当前参数。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.eda.client import Refusal, fresh_dir
from src.learning.channel_training import cases, check_registered, save_candidate, train


def main():
    parser=argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check",action="store_true",help="核对登记参数及全部训练和校验记录")
    parser.add_argument("--out",type=Path,help="生成独立的本轮参数、校验明细和离线报告")
    args=parser.parse_args()
    if args.out and args.out.exists():
        parser.error("请用新的空路径，不覆盖先前的候选")
    model,raw,items=train()
    if args.out:
        save_candidate(fresh_dir(args.out),model,raw,items)
    if args.check or not args.out:
        check_registered(raw)
    s=model["validation"]
    print(json.dumps(dict(sha256=sha256(raw).hexdigest(),pairs=model["pairs"],train=model["train"]["tasks"],
                          validation=s["tasks"],shortest=s["shortest_first"],ranked=s["ranked_first"],
                          top_eight=s["ranked_eight"],failed=len(s["failed"])), ensure_ascii=False))


if __name__=="__main__":
    try:
        main()
    except (OSError, Refusal, ValueError) as error:
        sys.exit(f"无法验证本次训练。{error}")
