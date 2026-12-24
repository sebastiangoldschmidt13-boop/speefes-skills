"""Rig check for a .blend: `python -m bfs rigcheck <file.blend> [--rig <template>]`.

Blender (headless, read only, with a timeout) collects raw facts with bfs/blender/rigcheck_facts.py;
the judging below is plain Python so it is unit tested without Blender.

Which rig template is checked against (data\\rigs\\*.json, schema bs.rig.v1, see bfs.rigs), first match wins:
  1. --rig <id or path>             humanoid-blocky, quadruped-blocky, object-hinge
  2. the armature object's custom property `bfs_rig` (builds made after 2026-11-29 set it)
  3. the file name prefix           CHR- humanoid-blocky, ANM- quadruped-blocky, OBJ- object-hinge
  4. humanoid-blocky
The result names the template and which of these chose it (`rig`).

Checks (CONTRACT addendum, "Characters and rig"; the bone names, the foot bones and the hinge bones come from the template):
  one_armature        exactly one armature object in the file
  standard_bones      every bone the template lists is present, with the template's parent
  no_zero_length      no bone shorter than MIN_BONE_LENGTH_M
  feet_at_ground      the lowest point of each template contact bone, in the REST pose, is within FEET_TOLERANCE_M of z = 0.
                      A template with no contact bones (a door) has pass = null: not applicable
  scale_one           the armature and every mesh have world scale 1.0, and the scene unit scale is 1.0
  hinge_limits        the template's hinge bones (knees and elbows; a door's hinge) have a rotation limit.
                      Humanoid: REPORTED, not failed, because that template lists no limits (an absent limit is a warning).
                      A template that lists limits: PASS only when every hinge bone carries its limit with the template's range
  template_limits     (only when the template lists limits) every limit in the template is on its bone, same axis, same range

`ok` is true when no check is False. A check that is only reported has pass = null.
"""

import json
import math
from pathlib import Path

from . import blender_run, models, paths, rigs

STANDARD_BONES = (
    "root", "hips", "spine", "chest", "neck", "head",
    "shoulder.L", "shoulder.R", "upper_arm.L", "upper_arm.R", "forearm.L", "forearm.R",
    "hand.L", "hand.R", "thigh.L", "thigh.R", "shin.L", "shin.R", "foot.L", "foot.R",
)
JAW = "jaw"
KNEES = ("shin.L", "shin.R")
ELBOWS = ("forearm.L", "forearm.R")
FEET = ("foot.L", "foot.R")

MIN_BONE_LENGTH_M = 1e-3
FEET_TOLERANCE_M = 0.02
SCALE_TOLERANCE = 1e-4
LIMIT_TOLERANCE_DEG = 0.01
FACTS_SCRIPT = Path(__file__).resolve().parent / "blender" / "rigcheck_facts.py"
RIG_BY_PREFIX = {"CHR": "humanoid-blocky", "ANM": "quadruped-blocky", "OBJ": "object-hinge"}
DEFAULT_RIG = "humanoid-blocky"


class RigcheckError(Exception):
    pass


def _limited(bone: dict) -> dict:
    """What limits a pose bone carries: enabled LIMIT_ROTATION axes and IK limit axes."""
    axes = set()
    kinds = []
    for c in bone.get("constraints", []):
        if c.get("type") == "LIMIT_ROTATION" and c.get("enabled", True):
            got = [a for a in "xyz" if c.get(f"use_limit_{a}")]
            if got:
                axes.update(got)
                kinds.append("limit_rotation")
    ik = [a for a, on in bone.get("ik_limit", {}).items() if on]
    if ik:
        axes.update(ik)
        kinds.append("ik_limit")
    return {"limited": bool(axes), "axes": sorted(axes), "kinds": sorted(set(kinds))}


def _matches_template(bone: dict, want: dict) -> bool:
    """True when an enabled LIMIT_ROTATION on the bone limits the template's axis to the template's degrees."""
    ax = want["axis"]
    for c in bone.get("constraints", []):
        if c.get("type") != "LIMIT_ROTATION" or not c.get("enabled", True) or not c.get(f"use_limit_{ax}"):
            continue
        lo, hi = math.degrees(c.get(f"min_{ax}", 0.0)), math.degrees(c.get(f"max_{ax}", 0.0))
        if abs(lo - want["min_deg"]) <= LIMIT_TOLERANCE_DEG and abs(hi - want["max_deg"]) <= LIMIT_TOLERANCE_DEG:
            return True
    return False


def _hinge_groups(rig) -> dict:
    if rig is None:
        return {"knees": KNEES, "elbows": ELBOWS}
    return {k: tuple(v) for k, v in rig.get("hinge_bones", {}).items()}


