import unittest
from src.inspection.stack import validate_logical, check_placement


class TestLogicalAndPlacement(unittest.TestCase):
    def test_validate_logical(self):
        for count in (6,8):
            power=count+12
            allowed={"SCL":{1},"GND":{15},"VCC":{power}}
            layers=[dict(id=i,locked=False) for i in (1,2,*range(15,power+1))]
            board=dict(count=count,layers=layers,lines=[dict(layer=1,net="SCL"),dict(layer=power,net="VCC")],
                       fills=[dict(layer=15,net="GND")])
            res=validate_logical(board,count,allowed)
            self.assertEqual(res,dict(ok=True,used=[1,15,power],physical="待确认",codes=[]))
            for issue,changes in [
                    ("错层",dict(lines=[dict(layer=2,net="SCL")])),
                    ("锁定",dict(layers=[dict(layers[0],locked=True),*layers[1:]])),
                    ("无锁定标记",dict(layers=[dict(id=1),*layers[1:]])),
                    ("缺层",dict(layers=layers[:-1])),
                    ("重复层",dict(layers=[*layers[:-1],layers[0]])),
                    ("非样板层",dict(layers=[*layers[:-1],dict(id=99,locked=False)])),
                    ("层数为浮点",dict(count=float(count))),
                    ("层号为布尔",dict(layers=[dict(id=True,locked=False),*layers[1:]])),
                    ("布尔图元",dict(lines=[dict(layer=True,net="SCL")])),
                    ("非整数图元",dict(fills=[dict(layer=15.,net="GND")])),
                    ("越权网络",dict(lines=[dict(layer=1,net="AUX")])),
                    ("网络非文本",dict(fills=[dict(layer=15,net=[])])),
                    ("资料不全",dict(fills=None)),
                    ("空板",dict(fills=[],lines=[]))]:
                with self.subTest(count=count,issue=issue):
                    out=validate_logical(dict(board,**changes),count,allowed)
                    self.assertFalse(out["ok"])
                    self.assertTrue(out["codes"])
            for policy in ({},None,dict(allowed,SCL={True}),dict(allowed,VCC={77}),dict(allowed,GND=set())):
                self.assertFalse(validate_logical(board,count,policy)["ok"])

    def test_check_placement(self):
        targets = {'U1': [100, -50, 270], 'J1': [50, -20, 0]}
        protected = ['J1']
        valid_comps = [
            {'ref': 'U1', 'layer': 1, 'x': 100, 'y': -50, 'rot': 270, 'locked': False},
            {'ref': 'J1', 'layer': 1, 'x': 50, 'y': -20, 'rot': 0, 'locked': True}
        ]
        u,j=valid_comps
        cases = [
            ("正例",valid_comps,True,[],["J1"]),
            ("旋转等价",[dict(u,rot=-90),j],True,[],["J1"]),
            ("未锁",[u,dict(j,locked=False)],False,["J1"],[]),
            ("漂移",[dict(u,x=101),j],False,["U1"],["J1"]),
            ("翻面",[dict(u,layer=2),j],False,["U1"],["J1"]),
            ("缺件",[u],False,["J1"],[]),
            ("重复件",[u,j,u],False,["U1"],["J1"]),
            ("多余件",[u,j,dict(u,ref="U2")],False,["U2"],["J1"]),
            ("位置无效",[dict(u,x=float('nan')),j],False,["U1"],["J1"]),
            ("字段缺失",[{k:v for k,v in u.items() if k!="rot"},j],False,["U1"],["J1"])
        ]
        for name, comps, exp_ok, exp_prob, exp_lock in cases:
            with self.subTest(name=name):
                board = {'components': comps}
                out = check_placement(board, targets, protected)
                ok,probs,locked = out["ok"],out["problem_refs"],out["locked"]
                self.assertEqual(ok, exp_ok)
                self.assertEqual(set(probs), set(exp_prob))
                self.assertEqual(set(locked), set(exp_lock))
