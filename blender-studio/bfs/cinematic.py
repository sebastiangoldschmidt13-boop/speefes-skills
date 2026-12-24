"""One file to a finished cinematic short: animate, add effects, light and film every shot, grade, score and cut.

    python -m bfs.cinematic stills --short <short.json> [--only 4,5] [--at 0.3,0.7]
    python -m bfs.cinematic build --short <short.json> [--only 4,5] [--until stage] [--dry-run]
    python -m bfs.cinematic assemble --short <short.json>

Look at the stills before a full build: they are single frames of the finished look, made in a fresh folder each time
(projects\\<code>\\stills and renders\\_checks), so a changed short never reuses old files.

A short (bs.short.v1):
  {"schema": "bs.short.v1", "code": "CINE", "version": 1, "character": "main:roblox", "plan": "<beat plan.json>",
   "set": "<set .blend or null>", "resolution": [1280, 720], "quality": "cinema",
   "shots": {"1": {"mood": {...mood plan without seconds}, "stage": {...overrides}},
             "2": {"animation": {...bs.animation without seconds}, "vfx": [...], "grade": "teal-fight"},
             "3": {"object": "library/props/OBJ-002_sword_v001.blend"}}}
A shot has an "object", or a "mood", an "animation", or both of those: the mood then plays on the animation (face,
looks and body timing), and held props stay in the hand.
"face_shift_m" nudges a close-up up or down when the head is tipped.
Shots, lengths, camera moves and default grades come from the beat plan. Each step writes its own new file named
<CODE>_SC01_SH<shot>0_<step>_vNNN; a step whose output exists is not run again, so a failed build resumes. Use a new
"version" to redo everything. The black slot is cut as black, the music is synthesised from the same beat plan.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from . import blender_run, deliver, grade, models, music, naming, paths, saveguard, vfx

SCHEMA = "bs.short.v1"
RIGS = {"night-blue": "cine-night-blue", "teal-fight": "cine-teal-fight", "arena-warm": "cine-arena-warm",
        "red-room": "cine-red-room", "green-hall": "cinematic-three-point", "security-cam": "noir-low-key",
        "clean": "cinematic-three-point"}
LENS_MM = {"EWS": 24, "WS": 32, "MS": 45, "MCU": 65, "CU": 85, "ECU": 100}
HAZE = {"night-blue": {"density": 0.012, "colour": [0.55, 0.65, 1.0]},
        "teal-fight": {"density": 0.018, "colour": [0.5, 0.95, 0.9]},
        "arena-warm": {"density": 0.012, "colour": [1.0, 0.85, 0.65]},
        "red-room": {"density": 0.015, "colour": [1.0, 0.5, 0.5]}}


class ShortError(ValueError):
    pass


def load(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise ShortError(f"schema must be {SCHEMA}")
    if not naming.PROJECT_RE.match(data.get("code", "")):
        raise ShortError("code is 2 to 6 capitals or digits")
    plan_path = repo_path(data.get("plan"))
    if not plan_path.is_file():
        raise ShortError(f"no beat plan {data.get('plan')}: python -m bfs.beats plan --out <file>")
    plan = json.loads(plan_path.read_text(encoding="utf-8"))
    if plan.get("schema") != "bs.beat-plan.v1":
        raise ShortError("the plan is not a beat plan")
    numbers = {str(s["shot"]) for s in plan["shots"]}
    unknown = set(data.get("shots", {})) - numbers
    if unknown:
        raise ShortError(f"shots {', '.join(sorted(unknown))} are not in the beat plan")
    for number, shot in data.get("shots", {}).items():
        if "object" in shot and ("mood" in shot or "animation" in shot):
            raise ShortError(f"shot {number}: an object shot has no mood or animation")
        if shot.get("vfx"):
            vfx.validate({"schema": vfx.SCHEMA, "effects": shot["vfx"]})
        if "grade" in shot and shot["grade"] not in grade.load()["grades"]:
            raise ShortError(f"shot {number}: unknown grade {shot['grade']}")
    return dict(data, beat_plan=plan, folder=str(repo_path(data.get("folder") or f"projects/{data['code']}/short")))


def repo_path(value) -> Path:
    if not value:
        return Path()
    p = Path(str(value))
    return p if p.is_absolute() else paths.repo_root() / p


def names(short, number):
    code, v = short["code"], int(short.get("version", 1))
    shot_id = f"{code}_SC01_SH{number * 10:03d}"
    folder = Path(short["folder"])
    renders = paths.repo_root() / "renders"
    return {"id": shot_id, "anim": folder / f"{shot_id}_anim_v{v:03d}.blend",
            "plan": folder / f"{shot_id}_plan_v{v:03d}.json", "fx": folder / f"{shot_id}_fx_v{v:03d}.blend",
            "clip": folder / f"{shot_id}_clip_v{v:03d}.json", "face": folder / f"{shot_id}_face_v{v:03d}.json",
            "acted": folder / f"{shot_id}_acted_v{v:03d}.blend",
            "fxdata": folder / f"{shot_id}_fxdata_v{v:03d}.json", "stage": folder / f"{shot_id}_stage_v{v:03d}.json",
            "render": renders / f"{shot_id}_render_v{v:03d}", "graded": renders / f"{shot_id}_graded_v{v:03d}"}


def frame_folder(base, frames) -> Path:
    """The folder to use for a shot's frames: the one that is already complete, else the first with no frames in it.
    A folder left half-written by a stopped build keeps its files; the next one is <name>_r2, _r3 and so on."""
    base = Path(base)
    for n in range(1, 100):
        folder = base if n == 1 else base.with_name(f"{base.name}_r{n}")
        if (folder / f"frame_{frames:04d}.png").is_file() or not any(folder.glob("frame_*.png")):
            return folder
    raise ShortError(f"too many half-written folders beside {base}")


def face_region(short, size, shift=0.0):
    """For a close shot of a character with a face map: the band around the eyes to frame, or None.

    A close-up (CU) never cuts the top of the head, which matters for big blocky heads. `shift` moves the band up or
    down in metres, for a mood or pose that tips the head."""
    path = short.get("face_map")
    if size not in ("CU", "ECU") or not path:
        return None
    if str(path).startswith(models.PREFIX):
        path = models.resolve(path, "face_map")
    face = json.loads(repo_path(path).read_text(encoding="utf-8"))
    (_, _, z0), (_, _, z1) = face["head_box"]
    head = z1 - z0
    eyes = [e["box"] for e in face.get("eyes", {}).values()]
    eye_z = z1 - sum((b[1] + b[3]) / 2.0 for b in eyes) / len(eyes) * head if eyes else (z0 + z1) / 2.0
    height = head * (0.72 if size == "ECU" else 1.45)
    top = eye_z + height * 0.5 if size == "ECU" else max(eye_z + height * 0.55, z1 + head * 0.12)
    return {"height_m": round(height, 4), "top_z_m": round(top + shift, 4)}


def stage_for(short, slot, spec, subject, files) -> dict:
    """The stage shot of one slot: defaults from the plan and grade, then the short's own overrides."""
    look = spec.get("grade") or slot.get("grade") or "clean"
    size = spec.get("size") or slot["size"]
    shot = {"schema": "bs.shot.v1", "id": files["id"], "shot_size": size, "lens_mm": LENS_MM.get(size, 50),
            "angle": "eye-level", "frames": slot["frames"], "fps": 24,
            "quality": short.get("quality", "cinema"), "resolution": short.get("resolution", [1280, 720]),
            "rig": RIGS.get(look, "cinematic-three-point"), "view_transform": "AgX",
            "world": {"colour": [0.004, 0.006, 0.012], "strength": 1.0},
            "ground": {"colour": [0.045, 0.042, 0.04]},
            "focus": {"fstop": 1.8, "depth_m": 0.0}, "motion_blur": True,
            "subject": {"blend": str(subject)}}
    if slot.get("camera"):
        shot["cine_move"] = slot["camera"]
    if look in HAZE:
        shot["haze"] = HAZE[look]
    if spec.get("vfx"):
        shot["glow_halo"] = True
    if short.get("set"):
        shot["scenery"] = [{"blend": str(repo_path(short["set"])), "position": [0.0, 0.0, 0.0]}]
    region = None if "object" in spec else face_region(short, size, float(spec.get("face_shift_m", 0.0)))
    if region:
        shot["subject"]["framed_region"] = region
    shot.update(spec.get("stage", {}))
    return shot


