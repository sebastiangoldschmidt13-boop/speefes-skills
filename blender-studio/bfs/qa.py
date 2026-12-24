"""The quality gate: is a model or shot right? PASS, WARN or FAIL per check, from measured facts. Never a look judgment.

    python -m bfs.qa --blend <file> [--render-dir <frames folder>] [--report <json under projects>] [--samples 5]

It runs bfs/blender/scene_facts.py headless (read only), checks the facts here (pure Python) and, when a frames folder
is given, measures sample frames with the stage's image statistics. Exit code 1 when any check FAILS. A WARN is
something to look at; only the owner judges the look.
"""

import argparse
import json
import sys
from pathlib import Path

PASS, WARN, FAIL, INFO = "PASS", "WARN", "FAIL", "INFO"
HEIGHT_ANY_M = (0.01, 100.0)           # outside this the units are almost certainly wrong
HEIGHT_CHARACTER_M = (0.4, 4.0)
FLOOR_TOL_M = 0.03
SINK_TOL_M = 0.05
HIDDEN_FRACTION = 0.5
STILL_MOVE_M = 0.001


def row(check, status, detail):
    return {"check": check, "status": status, "detail": detail}


def evaluate(facts) -> list:
    out = []
    arm = facts.get("armature")
    if arm is None:
        out.append(row("armature", INFO, "no armature: treated as a prop or a set piece"))
    else:
        if "hips" in arm["bones"]:
            out.append(row("armature", PASS, f"{arm['name']} with {len(arm['bones'])} bones and a main joint (hips)"))
        else:
            out.append(row("armature", WARN, f"{arm['name']} has no bone named hips: give a bone map to measure it"))
    frames = facts.get("per_frame") or []
    heights = [f["body_height_m"] for f in frames if f.get("body_height_m") is not None]
    if heights:
        h = heights[0]
        if not HEIGHT_ANY_M[0] <= h <= HEIGHT_ANY_M[1]:
            out.append(row("size", FAIL, f"height {h} m is outside {HEIGHT_ANY_M}: check the units"))
        elif arm is not None and not HEIGHT_CHARACTER_M[0] <= h <= HEIGHT_CHARACTER_M[1]:
            out.append(row("size", WARN, f"height {h} m is unusual for a character ({HEIGHT_CHARACTER_M} m)"))
        else:
            out.append(row("size", PASS, f"height {h} m"))
        lows = [f["body_min_z_m"] for f in frames if f.get("body_min_z_m") is not None]
        if lows:
            if abs(lows[0]) > FLOOR_TOL_M:
                out.append(row("floor", WARN, f"the body's lowest point at the first frame is z = {lows[0]} m"))
            elif min(lows) < -SINK_TOL_M:
                out.append(row("floor", WARN, f"the body sinks to z = {min(lows)} m in some frame"))
            else:
                out.append(row("floor", PASS, f"on the floor (lowest sampled z {min(lows)} m)"))
    scaled = [o for o in facts.get("objects", []) if o["type"] in ("MESH", "ARMATURE")
              and any(abs(s - 1.0) > 1e-4 for s in o["scale"])]
    out.append(row("scale", WARN, "unapplied scale on " + ", ".join(o["name"] for o in scaled)) if scaled
               else row("scale", PASS, "every mesh and armature has scale 1"))
    buried = []
    for name, rows in (facts.get("hidden") or {}).items():
        worst = max(r["inside_fraction"] for r in rows)
        if worst >= HIDDEN_FRACTION:
            buried.append(f"{name} ({worst:.0%} inside the body)")
    if facts.get("hidden"):
        out.append(row("buried parts", WARN, "will not show: " + ", ".join(buried)) if buried
                   else row("buried parts", PASS, "no other mesh is mostly inside the body"))
    tex = facts.get("textures") or []
    missing = [t for t in tex if not t["ok"]]
    if missing:
        out.append(row("textures", FAIL, "missing: " + ", ".join(f"{t['material']}:{t['image']}" for t in missing)))
    elif tex:
        out.append(row("textures", PASS, f"{len(tex)} image texture(s) have pixels"))
    if arm is not None:
        if not arm.get("has_action"):
            out.append(row("motion", INFO, "no animation on the armature"))
        elif facts.get("largest_bone_move_m", 0.0) < STILL_MOVE_M:
            out.append(row("motion", WARN, "there is an action but nothing moves in the sampled frames"))
        else:
            out.append(row("motion", PASS, f"bones move up to {facts['largest_bone_move_m']} m"))
    return out


