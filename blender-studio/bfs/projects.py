"""Projects, scenes and shots: the folder tree under the repo's projects folder and the vault twin notes.

Roots come from BFS_REPO_ROOT and BFS_VAULT_ROOT (see paths.py). Nothing is overwritten:
an existing project, scene, shot or note raises an error or is left alone and reported.
"""

import datetime
import json
import re
from pathlib import Path

from . import naming, paths

TARGETS = ("minecraft", "roblox", "own-game", "film", "other")
RES_RE = re.compile(r"^(\d{3,5})x(\d{3,5})$")
SCHEMA = "bfs.project.v1"
DEFAULT_SHOT_FRAMES = 120


class ProjectError(Exception):
    pass


def today() -> str:
    return datetime.date.today().isoformat()


def parse_resolution(text: str):
    m = RES_RE.match(text or "")
    if not m:
        raise ProjectError(f"resolution must look like 1920x1080, got {text!r}")
    w, h = int(m.group(1)), int(m.group(2))
    if w < 16 or h < 16:
        raise ProjectError(f"resolution too small: {text}")
    return w, h


# ---- project.json -----------------------------------------------------------------------------

def project_file(code: str) -> Path:
    return paths.project_dir(code) / "project.json"


def load_project(code: str) -> dict:
    if not naming.is_project_code(code):
        raise ProjectError(f"bad project code {code!r} (letters and digits, 2 to 6, first a letter)")
    pf = project_file(code)
    if not pf.is_file():
        raise ProjectError(f"project {code} does not exist at {paths.project_dir(code)}; run new-project first")
    return json.loads(pf.read_text(encoding="utf-8"))


def save_project(data: dict) -> None:
    pf = project_file(data["code"])
    pf.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ---- vault twin notes -------------------------------------------------------------------------

def _frontmatter(tags, status, next_action) -> str:
    return (
        "---\n"
        f"tags: [{', '.join(tags)}]\n"
        "type: working\n"
        "department: blender-studio\n"
        f"status: {status}\n"
        "owner: vault owner\n"
        f"updated: {today()}\n"
        f"next_action: {next_action}\n"
        "---\n"
    )


def write_note(path: Path, text: str) -> str:
    """Write a vault note unless it exists. Returns 'written' or 'kept'."""
    path = Path(path)
    if path.exists():
        return "kept"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return "written"


def _twin_project_dir(code: str) -> Path:
    return paths.vault_twin() / "Projects" / code


def project_memory_text(data: dict) -> str:
    w, h = data["resolution"]["width"], data["resolution"]["height"]
    return (
        _frontmatter(["blender-studio", "project-memory"], "active", "add the first scene with new-scene")
        + f"\n# {data['code']} Project Memory\n\n"
        f"Title: {data['title']}\n\n"
        f"- Target: {data['target']}\n"
        f"- Frame rate: {data['fps']} fps\n"
        f"- Resolution: {w}x{h}\n"
        f"- Created: {data['created']}\n"
        f"- Files (not in the vault): projects/{data['code']}/ in the film studio repo\n\n"
        "## What this project is\n\n(one paragraph: the idea, the look, who it is for)\n\n"
        "## Characters\n\n(CHR cards used here)\n\n"
        "## Look and rules\n\n(style decisions that hold for every scene)\n\n"
        "## Scenes\n\n(one line each; the scene memory files hold the detail)\n\n"
        "Part of [[Home]].\n"
    )


def scene_memory_text(code: str, scene: str) -> str:
    return (
        _frontmatter(["blender-studio", "scene-memory"], "active", f"add shots to {scene} with new-shot")
        + f"\n# {code} {scene} Scene Memory\n\n"
        "This is the context an agent loads for this scene. It is not the whole project.\n\n"
        "## Scene\n\n(where, when, what happens, mood)\n\n"
        "## Characters in this scene\n\n(CHR cards, outfits, props)\n\n"
        "## Continuity\n\n(what must match the shot before and after)\n\n"
        "## Shots\n\n(one line each, see the shot cards)\n\n"
        "## Open questions\n\n- none yet\n\n"
        "Part of [[Home]].\n"
    )


def shot_card_text(code: str, scene: str, shot: str, frame_in: int, frame_out: int, fps: int) -> str:
    return (
        _frontmatter(["blender-studio", "shot-card"], "planned", "fill in action and camera, then block the shot")
        + f"\n# {code} {scene} {shot} Shot Card\n\n"
        f"- Frames: {frame_in} to {frame_out} at {fps} fps\n"
        "- Camera: (lens, move)\n"
        "- Action: (what happens)\n"
        "- Characters: (CHR cards)\n"
        "- Voice lines: (audio/vo files)\n"
        "- Sound effects: (audio/sfx files)\n"
        f"- Working files: projects/{code}/scenes/{scene}/{shot}/ (versions, never overwritten)\n\n"
        "## Notes\n\n(anything the next person needs)\n\n"
        "Part of [[Home]].\n"
    )