def steps(short, number, slot) -> list:
    """[(label, output path, command or None, text to write or None)] for one shot."""
    spec = short.get("shots", {}).get(str(number), {})
    files = names(short, number)
    files["render"] = frame_folder(files["render"], slot["frames"])
    files["graded"] = frame_folder(files["graded"], slot["frames"])
    seconds = slot["frames"] / 24.0
    run = lambda script, *args: ["blender", script, *[str(a) for a in args]]
    out = []
    character = short.get("character", "main:default")
    if "object" in spec:
        subject = repo_path(spec["object"])
    else:
        subject, base = character, None
        if "animation" in spec:
            plan = dict(spec["animation"], schema="bs.animation.v1", seconds=round(seconds, 4))
            command = run("bfs/blender/animate.py", "--blend", character, "--plan", files["plan"], "--out",
                          files["anim"])
            if "mood" in spec:                                      # the movement, written out for the mood to play on
                base = files["clip"]
                command += ["--clip-out", str(base)]
            out.append(("plan", files["plan"], None, json.dumps(plan, indent=2)))
            out.append(("animate", files["anim"], command, None))
            subject = files["anim"]
        if "mood" in spec or "animation" not in spec:
            plan = dict(spec.get("mood") or {"ranges": [{"from_s": 0, "to_s": seconds, "mood": "determined"}]},
                        schema="bs.mood-plan.v1", seconds=round(seconds, 4))
            clamp = lambda v: min(float(v), round(seconds, 4))          # a feeling never outlasts its shot
            for key in ("ranges", "looks", "pupils", "events"):
                plan[key] = [dict(r, **{k: clamp(r[k]) for k in ("from_s", "to_s", "at_s") if k in r})
                             for r in plan.get(key, [])]
            plan.setdefault("behaviour", "hero")
            if base:
                plan["base"] = str(base)
                label, plan_file, blend_out = "face plan", files["face"], files["acted"]
            else:
                plan.setdefault("base", "idle-breathe")
                label, plan_file, blend_out = "plan", files["plan"], files["anim"]
            out.append((label, plan_file, None, json.dumps(plan, indent=2)))
            out.append(("mood", blend_out, run("bfs/blender/apply_mood.py", "--blend", subject, "--plan", plan_file,
                                               "--out", blend_out), None))
            subject = blend_out
    if spec.get("vfx"):
        data = {"schema": vfx.SCHEMA, "fps": 24, "effects": spec["vfx"]}
        out.append(("effects data", files["fxdata"], None, json.dumps(data, indent=2)))
        out.append(("effects", files["fx"], run("bfs/blender/add_vfx.py", "--blend", subject, "--effects",
                                                 files["fxdata"], "--out", files["fx"]), None))
        subject = files["fx"]
    out.append(("stage", files["stage"], None, json.dumps(stage_for(short, slot, spec, subject, files), indent=2)))
    out.append(("render", files["render"] / f"frame_{slot['frames']:04d}.png",
                run("stage/blender/stage_apply.py", "--shot", files["stage"], "--out", files["render"]), None))
    look = spec.get("grade") or slot.get("grade") or "clean"
    flash = spec.get("flash") or ("1:5" if slot["role"] == "hit" else None)
    command = ["grade", str(files["render"]), str(files["graded"]), look, flash or ""]
    out.append(("grade", files["graded"] / f"frame_{slot['frames']:04d}.png", command, None))
    return out


