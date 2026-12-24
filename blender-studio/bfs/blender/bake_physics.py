"""Bake cloth or hair dynamics onto ANY mesh, headless, from a data/physics preset.

blender -b --factory-startup --python bake_physics.py -- --blend <shot-or-character.blend> --mode cloth|hair
        --preset <id> --out <PILOT_SC01_SH010_anim_v008.blend> [--object <mesh name>]
        [--make-sheet W,H,NX,NZ --sheet-top 1.35 --sheet-y 0.13 --attach-bone chest]
        [--pin-frac 0.04] [--collide a,b] [--count 300] [--hair-above-z 1.5] [--frames 1,48] [--report <json>]

cloth  The object gets a Cloth modifier with the preset's cloth values (bfs/physics_bake.py). Vertices in the group
       "pin" (made from the top edge when the object has none) are pinned. --make-sheet makes a flat sheet of W x H
       metres with NX x NZ cells; --attach-bone parents the sheet to an armature bone at the first frame's pose
       (the sheet keeps its place), so a cape can hang off the chest and move with it. Nothing else collides with the
       sheet unless --collide names a mesh.
hair   A particle system with hair dynamics on --object. The emitter is the vertices of --object above --hair-above-z
       (metres, in the object's own space), in a vertex group "hair_emit". The hair block of the preset sets the
       dynamics; hair_length_m sets the strand length.

Both baked caches live inside the .blend (memory cache, marked baked), so the shot file carries its own simulation.
The bake runs through the point-cache operator; if that does not mark the cache baked, the frames are stepped instead.
Every result is checked and written to the report: pinned and free motion, the largest per-frame move, non-finite values.
Saved through bfs.saveguard: projects only, never over a file, never into library\\.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

from bfs import models, naming, paths, physics_bake, saveguard, wind  # noqa: E402

MAX_MOVE_PER_FRAME_M = 0.6      # a move bigger than this in one frame is reported as a probable blow-up
PIN_GROUP = "pin"
HAIR_GROUP = "hair_emit"


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "mode": None, "preset": None, "out": None, "object": None, "make_sheet": None,
            "sheet_top": 1.35, "sheet_y": 0.13, "attach_bone": None, "arm": None, "pin_frac": 0.04, "collide": None,
            "count": 300, "hair_above_z": None, "frames": None, "report": None, "sheet_colour": "0.55,0.08,0.12",
            "wind": None, "wind_seed": "1", "wind_scale": "1.0"}
    numeric = {"sheet_top", "sheet_y", "pin_frac", "count", "hair_above_z"}
    names = {"--blend": "blend", "--mode": "mode", "--preset": "preset", "--out": "out", "--object": "object",
             "--make-sheet": "make_sheet", "--sheet-top": "sheet_top", "--sheet-y": "sheet_y",
             "--attach-bone": "attach_bone", "--arm": "arm", "--pin-frac": "pin_frac", "--collide": "collide",
             "--count": "count", "--hair-above-z": "hair_above_z", "--frames": "frames", "--report": "report",
             "--sheet-colour": "sheet_colour", "--wind": "wind", "--wind-seed": "wind_seed", "--wind-scale": "wind_scale"}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a not in names:
            raise SystemExit(f"unknown argument {a}")
        i += 1
        if i >= len(argv):
            raise SystemExit(f"{a} needs a value")
        key = names[a]
        opts[key] = float(argv[i]) if key in numeric else argv[i]
        if key == "count":
            opts[key] = int(float(argv[i]))
        i += 1
    if not opts["blend"] or not opts["mode"] or not opts["preset"] or not opts["out"]:
        raise SystemExit("--blend, --mode, --preset and --out are required")
    if opts["mode"] not in ("cloth", "hair"):
        raise SystemExit("--mode must be cloth or hair")
    if opts["mode"] == "hair" and (not opts["object"] or opts["hair_above_z"] is None):
        raise SystemExit("hair mode needs --object and --hair-above-z")
    if opts["mode"] == "cloth" and not (opts["object"] or opts["make_sheet"]):
        raise SystemExit("cloth mode needs --object or --make-sheet")
    return opts


def load_preset(pid):
    path = REPO / "data" / "physics" / f"{pid}.json"
    if not path.is_file():
        raise SystemExit(f"no physics preset {pid} in data\\physics")
    return physics_bake.load_preset(path)


def load_wind(pid):
    path = REPO / "data" / "wind" / f"{pid}.json"
    if not path.is_file():
        raise SystemExit(f"no wind preset {pid} in data\\wind")
    return wind.load(path, wind.WIND_SCHEMA)


def find_rig(name):
    arms = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    if name:
        return next((o for o in arms if o.name == name), None)
    return next((o for o in arms if o.get("bfs_character")), arms[0] if arms else None)


def make_sheet(w, h, nx, nz, top, y, colour=(0.55, 0.08, 0.12)):
    """A flat sheet in the XZ plane, top edge at z = 0 in its own space (the object sits at (0, y, top))."""
    mesh = bpy.data.meshes.new("sheet")
    verts, faces = [], []
    for j in range(nz + 1):
        for i in range(nx + 1):
            verts.append((-w / 2 + w * i / nx, 0.0, -h * j / nz))
    for j in range(nz):
        for i in range(nx):
            a = j * (nx + 1) + i
            faces.append((a, a + 1, a + nx + 2, a + nx + 1))
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new("sheet", mesh)
    obj.location = Vector((0.0, y, top))
    bpy.context.scene.collection.objects.link(obj)
    mat = bpy.data.materials.new("cloth_sheet")
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.8
    mesh.materials.append(mat)
    return obj


def ensure_group(obj, name, indices, weight=1.0):
    grp = obj.vertex_groups.get(name) or obj.vertex_groups.new(name=name)
    grp.add(list(indices), weight, "REPLACE")
    return grp


def top_indices(obj, frac):
    """Vertices within frac of the object's own height from its top edge (object space)."""
    zs = [v.co.z for v in obj.data.vertices]
    top, bottom = max(zs), min(zs)
    band = max(1e-6, (top - bottom) * frac)
    return [v.index for v in obj.data.vertices if v.co.z >= top - band]


