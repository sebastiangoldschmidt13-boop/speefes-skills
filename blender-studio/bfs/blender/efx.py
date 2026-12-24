"""Headless Blender: build ONE effect from its JSON (data\\efx\\<id>.json, schema bs.efx.v1) at the origin.

Run (always headless, always with a timeout):

    blender.exe --factory-startup -b --python efx.py -- --effect <json> [--still <png>] [--ref-still <png>] [--report <json>]

* Particle effects (build "particles") are a real Blender particle system on a small emitter mesh. Each particle is
  an instance of a small icosphere carrying the look (colour, alpha, emission). The scene is stepped frame by frame
  from frame 1 to the still frame (Blender simulates particles only that way), then rendered.
* Mesh effects (build "mesh") are emissive flat shapes: a crossed star (muzzle flash) or a radial-falloff plane
  (screen flash). Their brightness at the still time comes from bfs.efx.flash_envelope.
* All maths (count, lifetime in frames, gravity weight, size range, flash envelope, camera) is in bfs\\efx.py.

Safety: nothing is written unless an output path is given; an existing output path is refused (never overwrite);
output under OneDrive, Desktop or Downloads is refused; no .blend is ever saved; Blender is run with --factory-startup.

--ref-still renders the same scene with the effect hidden: the proof harness diffs the two stills to count the
pixels the effect changed. Exit code 0 on success, 1 on any error.
"""

import json
import math
import sys
import time
import traceback
from pathlib import Path

import bmesh
import bpy
from mathutils import Matrix, Vector

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from bfs import efx  # noqa: E402

RES = (640, 360)
FORBIDDEN_PARTS = ("onedrive", "desktop", "downloads")
LOOKUPS = []  # names looked up from the running Blender, written to the report


def note(what):
    if what not in LOOKUPS:
        LOOKUPS.append(what)


def parse_args(argv):
    args = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"effect": None, "still": None, "ref_still": None, "report": None}
    i = 0
    while i < len(args):
        flag = args[i]
        key = flag[2:].replace("-", "_")
        if flag.startswith("--") and key in opts and i + 1 < len(args):
            opts[key] = args[i + 1]
            i += 2
        else:
            raise SystemExit(f"unknown or incomplete argument: {flag}")
    if not opts["effect"]:
        raise SystemExit("usage: -- --effect <json> [--still <png>] [--ref-still <png>] [--report <json>]")
    for key, val in opts.items():
        if val and not Path(val).is_absolute():
            opts[key] = str((REPO_ROOT / val).resolve())
    return opts


def check_new_output(path):
    p = Path(path)
    low = str(p.resolve()).lower()
    if any(part in low for part in FORBIDDEN_PARTS):
        raise SystemExit(f"refusing to write under OneDrive, Desktop or Downloads: {p}")
    if p.exists():
        raise SystemExit(f"{p} already exists; never overwrite (use the next version number)")
    p.parent.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------- scene


def clear_scene():
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    for coll in (bpy.data.meshes, bpy.data.cameras, bpy.data.lights, bpy.data.materials, bpy.data.particles):
        for block in list(coll):
            if block.users == 0:
                coll.remove(block)


def input_by_name(node, *names):
    """First input socket of a node that matches one of the names; records which name was found."""
    for n in names:
        sock = node.inputs.get(n)
        if sock is not None:
            note(f"{node.bl_idname} input '{n}'")
            return sock
    raise SystemExit(f"{node.bl_idname} has none of {names}; has {[s.name for s in node.inputs]}")


def principled(mat):
    if mat.node_tree is None:
        mat.use_nodes = True
    return next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")


def set_surface_render_method(mat, value):
    items = [i.identifier for i in bpy.types.Material.bl_rna.properties["surface_render_method"].enum_items]
    note(f"Material.surface_render_method items {items}")
    mat.surface_render_method = value if value in items else items[0]


