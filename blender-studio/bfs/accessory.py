"""Accessories for characters: a real 3D cap, hood, headband, glasses, scarf, sash, belt, cape, backpack, shoulder pads or
wrist band, made in Blender, bent onto the body and kept on one bone so it moves with that bone.

    python -m bfs.accessory list
    python -m bfs.accessory add --character <blend> [--item <name> [--colour r,g,b]]... --out library\\characters\\<new>.blend
    python -m bfs.accessory check --character <blend> [--report <json>]

`add` writes a NEW character file: the source is only read. Every accessory is a mesh named ACC_<item>_<part> with the
property bfs_part = "accessory", parented to one bone of the character's armature (parent type BONE) so it follows that
bone. Its geometry is placed on the body's real surface at rest (nearest-point conform, then thickness and soft edges),
so it is not sunk into the body and does not float.

Bones are found by name: ALIASES in bfs.animguard (the block rig, Roblox R15 and the smooth humanoid's deform bones)
plus EXTRA_ALIASES below. A bone that a character does not have is reported, never guessed.

`check` poses the character (rest, head turned, arm and leg moved) and measures, for every accessory and every pose:
  sink    the deepest any vertex of the accessory lies inside the body      limit SINK_LIMIT_M (5 mm)
  float   the closest any vertex lies to the body                           limit FLOAT_LIMIT_M (1.5 cm)
  bone    the parent bone is the one the item says                          must match
  texture its material has a noise, voronoi, checker or image texture feeding the colour or the bump
Anything the checker does not measure is listed under "not_checked" in the report.

Pure Python: the judging and the argument parsing are tested without Blender (bfs\\tests\\test_accessory.py).
"""

import argparse
import json
import sys
from pathlib import Path

from . import animguard, paths, saveguard

SCHEMA = "bs.accessory.v1"
ADD_SCRIPT = Path(__file__).resolve().parent / "blender" / "add_accessory.py"

SINK_LIMIT_M = 0.005          # deepest allowed inside the body, metres (the scene check flags 2 cm)
FLOAT_LIMIT_M = 0.015         # closest allowed to the body; more than this and nothing touches
TEXTURE_NODES = ("TEX_NOISE", "TEX_VORONOI", "TEX_CHECKER", "TEX_IMAGE")

# bones the standard alias table does not name (Rigify deform bones and the R15 names that are not in ALIASES)
EXTRA_ALIASES = {
    "upper_arm.L": ("DEF-upper_arm.L",),
    "forearm.L": ("DEF-forearm.L",),
    "upper_arm.R": ("DEF-upper_arm.R",),
    "forearm.R": ("DEF-forearm.R",),
    "hand.L": ("DEF-hand.L",),
    "hand.R": ("DEF-hand.R",),
}

# standard keys each item needs (the Blender side gets them resolved to the character's own bone names)
KEYS = ("head", "neck", "chest", "spine", "hips", "upper_arm.L", "upper_arm.R", "forearm.L", "forearm.R")