def set_cloth_values(settings, values):
    for attr, value in values.items():
        setattr(settings, attr, value)


def set_collision_values(collision, values):
    for attr, value in values.items():
        setattr(collision, attr, value)


def add_wind(preset, seed, frames, fps, scale=1.0):
    """A Blender wind force field blowing along the preset's direction, its strength keyed per frame."""
    empty = bpy.data.objects.new(f"wind_{preset['id']}", None)
    bpy.context.scene.collection.objects.link(empty)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = empty
    empty.select_set(True)
    bpy.ops.object.forcefield_toggle()
    empty.field.type = "WIND"
    empty.field.noise = preset["noise"]
    empty.field.seed = int(seed)
    empty.rotation_euler = Vector(preset["direction"]).normalized().to_track_quat("Z", "Y").to_euler()
    series = [v * float(scale) for v in wind.strength_series(preset, len(frames), fps, seed=seed)]
    for f, strength in zip(frames, series):
        empty.field.strength = strength
        empty.field.keyframe_insert("strength", frame=f)
    return {"preset": preset["id"], "seed": int(seed), "direction": preset["direction"], "scale": float(scale),
            "strength_min": round(min(series), 4), "strength_max": round(max(series), 4)}


def bake_cache(point_cache, obj, frame_start, frame_end, particle_system=None):
    """Bake through the point-cache operator. Returns (method, is_baked)."""
    point_cache.frame_start = frame_start
    point_cache.frame_end = frame_end
    method = "operator"
    try:
        kw = {"object": obj, "active_object": obj, "point_cache": point_cache}
        if particle_system is not None:
            kw["particle_system"] = particle_system
        with bpy.context.temp_override(**kw):
            bpy.ops.ptcache.bake(bake=True)
    except Exception as exc:  # noqa: BLE001 - the report records the reason and the fallback runs
        method = f"operator failed: {exc!r}"
    if not point_cache.is_baked:
        method = method + "; stepped frames instead"
        for f in range(frame_start, frame_end + 1):
            bpy.context.scene.frame_set(f)
            bpy.context.evaluated_depsgraph_get()
    return method, bool(point_cache.is_baked)


def local_positions(obj, frame):
    bpy.context.scene.frame_set(frame)
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me = ev.to_mesh()
    pts = [v.co.copy() for v in me.vertices]
    ev.to_mesh_clear()
    return pts