def setup_stage(scene, cam_plan):
    items = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    eevee = [i for i in items if "EEVEE" in i]
    note(f"RenderSettings.engine items {items}")
    scene.render.engine = eevee[0]
    scene.render.resolution_x, scene.render.resolution_y = RES
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.eevee.taa_render_samples = 48
    note("SceneEEVEE.taa_render_samples")
    # the view_transform enum is dynamic (the class lists only NONE); assigning a wrong name raises a TypeError that
    # names the valid ones, so the assignment is tried and the error text is kept
    try:
        scene.view_settings.view_transform = "Standard"
        note("view_settings.view_transform 'Standard' (valid names come from the TypeError text of a wrong assignment)")
    except TypeError as e:
        raise SystemExit(f"view_transform 'Standard' rejected: {e}")

    world = bpy.data.worlds.new("EfxWorld")
    if world.node_tree is None:
        world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.10, 0.10, 0.10, 1.0)
    bg.inputs["Strength"].default_value = 1.0
    scene.world = world

    # neutral light: one soft sun from front-left above, plus the grey world as fill
    sun_data = bpy.data.lights.new("EfxSun", "SUN")
    sun_data.energy = 3.0
    sun_data.angle = math.radians(8.0)
    sun_data.color = (1.0, 1.0, 1.0)
    sun = bpy.data.objects.new("EfxSun", sun_data)
    sun.rotation_euler = (math.radians(50.0), 0.0, math.radians(-25.0))
    scene.collection.objects.link(sun)

    # ground: a 12 m grey plane at z = 0
    gm = bpy.data.meshes.new("EfxGroundMesh")
    h = 6.0
    gm.from_pydata([(-h, -h, 0), (h, -h, 0), (h, h, 0), (-h, h, 0)], [], [(0, 1, 2, 3)])
    gm.update()
    ground = bpy.data.objects.new("EfxGround", gm)
    scene.collection.objects.link(ground)
    gmat = bpy.data.materials.new("EfxGroundMat")
    pb = principled(gmat)
    pb.inputs["Base Color"].default_value = (0.2, 0.2, 0.2, 1.0)
    pb.inputs["Roughness"].default_value = 0.9
    gm.materials.append(gmat)

    cam_data = bpy.data.cameras.new("EfxCam")
    cam_data.lens = cam_plan["lens_mm"]
    cam_data.sensor_width = cam_plan["sensor_mm"]
    cam = bpy.data.objects.new("EfxCam", cam_data)
    cam.location = Vector(cam_plan["location"])
    direction = Vector(cam_plan["target"]) - cam.location
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    scene.collection.objects.link(cam)
    scene.camera = cam
    return {"engine": eevee[0], "view_transform": scene.view_settings.view_transform, "camera": cam}


# ---------------------------------------------------------------- effect builders


def look_material(name, look, emission_node_only=False):
    mat = bpy.data.materials.new(name)
    pb = principled(mat)
    c = look["colour"]
    input_by_name(pb, "Base Color").default_value = (c[0], c[1], c[2], 1.0)
    input_by_name(pb, "Roughness").default_value = 1.0
    input_by_name(pb, "Alpha").default_value = float(look["alpha"])
    input_by_name(pb, "Emission Color", "Emission").default_value = (c[0], c[1], c[2], 1.0)
    input_by_name(pb, "Emission Strength").default_value = float(look["emission_strength"])
    if look.get("soft_edge"):
        # alpha fades to zero at the silhouette: alpha_out = alpha * (1 - Layer Weight Facing)
        nt = mat.node_tree
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        sub = nt.nodes.new("ShaderNodeMath")
        mul = nt.nodes.new("ShaderNodeMath")
        sub.operation = "SUBTRACT"
        mul.operation = "MULTIPLY"
        note(f"ShaderNodeLayerWeight outputs {[o.name for o in lw.outputs]}")
        input_by_name(lw, "Blend").default_value = 0.5
        sub.inputs[0].default_value = 1.0
        mul.inputs[1].default_value = float(look["alpha"])
        nt.links.new(lw.outputs["Facing"], sub.inputs[1])
        se = look["soft_edge"]
        power = 1.0 if isinstance(se, bool) else float(se)  # true = linear falloff; a number > 1 = sharper, softer edge
        if power != 1.0:
            pw = nt.nodes.new("ShaderNodeMath")
            pw.operation = "POWER"
            pw.inputs[1].default_value = power
            nt.links.new(sub.outputs["Value"], pw.inputs[0])
            nt.links.new(pw.outputs["Value"], mul.inputs[0])
        else:
            nt.links.new(sub.outputs["Value"], mul.inputs[0])
        nt.links.new(mul.outputs["Value"], input_by_name(pb, "Alpha"))
    set_surface_render_method(mat, "DITHERED")
    return mat


