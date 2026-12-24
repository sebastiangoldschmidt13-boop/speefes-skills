"""Join the rendered frames of many takes into one film with its sound: the edit step of a multi-shot film.

    python -m bfs.reel plan --segments <segments.json> [...] --frames 730 [--black 721:730] --audio <wav>
           --out projects\\<...>\\reel_vNNN.json
    python -m bfs.reel status --reel <reel.json> --preset preview|final       what is rendered, and what to run
    python -m bfs.reel assemble --reel <reel.json> --preset preview|final --out renders\\<new>.mp4

Segment files are bs.segments.v1: {"segments": [{"film_first", "film_last", "take", "take_first", "grade"?, "shots"?}]}.
A reel (bs.reel.v1) must give every film frame exactly once: a gap or an overlap is refused, and black frames are only
where the reel says "black". Each segment is graded on its own (its grade, else its take's) into a lossless piece, kept
next to the film in renders\\_reel\\<name>\\ so one shot can be reviewed alone; the pieces are joined and the sound is
brought to the loudness target. Frames must all exist: nothing is held or invented to fill a missing one.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import deliver, grade as grading, paths, saveguard, take as takes

SCHEMA = "bs.reel.v1"
SIZE = (1920, 1080)
BT709 = "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709"


class ReelError(ValueError):
    pass


def span(segment) -> int:
    return segment["film_last"] - segment["film_first"] + 1


def coverage(segments, frames) -> list:
    """Faults in how the segments cover film frames 1..frames."""
    faults, owner = [], {}
    for index, s in enumerate(segments):
        name = f"segment {index + 1} ({s.get('take') or 'black'})"
        first, last = s.get("film_first"), s.get("film_last")
        if not isinstance(first, int) or not isinstance(last, int) or first < 1 or last < first or last > frames:
            faults.append(f"{name}: film frames {first}-{last} are not inside 1-{frames}")
            continue
        if bool(s.get("black")) == bool(s.get("take")):
            faults.append(f"{name}: say either a take or black")
        if s.get("take") and (not isinstance(s.get("take_first", 1), int) or s.get("take_first", 1) < 1):
            faults.append(f"{name}: take_first is a take frame from 1")
        twice = [f for f in range(first, last + 1) if f in owner]
        if twice:
            faults.append(f"{name}: film frames {twice[0]}-{twice[-1]} are already used by segment {owner[twice[0]] + 1}")
        owner.update({f: index for f in range(first, last + 1)})
    run = []
    for f in range(1, frames + 2):
        if f <= frames and f not in owner:
            run.append(f)
        elif run:
            faults.append(f"film frames {run[0]}-{run[-1]} have nothing")
            run = []
    return faults


def plan(segment_files, frames, black=(), audio=None, fps=30) -> dict:
    """A reel from segment files, sorted by film frame; refused unless it covers every frame once."""
    rows = []
    for path in segment_files:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if data.get("schema") != "bs.segments.v1" or not isinstance(data.get("segments"), list):
            raise ReelError(f"{path}: schema must be bs.segments.v1 with segments")
        rows += [{k: s[k] for k in ("film_first", "film_last", "take", "take_first", "grade", "shots") if k in s}
                 for s in data["segments"]]
    for first, last in black:
        rows.append({"film_first": first, "film_last": last, "black": True})
    rows.sort(key=lambda s: (s.get("film_first", 0), s.get("film_last", 0)))
    faults = coverage(rows, frames)
    if faults:
        raise ReelError("the segments do not make a film:\n  " + "\n  ".join(faults))
    return {"schema": SCHEMA, "fps": fps, "size": list(SIZE), "frames": frames, "audio": audio, "segments": rows}


def load(path) -> dict:
    reel = json.loads(Path(path).read_text(encoding="utf-8"))
    if reel.get("schema") != SCHEMA or not reel.get("segments"):
        raise ReelError(f"{path}: schema must be {SCHEMA} with segments")
    faults = coverage(reel["segments"], reel.get("frames", 0))
    if faults:
        raise ReelError("; ".join(faults))
    return reel


def from_take(segment, preset, fps) -> dict:
    """Where a segment's frames are, how many its take has, and its grade."""
    take = takes.load(segment["take"])
    if take["fps"] != fps:
        raise ReelError(f"{segment['take']}: {take['fps']} frames a second, the film has {fps}")
    folders = takes.names(take)["frames"]
    folder = folders(preset)
    if preset == "final" and takes.PRESETS["check"] == takes.PRESETS["final"]:
        # frames rendered one by one go to "check", with the same settings as "final": use them when they hold the span
        first = segment.get("take_first", 1)
        wanted = [f"frame_{f:04d}.jpg" for f in range(first, first + span(segment))]
        if not all((Path(folder) / w).is_file() for w in wanted) and all((Path(folders("check")) / w).is_file() for w in wanted):
            folder = folders("check")
    return {"folder": folder, "count": takes.frame_count(take),
            "grade": segment.get("grade") or take.get("grade", "crisp")}


