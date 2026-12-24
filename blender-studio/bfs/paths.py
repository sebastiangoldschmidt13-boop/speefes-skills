"""Where things live. Roots come from environment variables so tests never touch the real vault.

BFS_REPO_ROOT   data root: library, projects, handoff, renders (default: the real repo folder)
BFS_VAULT_ROOT  vault root, the folder that holds 06-Projects (default: the real vault)
BFS_BLENDER     path to blender.exe (default: the Blender 5.2 install named in CONTRACT.md)
"""

import os
from pathlib import Path

DEFAULT_REPO_ROOT = str(Path(__file__).resolve().parents[1])
DEFAULT_VAULT_ROOT = str(Path(__file__).resolve().parents[1] / "notes")
DEFAULT_BLENDER = "C:\\Program Files\\Blender Foundation\\Blender 5.2\\blender.exe"

# The folder that holds the bfs package. Blender-side scripts add it to sys.path.
CODE_ROOT = Path(__file__).resolve().parent.parent


def repo_root() -> Path:
    return Path(os.environ.get("BFS_REPO_ROOT") or DEFAULT_REPO_ROOT)


def vault_root() -> Path:
    return Path(os.environ.get("BFS_VAULT_ROOT") or DEFAULT_VAULT_ROOT)


def vault_twin() -> Path:
    return vault_root() / "06-Projects" / "Blender-Studio"


def blender_exe() -> Path:
    return Path(os.environ.get("BFS_BLENDER") or DEFAULT_BLENDER)


def library_dir() -> Path:
    return repo_root() / "library"


def characters_dir() -> Path:
    return library_dir() / "characters"


def previews_dir() -> Path:
    return library_dir() / "previews"


def projects_dir() -> Path:
    return repo_root() / "projects"


def logs_dir() -> Path:
    return projects_dir() / "_logs"


def project_dir(code: str) -> Path:
    return projects_dir() / code
