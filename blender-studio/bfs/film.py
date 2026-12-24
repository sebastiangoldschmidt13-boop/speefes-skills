"""Make a film or an anime with the studio: start it, see where every shot stands, and cut an animatic.

    python -m bfs.film kinds
    python -m bfs.film guide [--stage animation]
    python -m bfs.film lessons [--topic camera]
    python -m bfs.film new <CODE> --kind anime --title "Night walk" [--main minecraft]
    python -m bfs.film status <CODE> [--write]
    python -m bfs.film animatic <CODE> --out renders\\<CODE>_animatic_v001.mp4 [--seconds 2] [--size 640x360]

The stages, gates and kinds are in data\\film. The status is read from the files themselves: nothing has to be ticked
by hand. The animatic uses each shot's newest frames, a title card where there are none, and the shot's voice lines.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from . import deliver, naming, paths, projects

SCHEMA = "bs.film.v1"
DATA = Path(__file__).resolve().parents[1] / "data" / "film"
SHOT_RE = re.compile(r"^(?P<shot>[A-Z][A-Z0-9]{1,5}_SC\d{2}_SH\d{3})(?:_(?P<rest>.+?))?(?:\.(?P<ext>[A-Za-z0-9]+))?$")


class FilmError(ValueError):
    pass


def load(name) -> dict:
    return json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))


def kinds() -> dict:
    return {k["id"]: k for k in load("kinds")["kinds"]}


def new_film(code, kind, title, main=None) -> dict:
    """film.json and its folders inside projects\\<CODE>. A new code gets its bfs project first, so new-scene and
    new-shot work on it."""
    if kind not in kinds():
        raise FilmError(f"kind is one of {', '.join(kinds())}")
    if not naming.PROJECT_RE.match(code or ""):
        raise FilmError("a film code is 2 to 6 capital letters or digits, starting with a letter")
    if not str(title).strip():
        raise FilmError("give the film a title")
    folder = paths.project_dir(code)
    target = folder / "film.json"
    if target.exists():
        raise FilmError(f"{code} is a film already ({target})")
    k = kinds()[kind]
    made = None
    if not projects.project_file(code).is_file():
        if folder.exists():
            raise FilmError(f"{folder} exists but is not a project; choose another code")
        goes_to = kind if kind in ("minecraft", "roblox") else "film"
        made = projects.new_project(code, str(title).strip(), goes_to, fps=k["fps"],
                                    res="1080x1920" if kind == "vertical" else "1920x1080")
    for sub in ("script", "shots", "audio", "edit", "boards"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    film = {"schema": SCHEMA, "code": code, "title": str(title).strip(), "kind": kind, "look": k["look"],
            "delivery": k["delivery"], "fps": k["fps"], "engine": k["engine"],
            "main_model": main, "created": projects.today(), "notes": k["notes"]}
    target.write_text(json.dumps(film, indent=2) + "\n", encoding="utf-8")
    return {"film": film, "folder": str(folder), "new_project": made}


def _latest(items):
    return max(items, key=lambda p: (p.stat().st_mtime, p.name)) if items else None


def scan(code, root=None, renders=None) -> dict:
    """{shot id: {what: [paths]}} from the project's files and the render folders."""
    folder = (Path(root) if root else paths.projects_dir()) / code
    if not folder.is_dir():
        raise FilmError(f"no project {code} in {folder.parent}")
    renders = Path(renders) if renders else paths.repo_root() / "renders"
    shots = {}

    def add(shot, what, path):
        shots.setdefault(shot, {}).setdefault(what, []).append(path)

    for path in folder.rglob("*"):
        m = SHOT_RE.match(path.name) if path.is_file() else None
        if not m or not m.group("shot").startswith(code + "_"):
            continue
        rest, ext = (m.group("rest") or ""), (m.group("ext") or "").lower()
        if ext == "blend":
            add(m.group("shot"), "anim", path)
        elif ext == "wav":
            add(m.group("shot"), "voice" if "_vo_" in path.name else "sound", path)
        elif ext == "json" and rest.startswith("stage"):
            add(m.group("shot"), "stage", path)
        elif ext == "json" and (rest.startswith("plan") or rest.startswith("animation") or rest.startswith("mood")
                                or not rest):
            add(m.group("shot"), "plan", path)
    if renders.is_dir():
        for path in renders.iterdir():
            m = SHOT_RE.match(path.name)
            if not m or not m.group("shot").startswith(code + "_"):
                continue
            if path.is_dir() and (path / "frame_0001.png").is_file():
                add(m.group("shot"), "frames", path)
            elif path.suffix.lower() in (".mp4", ".mov"):
                add(m.group("shot"), "video", path)
    return shots


