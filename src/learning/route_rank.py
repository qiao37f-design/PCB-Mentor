"""小型线性排序器。参数只控制候选先后，输入不含网名、案例编号和验收状态。"""
from math import exp, isfinite
from pathlib import Path
from src.eda.client import check, load

MODEL = Path(__file__).with_suffix(".json")
FEATURES = ("extra_length", "turns", "near_boxes", "sample_hits", "sample_near")
VERSION = "pairwise-linear-1"


def fit(differences, epochs=60):
    """每个向量是次选减优选。全批量成对逻辑损失，固定步长和正则项。"""
    check(differences, "没有可训练的候选差异")
    w = [0.0] * len(FEATURES)
    for _ in range(epochs):
        gradient = [0.0] * len(w)
        for row in differences:
            error = 1 / (1 + exp(min(60, sum(a*b for a, b in zip(w, row, strict=True)))))
            for i, value in enumerate(row):
                gradient[i] += value * error
        w = [a + .4 * (v / len(differences) - .01*a) for a, v in zip(w, gradient)]
    return dict(model=VERSION, features=list(FEATURES), weights=[round(a, 9) for a in w],
                pairs=len(differences), epochs=epochs)


def scorer(model=None):
    model = load(MODEL) if model is None else model
    w = model["weights"]
    check(model["model"] == VERSION and model["features"] == list(FEATURES)
          and len(w) == len(FEATURES) and all(type(v) in (float, int) and isfinite(v) for v in w)
          and model["pairs"] > 0 and model["epochs"] > 0, "学习参数无效")
    return lambda p: round(sum(a*b for a, b in zip(p.features, w, strict=True)), 9)
