"""Apply a compiled POV walk (bfs.povwalk, bs.povwalk.walk.v1) to a scene: a keyed walking camera, light and emission
keys (flicker, lights dying), object rotations (a door slamming), ripple rings where steps land in water. Then save a NEW
.blend and, if asked, render the frames.

blender -b --factory-startup <scene.blend> --python povwalk_apply.py -- --walk <walk.json> --out <new.blend>
        [--frames-dir <new folder>] [--samples 64] [--every 1] [--only 1,120,300] [--res 1080x1920] [--quality 92]
(or: python -m bfs blender run bfs/blender/povwalk_apply.py -- --blend <scene.blend> --walk ... )

Never overwrites: --out and --frames-dir must not exist. Prints one line "POVWALK_REPORT {json}".
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--blend")
ap.add_argument("--walk", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--frames-dir")
ap.add_argument("--samples", type=int, default=64)
ap.add_argument("--every", type=int, default=1)
ap.add_argument("--only", default="")
ap.add_argument("--res", default="")
ap.add_argument("--quality", type=int, default=92)
ap.add_argument("--volume-step", type=float, default=0.0, help="volume step rate (higher = faster haze)")
ap.add_argument("--bounces", type=int, default=0, help="max light bounces (0 = keep the file's)")
a = ap.parse_args(argv)

if a.blend:
    bpy.ops.wm.open_mainfile(filepath=a.blend)
out = Path(a.out)
if out.exists():
    raise SystemExit(f"{out} exists: pick a new name")
fdir = Path(a.frames_dir) if a.frames_dir else None
if fdir and fdir.exists() and any(fdir.iterdir()):
    raise SystemExit(f"{fdir} is not empty: pick a new folder")

walk = json.loads(Path(a.walk).read_text(encoding="utf-8"))
if walk.get("schema") != "bs.povwalk.walk.v1":
    raise SystemExit("walk schema must be bs.povwalk.walk.v1")
sc = bpy.context.scene
fps = int(walk["fps"])
n = int(walk["frames"])
report = {"missing": [], "lights": 0, "emission": 0, "rotations": 0, "ripples": 0}


def fr(t):
    return t * fps + 1.0


def fcurves_of(idblock):
    ad = getattr(idblock, "animation_data", None)
    if not ad or not ad.action:
        return []
    act = ad.action
    curves = []
    try:
        curves = list(act.fcurves)
    except Exception:
        curves = []
    if not curves and hasattr(act, "layers"):
        for layer in act.layers:
            for strip in layer.strips:
                for cb in strip.channelbags:
                    curves += list(cb.fcurves)
    return curves


def set_interp(idblock, mode, path_part=None):
    for fc in fcurves_of(idblock):
        if path_part and path_part not in fc.data_path:
            continue
        for kp in fc.keyframe_points:
            kp.interpolation = mode


# ------------------------------------------------------------------ camera
cam_cfg = walk.get("camera", {})
cd = bpy.data.cameras.new("POV_walkcam")
cd.lens = float(cam_cfg.get("lens", 20.0))
cd.sensor_fit = cam_cfg.get("sensor_fit", "VERTICAL")
cd.sensor_width = cd.sensor_height = float(cam_cfg.get("sensor", 36.0))
cd.clip_start = float(cam_cfg.get("clip_start", 0.05))
cd.clip_end = 300.0
cd.dof.use_dof = False
cam = bpy.data.objects.new("POV_walkcam", cd)
sc.collection.objects.link(cam)
cam.rotation_mode = "XYZ"
for i, (x, y, z, yaw, pitch, roll) in enumerate(walk["frame_data"]):
    f = i + 1
    cam.location = (x, y, z)
    cam.rotation_euler = (math.radians(90.0 + pitch), math.radians(roll), math.radians(yaw))
    cam.keyframe_insert("location", frame=f)
    cam.keyframe_insert("rotation_euler", frame=f)
set_interp(cam, "LINEAR")
sc.camera = cam

res = a.res or "x".join(str(v) for v in cam_cfg.get("res", [1080, 1920]))
sc.render.resolution_x, sc.render.resolution_y = (int(v) for v in res.split("x"))
sc.render.resolution_percentage = 100
sc.render.fps = fps
sc.frame_start, sc.frame_end = 1, n
mb = float(cam_cfg.get("motion_blur", 0.0))
sc.render.use_motion_blur = mb > 0
if mb > 0:
    sc.render.motion_blur_shutter = mb

# ------------------------------------------------------------------ lights and emission
for L in walk.get("lights", []):
    keys = L["keys"]
    mode = "CONSTANT" if L.get("hard", True) else "LINEAR"
    for name in L.get("objects", []):
        ob = bpy.data.objects.get(name)
        if not ob or ob.type != "LIGHT":
            report["missing"].append(name)
            continue
        if ob.data.users > 1:
            ob.data = ob.data.copy()
        base = ob.data.get("pov_base_energy", ob.data.energy)
        ob.data["pov_base_energy"] = base
        for t, v in keys:
            ob.data.energy = base * v
            ob.data.keyframe_insert("energy", frame=fr(t))
        set_interp(ob.data, mode)
        report["lights"] += 1
    for name in L.get("emission", []):
        ob = bpy.data.objects.get(name)
        if not ob:
            report["missing"].append(name)
            continue
        for slot in ob.material_slots:
            if not slot.material or not slot.material.node_tree:
                continue
            if not slot.material.get("pov_own"):
                slot.material = slot.material.copy()
                slot.material["pov_own"] = 1
            mat = slot.material
            for node in mat.node_tree.nodes:
                if node.type != "EMISSION":
                    continue
                sock = node.inputs["Strength"]
                base = node.get("pov_base", sock.default_value)
                node["pov_base"] = base
                for t, v in keys:
                    sock.default_value = base * v
                    sock.keyframe_insert("default_value", frame=fr(t))
            set_interp(mat.node_tree, mode, "Strength")
            report["emission"] += 1

# ------------------------------------------------------------------ rotations
AX = {"x": 0, "y": 1, "z": 2}
for R in walk.get("rotations", []):
    ob = bpy.data.objects.get(R["object"])
    if not ob:
        report["missing"].append(R["object"])
        continue
    ax = AX[R.get("axis", "z")]
    for t, deg in R["keys"]:
        rot = list(ob.rotation_euler)
        rot[ax] = math.radians(deg)
        ob.rotation_euler = rot
        ob.keyframe_insert("rotation_euler", index=ax, frame=fr(t))
    set_interp(ob, R.get("interp", "BEZIER"))
    report["rotations"] += 1

# ------------------------------------------------------------------ ripples where steps land in water
water = walk.get("water")
if water:
    mat = bpy.data.materials.get(water["material"])
    if not mat:
        report["missing"].append(water["material"])
    else:
        nt = mat.node_tree
        bump = next((nd for nd in nt.nodes if nd.type == "BUMP"), None)
        host = next((o for o in bpy.data.objects if o.type == "MESH" and any(s.material == mat for s in o.material_slots)), None)
        if bump and bump.inputs["Height"].links:
            old = bump.inputs["Height"].links[0].from_socket
            tc = nt.nodes.new("ShaderNodeTexCoord")
            sep = nt.nodes.new("ShaderNodeSeparateXYZ")
            nt.links.new(tc.outputs["Object"], sep.inputs[0])
            ox, oy = (host.location.x, host.location.y) if host else (0.0, 0.0)

            def mnode(op, a_=None, b_=None, clamp=False):
                m = nt.nodes.new("ShaderNodeMath")
                m.operation = op
                m.use_clamp = clamp
                for k, v in enumerate((a_, b_)):
                    if v is None:
                        continue
                    if isinstance(v, (int, float)):
                        m.inputs[k].default_value = float(v)
                    else:
                        nt.links.new(v, m.inputs[k])
                return m

            total = old
            for st in walk["steps"]:
                if st["surface"] != "water":
                    continue
                cx, cy = st["pos"][0] - ox, st["pos"][1] - oy
                t0 = st["t"]
                dx = mnode("SUBTRACT", sep.outputs[0], cx)
                dy = mnode("SUBTRACT", sep.outputs[1], cy)
                r = mnode("SQRT", mnode("ADD", mnode("MULTIPLY", dx.outputs[0], dx.outputs[0]).outputs[0],
                                        mnode("MULTIPLY", dy.outputs[0], dy.outputs[0]).outputs[0]).outputs[0])
                d = mnode("SUBTRACT", r.outputs[0], 0.0)          # r - front, front keyed
                front = d.inputs[1]
                for t, v in ((t0 - 0.05, 0.0), (t0, 0.0), (t0 + 3.0, 0.75)):
                    front.default_value = v
                    front.keyframe_insert("default_value", frame=fr(t))
                s = mnode("SINE", mnode("MULTIPLY", d.outputs[0], 70.0).outputs[0])
                win = mnode("MULTIPLY", d.outputs[0], -30.0, clamp=True)       # only inside the front
                e = mnode("EXPONENT", mnode("MULTIPLY", r.outputs[0], -4.0).outputs[0])
                h = mnode("MULTIPLY", mnode("MULTIPLY", s.outputs[0], win.outputs[0]).outputs[0], e.outputs[0])
                amp = mnode("MULTIPLY", h.outputs[0], 0.0)
                for t, v in ((t0 - 0.05, 0.0), (t0, 0.06), (t0 + 0.6, 0.035), (t0 + 3.0, 0.0)):
                    amp.inputs[1].default_value = v
                    amp.inputs[1].keyframe_insert("default_value", frame=fr(t))
                total = mnode("ADD", total, amp.outputs[0]).outputs[0]
                report["ripples"] += 1
            nt.links.new(total, bump.inputs["Height"])
            set_interp(nt, "LINEAR")

# ------------------------------------------------------------------ render setup, save, render
prefs = bpy.context.preferences.addons["cycles"].preferences
for kind in ("OPTIX", "CUDA"):
    try:
        prefs.compute_device_type = kind
        prefs.get_devices()
        if any(d.type == kind for d in prefs.devices):
            for d in prefs.devices:
                d.use = d.type == kind
            sc.cycles.device = "GPU"
            report["device"] = kind
            break
    except Exception:
        continue
sc.cycles.samples = a.samples
sc.cycles.use_adaptive_sampling = True
sc.cycles.adaptive_threshold = 0.02
sc.cycles.use_denoising = True
if a.volume_step > 0:
    sc.cycles.volume_step_rate = a.volume_step
if a.bounces > 0:
    sc.cycles.max_bounces = a.bounces
    sc.cycles.diffuse_bounces = min(sc.cycles.diffuse_bounces, a.bounces)
    sc.cycles.glossy_bounces = min(sc.cycles.glossy_bounces, a.bounces)
    sc.cycles.volume_bounces = 0
sc.render.use_persistent_data = True     # keep the scene on the GPU between frames
sc.render.image_settings.file_format = "JPEG"
sc.render.image_settings.quality = a.quality
out.parent.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=str(out), compress=True)
report["saved"] = str(out)
print("POVWALK_REPORT " + json.dumps(report))

if fdir:
    fdir.mkdir(parents=True, exist_ok=True)
    frames = [int(x) for x in a.only.split(",") if x.strip()] or list(range(1, n + 1, max(1, a.every)))
    for f in frames:
        sc.frame_set(f)
        sc.render.filepath = str(fdir / f"walk_{f:04d}.jpg")
        bpy.ops.render.render(write_still=True)
    print("POVWALK_FRAMES", len(frames), fdir)