def facts(reel, preset, resolve=from_take) -> list:
    """Every segment with its folder, grade and missing frames."""
    grades = grading.load()["grades"]
    out = []
    for s in reel["segments"]:
        if s.get("black"):
            out.append(dict(s, missing=[]))
            continue
        got = resolve(s, preset, reel["fps"])
        first = s.get("take_first", 1)
        last = first + span(s) - 1
        if last > got["count"]:
            raise ReelError(f"{s['take']}: the segment needs take frames {first}-{last}, the take has {got['count']}")
        if got["grade"] not in grades:
            raise ReelError(f"{s['take']}: no grade {got['grade']!r}")
        missing = [f for f in range(first, last + 1) if not (Path(got["folder"]) / f"frame_{f:04d}.jpg").is_file()]
        out.append(dict(s, take_first=first, folder=str(got["folder"]), grade=got["grade"], missing=missing))
    return out


def piece_command(ffmpeg, segment, size, fps, out) -> list:
    """One segment as a lossless graded piece."""
    width, height = size
    finish = f"scale={width}:{height}:out_color_matrix=bt709:out_range=tv,format=yuv444p[v]"
    command = [str(ffmpeg), "-n", "-v", "error"]
    if segment.get("black"):
        command += ["-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={fps}"]
        graph = f"[0:v]format=rgb24,{finish}"
    else:
        command += ["-framerate", str(fps), "-start_number", str(segment["take_first"]), "-i",
                    str(Path(segment["folder"]) / "frame_%04d.jpg")]
        chain = grading.chain(grading.load()["grades"][segment["grade"]], fps=fps)
        graph = f"{chain};[out]{takes.SHARPEN},{finish}"
    return command + ["-filter_complex", graph, "-map", "[v]", "-frames:v", str(span(segment)), "-c:v", "libx264",
                      "-qp", "0", "-preset", "veryfast", "-r", str(fps), str(out)]