def next_step(found) -> str:
    """The next thing to do on a shot, read from the furthest thing it already has."""
    if found.get("frames"):
        return "watch it and judge it" if found.get("video") else "encode it (python -m bfs.deliver)"
    if found.get("video"):
        return "watch it and judge it"
    if found.get("stage"):
        return "render it"
    if found.get("anim"):
        return "write its stage shot"
    return "animate it (animate.py or apply_mood.py)"


def board(code, found) -> str:
    mark = lambda f, k: "yes" if f.get(k) else "-"
    lines = [f"# Shot board: {code}", "", f"Read from the files on {projects.today()}.", "",
             "| Shot | Plan | Anim | Stage | Frames | Video | Voice | Next |", "|---|---|---|---|---|---|---|---|"]
    for shot in sorted(found):
        f = found[shot]
        lines.append(f"| {shot} | " + " | ".join(mark(f, k) for k in ("plan", "anim", "stage", "frames", "video", "voice"))
                     + f" | {next_step(f)} |")
    done = sum(1 for f in found.values() if f.get("frames"))
    lines += ["", f"{len(found)} shots, {done} with rendered frames.", ""]
    return "\n".join(lines)


def segment_command(ffmpeg, shot, found, out, seconds, width, height, fps, font) -> list:
    """The ffmpeg command for one shot of the animatic: its frames or a title card, with its first voice line."""
    frames = _latest(found.get("frames", []))
    voices = sorted(found.get("voice", []))
    args = [str(ffmpeg), "-n", "-v", "error"]
    fit = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
           f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black")
    if frames:
        count = len(list(frames.glob("frame_*.png")))
        seconds = count / fps
        args += ["-framerate", str(fps), "-i", str(frames / "frame_%04d.png")]
        video = fit
    else:
        args += ["-f", "lavfi", "-i", f"color=c=0x20242c:s={width}x{height}:r={fps}:d={seconds}"]
        video = "null"
    text = f"{shot}" + ("" if frames else "  (not rendered)")
    escaped = str(font).replace("\\", "/").replace(":", "\\:")
    video += (f",drawtext=fontfile='{escaped}':text='{text}':fontcolor=white:fontsize={max(14, height // 22)}:"
              f"box=1:boxcolor=black@0.55:boxborderw=6:x=10:y=h-th-12")
    if voices:
        args += ["-i", str(voices[0])]
        audio = f"[1:a]aresample=48000,apad,atrim=0:{seconds:.4f}[a]"
    else:
        args += ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        audio = f"[1:a]atrim=0:{seconds:.4f}[a]"
    return args + ["-filter_complex", f"[0:v]{video},format=yuv420p[v];{audio}", "-map", "[v]", "-map", "[a]",
                   "-c:v", "libx264", "-crf", "20", "-c:a", "aac", "-ac", "2", "-ar", "48000", "-t", f"{seconds:.4f}",
                   str(out)]


