"""The save guard. Standard library only, so the Blender-side scripts import it too.

Rules (CONTRACT.md): a script may write only under `library\\` or `projects\\` of the repo root,
never over an existing file, and never into a OneDrive, Desktop or Downloads path.

The repo root is BFS_REPO_ROOT, else the real repo folder. Blender-side scripts get the same
value from blender_run, which puts BFS_REPO_ROOT in the child environment.
"""

import os
from pathlib import Path

ALLOWED_TOP = ("library", "projects")

# Any path component that equals one of these, or contains 'onedrive', refuses the write.
FORBIDDEN_NAMES = {
    "desktop",
    "downloads",
    "área de trabalho",   # Desktop on a Portuguese Windows
    "area de trabalho",
    "transferências",     # Downloads on a Portuguese Windows
    "transferencias",
}
FORBIDDEN_CONTAINS = ("onedrive",)


class SaveGuardError(Exception):
    """A write was refused. The message says which rule."""


def _repo_root(repo_root=None) -> Path:
    if repo_root is not None:
        return Path(repo_root)
    from . import paths  # local import: keeps this module usable when copied alone
    return paths.repo_root()


def _real(path) -> Path:
    return Path(os.path.realpath(os.path.abspath(str(path))))


def _norm(path: Path) -> str:
    return os.path.normcase(str(path))


def _forbidden_part(path: Path):
    for part in path.parts:
        low = part.lower()
        if low in FORBIDDEN_NAMES or any(f in low for f in FORBIDDEN_CONTAINS):
            return part
    return None


def check_write_path(path, repo_root=None, allow_overwrite=False) -> Path:
    """Return the resolved path if a write there is allowed, else raise SaveGuardError."""
    target = _real(path)
    root = _real(_repo_root(repo_root))

    bad = _forbidden_part(target)
    if bad:
        raise SaveGuardError(f"refused: {target} runs through '{bad}' (OneDrive, Desktop and Downloads are never written)")
    bad = _forbidden_part(root)
    if bad:
        raise SaveGuardError(f"refused: the repo root {root} runs through '{bad}'")

    allowed = [root / name for name in ALLOWED_TOP]
    inside = False
    for base in allowed:
        base_n = _norm(base)
        t_n = _norm(target)
        if t_n == base_n or t_n.startswith(base_n + os.sep):
            inside = True
            break
    if not inside:
        raise SaveGuardError(f"refused: {target} is outside {root / 'library'} and {root / 'projects'}")

    if target.exists() and not allow_overwrite:
        raise SaveGuardError(f"refused: {target} already exists (a new version takes the next number)")
    return target


def prepare_write(path, repo_root=None, allow_overwrite=False) -> Path:
    """check_write_path, then create the parent folders."""
    target = check_write_path(path, repo_root, allow_overwrite)
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def safe_save_as(path, repo_root=None, compress=True):
    """Blender side: save the open file to `path` through the guard. Returns the saved path."""
    import bpy  # only available inside Blender

    target = prepare_write(path, repo_root)
    bpy.ops.wm.save_as_mainfile(filepath=str(target), compress=compress, check_existing=False)
    return target
