"""Facial expressions: named looks for brows, upper and lower lids, pupils, gaze and mouth. Pure Python, tested.

    python -m bfs.expressions list
    python -m bfs.expressions sheet --character main:minecraft --map main:minecraft --name <new folder name>

An expression (data\\expressions, bs.expression.v1) sets only the channels it needs; anything else stays as the mood
leaves it. A take uses them on a time line: "expressions": [{"t": 0, "id": "calm-closed"}, {"t": 3.6, "id":
"focused", "ease_s": 0.25}]. The sheet renders every expression close up on the character and checks that eyes meant
to be open show their pupils and shut eyes are fully covered; a person must still judge whether each one reads well.
"""

import argparse
import json
import sys
from pathlib import Path

from . import blender_run, lids, paths

DATA = Path(__file__).resolve().parents[1] / "data" / "expressions"
SCHEMA = "bs.expression.v1"
CHANNELS = {"lid": (0.0, 1.0), "lid_tilt": (-25.0, 25.0), "lower_lid": (0.0, 1.0), "brow_raise": (-0.12, 0.2),
            "brow_inner_up_deg": (-40.0, 40.0), "mouth": (0.0, 1.0), "round": (0.0, 1.0), "smile": (-1.0, 1.0),
            "pupil": (0.7, 1.3), "look_x": (-1.0, 1.0), "look_y": (-1.0, 1.0)}
SIDED = ("lid", "lid_tilt", "lower_lid", "brow_raise", "brow_inner_up_deg")
# what a track holds when neither the mood nor the expression says anything
REST = {"lid": 0.0, "lid_tilt": 0.0, "lower_lid": 0.0, "brow_raise": 0.0, "brow_inner_up_deg": 0.0, "mouth": 0.0,
        "round": 0.0, "smile": 0.0, "pupil": 1.0, "look_x": 0.0, "look_y": 0.0}
TRACK_NAME = {"lid": "blink"}          # the upper lid is the track the blinks live on
LIMITS = {"pupil_seen": 0.55, "lid_covers": 0.97, "brow_over_pupil": 0.25}


class ExpressionError(ValueError):
    pass


def split(channel) -> tuple:
    """("lid", "L") for "lid_L", ("lid", None) for "lid"."""
    base, side = (channel[:-2], channel[-1]) if channel[-2:] in ("_L", "_R") else (channel, None)
    if base not in CHANNELS or (side and base not in SIDED):
        raise ExpressionError(f"unknown face channel {channel!r}; have {', '.join(CHANNELS)} (and _L, _R for "
                              f"{', '.join(SIDED)})")
    return base, side


def validate(data) -> dict:
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        raise ExpressionError(f"schema must be {SCHEMA}")
    for key in ("id", "title", "use_for", "face"):
        if key not in data:
            raise ExpressionError(f"{data.get('id', '?')}: missing {key}")
    for channel, value in data["face"].items():
        low, high = CHANNELS[split(channel)[0]]
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
            raise ExpressionError(f"{data['id']}: {channel} is {low:g} to {high:g}, got {value!r}")
    return data


def load_all(folder=None) -> dict:
    out = {}
    for path in sorted(Path(folder or DATA).glob("*.json")):
        data = validate(json.loads(path.read_text(encoding="utf-8")))
        if data["id"] != path.stem:
            raise ExpressionError(f"{path.name}: the id must be the file name")
        out[data["id"]] = data
    if not out:
        raise ExpressionError(f"no expressions in {folder or DATA}")
    return out


def check_timeline(line, known, seconds=None) -> list:
    last = -1.0
    for n, entry in enumerate(line):
        t = entry.get("t")
        if isinstance(t, bool) or not isinstance(t, (int, float)) or t < 0 or t <= last or (seconds and t > seconds):
            raise ExpressionError(f"expression {n}: times rise from 0 and stay inside the film, got {t!r}")
        last = t
        if entry.get("id") not in known:
            raise ExpressionError(f"there is no expression {entry.get('id')!r}; have {', '.join(sorted(known))}")
        if not 0.02 <= entry.get("ease_s", 0.18) <= 3.0 or not 0.0 <= entry.get("strength", 1.0) <= 1.0:
            raise ExpressionError(f"expression {n}: ease_s is 0.02 to 3, strength 0 to 1")
    return line


