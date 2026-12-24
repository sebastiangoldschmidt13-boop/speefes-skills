"""Delivery folders: layout check, safe add (hash, no silent replace) and a verified zip that leaves backups out."""
import _env  # noqa: F401
import tempfile
import unittest
import zipfile
from pathlib import Path

from bfs import finalfolder as ff


def make_final(root, name="DEMO_Final"):
    p = Path(root) / name
    (p / "02_Images").mkdir(parents=True)
    (p / "03_Blender-Scene" / "scripts").mkdir(parents=True)
    (p / "02_Images" / "DEMO_main.png").write_bytes(b"png" * 10)
    (p / "03_Blender-Scene" / "DEMO.blend").write_bytes(b"blend" * 10)
    (p / "03_Blender-Scene" / "DEMO.blend1").write_bytes(b"old")
    (p / "README.md").write_text("# DEMO\n- DEMO_main.png\n", encoding="utf-8")
    return p


class Check(unittest.TestCase):
    def test_refuses_a_folder_not_named_final(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit):
                ff.check(d)

    def test_missing_zip_and_backup_are_warnings(self):
        with tempfile.TemporaryDirectory() as d:
            r = ff.check(make_final(d))
            self.assertEqual(r["status"], "warn")
            msgs = " ".join(m for _l, m in r["rows"])
            self.assertIn("no zip", msgs)
            self.assertIn("DEMO.blend1", msgs)

    def test_bad_part_name_fails(self):
        with tempfile.TemporaryDirectory() as d:
            p = make_final(d)
            (p / "Images").mkdir()
            self.assertEqual(ff.check(p)["status"], "fail")

    def test_readme_must_name_each_image(self):
        with tempfile.TemporaryDirectory() as d:
            p = make_final(d)
            (p / "02_Images" / "DEMO_extra.png").write_bytes(b"x")
            self.assertIn("DEMO_extra.png", " ".join(m for _l, m in ff.check(p)["rows"]))


class AddAndPack(unittest.TestCase):
    def test_add_copies_and_refuses_replace_without_flag(self):
        with tempfile.TemporaryDirectory() as d:
            p = make_final(d)
            src = Path(d) / "new.png"
            src.write_bytes(b"new image")
            self.assertEqual(ff.add(p, [(src, "02_Images/DEMO_new.png")]), ["02_Images/DEMO_new.png"])
            with self.assertRaises(SystemExit):
                ff.add(p, [(src, "02_Images/DEMO_main.png")])
            ff.add(p, [(src, "02_Images/DEMO_main.png")], replace=True)
            self.assertEqual((p / "02_Images" / "DEMO_main.png").read_bytes(), b"new image")

    def test_add_cannot_leave_the_folder(self):
        with tempfile.TemporaryDirectory() as d:
            p = make_final(d)
            src = Path(d) / "x.txt"
            src.write_text("x")
            with self.assertRaises(SystemExit):
                ff.add(p, [(src, "../outside.txt")])

    def test_pack_leaves_out_backups_and_passes_check(self):
        with tempfile.TemporaryDirectory() as d:
            p = make_final(d)
            r = ff.pack(p)
            self.assertEqual(r["files"], 3)
            with zipfile.ZipFile(p / "DEMO.zip") as z:
                names = z.namelist()
            self.assertIn("DEMO/02_Images/DEMO_main.png", names)
            self.assertFalse(any(n.endswith(".blend1") for n in names))
            rows = " ".join(m for _l, m in ff.check(p)["rows"])
            self.assertNotIn("out of date", rows)
            (p / "02_Images" / "DEMO_main.png").write_bytes(b"changed!")
            self.assertIn("out of date", " ".join(m for _l, m in ff.check(p)["rows"]))


if __name__ == "__main__":
    unittest.main()
