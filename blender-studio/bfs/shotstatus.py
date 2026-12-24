"""The status board: for every segment of a film, what exists on disk and what is the next thing to do.

    python -m bfs.shotstatus --segments <segments.json> [--shots 14,15] [--diff <shotdiff.json>] [--reports <gate folder>]

One line per segment: its take and version, whether the scene is built, how many of the frames it uses are rendered
(final or check) and how many of those are older than the scene file (possibly stale), the newest clip-check report for that take (exit code, faults, how many the camera is not blocked on),
the standards gate report if --reports is given, the shot-diff score if --diff is given, and the next thing to do. Nothing is run and nothing is changed: it only
reads files. A fact that could not be found is shown as "?", never as good. The result is written to
projects\\_logs\\status\\.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

from . import paths, take as takes
from .shotloop import LoopError, load_segments, needed

TAKE_NAME = re.compile(r"^(?P<code>[A-Z]{3,5})_take_v(?P<version>\d+)(?:_\d+)?$")


def absolute(path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else paths.repo_root() / path


def take_id(take) -> tuple:
    """("REMA", 336) from a take file name, or (None, None)."""
    match = TAKE_NAME.match(Path(take).stem)
    return (match["code"], int(match["version"])) if match else (None, None)


def newer_takes(take) -> list:
    """Take versions of the same project on disk that are newer than this one, oldest first. Only information: take
    numbers run across a whole project (many shots), so a higher number is not a newer version of this shot."""
    code, version = take_id(take)
    if code is None:
        return []
    found = []
    for other in absolute(take).parent.glob(f"{code}_take_v*.json"):
        other_code, other_version = take_id(other)
        if other_code == code and other_version > version:
            found.append(other_version)
    return sorted(set(found))


def latest_clip_report(take):
    """The newest clip-check report file for this take's version number, or None."""
    match = TAKE_NAME.match(Path(take).stem)
    if not match:
        return None
    digits = match["version"]                       # as written in the file name (v001 or v336)
    folder = absolute(take).parent.parent / "check"
    mine = [p for p in folder.glob(f"clip_v{digits}*.json") if re.fullmatch(rf"clip_v{digits}(?:_\w+)?", p.stem)]
    return max(mine, key=lambda p: p.stat().st_mtime) if mine else None


