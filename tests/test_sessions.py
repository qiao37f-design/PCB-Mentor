import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock
from src.eda.client import Window, Refusal, clone, manifest, matches, fresh_dir


class Protection(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.dir = Path(root.name)
        self.src = self.dir / "base" / "test.eprj3"
        self.src.parent.mkdir()
        self.src.write_bytes(b"{}")
        self.client = Mock()
        self.row = dict(path=str(self.src), headless=True, origin="cli")
        self.client.active.return_value = {"new":self.row}
        self.win = Window(self.client, "new", self.src, True, "case")
        self.win.context = {"sheet":"A"}

    def test_path_required(self):
        self.assertFalse(matches(self.row, None))
        self.assertFalse(matches(self.row, self.src.with_name("z.eprj3")))
        self.assertTrue(matches(self.row, self.src))

    def test_user_window(self):
        for k, v in (("origin","user"),("headless",False),("path",None)):
            self.client.active.return_value = {"new":dict(self.row, **{k:v})}
            with self.assertRaises(Refusal):
                self.win.verify()
        self.client.call.assert_not_called()

    def test_no_retry(self):
        self.client.call.side_effect = TimeoutError("模拟写入无回执")
        with self.assertRaises(TimeoutError):
            self.win.step("place")
        with self.assertRaises(Refusal):
            self.win.step("place")
        self.client.call.assert_called_once()
        self.client.call.side_effect = None
        self.client.call.return_value = {"parts":[]}
        self.assertEqual(self.win.step("pinInfo"), {"parts":[]})

    def test_save_false(self):
        self.client.call.return_value = {"saved":False}
        with self.assertRaises(Refusal):
            self.win.step("import")
        self.assertTrue(self.win.uncertain)

    def test_no_write_permission(self):
        self.win.write = False
        with self.assertRaises(Refusal):
            self.win.step("wire")
        self.client.call.assert_not_called()

    def test_fresh_copy(self):
        old = manifest(self.src.parent)
        p = clone(self.src, self.dir/"candidate")
        p.write_bytes(b"xyz")
        self.assertEqual(old,manifest(self.src.parent))
        for dest in [p.parent,self.src.parent/"nested"]:
            with self.assertRaises((Refusal,FileExistsError)):
                clone(self.src,dest)
        with self.assertRaises(FileExistsError):
            fresh_dir(p.parent)

    def test_foreign_file(self):
        self.src.with_name("private.asset").write_bytes(b"1")
        with self.assertRaises(Refusal):
            clone(self.src, self.dir/"candidate")