def evaluate(facts: dict, rig: dict = None, rig_source: str = None) -> dict:
    """Judge the facts from rigcheck_facts.py. Pure function. rig is a loaded bs.rig.v1 template; without one the
    humanoid constants above are used (what every version before the templates did)."""
    checks = {}
    failures, warnings = [], []

    n_arm = facts.get("armature_object_count", len(facts.get("armatures", [])))
    checks["one_armature"] = {"pass": n_arm == 1, "armature_objects": n_arm,
                              "armature_datablocks": facts.get("armature_data_count")}
    if n_arm != 1:
        failures.append(f"one_armature: {n_arm} armature objects")

    arm = facts["armatures"][0] if facts.get("armatures") else None
    bones = {b["name"]: b for b in arm["bones"]} if arm else {}

    required = rigs.bone_names(rig) if rig else list(STANDARD_BONES) + [JAW]
    missing = [n for n in required if n not in bones]
    extra = sorted(n for n in bones if n not in required)
    sb = {"pass": not missing, "required": len(required), "found": len(required) - len(missing),
          "missing": missing, "has_jaw": JAW in bones, "extra": extra}
    if rig:
        want_parent = rigs.parents(rig)
        wrong = sorted(n for n in required if n in bones and bones[n].get("parent") != want_parent[n])
        if wrong:
            sb["pass"] = False
            sb["parent_mismatch"] = {n: {"found": bones[n].get("parent"), "template": want_parent[n]} for n in wrong}
            failures.append("standard_bones: wrong parent on " + ", ".join(wrong))
    checks["standard_bones"] = sb
    if missing:
        failures.append("standard_bones: missing " + ", ".join(missing))

    short = sorted(((b["name"], b["length"]) for b in bones.values() if b["length"] < MIN_BONE_LENGTH_M), key=lambda x: x[0])
    checks["no_zero_length"] = {"pass": not short, "min_length_m": min((b["length"] for b in bones.values()), default=None),
                                "threshold_m": MIN_BONE_LENGTH_M, "offenders": [n for n, _ in short]}
    if short:
        failures.append("no_zero_length: " + ", ".join(n for n, _ in short))

    # feet: lowest vertex weighted mostly to each foot bone, in rest pose; bone points are the fallback
    foot_names = tuple(rig["contact_bones"]) if rig else FEET
    skinned = [m for m in facts.get("meshes", []) if m.get("rest_min_z_by_group")]
    feet = {}
    basis = "none"
    for f in foot_names:
        z = None
        for m in skinned:
            v = m["rest_min_z_by_group"].get(f)
            if v is not None:
                z = v if z is None else min(z, v)
                basis = "mesh vertices weighted to the foot bone, rest pose"
        if z is None and f in bones:
            z = min(bones[f]["head"][2], bones[f]["tail"][2])
            if basis == "none":
                basis = "bone head and tail, rest pose (no skinned mesh weights found)"
        feet[f] = z
    if skinned and all(m.get("rest_min_z") is not None for m in skinned):
        lowest_mesh = min(m["rest_min_z"] for m in skinned)
    else:
        lowest_mesh = None
    if not foot_names:
        checks["feet_at_ground"] = {"pass": None, "tolerance_m": FEET_TOLERANCE_M, "basis": "not applicable",
                                    "note": "the template lists no contact bones", "foot_lowest_z_m": {},
                                    "lowest_mesh_z_m": lowest_mesh}
    else:
        measured = [z for z in feet.values() if z is not None]
        feet_ok = len(measured) == len(foot_names) and all(abs(z) <= FEET_TOLERANCE_M for z in measured)
        checks["feet_at_ground"] = {"pass": feet_ok, "tolerance_m": FEET_TOLERANCE_M, "basis": basis,
                                    "foot_lowest_z_m": feet, "lowest_mesh_z_m": lowest_mesh}
        if not feet_ok:
            failures.append("feet_at_ground: " + ", ".join(f"{k}={v}" for k, v in feet.items()))

    scales = {}
    for a in facts.get("armatures", []):
        scales[a["name"]] = a["scale"]
    for m in facts.get("meshes", []):
        scales[m["name"]] = m["scale"]
    bad = {k: v for k, v in scales.items() if any(abs(x - 1.0) > SCALE_TOLERANCE for x in v)}
    unit = facts.get("unit_scale", 1.0)
    unit_ok = abs(unit - 1.0) <= SCALE_TOLERANCE
    checks["scale_one"] = {"pass": not bad and unit_ok, "scene_unit_scale": unit, "objects": scales, "offenders": sorted(bad)}
    if bad or not unit_ok:
        failures.append("scale_one: " + ", ".join(sorted(bad) + ([] if unit_ok else ["scene unit scale"])))

    # hinge limits
    template_limits = rig["limits"] if rig else {}
    groups = _hinge_groups(rig)
    detail = {}
    for label, names in groups.items():
        for n in names:
            if n not in bones:
                detail[n] = {"joint": label, "limited": False, "axes": [], "kinds": [], "note": "bone missing"}
            else:
                detail[n] = {"joint": label, **_limited(bones[n])}
                if n in template_limits:
                    detail[n]["matches_template"] = _matches_template(bones[n], template_limits[n])
    count = sum(1 for d in detail.values() if d["limited"])
    status = "present" if count == len(detail) else ("absent" if count == 0 else "partial")
    if not detail:
        status = "not applicable"
    enforced = bool(template_limits) and bool(detail)
    if enforced:
        hinge_ok = status == "present" and all(d.get("matches_template", False) for d in detail.values())
        checks["hinge_limits"] = {"pass": hinge_ok, "status": status, "bones": detail,
                                  "note": "the template lists limits, so a missing or different limit fails"}
        if not hinge_ok:
            failures.append("hinge_limits: " + ", ".join(n for n, d in detail.items()
                                                         if not d["limited"] or not d.get("matches_template", False)))
    else:
        checks["hinge_limits"] = {"pass": None, "status": status, "bones": detail,
                                  "note": "reported only: an absent limit is a warning, not a failure"}
        if status not in ("present", "not applicable"):
            warnings.append(f"hinge_limits: {status} on knees and elbows (nothing stops a knee bending backwards)")

    if template_limits:
        mismatches = []
        for n, want in template_limits.items():
            if n not in bones or not _matches_template(bones[n], want):
                mismatches.append(n)
        checks["template_limits"] = {"pass": not mismatches, "expected": len(template_limits),
                                     "matched": len(template_limits) - len(mismatches), "mismatches": mismatches}
        if mismatches:
            failures.append("template_limits: " + ", ".join(mismatches))

    result = {
        "schema": "bfs.rigcheck.v1",
        "file": facts.get("file"),
        "blender": facts.get("blender"),
        "ok": not failures,
        "failures": failures,
        "warnings": warnings,
        "bones": len(bones),
        "checks": checks,
    }
    if rig:
        result["rig"] = {"id": rig["id"], "chosen_by": rig_source}
    return result