def check_cloth(obj, frames, pinned):
    first = local_positions(obj, frames[0])
    last = local_positions(obj, frames[-1])
    free = [i for i in range(len(first)) if i not in pinned]
    pin_drift = max((last[i] - first[i]).length for i in pinned) if pinned else 0.0
    free_move = max((last[i] - first[i]).length for i in free) if free else 0.0
    worst = 0.0
    finite = True
    prev = first
    for f in frames[1:]:
        cur = local_positions(obj, f)
        if not all(math.isfinite(c) for p in cur for c in p):
            finite = False
            break
        step = max((cur[i] - prev[i]).length for i in free) if free else 0.0
        worst = max(worst, step)
        prev = cur
    return {"pinned_drift_local_m": round(pin_drift, 5), "free_move_m": round(free_move, 4),
            "largest_move_per_frame_m": round(worst, 4), "finite": finite,
            "probable_blow_up": worst > MAX_MOVE_PER_FRAME_M, "free_mean_world_m": free_mean_world(obj, frames, free)}


def free_mean_world(obj, frames, free):
    """The average world position of the free vertices over the shot: comparing two bakes shows where wind pushed it."""
    if not free:
        return None
    total, count = Vector((0.0, 0.0, 0.0)), 0
    for f in frames:
        bpy.context.scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        me = ev.to_mesh()
        for i in free:
            total += ev.matrix_world @ me.vertices[i].co
            count += 1
        ev.to_mesh_clear()
    return [round(c / count, 5) for c in total]