# name: bone (standard key), sides (one object per side), shape (see add_accessory.py), texture, colour (sRGB 0..1)
ITEMS = {
    "cap": {"bone": "head", "shape": "cap", "texture": "knit", "colour": [0.13, 0.26, 0.42],
            "description": "a dome cap over the top of the head, with a short brim"},
    "hood": {"bone": "head", "shape": "hood", "texture": "knit", "colour": [0.26, 0.18, 0.10],
             "description": "a hood over the head and down the back of the neck"},
    "headband": {"bone": "head", "shape": "headband", "texture": "knit", "colour": [0.70, 0.12, 0.12],
                 "description": "a band round the head above the eyes"},
    "glasses": {"bone": "head", "shape": "glasses", "texture": "metal", "colour": [0.05, 0.05, 0.06],
                "description": "two round frames and a bridge on the face"},
    "scarf": {"bone": "neck", "shape": "scarf", "texture": "knit", "colour": [0.72, 0.52, 0.14],
              "description": "a wrap round the neck with a tail down the chest"},
    "sash": {"bone": "hips", "shape": "sash", "texture": "weave", "colour": [0.50, 0.08, 0.10],
             "description": "a band across the waist that dips from front to back"},
    "belt": {"bone": "hips", "shape": "belt", "texture": "leather", "colour": [0.22, 0.14, 0.08],
             "description": "a flat band round the hips"},
    "cape": {"bone": "chest", "shape": "cape", "texture": "weave", "colour": [0.42, 0.03, 0.05],
             "description": "a sheet hanging from the shoulders down the back"},
    "backpack": {"bone": "chest", "shape": "backpack", "texture": "leather", "colour": [0.20, 0.22, 0.12],
                 "description": "a box bag on the upper back"},
    "shoulder-pads": {"bone": "upper_arm", "sides": True, "shape": "pad", "texture": "leather",
                      "colour": [0.12, 0.12, 0.13], "description": "a dome on each shoulder"},
    "wrist-band": {"bone": "forearm", "sides": True, "shape": "wrist", "texture": "knit", "colour": [0.90, 0.90, 0.90],
                   "description": "a band round each wrist"},
}
ITEM_NAMES = tuple(ITEMS)
TEXTURES = ("knit", "weave", "leather", "metal")


class AccessoryError(ValueError):
    pass


# ------------------------------------------------------------------ bones

def resolve_bone(key, bone_names, weighted=None) -> str | None:
    """The character's own name for a standard key (`upper_arm.L`, `head` ...), or None when it has no such bone.
    With `weighted` (the bones the body's skin is weighted to) a name that the skin uses wins over one that does not
    (a Rigify rig has control bones called head and neck that move nothing)."""
    have = set(bone_names)
    names = [n for n in animguard.ALIASES.get(key, ()) + EXTRA_ALIASES.get(key, ()) if n in have]
    if weighted is not None:
        for name in names:
            if name in weighted:
                return name
    return names[0] if names else None


# where a rig has no bone for a key, the nearest one it does have (R15: no neck, no chest). Stated, not hidden: the
# report names the bone each accessory is on.
FALLBACK = {"chest": "spine", "neck": "head"}


def bones_for(bone_names, weighted=None) -> dict:
    """{standard key: the character's bone name or None} for every key the items use. A missing chest or neck takes
    the fallback bone in FALLBACK."""
    out = {key: resolve_bone(key, bone_names, weighted) for key in KEYS}
    for key, alt in FALLBACK.items():
        if out[key] is None and out.get(alt) is not None:
            out[key] = out[alt]
    return out


def bone_key_for(item, side=None) -> str:
    key = ITEMS[item]["bone"]
    if ITEMS[item].get("sides"):
        if side not in ("L", "R"):
            raise AccessoryError(f"{item} is made for each side: give L or R")
        return f"{key}.{side}"
    return key


# ------------------------------------------------------------------ arguments and plans

def parse_colour(text) -> list:
    try:
        values = [float(v) for v in str(text).split(",")]
    except ValueError as exc:
        raise AccessoryError(f"a colour is r,g,b with numbers 0 to 1, not {text!r}") from exc
    if len(values) != 3 or not all(0.0 <= v <= 1.0 for v in values):
        raise AccessoryError(f"a colour is r,g,b with three numbers 0 to 1, not {text!r}")
    return values


def parse_add(argv) -> list:
    """--item and --colour in order: a --colour belongs to the --item before it. Returns [{"item", "colour"}]."""
    items, i = [], 0
    argv = list(argv)
    while i < len(argv):
        flag = argv[i]
        if flag == "--item":
            if i + 1 >= len(argv):
                raise AccessoryError("--item needs a name")
            name = argv[i + 1]
            if name not in ITEMS:
                raise AccessoryError(f"no accessory {name!r}; have {', '.join(ITEM_NAMES)}")
            items.append({"item": name, "colour": None})
            i += 2
        elif flag == "--colour":
            if not items:
                raise AccessoryError("--colour must follow an --item")
            if i + 1 >= len(argv):
                raise AccessoryError("--colour needs r,g,b")
            items[-1]["colour"] = parse_colour(argv[i + 1])
            i += 2
        else:
            raise AccessoryError(f"bad argument {flag!r}")
    if not items:
        raise AccessoryError("give at least one --item")
    return items


