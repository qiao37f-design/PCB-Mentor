"""从五份匿名记录复算走线图，独立输出不再依赖本地工程目录。"""
import argparse
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.verify_wires import FOLDER, verify
from src.eda.client import check, load, fresh_dir
from src.eda.local_route import _notes
from src.reporting.wiring import render


def build(folder):
    # 每一项均使用实际回执复核。图中保留当时采用的评分次数。
    files={}
    for item in verify():
        case=item["case"]
        sample=load(FOLDER/(case+".json"))
        plan=sample["plan"]
        plan["drill_notes"]=_notes(sample["drills"]["reopened"])
        if case=="channel":
            plan["history"]="同一底板与禁行区，预览 6 增加 3.939032 mm，预览 7 增加 3.682816 mm。两次均保存重开，保留 10 段原线。"
        if case=="single":
            plan["history"]="此轮使用当时的接口读数进行排序。归档时按封装尺寸复核，评分次数由 2 次变为 3 次，实际路径不变。"
            plan["drill_notes"]=["历史孔径原值与封装尺寸不同，归档时已按较大孔径复算。制板前另核钻孔表。"]
        proof=dict(sample["result"],summary=plan["summary"])
        target=folder/(case+".html")
        render(target,"archive",sample["board"],plan,proof,{},False)
        files[case]=target.read_bytes()
    check(set(files)=={"single","multi","boxes","triple","channel"},"缺少已登记的工程补线案例")
    return files


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    values=build(fresh_dir(parser.parse_args().out))
    for key, raw in values.items():
        print(key,len(raw),sha256(raw).hexdigest())
