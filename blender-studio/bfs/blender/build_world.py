"""Build a block world .blend from a bs.world.v1 preset, headless.

python -m bfs blender run bfs\\blender\\build_world.py -- --preset <id|preset.json>
    [--out <projects\\_worlds\\name_v001.blend>] [--report <report.json>] [--seed N] [--block-m F]
    [--sun {off,object,instanced}] [--no-setpieces] [--walk x0,y0,x1,y1,half_width ...]

All the maths is in bfs\\world.py. This script only makes Blender data from the plan:
  * one mesh object per material variant (WORLD_<material>#<n>), identity transform, vertices in world metres,
  * optional set pieces appended (read only) from other .blend files, their cameras and lights dropped,
  * an optional sun: "object" = a plain SUN lamp (seen when this file is opened or rendered itself; the stage drops
    lights from scenery), "instanced" = the same lamp inside a collection instanced by an empty, which a stage render
    keeps because the stage only drops objects of type CAMERA and LIGHT. Default: the preset's mode (off).
  * the sky, exposure and view transform, so opening the file shows the intended look.
No camera is saved. The file goes through bfs.saveguard: projects or library only, never over a file. Without --out it
is projects\\_worlds\\<id>_v### .blend with the next free number; the report is <name>_report.json next to it.
"""

import json
import math
import sys
import time
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

CODE_ROOT = Path(__file__).resolve().parents[2]
if str(CODE_ROOT) not in sys.path:
    sys.path.insert(0, str(CODE_ROOT))

from bfs import paths, saveguard, world  # noqa: E402

VALUE_FLAGS = ("--preset", "--out", "--report", "--seed", "--block-m", "--sun", "--walk")


def parse_args(argv):
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    o = {"preset": None, "out": None, "report": None, "seed": None, "block_m": None, "sun": None,
         "setpieces": True, "walk": []}
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--no-setpieces":
            o["setpieces"] = False
            i += 1
            continue
        if a not in VALUE_FLAGS or i + 1 >= len(args):
            raise world.WorldError(f"unknown or incomplete argument {a}")
        value = args[i + 1]
        if a == "--walk":
            nums = [float(v) for v in value.split(",")]
            if len(nums) != 5:
                raise world.WorldError("--walk is x0,y0,x1,y1,half_width")
            o["walk"].append({"from": nums[0:2], "to": nums[2:4], "half_width_m": nums[4]})
        else:
            o[a[2:].replace("-", "_")] = value
        i += 2
    if not o["preset"]:
        raise world.WorldError("--preset is required")
    return o


def load_preset(opts):
    """The preset with the command line changes applied, validated again."""
    name = opts["preset"]
    path = Path(name)
    if path.suffix.lower() != ".json":
        path = world.PRESET_DIR / f"{name}.json"
    elif not path.is_absolute():
        path = paths.repo_root() / path
    if not path.is_file():
        raise world.WorldError(f"no world preset at {path}; have {world.preset_ids()}")
    raw = json.loads(path.read_text(encoding="utf-8"))
    base = world.resolve_preset(raw)
    if opts["seed"] is not None:
        raw["seed"] = int(opts["seed"])
    if opts["block_m"] is not None:
        raw["block_m"] = float(opts["block_m"])
    if opts["sun"] is not None:
        raw["sun"] = {**raw.get("sun", {}), "mode": opts["sun"]}
    if opts["walk"]:
        raw["clear"] = {**raw.get("clear", {}), "walk": base["clear"]["walk"] + opts["walk"]}
    if not opts["setpieces"]:
        raw["setpieces"] = []
    return world.resolve_preset(raw), path


def _out_path(value):
    p = Path(value)
    return p if p.is_absolute() else paths.repo_root() / p


