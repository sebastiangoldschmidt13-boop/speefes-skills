"""Hyperreal gate: check a built Blender scene against the four layers of a photoreal still, in order.

    python -m bfs.hyperreal check --blend <file.blend> [--out <new report.json>]    read the file (headless) and judge it
    python -m bfs.hyperreal judge --facts <facts.json> [--out <new report.json>]   judge facts already read (no Blender)

Layers, in the order the article gives them (see skills\\bfs-hyperreal-gate): 1 scene, 2 materials, 3 light and camera,
4 finish. Each fault names the layer, the check, the detail and the skill that fixes it. Nothing here looks at a picture:
what the eye sees is listed under not_checked, and it stays the owner's gate.

Exit codes: 0 no faults, 1 faults, 2 could not run (no facts, or the file could not be read).
Thresholds marked "house value" are ours, not measured or sourced; they can be changed in one place below.
"""

import argparse
import datetime
import json
import sys
from pathlib import Path

from . import blender_run, paths, saveguard

SCHEMA = "bs.hyperreal.report.v1"
SCRIPT = Path(__file__).resolve().parent / "blender" / "hyperreal_facts.py"

GLASS_BOUNCES_MIN = 8             # house value, unverified: fewer transmission bounces reads glass dark
HARD_LIGHT_SIZE_M = 0.05          # house value, unverified: area light smaller than this reads hard
EFFECTS_STACK_FAULT = 3           # house value, unverified: article says finish with restraint
TEXTURE_HEAVY_PX = 4096           # house value, unverified: a map above this is heavy for a prop
HUGE_OBJECT_M = 60.0              # from bfs-reality: nothing over 60 m (sets, sky and floor excepted)
FINISH_EFFECT_WORDS = ("Glare", "Lensdist", "Vignette", "Bloom", "Grain", "Defocus", "Kuwahara")

FIX = {
    "scene": "bfs-scene-check",
    "materials": "bfs-pbr-materials",
    "glass": "bfs-stage-camera-light",
    "texture": "bfs-texture-stack",
    "light": "bfs-photo-light",
    "camera": "bfs-stage-camera-light",
    "finish": "bfs-edit-finish",
}

NOT_CHECKED = [
    "reference match: silhouettes, shapes and sizes against the photo (run bfs-photo-match on a render)",
    "natural imperfections: dust, fingerprints, scratches and spills placed where they would occur (no number for it)",
    "glass look in a render and render noise or grain as seen (run a small render and look)",
    "bokeh and focus quality in a render (look at a render)",
    "texture scale against the reference photo (the mapping node is only counted here)",
    "material albedo and roughness values (bfs-pbr-materials scan owns them)",
    "inside, floating and untextured pieces (run python -m bfs.realcheck on the take)",
    "whether the picture looks real to the eye: the owner's gate, no tool passes it",
]


def _fault(layer, check, detail, fix):
    return {"layer": layer, "check": check, "detail": detail, "fix": fix, "fix_skill": FIX[fix]}


def _unit_faults(facts, faults, notes):
    scene = facts.get("scene") or {}
    system = scene.get("unit_system")
    scale = scene.get("scale_length")
    if system is not None and system != "METRIC":
        faults.append(_fault("1 scene", "units", f"unit system is {system}, not METRIC", "scene"))
    if scale is not None and abs(float(scale) - 1.0) > 1e-6:
        faults.append(_fault("1 scene", "unit scale",
                             f"scale_length is {scale}; one Blender unit must be one metre (studio standard)", "scene"))
    if system is None and scale is None:
        notes.append("scene units not readable in this Blender version")


def _object_faults(facts, faults, notes):
    obj = facts.get("objects") or {}
    if obj.get("meshes", 0) == 0:
        faults.append(_fault("1 scene", "objects", "the scene has no mesh objects", "scene"))
    for item in obj.get("over_60m", []):
        notes.append(f"object {item['name']} is {item['max_dimension_m']} m across: check its size against the reference")