def animatic(code, out, seconds=2.0, size="640x360", fps=24, root=None, renders=None) -> dict:
    found = scan(code, root, renders)
    if not found:
        raise FilmError(f"{code} has no shots yet")
    out = Path(out)
    allowed = (paths.repo_root() / "renders").resolve()
    if out.suffix.lower() != ".mp4" or allowed not in out.resolve().parents or out.exists():
        raise FilmError("--out is a new .mp4 under renders\\")
    try:
        width, height = (int(v) for v in size.lower().split("x"))
    except ValueError:
        raise FilmError("--size is WIDTHxHEIGHT") from None
    font = Path("C:/Windows/Fonts/arial.ttf")
    work = out.parent / f"_{out.stem}_parts"
    if work.exists():
        raise FilmError(f"{work} exists; give a new --out name")
    work.mkdir(parents=True)
    parts = []
    for n, shot in enumerate(sorted(found)):
        part = work / f"{n:03d}_{shot}.mp4"
        cmd = segment_command(deliver.FFMPEG, shot, found[shot], part, seconds, width, height, fps, font)
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
        if done.returncode:
            raise FilmError(f"ffmpeg failed on {shot}: {done.stderr[-1200:]}")
        parts.append(part)
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    done = subprocess.run([deliver.FFMPEG, "-n", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                           "-c", "copy", "-movflags", "+faststart", str(out)], capture_output=True, text=True,
                          timeout=900)
    if done.returncode:
        raise FilmError(f"ffmpeg failed joining the shots: {done.stderr[-1200:]}")
    return {"out": str(out), "shots": sorted(found),
            "rendered": sorted(s for s, f in found.items() if f.get("frames"))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.film", description="films and anime with Blender Studio")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("kinds", help="the kinds of film and what each starts with")
    g = sub.add_parser("guide", help="the stages, their gates and commands")
    g.add_argument("--stage")
    le = sub.add_parser("lessons", help="lessons from real Blender productions, with sources")
    le.add_argument("--topic")
    n = sub.add_parser("new", help="start a film")
    n.add_argument("code")
    n.add_argument("--kind", required=True)
    n.add_argument("--title", required=True)
    n.add_argument("--main", help="the main model it stars: minecraft, roblox or humanoid")
    s = sub.add_parser("status", help="where every shot stands")
    s.add_argument("code")
    s.add_argument("--write", action="store_true", help="also save the board under projects\\<CODE>\\boards")
    am = sub.add_parser("animatic", help="cut every shot into one video")
    am.add_argument("code")
    am.add_argument("--out", required=True)
    am.add_argument("--seconds", type=float, default=2.0, help="length of a shot that has no frames")
    am.add_argument("--size", default="640x360")
    a = ap.parse_args(argv)
    try:
        if a.command == "kinds":
            for k in kinds().values():
                print(f"{k['id']:<12} {k['title']:<26} look {k['look']:<13} {k['delivery']}")
        elif a.command == "guide":
            stages = load("stages")["stages"]
            chosen = [x for x in stages if not a.stage or x["id"] == a.stage]
            if not chosen:
                raise FilmError("stages: " + ", ".join(x["id"] for x in stages))
            for x in chosen:
                print(f"\n{x['id']}: {x['title']}\n  makes: {', '.join(x['makes'])}\n  done when: {x['done_when']}")
                for c in x["commands"]:
                    print(f"  {c}")
        elif a.command == "lessons":
            items = [x for x in load("lessons")["lessons"] if not a.topic or x["topic"] == a.topic]
            if not items:
                raise FilmError("topics: " + ", ".join(sorted({x["topic"] for x in load('lessons')['lessons']})))
            for x in items:
                print(f"[{x['topic']}] {x['lesson']} ({x['from']}; {x['basis']})\n  {x['url']}")
        elif a.command == "new":
            made = new_film(a.code, a.kind, a.title, a.main)
            print(json.dumps(made, indent=2))
        elif a.command == "status":
            text = board(a.code, scan(a.code))
            print(text)
            if a.write:
                folder = paths.projects_dir() / a.code / "boards"
                folder.mkdir(parents=True, exist_ok=True)
                number = len(list(folder.glob("board_v*.md"))) + 1
                target = folder / f"board_v{number:03d}.md"
                if target.exists():
                    raise FilmError(f"{target} exists")
                target.write_text(text, encoding="utf-8")
                print(f"saved {target}")
        else:
            print(json.dumps(animatic(a.code, a.out, a.seconds, a.size), indent=2))
        return 0
    except (FilmError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
