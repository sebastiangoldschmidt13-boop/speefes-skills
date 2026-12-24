"""Hand-off to the editor: handoff/shotlist.csv and handoff/handoff.json for one project.

The CSV header is fixed: shot, scene, frame_in, frame_out, fps, render_mp4, vo_files, sfx_cues, notes.
Shots come from project.json; the files on disk fill in the render and the audio columns.
A regenerated file never overwrites the old one: the old one moves to handoff/_archive first.
"""

import csv
import datetime
import json
import re
from pathlib import Path

from . import naming, paths, projects

CSV_HEADER = ["shot", "scene", "frame_in", "frame_out", "fps", "render_mp4", "vo_files", "sfx_cues", "notes"]
SCHEMA = "bfs.handoff.v1"


def _rel(project_root: Path, file: Path) -> str:
    return file.relative_to(project_root).as_posix()


def _latest_render(project_root: Path, code, scene, shot):
    folder = project_root / "renders"
    prefix = naming.shot_prefix(code, scene, shot)
    rx = re.compile(rf"^{re.escape(prefix)}_render_v(?P<version>\d{{3}})\.mp4$")
    best = None
    if folder.is_dir():
        for entry in folder.iterdir():
            m = rx.match(entry.name)
            if m and (best is None or int(m.group("version")) > best[0]):
                best = (int(m.group("version")), entry)
    return best[1] if best else None


def _audio_files(project_root: Path, sub: str, code, scene, shot, kind: str) -> list:
    folder = project_root / "audio" / sub
    prefix = naming.shot_prefix(code, scene, shot)
    out = []
    if folder.is_dir():
        for entry in sorted(folder.iterdir()):
            if entry.suffix.lower() != ".wav":
                continue
            if entry.name.startswith(f"{prefix}_{kind}_"):
                out.append(entry)
    return out


def collect(code: str) -> dict:
    data = projects.load_project(code)
    root = paths.project_dir(code)
    fps = data["fps"]
    shots = []
    for scene_id in sorted(data["scenes"]):
        for shot_id in sorted(data["scenes"][scene_id]["shots"]):
            info = data["scenes"][scene_id]["shots"][shot_id]
            render = _latest_render(root, code, scene_id, shot_id)
            vo = _audio_files(root, "vo", code, scene_id, shot_id, "vo")
            sfx = _audio_files(root, "sfx", code, scene_id, shot_id, "sfx")
            shots.append({
                "shot": shot_id,
                "scene": scene_id,
                "frame_in": info.get("frame_in", 1),
                "frame_out": info.get("frame_out", 1),
                "fps": fps,
                "render_mp4": _rel(root, render) if render else "",
                "vo_files": [_rel(root, f) for f in vo],
                "sfx_cues": [_rel(root, f) for f in sfx],
                "notes": info.get("notes", ""),
            })
    mix_dir = root / "audio" / "mix"
    mixes = [_rel(root, f) for f in sorted(mix_dir.iterdir())] if mix_dir.is_dir() else []
    return {"data": data, "shots": shots, "mix": mixes, "root": root}


def _archive(path: Path) -> None:
    if not path.exists():
        return
    arch = path.parent / "_archive"
    arch.mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path.rename(arch / f"{path.stem}_{stamp}{path.suffix}")


def write_handoff(code: str) -> dict:
    got = collect(code)
    root = got["root"]
    out = root / "handoff"
    out.mkdir(parents=True, exist_ok=True)
    csv_path = out / "shotlist.csv"
    json_path = out / "handoff.json"
    _archive(csv_path)
    _archive(json_path)

    with open(csv_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(CSV_HEADER)
        for s in got["shots"]:
            writer.writerow([
                s["shot"], s["scene"], s["frame_in"], s["frame_out"], s["fps"], s["render_mp4"],
                ";".join(s["vo_files"]), ";".join(s["sfx_cues"]), s["notes"],
            ])
    d = got["data"]
    doc = {
        "schema": SCHEMA,
        "project": {
            "code": d["code"], "title": d["title"], "target": d["target"], "fps": d["fps"],
            "resolution": d["resolution"],
        },
        "generated": datetime.datetime.now().isoformat(timespec="seconds"),
        "shotlist_csv": "handoff/shotlist.csv",
        "shots": got["shots"],
        "audio_mix": got["mix"],
    }
    json_path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return {"shotlist_csv": str(csv_path), "handoff_json": str(json_path), "shots": len(got["shots"])}
