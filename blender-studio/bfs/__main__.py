"""python -m bfs <command>   (see CONTRACT.md, section bfs)

  new-project --code IKF --title "..." --target {minecraft,roblox,own-game,film,other} [--fps 24] [--res 1920x1080]
  new-scene   --project IKF --scene 1
  new-shot    --project IKF --scene 1 --shot 10 [--frames 120]
  name        --project IKF --scene 1 --shot 10 --task anim [--version N] [--ext blend] [--path]
  check-name  <file> [--kind K]            exit 0 if the name is valid, 1 if not
  blender run [--timeout S] <script.py> [-- script args]
  character build {blocky,r15,stylized} [--timeout S] [--no-card] [--jaw-style {strip,hinged,rear}] [--face-rig]
  apply-curves --project IKF --scene 1 --shot 10 --character CHR-003 [--mouth m.json] [--idle i.json] [--task anim]
               [--max-jaw-deg 8]
  rigcheck    <file.blend> [--rig {humanoid-blocky,quadruped-blocky,object-hinge}] [--timeout S]   JSON on stdout; exit 0 all checks pass, 1 a check failed, 1 on a tool error
  handoff     --project IKF
"""

import argparse
import json
import sys
from pathlib import Path

from . import blender_run, characters, handoff, naming, paths, projects, rigcheck


def _print(obj) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False) if isinstance(obj, (dict, list)) else obj)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m bfs", description="Blender Studio pipeline")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("new-project", help="create projects/<CODE> and its vault twin note")
    s.add_argument("--code", required=True)
    s.add_argument("--title", required=True)
    s.add_argument("--target", required=True, choices=projects.TARGETS)
    s.add_argument("--fps", type=int, default=24)
    s.add_argument("--res", default="1920x1080")

    s = sub.add_parser("new-scene", help="create scenes/SCnn and its scene memory note")
    s.add_argument("--project", required=True)
    s.add_argument("--scene", required=True)

    s = sub.add_parser("new-shot", help="create the SHnnn folder and its shot card")
    s.add_argument("--project", required=True)
    s.add_argument("--scene", required=True)
    s.add_argument("--shot", required=True)
    s.add_argument("--frames", type=int, default=projects.DEFAULT_SHOT_FRAMES)

    s = sub.add_parser("name", help="print the next file name for a task in a shot")
    s.add_argument("--project", required=True)
    s.add_argument("--scene", required=True)
    s.add_argument("--shot", required=True)
    s.add_argument("--task", required=True)
    s.add_argument("--version", type=int)
    s.add_argument("--ext", default="blend")
    s.add_argument("--path", action="store_true", help="print the full path instead of the bare name")

    s = sub.add_parser("check-name", help="exit 0 if the file name matches a CONTRACT pattern, 1 if not")
    s.add_argument("file")
    s.add_argument("--kind", choices=naming.KINDS)

    s = sub.add_parser("blender", help="run Blender headless")
    bsub = s.add_subparsers(dest="blender_command", required=True)
    r = bsub.add_parser("run", help="blender -b --factory-startup --python <script> [-- args]")
    r.add_argument("--timeout", type=int, default=blender_run.DEFAULT_TIMEOUT)
    r.add_argument("--blend", help="open this .blend first (read only; saving is up to the guarded script)")
    r.add_argument("script")
    r.add_argument("script_args", nargs=argparse.REMAINDER)

    s = sub.add_parser("character", help="character library")
    csub = s.add_subparsers(dest="character_command", required=True)
    b = csub.add_parser("build", help="build a base character into library/characters")
    b.add_argument("kind", choices=sorted(characters.KINDS))
    b.add_argument("--timeout", type=int, default=blender_run.DEFAULT_TIMEOUT)
    b.add_argument("--no-card", action="store_true", help="do not write the vault card")
    b.add_argument("--jaw-style", choices=characters.JAW_STYLES,
                   help="blocky and r15 only: strip (default for blocky: one head block, mouth strip on its face), "
                        "hinged (default for r15) or rear (the v001 hinge)")
    b.add_argument("--face-rig", action="store_true",
                   help="blocky only: eye_L/eye_R blocks that can look around and lid_L/lid_R blocks that blink (bfs/face.py)")

    s = sub.add_parser("apply-curves", help="key a library character from mouth and idle JSON, save as a shot file")
    s.add_argument("--project", required=True)
    s.add_argument("--scene", required=True)
    s.add_argument("--shot", required=True)
    s.add_argument("--character", required=True, help="CHR-003 or a slug such as stylized-base")
    s.add_argument("--mouth")
    s.add_argument("--idle")
    s.add_argument("--task", default="anim")
    s.add_argument("--start-frame", type=int, default=1)
    s.add_argument("--max-jaw-deg", type=float, default=None,
                   help="ceiling for the jaw angle in degrees (default 8, curves.DEFAULT_MAX_JAW_DEG)")
    s.add_argument("--timeout", type=int, default=blender_run.DEFAULT_TIMEOUT)

    s = sub.add_parser("rigcheck", help="check a character .blend (headless, read only); JSON on stdout, exit 1 if a check fails")
    s.add_argument("blend")
    s.add_argument("--timeout", type=int, default=120)
    s.add_argument("--rig", help="rig template id or path (data/rigs); default: the armature property bfs_rig, then the file name prefix CHR-/ANM-/OBJ-, then humanoid-blocky")

    s = sub.add_parser("handoff", help="write handoff/shotlist.csv and handoff/handoff.json")
    s.add_argument("--project", required=True)
    return p