def make_emitter_mesh(spec):
    bm = bmesh.new()
    shape, r, hgt = spec["shape"], float(spec["radius_m"]), float(spec["height_m"])
    if shape == "disc":
        bmesh.ops.create_circle(bm, cap_ends=True, cap_tris=True, segments=16, radius=r)
    elif shape == "sphere":
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=r)
    elif shape == "ring":
        bmesh.ops.create_cone(bm, cap_ends=False, segments=24, radius1=r, radius2=r, depth=hgt)
    else:
        raise SystemExit(f"unknown emitter shape {shape}")
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("EfxEmitterMesh")
    bm.to_mesh(mesh)
    bm.free()
    mesh.update()
    return mesh


def build_particles(scene, d):
    mapped = efx.map_particle_settings(d)
    spec = d["emitter"]
    emitter = bpy.data.objects.new("EfxEmitter", make_emitter_mesh(spec))
    emitter.location = (0.0, 0.0, float(spec["z_m"]))
    scene.collection.objects.link(emitter)

    # the instance: a unit-diameter icosphere that carries the look, parked far below and away from the camera
    im = bpy.data.meshes.new("EfxInstanceMesh")
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=0.5)
    for v in bm.verts:
        v.co.x *= mapped["instance_stretch"]  # a streak is a sphere stretched along local X (velocity-aligned axis)
    for f in bm.faces:
        f.smooth = True
    bm.to_mesh(im)
    bm.free()
    im.materials.append(look_material("EfxParticleMat", d["look"]))
    inst = bpy.data.objects.new("EfxInstance", im)
    inst.location = (0.0, 0.0, -50.0)
    inst.visible_shadow = False
    note("Object.visible_shadow (instance object: particles cast no shadow)")
    scene.collection.objects.link(inst)

    mod = emitter.modifiers.new("EfxParticles", "PARTICLE_SYSTEM")
    note("Object.modifiers.new(type='PARTICLE_SYSTEM') -> ParticleSystemModifier.particle_system")
    psys = mod.particle_system
    psys.seed = mapped["seed"]
    pset = bpy.data.particles.new("EfxParticleSettings")
    psys.settings = pset
    pset.type = "EMITTER"
    pset.count = mapped["count"]
    pset.frame_start = mapped["frame_start"]
    pset.frame_end = mapped["frame_end"]
    pset.lifetime = mapped["lifetime"]
    pset.lifetime_random = mapped["lifetime_random"]
    pset.emit_from = "FACE"
    pset.use_even_distribution = True
    pset.physics_type = "NEWTON"
    pset.normal_factor = mapped["normal_factor"]
    pset.factor_random = mapped["factor_random"]
    pset.particle_size = mapped["particle_size"]
    pset.size_random = mapped["size_random"]
    pset.drag_factor = mapped["drag_factor"]
    pset.effector_weights.gravity = mapped["effector_gravity_weight"]
    note("ParticleSettings.effector_weights.gravity (EffectorWeights.gravity)")
    pset.render_type = "OBJECT"
    pset.instance_object = inst
    pset.use_scale_instance = True
    pset.use_rotation_instance = True
    note("ParticleSettings.use_rotation_instance (instances follow the particle rotation)")
    pset.use_rotations = mapped["rotation_mode"] != "NONE"
    pset.rotation_mode = mapped["rotation_mode"]
    note(f"ParticleSettings.rotation_mode items {[i.identifier for i in pset.bl_rna.properties['rotation_mode'].enum_items]}; use_rotations")
    pset.show_unborn = False
    pset.use_dead = False
    emitter.show_instancer_for_render = False
    note("Object.show_instancer_for_render (hides the emitter mesh, keeps the particles)")
    return {"hideable": [emitter], "emitter": emitter, "psys_owner": emitter, "mapped": mapped}