def apply(track, line, fps, known=None) -> dict:
    """The face track with the expressions of a time line eased in over what the mood does."""
    known = known or load_all()
    check_timeline(line, known)
    if not line:
        return track
    count = track["frames"]
    used = {split(c) for e in line for c in known[e["id"]]["face"]}
    sided = {base for base, side in used if side}
    names = {}
    for base in {b for b, _ in used}:
        for side in (("L", "R") if base in sided else (None,)):
            names[(base, side)] = TRACK_NAME.get(base, base) + (f"_{side}" if side else "")
    plain = lambda base: list(track.get(TRACK_NAME.get(base, base), [REST[base]] * count))
    out = dict(track)
    for (base, side), name in names.items():
        mood = plain(base)

        def target(entry, f):
            if entry is None:
                return mood[f]
            face = known[entry["id"]]["face"]
            value = face.get(f"{base}_{side}") if side else None
            if value is None:
                value = face.get(base)
            if value is None:
                return mood[f]
            return mood[f] + (value - mood[f]) * entry.get("strength", 1.0)

        row = []
        for f in range(count):
            t = f / fps
            now, before = None, None
            for entry in line:
                if entry["t"] <= t + 1e-9:
                    before, now = now, entry
            if now is None:
                row.append(mood[f])
                continue
            k = min(1.0, max(0.0, (t - now["t"]) / now.get("ease_s", 0.18)))
            k = k * k * (3 - 2 * k)
            value = target(before, f) + (target(now, f) - target(before, f)) * k
            row.append(round(value, 5))
        out[name] = row
    for base in ("lid_tilt", "lower_lid"):
        out.setdefault(base, [0.0] * count)
    return out


def sheet_track(known) -> tuple:
    """One frame per expression: (ids, track) to pose a character with."""
    ids = sorted(known)
    count = len(ids)
    track = {"frames": count, "fps": 24, "glow": [1.0] * count}
    for base in CHANNELS:
        for side in ((None, "L", "R") if base in SIDED else (None,)):
            name = TRACK_NAME.get(base, base) + (f"_{side}" if side else "")
            values = []
            for ident in ids:
                face = known[ident]["face"]
                value = face.get(f"{base}_{side}") if side else None
                values.append(face.get(base, REST[base]) if value is None else value)
            track[name] = values
    return ids, track


def _share(area, cover):
    w = max(0.0, min(area[2], cover[2]) - max(area[0], cover[0]))
    h = max(0.0, min(area[3], cover[3]) - max(area[1], cover[1]))
    return w * h / max(1e-12, (area[2] - area[0]) * (area[3] - area[1]))


def judge_pose(expression, eyes, limits=None) -> list:
    """Faults of one posed expression. eyes: {side: {eye, pupil, lid?, lower?, brow?, depth}} boxes [x0, z0, x1, z1]."""
    n, face, faults = limits or LIMITS, expression["face"], []
    for side, eye in sorted(eyes.items()):
        shut = max(face.get(f"lid_{side}", face.get("lid", 0.0)), 0.0) >= 0.99
        where = f"{expression['id']}, eye {side}"
        lid = eye.get("lid") if eye.get("depth", {}).get("lid", 9.0) < eye.get("depth", {}).get("pupil", -9.0) else None
        lower = eye.get("lower") if eye.get("depth", {}).get("lower", 9.0) < eye.get("depth", {}).get(
            "pupil", -9.0) else None
        if shut:
            if not lid or _share(eye["eye"], lid) < n["lid_covers"]:
                faults.append(f"{where}: meant shut but the eye still shows")
            continue
        upper = _share(eye["pupil"], lid) if lid else 0.0
        if lid and eye.get("lid_edge"):             # a slanted lid hides less than the box around it says
            upper = lids.covered_share(eye["pupil"], *eye["lid_edge"], eye["lid_top"])
        hidden = upper + (_share(eye["pupil"], lower) if lower else 0.0)
        squeezed = max(face.get(f"lid_{side}", face.get("lid", 0.0)), 0.0) + 0.55 * face.get(
            f"lower_lid_{side}", face.get("lower_lid", 0.0))
        if squeezed < 0.75 and 1.0 - min(1.0, hidden) < n["pupil_seen"]:
            faults.append(f"{where}: only {1.0 - min(1.0, hidden):.2f} of the pupil shows")
        if eye.get("brow") and _share(eye["pupil"], eye["brow"]) > n["brow_over_pupil"]:
            faults.append(f"{where}: the brow sits over the pupil")
    return faults


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.expressions")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    s = sub.add_parser("sheet")
    s.add_argument("--character", default="main:minecraft")
    s.add_argument("--map", default="main:minecraft")
    s.add_argument("--name", required=True, help="a new folder name under renders\\_checks")
    args = ap.parse_args(argv)
    try:
        known = load_all()
        if args.command == "list":
            for ident, data in known.items():
                print(f"{ident:<12} {data['title']:<20} {data['use_for']}")
            return 0
        folder = paths.repo_root() / "renders" / "_checks" / args.name
        if folder.exists():
            raise ExpressionError(f"{folder} exists: give a new --name")
        result = blender_run.run(paths.repo_root() / "bfs" / "blender" / "expression_sheet.py",
                                 ["--blend", args.character, "--map", args.map, "--out", str(folder)], timeout=900)
        if not result.ok:
            raise ExpressionError(blender_run.log_tail(result.log_path))
        report = json.loads((folder / "report.json").read_text(encoding="utf-8"))
        from . import cinematic
        pictures = [(known[i]["title"], folder / f"{i}.png") for i in report["ids"]]
        out = cinematic.sheet(pictures, folder / "sheet.png", columns=4, size=(480, 300))
        print(json.dumps({"sheet": str(out), "faults": report["faults"], "ok": not report["faults"]}, indent=2))
        return 0 if not report["faults"] else 1
    except (ExpressionError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
