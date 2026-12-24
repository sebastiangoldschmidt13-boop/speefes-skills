"""Makes an example building for a montage of the kind "place": a round observatory with columns, a gallery, an open dome slit, a brass telescope and lamps. Everything is made here, no file is loaded.

blender -b --factory-startup --python example_observatory.py -- observatory.blend
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math, sys
import bpy, bmesh
from mathutils import Matrix, Vector
S = bpy.context.scene; [bpy.data.objects.remove(o) for o in list(bpy.data.objects)]; tau = 2 * math.pi


def lin(h): return tuple((lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4)(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5))
def mat(name, h, metal=0., rough=.6, emit=0., bump=0., scale=3., vary=0., alpha=1.):
    m = bpy.data.materials.new(name); t = m.node_tree; b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED'); b.inputs['Base Color'].default_value = (*lin(h), 1); b.inputs['Metallic'].default_value = metal; b.inputs['Roughness'].default_value = rough
    if emit: b.inputs['Emission Color'].default_value = (*lin(h), 1); b.inputs['Emission Strength'].default_value = emit
    if bump or vary:
        g = t.nodes.new('ShaderNodeTexCoord'); n = t.nodes.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = scale; n.inputs['Detail'].default_value = 10; n.inputs['Roughness'].default_value = .62; t.links.new(g.outputs['Object'], n.inputs['Vector'])
        if bump: u = t.nodes.new('ShaderNodeBump'); u.inputs['Strength'].default_value = bump; u.inputs['Distance'].default_value = .04; t.links.new(n.outputs[0], u.inputs['Height']); t.links.new(u.outputs[0], b.inputs['Normal'])
        if vary: r = t.nodes.new('ShaderNodeValToRGB'); e = r.color_ramp.elements; e[0].position, e[1].position = .3, .72; e[0].color = (*[c * (1 - vary) for c in lin(h)], 1); e[1].color = (*[min(1, c * (1 + vary * .5)) for c in lin(h)], 1); t.links.new(n.outputs[0], r.inputs[0]); t.links.new(r.outputs[0], b.inputs['Base Color'])
    return m

def patina():
    """An old copper roof: green crust, brown metal where the rain runs."""
    m = bpy.data.materials.new('Copper roof'); t = m.node_tree; L = t.links.new; b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED'); g = t.nodes.new('ShaderNodeTexCoord'); p = t.nodes.new('ShaderNodeMapping'); p.inputs['Scale'].default_value = (2.6, 2.6, .35); L(g.outputs['Object'], p.inputs[0]); n = t.nodes.new('ShaderNodeTexNoise'); n.inputs['Scale'].default_value = 1.3; n.inputs['Detail'].default_value = 11; n.inputs['Roughness'].default_value = .70; L(p.outputs[0], n.inputs['Vector']); r = t.nodes.new('ShaderNodeValToRGB'); e = r.color_ramp.elements; e[0].position, e[0].color = .29, (*lin('#4a2f22'), 1); e[1].position, e[1].color = .74, (*lin('#9fc4b2'), 1)
    for q, h in ((.36, '#5d5a48'), (.43, '#4a7d70'), (.60, '#6a9f8f')): e.new(q).color = (*lin(h), 1)
    L(n.outputs[0], r.inputs[0]); L(r.outputs[0], b.inputs['Base Color']); k = t.nodes.new('ShaderNodeMapRange'); L(n.outputs[0], k.inputs['Value'])
    for a, v in (('From Min', .31), ('From Max', .42), ('To Min', .85), ('To Max', .0)): k.inputs[a].default_value = v
    L(k.outputs[0], b.inputs['Metallic']); b.inputs['Roughness'].default_value = .62; u = t.nodes.new('ShaderNodeBump'); u.inputs['Strength'].default_value = .35; u.inputs['Distance'].default_value = .03; L(n.outputs[0], u.inputs['Height']); L(u.outputs[0], b.inputs['Normal']); m.diffuse_color = (*lin('#5f9484'), 1); return m


STONE = mat('Sandstone', '#cdb892', 0, .82, bump=.22, scale=16, vary=.14); DARK = mat('Slate', '#3a4048', 0, .55, bump=.25, scale=4, vary=.4); FLOOR = mat('Marble floor', '#e2dccf', 0, .16, vary=.25, scale=1.6); INLAY = mat('Dark marble', '#22352f', 0, .14, vary=.3, scale=2); COPPER = patina(); BRASS = mat('Brass', '#dcb978', 1, .24); WOOD = mat('Walnut', '#5a3420', 0, .45, bump=.2, scale=9, vary=.5); LAMP = mat('Lamp', '#ffc070', 0, .5, emit=14); LENS = mat('Lens', '#1b2b55', .2, .04); BOOKS = [mat(f'Book {i}', h, 0, .6) for i, h in enumerate(('#7a2430', '#24506a', '#8a6a2a', '#2f5a3c', '#5b3a66'))]
def put(name, bm, m, smooth=False):
    me = bpy.data.meshes.new(name); bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:]); bm.to_mesh(me); bm.free(); me.materials.append(m); o = bpy.data.objects.new(name, me); S.collection.objects.link(o)
    if smooth: me.shade_smooth(); me.set_sharp_from_angle(angle=math.radians(38))
    return o
def arc(name, m, r0, r1, z0, z1, a0, a1, n=None, bevel=.02):
    """Block between two radii, two heights, two angles."""
    n = n or max(1, int(abs(a1 - a0) / math.radians(4))); b = bmesh.new(); R = []
    for i in range(n + 1): a = a0 + (a1 - a0) * i / n; c, s = math.cos(a), math.sin(a); R.append([b.verts.new((r * c, r * s, z)) for r, z in ((r0, z0), (r1, z0), (r1, z1), (r0, z1))])
    for p, q in zip(R, R[1:]): [b.faces.new((p[k], p[(k + 1) % 4], q[(k + 1) % 4], q[k])) for k in range(4)]
    if abs(abs(a1 - a0) - tau) > .001: b.faces.new(R[0]); b.faces.new(R[-1][::-1])
    else: bmesh.ops.remove_doubles(b, verts=b.verts[:], dist=1e-4)
    if bevel: bmesh.ops.bevel(b, geom=[e for e in b.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > .7], offset=bevel, segments=1, affect='EDGES')
    return put(name, b, m, True)
def turn(name, m, prof, n=32, at=(0, 0, 0), rot=None, a0=0, a1=tau):
    """Profile turned round the z axis."""
    b = bmesh.new(); full = abs(a1 - a0 - tau) < 1e-6; k = n if full else n + 1; R = [[b.verts.new((r * math.cos(a0 + (a1 - a0) * i / n), r * math.sin(a0 + (a1 - a0) * i / n), z)) for r, z in prof] for i in range(k)]
    for i in range(n): p, q = R[i], R[(i + 1) % k]; [b.faces.new((p[j], q[j], q[j + 1], p[j + 1])) for j in range(len(prof) - 1)]
    bmesh.ops.remove_doubles(b, verts=b.verts[:], dist=1e-5); o = put(name, b, m, True); o.matrix_world = Matrix.Translation(at) @ (rot or Matrix()); return o
def box(name, m, at, size, rot=0., bevel=.015): b = bmesh.new(); bmesh.ops.create_cube(b, size=1, matrix=Matrix.Diagonal((*size, 1))); bmesh.ops.bevel(b, geom=b.edges[:], offset=min(bevel, min(size) * .3), segments=1, affect='EDGES'); o = put(name, b, m, True); o.matrix_world = Matrix.Translation(at) @ Matrix.Rotation(rot, 4, 'Z'); return o


R, W, H = 8., .8, 7.2; N = 12; seg = tau / N
# steps and floor
for i in range(3): turn(f'Step {i}', STONE, [(0, .0 + .22 * i), (R + 2.6 - .7 * i, .22 * i), (R + 2.6 - .7 * i, .22 * (i + 1)), (0, .22 * (i + 1))], 72)
z = .66
for ring, (r0, r1) in enumerate(((0.9, 2.2), (2.2, 3.7), (3.7, 5.3), (5.3, R - W))):
    n = 12 + 6 * ring; [arc(f'Floor {ring}-{i}', INLAY if (i + ring) % 2 else FLOOR, r0, r1 - .03, z, z + .1, tau * i / n + .004, tau * (i + 1) / n - .004, bevel=.012) for i in range(n)]
turn('Compass', BRASS, [(0, z), (.88, z), (.88, z + .12), (0, z + .12)], 48); z += .1
# wall: a pier on every line, tall arched windows between, one side open as a gate
for i in range(N):
    a = seg * i; gate = i == 9; w = seg * .30; arc(f'Pier {i}', STONE, R - W, R, z, H, a - seg * .5, a - seg * .5 + w / 2, bevel=.03); arc(f'Pier {i}b', STONE, R - W, R, z, H, a + seg * .5 - w / 2, a + seg * .5, bevel=.03); s0, s1 = a - seg * .5 + w / 2, a + seg * .5 - w / 2; sill = z if gate else z + 1.1; top = H - 1.0
    if not gate: arc(f'Sill {i}', STONE, R - W, R, z, sill, s0, s1, bevel=.03); arc(f'Ledge {i}', DARK, R - W - .14, R + .14, sill, sill + .10, s0, s1)
    n = 9; half = (s1 - s0) / 2; rad = half * (R - W / 2); c = top - rad                                            # voussoirs
    for j in range(n):
        q0, q1 = math.pi * j / n, math.pi * (j + 1) / n; b = bmesh.new(); V = []
        for r_ in (R - W - .05, R + .05):
            for rr, q in ((rad - .02, q0), (rad + .42, q0), (rad + .42, q1), (rad - .02, q1)): ang = a + math.cos(q) * rr / (R - W / 2); V.append(b.verts.new((r_ * math.cos(ang), r_ * math.sin(ang), c + math.sin(q) * rr)))
        [b.faces.new([V[x] for x in f]) for f in ((0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0))]; put(f'Arch {i}-{j}', b, DARK if j == n // 2 else STONE)
    for k in (range(-1, 2) if not gate else ()): ang = a + k * half * .5; h = c + math.sqrt(max(0, rad * rad - (k * rad * .5) ** 2)); box(f'Mullion {i}-{k}', BRASS, ((R - W / 2) * math.cos(ang), (R - W / 2) * math.sin(ang), (sill + h) / 2), (.07, .07, h - sill), ang)
    b0 = a - seg * .5; turn(f'Column {i}', STONE, [(0, 0), (.46, 0), (.46, .18), (.36, .30), (.30, .42), (.27, 4.7), (.32, 4.85), (.46, 5.05), (.46, 5.25), (0, 5.25)], 24, (5.75 * math.cos(b0), 5.75 * math.sin(b0), z)); turn(f'Band {i}', BRASS, [(.31, 0), (.335, .03), (.335, .10), (.31, .13)], 24, (5.75 * math.cos(b0), 5.75 * math.sin(b0), z + 4.55))
    turn(f'Buttress {i}', STONE, [(0, 0), (.62, 0), (.62, .3), (.48, .45), (.42, 4.9), (.52, 5.1), (.52, 5.4), (0, 6.3)], 6, (R * 1.045 * math.cos(b0), R * 1.045 * math.sin(b0), .44)); turn(f'Ball {i}', BRASS, [(0.001, -.16)] + [(.16 * math.cos(q), .16 * math.sin(q)) for q in [(-.4 + .1 * x) * math.pi for x in range(9)]] + [(.001, .16)], 16, (R * 1.045 * math.cos(b0), R * 1.045 * math.sin(b0), 6.86))
    arc(f'Gallery {i}', WOOD, 5.2, R - W, z + 5.25, z + 5.45, a - seg * .5 + .004, a + seg * .5 - .004); arc(f'Rail {i}', BRASS, 5.24, 5.32, z + 6.32, z + 6.40, a - seg * .5, a + seg * .5, bevel=0); [turn(f'Post {i}-{k}', BRASS, [(0, 0), (.06, 0), (.03, .1), (.025, .8), (.05, .87), (0, .87)], 10, (5.28 * math.cos(q), 5.28 * math.sin(q), z + 5.45)) for k, q in enumerate(a - seg * .5 + seg * (x + .5) / 4 for x in range(4))]
    arc(f'Cornice {i}', DARK, R - W - .1, R + .42, H, H + .34, a - seg * .5 + .002, a + seg * .5 - .002, bevel=.05)
    q = a; turn(f'Chain {i}', BRASS, [(0, 0), (.015, 0), (.015, 1.0), (0, 1.0)], 6, (4.9 * math.cos(q), 4.9 * math.sin(q), z + 4.25)); turn(f'Lantern {i}', LAMP, [(0, 0), (.13, .06), (.17, .22), (.13, .38), (0, .44)], 12, (4.9 * math.cos(q), 4.9 * math.sin(q), z + 3.82)); turn(f'Cap {i}', BRASS, [(0, 0), (.24, 0), (.05, .16), (0, .16)], 12, (4.9 * math.cos(q), 4.9 * math.sin(q), z + 4.22))
    if not gate and i % 2 == 0:                                                      # book cases under the windows
        for h in range(2):
            arc(f'Shelf {i}-{h}', WOOD, R - W - .42, R - W - .02, z + .04 + h * .52, z + .09 + h * .52, s0 + .01, s1 - .01, bevel=0)
            for k in range(14): q0 = s0 + .02 + (s1 - s0 - .04) * k / 14; arc(f'Book {i}-{h}-{k}', BOOKS[(i * 5 + h * 3 + k * 7) % 5], R - W - .38, R - W - .08, z + .10 + h * .52, z + .10 + h * .52 + .30 + .09 * ((k * 5 + i) % 3) / 2, q0 + .003, q0 + (s1 - s0 - .04) / 14 - .003, 1, 0)
# dome: ribs and plates, one slice left open for the telescope
zd = H + .34; rd = R - .1; tilt = 1.12; slit = 2
for i in range(N * 2):
    a = seg / 2 * i; open_ = i in (slit * 2, slit * 2 + 1)
    for j in range(6):
        p0, p1 = math.pi / 2 * j / 6.6, math.pi / 2 * (j + 1) / 6.6
        if open_ and j < 6 and j > 0: continue
        prof = [(rd * math.cos(p) * k, rd * math.sin(p) * tilt * k) for k, P in ((1, [p0 + (p1 - p0) * x / 3 for x in range(4)]), (.975, [p1 - (p1 - p0) * x / 3 for x in range(4)])) for p in P]; prof.append(prof[0]); o = turn(f'Dome {j}-{i}', COPPER, [(r_, z_) for r_, z_ in prof], 4, (0, 0, zd), None, a + .006, a + seg / 2 - .006); b = bmesh.new(); b.from_mesh(o.data); bmesh.ops.holes_fill(b, edges=[e for e in b.edges if e.is_boundary], sides=0); bmesh.ops.recalc_face_normals(b, faces=b.faces[:]); b.to_mesh(o.data); b.free()
for i in range(N):
    a = seg * i - seg * 0 + seg / 2 * 0; b = bmesh.new(); n = 16; V = []
    for k in range(n + 1): p = math.pi / 2 * .915 * k / n; c, s = math.cos(p), math.sin(p) * tilt; V.append([b.verts.new(Matrix.Rotation(a, 3, 'Z') @ Vector((rd * c * f_, y, rd * s * f_))) for f_, y in ((.965, -.07), (1.03, -.07), (1.03, .07), (.965, .07))])
    [b.faces.new((p[k], p[(k + 1) % 4], q[(k + 1) % 4], q[k])) for p, q in zip(V, V[1:]) for k in range(4)]; b.faces.new(V[0]); b.faces.new(V[-1][::-1]); put(f'Rib {i}', b, BRASS, True).location.z = zd
top = zd + rd * math.sin(math.pi / 2 * .91) * tilt; turn('Crown', BRASS, [(.85, 0), (1.35, -.1), (1.35, .18), (.85, .28), (.85, 0)], 48, (0, 0, top - .1))
turn('Finial', BRASS, [(.0, 0), (.10, .0), (.05, .9), (.16, 1.1), (.05, 1.3), (.02, 2.3), (0, 2.4)], 16, (0, 0, top + .5)); [box(f'Spoke {i}', BRASS, (.45 * math.cos(tau * i / 6), .45 * math.sin(tau * i / 6), top + .5), (.95, .07, .07), tau * i / 6) for i in range(6)]
# telescope, looking out through the open slice
ang = seg * slit + seg / 2; ax = Vector((math.cos(ang) * math.cos(.82), math.sin(ang) * math.cos(.82), math.sin(.82))); Q = ax.to_track_quat('Z', 'Y').to_matrix().to_4x4(); c = Vector((0, 0, z + 3.3))
turn('Foot', DARK, [(0, 0), (1.25, 0), (1.25, .2), (.95, .32), (.5, .5), (.34, .9), (.30, 2.3), (.46, 2.5), (.46, 2.8), (0, 2.8)], 36, (0, 0, z + .02)); turn('Fork', BRASS, [(.44, -.18), (.72, -.18), (.72, .18), (.44, .18), (.44, -.18)], 36, c, Q)
for k, (z0, z1, r0, r1, m) in enumerate(((-2.0, -1.55, .20, .24, BRASS), (-1.55, -.9, .30, .32, DARK), (-.9, .9, .42, .42, BRASS), (.9, 2.6, .38, .40, DARK), (2.6, 3.9, .44, .48, BRASS))): turn(f'Tube {k}', m, [(0, z0), (r0, z0), (r1, z1), (r1 + .05, z1), (r1 + .05, z1 + .09), (0, z1 + .09)], 40, c, Q)
turn('Glass', LENS, [(0, 4.03), (.36, 4.0), (.40, 3.985)], 40, c, Q); turn('Eye', BRASS, [(0, -2.35), (.09, -2.35), (.12, -2.0), (0, -2.0)], 20, c, Q)
[turn(f'Wheel {k}', BRASS, [(.52 + .10 * math.cos(q), .10 * math.sin(q)) for q in [tau * x / 10 for x in range(11)]], 40, c + ax * d, Q) for k, d in enumerate((-1.2, 1.75))]
box('Desk', WOOD, (3.0, -1.6, z + .86), (1.7, .9, .08), .5); [box(f'Leg {k}', WOOD, (Vector((3.0, -1.6, z + .41)) + Matrix.Rotation(.5, 3, 'Z') @ Vector((sx * .75, sy * .36, 0)))[:], (.09, .09, .82), .5) for k, (sx, sy) in enumerate(((1, 1), (1, -1), (-1, 1), (-1, -1)))]; turn('Globe foot', BRASS, [(0, 0), (.22, 0), (.05, .1), (.04, .3), (0, .3)], 20, (3.3, -1.4, z + .9)); turn('Globe', BOOKS[1], [(.001, -.26)] + [(.26 * math.cos(q), .26 * math.sin(q)) for q in [(-.45 + .09 * x) * math.pi for x in range(11)]] + [(.001, .26)], 24, (3.3, -1.4, z + 1.42)); box('Map', FLOOR, (2.75, -1.7, z + .905), (.8, .5, .012), .7)
out = sys.argv[sys.argv.index('--') + 1] if '--' in sys.argv else 'observatory.blend'; bpy.ops.wm.save_as_mainfile(filepath=out); print('OBSERVATORY', len(bpy.data.objects), 'parts,', sum(len(o.data.polygons) for o in bpy.data.objects), 'faces')
