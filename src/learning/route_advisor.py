"""受阻后的本地学习排序。只消费五个数值特征，不接收文件、网名或编辑器权限。"""
from functools import lru_cache
from math import isfinite
from pathlib import Path
from src.eda.client import check
from .route_rank import FEATURES, VERSION


def bands(lengths):
    """首条按规则试走。从第二条开始，每档上界固定为本档首项的 105%，避免逐项累积放宽。"""
    lo=1
    while lo<len(lengths):
        bound=1.05*lengths[lo]+1e-8
        hi=lo+1
        while hi<len(lengths) and lengths[hi]<=bound:
            hi+=1
        yield lo,hi
        lo=hi


def scoring(model):
    weights=tuple(model["weights"])
    check(model["model"]==VERSION and model["task"]=="partial-track-1"
          and model["features"]==list(FEATURES) and len(weights)==len(FEATURES)
          and all(type(v) in (float,int) and isfinite(v) for v in weights)
          and model["samples"]>0 and model["pairs"]>0 and model["epochs"]>0,
          "补线排序参数与输入不匹配")
    def rank(features):
        check(len(features)==len(weights) and all(type(x) in (float,int) and isfinite(x) for x in features),
              "路径特征无效")
        result=sum(x*w for x,w in zip(features,weights,strict=True))
        check(isfinite(result),"排序结果超出范围")
        return round(result,9)
    return rank


@lru_cache(maxsize=1)
def _rank():
    from hashlib import sha256
    path=Path(__file__).with_suffix(".json")
    data=path.read_bytes().replace(b"\r\n",b"\n")
    check(sha256(data).hexdigest()=="303e8d9837c316f8214b7148dd4b80c08f025477dde4aa51ba7760b3ea2f9951",
          "本机补线模型不是已验收的参数，请恢复原版后再运行")
    import json
    return scoring(json.loads(data))


def score(features):
    return _rank()(features)
