"""Step 3 (Blender): photographs solved grips from 8 sides. blender -b --factory-startup -P grip_view.py -- <rig.blend> <armature> <out.jpg folder> <res> <item.npz>=<grip.json> ...   one row per grip: front, front-left, left, back, right, front-right, above, below (item +X is the front)
add caps=<hand.npz> to draw the hitboxes instead of the skin"""
import os, sys, json, math
import numpy as np, bpy
from mathutils import Matrix, Vector
a = sys.argv[sys.argv.index("--") + 1:]; CAP = next((x[5:] for x in a if x.startswith("caps=")), None); a = [x for x in a if not x.startswith("caps=")]; OUT, RES = os.path.abspath(a[2]), int(a[3]); os.makedirs(OUT, exist_ok=True); JOB = [x.split("=") for x in a[4:]]
bpy.ops.wm.open_mainfile(filepath=os.path.abspath(a[0])); sc = bpy.context.scene; arm = bpy.data.objects[a[1]]; arm.data.pose_position = 'POSE'; arm.animation_data_clear(); arm.parent = None; arm.hide_render = True; W0 = arm.matrix_world.copy(); MESH = [o for o in bpy.data.objects if o.type == 'MESH' and o.find_armature() == arm]; inv = np.linalg.inv
for o in bpy.data.objects:
    if o.type == 'MESH': o.hide_render = o not in MESH or bool(CAP)
for o in MESH:
    for m in o.data.materials:
        if m: m.diffuse_color = (.80, .50, .38, 1) if "Skin" in m.name or "Head" in m.name else (.30, .42, .55, 1) if "Glove" in m.name else (.30, .30, .26, 1)
im = bpy.data.materials.new("item"); im.diffuse_color = (.85, .80, .55, 1); cm = bpy.data.materials.new("cap"); cm.diffuse_color = (.25, .75, .45, 1)
sc.render.engine = 'BLENDER_WORKBENCH'; sh = sc.display.shading; sh.light = 'STUDIO'; sh.color_type = 'MATERIAL'; sh.show_cavity = True; sh.cavity_type = 'BOTH'; sh.show_object_outline = True; sc.display.render_aa = '8'; sc.render.resolution_x = sc.render.resolution_y = RES; sc.render.resolution_percentage = 100; sc.view_settings.view_transform = 'Standard'; sc.render.image_settings.file_format = 'PNG'
cd = bpy.data.cameras.new("c"); cam = bpy.data.objects.new("c", cd); sc.collection.objects.link(cam); sc.camera = cam; cd.angle = math.radians(24); D = .50; cd.clip_start = D - .13; cd.clip_end = 3
DIR = [(1, 0, .05), (.7, .75, .1), (0, 1, .05), (-1, .05, .3), (0, -1, .05), (.7, -.75, .1), (-.15, 0, 1), (.15, 0, -1)]
for k, (it, gj) in enumerate(JOB):
    g = json.load(open(gj)); s = next(iter(g["bones"]))[-1]; q = np.load(it); me = bpy.data.meshes.new("it"); me.from_pydata(q["V"].tolist(), [], q["T"].tolist()); me.materials.append(im); io = bpy.data.objects.new("it", me); sc.collection.objects.link(io); hb = arm.data.bones["hand_" + s]; G = np.array(g["hand"]); R = lambda b: np.array(arm.data.bones[b].matrix_local)
    arm.matrix_world = Matrix((G @ inv(R("hand_" + s) @ np.eye(4))).tolist()) if abs(W0.to_scale()[0] - 1) < 1e-4 else W0
    for pb in arm.pose.bones: pb.matrix_basis = Matrix.Identity(4)
    for b, L in g["bones"].items(): p = arm.data.bones[b].parent.name; arm.pose.bones[b].matrix_basis = Matrix((inv(inv(R(p)) @ R(b)) @ np.array(L)).tolist())
    ex = []
    if CAP:
        z = np.load(CAP); bn = [str(x) for x in z["bones"]]; IR = [inv(m) for m in z["REL"]]
        for i in range(1, 16):
            c = z["cap"][i]; M = G @ np.array(g["rel"][bn[i]]) @ IR[i]; p0, p1 = (M @ np.append(c[:3], 1))[:3], (M @ np.append(c[3:6], 1))[:3]; d = Vector(p1 - p0); bpy.ops.mesh.primitive_cylinder_add(radius=c[6], depth=d.length, location=Vector((p0 + p1) / 2), rotation=d.to_track_quat('Z', 'Y').to_euler()); ex.append(bpy.context.object)
            for p in (p0, p1): bpy.ops.mesh.primitive_uv_sphere_add(radius=c[6], location=Vector(p)); ex.append(bpy.context.object)
        for o in ex: o.data.materials.append(cm); o.data.shade_smooth()
    c = Vector((G @ np.append(.5 * (z["REL"][4][:3, 3] if CAP else inv(R("hand_" + s)) @ R("middle_01_" + s) @ np.array((0, 0, 0, 1)))[:3] * 2, 1))[:3])
    for i, d in enumerate(DIR): d = Vector(d).normalized(); cam.location = c + d * D; cam.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler(); sc.render.filepath = "%s/%02d_%d.png" % (OUT, k, i); bpy.ops.render.render(write_still=True)
    for o in ex + [io]: bpy.data.objects.remove(o, do_unlink=True)
print("VIEW done", len(JOB))