def _material_faults(facts, faults, notes):
    obj = facts.get("objects") or {}
    missing = obj.get("without_material", [])
    if missing:
        shown = ", ".join(missing[:8]) + (" ..." if len(missing) > 8 else "")
        faults.append(_fault("2 materials", "no material", f"mesh objects with no material: {shown}", "materials"))

    mats = facts.get("materials") or []
    glass = []
    for m in mats:
        if m.get("uses_nodes") is False:
            faults.append(_fault("2 materials", "material without nodes",
                                 f"{m['name']} does not use nodes, so it renders flat", "materials"))
        if m.get("uses_nodes") and m.get("has_principled") is False:
            notes.append(f"material {m['name']} has nodes but no Principled BSDF: check what it shades with")
        rough = m.get("roughness")
        if rough is not None and (rough <= 0.0 or rough >= 1.0):
            notes.append(f"material {m['name']} roughness is {rough}: mirror or chalk; bfs-pbr-materials scan names it")
        tr = m.get("transmission")
        if tr is not None and tr > 0.5:
            glass.append(m["name"])
        for img in m.get("image_textures", []):
            size = img.get("size") or [0, 0]
            if max(size) > TEXTURE_HEAVY_PX:
                notes.append(f"texture {img['image']} is {size[0]} x {size[1]} px: heavy for anything but a hero")
        if m.get("image_textures") and not m.get("mapping_nodes"):
            notes.append(f"material {m['name']} has image textures and no mapping node: texture scale is left to chance")

    lp = facts.get("light_paths") or {}
    tb = lp.get("transmission_bounces")
    if glass:
        if tb is None:
            notes.append(f"glass ({', '.join(glass)}) not judged: light bounces unreadable (not Cycles?)")
        elif tb < GLASS_BOUNCES_MIN:
            # Demoted to a note: the glass render check (2 vs 12 bounces) showed no visible change, so 8 is unproven
            notes.append(f"glass {', '.join(glass)} with {tb} transmission bounces; the house value {GLASS_BOUNCES_MIN} "
                         "is unproven (no visible change in the glass check): look at a render")


def _light_camera_faults(facts, faults, notes):
    cam = facts.get("camera") or {}
    if not cam.get("exists"):
        faults.append(_fault("3 light and camera", "camera", "the scene has no camera", "camera"))
    elif cam.get("dof_enabled"):
        focus_obj = cam.get("focus_object")
        dist = cam.get("focus_distance")
        if not focus_obj:
            # Blender's default focus distance is 10 m: with no focus object it is a fixed guess, not the subject
            faults.append(_fault("3 light and camera", "depth of field",
                                 f"depth of field is on for {cam.get('name')} with no focus object: focus is a fixed "
                                 f"distance ({dist} m), not the subject", "camera"))
    elif cam.get("exists"):
        notes.append("depth of field is off: fine for a plain still, but the photo look usually needs it")

    world = facts.get("world") or {}
    env = world.get("environment_textures") or []
    lights = facts.get("lights") or []
    if env:
        bad = [e["name"] for e in env if not e.get("image")]
        if bad:
            faults.append(_fault("3 light and camera", "environment image",
                                 f"environment texture with no image: {', '.join(bad)}", "light"))
        else:
            notes.append("lit by an environment texture (HDRI): check the sun and sky match the photo")
    elif not lights:
        faults.append(_fault("3 light and camera", "light",
                             "no HDRI or environment texture and no lights: the scene is dark", "light"))
    else:
        notes.append("lit by lights only, no HDRI: arrange area lights as a photo set would (article: light like a photoshoot)")

    for light in lights:
        if light.get("type") == "AREA" and light.get("size") is not None and light["size"] < HARD_LIGHT_SIZE_M:
            notes.append(f"area light {light['name']} is {light['size']} m: a hard light, check the shadows (house value)")