def read_json(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def clip_facts(path) -> dict:
    report = read_json(path) if path else None
    if not isinstance(report, dict):
        return {"report": None}
    faults = report.get("faults", [])
    seen = report.get("clipping_seen") or {}
    return {"report": Path(path).name, "exit": report.get("exit"), "faults": len(faults), "not_run": len(report.get("not_run", [])),
            "camera_not_blocked": seen.get("seen"), "camera_blocked": seen.get("hidden")}


def gate_facts(reports, take) -> dict:
    if not reports:
        return {}
    path = Path(reports) / f"{Path(take).stem}.json"
    report = read_json(path) if path.is_file() else None
    if not isinstance(report, dict):
        return {"gate": "no report"}
    failed = [r.get("id") for r in report.get("rules", []) if r.get("status") == "fail"]
    return {"gate": f"{len(failed)} failed" if failed else "no rule failed", "gate_failed": failed[:6]}


def default_resolve(segment):
    return takes.names(takes.load(segment["take"]))


def rendered(segment, resolve) -> tuple:
    """(rendered, needed) take frames, final or check."""
    names = resolve(segment)
    final, check = Path(names["frames"]("final")), Path(names["frames"]("check"))
    wanted = needed(segment)
    have = [k for k in wanted if (final / f"frame_{k:04d}.jpg").is_file() or (check / f"frame_{k:04d}.jpg").is_file()]
    return len(have), len(wanted)


def stale_frames(segment, resolve) -> int:
    """How many rendered frames of the segment are older than its scene file: the scene was rebuilt after they were
    rendered, so they may show an earlier version. A flag to look at, not proof."""
    names = resolve(segment)
    scene = Path(names["scene"])
    if not scene.is_file():
        return 0
    built = scene.stat().st_mtime
    final, check = Path(names["frames"]("final")), Path(names["frames"]("check"))
    old = 0
    for k in needed(segment):
        for folder in (final, check):
            picture = folder / f"frame_{k:04d}.jpg"
            if picture.is_file():
                old += picture.stat().st_mtime < built
                break
    return old


def next_steps(row) -> list:
    todo = []
    if row.get("black"):
        return todo
    if not row.get("take"):
        return ["no take: this part has no take yet"]
    if row.get("scene") is False:
        todo.append("build the take (no scene file)")
    if row.get("rendered") is not None and row["rendered"][0] < row["rendered"][1]:
        todo.append(f"render {row['rendered'][1] - row['rendered'][0]} frames")
    if row.get("stale"):
        todo.append(f"{row['stale']} frames are older than the scene (possibly stale)")
    clip = row.get("clip", {})
    if clip.get("report") is None:
        todo.append("not clip-checked")
    elif clip.get("exit") == 1:
        todo.append(f"clip check: {clip.get('faults')} faults")
    elif clip.get("exit") == 2:
        todo.append("clip check: something was not run")
    if row.get("gate") not in (None, "no rule failed"):
        todo.append(f"standards gate: {row['gate']}")
    if row.get("note_flag"):
        todo.append("its own note says it is not ready")
    return todo


def row_for(index, segment, resolve=default_resolve, reports=None, diff_rows=None) -> dict:
    row = {"segment": index, "shots": segment.get("shots", []), "film_first": segment["film_first"],
           "film_last": segment["film_last"], "take": segment.get("take"), "black": bool(segment.get("black"))}
    note = str(segment.get("note") or "")
    row["note_flag"] = bool(re.search(r"not ready", note, re.I))
    if segment.get("take"):
        row["take_id"] = "%s v%s" % take_id(segment["take"]) if take_id(segment["take"])[0] else Path(segment["take"]).stem
        try:
            names = resolve(segment)
            row["scene"] = Path(names["scene"]).is_file()
            row["rendered"] = rendered(segment, resolve)
            row["stale"] = stale_frames(segment, resolve)
        except (takes.TakeError, OSError, KeyError):
            row["scene"], row["rendered"], row["stale"] = None, None, None
        row["newer_in_project"] = newer_takes(segment["take"])
        row["clip"] = clip_facts(latest_clip_report(segment["take"]))
        row.update(gate_facts(reports, segment["take"]))
    if diff_rows is not None:
        match = next((d for d in diff_rows if d.get("segment") == index), None)
        row["diff"] = {"score": match.get("score"), "verdict": match.get("verdict")} if match else None
    row["next"] = next_steps(row)
    return row


def table(rows) -> str:
    lines = [f"{'shots':<9} {'film frames':<11} {'take':<10} {'built':<5} {'frames':<7} {'clip':<22} {'diff':<12} next"]
    for r in rows:
        if r.get("black"):
            lines.append(f"{','.join(map(str, r['shots'])) or '-':<9} {r['film_first']}-{r['film_last']:<8} black")
            continue
        clip = r.get("clip", {})
        clip_text = "?" if clip.get("report") is None else f"exit {clip.get('exit')}, {clip.get('faults')} faults"
        got = r.get("rendered")
        frames = "?" if not got else f"{got[0]}/{got[1]}"
        built = "?" if r.get("scene") is None else ("yes" if r["scene"] else "NO")
        diff = r.get("diff")
        diff_text = "-" if not diff else f"{diff['score']:.2f} {diff['verdict']}" if diff.get("score") is not None else str(diff.get("verdict"))
        lines.append(f"{','.join(map(str, r['shots']))[:9]:<9} {r['film_first']}-{r['film_last']:<8} {r.get('take_id', '-'):<10} "
                     f"{built:<5} {frames:<7} {clip_text:<22} {diff_text:<12} {'; '.join(r['next']) or 'nothing found'}")
    return "\n".join(lines)


def save(result, stem) -> Path:
    folder = paths.repo_root() / "projects" / "_logs" / "status"
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{stem}_{time.strftime('%H%M%S')}.json"
    out.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return out


def run(segments, shots=(), reports=None, diff=None, resolve=default_resolve) -> list:
    diff_rows = None
    if diff:
        data = read_json(diff)
        if not isinstance(data, dict) or "rows" not in data:
            raise LoopError(f"{diff}: not a shot-diff result")
        diff_rows = data["rows"]
    chosen = [(i, s) for i, s in enumerate(segments) if not shots or set(shots) & set(s.get("shots", []))]
    if not chosen:
        raise LoopError("no segment holds those shots")
    return [row_for(i, s, resolve, reports, diff_rows) for i, s in chosen]


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m bfs.shotstatus")
    parser.add_argument("--segments", required=True)
    parser.add_argument("--shots", default="")
    parser.add_argument("--diff")
    parser.add_argument("--reports")
    args = parser.parse_args(argv)
    try:
        segments = load_segments(args.segments)
        rows = run(segments, {int(v) for v in args.shots.split(",") if v.strip()}, args.reports, args.diff)
        out = save({"schema": "bs.shotstatus.v1", "segments": args.segments, "rows": rows}, Path(args.segments).stem)
    except (LoopError, takes.TakeError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    print(table(rows))
    print(f"\nwritten: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