def append_setpiece(item, index, collection):
    """Append one set piece (never open or change its file). Returns the objects and its footprint on the ground."""
    path = world.resolve_asset_path(item["blend"], paths.repo_root())
    if not path.is_file():
        raise world.WorldError(f"set piece file not found: {path}")
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    objs = [o for o in dst.objects if o is not None and o.type not in {"CAMERA", "LIGHT"}]
    for ob in objs:
        collection.objects.link(ob)
    bpy.context.view_layer.update()
    pts = [ob.matrix_world @ Vector(c) for ob in objs if ob.type == "MESH" for c in ob.bound_box]
    if not pts:
        raise world.WorldError(f"set piece {path.name} has no mesh")
    lo = [min(p[a] for p in pts) for a in range(3)]
    hi = [max(p[a] for p in pts) for a in range(3)]
    turn = math.radians(item["rotation_z_deg"])
    spin = Matrix.Rotation(turn, 3, "Z")
    place = Vector(item["position"])
    for ob in objs:
        if ob.parent is None:
            ob.location = place + spin @ (Vector(ob.location) * item["scale"])
            ob.rotation_euler.z += turn
            ob.scale = Vector(ob.scale) * item["scale"]
    bpy.context.view_layer.update()
    name = f"{index}:{path.stem}"
    foot = {"name": name, "points": world.footprint_polygon(lo, hi, item["position"], item["scale"], item["rotation_z_deg"]),
            "allow_in_clear": bool(item["allow_in_clear"])}
    info = {"blend": str(path), "position": item["position"], "scale": item["scale"],
            "rotation_z_deg": item["rotation_z_deg"], "source_bounds": [lo, hi], "objects": [o.name for o in objs],
            "footprint": foot["points"]}
    return foot, info


def make_material(key, spec):
    mat = bpy.data.materials.new(f"WORLD_{key}")
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    r, g, b = spec["colour"]
    bsdf.inputs["Base Color"].default_value = (r, g, b, 1.0)
    bsdf.inputs["Roughness"].default_value = spec["roughness"]
    bsdf.inputs["Specular IOR Level"].default_value = 0.0          # matte blocks: no sheen at grazing angles
    if spec["emission"] > 0:
        bsdf.inputs["Emission Color"].default_value = (r, g, b, 1.0)
        bsdf.inputs["Emission Strength"].default_value = spec["emission"]
    mat.diffuse_color = (r, g, b, 1.0)
    return mat


def make_meshes(preset, plan, collection):
    """Terrain and props merged per material variant: one object each."""
    keys = sorted(set(plan["terrain"]) | set(plan["props"]))
    specs = world.material_specs(preset, keys)
    made = []
    for key in keys:
        verts, faces = [], []
        for source in (plan["terrain"], plan["props"]):
            group = source.get(key)
            if not group:
                continue
            offset = len(verts)
            verts.extend(group["verts"])
            faces.extend([tuple(i + offset for i in f) for f in group["faces"]])
        mesh = bpy.data.meshes.new(f"WORLD_{key}")
        mesh.from_pydata(verts, [], faces)
        if mesh.validate():
            raise world.WorldError(f"Blender had to repair the mesh for {key}: the plan made bad geometry")
        mesh.update()
        mesh.materials.append(make_material(key, specs[key]))
        ob = bpy.data.objects.new(f"WORLD_{key}", mesh)
        collection.objects.link(ob)
        made.append(ob)
    return made


def make_sun(preset, scene):
    sun = preset["sun"]
    if sun["mode"] == "off":
        return {"mode": "off"}
    data = bpy.data.lights.new("WORLD_Sun", type="SUN")
    data.energy = sun["strength"]
    data.color = world.linear_rgb(sun["colour"])
    data.angle = math.radians(sun["angle_deg"])
    ob = bpy.data.objects.new("WORLD_Sun", data)
    ob.rotation_euler = [math.radians(a) for a in world.sun_rotation_deg(sun)]
    if sun["mode"] == "object":
        scene.collection.objects.link(ob)
    else:
        rig = bpy.data.collections.new("WORLD_SunRig")     # not linked to the scene: only the instance shows it
        rig.objects.link(ob)
        holder = bpy.data.objects.new("WORLD_SunInstance", None)
        holder.instance_type = "COLLECTION"
        holder.instance_collection = rig
        scene.collection.objects.link(holder)
    return {**sun, "rotation_euler_deg": world.sun_rotation_deg(sun)}


def make_sky(scene, hints):
    sky = bpy.data.worlds.new("WORLD_Sky")
    if sky.node_tree is None:
        sky.use_nodes = True
    bg = next(n for n in sky.node_tree.nodes if n.type == "BACKGROUND")
    r, g, b = hints["world"]["colour"]
    bg.inputs["Color"].default_value = (r, g, b, 1.0)
    bg.inputs["Strength"].default_value = hints["world"]["strength"]
    scene.world = sky
    scene.view_settings.view_transform = hints["view_transform"]
    scene.view_settings.exposure = hints["exposure_ev_total"]