def evaluate_frames(frame_stats) -> list:
    """frame_stats: [{"file": name, "black": bool, "mean_luma": float, "changed_from_first": bool}]."""
    if not frame_stats:
        return [row("render", FAIL, "no frames were found")]
    black = [f["file"] for f in frame_stats if f["black"]]
    if black:
        return [row("render", FAIL, "black or empty frames: " + ", ".join(black[:5]))]
    out = [row("render", PASS, f"{len(frame_stats)} sampled frames, none black")]
    if len(frame_stats) > 1 and not any(f["changed_from_first"] for f in frame_stats[1:]):
        out.append(row("render motion", WARN, "the sampled frames are identical"))
    return out


def measure_frames(folder, samples=5) -> list:
    """Sampled frame_*.png files of a folder measured with stage.imgstats (needs numpy and Pillow)."""
    import numpy as np

    from stage import imgstats

    files = sorted(Path(folder).glob("frame_*.png"))
    if not files:
        return []
    picks = sorted({int(round(i * (len(files) - 1) / max(1, samples - 1))) for i in range(samples)})
    first, out = None, []
    for i in picks:
        img = imgstats.load_rgb(files[i])
        s = imgstats.stats(img)
        if first is None:
            first = img
        out.append({"file": files[i].name, "black": not imgstats.not_black(s),
                    "mean_luma": float(np.mean(imgstats.luma(img))),
                    "changed_from_first": bool(np.abs(img - first).mean() > 1e-4)})
    return out


def worst(rows) -> str:
    statuses = {r["status"] for r in rows}
    return FAIL if FAIL in statuses else WARN if WARN in statuses else PASS


def main(argv=None) -> int:
    from bfs import blender_run, models, paths, saveguard

    p = argparse.ArgumentParser(prog="python -m bfs.qa", description="Check that a model or shot is right.")
    p.add_argument("--blend", required=True)
    p.add_argument("--render-dir")
    p.add_argument("--report", help="JSON under projects; default: projects/_checks/qa_<name>_<time>.json")
    p.add_argument("--samples", type=int, default=5)
    p.add_argument("--timeout", type=int, default=600)
    a = p.parse_args(argv)
    import datetime

    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    blend = Path(models.resolve(a.blend)).resolve()
    base = paths.projects_dir() / "_checks"
    facts_path = base / f"facts_{blend.stem}_{stamp}.json"
    report_path = Path(a.report).resolve() if a.report else base / f"qa_{blend.stem}_{stamp}.json"
    saveguard.check_write_path(report_path)
    script = Path(__file__).resolve().parent / "blender" / "scene_facts.py"
    result = blender_run.run(script, ["--blend", blend, "--report", facts_path, "--samples", a.samples],
                             timeout=a.timeout)
    if not result.ok or not facts_path.is_file():
        print(blender_run.log_tail(result.log_path), file=sys.stderr)
        print("QA could not collect the facts", file=sys.stderr)
        return 1
    rows = evaluate(json.loads(facts_path.read_text(encoding="utf-8")))
    if a.render_dir:
        rows += evaluate_frames(measure_frames(a.render_dir, a.samples))
    report = {"schema": "bs.qa.v1", "blend": str(blend), "render_dir": a.render_dir, "result": worst(rows),
              "checks": rows}
    saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    for r in rows:
        print(f"{r['status']:<4}  {r['check']:<14} {r['detail']}")
    print(f"RESULT {report['result']}  ({report_path})")
    return 1 if report["result"] == FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
