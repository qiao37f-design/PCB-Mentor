"""从分发的教学读数复核四组改版和反向断线。无需 EDA，不访问用户工程。"""
from hashlib import sha256
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.eda.client import check, load
from src.inspection.revision import compare
from src.studio.revisions import SAMPLES


def digest(data):
    raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True)
    return sha256(raw.encode("utf8")).hexdigest()


def replay():
    checks = load(ROOT / "reports/revision/validation.json")["comparisons"]
    check(set(checks)=={"move","part","fault","copper"},"实机比较记录不全")
    answers = {}
    for key, (_,left,right) in SAMPLES.items():
        pair = [load(ROOT / "examples" / (k+".json")) for k in (left,right)]
        data = compare(*pair)
        if key in checks:
            record = checks[key]
            check(record["digest"]==digest(data) and record["equal_to_example"] is True and
                  all(s["unchanged"] is True for s in record["sources"]), "未复现改版对比 "+key)
        elif key=="open":
            check(data["drc"]==[0,2] and data["added_issues"]==2 and data["verdict"]=="stop",
                  "反向对照未检出断线")
        else:
            raise ValueError("未核对的案例")
        if key=="part":
            check(compare(*pair,only_parts="R1")["verdict"]=="warn" and
                  compare(*pair,only_parts="D1")["verdict"]=="stop","换料计划判断有误")
            check(compare(*pair,min_width=".254")["narrow"]==[0,0] and
                  compare(*pair,min_width=".255")["narrow"]==[7,7],"线宽边界不符")
        answers[key] = dict(issues=data["drc"], verdict=data["verdict"], rows=len(data["rows"]))
    check(len(answers)==5,"复算不完整")
    return answers


if __name__ == "__main__":
    for name, result in replay().items():
        print(name, result["issues"], result["verdict"], result["rows"])
    print("四组实机结果与随包记录一致。反向断线、换料计划与线宽边界均已验证。")