def flash_material(name, colour, strength):
    """A flat emission-only material, alpha-blended (no dither noise)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    emi = nt.nodes.new("ShaderNodeEmission")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    input_by_name(emi, "Color").default_value = (colour[0], colour[1], colour[2], 1.0)
    input_by_name(emi, "Strength").default_value = strength
    nt.links.new(emi.outputs["Emission"], out.inputs["Surface"])
    set_surface_render_method(mat, "BLENDED")
    return mat


def build_star(scene, d):
    m = d["mesh"]
    outline = efx.star_outline(m["points"], m["outer_m"], m["inner_m"])
    bm = bmesh.new()
    for k in range(m["planes"]):
        scale = 1.0 if k == 0 else 0.65
        rot = 0.0 if k == 0 else math.pi / m["points"]  # the second star is turned half a spike
        y = -0.002 * k
        verts = []
        for (x, z) in outline:
            xr = (x * math.cos(rot) - z * math.sin(rot)) * scale
            zr = (x * math.sin(rot) + z * math.cos(rot)) * scale
            verts.append(bm.verts.new((xr, y, zr)))
        face = bm.faces.new(verts)
        face.material_index = min(k, 1)
    mesh = bpy.data.meshes.new("EfxStarMesh")
    bm.to_mesh(mesh)
    bm.free()
    strength = d["look"]["emission_strength"] * efx.flash_envelope(d["still"]["t_s"], m["peak_t_s"], m["fall_tau_s"])
    c = d["look"]["colour"]
    # outer star: the look colour; inner star: the same colour pushed towards white and brighter (a white-hot core)
    core = [ch * 0.4 + 0.6 for ch in c]
    mesh.materials.append(flash_material("EfxFlashOuterMat", c, strength))
    mesh.materials.append(flash_material("EfxFlashCoreMat", core, strength * 2.0))
    ob = bpy.data.objects.new("EfxStar", mesh)
    ob.visible_shadow = False  # a flash is a light source drawn as a card; it must not drop a shadow on the ground
    ob.location = (0.0, 0.0, float(d["still"]["camera"]["target_z_m"]))
    scene.collection.objects.link(ob)
    return {"hideable": [ob], "strength_at_still": strength}


def build_radial_plane(scene, d):
    m = d["mesh"]
    w, h = m["size_m"]
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=0.5)
    for v in bm.verts:
        v.co.x *= 2.0 * w
        v.co.y *= 2.0 * h
    bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi / 2, 3, "X"), verts=bm.verts)
    uv = bm.loops.layers.uv.new("UVMap")
    for f in bm.faces:
        for loop in f.loops:
            co = loop.vert.co
            loop[uv].uv = ((co.x / w) + 0.5, (co.z / h) + 0.5)
    mesh = bpy.data.meshes.new("EfxFlashPlaneMesh")
    bm.to_mesh(mesh)
    bm.free()
    mat = bpy.data.materials.new("EfxFlashMat")
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    texco = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    grad = nt.nodes.new("ShaderNodeTexGradient")
    emi = nt.nodes.new("ShaderNodeEmission")
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    note(f"ShaderNodeTexGradient.gradient_type items {[i.identifier for i in grad.bl_rna.properties['gradient_type'].enum_items]}")
    grad.gradient_type = "QUADRATIC_SPHERE"
    input_by_name(mapping, "Location").default_value = (-1.0, -1.0, 0.0)
    input_by_name(mapping, "Scale").default_value = (2.0, 2.0, 0.0)
    c = d["look"]["colour"]
    input_by_name(emi, "Color").default_value = (c[0], c[1], c[2], 1.0)
    strength = d["look"]["emission_strength"] * efx.flash_envelope(d["still"]["t_s"], m["peak_t_s"], m["fall_tau_s"])
    input_by_name(emi, "Strength").default_value = strength
    nt.links.new(texco.outputs["UV"], mapping.inputs["Vector"])
    nt.links.new(mapping.outputs["Vector"], grad.inputs["Vector"])
    nt.links.new(grad.outputs["Fac"], mix.inputs["Fac"])
    nt.links.new(transp.outputs["BSDF"], mix.inputs[1])
    nt.links.new(emi.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    set_surface_render_method(mat, "BLENDED")
    mesh.materials.append(mat)
    ob = bpy.data.objects.new("EfxFlashPlane", mesh)
    ob.visible_shadow = False
    ob.location = (0.0, 0.0, float(d["still"]["camera"]["target_z_m"]))
    scene.collection.objects.link(ob)
    return {"hideable": [ob], "strength_at_still": strength}


# ---------------------------------------------------------------- stepping and stats


def particle_stats(owner, scene):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = owner.evaluated_get(dg)
    parts = ev.particle_systems[0].particles
    alive = [p for p in parts if p.alive_state == "ALIVE"]
    out = {"total": len(parts), "alive": len(alive)}
    if alive:
        speeds = [p.velocity.length for p in alive]
        sizes = [p.size for p in alive]
        zs = [p.location.z for p in alive]
        rs = [math.hypot(p.location.x, p.location.y) for p in alive]
        out.update({
            "speed_min": min(speeds), "speed_mean": sum(speeds) / len(speeds), "speed_max": max(speeds),
            "size_min": min(sizes), "size_max": max(sizes),
            "z_min": min(zs), "z_max": max(zs), "radius_max": max(rs),
        })
    return out


def render_to(scene, path):
    scene.render.filepath = str(path)
    t0 = time.time()
    bpy.ops.render.render(write_still=True)
    return time.time() - t0


def main():
    opts = parse_args(sys.argv)
    d = efx.load_effect(opts["effect"])
    problems = efx.validate(d)
    if problems:
        raise SystemExit(f"{opts['effect']} is not a valid bs.efx.v1 effect: {problems}")
    for key in ("still", "ref_still", "report"):
        if opts[key]:
            check_new_output(opts[key])

    clear_scene()
    scene = bpy.context.scene
    cam_plan = efx.camera_for_still(d)
    stage = setup_stage(scene, cam_plan)
    scene.render.fps = d["fps"]
    scene.frame_start = 1

    built = build_particles(scene, d) if d["build"] == "particles" else (
        build_star(scene, d) if d["mesh"]["shape"] == "star" else build_radial_plane(scene, d))

    report = {
        "schema": "bs.efx-build.v1", "id": d["id"], "blender": bpy.app.version_string, "engine": stage["engine"],
        "view_transform": stage["view_transform"], "resolution": list(RES), "build": d["build"],
        "mapped": built.get("mapped"), "strength_at_still": built.get("strength_at_still"),
        "lookups": LOOKUPS,
    }

    still_f = efx.still_frame(d)
    scene.frame_end = max(still_f, 2)
    report["still_frame"] = still_f
    report["still_time_effective_s"] = (still_f - 1) / d["fps"]
    if d["build"] == "particles":
        measure_f = min(built["mapped"]["frame_end"] + 1, still_f)
        for f in range(1, still_f + 1):
            scene.frame_set(f)
            if f == measure_f:
                report["birth_stats"] = particle_stats(built["psys_owner"], scene)
                report["birth_stats_frame"] = f
        report["still_stats"] = particle_stats(built["psys_owner"], scene)
    else:
        scene.frame_set(1)

    secs = 0.0
    if opts["still"]:
        secs = render_to(scene, opts["still"])
        report["still_render_s"] = round(secs, 2)
        report["still_path"] = opts["still"]
    if opts["ref_still"]:
        for ob in built["hideable"]:
            ob.hide_render = True
        note("Object.hide_render on the emitter or flash mesh for the reference render")
        report["ref_render_s"] = round(render_to(scene, opts["ref_still"]), 2)
        report["ref_path"] = opts["ref_still"]
    if opts["report"]:
        Path(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("EFX_OK", d["id"], json.dumps({k: report.get(k) for k in ("still_frame", "still_render_s", "ref_render_s")}))


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        if e.code not in (0, None):
            print("EFX_ERROR", e.code)
            sys.exit(1)
    except Exception:
        traceback.print_exc()
        print("EFX_ERROR exception")
        sys.exit(1)