def measure(objects):
    pts_lo, pts_hi, tris, verts = [math.inf] * 3, [-math.inf] * 3, 0, 0
    for ob in objects:
        if ob.type != "MESH":
            continue
        mw = ob.matrix_world
        verts += len(ob.data.vertices)
        tris += sum(len(p.vertices) - 2 for p in ob.data.polygons)
        for v in ob.data.vertices:
            p = mw @ v.co
            for a in range(3):
                pts_lo[a] = min(pts_lo[a], p[a])
                pts_hi[a] = max(pts_hi[a], p[a])
    return {"triangles": tris, "vertices": verts,
            "bounds": {"min": [round(v, 4) for v in pts_lo], "max": [round(v, 4) for v in pts_hi]}}


def main():
    t0 = time.time()
    opts = parse_args(sys.argv)
    preset, preset_path = load_preset(opts)
    if opts["out"]:
        out = _out_path(opts["out"])
    else:
        out = world.next_version_path(paths.projects_dir() / "_worlds", preset["id"])
    if out.suffix.lower() != ".blend":
        raise world.WorldError("--out must end in .blend")
    report_path = _out_path(opts["report"]) if opts["report"] else out.with_name(f"{out.stem}_report.json")
    # both targets are checked before any work, so a refusal never leaves half a result
    out = saveguard.check_write_path(out)
    report_path = saveguard.check_write_path(report_path)

    bpy.ops.wm.read_factory_settings(use_empty=True)       # no factory cube, camera or light
    scene = bpy.context.scene
    ground = bpy.data.collections.new("WORLD_Blocks")
    scene.collection.children.link(ground)

    footprints, setpieces = [], []
    if preset["setpieces"]:
        holder = bpy.data.collections.new("WORLD_SetPieces")
        scene.collection.children.link(holder)
        for i, item in enumerate(preset["setpieces"]):
            foot, info = append_setpiece(item, i, holder)
            footprints.append(foot)
            setpieces.append(info)

    plan = world.plan_world(preset, footprints)
    if any(plan["audit"].values()):
        raise world.WorldError(f"the plan breaks the empty-zone rule: {plan['audit']}")
    blocks = make_meshes(preset, plan, ground)
    sun = make_sun(preset, scene)
    hints = world.stage_hints(preset)
    make_sky(scene, hints)
    bpy.context.view_layer.update()

    strays = sorted(o.name for o in scene.objects if o.type == "CAMERA" or (o.type == "LIGHT" and sun["mode"] != "object"))
    if strays:
        raise world.WorldError(f"unexpected cameras or lights in the world: {strays}")
    own = measure(blocks)
    everything = measure(list(scene.objects))
    if own["triangles"] != plan["counts"]["triangles"]["total"]:
        raise world.WorldError(f"Blender holds {own['triangles']} triangles, the plan says {plan['counts']['triangles']['total']}")

    saved = saveguard.safe_save_as(out)
    report = {
        "schema": world.REPORT_SCHEMA, "preset": preset["id"], "preset_file": str(preset_path), "seed": preset["seed"],
        "block_m": preset["block_m"], "extent_m": preset["extent_m"], "blend": str(saved),
        "blend_bytes": saved.stat().st_size, "blender_version": bpy.app.version_string,
        "counts": {**plan["counts"], "objects": len(scene.objects), "world_mesh_objects": len(blocks),
                   "world_vertices": own["vertices"], "triangles_with_setpieces": everything["triangles"]},
        "bounds": everything["bounds"], "world_bounds": own["bounds"],
        "objects": sorted(o.name for o in scene.objects),
        "zones": plan["zones"], "audit": plan["audit"], "placements": plan["placements"],
        "setpieces": setpieces, "sun": sun, "stage_hints": hints, "warnings": plan["warnings"],
        "build_seconds": round(time.time() - t0, 2),
    }
    saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=1), encoding="utf-8")
    for w in plan["warnings"]:
        print(f"BUILD_WORLD_WARNING {w}")
    print(f"BUILD_WORLD_OK {saved}")
    print(f"BUILD_WORLD_REPORT {report_path}")


try:
    main()
except (world.WorldError, saveguard.SaveGuardError) as exc:
    print(f"BUILD_WORLD_REFUSED {exc}")
    sys.stdout.flush()
    raise SystemExit(1)
