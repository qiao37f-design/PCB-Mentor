"""锁定单轴位移条件，独立逐步复核首次碰撞位置和对象。"""
import random
from unittest import TestCase
from src.agent.local_change import inputs
from src.optimization.local_contract import _limit, _objects, _rect


def reference(board,bodies,target,guard,cap):
    # 独立判据仍逐个 mil 取相邻位置的连续包络。
    layers,movable,fixed=_objects(board,bodies,target)
    reserves=[_rect(str(i),box,layers) for i,box in enumerate(guard["reserved"],1)]
    for dy in range(1,cap+1):
        for item in movable:
            x,y,u,v=item.box
            # 对圆形焊盘采用外包矩形，宁可保守拦截，不能低估旋转后的扫掠。
            sweep=_rect(target,[x,y+dy-1,u,v+dy],layers)
            for i,zone in enumerate(reserves,1):
                if sweep.gap(zone)<=0:
                    return dy-1,dict(reason="临时保留区",index=i,first_blocked_mil=dy)
            for other in fixed:
                if sweep.gap(other)<guard["crystal_margin_mil"]:
                    return dy-1,dict(reason="晶振保护余量",object=other.pin or other.key,first_blocked_mil=dy)
    return cap,None


class SweepTests(TestCase):
    def test_prefix_matches_every_step_at_different_margins(self):
        board,_,bodies,_,_=inputs()
        rng=random.Random(37)
        x,y,u,v=bodies["C1"]
        tasks=[(220,14,[]),(200,430,[]),(190,14,[[1108,-1088,1210,-1040]]),
               (200,14,[[1155,-1170,1160,-1169]]),(1,14,[[x,v+.1,u,v+.2]])]
        for _ in range(22):
            a=rng.uniform(x-60,u+60)
            b=rng.uniform(v-5,v+222)
            tasks.append((rng.randint(1,220),rng.uniform(1,500),[[a,b,a+.1,b+.3],[a-5,b+3,a+1,b+4]]))
        for cap,margin,boxes in tasks:
            guard=dict(crystal_margin_mil=margin,reserved=boxes)
            self.assertEqual(_limit(board,bodies,"C1",guard,cap),reference(board,bodies,"C1",guard,cap))

    def test_simultaneous_obstacles_and_corner_contact(self):
        from unittest.mock import patch
        from src.geometry.contact import Copper
        active=frozenset([1,2])
        movable=[Copper("pad","V",active,(4,0),(4,0),1)]
        fixed=[Copper("斜线","XI",active,(8,17),(12,13),.5),
               Copper("过孔","XO",active,(4,10),(4,10),1,hole=.4)]
        geometry=(active,movable,fixed)
        # 装配区只接触圆焊盘保守外包的角，随后还有过孔与斜线。只测终点会漏掉这一路径。
        for boxes,want in (([[5,6,7,8]],5),([[3,8,5,9]],7),([],8)):
            guard=dict(crystal_margin_mil=1,reserved=boxes)
            with patch(__name__+"._objects",return_value=geometry), \
                    patch("src.optimization.local_contract._objects",return_value=geometry):
                result=_limit(None,None,"C1",guard,24)
                self.assertEqual(result,reference(None,None,"C1",guard,24))
                self.assertEqual(result[1]["first_blocked_mil"],want)

    def test_quick_replay_rejects_real_input_before_execution(self):
        from unittest.mock import patch
        from scripts.replay_change import _inline
        from src.eda.client import Refusal
        base=["--out","unused","change","--request","仅复算样板"]
        with patch("src.agent.local_change.run") as callback:
            for extra in (["--apply"],["--source","private"],["--approved","proposal"]):
                with self.assertRaises(Refusal):
                    _inline(base+extra)
            callback.assert_not_called()