# ---- commands ---------------------------------------------------------------------------------

def new_project(code: str, title: str, target: str, fps: int = 24, res: str = "1920x1080") -> dict:
    if not naming.is_project_code(code):
        raise ProjectError(f"bad project code {code!r}: capital letter first, then capitals or digits, 2 to 6 characters")
    if target not in TARGETS:
        raise ProjectError(f"target must be one of {', '.join(TARGETS)}; got {target!r}")
    if not title or not title.strip():
        raise ProjectError("a project needs a title")
    if not isinstance(fps, int) or not 1 <= fps <= 240:
        raise ProjectError(f"fps must be 1..240, got {fps!r}")
    w, h = parse_resolution(res)

    root = paths.project_dir(code)
    if root.exists():
        raise ProjectError(f"{root} already exists; nothing was changed")
    for sub in ("scenes", "audio/vo", "audio/sfx", "audio/mix", "renders", "handoff"):
        (root / sub).mkdir(parents=True, exist_ok=False if sub == "scenes" else True)
    data = {
        "schema": SCHEMA,
        "code": code,
        "title": title.strip(),
        "target": target,
        "fps": fps,
        "resolution": {"width": w, "height": h},
        "created": today(),
        "scenes": {},
    }
    save_project(data)
    note = _twin_project_dir(code) / "Project-Memory.md"
    state = write_note(note, project_memory_text(data))
    return {"project": str(root), "project_json": str(project_file(code)), "note": str(note), "note_state": state}


def new_scene(code: str, scene) -> dict:
    data = load_project(code)
    sc = naming.scene_id(scene)
    folder = paths.project_dir(code) / "scenes" / sc
    if sc in data["scenes"] or folder.exists():
        raise ProjectError(f"{code} {sc} already exists; nothing was changed")
    folder.mkdir(parents=True)
    data["scenes"][sc] = {"shots": {}}
    save_project(data)
    note = _twin_project_dir(code) / f"{sc}-Scene-Memory.md"
    state = write_note(note, scene_memory_text(code, sc))
    return {"scene": sc, "folder": str(folder), "note": str(note), "note_state": state}


def new_shot(code: str, scene, shot, frames: int = DEFAULT_SHOT_FRAMES) -> dict:
    data = load_project(code)
    sc = naming.scene_id(scene)
    sh = naming.shot_id(shot)
    if sc not in data["scenes"]:
        raise ProjectError(f"{code} {sc} does not exist; run new-scene first")
    if not isinstance(frames, int) or not 1 <= frames <= 100000:
        raise ProjectError(f"frames must be 1..100000, got {frames!r}")
    folder = paths.project_dir(code) / "scenes" / sc / sh
    if sh in data["scenes"][sc]["shots"] or folder.exists():
        raise ProjectError(f"{code} {sc} {sh} already exists; nothing was changed")
    folder.mkdir(parents=True)
    data["scenes"][sc]["shots"][sh] = {"frame_in": 1, "frame_out": frames, "notes": ""}
    save_project(data)
    note = _twin_project_dir(code) / f"{sh}-Shot-Card.md"
    if (note.exists()):
        # Shot numbers repeat across scenes (SH010 in SC01 and in SC02), so keep one card per scene.
        note = _twin_project_dir(code) / f"{sc}-{sh}-Shot-Card.md"
    state = write_note(note, shot_card_text(code, sc, sh, 1, frames, data["fps"]))
    return {"shot": sh, "folder": str(folder), "note": str(note), "note_state": state}


def shot_dir(code: str, scene, shot) -> Path:
    return paths.project_dir(code) / "scenes" / naming.scene_id(scene) / naming.shot_id(shot)


def next_name(code: str, scene, shot, task: str, version=None, ext: str = "blend") -> dict:
    """The next file name for a task in a shot. Does not create anything."""
    load_project(code)
    folder = shot_dir(code, scene, shot)
    if not folder.is_dir():
        raise ProjectError(f"{folder} does not exist; run new-shot first")
    try:
        name, ver = naming.next_shot_file(folder, code, scene, shot, task, ext, version)
    except (ValueError, FileExistsError) as exc:
        raise ProjectError(str(exc))
    return {"name": name, "version": ver, "path": str(folder / name)}
