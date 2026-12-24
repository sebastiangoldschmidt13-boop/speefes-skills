"""The film finish on rendered frames: colour grade, bloom, vignette, grain, colour fringe, security-camera look.

    python -m bfs.grade list
    python -m bfs.grade apply --frames renders\\<shot> --out renders\\<shot>_graded --grade night-blue
           [--flash 14:18] [--strength 1.0]

Grades live in data\\cinematic\\grades.json. Needs ffmpeg; the frames are only read.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import deliver, paths

DATA = Path(__file__).resolve().parents[1] / "data" / "cinematic" / "grades.json"
SCHEMA = "bs.grades.v1"
KEYS = ("contrast", "brightness", "saturation", "gamma", "shadows", "mids", "highlights", "bloom", "vignette", "grain",
        "fringe", "scanlines", "bw", "curve", "title", "use_for")


class GradeError(ValueError):
    pass


def load(path=None) -> dict:
    data = json.loads(Path(path or DATA).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA or not isinstance(data.get("grades"), dict):
        raise GradeError(f"grades: schema must be {SCHEMA}")
    for gid, g in data["grades"].items():
        extra = set(g) - set(KEYS)
        if extra:
            raise GradeError(f"grade {gid}: unknown {', '.join(sorted(extra))}")
        for key, lo, hi in (("contrast", 0.5, 2.0), ("brightness", -0.3, 0.3), ("saturation", 0.0, 2.5),
                            ("gamma", 0.5, 2.0), ("bloom", 0.0, 1.0), ("vignette", 0.0, 1.0), ("grain", 0, 40),
                            ("fringe", 0, 8), ("scanlines", 0.0, 1.0)):
            if key in g and not lo <= g[key] <= hi:
                raise GradeError(f"grade {gid}: {key} is {lo} to {hi}")
        for key in ("shadows", "mids", "highlights"):
            if key in g and not (len(g[key]) == 3 and all(-0.6 <= v <= 0.6 for v in g[key])):
                raise GradeError(f"grade {gid}: {key} is [r, g, b] from -0.6 to 0.6")
    return data


def chain(grade, strength=1.0, flash=None, fps=24) -> str:
    """The ffmpeg filter graph from [0:v] to [out]."""
    s = max(0.0, min(2.0, strength))
    lerp = lambda neutral, value: neutral + (value - neutral) * s
    steps = []
    eq = (f"eq=contrast={lerp(1, grade.get('contrast', 1)):.3f}:brightness={lerp(0, grade.get('brightness', 0)):.3f}"
          f":saturation={lerp(1, grade.get('saturation', 1)):.3f}:gamma={lerp(1, grade.get('gamma', 1)):.3f}")
    steps.append(eq)
    if any(k in grade for k in ("shadows", "mids", "highlights")):
        part = []
        for key, tag in (("shadows", "s"), ("mids", "m"), ("highlights", "h")):
            r, g, b = (v * s for v in grade.get(key, (0, 0, 0)))
            part += [f"r{tag}={r:.3f}", f"g{tag}={g:.3f}", f"b{tag}={b:.3f}"]
        steps.append("colorbalance=" + ":".join(part))
    if grade.get("curve"):
        steps.append(f"curves=preset={grade['curve']}")
    if grade.get("bw"):
        steps.append("hue=s=0")
    graph = "[0:v]format=gbrp," + ",".join(steps)
    if grade.get("bloom"):
        # the brightest parts, blurred wide, screened back over the picture. In RGB: the eq step leaves YUV, and a
        # screen blend of its colour planes turned every graded picture magenta
        graph += (f",format=gbrp,split[base][hi];[hi]curves=all='0/0 0.62/0 1/1',gblur=sigma=18[glow];"
                  f"[base][glow]blend=all_mode=screen:all_opacity={min(1.0, grade['bloom'] * s):.3f}")
    tail = ["format=yuv444p"]
    if grade.get("fringe"):
        n = max(1, int(round(grade["fringe"] * s)))
        tail.append(f"chromashift=cbh=-{n}:crh={n}")
    if grade.get("vignette"):
        tail.append(f"vignette=angle={0.2 + 0.6 * min(1.0, grade['vignette'] * s):.3f}")
    if grade.get("scanlines"):
        dark = 1.0 - 0.45 * grade["scanlines"]
        tail.append(f"geq=lum='lum(X,Y)*if(mod(floor((Y+N*2)/2),2),{dark:.3f},1)':cb='cb(X,Y)':cr='cr(X,Y)'")
    if grade.get("grain"):
        tail.append(f"noise=c0s={max(0, int(round(grade['grain'] * s)))}:c0f=t+u")
    if flash:
        first, last = flash
        span = max(1, last - first + 1)
        tail.append(f"eq=brightness='if(between(n,{first - 1},{last - 1}),0.75*(1-(n-{first - 1})/{span}),0)':eval=frame")
    tail.append("format=rgb24")
    return graph + "," + ",".join(tail) + "[out]"


def command(ffmpeg, frames, out, grade, strength=1.0, flash=None, fps=24) -> list:
    return [str(ffmpeg), "-v", "error", "-framerate", str(fps), "-start_number", "1", "-i",
            str(Path(frames) / "frame_%04d.png"), "-filter_complex", chain(grade, strength, flash, fps), "-map", "[out]",
            "-start_number", "1", str(Path(out) / "frame_%04d.png")]


def apply(frames, out, grade_id, strength=1.0, flash=None, fps=24) -> dict:
    grades = load()["grades"]
    if grade_id not in grades:
        raise GradeError(f"no grade {grade_id!r}; have {', '.join(sorted(grades))}")
    frames, out = Path(frames), Path(out)
    if (paths.repo_root() / "renders").resolve() not in out.resolve().parents:
        raise GradeError("--out is a new folder under renders\\")
    if out.exists() and any(out.iterdir()):
        raise GradeError(f"{out} already has files; use a new folder")
    if not (frames / "frame_0001.png").is_file():
        raise GradeError(f"no frame_0001.png in {frames}")
    out.mkdir(parents=True, exist_ok=True)
    done = subprocess.run(command(deliver.FFMPEG, frames, out, grades[grade_id], strength, flash, fps),
                          capture_output=True, text=True, timeout=1800)
    if done.returncode:
        raise GradeError(f"ffmpeg failed: {done.stderr[-1500:]}")
    return {"out": str(out), "grade": grade_id, "frames": len(list(out.glob("frame_*.png")))}


def still(source, out, grade_id, strength=1.0) -> Path:
    """Grade one picture into a new file under renders\\ (no flash: that belongs to a run of frames)."""
    grades = load()["grades"]
    if grade_id not in grades:
        raise GradeError(f"no grade {grade_id!r}; have {', '.join(sorted(grades))}")
    out = Path(out)
    if (paths.repo_root() / "renders").resolve() not in out.resolve().parents:
        raise GradeError("--out is a new picture under renders\\")
    if out.exists():
        raise GradeError(f"{out} exists")
    if not Path(source).is_file():
        raise GradeError(f"no picture {source}")
    done = subprocess.run([str(deliver.FFMPEG), "-n", "-v", "error", "-i", str(source), "-filter_complex",
                           chain(grades[grade_id], strength), "-map", "[out]", "-frames:v", "1", str(out)],
                          capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise GradeError(f"ffmpeg failed: {done.stderr[-1500:]}")
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.grade")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    a = sub.add_parser("apply")
    a.add_argument("--frames", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--grade", required=True)
    a.add_argument("--strength", type=float, default=1.0)
    a.add_argument("--flash", help="first:last frame of a white flash")
    args = ap.parse_args(argv)
    try:
        if args.command == "list":
            for gid, g in load()["grades"].items():
                print(f"{gid:<14} {g.get('title', ''):<24} {g.get('use_for', '')}")
            return 0
        flash = tuple(int(v) for v in args.flash.split(":")) if args.flash else None
        print(json.dumps(apply(args.frames, args.out, args.grade, args.strength, flash)))
        return 0
    except (GradeError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
