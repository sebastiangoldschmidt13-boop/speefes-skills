"""bfs.export: one export path per target (data/targets/<id>.json, schema bs.target.v1).

    from bfs.export import export_character
    export_character("library/characters/CHR-001_blocky-base_v004.blend", "roblox", out_dir=None, fbx=True)

Writes into  <repo>/exports/<target>/<stem>_x001/  (the run number goes up, nothing is overwritten):
    <stem>_<target>.glb  [<stem>_<target>.fbx]  export_report.json        (unity, roblox, minecraft, own-game)
    <stem>_film.blend  frames/frame_NNNN.png  export_report.json           (film)

Headless Blender measures and writes the files (bfs/blender/export_character.py). Everything that judges is pure Python
in this module and is unit tested: the budget check, the scale maths, the target validator, the GLB read-back.
The report's numbers for the .glb come from reading the written file back, not from Blender's own opinion.

Never uploads anything. The source .blend is never saved.
Guard: the exports folder has its own narrow guard (inside <repo>/exports, never over a file, never through OneDrive,
Desktop or Downloads). CONTRACT.md's save guard allows only library\\ and projects\\; the brief for this module asks for
exports\\, so the two disagree and this module follows the brief. saveguard.py itself is unchanged.
"""

import json
import math
import os
import struct
from pathlib import Path

from . import blender_run, paths, saveguard

TARGET_SCHEMA = "bs.target.v1"
REPORT_SCHEMA = "bfs.export-report.v1"
STATUSES = ("verified", "unverified", "house", "not-applicable")
WARN_FRACTION = 0.9          # house rule: warn when a mesh uses 90 percent or more of its triangle budget
SCALE_TOLERANCE = 1e-3       # export units; scale read-back and glb bounds must agree within this
MAX_FILE_BYTES = 200 * 1024 * 1024    # CONTRACT.md: no single file over 200 MB without an ask

MODEL_TARGETS = ("unity", "roblox", "minecraft", "own-game")
ALL_TARGETS = ("unity", "roblox", "minecraft", "own-game", "film", "youtube")
NUMBER_FIELDS = ("metres_per_unit", "up_axis")     # inside "scale"
TOP_FIELDS = ("triangle_budget_per_mesh", "texture_max_px")


class ExportError(Exception):
    """A clear refusal or failure. The message says why."""


# ----------------------------------------------------------------------------- targets

def targets_dir() -> Path:
    return paths.CODE_ROOT / "data" / "targets"


