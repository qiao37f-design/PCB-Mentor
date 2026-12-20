"""封存的独立实机读数在内存中复算。哈希篡改等反例只在测试对象上构造。"""
from copy import deepcopy
import unittest
from src.eda.client import Refusal,load
from src.eda.flow import HOME
from src.geometry.contact import Copper,shapes,pad
from src.inspection.review import audit_board
from src.optimization.compact import proposals
from src.optimization.gate import state_delta,compare_change,compare_ops,signature,issue_keys
from src.optimization.repair import plan
from src.pcb.actions import by_ref,validate,move,trim,policy
from src.pcb.defects import grant_for,fault_op,matches_target


def sample(label):
    return load(HOME/"examples/case03"/(label+".json"))


def audit(data):
    return audit_board(None,data["spec"],data["sch"],data["board"],data["bodies"])


class Recheck(unittest.TestCase):
    def setUp(self):
        self.good=sample("base")
        self.before=sample("F3")
        self.new=sample("repair")
        self.op,self.access,self.delta=plan(self.before["board"],"BUS_B","R3.2")
        self.hashes=dict(before={"board.epcb2":"example","P1.esch2":"example2"})
        self.hashes.update(after=self.hashes["before"].copy(),backup=self.hashes["before"].copy())

    def compare(self,*,saved=None):
        b=self.new["board"]
        result=compare_change(self.before["board"],saved or b,b,audit(self.before),audit(self.new),
                              self.access,self.hashes,self.before["sch"],self.new["sch"])
        compare_ops(result,[self.op])
        return result

    def test_round_trip(self):
        self.assertEqual(signature(11.999999999999993),signature(12))
        self.assertNotEqual(signature(12.000001),signature(12))
        self.assertEqual(signature(-1e-16),signature(0))
        self.assertNotEqual(signature(True),signature(1))
        self.assertEqual(state_delta(self.good["board"],self.new["board"]),[])

    def test_repair(self):
        res=self.compare()
        self.assertEqual(self.delta,85)
        self.assertTrue(res["accepted"],res)
        self.assertAlmostEqual(res["length_change_mm"],2.159)
        self.assertEqual((res["drc_before"],res["drc_after"]),(2,0))
        self.assertEqual(res["new_issues"],[])

    def test_incomplete(self):
        self.new=sample("rejected")
        self.assertEqual(issue_keys(audit(self.before)),issue_keys(audit(self.new)))
        self.assertFalse(self.compare()["accepted"])

    def test_scope_conflict(self):
        with self.assertRaisesRegex(Refusal,"网络冲突"):
            plan(self.before["board"],"BUS_A","R3.2")
        with self.assertRaisesRegex(Refusal,"唯一"):
            plan(self.before["board"],"BUS_B","R3.2",84)
        with self.assertRaisesRegex(Refusal,"唯一"):
            plan(self.good["board"],"BUS_B","R3.2")

    def test_missing_backup(self):
        self.hashes["backup"].pop("P1.esch2")
        self.assertFalse(self.compare()["accepted"])

    def test_modified_original(self):
        self.hashes["after"]["board.epcb2"]="changed"
        self.assertFalse(self.compare()["accepted"])

    def test_reopen_mismatch(self):
        board=deepcopy(self.new["board"])
        board["lines"][0]["width"]+=0.01
        self.assertFalse(self.compare(saved=board)["accepted"])

    def test_changed_rule(self):
        self.new["board"]["rule"]["name"]="silent override"
        self.assertFalse(self.compare()["accepted"])

    def test_extra_width_change(self):
        line=next(s for s in self.new["board"]["lines"] if s["id"]==self.op["id"])
        line["width"]+=1
        self.assertTrue(audit(self.new)["ok"])
        self.assertFalse(self.compare()["accepted"])

    def test_unauthorized_drift(self):
        by_ref(self.new["board"])["J1"]["x"]+=0.1
        self.assertTrue(any("锁定" in s for s in self.compare()["reasons"]))

    def test_pad_drift(self):
        self.access["refs"].append("R3")
        self.access["kinds"].append("move")
        by_ref(self.new["board"])["R3"]["pads"][0]["x"]+=0.1
        self.assertTrue(any("焊盘" in s for s in self.compare()["reasons"]))

    def test_schematic_drift(self):
        self.new["sch"]["wires"].pop()
        self.assertFalse(self.compare()["accepted"])

    def test_free_move_and_lock(self):
        board=self.good["board"]
        for ref in ("J1","R1"):
            op=move(board,ref,310,-135)
            if ref=="J1":
                with self.assertRaisesRegex(Refusal,"锁定件"):
                    validate(board,[op],grant_for(board,op))
            else:
                self.assertTrue(validate(board,[op],grant_for(board,op)))

    def test_placement_bound(self):
        board=self.good["board"]
        access,opts=proposals(board,self.good["bodies"])
        self.assertEqual([s["reduction_mm"] for s in opts],[6.096,4.064,2.032])
        self.assertEqual(access["refs"],["R3"])
        self.assertTrue(all(s["body_gap_mil"]>=50 for s in opts))
        with self.assertRaisesRegex(Refusal,"有界"):
            proposals(board,self.good["bodies"],limit=250)

    def test_independent_body(self):
        data=sample("F2")
        r=audit(data)
        self.assertFalse(r["ok"])
        self.assertTrue(r["drc_ok"])
        self.assertTrue(any(matches_target("F2",v,r) for v in r["findings"]))

    def test_through_hole(self):
        p=self.good["holes"][0]
        self.assertFalse(p["consistent"])
        copper,unknown=shapes(self.good["board"])
        self.assertFalse(unknown)
        h=next(v for v in copper if v.pin==p["pin"])
        self.assertAlmostEqual(h.hole*2,p["library_mil"])
        xy=tuple(p["position_mil"])
        self.assertFalse(h.contact(Copper("point","test",frozenset([1]),xy,xy,4)))
        q=by_ref(self.good["board"])["J1"]["pads"][0]
        for d in [["UNKNOWN"],["ROUND",0,0],["ROUND",100,100]]:
            self.assertIsNone(pad(dict(q,drill=d),"J1.2",{1,2}))


    def test_full_targets(self):
        from src.inspection.benchmark import evaluate
        r=evaluate(HOME/"examples/case03",load(HOME/"examples/faults.json"))
        self.assertTrue(r["ok"])
        self.assertEqual((r["hits"],r["false_positive"],r["missed"]),(5,0,0))

    def test_split_at_branch_only(self):
        from src.pcb.defects import single_effect
        for tag in ("F4","F4-initial"):
            d=sample(tag)
            b=d["board"]
            self.assertTrue(single_effect(self.good["board"],b,"F4"))
            extra=next(s for s in b["lines"] if -447.5 in [s["start"][1],s["end"][1]]
                       and s["start"][0]==s["end"][0])
            extra["width"]+=0.1
            self.assertFalse(single_effect(self.good["board"],b,"F4"))

    def test_real_shift(self):
        self.before=self.good
        self.new=sample("compact")
        self.access,opts=proposals(self.before["board"],self.before["bodies"])
        b=self.new["board"]
        res=compare_change(self.before["board"],b,b,audit(self.before),audit(self.new),
                           self.access,self.hashes,self.before["sch"],self.new["sch"])
        from src.inspection.silk import overlaps
        groups=sample("base-text")
        best=next(c for c in opts if not overlaps(self.before["board"],groups,{"R3":[0,c["dy_mil"]]}))
        compare_ops(res,best["ops"])
        self.assertTrue(res["accepted"],res["reasons"])
        self.assertAlmostEqual(res["length_change_mm"],-4.064)
        self.assertEqual(len(res["delta"]["lines"]),2)
        self.assertEqual(len(res["delta"]["moves"]),1)

    def test_blocked_before_write(self):
        from src.optimization.repair import RouteBlocked
        b=self.before["board"]
        b["lines"].append(dict(net="BUS_A",layer=1,start=[270.3,-710],end=[365,-710],
                               width=10,id="test-barrier",locked=False))
        with self.assertRaises(RouteBlocked) as err:
            plan(b,"BUS_B","R3.2")
        self.assertEqual(err.exception.detail["obstacle_net"],"BUS_A")
        self.assertLess(err.exception.detail["gap_mil"],err.exception.detail["required_mil"])

    def test_gerber_keepout(self):
        from src.inspection.silk import overlaps
        groups=sample("base-text")
        short=overlaps(self.good["board"],groups,{"R3":[0,120]})
        self.assertTrue(audit(sample("compact-initial"))["ok"])
        self.assertEqual([("R3","R2.1",15)],[(v["ref"],v["pin"],v["vertices_in_pad_box"]) for v in short])
        self.assertFalse(overlaps(self.good["board"],groups,{"R3":[0,80]}))

    def test_unrecognized_gerber_rejected(self):
        from src.inspection.silk import text_contours
        for text in ("","%MOIN*%","G04 Text Start*\nG02*\nG04 Text End*"):
            with self.assertRaises(Refusal):
                text_contours(text)

    def test_real_barrier(self):
        from src.optimization.repair import RouteBlocked
        b=sample("barrier")
        self.assertFalse(audit(b)["physical"]["shorts"])
        with self.assertRaises(RouteBlocked) as caught:
            plan(b["board"],"BUS_B","R3.2")
        self.assertEqual(caught.exception.detail["gap_mil"],-10)
