"""数据库用临时文件，人工核准分支仅测试状态机，不写入用户库。"""
import tempfile
import unittest
from pathlib import Path
from src.eda.client import Refusal,load
from src.learning.store import (KINDS,SCOPE,database,propose,transition,active,topics)
from src.learning.demo import exercise


class Learning(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/"test.db"

    def draft(self,db,name="test",limit=40):
        return propose(db,name,SCOPE,"用户偏好","内存测试",{"max_shift_mil":limit},"测试输入")

    def test_index(self):
        records=topics()
        self.assertEqual(len(records["topics"]),20)
        self.assertIn("REF-01",[r["id"] for r in topics("参考")["rules"]])
        self.assertTrue(all(t["sources"] for t in records["topics"]))

    def test_all_kinds(self):
        with database(self.path,create=True) as db:
            for kind in KINDS:
                propose(db,"案例"+kind,SCOPE,kind,"模拟说明",{},"测试依据")
                self.assertEqual(active(db,SCOPE),[])
            self.assertEqual(db.execute("SELECT count(*) FROM entry").fetchone()[0],4)

    def test_lifecycle(self):
        with database(self.path,create=True) as db:
            first=self.draft(db)
            self.assertEqual(active(db,SCOPE),[])
            transition(db,"test",first,"人工核准","模拟审核")
            second=self.draft(db,limit=80)
            self.assertEqual(active(db,SCOPE)[0]["revision"],first)
            transition(db,"test",second,"人工核准","模拟审核")
            transition(db,"test",first,"回退","模拟回退")
            self.assertEqual(active(db,SCOPE)[0]["options"]["max_shift_mil"],40)
            transition(db,"test",first,"撤销","模拟撤销")
            with self.assertRaises(Refusal):
                transition(db,"test",first,"启用","撤销后不能再用")
            self.assertEqual(active(db,SCOPE),[])

    def test_unverified(self):
        with database(self.path,create=True) as db:
            rev=self.draft(db)
            for op in ("测试核准","启用","回退"):
                with self.assertRaises(Refusal):
                    transition(db,"test",rev,op,"偏好不能获得案例测试背书")
            self.assertEqual(active(db,SCOPE),[])

    def test_conflict(self):
        with database(self.path,create=True) as db:
            for name in ("a","b"):
                self.draft(db,name)
            transition(db,"a",1,"人工核准","模拟审核")
            with self.assertRaisesRegex(Refusal,"冲突"):
                transition(db,"b",1,"人工核准","模拟审核")
            self.assertEqual(active(db,"其他范围"),[])
            self.assertEqual(len(active(db,SCOPE)),1)

    def test_no_silent_override(self):
        with database(self.path,create=True) as db:
            for opt in [{"min_width":1},{"force":True},{"max_shift_mil":160},{"max_shift_mil":True}]:
                with self.assertRaises(Refusal):
                    propose(db,"越界",SCOPE,"工程知识","试验",opt,"本测试")
            with self.assertRaises(Refusal):
                propose(db,"跨板","任意","用户偏好","试验",{"max_shift_mil":40},"本测试")

    def test_cannot_replace(self):
        self.path.write_bytes(b"private")
        with self.assertRaises(FileExistsError),database(self.path,create=True):
            pass
        self.assertEqual(self.path.read_bytes(),b"private")

    def test_evidence(self):
        exercise(self.path.parent)
        history=load(self.path.parent/"history.json")
        self.assertEqual([v["selected_mil"] for v in history["trace"]],[80,80,80,40,80,40,80])
        self.assertEqual(len(history["change"]["moves"]),1)
        self.assertEqual(len(history["change"]["lines"]),2)
