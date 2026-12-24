"""Check a Blender Studio handoff: handoff/shotlist.csv and, if present, handoff/handoff.json. Standard library only.

Usage:
  python check_shotlist.py <project-folder>            e.g. projects\\IKF   (reads handoff\\shotlist.csv and handoff.json)
  python check_shotlist.py <project-folder> --json

The header is the one python -m bfs handoff writes:
  shot, scene, frame_in, frame_out, fps, render_mp4, vo_files, sfx_cues, notes
File lists are semicolon separated and relative to the project folder.

Failures: wrong header; a bad scene or shot id (SC01, SH010 in steps of 10); a repeated shot; frame_in below 1 or above
frame_out; a non-whole fps; a file that is named wrongly for its shot; a file that is listed but not on disk;
handoff.json that is not schema bfs.handoff.v1 or disagrees with the csv on the shots.
Warnings: a shot with no render, no voice or no sound cue (the editor may still want it that way).

The check reads names and files. It does not play the render or hear the audio.
Exit codes: 0 pass (warnings allowed), 1 fail, 2 usage error.
"""
import argparse
import csv
import json
import re
import sys
from pathlib import Path

HEADER = ["shot", "scene", "frame_in", "frame_out", "fps", "render_mp4", "vo_files", "sfx_cues", "notes"]
SCHEMA = "bfs.handoff.v1"
SCENE_RX = re.compile(r"^SC\d{2}$")
SHOT_RX = re.compile(r"^SH\d{3}$")


def whole(text):
    try:
        return int(text)
    except (TypeError, ValueError):
        return None


def split_files(text):
    return [p for p in (text or "").split(";") if p.strip()]


def check_rows(rows, code, root=None):
    """rows: list of dicts keyed by HEADER. Returns (failures, warnings)."""
    fails, warns = [], []
    seen = set()
    for n, row in enumerate(rows, 2):
        tag = f"row {n}"
        shot, scene = row["shot"], row["scene"]
        if not SHOT_RX.match(shot) or int(shot[2:]) % 10 != 0 or int(shot[2:]) == 0:
            fails.append(f"{tag}: shot '{shot}' must be SH plus three digits in steps of 10, such as SH010")
        if not SCENE_RX.match(scene):
            fails.append(f"{tag}: scene '{scene}' must be SC plus two digits, such as SC01")
        key = (scene, shot)
        if key in seen:
            fails.append(f"{tag}: {scene} {shot} is listed twice")
        seen.add(key)
        fin, fout, fps = whole(row["frame_in"]), whole(row["frame_out"]), whole(row["fps"])
        if fin is None or fout is None or fin < 1 or fin > fout:
            fails.append(f"{tag}: frame_in and frame_out must be whole numbers with 1 <= frame_in <= frame_out")
        if fps is None or fps < 1:
            fails.append(f"{tag}: fps must be a whole number")
        prefix = f"{code}_{scene}_{shot}"
        render = row["render_mp4"].strip()
        if render:
            if not re.fullmatch(rf"renders/{re.escape(prefix)}_render_v\d{{3}}\.mp4", render):
                fails.append(f"{tag}: render_mp4 '{render}' does not match renders/{prefix}_render_vNNN.mp4")
        else:
            warns.append(f"{tag}: {shot} has no render")
        vo = split_files(row["vo_files"])
        sfx = split_files(row["sfx_cues"])
        for f in vo:
            if not re.fullmatch(rf"audio/vo/{re.escape(prefix)}_vo_\d{{3}}\.wav", f):
                fails.append(f"{tag}: voice file '{f}' does not match audio/vo/{prefix}_vo_NNN.wav")
        for f in sfx:
            if not re.fullmatch(rf"audio/sfx/{re.escape(prefix)}_sfx_\d{{3}}_[a-z0-9-]+\.wav", f):
                fails.append(f"{tag}: sound cue '{f}' does not match audio/sfx/{prefix}_sfx_NNN_slug.wav")
        if not vo:
            warns.append(f"{tag}: {shot} has no voice line")
        if not sfx:
            warns.append(f"{tag}: {shot} has no sound cue")
        if root is not None:
            for f in ([render] if render else []) + vo + sfx:
                if not (root / f).is_file():
                    fails.append(f"{tag}: '{f}' is listed but not on disk")
    return fails, warns


def check_project(root):
    root = Path(root)
    fails, warns = [], []
    csv_path = root / "handoff" / "shotlist.csv"
    if not csv_path.is_file():
        return [f"{csv_path} not found: run python -m bfs handoff --project CODE"], warns, 0
    with open(csv_path, newline="", encoding="utf-8") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header != HEADER:
            return [f"header must be {','.join(HEADER)}, found {header}"], warns, 0
        rows = [dict(zip(HEADER, r)) for r in reader if r]
    for n, r in enumerate(rows, 2):
        if len(r) != len(HEADER):
            fails.append(f"row {n}: wrong number of columns")
    if not rows:
        fails.append("the shot list has no rows")
    f, w = check_rows(rows, root.name, root)
    fails += f
    warns += w
    json_path = root / "handoff" / "handoff.json"
    if json_path.is_file():
        try:
            doc = json.loads(json_path.read_text(encoding="utf-8"))
        except ValueError as exc:
            fails.append(f"handoff.json is not valid JSON: {exc}")
        else:
            if doc.get("schema") != SCHEMA:
                fails.append(f"handoff.json schema must be {SCHEMA}")
            if doc.get("project", {}).get("code") != root.name:
                fails.append(f"handoff.json project code is not {root.name}")
            ids = [(s.get("scene"), s.get("shot")) for s in doc.get("shots", [])]
            if ids != [(r["scene"], r["shot"]) for r in rows]:
                fails.append("handoff.json and shotlist.csv list different shots")
    else:
        warns.append("handoff.json not found")
    return fails, warns, len(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("project", help="project folder, for example projects\\IKF (its name is the project code)")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    if not Path(args.project).is_dir():
        print(f"error: {args.project} is not a folder", file=sys.stderr)
        return 2
    fails, warns, count = check_project(args.project)
    if args.json:
        print(json.dumps({"overall": "fail" if fails else "pass", "shots": count, "failures": fails, "warnings": warns}, indent=2))
    else:
        print(("FAIL" if fails else "PASS") + f"  {count} shots")
        for f in fails:
            print("  fail   " + f)
        for w in warns:
            print("  warn   " + w)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