def resolve_rig(blend, facts: dict, rig_arg: str = None):
    """(template dict, how it was chosen). See the module doc for the order."""
    try:
        if rig_arg:
            return rigs.load(rig_arg), "--rig argument"
        arm = (facts.get("armatures") or [{}])[0]
        prop = (arm.get("props") or {}).get("bfs_rig")
        if prop:
            return rigs.load(prop), "armature property bfs_rig"
        rid = RIG_BY_PREFIX.get(Path(blend).name[:3])
        if rid:
            return rigs.load(rid), "file name prefix " + Path(blend).name[:3]
        return rigs.load(DEFAULT_RIG), "default"
    except (OSError, rigs.RigError, ValueError) as exc:
        known = sorted(p.stem for p in rigs.RIG_DIR.glob("*.json"))
        raise RigcheckError(f"cannot load the rig template ({exc}); known templates: {', '.join(known)}") from exc


def collect_facts(blend, timeout: int = 120) -> dict:
    blend = Path(models.resolve(str(blend)))
    if not blend.is_file():
        raise RigcheckError(f"file not found: {blend}")
    if blend.suffix.lower() != ".blend":
        raise RigcheckError(f"not a .blend file: {blend.name}")
    out = paths.logs_dir() / "rigcheck" / f"{blend.stem}.facts.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.exists():
        out.unlink()
    result = blender_run.run(FACTS_SCRIPT, ["--out", out], timeout=timeout, blend=blend.resolve())
    if not result.ok or not out.is_file():
        why = "timed out" if result.timed_out else f"exit code {result.returncode}"
        raise RigcheckError(f"Blender could not read {blend.name} ({why}); log {result.log_path}\n"
                            + blender_run.log_tail(result.log_path))
    facts = json.loads(out.read_text(encoding="utf-8"))
    facts["file"] = str(blend.resolve())
    return facts


def check(blend, timeout: int = 120, rig: str = None) -> dict:
    facts = collect_facts(blend, timeout)
    template, how = resolve_rig(blend, facts, rig)
    return evaluate(facts, template, how)