def load_target(target_id: str, directory=None) -> dict:
    if target_id not in ALL_TARGETS:
        raise ExportError(f"unknown target {target_id!r}; choose one of {', '.join(ALL_TARGETS)}")
    path = Path(directory) / f"{target_id}.json" if directory else targets_dir() / f"{target_id}.json"
    if not path.is_file():
        raise ExportError(f"target file missing: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    problems = validate_target(data)
    if problems:
        raise ExportError(f"target file {path} is invalid: " + "; ".join(problems))
    return data


def _check_value_field(name, field, problems):
    """A number-carrying field: {value, status, source or basis}."""
    if not isinstance(field, dict):
        problems.append(f"{name}: must be an object with value, status and source or basis")
        return
    if "value" not in field:
        problems.append(f"{name}: no value")
    status = field.get("status")
    if status not in STATUSES:
        problems.append(f"{name}: status must be one of {', '.join(STATUSES)}")
    if status == "verified":
        if not str(field.get("source", "")).strip():
            problems.append(f"{name}: a verified number needs a non-empty source")
    else:
        if not str(field.get("basis", "")).strip():
            problems.append(f"{name}: a {status} number needs a non-empty basis")
    if status == "not-applicable" and field.get("value") is not None:
        problems.append(f"{name}: a not-applicable field has value null")


def validate_target(data) -> list:
    """Return a list of problems; empty means the target file is valid bs.target.v1."""
    problems = []
    if not isinstance(data, dict):
        return ["target is not a JSON object"]
    if data.get("schema") != TARGET_SCHEMA:
        problems.append(f"schema must be {TARGET_SCHEMA}")
    if data.get("id") not in ALL_TARGETS:
        problems.append(f"id must be one of {', '.join(ALL_TARGETS)}")
    if data.get("kind") not in ("character", "film", "video"):
        problems.append("kind must be character, film or video")
    if not str(data.get("name", "")).strip():
        problems.append("name is empty")
    ff = data.get("file_format")
    if not isinstance(ff, dict):
        problems.append("file_format missing")
    else:
        for k in ("primary", "optional"):
            _check_value_field(f"file_format.{k}", ff.get(k), problems)
    scale = data.get("scale")
    if not isinstance(scale, dict):
        problems.append("scale missing")
    else:
        for k in NUMBER_FIELDS:
            _check_value_field(f"scale.{k}", scale.get(k), problems)
        mpu = (scale.get("metres_per_unit") or {}).get("value") if isinstance(scale.get("metres_per_unit"), dict) else None
        if mpu is not None and not (isinstance(mpu, (int, float)) and mpu > 0):
            problems.append("scale.metres_per_unit must be a positive number or null")
    for k in TOP_FIELDS + ("max_bone_influences", "height_range_target_units"):
        _check_value_field(k, data.get(k), problems)
    for k in ("triangle_budget_per_mesh", "texture_max_px"):
        v = (data.get(k) or {}).get("value") if isinstance(data.get(k), dict) else None
        if v is not None and not (isinstance(v, int) and not isinstance(v, bool) and v > 0):
            problems.append(f"{k}.value must be a positive integer or null")
    hr = (data.get("height_range_target_units") or {}).get("value") if isinstance(data.get("height_range_target_units"), dict) else None
    if hr is not None and not (isinstance(hr, list) and len(hr) == 2 and 0 < hr[0] < hr[1]):
        problems.append("height_range_target_units.value must be [min, max] with 0 < min < max, or null")
    for group in ("fbx_options", "video"):
        g = data.get(group)
        if g is not None:
            if not isinstance(g, dict):
                problems.append(f"{group} must be an object")
            else:
                for k, v in g.items():
                    _check_value_field(f"{group}.{k}", v, problems)
    for k in ("reference_height_target_units", "blender_unit_system"):
        if k in data:
            _check_value_field(k, data[k], problems)
    return problems


def field_value(target, *keys, default=None):
    cur = target
    for k in keys:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur.get("value", default) if isinstance(cur, dict) else default


def unverified_numbers(target) -> list:
    """Every field in a target file whose status is unverified, with its value, for reports and notes."""
    out = []

    def walk(prefix, obj):
        if isinstance(obj, dict):
            if "status" in obj and "value" in obj:
                if obj["status"] == "unverified":
                    out.append({"field": prefix, "value": obj["value"]})
                return
            for k, v in obj.items():
                walk(f"{prefix}.{k}" if prefix else k, v)

    walk("", target)
    return out


# ----------------------------------------------------------------------------- pure maths

def scale_factor(metres_per_unit) -> float:
    """The factor that turns metres into target units. 0.28 m per unit (a Roblox stud) gives 1 / 0.28."""
    if not isinstance(metres_per_unit, (int, float)) or isinstance(metres_per_unit, bool) or metres_per_unit <= 0:
        raise ExportError(f"metres_per_unit must be a positive number, got {metres_per_unit!r}")
    return 1.0 / float(metres_per_unit)


def metres_to_units(metres, metres_per_unit) -> float:
    return float(metres) * scale_factor(metres_per_unit)


def units_to_metres(units, metres_per_unit) -> float:
    return float(units) * float(metres_per_unit)


def bbox_size(bmin, bmax) -> list:
    return [float(b) - float(a) for a, b in zip(bmin, bmax)]


def check_budget(tri_by_mesh: dict, budget, warn_fraction=WARN_FRACTION) -> dict:
    """The triangle budget check, per mesh. A null budget is a skip, not a pass.

    pass: every mesh is under warn_fraction of the budget. warn: the worst mesh is between warn_fraction of the budget
    and the budget (inclusive). fail: a mesh is over the budget. The budget is a cap, so equal to it is allowed.
    """
    if not tri_by_mesh:
        return {"status": "fail", "detail": "no meshes were counted", "budget": budget}
    worst_name = max(tri_by_mesh, key=lambda k: tri_by_mesh[k])
    worst = int(tri_by_mesh[worst_name])
    if budget is None:
        return {"status": "skip", "detail": "this target has no triangle budget", "worst_mesh": worst_name,
                "worst_triangles": worst, "budget": None}
    if worst > budget:
        status = "fail"
    elif worst >= warn_fraction * budget:
        status = "warn"
    else:
        status = "pass"
    over = [n for n, t in tri_by_mesh.items() if t > budget]
    return {"status": status, "worst_mesh": worst_name, "worst_triangles": worst, "budget": int(budget),
            "fraction_of_budget": round(worst / budget, 4), "meshes_over_budget": over,
            "detail": f"{worst} of {budget} triangles in the largest mesh ({worst_name})"}


def check_texture_limit(sizes, limit) -> dict:
    """sizes: list of (width, height). Limit is the largest side in pixels. No images is a pass with a note."""
    if limit is None:
        return {"status": "skip", "detail": "this target has no texture limit", "limit_px": None}
    if not sizes:
        return {"status": "pass", "detail": "no textures used", "limit_px": limit, "largest_px": 0}
    largest = max(max(int(w), int(h)) for w, h in sizes)
    status = "pass" if largest <= limit else "fail"
    return {"status": status, "largest_px": largest, "limit_px": int(limit),
            "detail": f"largest texture side {largest} px, limit {limit} px"}


def check_height_range(height_units, range_units, reference=None) -> dict:
    """Warn (never fail) when the height in target units is outside the range. A null range is a skip."""
    info = {"height_target_units": round(float(height_units), 4), "reference_target_units": reference}
    if range_units is None:
        info.update(status="skip", detail="no height rule for this target")
        return info
    lo, hi = range_units
    ok = lo <= height_units <= hi
    info.update(status="pass" if ok else "warn", range_target_units=[lo, hi],
                detail=f"height {height_units:.3f} target units, range {lo} to {hi}"
                       + (f", reference {reference}" if reference is not None else ""))
    return info


def check_scale_round_trip(before_size_m, after_size_units, metres_per_unit, tol=SCALE_TOLERANCE) -> dict:
    """The size after scaling, converted back to metres, must equal the size before."""
    back = [units_to_metres(v, metres_per_unit) for v in after_size_units]
    err = max(abs(a - b) for a, b in zip(back, before_size_m))
    err_units = err / float(metres_per_unit)
    status = "pass" if err_units <= tol else "fail"
    return {"status": status, "max_abs_err_m": round(err, 6), "tolerance_units": tol,
            "detail": f"after-scale size back in metres differs from before by at most {err:.6f} m"}


def worst_status(statuses) -> str:
    order = {"skip": 0, "pass": 1, "warn": 2, "fail": 3}
    best = "skip"
    for s in statuses:
        if order.get(s, 3) > order[best]:
            best = s
    return "pass" if best == "skip" else best


def film_frame_step(frame_start, frame_end, max_frames) -> int:
    """The smallest step that renders at most max_frames frames of the range."""
    n = int(frame_end) - int(frame_start) + 1
    if n <= 0 or max_frames <= 0:
        raise ExportError("frame range and max_frames must be positive")
    return max(1, math.ceil(n / max_frames))


# ----------------------------------------------------------------------------- guard and run folders

def exports_root(repo_root=None) -> Path:
    return Path(repo_root or paths.repo_root()) / "exports"


def check_export_dir(path, exports_dir=None) -> Path:
    """The export-only guard. The path must be inside the exports folder (default <repo>/exports) and clear of
    OneDrive, Desktop and Downloads. The exports folder itself must be a folder named 'exports'."""
    target = Path(os.path.realpath(os.path.abspath(str(path))))
    root = Path(os.path.realpath(os.path.abspath(str(exports_dir or exports_root()))))
    if root.name.lower() != "exports":
        raise ExportError(f"refused: the exports folder must be named 'exports', got {root}")
    for part in target.parts + root.parts:
        low = part.lower()
        if low in saveguard.FORBIDDEN_NAMES or any(f in low for f in saveguard.FORBIDDEN_CONTAINS):
            raise ExportError(f"refused: {target} runs through '{part}' (OneDrive, Desktop and Downloads are never written)")
    n_t, n_r = os.path.normcase(str(target)), os.path.normcase(str(root))
    if not (n_t == n_r or n_t.startswith(n_r + os.sep)):
        raise ExportError(f"refused: {target} is outside {root}")
    return target


def next_run_dir(target_dir, stem) -> Path:
    """<target_dir>/<stem>_x001, then x002 ...: the first one that does not exist. Never reuses a folder."""
    base = Path(target_dir)
    n = 1
    while True:
        cand = base / f"{stem}_x{n:03d}"
        if not cand.exists():
            return cand
        n += 1


# ----------------------------------------------------------------------------- reading the .glb back

def read_glb(path) -> dict:
    """Read a binary glTF without Blender: triangle counts per mesh and per primitive, POSITION bounds, counts.

    The bounds are the raw POSITION accessor min and max in glTF axes (Y up). For a skinned mesh they are the bind pose
    and node transforms are not applied; node scales other than 1 are listed so a reader can see it.
    """
    data = Path(path).read_bytes()
    if len(data) < 20 or data[:4] != b"glTF":
        raise ExportError(f"{path} is not a binary glTF")
    version, length = struct.unpack_from("<II", data, 4)
    clen, ctype = struct.unpack_from("<II", data, 12)
    if ctype != 0x4E4F534A:
        raise ExportError("the first glTF chunk is not JSON")
    doc = json.loads(data[20:20 + clen].decode("utf-8"))
    acc = doc.get("accessors", [])
    meshes = []
    lo = [math.inf] * 3
    hi = [-math.inf] * 3
    for mesh in doc.get("meshes", []):
        prims = []
        for prim in mesh.get("primitives", []):
            mode = prim.get("mode", 4)
            pos = acc[prim["attributes"]["POSITION"]]
            if "indices" in prim:
                count = acc[prim["indices"]]["count"]
            else:
                count = pos["count"]
            tris = count // 3 if mode == 4 else 0
            prims.append({"mode": mode, "triangles": tris, "material": prim.get("material")})
            if "min" in pos and "max" in pos:
                lo = [min(a, b) for a, b in zip(lo, pos["min"])]
                hi = [max(a, b) for a, b in zip(hi, pos["max"])]
        meshes.append({"name": mesh.get("name"), "triangles": sum(p["triangles"] for p in prims), "primitives": prims})
    node_scales = [{"node": n.get("name"), "scale": n["scale"]} for n in doc.get("nodes", [])
                   if "scale" in n and any(abs(s - 1.0) > 1e-4 for s in n["scale"])]
    materials = doc.get("materials", [])
    textured = sum(1 for m in materials if "baseColorTexture" in m.get("pbrMetallicRoughness", {}))
    has_bounds = all(math.isfinite(v) for v in lo + hi)
    return {
        "gltf_version": doc.get("asset", {}).get("version"), "generator": doc.get("asset", {}).get("generator"),
        "container_version": version, "container_length": length,
        "meshes": meshes, "triangles_total": sum(m["triangles"] for m in meshes),
        "primitives_total": sum(len(m["primitives"]) for m in meshes),
        "max_primitive_triangles": max([p["triangles"] for m in meshes for p in m["primitives"]] or [0]),
        "bbox_min": lo if has_bounds else None, "bbox_max": hi if has_bounds else None,
        "bbox_size": bbox_size(lo, hi) if has_bounds else None,
        "node_scales_not_one": node_scales,
        "images": len(doc.get("images", [])), "textures": len(doc.get("textures", [])),
        "materials": len(materials), "materials_with_base_colour_texture": textured,
        "skins": len(doc.get("skins", [])), "joints": sum(len(s.get("joints", [])) for s in doc.get("skins", [])),
        "animations": len(doc.get("animations", [])), "up_axis_convention": "Y (glTF)",
    }


# ----------------------------------------------------------------------------- report

def _file_row(path) -> dict:
    p = Path(path)
    size = p.stat().st_size if p.is_file() else None
    return {"path": str(p), "bytes": size}


def build_checks(target: dict, facts: dict, glb: dict = None) -> dict:
    """Judge the measured facts against the target. Pure: facts and glb are plain dicts."""
    mpu = field_value(target, "scale", "metres_per_unit")
    checks = {}
    tri_by_mesh = facts["after_rest"]["triangles_by_mesh"]
    checks["triangles_per_mesh"] = check_budget(tri_by_mesh, field_value(target, "triangle_budget_per_mesh"))
    checks["triangles_per_mesh"]["measured_on"] = "evaluated meshes in rest pose, per mesh object (an object's glTF primitives are subsets, so this is the stricter count)"
    sizes = [(i["width"], i["height"]) for i in facts.get("images", [])]
    checks["texture_size"] = check_texture_limit(sizes, field_value(target, "texture_max_px"))
    checks["texture_size"]["images"] = facts.get("images", [])
    if mpu is not None:
        height_units = facts["after_rest"]["size"][2]
        checks["height"] = check_height_range(height_units, field_value(target, "height_range_target_units"),
                                              field_value(target, "reference_height_target_units"))
        rt_rest = check_scale_round_trip(facts["before_rest"]["size"], facts["after_rest"]["size"], mpu)
        rt_walk = check_scale_round_trip(facts["before_mid_walk"]["size"], facts["after_mid_walk"]["size"], mpu)
        worst = rt_rest if rt_rest["max_abs_err_m"] >= rt_walk["max_abs_err_m"] else rt_walk
        checks["scale_round_trip"] = {**worst, "poses_checked": ["rest", "frame 12 of the walk"],
                                      "scale_factor": facts["scale_factor"]}
    lim = field_value(target, "max_bone_influences")
    if lim is None:
        checks["bone_influences"] = {"status": "skip", "detail": "this target has no bone-influence rule",
                                     "measured_max": facts.get("max_bone_influences")}
    else:
        m = facts.get("max_bone_influences", 0)
        checks["bone_influences"] = {"status": "pass" if m <= lim else "fail", "measured_max": m, "limit": lim,
                                     "detail": f"most bones on one vertex: {m}, limit {lim}"}
    checks["object_transforms"] = {
        "status": "pass" if facts.get("object_transforms_identity") else "warn",
        "detail": ("every mesh and armature object has scale 1 and rotation 0, so applying the scale to the data is complete"
                   if facts.get("object_transforms_identity") else
                   "an object has a non-identity scale or rotation; it is carried as a node transform, not applied")}
    if glb is not None:
        checks["glb_triangles_match_blender"] = {
            "status": "pass" if glb["triangles_total"] == facts["after_rest"]["triangles_total"] else "fail",
            "glb": glb["triangles_total"], "blender": facts["after_rest"]["triangles_total"],
            "detail": "triangle count read back from the written .glb against Blender's count"}
        budget = field_value(target, "triangle_budget_per_mesh")
        checks["glb_primitive_triangles"] = {**check_budget({f"primitive{i}": p["triangles"] for i, m in enumerate(glb["meshes"]) for p in m["primitives"]}, budget),
                                             "detail": "largest glTF primitive (a Roblox import makes one MeshPart per primitive)"}
        if glb["bbox_size"] is not None:
            # Blender Z up -> glTF Y up: height is the Z extent in Blender and the Y extent in the glb
            blender_h = facts["after_rest"]["size"][2]
            diff = abs(glb["bbox_size"][1] - blender_h)
            checks["glb_height_matches_blender"] = {
                "status": "pass" if diff <= SCALE_TOLERANCE else "fail", "glb_height_units": round(glb["bbox_size"][1], 6),
                "blender_height_units": round(blender_h, 6), "diff": round(diff, 6),
                "detail": "height of the POSITION bounds read back from the .glb against Blender's rest-pose height"}
        if facts.get("images"):
            checks["textures_in_glb"] = {
                "status": "pass" if glb["images"] > 0 and glb["materials_with_base_colour_texture"] > 0 else "fail",
                "images_in_glb": glb["images"], "materials_with_base_colour_texture": glb["materials_with_base_colour_texture"],
                "detail": "the skin image is embedded and used by a material in the written file"}
        checks["animation_in_glb"] = {
            "status": "pass" if (glb["animations"] > 0 or not facts.get("actions")) else "warn",
            "animations": glb["animations"], "actions_in_source": len(facts.get("actions", [])),
            "detail": "the walk action reached the written file"}
    return checks


def write_report(run_dir, report) -> Path:
    path = Path(run_dir) / "export_report.json"
    if path.exists():
        raise ExportError(f"refused: {path} already exists")
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


# ----------------------------------------------------------------------------- the entry point

def export_character(blend_path, target_id, out_dir=None, fbx=False, timeout=900, max_film_frames=None) -> dict:
    """Export a character .blend for a target. Returns the report dict (also written as export_report.json).

    out_dir: the exports folder (default <repo>/exports); the target name is added as a subfolder.
    fbx: also write an FBX (unity and roblox only).
    """
    blend = Path(blend_path)
    if not blend.is_file():
        raise ExportError(f"source file not found: {blend}")
    target = load_target(target_id)
    if target["kind"] == "video":
        raise ExportError(f"{target_id} is a delivery target for a finished video, not a character export; "
                          f"use the edit step (target file: {targets_dir() / (target_id + '.json')})")
    if fbx and "fbx" not in (field_value(target, "file_format", "optional") or []):
        raise ExportError(f"target {target_id} defines no FBX route")

    root = Path(out_dir) if out_dir else exports_root()
    stem = blend.stem
    target_dir = check_export_dir(root / target_id, root)
    run_dir = next_run_dir(target_dir, stem)
    check_export_dir(run_dir, root)
    run_dir.mkdir(parents=True, exist_ok=False)

    mpu = field_value(target, "scale", "metres_per_unit")
    plan = {"mode": "film" if target["kind"] == "film" else "model", "target": target_id,
            "scale_factor": scale_factor(mpu), "unit_system": field_value(target, "blender_unit_system"),
            "formats": ["glb"] + (["fbx"] if fbx else []), "stem": f"{stem}_{target_id}", "out_dir": str(run_dir),
            "influence_nb": 4}
    if fbx:
        plan["fbx"] = {k: field_value(target, "fbx_options", k) for k in
                       ("apply_scale_options", "add_leaf_bones", "axis_forward", "axis_up")}
    if plan["mode"] == "film":
        vid = target["video"]
        maxf = int(max_film_frames or vid["max_frames"]["value"])
        plan["film"] = {"resolution": vid["resolution"]["value"], "fps": vid["fps"]["value"],
                        "max_frames": maxf, "frame_step": 1}
    plan_path = run_dir / "_plan.json"
    facts_path = run_dir / "_facts.json"
    plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")

    if plan["mode"] == "film":
        # the frame range lives in the file; ask Blender once through the same script's facts is not possible before
        # the step is known, so read it from a tiny probe: the character files use 1..48, but never assume it.
        plan["film"]["frame_step"] = _film_step_for(blend, plan["film"]["max_frames"], timeout=120)
        plan_path.write_text(json.dumps(plan, indent=2), encoding="utf-8")

    script = Path(__file__).resolve().parent / "blender" / "export_character.py"
    res = blender_run.run(script, ["--plan", plan_path, "--facts", facts_path], timeout=timeout, blend=blend)
    if not res.ok or not facts_path.is_file():
        raise ExportError(f"Blender export failed (log {res.log_path}):\n{blender_run.log_tail(res.log_path)}")
    facts = json.loads(facts_path.read_text(encoding="utf-8"))

    glb = None
    glb_path = next((Path(p) for p in facts["outputs"] if p.lower().endswith(".glb")), None)
    if glb_path is not None and glb_path.is_file():
        glb = read_glb(glb_path)
    checks = build_checks(target, facts, glb)

    files = [_file_row(p) for p in facts["outputs"] if not p.lower().endswith(".png")]
    frames = [p for p in facts["outputs"] if p.lower().endswith(".png")]
    for row in files:
        if row["bytes"] is None:
            checks.setdefault("files_written", {"status": "fail", "missing": []})["missing"].append(row["path"])
    checks.setdefault("files_written", {"status": "pass", "detail": f"{len(files)} model or blend file(s), {len(frames)} frame(s)"})
    big = [r for r in files if (r["bytes"] or 0) > MAX_FILE_BYTES]
    checks["file_size_cap"] = {"status": "fail" if big else "pass", "cap_bytes": MAX_FILE_BYTES,
                              "detail": "CONTRACT.md: no single file over 200 MB without an ask"}
    if plan["mode"] == "film":
        checks["frames_written"] = {"status": "pass" if frames else "fail", "frames": len(frames),
                                    "detail": "PNG frames in frames/"}

    metres_bbox = {"min": facts["before_rest"]["min"], "max": facts["before_rest"]["max"],
                   "size": facts["before_rest"]["size"], "note": "world bounding box of the evaluated meshes in rest pose, in metres, Blender axes (Z up), before scaling"}
    units_bbox = {"min": facts["after_rest"]["min"], "max": facts["after_rest"]["max"],
                  "size": facts["after_rest"]["size"], "note": "same box after scaling, in target units (Blender axes)"}
    report = {
        "schema": REPORT_SCHEMA, "target": target_id, "target_file": str(targets_dir() / f"{target_id}.json"),
        "source": str(blend), "source_modified": False,
        "run_dir": str(run_dir), "blender": facts["blender"], "seconds": facts["seconds"],
        "scale": {"metres_per_unit": mpu, "scale_factor": plan["scale_factor"],
                  "applied": facts["scale_applied"], "max_abs_err_units_two_poses": facts["scale_verify_max_abs_err_units"]},
        "triangles": {"by_mesh_object": facts["after_rest"]["triangles_by_mesh"], "total": facts["after_rest"]["triangles_total"],
                      "budget_per_mesh": field_value(target, "triangle_budget_per_mesh")},
        "bounding_box_m": metres_bbox, "bounding_box_target_units": units_bbox,
        "height_m": round(metres_bbox["size"][2], 6), "height_target_units": round(units_bbox["size"][2], 6),
        "files": files, "frame_count": len(frames),
        "glb_read_back": glb, "checks": checks,
        "overall": worst_status(c["status"] for c in checks.values()),
        "unverified_numbers_in_target": unverified_numbers(target),
        "exporter_lookups": {"blender_version": facts["blender"],
                             "gltf_export_format_values_read_from_error_text": facts.get("exporter_format_enum_values_from_error_text"),
                             "exports": facts.get("exports"), "film_stage": facts.get("film_stage"),
                             "film_settings": facts.get("film_settings"), "film_render_seconds": facts.get("film_render_seconds")},
        "uploaded": False, "note": "Local export only. Nothing was uploaded; an upload needs the owner's yes per batch.",
    }
    if target_id == "roblox":
        report["bounding_box_studs"] = {"size": units_bbox["size"], "height": units_bbox["size"][2],
                                        "check_metres_over_0_28": [round(v / 0.28, 4) for v in metres_bbox["size"]],
                                        "note": "1 glTF unit is 1 stud, so the target-unit box is the stud box; the second row is metres / 0.28 as a cross-check"}
    for tmp in (plan_path, facts_path):
        try:
            tmp.rename(tmp.with_name(tmp.name.lstrip("_").replace(".json", ".run.json")))
        except OSError:
            pass
    write_report(run_dir, report)
    return report


def _film_step_for(blend, max_frames, timeout=120) -> int:
    """Read the frame range of the source file in a tiny headless run, then pick the step."""
    import tempfile
    probe = Path(tempfile.mkdtemp(prefix="bfs-exp-probe-"))
    script = probe / "range.py"
    out = probe / "range.json"
    script.write_text(
        "import bpy, json, sys\n"
        "out = sys.argv[sys.argv.index('--') + 1]\n"
        "open(out, 'w').write(json.dumps([bpy.context.scene.frame_start, bpy.context.scene.frame_end]))\n",
        encoding="utf-8")
    res = blender_run.run(script, [out], timeout=timeout, blend=blend)
    try:
        if not res.ok:
            raise ExportError(f"could not read the frame range (log {res.log_path})")
        start, end = json.loads(out.read_text(encoding="utf-8"))
        return film_frame_step(start, end, max_frames)
    finally:
        for p in (script, out):
            try:
                p.unlink()
            except OSError:
                pass
        try:
            probe.rmdir()
        except OSError:
            pass
