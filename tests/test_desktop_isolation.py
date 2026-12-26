from pathlib import Path
import json
import unittest
from tempfile import TemporaryDirectory

from src.studio.eda import editable, show_editor
from unittest.mock import Mock
from src.eda.client import Refusal, manifest, save


class TestEdaIsolation(unittest.TestCase):

    def setUp(self):
        self.tmp_dir = TemporaryDirectory()
        self.board_root = Path(self.tmp_dir.name) / "board"
        self.project_id = "PM-123456789abc"
        self.project_dir = self.board_root / "design" / self.project_id
        self.project_dir.mkdir(parents=True, exist_ok=True)

        self.eprj_file = self.project_dir / f"{self.project_id}.eprj3"
        self.epcb_file = self.project_dir / "a.epcb2"

        self.eprj_file.write_text(json.dumps({"name": self.project_id}), encoding="utf8")
        self.epcb_file.write_text("initial layout content", encoding="utf8")
        original = manifest(self.project_dir)
        save(self.board_root / "design-hashes.json", {"saved":original, "reopened":original})

    def tearDown(self):
        self.tmp_dir.cleanup()

    def test_user_edits_are_separate_from_verified_copy(self):
        old = manifest(self.project_dir)
        index = editable(self.board_root)
        self.assertEqual(index, self.board_root.parent / "editable" / self.project_id / self.eprj_file.name)
        self.assertEqual(manifest(index.parent), old)
        (index.parent / "a.epcb2").write_text("student edit", encoding="utf8")
        self.assertEqual(manifest(self.project_dir), old)
        self.assertNotEqual(manifest(index.parent), old)
        with self.assertRaises(FileExistsError):
            editable(self.board_root)
        self.assertEqual((index.parent / "a.epcb2").read_text(encoding="utf8"), "student edit")

    def test_change_before_copy(self):
        self.epcb_file.write_text("changed", encoding="utf8")
        with self.assertRaises(Refusal):
            editable(self.board_root)
        self.assertFalse((self.board_root.parent / "editable").exists())

    def test_reopen_receipt_changed(self):
        path = self.board_root / "design-hashes.json"
        data = json.loads(path.read_text(encoding="utf8"))
        data["reopened"] = {}
        path.write_text(json.dumps(data), encoding="utf8")
        with self.assertRaises(Refusal):
            editable(self.board_root)

    def test_visible_editor_only_receives_the_new_copy(self):
        index = editable(self.board_root)
        cli = Mock()
        cli.call.return_value = {"sessionId":"offline-test","path":str(index),"headless":False}
        self.assertEqual(show_editor(cli, index)["verdict"], "ok")
        cli.check_closed.assert_called_once_with(index)
        cli.call.assert_called_once_with("open","--path", index.as_posix())
        with self.assertRaises(Refusal):
            show_editor(cli, self.eprj_file)
        cli.call.assert_called_once()

    def test_foreign_reply_stops_no_retry_or_close(self):
        index = editable(self.board_root)
        cli = Mock()
        cli.call.return_value = {"sessionId":"foreign","path":str(self.eprj_file),"headless":False}
        with self.assertRaises(Refusal):
            show_editor(cli, index)
        cli.call.assert_called_once()

    def test_different_name_stops_before_open(self):
        index = editable(self.board_root)
        index.write_text('{"name":"different"}', encoding="utf8")
        cli = Mock()
        with self.assertRaises(Refusal):
            show_editor(cli, index)
        cli.call.assert_not_called()
