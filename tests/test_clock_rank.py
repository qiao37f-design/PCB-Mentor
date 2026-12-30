"""只用合成局部几何。无板图、无编辑器、无默认训练参数。"""
from fractions import Fraction
from unittest import TestCase
from unittest.mock import patch

from scripts.train_clock_rank import TRAIN, HOLDOUT, SIZE, group, label, collect, fit, evaluate, _connect
from src.learning.clock_rank import FEATURES, feature, score


class ClockRankTests(TestCase):
    def test_split_separates_similarities(self):
        def ratios(config):
            return {Fraction(p*p,4*(r*r+4)) for p in config[2] for r in (3,4)}
        self.assertFalse(ratios(TRAIN) & ratios(HOLDOUT))
        train_seeds = range(TRAIN[0],TRAIN[0]+TRAIN[1])
        validation_seeds = range(HOLDOUT[0],HOLDOUT[0]+HOLDOUT[1])
        self.assertTrue(set(train_seeds).isdisjoint(validation_seeds))
        for seed,_,pitches in (TRAIN,HOLDOUT):
            layouts, boxes = group(seed,pitches)
            self.assertEqual(len(set(layouts)),SIZE)
            self.assertEqual((layouts,boxes),group(seed,pitches))

    def test_orthogonal_transforms_and_scaling(self):
        layouts, boxes = group(2097, (4,))
        for points in layouts:
            base = feature(*points,boxes)
            for sign in (1,-1):
                def move(x,y):
                    return 10+sign*y*8, 7+x*8
                def rectangle(x,y,u,v):
                    a,b = move(x,y),move(u,v)
                    return min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])
                other = feature(*(move(*p) for p in points),[rectangle(*b) for b in boxes])
                for x,y in zip(base,other):
                    self.assertAlmostEqual(x,y)

    def test_measured_path_and_blocked_cases(self):
        self.assertEqual(_connect((0,0),{(2,2)},set())[0],2828)
        self.assertGreater(_connect((0,0),{(2,2)},{(1,0)})[0],2828)
        points = ((0,0),(6,0),(0,8),(6,8),(0,12),(6,12),(0,15),(6,15))
        with patch("scripts.train_clock_rank.feature",side_effect=AssertionError):
            self.assertEqual(label(points,()),30000)
            self.assertIsNone(label(points,((-18,3,23,4),)))
            self.assertGreater(label(points,((-1,3,1,4),)),30000)

    def test_input_validation(self):
        points = group(17,(5,))[0][0]
        for bad in [[],[0]*(len(FEATURES)-1),[float("nan")]*len(FEATURES),[True]*len(FEATURES)]:
            with self.assertRaises(ValueError):
                score(bad,*points)
        with self.assertRaises(ValueError):
            feature(*points,[(0,0,-2,5)])
        with self.assertRaises(ValueError):
            feature(points[1],*points[1:])

    def test_retraining_and_unroutable_group_accounting(self):
        config = (1732,4,(4,6))
        samples = collect(config)
        weights,pairs = fit(samples)
        self.assertEqual((weights,pairs),fit(samples))
        self.assertGreater(pairs,0)
        self.assertTrue(any(weights))
        layouts, boxes, _ = samples[0]
        result,_ = evaluate(config,[(layouts,boxes,[None]*SIZE)],weights)
        self.assertEqual(result["failed_groups"],[1732])
        for method in result["methods"].values():
            self.assertEqual(method["top1"],0)
            self.assertEqual(method["top3"],0)
            self.assertEqual(method["failed_three"],1)
