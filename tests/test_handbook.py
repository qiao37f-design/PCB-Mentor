"""公开手册须为离线单文件，证据和可执行的复核脚本须互相吻合。"""
import base64
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts import handbook, replay_guided


class Scanner(HTMLParser):
    def __init__(self, doc):
        super().__init__()
        self.attrs = {}
        self.code = []
        self.in_script = False
        self.feed(doc)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.attrs.setdefault(tag, []).append(dict(attrs))
        if tag == "script":
            self.in_script = True

    def handle_endtag(self, tag):
        if tag == "script":
            self.in_script = False

    def handle_data(self, data):
        if self.in_script:
            self.code.append(data)


class HandbookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc = handbook.build()
        cls.scan = Scanner(cls.doc)
        cls.tags = cls.scan.attrs

    def test_all_public_pages_reachable(self):
        pages = [a["id"] for a in self.tags["article"]]
        self.assertEqual(pages, ["p" + str(i) for i in range(1, 23)])
        links = {a["href"] for a in self.tags["a"]}
        self.assertEqual(links, {"#" + k for k in pages})

    def test_figures_from_captured_bytes(self):
        rows = json.loads((handbook.IMAGES / "window.json").read_text(encoding="utf8"))["figures"]
        rows.update(json.loads((handbook.REVISION / "window.json").read_text(encoding="utf8"))["figures"])
        rows.update(json.loads((handbook.PATHS / "window.json").read_text(encoding="utf8"))["figures"])
        rows.update(json.loads((handbook.WIRES / "window.json").read_text(encoding="utf8"))["figures"])
        known = {r["sha256"] for r in rows.values()}
        known.update(json.loads((handbook.LAB / "browser.json").read_text(encoding="utf8"))["screenshots"].values())
        captures = [a for a in self.tags["img"] if "src" in a]
        self.assertGreaterEqual(len(captures), 10)
        for img in captures:
            self.assertTrue(img["alt"])
            kind, body = img["src"].split(",", 1)
            self.assertEqual(kind, "data:image/png;base64")
            self.assertIn(sha256(base64.b64decode(body, validate=True)).hexdigest(), known)

    def test_script_digest_and_offline(self):
        self.assertEqual(self.tags["script"], [{}])
        self.assertNotIn("link", self.tags)
        meta, = [x["content"] for x in self.tags["meta"] if x.get("http-equiv") == "Content-Security-Policy"]
        key = base64.b64encode(sha256("".join(self.scan.code).encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + key + "'", meta)
        self.assertIn("default-src 'none'", meta)
        self.assertIn("img-src data:", meta)

    def test_private_appendix_is_not_bundled(self):
        with TemporaryDirectory() as tmp:
            private = Path(tmp) / "test.json"
            private.write_text(json.dumps([["私有页","补充","仅此份记录","个人核对",[]]]), encoding="utf8")
            self.assertIn("仅此份记录", handbook.build(private))
            self.assertNotIn("仅此份记录", self.doc)
            self.assertNotIn("总功能和使用报告", self.doc)
            self.assertEqual(self.doc, handbook.build())

    def test_disallow_foreign_picture_or_digest(self):
        for key in ("../00-start", "00-start"):
            with self.assertRaises(ValueError):
                handbook.picture(key, "图", {key: {"sha256": "0"*64}})

    def test_reject_inconsistent_table(self):
        for widths, rows in [([12,87],[["A","B"]]), ([55,45],[["A","B"],["C"]])]:
            with self.assertRaises(ValueError):
                handbook.table(widths, rows)

    def test_markup_escapes_page_text(self):
        self.assertEqual(handbook.mark("**示例** ~<a>~"), "<strong>示例</strong> <code>&lt;a&gt;</code>")
        self.assertNotIn("file:", handbook.block(["refs", ["本机路径", "file:///sample"]], {}))


class GuidedRecordTests(unittest.TestCase):
    def test_real_answer_offline_replay(self):
        with TemporaryDirectory() as tmp:
            report = replay_guided.replay(Path(tmp))
            expected = json.loads((handbook.IMAGES / "gemini-audit.json").read_text(encoding="utf8"))
            self.assertEqual(report["total"], 6)
            self.assertEqual(report["matched"], 6)
            self.assertTrue(all(row["executed"] is False for row in report["cases"].values()))
            self.assertEqual(report, expected)
