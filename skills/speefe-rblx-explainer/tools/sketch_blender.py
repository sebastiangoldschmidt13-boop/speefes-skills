"""Draw frames of a baked scene in Blender, as a stand-in for Studio. blender -b --factory-startup -P sketch_blender.py -- BAKE.npz.json OUT W H [stud.png]"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import bpy, json, sys, os, math
from mathutils import Matrix, Vector
A = sys.argv[sys.argv.index('--') + 1:]; B = json.load(open(A[0])); OUT = A[1]; W, H = int(A[2]), int(A[3]); STUD = A[4] if len(A) > 4 and os.path.exists(A[4]) else None
for o in list(bpy.data.objects): bpy.data.objects.remove(o)
Y = Matrix(((1, 0, 0), (0, 0, -1), (0, 1, 0)))
sc = bpy.context.scene; sc.render.engine = 'BLENDER_EEVEE'; sc.render.resolution_x, sc.render.resolution_y = W, H; sc.view_settings.view_transform = 'Standard'; sc.eevee.taa_render_samples = 16
try: sc.eevee.use_shadows = True
except AttributeError: pass
w = bpy.data.worlds.new('w'); sc.world = w; w.use_nodes = True; bg = w.node_tree.nodes.get('Background') or w.node_tree.nodes.new('ShaderNodeBackground'); bg.inputs[0].default_value = (.32, .55, .95, 1); bg.inputs[1].default_value = .75
sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN')); sun.data.energy = 3.2; sun.data.angle = .02; sun.rotation_euler = (.75, .2, .7); sc.collection.objects.link(sun)
mats = {}; img = bpy.data.images.load(STUD) if STUD else None
lin = lambda c: tuple((v / 255 / 12.92 if v / 255 < .04045 else ((v / 255 + .055) / 1.055) ** 2.4) for v in c)


def mat(c, m, stud, alpha):
    k = (tuple(c), m, stud, round(alpha, 2))
    if k in mats: return mats[k]
    q = bpy.data.materials.new('m'); q.use_nodes = True; N, L = q.node_tree.nodes, q.node_tree.links; b = N.get('Principled BSDF'); b.inputs['Base Color'].default_value = (*lin(c), 1); b.inputs['Roughness'].default_value = .55
    if m == 'Neon': b.inputs['Emission Color'].default_value = (*lin(c), 1); b.inputs['Emission Strength'].default_value = 1.1
    if alpha > 0: b.inputs['Alpha'].default_value = 1 - alpha; q.surface_render_method = 'BLENDED'
    if stud and img:
        t = N.new('ShaderNodeTexImage'); t.image = img; g = N.new('ShaderNodeNewGeometry'); s = N.new('ShaderNodeSeparateXYZ'); L.new(g.outputs['Normal'], s.inputs[0]); up = N.new('ShaderNodeMath'); up.operation = 'GREATER_THAN'; up.inputs[1].default_value = .9; L.new(s.outputs[2], up.inputs[0]); L.new(g.outputs['Position'], t.inputs[0]); f = N.new('ShaderNodeMath'); f.operation = 'MULTIPLY'; L.new(up.outputs[0], f.inputs[0]); L.new(t.outputs['Alpha'], f.inputs[1]); x = N.new('ShaderNodeMix'); x.data_type = 'RGBA'; x.inputs['A'].default_value = (*lin(c), 1); L.new(t.outputs['Color'], x.inputs['B']); L.new(f.outputs[0], x.inputs['Factor']); L.new(x.outputs['Result'], b.inputs['Base Color'])
    mats[k] = q; return q


MESH = {}
def mesh(shape):
    if shape in MESH: return MESH[shape]
    if shape == 'Ball': bpy.ops.mesh.primitive_uv_sphere_add(radius=.5, segments=32, ring_count=16)
    elif shape in ('Cylinder', 'Coin'): bpy.ops.mesh.primitive_cylinder_add(radius=.5, depth=1, vertices=32, rotation=(0, math.pi / 2, 0)); bpy.ops.object.transform_apply(rotation=True)
    elif shape == 'Head': bpy.ops.mesh.primitive_cylinder_add(radius=.5, depth=1, vertices=40); o = bpy.context.object; m = o.modifiers.new('b', 'BEVEL'); m.width = .17; m.segments = 5; bpy.ops.object.modifier_apply(modifier='b')
    else: bpy.ops.mesh.primitive_cube_add(size=1)
    o = bpy.context.object; MESH[shape] = o.data; bpy.data.objects.remove(o); return MESH[shape]


def obj(shape, c, m, stud, alpha):
    o = bpy.data.objects.new('p', mesh(shape)); sc.collection.objects.link(o)
    o.data.materials.append(None) if not o.data.materials else None; o.material_slots[0].link = 'OBJECT'; o.material_slots[0].material = mat(c, m, stud, alpha); return o


def put(o, p, R, s): M = Matrix(R); o.matrix_world = Matrix.Translation(Y @ Vector(p)) @ (Y @ M @ Y.inverted()).to_4x4() @ Matrix.Diagonal((abs(s[0]), abs(s[2]), abs(s[1]), 1))


def label(txt, c, dark=True):
    d = bpy.data.curves.new('t', 'FONT'); d.body = txt; d.align_x = 'CENTER'; d.align_y = 'CENTER'; d.extrude = .02; o = bpy.data.objects.new('t', d); sc.collection.objects.link(o); d.materials.append(mat(c, 'Neon', False, 0)); return o


FACE = [('face', (30, 30, 30))]
for p in B['map']: o = obj(p['shape'], p['col'], p['mat'], p['studs'], p['alpha']) if p['alpha'] < 1 else None; o and put(o, p['pos'], p['R'], p['size'])
for p in B['map']:
    if p.get('text'):
        R = Matrix(p['R'])
        for sgn in (1, -1): t = label(p['text'][0], tuple(int(p['text'][1][i:i + 2], 16) for i in (1, 3, 5))); bpy.context.view_layer.update(); k = min(p['size'][0] * .9 / max(.1, t.dimensions.x), p['size'][1] * .82 / max(.1, t.dimensions.y)); q = R @ Matrix.Rotation(0 if sgn > 0 else math.pi, 3, 'Y'); c = Vector(p['pos']) + q @ Vector((0, 0, p['size'][2] / 2 + .05)); t.matrix_world = Matrix.Translation(Y @ c) @ (Y @ q).to_4x4() @ Matrix.Diagonal((k, k, k, 1))
D = {}
for n, d in B['things'].items(): D[n] = label(d['text'], d['col']) if d['shape'] == 'Text' else obj(d['shape'], d['col'], d['mat'], d['studs'], d['alpha'])
eyes = {}
for n in D:
    if n.endswith('/Head'): eyes[n] = [obj('Block', (25, 25, 25), 'SmoothPlastic', False, 0) for _ in range(3)]
cam = bpy.data.objects.new('c', bpy.data.cameras.new('c')); sc.collection.objects.link(cam); sc.camera = cam; cam.data.sensor_fit = 'VERTICAL'; cam.data.clip_end = 3000
bpy.context.view_layer.update(); base = {n: D[n].dimensions.copy() for n, d in B['things'].items() if d['shape'] == 'Text'}
for i, F in enumerate(B['frames']):
    e, R, fov = F['eye'], F['R'], F['fov']; cam.matrix_world = Matrix.Translation(Y @ Vector(e)) @ (Y @ Matrix(R)).to_4x4(); cam.data.angle_y = math.radians(fov)
    for n, o in D.items():
        q = F['at'].get(n); o.hide_render = q is None
        for x in eyes.get(n, []): x.hide_render = q is None
        if q is None: continue
        if n in base: k = min(q[2][0] / max(.1, base[n].x), q[2][1] / max(.1, base[n].y)); o.matrix_world = Matrix.Translation(Y @ Vector(q[0])) @ (Y @ Matrix(q[1])).to_4x4() @ Matrix.Diagonal((k, k, k, 1))
        elif n in eyes:
            put(o, q[0], q[1], (1.25, 1.25, 1.25) if not q[2] else [q[2][1] * 1.25] * 3); M = Matrix(q[1])
            for j, (dx, dy, sx, sy) in enumerate(((-.2, .12, .12, .26), (.2, .12, .12, .26), (0, -.24, .42, .07))): put(eyes[n][j], Vector(q[0]) + M @ Vector((dx, dy, -.6)), q[1], (sx, sy, .08))
        else: put(o, *q[:3])
    sc.render.filepath = os.path.join(OUT, f'{i:04}.png'); sc.render.image_settings.file_format = 'PNG'; bpy.ops.render.render(write_still=True)
