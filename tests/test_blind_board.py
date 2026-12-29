"""只使用临时目录与人工构造的图纸回执，不读取外部项目。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import blind_board as blind
from src.eda.client import Refusal, save


class Registration(TestCase):
    def setUp(self):
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("禁止联网")))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("禁止启动编辑器")))
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.runs = self.root / "runs"
        self.runs.mkdir()
        self.enterContext(patch.multiple(blind, ROOT=self.root, RUNS=self.runs))
        self.description = dict(title="自建样例", objective="演示回执校验", layers=4,
                                constraints=["限教学副本"], sources=["https://example.org/task"],
                                allowed_inputs=["自建网表"], criteria=["原生检查无违规"],
                                inputs=["runs/input.json"])
        self.input = self.runs / "input.json"
        save(self.input, {"test": True})
        self.brief = self.runs / "brief.json"
        save(self.brief, self.description)
        self.registration = self.runs / "登记"
        self.sealed = self.runs / "封存"

    def test_registration(self):
        data = blind.register("runs/brief.json", "runs/登记")
        record, digest = blind._record(self.registration, "registration")
        self.assertEqual(digest, data["registration_sha256"])
        self.assertEqual(record["brief"], self.description)
        self.assertIn("runs/input.json", record["inputs"])
        with self.assertRaises(Refusal):
            blind.register(self.brief, self.registration)

    def test_no_external_paths_or_credentials(self):
        for k, v in (("layers", True), ("layers", 9), ("criteria", []), ("sources", ["https://a.b/?token=x"]),
                     ("inputs", ["runs/../secret"]), ("extra", "unknown")):
            with self.subTest(key=k), self.assertRaises(Refusal):
                item = dict(self.description, **{k:v})
                blind._brief(item)
                for path in item["inputs"]:
                    blind._bytes(path)
        with patch.object(Path, "is_symlink", return_value=True), self.assertRaises(Refusal):
            blind.register(self.brief, self.registration)
