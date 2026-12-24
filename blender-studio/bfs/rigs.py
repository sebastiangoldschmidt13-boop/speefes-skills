"""Rig templates (schema bs.rig.v1) in data\\rigs\\: load and validate. Pure Python, so it is tested without Blender and
the Blender generators (build_animal.py, build_object.py) read their bones, parents and limits from the template.

A template holds: bones (name, parent, in creation order), limits (degrees, one axis per bone, relative to the rest
pose, bone-local), contact bones (feet), the clip names it supports and what each clip is.

Where the template lives: data\\rigs\\ next to this package's repo root (CODE_ROOT), not paths.repo_root(), because the
templates are code-side data and tests set BFS_REPO_ROOT to a temp folder.
"""

import json
from pathlib import Path

SCHEMA = "bs.rig.v1"
CODE_ROOT = Path(__file__).resolve().parent.parent
RIG_DIR = CODE_ROOT / "data" / "rigs"
AXES = ("x", "y", "z")
KINDS = ("humanoid", "quadruped", "object")
REQUIRED = ("schema", "id", "name", "kind", "units", "bones", "limits", "contact_bones", "clips", "clip_defs")
DEFAULT_RANGE = (-180.0, 180.0)


class RigError(ValueError):
    pass


def rig_path(rig_id, rig_dir=None) -> Path:
    return Path(rig_dir or RIG_DIR) / f"{rig_id}.json"


def load(rig_id_or_path, rig_dir=None) -> dict:
    p = Path(rig_id_or_path)
    if p.suffix != ".json":
        p = rig_path(str(rig_id_or_path), rig_dir)
    data = json.loads(p.read_text(encoding="utf-8"))
    problems = validate(data)
    if problems:
        raise RigError(f"{p.name}: " + "; ".join(problems))
    return data


def bone_names(rig) -> list:
    return [b["name"] for b in rig["bones"]]


def parents(rig) -> dict:
    return {b["name"]: b["parent"] for b in rig["bones"]}


def children_of(rig, name) -> list:
    return [b["name"] for b in rig["bones"] if b["parent"] == name]


def validate(rig) -> list:
    """Every problem found, as short strings. Empty list = valid."""
    out = []
    if not isinstance(rig, dict):
        return ["a template must be a JSON object"]
    for key in REQUIRED:
        if key not in rig:
            out.append(f"missing field '{key}'")
    if out:
        return out
    if rig["schema"] != SCHEMA:
        out.append(f"schema must be {SCHEMA!r}")
    if rig["kind"] not in KINDS:
        out.append(f"kind must be one of {KINDS}")
    if rig["units"] != "m":
        out.append("units must be 'm'")

    # bones and parents
    names = []
    for b in rig["bones"]:
        n = b.get("name")
        if not isinstance(n, str) or not n:
            out.append("a bone has no name")
            continue
        if n in names:
            out.append(f"duplicate bone {n}")
        names.append(n)
    par = {b["name"]: b.get("parent") for b in rig["bones"] if isinstance(b.get("name"), str)}
    roots = [n for n, p in par.items() if p is None]
    if len(roots) != 1:
        out.append(f"exactly one root bone is required, found {roots}")
    for n, p in par.items():
        if p is not None and p not in par:
            out.append(f"bone {n} has parent {p!r} which is not a bone")
    # parents come before children in the list (an armature is built in this order) and there is no cycle
    seen = set()
    for n in names:
        p = par.get(n)
        if p is not None and p not in seen:
            out.append(f"bone {n} is listed before its parent {p}")
        seen.add(n)
    for n in par:
        walk, cur = set(), n
        while cur is not None and cur in par:
            if cur in walk:
                out.append(f"parent cycle through {n}")
                break
            walk.add(cur)
            cur = par[cur]

    # limits
    lo_r, hi_r = rig.get("range_deg", list(DEFAULT_RANGE))
    for name, lim in rig["limits"].items():
        if name not in par:
            out.append(f"limit on {name!r}: not a bone")
            continue
        if lim.get("axis") not in AXES:
            out.append(f"limit on {name}: axis must be x, y or z")
        if "world_axis" in lim and lim["world_axis"] not in AXES:
            out.append(f"limit on {name}: world_axis must be x, y or z")
        lo, hi = lim.get("min_deg"), lim.get("max_deg")
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (lo, hi)):
            out.append(f"limit on {name}: min_deg and max_deg must be numbers")
            continue
        if lo > hi:
            out.append(f"limit on {name}: min_deg {lo} is above max_deg {hi}")
        if lo < lo_r or hi > hi_r:
            out.append(f"limit on {name}: {lo}..{hi} is outside the range {lo_r}..{hi_r}")
        if not lo <= 0.0 <= hi:
            out.append(f"limit on {name}: the rest pose (0) is outside {lo}..{hi}")

    # hinge bones (the joints rigcheck requires to be limited)
    for group, hb in rig.get("hinge_bones", {}).items():
        for b in hb:
            if b not in par:
                out.append(f"hinge bone {b!r} ({group}) is not a bone")
            elif rig["limits"] and b not in rig["limits"]:
                out.append(f"hinge bone {b} ({group}) has no limit in the template")

    # contact bones
    for c in rig["contact_bones"]:
        if c not in par:
            out.append(f"contact bone {c!r} is not a bone")
        elif children_of(rig, c):
            out.append(f"contact bone {c} is not a leaf (it has children)")

    # clips: every listed name has a definition, and the bones a clip keys exist
    for c in rig["clips"]:
        d = rig["clip_defs"].get(c)
        if d is None:
            out.append(f"clip {c!r} is listed but not defined in clip_defs")
            continue
        for b in d.get("bones_keyed", []):
            if b not in par:
                out.append(f"clip {c}: keys bone {b!r} which is not a bone")
    for c in rig["clip_defs"]:
        if c not in rig["clips"]:
            out.append(f"clip_defs holds {c!r} which is not in clips")
    return out
