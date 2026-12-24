"""Looks: one name (realistic, cartoon, anime, blocky, film, horror) sets acting, eyes, hair, shading and camera.

    python -m bfs.look list
    python -m bfs.look build --look cartoon --blend <character.blend> --face <face.json> [--hair <hair.json>]
           (--mood <id> | --plan <mood-plan.json>) [--base walk-cycle] [--seconds 2] --code MINE --out-dir <projects\\...>
           [--shot-size MS] [--dry-run]

build runs the studio's own tools in order (face parts, mood, hair locks, shading), each making a new file, and writes
the stage shot that renders the result. --dry-run only prints the steps. Looks live in data\\looks (bs.look.v1) and are
house choices. Nothing is rendered or published by this tool; the printed render command does the render.
"""

import argparse
import json
import sys
from pathlib import Path

SCHEMA = "bs.look.v1"
FACE_KEYS = ("eye_shape", "iris_shape", "pupil_shape", "pupil_size", "highlight", "glow", "mouth_shape")
SHOT_KEYS = ("rig", "view_transform", "focus", "motion_blur", "cine", "cine_move", "light_fx", "glow_halo", "world")


class LookError(ValueError):
    pass


def data_root(root=None) -> Path:
    return Path(root) if root else Path(__file__).resolve().parents[1] / "data"


def validate(look, root=None) -> dict:
    """A look that names only things that exist: hair preset and wind, eye and pupil shapes, shading, cine recipe."""
    from stage import cine

    from . import facemap, hair

    if not isinstance(look, dict) or look.get("schema") != SCHEMA:
        raise LookError(f"schema must be {SCHEMA}")
    lid = look.get("id", "?")
    for key in ("title", "mood", "face", "hair", "shot", "basis"):
        if key not in look:
            raise LookError(f"{lid}: missing {key}")
    if not 0.2 <= look["mood"].get("express", 1.0) <= 2.0 or look["mood"].get("hold", 1) not in (1, 2, 3, 4):
        raise LookError(f"{lid}: mood.express is 0.2 to 2 and mood.hold 1 to 4")
    face = look["face"]
    if set(face) - set(FACE_KEYS):
        raise LookError(f"{lid}: face takes {', '.join(FACE_KEYS)}")
    for key, allowed in (("eye_shape", facemap.EYE_SHAPES), ("iris_shape", facemap.EYE_SHAPES),
                         ("pupil_shape", facemap.PUPIL_SHAPES), ("mouth_shape", ("soft", "square"))):
        if face.get(key, "square") not in allowed:
            raise LookError(f"{lid}: face.{key} is one of {', '.join(allowed)}")
    base = data_root(root)
    if not (base / "hair" / f"{look['hair'].get('preset')}.json").is_file():
        raise LookError(f"{lid}: no hair preset {look['hair'].get('preset')!r}")
    if look["hair"].get("wind", "none") not in hair.WINDS:
        raise LookError(f"{lid}: unknown wind {look['hair'].get('wind')!r}")
    for key in ("shading", "outline"):
        name = look.get(key)
        if name and (base / "shaders").is_dir() and not (base / "shaders" / f"{name}.json").is_file():
            raise LookError(f"{lid}: no shader {name!r}")
    if set(look["shot"]) - set(SHOT_KEYS):
        raise LookError(f"{lid}: shot takes {', '.join(SHOT_KEYS)}")
    if look["shot"].get("cine"):
        cine.load_recipe(look["shot"]["cine"], base)
    return look


def load(lid, root=None) -> dict:
    path = data_root(root) / "looks" / f"{lid}.json"
    if not path.is_file():
        have = ", ".join(p.stem for p in sorted((data_root(root) / "looks").glob("*.json")))
        raise LookError(f"no look {lid!r}; have {have}")
    return validate(json.loads(path.read_text(encoding="utf-8")), root)


TASKS = ("parts", "mood", "hair", "shade")


def file_names(folder, code):
    """The first version number with nothing there yet: ({step: .blend path}, stage shot path, number). Every file is a
    shot file name the other tools accept: <code>_SC01_SH900_<step>_vNNN."""
    folder = Path(folder)
    for n in range(1, 1000):
        stem = lambda task: f"{code}_SC01_SH900_{task}_v{n:03d}"
        if not any(list(folder.glob(stem(task) + "*")) for task in TASKS + ("stage",)):
            return {t: folder / f"{stem(t)}.blend" for t in TASKS}, folder / f"{stem('stage')}.json", f"{n:03d}"
    raise LookError("no free version number")