def _finish_faults(facts, faults, notes):
    view = facts.get("view") or {}
    vt = view.get("view_transform")
    if vt is None:
        notes.append("colour view transform not readable")
    elif vt == "Standard":
        faults.append(_fault("4 finish", "view transform",
                             "view transform is Standard; a photoreal still expects AgX or Filmic (house value)", "finish"))
    exp = view.get("exposure")
    if exp is not None and abs(exp) > 1e-6:
        notes.append(f"exposure is {exp}: check the frame is neither blown nor muddy")

    comp = facts.get("compositor") or {}
    if not comp.get("tree_readable"):
        notes.append("compositor tree not readable in this Blender: finish effects not counted")
        return
    if comp.get("group") and "NodeGroupOutput" not in comp.get("node_ids", []):
        # Found by test: Blender 5.2 compositor output is a Group Output node; without it a composited render writes no picture
        faults.append(_fault("4 finish", "no output node",
                             "the compositor has no output (Group Output) node, so a composited render writes no picture",
                             "finish"))
    effects = [n for n in comp.get("node_ids", []) if any(w in n for w in FINISH_EFFECT_WORDS)]
    if len(effects) >= EFFECTS_STACK_FAULT:
        faults.append(_fault("4 finish", "stacked effects",
                             f"{len(effects)} finish effects in the compositor; the article asks for restraint", "finish"))
    elif effects:
        notes.append(f"{len(effects)} finish effect(s) in the compositor: keep grain and vignette light")


def judge(facts, blend=None):
    """Judge a facts dict (from hyperreal_facts.py). Pure: no Blender, no files."""
    if not isinstance(facts, dict) or "scene" not in facts:
        return {"schema": SCHEMA, "blend": blend, "faults": [], "notes": [],
                "not_checked": list(NOT_CHECKED), "exit": 2, "error": "facts are missing or not from hyperreal_facts.py"}
    faults, notes = [], []
    _unit_faults(facts, faults, notes)
    _object_faults(facts, faults, notes)
    _material_faults(facts, faults, notes)
    _light_camera_faults(facts, faults, notes)
    _finish_faults(facts, faults, notes)
    for line in facts.get("unreadable", []):
        notes.append(f"not read: {line}")
    report = {
        "schema": SCHEMA,
        "blend": blend or facts.get("blend"),
        "blender_version": facts.get("blender_version"),
        "faults": faults,
        "notes": notes,
        "not_checked": list(NOT_CHECKED),
        "summary": {"faults": len(faults), "notes": len(notes), "layers": ["1 scene", "2 materials",
                                                                          "3 light and camera", "4 finish"]},
    }
    report["exit"] = 1 if faults else 0
    return report


def run_facts(blend, facts_out, timeout=600):
    blend = Path(blend)
    if not blend.is_file():
        raise RuntimeError(f"no such file: {blend}")
    saveguard.check_write_path(facts_out)
    Path(facts_out).parent.mkdir(parents=True, exist_ok=True)
    result = blender_run.run(SCRIPT, ["--blend", blend.resolve(), "--out", Path(facts_out).resolve()],
                             timeout=timeout, blend=None)
    if not result.ok or not Path(facts_out).is_file():
        raise RuntimeError(f"Blender could not read the file; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return json.loads(Path(facts_out).read_text(encoding="utf-8"))


def _default_facts_path(blend):
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    return paths.repo_root() / "projects" / "_checks" / "hyperreal" / f"{Path(blend).stem}_{stamp}.facts.json"


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bfs.hyperreal")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="read a .blend headless and judge it")
    c.add_argument("--blend", required=True)
    c.add_argument("--facts-out", help="new facts file (default: projects\\_checks\\hyperreal\\<name>_<time>.facts.json)")
    c.add_argument("--out", help="new report file")
    j = sub.add_parser("judge", help="judge facts that were already read")
    j.add_argument("--facts", required=True)
    j.add_argument("--out")
    args = ap.parse_args(argv)

    try:
        if args.cmd == "check":
            facts_out = args.facts_out or _default_facts_path(args.blend)
            facts = run_facts(args.blend, facts_out)
            report = judge(facts, blend=str(Path(args.blend).resolve()))
        else:
            facts = json.loads(Path(args.facts).read_text(encoding="utf-8"))
            report = judge(facts)
    except RuntimeError as exc:
        print(json.dumps({"schema": SCHEMA, "exit": 2, "error": str(exc)}, indent=2, ensure_ascii=False))
        return 2

    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        saveguard.check_write_path(args.out)
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return report["exit"]


if __name__ == "__main__":
    sys.exit(main())
