"""The shot loop in commands: what to render, which cuts, the checks per take, what failed, swap a take, make the film.

    python -m bfs.shotloop render-missing --segments <segments.json> [--shots 30,34] [--preset final]
    python -m bfs.shotloop cuts           --segments <segments.json>                 first film frame of every camera shot
    python -m bfs.shotloop check-takes    --segments <segments.json> --out projects\\<CODE>\\check\\takes_NNN
                                          [--accepted <accepted.json>]               the standards gate on every take
    python -m bfs.shotloop failures       --segments <segments.json> --reports <folder>   every failed rule by shot
    python -m bfs.shotloop swap           --segments <segments.json> --shot 14 --take <take.json> [--take-first 1]
                                          --out projects\\<CODE>\\segments_new.json
    python -m bfs.shotloop film           --segments <segments.json> --frames 740 [--black 731:740] --audio <wav>
                                          [--edit <edit.json>] --name REMS_remake [--phone]
                                          joins the frames, adds the edit, names the next free version, and makes a
                                          small copy for a phone

Everything writes new files only. "film" never overwrites: it takes the next free version number of --name.
"""

import argparse
import json
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import deliver, paths, saveguard, take as takes

SCHEMA = "bs.segments.v1"


class LoopError(ValueError):
    pass


def load_segments(path) -> list:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA or not isinstance(data.get("segments"), list):
        raise LoopError(f"{path}: schema must be {SCHEMA}")
    return data["segments"]


def needed(segment) -> list:
    """The take frames a segment uses."""
    first = segment.get("take_first", 1)
    return list(range(first, first + segment["film_last"] - segment["film_first"] + 1))


def folders(segment, resolve=None):
    """(final folder, check folder) of a segment's take."""
    names = (resolve or (lambda s: takes.names(takes.load(s["take"]))))(segment)
    return Path(names["frames"]("final")), Path(names["frames"]("check"))


def missing(segment, resolve=None) -> list:
    """Take frames not yet rendered in either the final or the check folder."""
    final, check = folders(segment, resolve)
    have = lambda folder, k: (folder / f"frame_{k:04d}.jpg").is_file()
    return [k for k in needed(segment) if not (have(final, k) or have(check, k))]


def cut_frames(segments, cuts_of) -> list:
    """Film frames where a camera shot starts: each segment's first, and the cuts inside its take."""
    out = set()
    for s in segments:
        out.add(s["film_first"])
        if not s.get("take"):
            continue
        first = s.get("take_first", 1)
        last = first + s["film_last"] - s["film_first"]
        for c in cuts_of(s["take"]):
            if first < c <= last:
                out.add(s["film_first"] + c - first)
    return sorted(out)


def swap(segments, shot, take, take_first=1) -> list:
    """A copy of the segments where the segment holding `shot` uses another take."""
    made, hit = [], False
    for s in segments:
        s = dict(s)
        if shot in s.get("shots", []):
            if len(s["shots"]) != 1:
                raise LoopError(f"shot {shot} shares a segment with {s['shots']}: split it first")
            s.update(take=take, take_first=take_first)
            s.pop("score", None)
            hit = True
        made.append(s)
    if not hit:
        raise LoopError(f"no segment holds shot {shot}")
    return made


def next_version(name, folder: Path) -> int:
    top = 0
    for path in Path(folder).glob(f"{name}_v*.mp4"):
        match = re.match(rf"^{re.escape(name)}_v(\d{{3}})", path.name)
        if match:
            top = max(top, int(match[1]))
    return top + 1


def run_module(*args, timeout=3600):
    done = subprocess.run([sys.executable, "-m", *args], cwd=paths.repo_root(), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout, stdin=subprocess.DEVNULL)
    return done.returncode, done.stdout + done.stderr


def render_missing(segments, shots=(), preset="final", log=print) -> int:
    failed = 0
    for s in segments:
        if not s.get("take") or (shots and not set(shots) & set(s.get("shots", []))):
            continue
        todo = missing(s)
        if not todo:
            log(f"shots {s.get('shots')}: all frames are there")
            continue
        code, text = run_module("bfs.take", "render", "--take", s["take"], "--preset", preset, "--frames",
                                ",".join(map(str, todo)))
        failed += bool(code)
        log(f"shots {s.get('shots')}: rendered {len(todo)} frames, exit {code} {text.strip().splitlines()[-1][-120:] if text.strip() else ''}")
    return failed


def check_takes(segments, out: Path, accepted=None, log=print) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    todo, seen = [], set()
    for s in segments:
        take = s.get("take")
        if not take or take in seen:
            continue
        seen.add(take)
        report = out / f"{Path(take).stem}.json"
        if report.exists():
            continue
        command = ["bfs.standard", "check", "--take", take, "--out", str(report)]
        if accepted:
            command += ["--accepted", str(accepted)]
        for key in ("hand", "floor", "layout", "angles"):
            if s.get(key) is not None:
                command += [f"--{key}", str(s[key])]
        todo.append((take, command))

    def one(item):
        take, command = item
        code, text = run_module(*command, timeout=2400)
        log(f"{Path(take).stem}: exit {code}")
        return Path(take).stem, code

    with ThreadPoolExecutor(max_workers=2) as pool:
        return dict(pool.map(one, todo))