def steps(look, face_map, opts, names) -> list:
    """[(label, script or None, arguments)] for a character. face_map: the loaded face map. names: file paths."""
    out = []
    current = Path(opts["blend"])
    rig = str(face_map.get("method", "")).startswith("face rig")
    if face_map.get("eyes"):
        f = look["face"]
        parts = ["brows", "pupils"] + ([] if rig else ["lids"]) + (["glow"] if f.get("glow") else []) + ["mouth"]
        args = ["--blend", current, "--map", opts["face"], "--parts", ",".join(parts), "--out", names["parts"],
                "--eye-shape", f.get("eye_shape", "square"), "--iris-shape", f.get("iris_shape", "square"),
                "--pupil-shape", f.get("pupil_shape", "square"), "--pupil-size", f.get("pupil_size", 0.5),
                "--highlight", "yes" if f.get("highlight") else "no",
                "--mouth-shape", f.get("mouth_shape", "soft")]
        out.append(("face parts", "add_face_parts.py", args))
        current = names["parts"]
    m = look["mood"]
    args = ["--blend", current, "--out", names["mood"], "--express", m.get("express", 1.0), "--hold", m.get("hold", 1),
            "--seconds", opts["seconds"]]
    args += ["--plan", opts["plan"]] if opts.get("plan") else ["--mood", opts["mood"]]
    if opts.get("base"):
        args += ["--base", opts["base"]]
    out.append(("mood", "apply_mood.py", args))
    current = names["mood"]
    if opts.get("hair"):
        out.append(("hair", "hair_physics.py", ["--blend", current, "--map", opts["hair"], "--out", names["hair"],
                                                 "--preset", look["hair"]["preset"], "--wind", look["hair"].get("wind", "none")]))
        current = names["hair"]
    if look.get("shading"):
        args = ["--blend", current, "--out", names["shade"], "--look", look["shading"]]
        if look.get("outline"):
            args += ["--outline", look["outline"]]
        out.append(("shading", "apply_shader.py", args))
        current = names["shade"]
    return out


def stage_shot(look, shot_id, blend, seconds, shot_size="MS") -> dict:
    shot = {"schema": "bs.shot.v1", "id": shot_id, "style": "minecraft-blocky", "shot_size": shot_size,
            "frames": int(round(seconds * 24)) + 1, "fps": 24, "quality": "preview", "resolution": [960, 540],
            "subject": {"blend": str(blend)}}
    shot.update(look["shot"])
    return shot


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bfs.look")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    b = sub.add_parser("build")
    b.add_argument("--look", required=True)
    b.add_argument("--blend", required=True)
    b.add_argument("--face", help="face map; not needed with --blend main:<target>")
    b.add_argument("--hair")
    which = b.add_mutually_exclusive_group(required=True)
    which.add_argument("--mood")
    which.add_argument("--plan")
    b.add_argument("--base")
    b.add_argument("--seconds", type=float, default=2.0)
    b.add_argument("--code", required=True)
    b.add_argument("--out-dir", required=True)
    b.add_argument("--shot-size", default="MS")
    b.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    from . import blender_run, facemap, models, saveguard

    try:
        if a.cmd == "list":
            for path in sorted((data_root() / "looks").glob("*.json")):
                q = load(path.stem)
                print(f"{q['id']:<10} {q['title']:<15} {q.get('note', '')}")
            return 0
        look = load(a.look)
        if a.blend.startswith(models.PREFIX):           # a look adds its own parts, so it starts from the plain file
            if not a.face:
                a.face = models.resolve(a.blend, "face_map")
            a.blend = models.resolve(a.blend, "plain")
        if not a.face:
            raise LookError("give --face (the character's face map)")
        face_map = facemap.load(a.face)
        folder = Path(a.out_dir).resolve()
        names, shot_path, number = file_names(folder, a.code)
        for path in names.values():
            saveguard.check_write_path(path)
        opts = {"blend": a.blend, "face": a.face, "hair": a.hair, "mood": a.mood, "plan": a.plan, "base": a.base,
                "seconds": a.seconds}
        plan = steps(look, face_map, opts, names)
        last = next(args[args.index("--out") + 1] for _, _, args in reversed(plan))
        shot = stage_shot(look, f"{a.code}_SC01_SH900", last, a.seconds, a.shot_size)
        saveguard.check_write_path(shot_path)
        here = Path(__file__).resolve().parent / "blender"
        for label, script, args in plan:
            print(f"{label:<11} {script} {' '.join(str(x) for x in args)}")
            if a.dry_run:
                continue
            folder.mkdir(parents=True, exist_ok=True)
            result = blender_run.run(here / script, args, timeout=900)
            if not result.ok:
                print(blender_run.log_tail(result.log_path), file=sys.stderr)
                raise LookError(f"the {label} step failed; the earlier files are kept")
        if not a.dry_run:
            saveguard.prepare_write(shot_path).write_text(json.dumps(shot, indent=2) + "\n", encoding="utf-8")
        print(f"render: python -m bfs blender run stage/blender/stage_apply.py -- --shot \"{shot_path}\" "
              f"--out <renders folder>/{a.code}_SC01_SH900_render_v{number}")
        return 0
    except (LookError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
