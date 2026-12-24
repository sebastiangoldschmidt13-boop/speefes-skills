import unittest

import _env  # noqa: F401
from pathlib import Path

from bfs import saveguard
from bfs.saveguard import SaveGuardError


class Guard(_env.TempRootsCase):
    def test_allows_library_and_projects(self):
        p = saveguard.check_write_path(self.repo / "library" / "characters" / "CHR-001_x_v001.blend")
        self.assertTrue(str(p).endswith("CHR-001_x_v001.blend"))
        saveguard.check_write_path(self.repo / "projects" / "IKF" / "scenes" / "a.blend")

    def test_refuses_outside_library_and_projects(self):
        for target in (
            self.repo / "other" / "a.blend",
            self.repo / "a.blend",
            self.repo / "libraryx" / "a.blend",       # prefix trick
            self.repo.parent / "elsewhere" / "a.blend",
            self.vault / "06-Projects" / "a.blend",
            Path("C:/Windows/Temp/a.blend"),
        ):
            with self.assertRaises(SaveGuardError, msg=str(target)):
                saveguard.check_write_path(target)

    def test_refuses_dotdot_escape(self):
        with self.assertRaises(SaveGuardError):
            saveguard.check_write_path(self.repo / "library" / ".." / ".." / "escape.blend")

    def test_never_overwrites(self):
        f = self.repo / "library" / "a.blend"
        f.parent.mkdir(parents=True)
        f.write_text("x")
        with self.assertRaises(SaveGuardError) as cm:
            saveguard.check_write_path(f)
        self.assertIn("already exists", str(cm.exception))
        # an explicit override exists for derived files, but is off by default
        self.assertEqual(saveguard.check_write_path(f, allow_overwrite=True), f.resolve())

    def test_refuses_onedrive_desktop_downloads(self):
        for part in ("OneDrive", "OneDrive - Personal", "Desktop", "Downloads", "Desktop", "desktop"):
            repo = self._tmp / part / "repo"
            # "Desktop" and "desktop" are the same folder on Windows, so the second pass finds it already there
            (repo / "library").mkdir(parents=True, exist_ok=True)
            with self.assertRaises(SaveGuardError, msg=part):
                saveguard.check_write_path(repo / "library" / "a.blend", repo_root=repo)

    def test_refuses_forbidden_folder_inside_library(self):
        with self.assertRaises(SaveGuardError):
            saveguard.check_write_path(self.repo / "library" / "Downloads" / "a.blend")
        with self.assertRaises(SaveGuardError):
            saveguard.check_write_path(self.repo / "projects" / "OneDrive" / "a.blend")

    def test_real_world_paths_are_refused(self):
        for target in (
            "C:\\Users\\someone\\OneDrive\\Documents\\a.blend",
            "C:\\Users\\someone\\Desktop\\a.blend",
            "C:\\Users\\someone\\Downloads\\a.blend",
            "C:\\Users\\someone\\OneDrive\\Desktop\\My Vault\\a.blend",
        ):
            with self.assertRaises(SaveGuardError, msg=target):
                saveguard.check_write_path(target)

    def test_prepare_write_creates_parents_only_when_allowed(self):
        f = self.repo / "library" / "previews" / "a.png"
        saveguard.prepare_write(f)
        self.assertTrue(f.parent.is_dir())
        self.assertFalse((self.repo / "nope").exists())
        with self.assertRaises(SaveGuardError):
            saveguard.prepare_write(self.repo / "nope" / "a.png")
        self.assertFalse((self.repo / "nope").exists())


if __name__ == "__main__":
    unittest.main()