def failures(segments, reports: Path) -> list:
    rows = []
    for s in segments:
        if not s.get("take"):
            continue
        report = reports / f"{Path(s['take']).stem}.json"
        if not report.is_file():
            rows.append((s.get("shots"), "no report", []))
            continue
        for rule in json.loads(report.read_text(encoding="utf-8"))["rules"]:
            if rule["status"] == "fail":
                rows.append((s.get("shots"), rule["id"], rule.get("why", [])[:4]))
    return rows


def film(segments_file, frames, audio, name, black=(), edit=None, phone=False, log=print) -> dict:
    root = paths.repo_root()
    renders = root / "renders"
    version = next_version(name, renders)
    stem = f"{name}_v{version:03d}"
    home = Path(segments_file).resolve().parent
    reel = home / f"reel_{stem}.json"
    command = ["bfs.reel", "plan", "--segments", str(segments_file), "--frames", str(frames), "--audio", str(audio),
               "--out", str(reel)]
    for span in black:
        command += ["--black", span]
    code, text = run_module(*command)
    if code:
        raise LoopError(f"reel plan failed: {text[-800:]}")
    joined = renders / (f"{stem}_cut.mp4" if edit else f"{stem}.mp4")
    code, text = run_module("bfs.reel", "assemble", "--reel", str(reel), "--preset", "final", "--out", str(joined))
    if code:
        raise LoopError(f"reel assemble failed: {text[-800:]}")
    final = renders / f"{stem}.mp4"
    if edit:
        code, text = run_module("bfs.editfx", "apply", "--video", str(joined), "--edit", str(edit), "--out", str(final))
        if code:
            raise LoopError(f"edit failed: {text[-800:]}")
    result = {"film": str(final), "reel": str(reel), "version": version}
    if phone:
        small = renders / f"{stem}_phone.mp4"
        done = subprocess.run([str(deliver.FFMPEG), "-v", "error", "-n", "-i", str(final), "-c:v", "libx264", "-preset", "slow",
                               "-crf", "21", "-maxrate", "8M", "-bufsize", "16M", "-pix_fmt", "yuv420p", "-c:a", "copy",
                               "-movflags", "+faststart", str(small)], capture_output=True, text=True, timeout=1800,
                              stdin=subprocess.DEVNULL)
        if done.returncode:
            raise LoopError(f"phone copy failed: {done.stderr[-400:]}")
        result["phone"] = str(small)
    log(f"made {final.name}; the reel pieces under renders\\_reel can be removed with bfs.tidy")
    return result


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m bfs.shotloop")
    parser.add_argument("command", choices=("render-missing", "cuts", "check-takes", "failures", "swap", "film"))
    parser.add_argument("--segments", required=True)
    parser.add_argument("--shots", default="")
    parser.add_argument("--preset", default="final")
    parser.add_argument("--out")
    parser.add_argument("--accepted")
    parser.add_argument("--reports")
    parser.add_argument("--shot", type=int)
    parser.add_argument("--take")
    parser.add_argument("--take-first", type=int, default=1)
    parser.add_argument("--frames", type=int)
    parser.add_argument("--black", action="append", default=[])
    parser.add_argument("--audio")
    parser.add_argument("--edit")
    parser.add_argument("--name")
    parser.add_argument("--phone", action="store_true")
    args = parser.parse_args(argv)
    try:
        segments = load_segments(args.segments)
        if args.command == "render-missing":
            return 1 if render_missing(segments, [int(v) for v in args.shots.split(",") if v], args.preset) else 0
        if args.command == "cuts":
            print(",".join(str(c) for c in cut_frames(segments, lambda t: takes.cuts(takes.load(t)))))
            return 0
        if args.command == "check-takes":
            if not args.out:
                raise LoopError("check-takes needs --out")
            done = check_takes(segments, Path(args.out).resolve(), args.accepted)
            return 1 if any(done.values()) else 0
        if args.command == "failures":
            if not args.reports:
                raise LoopError("failures needs --reports")
            for shots, rule, why in failures(segments, Path(args.reports)):
                print(f"shot {shots}: {rule}")
                for line in why:
                    print("    ", line[:200])
            return 0
        if args.command == "swap":
            if args.shot is None or not args.take or not args.out:
                raise LoopError("swap needs --shot, --take and --out")
            made = swap(segments, args.shot, args.take, args.take_first)
            saveguard.prepare_write(Path(args.out).resolve()).write_text(
                json.dumps({"schema": SCHEMA, "segments": made}, indent=1), encoding="utf-8")
            print(json.dumps({"out": args.out, "shot": args.shot, "take": args.take}))
            return 0
        if not (args.frames and args.audio and args.name):
            raise LoopError("film needs --frames, --audio and --name")
        print(json.dumps(film(args.segments, args.frames, args.audio, args.name, args.black, args.edit, args.phone)))
        return 0
    except (LoopError, takes.TakeError, OSError, ValueError, saveguard.SaveGuardError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
