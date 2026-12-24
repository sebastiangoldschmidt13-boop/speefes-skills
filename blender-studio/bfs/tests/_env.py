"""Test support: every test that touches roots runs with BFS_REPO_ROOT and BFS_VAULT_ROOT in temp folders,
so nothing is ever written into the real repo folders or the real vault."""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[2]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from bfs import paths  # noqa: E402


class TempRootsCase(unittest.TestCase):
    def setUp(self):
        self._tmp = Path(tempfile.mkdtemp(prefix="bfs-test-"))
        self.repo = self._tmp / "repo"
        self.vault = self._tmp / "vault"
        self.repo.mkdir()
        self.vault.mkdir()
        self._saved = {k: os.environ.get(k) for k in ("BFS_REPO_ROOT", "BFS_VAULT_ROOT")}
        os.environ["BFS_REPO_ROOT"] = str(self.repo)
        os.environ["BFS_VAULT_ROOT"] = str(self.vault)
        # never the real places
        assert str(paths.repo_root()) != paths.DEFAULT_REPO_ROOT
        assert str(paths.vault_root()) != paths.DEFAULT_VAULT_ROOT

    def tearDown(self):
        for k, v in self._saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        shutil.rmtree(self._tmp, ignore_errors=True)