def cmd_blender_run(a) -> int:
    args = list(a.script_args)
    if args and args[0] == "--":
        args = args[1:]
    result = blender_run.run(a.script, args, timeout=a.timeout, blend=a.blend)
    print(f"log: {result.log_path}")
    print(f"seconds: {result.seconds}")
    if result.timed_out:
        print(f"TIMED OUT after {a.timeout} s, Blender was killed", file=sys.stderr)
    if result.script_error:
        print("SCRIPT FAILED: the log has a Python traceback", file=sys.stderr)
    if not result.ok:
        print(blender_run.log_tail(result.log_path), file=sys.stderr)
        return 1
    return 0


def cmd_apply_curves(a) -> int:
    src = characters.latest_file(a.character)
    info = projects.next_name(a.project, a.scene, a.shot, a.task)
    script = Path(__file__).resolve().parent / "blender" / "apply_curves.py"
    report = paths.logs_dir() / f"{info['name']}.apply.json"
    args = ["--blend", src, "--out", info["path"], "--report", report, "--start-frame", a.start_frame]
    if a.mouth:
        args += ["--mouth", a.mouth]
    if a.idle:
        args += ["--idle", a.idle]
    if a.max_jaw_deg is not None:
        args += ["--max-jaw-deg", a.max_jaw_deg]
    result = blender_run.run(script, args, timeout=a.timeout)
    if not result.ok:
        print(blender_run.log_tail(result.log_path), file=sys.stderr)
        print(f"apply-curves failed, log {result.log_path}", file=sys.stderr)
        return 1
    _print({"saved": info["path"], "report": json.loads(report.read_text(encoding="utf-8")), "log": result.log_path})
    return 0


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    try:
        if a.command == "new-project":
            _print(projects.new_project(a.code, a.title, a.target, a.fps, a.res))
        elif a.command == "new-scene":
            _print(projects.new_scene(a.project, a.scene))
        elif a.command == "new-shot":
            _print(projects.new_shot(a.project, a.scene, a.shot, a.frames))
        elif a.command == "name":
            info = projects.next_name(a.project, a.scene, a.shot, a.task, a.version, a.ext)
            print(info["path"] if a.path else info["name"])
        elif a.command == "check-name":
            ok, message = naming.check_name(a.file, a.kind)
            print(("ok: " if ok else "not ok: ") + message)
            return 0 if ok else 1
        elif a.command == "blender":
            return cmd_blender_run(a)
        elif a.command == "character":
            info = characters.build(a.kind, a.timeout, card=not a.no_card, jaw_style=a.jaw_style, face_rig=a.face_rig)
            rep = info["report"]
            summary = {k: rep[k] for k in ("id", "kind", "file", "preview", "height_m", "triangles", "rig_source",
                                           "file_bytes", "preview_bytes", "walk_max_vertex_shift_m", "jaw_style",
                                           "jaw_bone_head_tail_m") if k in rep}
            summary["log"] = info["log"]
            summary["seconds"] = info["seconds"]
            if "card" in info:
                summary["card"] = info["card"]
            _print(summary)
        elif a.command == "apply-curves":
            return cmd_apply_curves(a)
        elif a.command == "rigcheck":
            result = rigcheck.check(a.blend, a.timeout, a.rig)
            _print(result)
            return 0 if result["ok"] else 1
        elif a.command == "handoff":
            _print(handoff.write_handoff(a.project))
    except (projects.ProjectError, characters.CharacterError, rigcheck.RigcheckError, blender_run.BlenderNotFound,
            FileNotFoundError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