def make_plan(items, character, out) -> dict:
    """The plan the Blender side reads: every object to make, with its bone and colour."""
    if not items:
        raise AccessoryError("no items")
    objects = []
    for entry in items:
        spec = ITEMS[entry["item"]]
        colour = entry.get("colour") or spec["colour"]
        sides = ("L", "R") if spec.get("sides") else (None,)
        for side in sides:
            key = bone_key_for(entry["item"], side)
            objects.append({"item": entry["item"], "shape": spec["shape"], "texture": spec["texture"],
                            "colour": [float(c) for c in colour], "key": key, "side": side})
    return {"schema": SCHEMA, "character": str(character), "out": str(out), "objects": objects}


def validate_plan(plan) -> list:
    problems = []
    if not isinstance(plan, dict) or plan.get("schema") != SCHEMA:
        return [f"plan schema must be {SCHEMA}"]
    for obj in plan.get("objects", []):
        if obj.get("shape") not in {spec["shape"] for spec in ITEMS.values()}:
            problems.append(f"{obj.get('item')}: unknown shape {obj.get('shape')}")
        if obj.get("texture") not in TEXTURES:
            problems.append(f"{obj.get('item')}: texture must be one of {TEXTURES}")
    return problems


# ------------------------------------------------------------------ judging (pure)

def judge(measure) -> dict:
    """measure: the Blender side's report for every accessory object:
        {"objects": [{"name", "item", "expect_bone", "bone", "parent_type", "textured", "material",
                       "poses": [{"pose", "sink_m", "float_m", "verts"}]}],
         "missing_bones": [...]}
    Returns {"ok", "items": {item: {...}}, "checks": [...], "not_checked": [...]} with one line per check."""
    checks, items, not_checked = [], {}, []
    limits = {"sink_m": SINK_LIMIT_M, "float_m": FLOAT_LIMIT_M}
    for obj in measure.get("objects", []):
        name = obj["name"]
        entry = items.setdefault(obj["item"], {"objects": []})
        entry["objects"].append(name)
        bone_ok = obj.get("bone") == obj.get("expect_bone") and obj.get("parent_type") == "BONE"
        checks.append({"object": name, "check": "bone", "ok": bone_ok,
                       "text": f"{name} is parented to {obj.get('bone')} ({obj.get('parent_type')})"
                               f"{'' if bone_ok else ', expected ' + str(obj.get('expect_bone'))}"})
        tex_ok = bool(obj.get("textured"))
        checks.append({"object": name, "check": "texture", "ok": tex_ok,
                       "text": f"{name} material {obj.get('material')} "
                               f"{'has' if tex_ok else 'has no'} a texture on colour or bump"})
        poses = obj.get("poses") or []
        if not poses:
            checks.append({"object": name, "check": "pose", "ok": False, "text": f"{name}: no pose was measured"})
        for pose in poses:
            sink, flt = float(pose["sink_m"]), float(pose["float_m"])
            checks.append({"object": name, "check": "sink", "pose": pose["pose"], "ok": sink <= SINK_LIMIT_M,
                           "value_m": round(sink, 4),
                           "text": f"{name} at {pose['pose']}: deepest {sink * 100:.2f} cm inside the body "
                                   f"(limit {SINK_LIMIT_M * 100:.1f} cm)"})
            checks.append({"object": name, "check": "float", "pose": pose["pose"], "ok": flt <= FLOAT_LIMIT_M,
                           "value_m": round(flt, 4),
                           "text": f"{name} at {pose['pose']}: closest {flt * 100:.2f} cm from the body "
                                   f"(limit {FLOAT_LIMIT_M * 100:.1f} cm)"})
    for bone in measure.get("missing_bones", []):
        not_checked.append(f"no bone for {bone}: that accessory is not made")
    for item, entry in items.items():
        mine = [c for c in checks if c["object"] in entry["objects"]]
        entry["ok"] = all(c["ok"] for c in mine) if mine else False
    ok = bool(items) and all(e["ok"] for e in items.values()) and not any(not c["ok"] for c in checks)
    return {"schema": SCHEMA, "ok": ok, "limits": limits, "items": items, "checks": checks, "not_checked": not_checked}