def run_step(command):
    if command[0] == "blender":
        result = blender_run.run(paths.repo_root() / command[1], command[2:], timeout=3000)
        if not result.ok:
            raise ShortError(blender_run.log_tail(result.log_path))
    else:
        _, frames, out, look, flash = command
        grade.apply(frames, out, look, flash=tuple(int(v) for v in flash.split(":")) if flash else None)


def build(short, only=None, dry_run=False, log=print, until=None) -> list:
    """Run every missing step. `until` stops each shot after that step ("stage": everything but render and grade)."""
    done = []
    for slot in short["beat_plan"]["shots"]:
        number = slot["shot"]
        if slot["role"] == "black" or (only and number not in only):
            continue
        for label, output, command, text in steps(short, number, slot):
            if not Path(output).exists():
                log(f"shot {number:2d} {label}")
                if not dry_run:
                    if text is not None:
                        saveguard.prepare_write(output).write_text(text + "\n", encoding="utf-8")
                    else:
                        run_step(command)
                        if not Path(output).exists():
                            raise ShortError(f"shot {number} {label} made no {output}")
                    done.append((number, label))
            if label == until:
                break
    return done


def still_frames(slot, spec, at=None) -> list:
    """Which frames show a shot best: two thirds in, and the middle of its first effect. `at` gives fractions instead."""
    count = slot["frames"]
    clip = lambda frame: max(1, min(count, frame))
    if at:
        return sorted({clip(int(round(a * count))) for a in at})
    picked = [clip(int(round(count * 0.65)))]
    if spec.get("vfx"):
        effect = spec["vfx"][0]
        middle = clip(1 + int(round((effect.get("from_s", 0.0) + effect.get("for_s", 0.5) / 2.0) * 24)))
        if abs(middle - picked[0]) > 2:
            picked.append(middle)
    return sorted(picked)