def main():
    opts = parse_args()
    opts["blend"] = models.resolve(str(opts["blend"]), "acting")
    preset = load_preset(opts["preset"])
    out = Path(opts["out"])
    info = naming.classify(out.name, "shot-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out must be a shot file name like PILOT_SC01_SH010_anim_v008.blend, got {out.name}")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: physics is baked on a copy, never saved into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    bpy.ops.wm.open_mainfile(filepath=str(opts["blend"]))
    scene = bpy.context.scene
    if opts["frames"]:
        a, b = (int(x) for x in opts["frames"].split(","))
    else:
        a, b = scene.frame_start, scene.frame_end
    fps = scene.render.fps / scene.render.fps_base
    frames = list(range(a, b + 1))
    plan = physics_bake.plan(preset, opts["mode"])
    report = {"schema": "bfs.bake-physics.v1", "mode": opts["mode"], "preset": preset["id"],
              "source_blend": str(opts["blend"]), "frames": [a, b], "fps": fps, "plan": plan,
              "scene_gravity": tuple(round(c, 4) for c in scene.gravity)}

    if opts["mode"] == "cloth":
        if opts["make_sheet"]:
            w, h, nx, nz = (float(x) for x in opts["make_sheet"].split(","))
            colour = tuple(float(c) for c in opts["sheet_colour"].split(","))
            obj = make_sheet(w, h, int(nx), int(nz), opts["sheet_top"], opts["sheet_y"], colour)
            pinned = top_indices(obj, opts["pin_frac"])
            ensure_group(obj, PIN_GROUP, pinned)
            report["sheet"] = {"width_m": w, "height_m": h, "cells": [int(nx), int(nz)], "top_m": opts["sheet_top"]}
            if opts["attach_bone"]:
                arm = find_rig(opts["arm"])
                if arm is None or opts["attach_bone"] not in arm.pose.bones:
                    raise SystemExit("--attach-bone needs an armature with that bone")
                scene.frame_set(a)
                bpy.context.view_layer.update()
                before = obj.matrix_world.copy()
                pb = arm.pose.bones[opts["attach_bone"]]
                # parent to the bone (the standard way): the sheet keeps its place, the stage does not move it twice
                obj.parent = arm
                obj.parent_type = "BONE"
                obj.parent_bone = opts["attach_bone"]
                obj.matrix_parent_inverse = (arm.matrix_world @ pb.matrix @ Matrix.Translation((0.0, pb.bone.length, 0.0))).inverted()
                bpy.context.view_layer.update()
                drift = (obj.matrix_world.translation - before.translation).length
                report["attached_to"] = {"armature": arm.name, "bone": opts["attach_bone"], "placement_drift_m": round(drift, 6)}
        else:
            obj = bpy.data.objects.get(opts["object"])
            if obj is None or obj.type != "MESH":
                raise SystemExit(f"no mesh named {opts['object']} in the file")
            pinned = [v.index for v in obj.data.vertices
                      if PIN_GROUP in [obj.vertex_groups[g.group].name for g in v.groups]] if obj.vertex_groups.get(PIN_GROUP) else []
            if not pinned and opts["pin_frac"] > 0:
                pinned = top_indices(obj, opts["pin_frac"])
                ensure_group(obj, PIN_GROUP, pinned)
        cloth = obj.modifiers.new("Cloth", "CLOTH")
        set_cloth_values(cloth.settings, plan["cloth"])
        cloth.settings.vertex_group_mass = PIN_GROUP
        if "pin_stiffness" not in plan["cloth"]:
            cloth.settings.pin_stiffness = 1.0
            report["pin_stiffness_note"] = "not in the preset: set to 1.0 so the pin holds"
        set_collision_values(cloth.collision_settings, plan["collision"])
        cloth.collision_settings.use_collision = bool(opts["collide"])
        for name in (opts["collide"] or "").split(","):
            if not name:
                continue
            col_obj = bpy.data.objects.get(name)
            if col_obj is None or col_obj.type != "MESH":
                raise SystemExit(f"collision object {name} is not a mesh in the file")
            col_obj.modifiers.new("Collision", "COLLISION")
        report["object"] = obj.name
        report["pinned_vertices"] = len(pinned)
        if opts["wind"]:
            report["wind"] = add_wind(load_wind(opts["wind"]), opts["wind_seed"], frames, fps, opts["wind_scale"])
            cloth.settings.effector_weights.wind = 1.0
        method, baked = bake_cache(cloth.point_cache, obj, a, b)
        report["bake"] = {"method": method, "is_baked": baked}
        report["check"] = check_cloth(obj, frames, set(pinned))
    else:
        obj = bpy.data.objects.get(opts["object"])
        if obj is None or obj.type != "MESH":
            raise SystemExit(f"no mesh named {opts['object']} in the file")
        zs = [v.co.z for v in obj.data.vertices]
        emit = [v.index for v in obj.data.vertices if v.co.z >= opts["hair_above_z"]]
        if not emit:
            raise SystemExit(f"no vertices above z {opts['hair_above_z']} in {obj.name} (its top is {max(zs):.3f})")
        ensure_group(obj, HAIR_GROUP, emit)
        settings = bpy.data.particles.new("hair_" + preset["id"])
        settings.type = "HAIR"
        settings.count = opts["count"]
        settings.emit_from = "FACE"
        settings.hair_length = plan["particle"].get("hair_length", 0.08)
        settings.hair_step = 4
        settings.use_hair_bspline = True
        mod = obj.modifiers.new("Hair", "PARTICLE_SYSTEM")
        mod.particle_system.settings = settings
        psys = mod.particle_system
        psys.use_hair_dynamics = True
        psys.vertex_group_density = HAIR_GROUP
        set_cloth_values(psys.cloth.settings, plan["cloth"])
        set_collision_values(psys.cloth.collision_settings, plan["collision"])
        report["object"] = obj.name
        report["emitter_vertices"] = len(emit)
        if opts["wind"]:
            report["wind"] = add_wind(load_wind(opts["wind"]), opts["wind_seed"], frames, fps, opts["wind_scale"])
            psys.settings.effector_weights.wind = 1.0
        method, baked = bake_cache(psys.point_cache, obj, a, b, particle_system=psys)
        report["bake"] = {"method": method, "is_baked": baked}
        scene.frame_set(b)
        dg = bpy.context.evaluated_depsgraph_get()
        ev = obj.evaluated_get(dg)
        psys_ev = ev.particle_systems[0]
        count = len(psys_ev.particles)
        finite = all(math.isfinite(c) for p in psys_ev.particles for c in p.location)
        report["check"] = {"strands": count, "finite": finite}

    scene.frame_set(a)
    saved = saveguard.safe_save_as(out)
    report["saved"] = str(saved)
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_BAKE_PHYSICS_OK", json.dumps({"mode": opts["mode"], "preset": preset["id"], "bake": report["bake"],
                                             "check": report["check"], "saved": report["saved"]}))


main()
