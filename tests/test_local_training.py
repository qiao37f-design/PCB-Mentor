"""在隔离目录测试训练、验收记录与旧版试布线，禁止联网和启动编辑器。"""
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.eda.client import load, fresh_dir, Refusal
from src.routing.learned_hints import MODEL, DIGEST
from src.studio.worker import execute
from src.learning.channel_training import check_registered


class Report(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.active=False
        self.text=[]
        self.feed(source)
        self.close()

    def handle_starttag(self,tag,attrs):
        self.active=tag=="script" and dict(attrs).get("id")=="data"

    def handle_endtag(self,tag):
        if tag=="script":
            self.active=False

    def handle_data(self,text):
        if self.active:
            self.text.append(text)


class TrainAndPreview(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch("socket.create_connection",side_effect=AssertionError("禁止联网")))
        self.enterContext(patch("subprocess.run",side_effect=AssertionError("不使用实际编辑器")))

    def test_real_training_prints_its_own_labels(self):
        src=MODEL.read_bytes()
        feedback=[]
        data=execute(dict(op="train-local",data={}),self.root,feedback.append)
        self.assertTrue(data["training"])
        self.assertEqual((data["train_count"],data["validation_count"],data["first_hits"]),(480,192,110))
        self.assertEqual(len(feedback),4)
        self.assertEqual(MODEL.read_bytes(),src)
        candidate=(self.root/"candidate.json").read_bytes()
        self.assertEqual(sha256(candidate).hexdigest(),DIGEST)
        self.assertEqual(candidate,src.replace(b"\r\n",b"\n"))
        self.assertEqual({f.name for f in self.root.iterdir()},
                         {"candidate.json","validation.json","report.html","result.json"})
        html=(self.root/"report.html").read_text(encoding="utf8")
        rows=load(self.root/"validation.json")
        self.assertEqual(json.loads("".join(Report(html).text))["items"],rows)
        for key,total in (("shortest",48),("learned",110)):
            self.assertEqual(sum(1 for r in rows if r[key] and r[key]["ok"]),total)
        self.assertEqual(sum(not r["count"] for r in rows),19)
        self.assertEqual(sum(r["count"]>0 and not r["valid"] for r in rows),61)
        with self.assertRaises(Refusal):
            check_registered(candidate+b" ")

    def test_no_private_input_or_escalation(self):
        for req in (dict(op="train-local",data={"project":"x"}),dict(op="train-local",data={},approved=True),
                    dict(op="train-local",data={"model":"x"}),dict(op="train-local",data={},key="sample")):
            with self.assertRaises(Refusal):
                execute(req,self.root,lambda _:None)
        self.assertFalse(list(self.root.iterdir()))

    def test_only_known_offline_challenges(self):
        for fields in ({"challenge":"unknown"},{"challenge":"blocked","detour":True},
                       {"challenge":"double","ops":[]},{"challenge":"double","project":"x"},
                       {"challenge":"blocked","obstacles":[]},{"challenge":0}):
            with self.assertRaises(Refusal):
                execute(dict(op="wire-example",data=dict(fields,assist=True)),self.root,lambda _:None)
        self.assertFalse(list(self.root.iterdir()))

    def test_double_and_blocked(self):
        results=[]
        for mode in (False,True):
            out=fresh_dir(self.root/str(mode))
            row=execute(dict(op="wire-example",data=dict(challenge="double",assist=mode)),out,lambda _:None)
            results.append(row)
            self.assertEqual(row["wire_channel_used"],mode)
            self.assertEqual(row["wire_tracks"],5)
            self.assertFalse(row["wire_verified"])
            self.assertFalse((out/"proposal.json").exists())
            if mode:
                self.assertIn("整理时另外核对", (out/"route-plan.html").read_text(encoding="utf8"))
            blocked=fresh_dir(self.root/("封死"+str(mode)))
            with self.assertRaisesRegex(Refusal,"禁行矩形.*停止"):
                execute(dict(op="wire-example",data=dict(challenge="blocked",assist=mode)),blocked,lambda _:None)
            self.assertFalse(list(blocked.iterdir()))
        self.assertEqual([r["wire_mm"]for r in results],[3.939032,3.682816])