# ------------------------------------------------------------------ CLI

def run_add(character, out, items, timeout=600) -> dict:
    out = Path(out)
    saveguard.check_write_path(out)
    src = Path(character)
    if not src.is_file():
        raise AccessoryError(f"no character file {character}")
    plan = make_plan(items, src.resolve(), out.resolve())
    problems = validate_plan(plan)
    if problems:
        raise AccessoryError("; ".join(problems))
    log_dir = paths.logs_dir() / "accessory"
    log_dir.mkdir(parents=True, exist_ok=True)
    plan_path = log_dir / f"{out.stem}.plan.json"
    report = log_dir / f"{out.stem}.report.json"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")
    from . import blender_run
    result = blender_run.run(ADD_SCRIPT, ["--mode", "add", "--plan", plan_path, "--report", report], timeout=timeout)
    if not result.ok or not report.is_file():
        raise AccessoryError(f"Blender could not add the accessories; log {result.log_path}\n"
                             + blender_run.log_tail(result.log_path))
    return json.loads(report.read_text(encoding="utf-8"))


def run_check(character, report_path=None, timeout=600) -> dict:
    src = Path(character)
    if not src.is_file():
        raise AccessoryError(f"no character file {character}")
    log_dir = paths.logs_dir() / "accessory"
    log_dir.mkdir(parents=True, exist_ok=True)
    report = Path(report_path) if report_path else log_dir / f"{src.stem}.check.json"
    from . import blender_run
    result = blender_run.run(ADD_SCRIPT, ["--mode", "check", "--character", src.resolve(), "--report", report],
                             timeout=timeout)
    if not result.ok or not report.is_file():
        raise AccessoryError(f"Blender could not measure it; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    measure = json.loads(report.read_text(encoding="utf-8"))
    verdict = judge(measure)
    verdict["character"] = str(src)
    verdict["measure_report"] = str(report)
    return verdict


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.accessory", description="accessories on characters")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="the accessories and what they are")
    a = sub.add_parser("add", help="write a new character file with accessories added")
    a.add_argument("--character", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--timeout", type=int, default=600)
    c = sub.add_parser("check", help="measure accessories in rest and test poses; exit 1 on a failed check")
    c.add_argument("--character", required=True)
    c.add_argument("--report")
    c.add_argument("--timeout", type=int, default=600)
    args, rest = ap.parse_known_args(argv)
    try:
        if args.command == "list":
            for name in ITEM_NAMES:
                spec = ITEMS[name]
                sides = " (each side)" if spec.get("sides") else ""
                print(f"{name:<14} bone {spec['bone']:<9} {spec['texture']:<8}{sides} {spec['description']}")
            return 0
        if args.command == "add":
            items = parse_add(rest)
            result = run_add(args.character, args.out, items, timeout=args.timeout)
            print(json.dumps(result, indent=2))
            return 0
        if rest:
            raise AccessoryError(f"unknown arguments {rest}")
        verdict = run_check(args.character, args.report, timeout=args.timeout)
        print(json.dumps(verdict, indent=2))
        return 0 if verdict["ok"] else 1
    except (AccessoryError, saveguard.SaveGuardError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