def sheet(pictures, out, columns=3, size=(640, 360)) -> Path:
    """[(label, picture)] as one labelled contact sheet."""
    work = out.parent / f"_{out.stem}_tiles"
    work.mkdir(parents=True, exist_ok=False)
    width, height = size
    font = Path(r"C:\Windows\Fonts\arial.ttf")
    for n, (label, picture) in enumerate(pictures, 1):
        filters = (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                   f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2")
        if font.is_file():
            filters += (",drawtext=fontfile='C\\:/Windows/Fonts/arial.ttf':text='" + label + "':x=10:y=8:fontsize=22:"
                        "fontcolor=white:box=1:boxcolor=black@0.6")
        done = subprocess.run([str(deliver.FFMPEG), "-n", "-v", "error", "-i", str(picture), "-vf", filters,
                               "-frames:v", "1", str(work / f"{n:03d}.png")], capture_output=True, text=True,
                              timeout=300)
        if done.returncode:
            raise ShortError(f"ffmpeg failed on {picture}: {done.stderr[-600:]}")
    rows = (len(pictures) + columns - 1) // columns
    done = subprocess.run([str(deliver.FFMPEG), "-n", "-v", "error", "-framerate", "1", "-i", str(work / "%03d.png"),
                           "-vf", f"tile={columns}x{rows}:padding=4:color=white", "-frames:v", "1", str(out)],
                          capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise ShortError(f"ffmpeg failed making the sheet: {done.stderr[-600:]}")
    return out


def stills(short, only=None, at=None, log=print) -> dict:
    """A check before a long render: each shot's scene is built fresh and only a frame or two of it is rendered."""
    code, v = short["code"], int(short.get("version", 1))
    root = paths.repo_root()
    for run in range(1, 100):
        tag = f"v{v:03d}_{run:02d}"
        work, out = root / "projects" / code / "stills" / tag, root / "renders" / "_checks" / f"{code}_stills_{tag}"
        if not work.exists() and not out.exists():
            break
    else:
        raise ShortError(f"99 still runs for version {v}: raise the short's version")
    trial = dict(short, folder=str(work))
    build(trial, only, log=log, until="stage")
    pictures = []
    for slot in short["beat_plan"]["shots"]:
        number = slot["shot"]
        if slot["role"] == "black" or (only and number not in only):
            continue
        spec = short.get("shots", {}).get(str(number), {})
        frames = still_frames(slot, spec, at)
        folder = out / f"SH{number * 10:03d}"
        log(f"shot {number:2d} stills {','.join(str(f) for f in frames)}")
        run_step(["blender", "stage/blender/stage_apply.py", "--shot", str(names(trial, number)["stage"]), "--out",
                  str(folder), "--frames", ",".join(str(f) for f in frames)])
        for frame in frames:
            graded = folder / f"graded_{frame:04d}.png"
            grade.still(folder / f"frame_{frame:04d}.png", graded,
                        spec.get("grade") or slot.get("grade") or "clean")
            pictures.append((f"shot {number} frame {frame}", graded))
    if not pictures:
        raise ShortError("no shots to show")
    return {"sheet": str(sheet(pictures, out / "sheet.png")), "pictures": len(pictures), "folder": str(out),
            "work": str(work)}


def assemble(short, log=print) -> dict:
    """Cut the graded shots on the beat with the synthesised music."""
    v = int(short.get("version", 1))
    plan = short["beat_plan"]
    folder = Path(short["folder"])
    out = paths.repo_root() / "renders" / f"{short['code']}_short_v{v:03d}.mp4"
    if out.exists():
        raise ShortError(f"{out} exists: raise the short's version")
    track = folder / f"{short['code']}_music_v{v:03d}.wav"
    if not track.exists():
        plan_path = repo_path(short["plan"])
        if music.main(["render", "--plan", str(plan_path), "--out", str(track), "--root",
                       str(short.get("root_hz", 55))]):
            raise ShortError("the music did not render")
    width, height = short.get("resolution", [1280, 720])
    work = out.parent / f"_{out.stem}_parts"
    work.mkdir(parents=True, exist_ok=False)
    parts = []
    for slot in plan["shots"]:
        part = work / f"{slot['shot']:03d}.mp4"
        frames = frame_folder(names(short, slot["shot"])["graded"], slot["frames"])
        if slot["role"] == "black":
            source = ["-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r=24"]
        elif (frames / f"frame_{slot['frames']:04d}.png").is_file():
            source = ["-framerate", "24", "-i", str(frames / "frame_%04d.png")]
        else:
            raise ShortError(f"shot {slot['shot']} is not rendered yet")
        done = subprocess.run([deliver.FFMPEG, "-n", "-v", "error", *source, "-frames:v", str(slot["frames"]),
                               "-vf", f"scale={width}:{height},setparams=color_primaries=bt709:color_trc=bt709:"
                               "colorspace=bt709,format=yuv420p", "-c:v", "libx264", "-crf", "16", "-r", "24",
                               str(part)], capture_output=True, text=True, timeout=900)
        if done.returncode:
            raise ShortError(f"ffmpeg failed on shot {slot['shot']}: {done.stderr[-800:]}")
        parts.append(part)
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    done = subprocess.run([deliver.FFMPEG, "-n", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                           "-i", str(track), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a",
                           "192k", "-shortest", "-movflags", "+faststart", str(out)], capture_output=True, text=True,
                          timeout=900)
    if done.returncode:
        raise ShortError(f"ffmpeg failed joining: {done.stderr[-800:]}")
    log(f"cut {len(parts)} shots")
    return {"out": str(out), "music": str(track), "shots": len(parts), "seconds": plan["seconds"]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.cinematic", description="a beat-cut cinematic short")
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build")
    b.add_argument("--short", required=True)
    b.add_argument("--only", help="shot numbers, such as 4,5")
    b.add_argument("--dry-run", action="store_true")
    b.add_argument("--until", choices=("stage",), help="stop each shot before its render")
    s = sub.add_parser("stills")
    s.add_argument("--short", required=True)
    s.add_argument("--only", help="shot numbers, such as 4,5")
    s.add_argument("--at", help="fractions of each shot, such as 0.3,0.7")
    a = sub.add_parser("assemble")
    a.add_argument("--short", required=True)
    args = ap.parse_args(argv)
    try:
        short = load(args.short)
        only = {int(v) for v in args.only.split(",")} if getattr(args, "only", None) else None
        if args.command == "build":
            done = build(short, only, args.dry_run, until=args.until)
            print(f"{len(done)} steps done")
        elif args.command == "stills":
            at = [float(v) for v in args.at.split(",")] if args.at else None
            print(json.dumps(stills(short, only, at), indent=2))
        else:
            print(json.dumps(assemble(short), indent=2))
        return 0
    except (ShortError, models.ModelError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
