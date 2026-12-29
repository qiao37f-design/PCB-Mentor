"""桌面默认使用核验后的历史首答，题面、来源或首答变化时不回退。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.agent.tasks import QUESTIONS
from src.eda.client import Refusal
from src.studio import astra, models


class AstraHistory(TestCase):
    def test_first_answers_offline(self):
        with patch("socket.create_connection", side_effect=AssertionError("历史模式不能联网")), \
             patch.object(models, "recorded", side_effect=AssertionError("不能换用早期存档")):
            for key in QUESTIONS:
                with self.subTest(sample=key):
                    if key == "M06":
                        with self.assertRaises(Refusal):
                            models.propose(key, {"mode": "astra"})
                        continue
                    item = models.propose(key, {"mode": "astra"})
                    self.assertEqual(item["source"], "astra")
                    self.assertIn("gpt-6.3-astra", item["label"])
                    self.assertIn("未联网", item["label"])
                    self.assertEqual(item["proposal"], models.propose(key, {"mode": "pair-openai"})["proposal"])

    def test_changed_evidence_fails_closed(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ("openai.txt", "instruction.txt", "collection.json"):
                (root / name).write_bytes((astra.DATA / name).read_bytes())
            # 先核对独立复制可用。此入口无须读取其他厂商的答卷。
            astra.openai_record(root)
            for changed in root.iterdir():
                raw = changed.read_bytes()
                changed.write_bytes(raw + b" ")
                with self.subTest(changed=changed.name), patch.object(astra, "DATA", root), \
                     patch.object(models, "recorded") as legacy, patch.object(models, "_post") as online:
                    with self.assertRaises(Refusal):
                        models.propose("M02", {"mode": "astra"})
                    legacy.assert_not_called()
                    online.assert_not_called()
                changed.write_bytes(raw)

    def test_packaging_lists_the_fixed_inputs(self):
        engine = (astra.HOME / "desktop/engine.txt").read_text(encoding="utf8").splitlines()
        self.assertIn("src/studio/astra.py", engine)
        self.assertEqual({p for p in engine if p.startswith("reports/astra/")}, {
            "reports/astra/openai.txt", "reports/astra/instruction.txt", "reports/astra/collection.json"})
        self.assertEqual(len(engine), len(set(engine)))
