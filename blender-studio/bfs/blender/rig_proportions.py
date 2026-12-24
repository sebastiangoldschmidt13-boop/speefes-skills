"""Measure how far every joint of ANY rig sits from its main joint, or build a guide skeleton from a preset. Headless.

measure: blender -b --factory-startup --python rig_proportions.py -- measure --blend <file> [--map standard]
                 [--preset <id>] [--height <m>] [--ignore a,b] --report <json>
guide:   blender -b --factory-startup --python rig_proportions.py -- guide --preset <id> --height <m>
                 --out <projects\\...\\guide.blend> [--arm-angle 45] [--report <json>]

measure reads the REST pose (the file is never changed or saved). The height is the meshes' height at rest (objects
named in --ignore left out), or the skeleton's own height when there is no mesh, or --height. The report holds every
joint's offset from the main joint (hips) in metres and as a share of the height, segment lengths, widths, a sizing
section (height, floor offset, unapplied object scales) and, with --preset, each difference from the preset. It reports;
it does not fail a model. Bone names come from a map in data/proportions/bone-maps (never guessed).

guide builds an armature with the standard bone names at the preset's proportions for the given height, saves it, and
measures it back. A guide goes under projects only, never over a file.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

from bfs import paths, proportions, saveguard  # noqa: E402

SIZE_RANGE_M = (0.1, 30.0)          # outside this a character is almost certainly in the wrong unit


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    if not argv or argv[0] not in ("measure", "guide"):
        raise SystemExit("first argument must be measure or guide")
    opts = {"mode": argv[0], "blend": None, "map": "standard", "preset": None, "height": None, "ignore": "",
            "report": None, "out": None, "arm_angle": 45.0}
    names = {"--blend": "blend", "--map": "map", "--preset": "preset", "--height": "height", "--ignore": "ignore",
             "--report": "report", "--out": "out", "--arm-angle": "arm_angle"}
    i = 1
    while i < len(argv):
        a = argv[i]
        if a not in names or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {a}")
        key = names[a]
        opts[key] = float(argv[i + 1]) if key in ("height", "arm_angle") else argv[i + 1]
        i += 2
    return opts


def preset_file(preset_id):
    path = REPO / "data" / "proportions" / f"{preset_id}.json"
    if not path.is_file():
        raise SystemExit(f"no proportion preset {preset_id} in data\\proportions")
    return proportions.load_preset(path)


def rig_joints(arm):
    """{bone name: {"head": world xyz, "tail": world xyz}} at the rest pose."""
    m = arm.matrix_world
    return {b.name: {"head": list(m @ b.head_local), "tail": list(m @ b.tail_local)} for b in arm.data.bones}


def mesh_extent(ignore):
    """(min z, max z, names) over every mesh object at rest, or (None, None, []) when there is none."""
    zs, used = [], []
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    for a in arms:
        a.data.pose_position = "REST"
    bpy.context.view_layer.update()
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in bpy.context.scene.objects:
        if ob.type != "MESH" or ob.name in ignore:
            continue
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        if me.vertices:
            zs += [(ev.matrix_world @ v.co).z for v in me.vertices]
            used.append(ob.name)
        ev.to_mesh_clear()
    return (min(zs), max(zs), used) if zs else (None, None, [])


def sizing(height, floor_z, mesh_names):
    notes = []
    if not SIZE_RANGE_M[0] <= height <= SIZE_RANGE_M[1]:
        notes.append(f"height {height:.3f} m is outside {SIZE_RANGE_M[0]} to {SIZE_RANGE_M[1]} m: check the units")
    if floor_z is not None and abs(floor_z) > 0.02:
        notes.append(f"the lowest point is at z = {floor_z:.3f} m, not on the floor")
    scaled = []
    for ob in bpy.context.scene.objects:
        if ob.type in ("MESH", "ARMATURE"):
            s = tuple(round(c, 5) for c in ob.scale)
            if any(abs(c - 1.0) > 1e-4 for c in s):
                scaled.append({"object": ob.name, "scale": s})
    if scaled:
        notes.append(f"{len(scaled)} object(s) have a scale other than 1 (apply the scale before export)")
    return {"height_m": round(height, 4), "floor_z_m": None if floor_z is None else round(floor_z, 4),
            "meshes_measured": mesh_names, "unapplied_scales": scaled,
            "unit_scale": bpy.context.scene.unit_settings.scale_length, "notes": notes}


def do_measure(opts):
    if not opts["blend"] or not opts["report"]:
        raise SystemExit("measure needs --blend and --report")
    report_path = saveguard.check_write_path(Path(opts["report"]))
    map_path = REPO / "data" / "proportions" / "bone-maps" / f"{opts['map']}.json"
    if not map_path.is_file():
        raise SystemExit(f"no bone map {opts['map']} in data\\proportions\\bone-maps")
    bone_map = proportions.load_bone_map(map_path)
    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if not arms:
        raise SystemExit("no armature in the file")
    arm = next((o for o in arms if o.get("bfs_character")), arms[0])
    mapped, missing = proportions.apply_map(rig_joints(arm), bone_map)
    if missing:
        raise SystemExit(f"the bone map '{opts['map']}' does not find these bones in {arm.name}: {', '.join(missing)}")
    ignore = {n for n in opts["ignore"].split(",") if n}
    low, high, used = mesh_extent(ignore)
    if opts["height"]:
        height, floor = opts["height"], (low if low is not None else 0.0)
        source = "given"
    elif low is not None:
        height, floor, source = high - low, low, "mesh height at rest"
    else:
        floor = min(mapped["foot.L"]["tail"][2], mapped["foot.R"]["tail"][2])
        height, source = mapped["head"]["tail"][2] - floor, "skeleton height (no mesh)"
    measured = proportions.measure(mapped, height, floor_z=floor)
    report = {"schema": "bfs.rig-measure.v1", "source_blend": str(opts["blend"]), "armature": arm.name,
              "bone_map": bone_map["id"], "height_source": source,
              "absent_optional_bones": [b for b in proportions.OPTIONAL_BONES if b not in mapped],
              "sizing": sizing(height, floor, used), "measured": measured}
    if opts["preset"]:
        preset = preset_file(opts["preset"])
        rows = proportions.compare(measured, preset)
        report["preset"] = preset["id"]
        report["compare"] = rows
        report["outside_tolerance"] = [r for r in rows if not r["within"]]
    saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_RIG_MEASURE_OK", json.dumps({"height_m": report["sizing"]["height_m"],
                                            "outside": len(report.get("outside_tolerance", []))}))


def do_guide(opts):
    if not opts["preset"] or not opts["height"] or not opts["out"]:
        raise SystemExit("guide needs --preset, --height and --out")
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: a guide skeleton goes under projects, not into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)
    preset = preset_file(opts["preset"])
    bones = proportions.layout(preset, opts["height"], arm_angle_deg=opts["arm_angle"])

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    data = bpy.data.armatures.new(f"guide_{preset['id']}")
    arm = bpy.data.objects.new(f"guide_{preset['id']}", data)
    scene.collection.objects.link(arm)
    bpy.context.view_layer.objects.active = arm
    arm.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    for name, b in bones.items():
        eb = data.edit_bones.new(name)
        eb.head, eb.tail = Vector(b["head"]), Vector(b["tail"])
    for name, b in bones.items():
        if b["parent"]:
            data.edit_bones[name].parent = data.edit_bones[b["parent"]]
    bpy.ops.object.mode_set(mode="OBJECT")
    arm["bfs_guide_preset"] = preset["id"]
    arm["bfs_guide_height_m"] = opts["height"]
    data.display_type = "STICK"

    joints = rig_joints(arm)
    mapped = {b: joints[b] for b in proportions.REQUIRED_BONES}
    floor = 0.0
    measured = proportions.measure(mapped, opts["height"], floor_z=floor)
    rows = proportions.compare(measured, preset)
    worst = max(abs(r["diff"]) for r in rows)
    saved = saveguard.safe_save_as(out)
    report = {"schema": "bfs.rig-guide.v1", "preset": preset["id"], "height_m": opts["height"], "saved": str(saved),
              "bones": bones, "measured_back": measured, "largest_difference_frac": worst,
              "distance_table_cm": proportions.distance_table(preset, opts["height"])}
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_RIG_GUIDE_OK", json.dumps({"saved": report["saved"], "largest_difference_frac": worst}))


def main():
    opts = parse_args()
    (do_measure if opts["mode"] == "measure" else do_guide)(opts)


main()
