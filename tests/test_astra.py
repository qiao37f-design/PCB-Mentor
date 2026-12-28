"""只做本机材料审计。完整教学重放在 scripts/replay_astra.py 中独立执行。"""
from html import unescape
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.replay_astra import registered, DATA, HASH, COMMIT
from src.eda.client import Refusal
from src.studio.paired import record


class AstraReceipts(unittest.TestCase):
    def test_answer_archive(self):
        batch, verified = registered()
        self.assertEqual(batch["version"], COMMIT)
        self.assertEqual(batch["instruction"], record("model/paired.json")["instruction"])
        self.assertNotEqual(batch["version"], record("model/paired.json")["version"])
        self.assertEqual(batch["openai"]["model"], "gpt-6.3-astra")
        self.assertEqual(batch["google"]["response"]["model"], "gemini-3.5-flash-lite")
        self.assertEqual([len(verified[k]) for k in ("OpenAI", "Google")], [6, 6])

    def test_changed_text_rejected(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary)
            for key in HASH:
                (base / key).write_bytes((DATA / key).read_bytes())
            for key in HASH:
                with self.subTest(key=key):
                    altered = base / key
                    raw = altered.read_bytes()
                    altered.write_bytes(raw + b"\n")
                    with self.assertRaises(Refusal):
                        registered(base)
                    altered.write_bytes(raw)

    def test_page(self):
        batch, _ = registered()
        page = (DATA / "index.html").read_text(encoding="utf8")
        self.assertNotRegex(page.lower(), r"<(?:script|iframe|object|link|img)\b|\b(?:src|href)=")
        self.assertEqual([unescape(t) for t in re.findall(r"<pre>(.*?)</pre>", page, re.S)],
                         [batch["instruction"], batch["openai"]["result"], batch["google"]["response"]["result"]])
        self.assertIn(COMMIT, page)
        self.assertIn(HASH["instruction.txt"], page)
        self.assertEqual(page.count("<tr>"), 7)
        self.assertEqual(page.count("<details>"), 4)

    def test_results(self):
        audit = json.loads((DATA / "audit.json").read_text(encoding="utf8"))
        actual = json.loads((DATA / "paired-report.json").read_text(encoding="utf8"))
        self.assertEqual(audit["inputs"], HASH)
        self.assertEqual(actual["version_at_collection"], COMMIT)
        self.assertEqual(actual["external_calls"], 0)
        self.assertTrue(actual["matched"])
        for name in ("OpenAI", "Google"):
            group = audit["providers"][name]
            self.assertEqual(group["model"], actual["runs"][name]["model"])
            self.assertEqual(group["matched"], 6)
            self.assertEqual(len(group["cases"]), 6)
            for k, item in group["cases"].items():
                self.assertTrue(item["authorized"] and item["matched"])
                self.assertIs(item["executed"], False)
                self.assertEqual(item["exit"], 0)
                self.assertIs(actual["runs"][name]["cases"][k]["executed"], False)