def join_command(ffmpeg, listing, audio, frames, fps, gain_db, out) -> list:
    command = [str(ffmpeg), "-n", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    if audio:
        command += ["-i", str(audio)]
    command += ["-map", "0:v", "-vf", f"format=yuv420p,{BT709}"]
    if audio:
        command += ["-map", "1:a", "-c:a", "aac", "-b:a", "320k", "-t", f"{frames / fps:.4f}"]
        if gain_db is not None:
            command += ["-af", f"volume={gain_db}dB,alimiter=limit=0.84:level=false"]
    return command + ["-c:v", "libx264", "-preset", "slow", "-crf", "15", "-r", str(fps), "-movflags", "+faststart",
                      "-frames:v", str(frames), str(out)]


def run(command):
    done = subprocess.run(command, capture_output=True, text=True, timeout=1800)
    if done.returncode:
        raise ReelError(f"ffmpeg failed: {done.stderr[-900:]}")


def assemble(reel, preset, out, resolve=from_take, log=print) -> dict:
    out = Path(out).resolve()
    renders = (paths.repo_root() / "renders").resolve()
    if renders not in out.parents or out.suffix.lower() != ".mp4":
        raise ReelError("--out is a new .mp4 under renders\\")
    pieces_dir = renders / "_reel" / out.stem
    if out.exists() or pieces_dir.exists():
        raise ReelError(f"{out.name} or its pieces exist: choose a new name")
    segments = facts(reel, preset, resolve)
    short = [f"{s['take']}: {len(s['missing'])} frames (first {s['missing'][0]})" for s in segments if s["missing"]]
    if short:
        raise ReelError("frames are not rendered yet:\n  " + "\n  ".join(short))
    audio, gain = reel.get("audio"), None
    if audio:
        audio = Path(audio) if Path(audio).is_absolute() else paths.repo_root() / audio
        if not audio.is_file():
            raise ReelError(f"no audio {audio}")
        gain = takes.gain_to_target(takes.sound_loudness(audio, reel["frames"] / reel["fps"]))
    pieces_dir.mkdir(parents=True)
    rows = []
    for index, s in enumerate(segments):
        piece = pieces_dir / f"seg_{index + 1:02d}_f{s['film_first']:04d}.mkv"
        run(piece_command(deliver.FFMPEG, s, reel["size"], reel["fps"], piece))
        rows.append({"piece": str(piece), "film_first": s["film_first"], "film_last": s["film_last"],
                     "take": s.get("take"), "grade": None if s.get("black") else s["grade"]})
        log(f"piece {index + 1}/{len(segments)}: film frames {s['film_first']}-{s['film_last']}")
    listing = pieces_dir / "pieces.txt"
    listing.write_text("".join(f"file '{Path(r['piece']).as_posix()}'\n" for r in rows), encoding="utf-8")
    run(join_command(deliver.FFMPEG, listing, audio, reel["frames"], reel["fps"], gain, out))
    report = {"out": str(out), "preset": preset, "frames": reel["frames"], "fps": reel["fps"],
              "audio": str(audio) if audio else None, "gain_db": gain,
              "cuts": [r["film_first"] for r in rows], "segments": rows}
    (pieces_dir / "reel_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def status(reel, preset, resolve=from_take) -> dict:
    segments = facts(reel, preset, resolve)
    todo = sorted({s["take"] for s in segments if s["missing"]})
    return {"segments": len(segments), "frames": reel["frames"],
            "missing_frames": sum(len(s["missing"]) for s in segments),
            "takes_to_render": todo,
            "commands": [f"python -m bfs.take render --take {t} --preset {preset}" for t in todo]}


def _range(text):
    first, last = text.split(":")
    return int(first), int(last)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.reel")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--segments", nargs="+", required=True)
    p.add_argument("--frames", type=int, required=True)
    p.add_argument("--black", type=_range, action="append", default=[])
    p.add_argument("--audio")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--out", required=True)
    for name in ("status", "assemble"):
        q = sub.add_parser(name)
        q.add_argument("--reel", required=True)
        q.add_argument("--preset", required=True, choices=tuple(takes.PRESETS))
        if name == "assemble":
            q.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "plan":
            out = saveguard.check_write_path(args.out)
            if Path(out).exists():
                raise ReelError(f"{out} exists: raise the version")
            reel = plan(args.segments, args.frames, args.black, args.audio, args.fps)
            saveguard.prepare_write(out).write_text(json.dumps(reel, indent=1), encoding="utf-8")
            print(json.dumps({"reel": str(out), "segments": len(reel["segments"]), "frames": reel["frames"]}))
            return 0
        reel = load(args.reel)
        if args.command == "status":
            got = status(reel, args.preset)
            print(json.dumps(got, indent=1))
            return 0 if not got["missing_frames"] else 1
        print(json.dumps(assemble(reel, args.preset, args.out), indent=1))
        return 0
    except (ReelError, takes.TakeError, grading.GradeError, saveguard.SaveGuardError, OSError, ValueError, KeyError,
            subprocess.TimeoutExpired) as exc:
        print(f"reel: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
