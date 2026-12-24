"""Free disk space from the studio's own leftovers, safely: a plan first, then exactly that plan.

    python -m bfs.tidy plan --keep-segments projects\\REMS\\segments_film_v019.json [--keep-segments ...]
                            --names REMS_remake,REMS_clip_choke --codes REMA,REMB,REMC,REMK,REMT
                            --out projects\\_logs\\tidy_plan_NNN.json
    python -m bfs.tidy apply --plan projects\\_logs\\tidy_plan_NNN.json --yes

What a plan can list (all of it can be made again from takes and scripts):
  reel pieces      every folder in renders\\_reel (made by bfs.reel assemble; the joined film is kept)
  old films        renders\\<name>_vNNN.mp4 and its _cut / _phone files, for the --names given, except the newest
                   version of each name (and its _phone copy)
  frames           renders\\<CODE>_SC02_SH010_<preview|check|final>_vNNN for the --codes given, unless a --keep-segments
                   file uses that take (then its check and final frames stay, so the film can be joined again)
Nothing else is ever listed: not projects, library, check pictures or other films. "apply" refuses without --yes,
deletes only paths on the plan that are still inside renders\\, and writes what it removed to projects\\_logs.
"""

import argparse
import json
import re
import shutil
import sys
import time
from pathlib import Path

from . import paths

SCHEMA = "bs.tidy-plan.v1"
FILM = re.compile(r"^(?P<name>.+)_v(?P<n>\d{3})(?P<kind>_cut|_phone)?\.mp4$")
FRAMES = re.compile(r"^(?P<code>[A-Z]+)_SC02_SH010_(?P<preset>preview|check|final)_v(?P<n>\d{3})$")
TAKE = re.compile(r"^(?P<code>[A-Z]+)_take_v(?P<n>\d{3})\.json$")


class TidyError(ValueError):
    pass


def size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    total = 0
    for item in path.rglob("*"):
        try:
            if item.is_file() and not item.is_symlink():
                total += item.stat().st_size
        except OSError:
            pass
    return total


def used_takes(segment_files) -> set:
    """{(code, version)} of every take named in the segment files."""
    used = set()
    for file in segment_files:
        data = json.loads(Path(file).read_text(encoding="utf-8"))
        for segment in data.get("segments", []):
            match = TAKE.match(Path(segment.get("take") or "").name)
            if match:
                used.add((match["code"], int(match["n"])))
    return used


def old_films(names, renders: Path) -> list:
    """Films of the given names that a newer version replaced, with their cut and phone files."""
    families = {}
    for path in renders.glob("*.mp4"):
        match = FILM.match(path.name)
        if match and match["name"] in names:
            families.setdefault(match["name"], []).append((int(match["n"]), match["kind"] or "", path))
    out = []
    for name, rows in families.items():
        newest = max(n for n, kind, _ in rows if kind == "")
        for n, kind, path in rows:
            if kind == "_cut" or n < newest:
                out.append(path)
    return sorted(out)


def plan(root: Path, keep_segments=(), names=(), codes=(), reel_pieces=True) -> dict:
    renders = root / "renders"
    if not renders.is_dir():
        raise TidyError(f"no renders folder at {renders}")
    keep = used_takes(keep_segments)
    items = []

    def add(kind, path, why):
        items.append({"kind": kind, "path": str(path.relative_to(root)), "bytes": size_of(path), "why": why})

    if reel_pieces and (renders / "_reel").is_dir():
        for folder in sorted((renders / "_reel").iterdir()):
            if folder.is_dir() and not folder.is_symlink():
                add("reel pieces", folder, "made again by bfs.reel assemble")
    for path in old_films(set(names), renders):
        add("old film", path, "a newer version of the same film exists")
    for folder in sorted(renders.iterdir()):
        match = FRAMES.match(folder.name)
        if not (folder.is_dir() and not folder.is_symlink() and match and match["code"] in set(codes)):
            continue
        used = (match["code"], int(match["n"])) in keep
        if used and match["preset"] != "preview":
            continue
        add("frames", folder, "preview pictures are small to make again" if used else "no kept film uses this take")
    return {"schema": SCHEMA, "root": str(root), "keep_takes": sorted(f"{c}_v{n:03d}" for c, n in keep),
            "items": items, "bytes": sum(i["bytes"] for i in items)}


def apply(plan_data: dict, root: Path, yes: bool, log=print) -> dict:
    if not yes:
        raise TidyError("apply needs --yes: it deletes the listed files for good")
    if plan_data.get("schema") != SCHEMA:
        raise TidyError(f"not a {SCHEMA} plan")
    renders = (root / "renders").resolve()
    removed, skipped = [], []
    for item in plan_data["items"]:
        path = (root / item["path"]).resolve()
        if renders not in path.parents or not path.exists() or path.is_symlink():
            skipped.append({"path": item["path"], "why": "outside renders, gone or a link"})
            continue
        gained = size_of(path)
        shutil.rmtree(path) if path.is_dir() else path.unlink()
        removed.append({"path": item["path"], "bytes": gained})
    result = {"removed": len(removed), "freed_bytes": sum(r["bytes"] for r in removed), "skipped": skipped, "list": removed}
    folder = root / "projects" / "_logs"
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    (folder / f"tidy_done_{stamp}.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


def summary(plan_data: dict) -> str:
    by = {}
    for item in plan_data["items"]:
        row = by.setdefault(item["kind"], [0, 0])
        row[0] += 1
        row[1] += item["bytes"]
    lines = [f"  {kind:<12} {n:>4} entries  {size / 1e9:7.2f} GB" for kind, (n, size) in sorted(by.items())]
    return "\n".join(lines + [f"  {'total':<12} {len(plan_data['items']):>4} entries  {plan_data['bytes'] / 1e9:7.2f} GB"])


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bfs.tidy")
    parser.add_argument("command", choices=("plan", "apply"))
    parser.add_argument("--keep-segments", action="append", default=[])
    parser.add_argument("--names", default="")
    parser.add_argument("--codes", default="")
    parser.add_argument("--no-reel", action="store_true")
    parser.add_argument("--out")
    parser.add_argument("--plan")
    parser.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    root = paths.repo_root()
    try:
        if args.command == "plan":
            data = plan(root, args.keep_segments, [n for n in args.names.split(",") if n],
                        [c for c in args.codes.split(",") if c], not args.no_reel)
            if args.out:
                target = Path(args.out).resolve()
                if (root / "projects").resolve() not in target.parents or target.exists():
                    raise TidyError("--out is a new file under projects\\")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(json.dumps(data, indent=1), encoding="utf-8")
            print(summary(data))
            return 0
        if not args.plan:
            raise TidyError("apply needs --plan")
        result = apply(json.loads(Path(args.plan).read_text(encoding="utf-8")), root, args.yes)
        print(json.dumps({k: v for k, v in result.items() if k != "list"}))
        return 0
    except (TidyError, OSError, ValueError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
