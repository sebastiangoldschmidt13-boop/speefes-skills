"""The Blender side of mc_thumb.py: builds figures from skins, armour, held things, crowds, blocks and backdrops out of the textures of the owner's own game file, lights them and renders one picture.

blender -b --factory-startup --python thumb_scene.py -- job.json
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import io, json, math, os, sys, zipfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import mc_assets
import bpy, numpy as np
from mathutils import Matrix, Vector
PX = .9375 / 16; J = json.load(open(sys.argv[sys.argv.index('--') + 1], encoding='utf-8')); S = bpy.context.scene; TMP = J['tmp']; Z = zipfile.ZipFile(J['jar']) if J.get('jar') else None
[bpy.data.objects.remove(o) for o in list(bpy.data.objects)]
GAME = mc_assets.Game(J['jar']) if J.get('jar') else None


def lin(h): return tuple((lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4)(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5))
def image(path, name=None):
    """A texture from a file or from the game file."""
    k = name or path
    if k in bpy.data.images: return bpy.data.images[k]
    if not os.path.exists(path):
        f = os.path.join(TMP, path.replace('/', '_')); n = 'assets/minecraft/textures/' + path
        if n not in GAME.names: raise SystemExit(f'NOTFOUND texture {path}')
        open(f, 'wb').write(Z.read(n)); path = f
    i = bpy.data.images.load(path); i.name = k; w, h = i.size
    if k.startswith(('block/', 'item/')) and h > w and h % w == 0:                 # an animated texture is a tall strip: keep the first picture
        a = np.array(i.pixels[:], np.float32).reshape(h, w, 4)[h - w:]; bpy.data.images.remove(i); i = bpy.data.images.new(k, w, w, alpha=True); i.pixels.foreach_set(a.ravel()); i.pack()
    return i
def pixels(i): w, h = i.size; return np.array(i.pixels[:], np.float32).reshape(h, w, 4)[::-1]


# ---------------------------------------------------------------- shapes. One quad = 4 corners (n, 4, 3) and 4 texture places (n, 4, 2)
def cuboid(w, h, d, u, v, tw, th, grow=0., top=0., rows=None, mirror=False):
    """Box in texture pixels, hangs down from z = top. Faces look the way the game folds a skin."""
    x0, x1, y0, y1 = -w / 2 - grow, w / 2 + grow, -d / 2 - grow, d / 2 + grow; zt, zb = top + grow, top - h - grow; rows = rows or h; Q, T = [], []; zz = np.linspace(zt, zb, rows + 1); vv = np.linspace(v + d, v + d + h, rows + 1)
    for (a, b, ua, ub) in (((x0, y1), (x0, y0), u, u + d), ((x0, y0), (x1, y0), u + d, u + d + w), ((x1, y0), (x1, y1), u + d + w, u + 2 * d + w), ((x1, y1), (x0, y1), u + 2 * d + w, u + 2 * d + 2 * w)):
        for i in range(rows): Q.append([(*a, zz[i + 1]), (*b, zz[i + 1]), (*b, zz[i]), (*a, zz[i])]); T.append([(ua, vv[i + 1]), (ub, vv[i + 1]), (ub, vv[i]), (ua, vv[i])])
    Q.append([(x0, y0, zt), (x1, y0, zt), (x1, y1, zt), (x0, y1, zt)]); T.append([(u + d, v + d), (u + d + w, v + d), (u + d + w, v), (u + d, v)]); Q.append([(x0, y1, zb), (x1, y1, zb), (x1, y0, zb), (x0, y0, zb)]); T.append([(u + d + w, v), (u + d + 2 * w, v), (u + d + 2 * w, v + d), (u + d + w, v + d)]); Q, T = np.array(Q, float), np.array(T, float) / (tw, th)
    if mirror: Q[..., 0] *= -1; Q = Q[:, ::-1]; T = T[:, ::-1]
    return Q, T


def raised(P, w, h, d, u, v, top=0., thick=.55):
    """The outer layer of a skin as real raised pixels."""
    Q, T = [], []; x0, x1, y0, y1 = -w / 2, w / 2, -d / 2, d / 2; F = [((x0, y1, top), (0, -1, 0), (0, 0, -1), (-1, 0, 0), u, v + d, d, h), ((x0, y0, top), (1, 0, 0), (0, 0, -1), (0, -1, 0), u + d, v + d, w, h), ((x1, y0, top), (0, 1, 0), (0, 0, -1), (1, 0, 0), u + d + w, v + d, d, h), ((x1, y1, top), (-1, 0, 0), (0, 0, -1), (0, 1, 0), u + 2 * d + w, v + d, w, h), ((x0, y1, top), (1, 0, 0), (0, -1, 0), (0, 0, 1), u + d, v, w, d), ((x0, y1, top - h), (1, 0, 0), (0, -1, 0), (0, 0, -1), u + d + w, v, w, d)]
    for o, a, b, n, fu, fv, fw, fh in F:
        o, a, b, n = map(np.array, (o, a, b, n)); on = P[fv:fv + fh, fu:fu + fw, 3] > .5
        for r in range(fh):
            for c in range(fw):
                if not on[r, c]: continue
                p = [o + a * (c + i) + b * (r + j) for i, j in ((0, 1), (1, 1), (1, 0), (0, 0))]; q = [x + n * thick for x in p]; t = [((fu + c + .5) / 64, (fv + r + .5) / 64)] * 4; Q.append(q); T.append(t)
                for k, (dr, dc) in enumerate(((1, 0), (0, 1), (-1, 0), (0, -1))):
                    rr, cc = r + dr, c + dc
                    if not (0 <= rr < fh and 0 <= cc < fw and on[rr, cc]): m = (k + 1) % 4; Q.append([p[k], p[m], q[m], q[k]]); T.append(t)
    return (np.array(Q, float), np.array(T, float)) if Q else (np.zeros((0, 4, 3)), np.zeros((0, 4, 2)))


def flat(P, thick=1.):
    """An item picture as a thin body of pixels. Origin: lower left corner, x right, z up."""
    P = P[:P.shape[1]]; n = P.shape[0]; on = P[..., 3] > .1; Q, T = [], []; h = thick / 2
    for r in range(n):
        for c in range(n):
            if not on[r, c]: continue
            x, z = c, n - 1 - r; t = [((c + .5) / n, (r + .5) / n)] * 4; A = [(x, -h, z), (x + 1, -h, z), (x + 1, -h, z + 1), (x, -h, z + 1)]; B = [(a, h, b) for a, _, b in A]; Q += [A, B[::-1]]; T += [t, t]
            for k, (dr, dc) in enumerate(((1, 0), (0, 1), (-1, 0), (0, -1))):
                rr, cc = r + dr, c + dc
                if not (0 <= rr < n and 0 <= cc < n and on[rr, cc]): m = (k + 1) % 4; Q.append([A[k], B[k], B[m], A[m]]); T.append(t)
    return np.array(Q, float) * (16 / n), np.array(T, float)


def bend(Q, at, a, axis=0):
    """Soft bend of a limb round x at height z = at, everything below turns."""
    if not a: return Q
    k = np.clip((at + 1.6 - Q[..., 2]) / 3.2, 0, 1); g = np.radians(a) * k; y, z = Q[..., 1], Q[..., 2] - at; R = Q.copy(); R[..., 1] = y * np.cos(g) - z * np.sin(g); R[..., 2] = y * np.sin(g) + z * np.cos(g) + at; return R
def move(Q, M): return Q @ np.array(M.to_3x3()).T + np.array(M.translation)
def rot(x=0, y=0, z=0): return Matrix.Rotation(math.radians(z), 4, 'Z') @ Matrix.Rotation(math.radians(y), 4, 'Y') @ Matrix.Rotation(math.radians(x), 4, 'X')
def build(name, L, mats):
    """Meshes from a list of (quads, places, material number)."""
    L = [x for x in L if len(x[0])]; Q = np.concatenate([x[0] for x in L]); T = np.concatenate([x[1] for x in L]); n = len(Q); m = np.repeat([x[2] for x in L], [len(x[0]) for x in L]); me = bpy.data.meshes.new(name); me.vertices.add(n * 4); me.vertices.foreach_set('co', Q.astype(np.float32).ravel()); me.loops.add(n * 4); me.loops.foreach_set('vertex_index', np.arange(n * 4, dtype=np.int32)); me.polygons.add(n); me.polygons.foreach_set('loop_start', np.arange(n, dtype=np.int32) * 4); [me.materials.append(x) for x in mats]; me.polygons.foreach_set('material_index', m.astype(np.int32)); uv = me.uv_layers.new(name='UV'); q = T.reshape(-1, 2).copy(); q[:, 1] = 1 - q[:, 1]; uv.data.foreach_set('uv', q.astype(np.float32).ravel()); me.update(calc_edges=True); me.validate(); return me


# ---------------------------------------------------------------- materials
FOG = J.get('fog') or {}
def node(t, k, **p):
    n = t.nodes.new(k); [setattr(n, a, b) for a, b in p.items()]; return n
def finish(t, sh):
    """Air between the camera and the thing."""
    o = node(t, 'ShaderNodeOutputMaterial'); L = t.links.new
    if FOG.get('from') is None: L(sh, o.inputs[0]); return
    c = node(t, 'ShaderNodeCameraData'); m = node(t, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); m.inputs['From Min'].default_value = FOG['from']; m.inputs['From Max'].default_value = FOG['to']; m.inputs['To Max'].default_value = FOG.get('most', .85); L(c.outputs['View Distance'], m.inputs['Value']); e = node(t, 'ShaderNodeEmission'); e.inputs[0].default_value = (*lin(FOG['colour']), 1); e.inputs[1].default_value = FOG.get('power', 1.); x = node(t, 'ShaderNodeMixShader'); L(m.outputs[0], x.inputs[0]); L(sh, x.inputs[1]); L(e.outputs[0], x.inputs[2]); L(x.outputs[0], o.inputs[0])
def cloth(name, img, rough=.75, metal=0., tint=None, glint=None, glow=0., spec=.3, repeat=True, tintmask=None):
    if name in bpy.data.materials: return bpy.data.materials[name]
    m = bpy.data.materials.new(name); t = m.node_tree; t.nodes.clear(); L = t.links.new; i = node(t, 'ShaderNodeTexImage', image=img, interpolation='Closest', extension='REPEAT' if repeat else 'CLIP'); b = node(t, 'ShaderNodeBsdfPrincipled'); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal; b.inputs['Specular IOR Level'].default_value = spec; col = i.outputs[0]
    if tint: x = node(t, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); x.inputs[0].default_value = 1; L(col, x.inputs[6]); x.inputs[7].default_value = (*lin(tint), 1); col = x.outputs[2]
    L(col, b.inputs['Base Color'])
    if glow: L(col, b.inputs['Emission Color']); b.inputs['Emission Strength'].default_value = glow
    sh = b.outputs[0]
    if glint:                                                                     # enchanted: moving light bands frozen in one picture
        g = node(t, 'ShaderNodeTexCoord'); w = node(t, 'ShaderNodeTexWave', wave_type='BANDS', bands_direction='DIAGONAL'); w.inputs['Scale'].default_value = glint.get('scale', 1.1); w.inputs['Distortion'].default_value = 5; w.inputs['Detail'].default_value = 2; w.inputs['Detail Scale'].default_value = 1.4; L(g.outputs['Object'], w.inputs['Vector']); r = node(t, 'ShaderNodeValToRGB'); r.color_ramp.elements[0].position = .35; r.color_ramp.elements[1].position = .95; L(w.outputs['Fac'], r.inputs[0]); q = node(t, 'ShaderNodeMath', operation='MULTIPLY_ADD'); L(r.outputs[0], q.inputs[0]); q.inputs[1].default_value = glint.get('power', .9); q.inputs[2].default_value = glint.get('base', .10); e = node(t, 'ShaderNodeEmission'); e.inputs[0].default_value = (*lin(glint.get('colour', '#8a2be2')), 1); L(q.outputs[0], e.inputs[1]); a = node(t, 'ShaderNodeAddShader'); L(sh, a.inputs[0]); L(e.outputs[0], a.inputs[1]); sh = a.outputs[0]
    k = node(t, 'ShaderNodeBsdfTransparent'); x = node(t, 'ShaderNodeMixShader'); L(i.outputs[1], x.inputs[0]); L(k.outputs[0], x.inputs[1]); L(sh, x.inputs[2]); finish(t, x.outputs[0]); return m
def plain(name, h, emit=0., rough=.6, metal=0.):
    m = bpy.data.materials.new(name); t = m.node_tree; t.nodes.clear(); b = node(t, 'ShaderNodeBsdfPrincipled'); b.inputs['Base Color'].default_value = (*lin(h), 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal; b.inputs['Emission Color'].default_value = (*lin(h), 1); b.inputs['Emission Strength'].default_value = emit; finish(t, b.outputs[0]); return m


# ---------------------------------------------------------------- figures
POSES = dict(stand={}, hero=dict(armR=[-6, 6, 0, -14], armL=[8, 7, 0, -10], legR=[6, 3, 0], legL=[-7, 4, 0]), hold=dict(armR=[-38, 4, 0, -30], armL=[6, 6, 0, -8], legR=[5, 2, 0], legL=[-6, 3, 0]), raise_=dict(armR=[-158, 10, 0, -14], armL=[14, 12, 0, -20], legR=[10, 4, 0], legL=[-12, 4, 0], head=[0, -10, 0]), walk=dict(armR=[34, 3, 0, -18], armL=[-34, 3, 0, -26], legR=[-30, 0, 8], legL=[28, 0, 24], body=[0, 3, 0]), run=dict(armR=[62, 6, 0, -70], armL=[-58, 6, 0, -75], legR=[-58, 0, 34], legL=[44, 0, 62], body=[0, 16, 0], head=[0, -12, 0]), scared=dict(armR=[-62, -10, 0, -84], armL=[-62, -10, 0, -84], legR=[-10, 2, 26], legL=[8, 2, 18], body=[0, -7, 0], head=[8, 4, 6]), look_up=dict(head=[0, -32, 0], armR=[6, 8, 0, -12], armL=[4, 8, 0, -12], legR=[4, 3, 0], legL=[-4, 3, 0]), sit=dict(legR=[-84, 8, 40], legL=[-84, 8, 40], armR=[-20, 10, 0, -40], armL=[-20, 10, 0, -40]), point=dict(armR=[-92, -4, 0, -4], armL=[8, 8, 0, -12], legR=[6, 3, 0], legL=[-6, 3, 0]), army=dict(armR=[-14, 4, 0, -18], armL=[0, 4, 0, -6]), swim=dict(armR=[-34, 46, 0, -34], armL=[18, 58, 0, -46], legR=[16, 9, 30], legL=[-24, 7, 44], head=[0, -10, 0]), reach=dict(armR=[-104, 8, 0, -22], armL=[-72, 20, 0, -40], legR=[-30, 6, 44], legL=[30, 6, 30], body=[0, 22, 6], head=[10, -26, -14]), row=dict(armR=[-50, 14, 0, -30], armL=[-50, 14, 0, -30], legR=[-84, 10, 0], legL=[-84, 10, 0], body=[0, 8, 0]))


def dyed(path, colour, lift=.0):
    """A texture in one colour that keeps its pixel shading: enchanted or team armour that still reads as armour."""
    k = f'dyed {path} {colour} {lift}'
    if k in bpy.data.images: return bpy.data.images[k]
    src = image(path); w, h = src.size; a = np.array(src.pixels[:], np.float32).reshape(h, w, 4); on = a[..., 3] > .1; l = a[..., :3] @ np.array([.2126, .7152, .0722], np.float32); lo, hi = np.percentile(l[on], [2, 98]) if on.any() else (0, 1); t = np.clip((l - lo) / max(hi - lo, 1e-3), 0, 1)[..., None]; c = np.array([int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)], np.float32); o = a.copy(); o[..., :3] = np.clip(c * (.34 + .86 * t) + np.clip(t - .72, 0, 1) * (1.6 + lift), 0, 1); n = bpy.data.images.new(k, w, h, alpha=True); n.pixels.foreach_set(o.ravel()); n.pack(); return n


def figure(F, name):
    """Mesh of one figure in blocks, feet at 0, looks towards -y."""
    p = {**POSES.get({'raise': 'raise_'}.get(F.get('pose', 'stand'), F.get('pose', 'stand')), {}), **F.get('joints', {})}; sk = image(F['skin'], 'skin ' + F['skin']); P = pixels(sk); slim = F.get('slim', False); aw = 3 if slim else 4; g = F.get('glint'); g = dict(colour=g) if isinstance(g, str) else g; mats = [cloth('Skin ' + F['skin'] + str(F.get('glow', 0)), sk, .82, glow=F.get('glow', 0.), repeat=False)]; L = []; three = P.shape[0] == 64
    def mat(m):
        if m.name not in [x.name for x in mats]: mats.append(m)
        return [x.name for x in mats].index(m.name)
    A = F.get('armour'); A = dict.fromkeys(('head', 'chest', 'legs', 'feet'), A) if isinstance(A, str) else A or {}; D = F.get('armour_dye'); tex = lambda k: f'entity/equipment/{"humanoid_leggings" if k == "legs" else "humanoid"}/{A[k]}.png'; arm = lambda k: mat(cloth(f'Armour {k} {A[k]} {g and g.get("colour")} {D}', dyed(tex(k), D) if D else image(tex(k)), .38, .55 if A[k] in ('iron', 'gold', 'netherite', 'copper') else .15, glint=g, spec=.6, repeat=False, tint=F.get('armour_tint')))
    by, bp, br = p.get('body', [0, 0, 0]); B = Matrix.Translation((0, 0, 12)) @ rot(bp, br, by)
    def part(u, v, w, h, d, ou, ov, M, bend_at=None, angle=0, armour=()):
        X = [(*cuboid(w, h, d, u, v, 64, P.shape[0]), 0)]
        if three and ou is not None: X.append((*raised(P, w, h, d, ou, ov), 0))
        for kind, au, av, grow, mir in armour:
            if kind in A: X.append((*cuboid(4 if w == 3 else w, h, d, au, av, 64, 32, grow, mirror=mir), arm(kind)))
        for Q, T, m in X: L.append((move(bend(Q, bend_at, angle) if bend_at is not None else Q, M), T, m))
    hy, hp, hr = p.get('head', [0, 0, 0]); part(0, 0, 8, 8, 8, 32, 0, B @ Matrix.Translation((0, 0, 12)) @ rot(hp, hr, hy) @ Matrix.Translation((0, 0, 8)), armour=[('head', 0, 0, 1.0, False)]); part(16, 16, 8, 12, 4, 16, 32, B @ Matrix.Translation((0, 0, 12)), armour=[('legs', 16, 16, .5, False), ('chest', 16, 16, 1.0, False)])
    hands = {}
    for side, s, (u, v), (ou, ov) in (('R', -1, (40, 16), (40, 32)), ('L', 1, (32, 48) if three else (40, 16), (48, 48))):
        a, o, tw, el = p.get('arm' + side, [0, 2, 0, 0]); M = B @ Matrix.Translation((s * (4 + aw / 2), 0, 10)) @ rot(a, -s * o, tw) @ Matrix.Translation((0, 0, 2)); part(u, v, aw, 12, 4, ou, ov, M, -6, el, [('chest', 40, 16, 1.0, s > 0)]); hands[side] = M @ Matrix.Translation((0, 0, -6)) @ rot(el) @ Matrix.Translation((0, 0, -4.6))
        a, o, kn = p.get('leg' + side, [0, 0, 0]); (u, v), (ou, ov) = (((0, 16), (0, 32)) if side == 'R' else ((16, 48) if three else (0, 16), (0, 48))); part(u, v, 4, 12, 4, ou, ov, Matrix.Translation((s * 2, 0, 12)) @ rot(a, -s * o), -6, kn, [('legs', 0, 16, .5, s > 0), ('feet', 0, 16, 1.0, s > 0)])
    for key, side in (('hold', 'R'), ('left', 'L')):
        it = F.get(key)
        if not it: continue
        it = dict(item=it) if isinstance(it, str) else it
        if it['item'] == 'shield': i = 'entity/shield/shield_base_nopattern.png'; i = dyed(i, it['dye']) if it.get('dye') else image(i); m = mat(cloth(f'Shield {g} {it.get("dye")}', i, .5, .2, glint=g, repeat=False)); Q, T = cuboid(12, 22, 1, 0, 0, 64, 64, top=11); M = hands[side] @ Matrix.Translation((0 + (3 if side == 'L' else -3), -1, 2)) @ rot(90, 0, 0) @ rot(0, 0, 90 if side == 'L' else -90); L.append((move(Q, M), T, m)); continue
        path = it.get('file') or f"item/{it['item']}.png"; i = dyed(path, it['dye']) if it.get('dye') else image(path); e = it.get('glint', F.get('hold_glint', g)); e = dict(colour=e) if isinstance(e, str) else e; Q, T = flat(pixels(i), 1.); k = it.get('scale', 1.05); grip = it.get('grip', [3.2, 3.2]); Q = (Q - np.array([grip[0], 0, grip[1]])) * k; r = it.get('turn', [0, 0, 0]); M = hands[side] @ rot(*r) @ rot(0, 0, 90) @ rot(0, it.get('tilt', 45) - 0, 0); m = mat(cloth(f"Item {path} {e and e.get('colour')} {it.get('tint')} {it.get('dye')}", i, .35, .25, glint=e, glow=it.get('glow', 0.), tint=it.get('tint'), spec=.6)); L.append((move(Q, M), T, m))
    return build(name, [(Q * PX, T, m) for Q, T, m in L], mats)


# ---------------------------------------------------------------- blocks
GREEN = '#79c05a'
def faces(b):
    """Textures and tint for top, side and bottom of a block."""
    N = Z.namelist() if Z else []; h = lambda n: f'assets/minecraft/textures/block/{n}.png' in N; f = lambda *a: next((f'block/{n}.png' for n in a if h(n)), None)
    if b == 'grass_block': return [('block/grass_block_top.png', GREEN), ('block/grass_block_side.png', None), ('block/dirt.png', None)]
    b = {'snow_block': 'snow', 'water': 'water_still', 'lava': 'lava_still'}.get(b, b); b0 = b.replace('_still', '')
    s = f(b + '_side', b, b + '_side0'); t = f(b + '_top', b + '_end', b) or s; u = f(b + '_bottom', b + '_top', b) or s
    if not (s or t): raise SystemExit(f'NOTFOUND block {b}')
    tint = GREEN if b in ('oak_leaves', 'jungle_leaves', 'acacia_leaves', 'dark_oak_leaves', 'short_grass', 'fern') else '#619961' if b == 'spruce_leaves' else '#80a755' if b == 'birch_leaves' else '#3f76e4' if b0 == 'water' else None; return [(t, tint), (s or t, tint), (u, tint)]


def mc(q): return (q[0], 1 - q[2], q[1])                                              # game x, y up, z south -> x, y away, z up
def blocks(name, C, glow=None, bevel=0.):
    """C: {(x, y, z): block or (block, state)}. Shapes and textures from the game's own model files. Hidden faces are left out."""
    cache, whole, by = {}, {}, {}
    def kind(v): return v if isinstance(v, tuple) else (v, ())
    def get(k):
        if k not in cache:
            try: cache[k] = GAME.block(k[0], dict(k[1])); whole[k] = GAME.full(k[0], dict(k[1]))
            except KeyError as e: raise SystemExit(e.args[0])
        return cache[k]
    for (x, y, z), v in C.items():
        k = kind(v)
        for f in get(k):
            if f['cull']:
                a, b, c = mc_assets.DIRS[f['cull']]; o = C.get((x + a, y - c, z + b))
                if o is not None:
                    o = kind(o); get(o)
                    if whole[o] or o == k and 'leaves' not in k[0]: continue
            tint = f['tint']; p = [mc(q) for q in f['p']]; g = (glow or {}).get(k[0], f['glow'])
            by.setdefault((f['texture'], tint, g), []).append(([(x + p[i][0], y + p[i][1], z + p[i][2]) for i in (3, 2, 1, 0)], [f['t'][i] for i in (3, 2, 1, 0)]))
    mats, L = [], []
    for (tex, tint, g), F in by.items():
        im = image(tex + '.png'); w, h = im.size; Q = np.array([q for q, _ in F], float); T = np.array([t for _, t in F], float); T[..., 1] *= w / h
        mats.append(cloth(f'Block {tex} {tint} {g}', im, .85, tint=tint, glow=g, repeat=False if tex.startswith('entity/') else True)); L.append((Q, T, len(mats) - 1))
    me = build(name, L, mats); o = bpy.data.objects.new(name, me); S.collection.objects.link(o)
    if bevel:                                                                       # only for near blocks: it costs render time
        import bmesh
        bm = bmesh.new(); bm.from_mesh(me); bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=.001); bm.to_mesh(me); bm.free(); m = o.modifiers.new('Bevel', 'BEVEL'); m.width = bevel; m.segments = 2; m.limit_method = 'ANGLE'; m.harden_normals = False
    return o


def mob(M, name):
    """A game creature: shape laid out in mc_assets, texture from the game."""
    d = GAME.mob(M['mob']); im = image(d['texture']); w, h = im.size; mats = [cloth('Mob ' + M['mob'], im, .8, repeat=False)]; L = []; pose = {**d['pose'], **M.get('joints', {})}
    if d.get('eyes'): e = image(d['eyes']); mats.append(cloth('Mob eyes ' + M['mob'], e, .8, glow=M.get('eye_power', 4.), repeat=False))
    seen = {}
    for part, u, v, bw, bh, bd, x, y, z in d['boxes']:
        n = seen[part] = seen.get(part, 0) + 1
        Q, T = cuboid(bw, bh, bd, u, v, w, h, mirror=part in ('arm', 'leg') and x > 0); a = pose.get(part, 0) * (-1 if part == 'leg' and n == 2 else 1)
        R = rot(-a, 0, 0); pivot = Matrix.Translation((x, z, y - (2 if part == 'arm' else 0))) @ R @ Matrix.Translation((0, 0, 2 if part == 'arm' else 0)); L.append((move(Q, pivot), T, 0))
        if d.get('eyes') and part == 'head': Q2, T2 = cuboid(bw, bh, bd, u, v, w, h, .03); L.append((move(Q2, pivot), T2, 1))
    o = bpy.data.objects.new(name, build(name, [(Q * PX, T, m) for Q, T, m in L], mats)); S.collection.objects.link(o); o.matrix_world = Matrix.Translation(M.get('at', [0, 0, 0])) @ rot(M.get('lean', 0), M.get('tip', 0), M.get('turn', 0)) @ Matrix.Scale(M.get('scale', 1.), 4); return o


def models(List):
    """The "models" list of a plan: single blocks, items, mobs and small structures."""
    for i, M in enumerate(List):
        name = f'Model {i}'
        if 'mob' in M: mob(M, name); continue
        if 'item' in M:
            try: it = GAME.item(M['item'])
            except KeyError as e: raise SystemExit(e.args[0])
            if 'layers' in it:
                L, mats = [], []
                for j, tex in enumerate(it['layers']):
                    im = dyed(tex + '.png', M['dye']) if M.get('dye') else image(tex + '.png'); Q, T = flat(pixels(im), M.get('thick', 1.) + j * .06); Q = (Q - np.array([8, 0, 8])) / 16 * M.get('size', 1.); g = M.get('glint'); g = dict(colour=g) if isinstance(g, str) else g
                    mats.append(cloth(f'{name} {tex}', im, .35, .25, glint=g, glow=M.get('glow', 0.), spec=.6)); L.append((Q, T, j))
                o = bpy.data.objects.new(name, build(name, L, mats)); S.collection.objects.link(o); o.matrix_world = Matrix.Translation(M['at']) @ rot(*M.get('turn', [0, 0, 0])); continue
            C = {(0, 0, 0): it['block']}; size = (1, 1, 1)
        elif 'block' in M: C = {(0, 0, 0): (M['block'], tuple(sorted(M.get('state', {}).items())))}
        else: C = mc_assets.structure(M['structure'])
        o = blocks(name, C, M.get('glow_kinds'), M.get('bevel', 0.)); t = M.get('turn', 0); t = t if isinstance(t, list) else [0, 0, t]; o.matrix_world = Matrix.Translation(M.get('at', [0, 0, 0])) @ rot(*t) @ Matrix.Scale(M.get('scale', 1.), 4)


def noise2(x, y, seed):
    def g(ix, iy): v = np.sin(ix * 127.1 + iy * 311.7 + seed * 74.7) * 43758.5453; return v - np.floor(v)
    a, b = np.floor(x), np.floor(y); u, v = x - a, y - b; u, v = u * u * (3 - 2 * u), v * v * (3 - 2 * v); return (g(a, b) * (1 - u) + g(a + 1, b) * u) * (1 - v) + (g(a, b + 1) * (1 - u) + g(a + 1, b + 1) * u) * v
def fbm(x, y, seed, n=4): return sum(noise2(x * 2 ** i, y * 2 ** i, seed + i * 13) / 2 ** i for i in range(n)) / sum(1 / 2 ** i for i in range(n))


def land(W):
    """Own block landscape: meadows, hills, trees, water, a far range."""
    R = np.random.default_rng(W.get('seed', 5)); x0, x1, y0, y1 = W.get('area', [-60, 60, -6, 130]); X, Y = np.meshgrid(np.arange(x0, x1), np.arange(y0, y1), indexing='ij'); s = W.get('seed', 5); H = (fbm(X / 34, Y / 34, s) - .5) * W.get('hills', 9); far = np.clip((Y - W.get('range_from', 80)) / 40, 0, 1); H = H * (1 - .3 * far) + far ** 1.5 * W.get('range', 34) * (fbm(X / 20, Y / 20, s + 5) * 1.5 - .25).clip(0); H = np.round(H + W.get('base', -4)).astype(int); top = W.get('top', 'grass_block'); low = W.get('low', 'dirt'); rock = W.get('rock', 'stone'); snow = W.get('snow', 14); water = W.get('water', -6); C = {}
    for i in range(X.shape[0]):
        for j in range(X.shape[1]):
            h = H[i, j]; m = min(H[max(i - 1, 0), j], H[min(i + 1, X.shape[0] - 1), j], H[i, max(j - 1, 0)], H[i, min(j + 1, X.shape[1] - 1)]); p = (int(X[i, j]), int(Y[i, j])); high = h > snow - 6 + 3 * ((i * 7 + j * 13) % 5) / 5
            C[(*p, h)] = ('snow_block' if h > snow else rock) if high else ('sand' if h <= water + 1 and water is not None else top)
            for z in range(max(m, h - 14), h): C[(*p, z)] = rock if high else low
            if water is not None and h < water: C[(*p, water)] = 'water'
    lv, lg = W.get('leaves', 'oak_leaves'), W.get('log', 'oak_log')
    for _ in range(W.get('trees', 70)):
        i, j = R.integers(3, X.shape[0] - 3), R.integers(3, X.shape[1] - 3); h = H[i, j]; p = (int(X[i, j]), int(Y[i, j]))
        if h > snow - 6 or (water is not None and h <= water + 1) or math.hypot(*p) < W.get('clear', 9) or C.get((*p, h)) != top: continue
        t = int(R.integers(4, 7))
        for z in range(1, t + 1): C[(*p, h + z)] = lg
        for a in range(-2, 3):
            for b in range(-2, 3):
                for z in range(-2, 2):
                    if abs(a) + abs(b) + max(0, z) * 1.5 <= 3.2 and (a, b) != (0, 0) or z == 1 and abs(a) + abs(b) < 2: C.setdefault((p[0] + a, p[1] + b, h + t + z), lv)
    blocks('Land', C, W.get('glow')); return H, X, Y


# ---------------------------------------------------------------- backdrops without a picture
def web(B):
    """Smooth dark web with big round windows, light behind it."""
    a = J['camera']; g = bpy.data.node_groups.new('Web', 'GeometryNodeTree'); g.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry'); L = g.links.new; pos = node(g, 'GeometryNodeInputPosition'); k = B.get('scale', .16); sep = node(g, 'ShaderNodeSeparateXYZ'); wn = node(g, 'ShaderNodeTexNoise'); wn.inputs['Scale'].default_value = .055; L(pos.outputs[0], wn.inputs['Vector']); w = node(g, 'ShaderNodeVectorMath', operation='MULTIPLY_ADD'); L(wn.outputs['Color'], w.inputs[0]); w.inputs[1].default_value = (16, 16, 16); L(pos.outputs[0], w.inputs[2]); L(w.outputs[0], sep.inputs[0])
    def m(op, x, y=None):
        n = node(g, 'ShaderNodeMath', operation=op); L(x, n.inputs[0]) if not isinstance(x, (int, float)) else setattr(n.inputs[0], 'default_value', x)
        if y is not None: L(y, n.inputs[1]) if not isinstance(y, (int, float)) else setattr(n.inputs[1], 'default_value', y)
        return n.outputs[0]
    s = [m('MULTIPLY', o, k) for o in sep.outputs]; f = m('ADD', m('ADD', m('MULTIPLY', m('SINE', s[0]), m('COSINE', s[1])), m('MULTIPLY', m('SINE', s[1]), m('COSINE', s[2]))), m('MULTIPLY', m('SINE', s[2]), m('COSINE', s[0]))); d = m('SUBTRACT', B.get('thick', .55), m('ABSOLUTE', f)); v = node(g, 'GeometryNodeVolumeCube'); L(d, v.inputs['Density']); r = B.get('size', 60); v.inputs['Min'].default_value = (-r, B.get('near', 10), -r * .7); v.inputs['Max'].default_value = (r, B.get('far', 46), r * .7); [setattr(v.inputs[q], 'default_value', 150) for q in ('Resolution X', 'Resolution Y', 'Resolution Z')]; t = node(g, 'GeometryNodeVolumeToMesh'); t.inputs['Threshold'].default_value = .05; L(v.outputs[0], t.inputs['Volume']); sm = node(g, 'GeometryNodeSetShadeSmooth'); L(t.outputs[0], sm.inputs[0]); mt = node(g, 'GeometryNodeSetMaterial'); mm = bpy.data.materials.new('Web'); T = mm.node_tree; T.nodes.clear(); b = node(T, 'ShaderNodeBsdfPrincipled'); b.inputs['Base Color'].default_value = (*lin(B.get('colour', '#0b0618')), 1); b.inputs['Roughness'].default_value = .45; c = node(T, 'ShaderNodeTexCoord'); wv = node(T, 'ShaderNodeTexWave', wave_type='BANDS', bands_direction='Z'); wv.inputs['Scale'].default_value = 1.6; wv.inputs['Distortion'].default_value = 3; T.links.new(c.outputs['Object'], wv.inputs['Vector']); bu = node(T, 'ShaderNodeBump'); bu.inputs['Strength'].default_value = .35; T.links.new(wv.outputs['Fac'], bu.inputs['Height']); T.links.new(bu.outputs[0], b.inputs['Normal']); lw = node(T, 'ShaderNodeLayerWeight'); lw.inputs['Blend'].default_value = .32; pw = node(T, 'ShaderNodeMath', operation='POWER'); T.links.new(lw.outputs['Facing'], pw.inputs[0]); pw.inputs[1].default_value = B.get('edge_tight', 2.2); em = node(T, 'ShaderNodeEmission'); em.inputs[0].default_value = (*lin(B.get('light', '#8b3dff')), 1); mu = node(T, 'ShaderNodeMath', operation='MULTIPLY'); T.links.new(pw.outputs[0], mu.inputs[0]); mu.inputs[1].default_value = B.get('edge', 1.1); T.links.new(mu.outputs[0], em.inputs[1]); ad = node(T, 'ShaderNodeAddShader'); T.links.new(b.outputs[0], ad.inputs[0]); T.links.new(em.outputs[0], ad.inputs[1]); finish(T, ad.outputs[0]); mt.inputs['Material'].default_value = mm; L(sm.outputs[0], mt.inputs['Geometry']); L(mt.outputs[0], node(g, 'NodeGroupOutput').inputs[0]); o = bpy.data.objects.new('Web', bpy.data.meshes.new('Web')); S.collection.objects.link(o); o.modifiers.new('Web', 'NODES').node_group = g
    for i, (x, y, z, p) in enumerate(B.get('lights', [[-14, 30, 4, 1.], [12, 26, -6, 1.], [4, 40, 12, .8]])): lamp(f'Glow {i}', 'POINT', (x, y, z), 9000 * p * B.get('power', 1.), B.get('light', '#8b3dff'), 3)


def cv2_like(R, n):
    """Soft cloud noise 0..1, n x n."""
    a = R.random((9, 9)); q = np.linspace(0, 7.999, n); i = q.astype(int); f = q - i; f = f * f * (3 - 2 * f); r = a[i] * (1 - f[:, None]) + a[i + 1] * f[:, None]; return (r[:, i] * (1 - f) + r[:, i + 1] * f).astype(np.float32)


def disc(B):
    """A giant round thing: an eye, an eclipse, a portal. Drawn in big pixels."""
    k = B.get('kind', 'eye'); n = B.get('pixels', 96); y, x = np.mgrid[0:n, 0:n]; u, v = (x + .5) / n * 2 - 1, 1 - (y + .5) / n * 2; r = np.hypot(u, v); a = np.arctan2(v, u); R = np.random.default_rng(B.get('seed', 4)); jit = R.random((n, n)); A = np.zeros((n, n, 4), np.float32); c = lambda h: np.array(lin(h), np.float32)
    if k == 'eye':
        streak = noise2(a * 9 + 40, r * 5, 3) * .6 + jit * .4; t = np.clip(r / .92 + (streak - .5) * .28, 0, 1)[..., None]; A[..., :3] = c(B.get('inner', '#fff04a')) * (1 - t) + c(B.get('outer', '#ff5a00')) * t; ring = (r > .86) & (r < 1); A[ring, :3] = c(B.get('edge', '#3a1206')); g = math.radians(B.get('slit', 40)); p, q = u * math.cos(g) + v * math.sin(g), -u * math.sin(g) + v * math.cos(g); A[np.abs(q) < .085 * np.sqrt(np.clip(1 - (p / .72) ** 2, 0, 1)) + .0 * p, :3] = c(B.get('pupil', '#2a0502')); A[..., 3] = r < 1
    elif k == 'hole':
        g = math.radians(B.get('tilt', 0)); p, q = u * math.cos(g) + v * math.sin(g), -u * math.sin(g) + v * math.cos(g); rr = np.hypot(p, q); aa = np.arctan2(q, p); core = .30
        e = np.hypot(p, q / B.get('flat', .17)); ang = np.arctan2(q / B.get('flat', .17), p); st = .45 + .9 * noise2(ang * 2.2 + e * 2, e * 26, 7) * (.55 + .9 * noise2(e * 60, ang * 5, 9))
        disc_ = np.clip((e - .34) / .06, 0, 1) * np.clip((1 - e) / .5, 0, 1) ** 1.3 * st; front = np.where(q < 0, 1., np.clip((rr - core) / .02, 0, 1))
        arc = np.exp(-((rr - .385) / .05) ** 2) * (.5 + .7 * np.clip(q / .385, 0, 1)) * (.6 + .7 * noise2(aa * 6, rr * 40, 11)); under = np.exp(-((rr - .345) / .016) ** 2)
        halo = .30 * np.exp(-np.clip(rr - core, 0, 9) / .17) * (rr > core); body = np.clip((rr - core) / .012, 0, 1); I = disc_ * front * 1.5 + (arc + under * .9 + halo) * body
        I = I * np.clip((1 - np.abs(p)) / .12, 0, 1) * np.clip((1 - np.abs(q)) / .12, 0, 1)
        A[..., :3] = c(B.get('light', '#4ab6ff')) * I[..., None] + np.clip(I - .75, 0, 2)[..., None] * np.array([.9, .95, 1.], np.float32); black = (rr < core) & (disc_ * front < .12); A[black, :3] = 0; A[..., 3] = np.clip(np.where(black, 1, I * 1.25 + (rr < core)), 0, 1)
    else:
        core = r < .42; halo = np.exp(-((r - .46) / .035) ** 2) + .55 * np.exp(-np.clip(r - .46, 0, 9) / .16) * (r > .44); band = np.exp(-(v / (.035 + .05 * np.abs(u))) ** 2) * (np.abs(u) < .98) * np.clip(1.15 - np.abs(u), 0, 1); q = np.clip(halo + (band * 1.3 if k == 'hole' else 0), 0, 1.6)[..., None]; A[..., :3] = c(B.get('light', '#4ab6ff')) * q + np.clip(q - .8, 0, 1); A[core & (band < .3), :3] = 0; A[..., 3] = np.clip(np.where(core, 1, q[..., 0] * 1.4), 0, 1)
    i = bpy.data.images.new('Disc', n, n, alpha=True, float_buffer=True); i.colorspace_settings.name = 'Linear Rec.709'; i.pixels.foreach_set(A[::-1].ravel()); m = bpy.data.materials.new('Disc'); t = m.node_tree; t.nodes.clear(); q = node(t, 'ShaderNodeTexImage', image=i, interpolation='Closest' if k == 'eye' else 'Cubic', extension='CLIP'); e = node(t, 'ShaderNodeEmission'); e.inputs[1].default_value = B.get('power', 1.4); t.links.new(q.outputs[0], e.inputs[0]); f = node(t, 'ShaderNodeBsdfTransparent'); xs = node(t, 'ShaderNodeMixShader'); t.links.new(q.outputs[1], xs.inputs[0]); t.links.new(f.outputs[0], xs.inputs[1]); t.links.new(e.outputs[0], xs.inputs[2]); t.links.new(xs.outputs[0], node(t, 'ShaderNodeOutputMaterial').inputs[0]); h = B.get('radius', 10); me = build('Disc', [(np.array([[(-h, 0, -h), (h, 0, -h), (h, 0, h), (-h, 0, h)]], float), np.array([[(0, 1), (1, 1), (1, 0), (0, 0)]], float), 0)], [m]); o = bpy.data.objects.new('Disc', me); o.location = B.get('at', [0, 60, 4]); o.rotation_euler = [math.radians(x) for x in B.get('turn', [0, 0, 0])]; S.collection.objects.link(o)


def cubes(name, C, mat_of):
    """C: list of (x, y, z, size, key). Small boxes with one plain colour each."""
    F = (((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1)), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1)), ((0, 1, 0), (0, 0, 0), (0, 0, 1), (0, 1, 1)), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1)), ((0, 1, 0), (1, 1, 0), (1, 0, 0), (0, 0, 0)))
    keys = sorted({c[4] for c in C}); mats = [mat_of(k) for k in keys]; L = []
    for m, k in enumerate(keys):
        P = np.array([c[:4] for c in C if c[4] == k], float); Q = P[:, None, None, :3] + (np.array(F, float)[None] - .5) * P[:, None, None, 3:4]; Q = Q.reshape(-1, 4, 3); L.append((Q, np.zeros((len(Q), 4, 2)), m))
    o = bpy.data.objects.new(name, build(name, L, mats)); S.collection.objects.link(o); return o


def mix(a, b, t): return '#' + ''.join(f'{int(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t):02x}' for i in (1, 3, 5))


def eye3d(B):
    """A giant eye built from small blocks, seen from the front: glowing dome, slit, heavy lids, rings of scales."""
    cx, cy, cz = B.get('at', [2, 8, 0]); Rr = B.get('radius', 4.); R = np.random.default_rng(B.get('seed', 6)); tilt = math.radians(B.get('tilt', -8)); ct, st = math.cos(tilt), math.sin(tilt); C = []
    inner, outer, rim_ = B.get('inner', '#fff36a'), B.get('outer', '#ff6a00'), B.get('edge', '#6a1c04'); d = Rr / B.get('grain', 26); n = int(Rr * 1.5 / d)
    half = lambda x: Rr * .84 * max(0., 1 - (x / (Rr * 1.5)) ** 2) ** .72
    for i in range(-n, n + 1):
        for k in range(-n, n + 1):
            x, z = i * d, k * d
            if abs(z) > half(x) + d * 2 or abs(x) > Rr * 1.5: continue
            r = math.hypot(x, z) / Rr; depth = -math.sqrt(max(0., 1 - min(1, r / 1.6) ** 2)) * Rr * .55; streak = float(noise2(math.atan2(z, x) * 11 + 40, r * 4, 3)) * .65 + float(R.random()) * .35
            if r < 1:
                t = min(1., max(0., r ** 1.5 + (streak - .5) * .55)); key = ('glow', int(t * 11))
                if r > .9: key = ('edge', 0)
                slit = Rr * .15 * math.sqrt(max(0., 1 - (z / (Rr * .82)) ** 2))
                if abs(x + z * .06) < slit: key, depth = ('pupil', 0), depth + d * .7
                elif abs(x + z * .06) < slit + d * 1.2: key = ('glow', 11)
            else: key = ('white', int(min(5, (r - 1) * 9 + streak * 2)))
            C.append((cx + x * ct - z * st, cy + depth + float(R.random()) * d * .25, cz + x * st + z * ct, d * 1.04, key))
    for x, z, s in ((-.36, .34, 2.6), (-.25, .47, 1.4), (.30, -.38, 1.1)): C.append((cx + Rr * (x * ct - z * st), cy - Rr * .6, cz + Rr * (x * st + z * ct), d * s, ('spark', 0)))
    g = Rr / 9.; m = int(Rr * 4.2 / g)
    for i in range(-m, m + 1):
        for k in range(-int(m * .7), int(m * .7) + 1):
            x, z = (i + (k % 2) * .5) * g, k * g; h = half(x); gap = abs(z) - h
            if abs(x) <= Rr * 1.5 and gap < -g * .1: continue
            over = gap if abs(x) <= Rr * 1.5 else math.hypot(abs(x) - Rr * 1.5, z); over = max(0., over); ridge = math.exp(-((over - Rr * .10) / (Rr * .17)) ** 2); ring = .5 + .5 * math.cos(over / Rr * 9.5); far = min(1., over / (Rr * 2.4))
            depth = -ridge * Rr * .50 - ring * .14 * Rr * (1 - far) + far * Rr * .2 + float(R.random()) * g * .55
            key = ('lid', int(R.integers(3))) if over < Rr * .22 else ('scale', min(5, int(far * 4 + R.random() * 2)))
            C.append((cx + x * ct - z * st, cy + depth, cz + x * st + z * ct, g * (1.02 + .25 * float(R.random())), key))
    hide, deep = B.get('hide', '#2a6a78'), B.get('deep', '#04141f')
    def mat_of(key):
        k, i = key; name = f'Eye {k} {i}'
        if k == 'glow': return plain(name, mix(inner, outer, (i / 11) ** 1.3), B.get('power', 1.15) * (1. if i < 9 else .8), .9)
        if k == 'white': return plain(name, mix('#a8701c', '#140c10', min(1, i / 4)), .18 * max(0, 3 - i) / 3, .5)
        if k == 'edge': return plain(name, rim_, .35, .8)
        if k == 'pupil': return plain(name, B.get('pupil', '#120202'), 0, .25)
        if k == 'spark': return plain(name, '#fffbe6', 2.2, .3)
        if k == 'lid': return plain(name, mix(hide, '#7a5a3a', .25 + .15 * i), 0, .42)
        return plain(name, mix(hide, deep, i / 5), 0, .38)
    cubes('Eye', C, mat_of)


# ---------------------------------------------------------------- own creature, for chase and horror pictures
def capsules(pose):
    """The body as tapered bones (from, to, radius at both ends), about 3.6 blocks tall, looking towards -y. Own design: hunched back,
    ribs, arms to the shins, a long split head with a standing mouth."""
    L = []; b = lambda a, c, r, q=None: L.append((np.array(a, float), np.array(c, float), r, r if q is None else q))
    hip, mid, top, neck, head = (0, .1, 1.45), (0, .28, 2.05), (0, .12, 2.6), (0, -.18, 2.88), (0, -.36, 2.98)
    b(hip, mid, .17, .15); b(mid, top, .15, .30); b(top, neck, .17, .09); b(neck, head, .09, .10)
    b((0, -.36, 2.72), (0, -.40, 3.52), .21, .13)                                                        # the long head
    for i in range(4): z = 2.02 + i * .14; [b((0, .24, z + .06), (s * (.30 + .02 * i), .02, z), .035, .03) or b((s * (.30 + .02 * i), .02, z), (s * .07, -.16, z - .08), .03, .02) for s in (-1, 1)]
    for i in range(5): z = 1.7 + i * .2; b((0, .34 + .05 * min(i, 2), z), (0, .50 + .03 * min(i, 2), z + .08), .045, .012)        # spine
    A = dict(stand=(((.52, .08, 2.45), (.66, .02, 1.62), (.68, -.12, .86)), ((-.52, .08, 2.45), (-.66, .02, 1.62), (-.68, -.12, .86))),
             reach=(((.62, -.1, 2.55), (.92, -.75, 2.35), (.80, -1.55, 2.02)), ((-.55, .08, 2.45), (-.95, -.2, 1.75), (-.86, -.85, 1.42))),
             loom=(((.70, .02, 2.65), (1.12, -.3, 2.05), (.92, -.82, 1.55)), ((-.70, .02, 2.65), (-1.12, -.3, 2.05), (-.92, -.82, 1.55))))[pose]
    for (sh, el, wr) in A:
        s = 1 if sh[0] > 0 else -1; b(top, sh, .16, .11); b(sh, el, .10, .065); b(el, wr, .07, .05)
        d = np.subtract(wr, el); d /= np.linalg.norm(d); side = np.cross(d, (0, 0, 1)); side /= np.linalg.norm(side) + 1e-6
        for k in (-1.5, -.5, .5, 1.5):
            k1 = np.add(wr, d * .22 + side * k * .11); k2 = k1 + d * .13 + side * k * .05 + np.array((0, -.02, -.20)); b(wr, k1, .040, .032); b(k1, k2, .030, .007)
    for s in (-1, 1): b((s * .13, .1, 1.45), (s * .30, -.22, .82), .13, .075); b((s * .30, -.22, .82), (s * .26, .16, .30), .08, .055); b((s * .26, .16, .30), (s * .32, -.20, .04), .06, .045)
    return L


def creature(B, name):
    """style "blocks": built from small cubes, for a game look. style "smooth": one skin, for a horror cover."""
    pose = B.get('pose', 'reach'); L = capsules(pose); R = np.random.default_rng(B.get('seed', 3)); style = B.get('style', 'blocks'); hide = B.get('colour', '#8d8a80'); dark = B.get('deep', '#2a2420'); power = B.get('eye_power', 5.)
    o = bpy.data.objects.new(name, None); S.collection.objects.link(o); parts = []
    def lay(x): x.parent = o; parts.append(x); return x
    if style == 'blocks':
        g = B.get('voxel', .075); lo = np.min([np.minimum(a, c) - max(r, q) for a, c, r, q in L], axis=0); hi = np.max([np.maximum(a, c) + max(r, q) for a, c, r, q in L], axis=0); ax = [np.arange(lo[i], hi[i] + g, g) for i in range(3)]; P = np.stack(np.meshgrid(*ax, indexing='ij'), -1).reshape(-1, 3); inside = np.zeros(len(P), bool)
        for a, c, r, q in L:
            d = c - a; t = np.clip((P - a) @ d / max(d @ d, 1e-9), 0, 1); inside |= np.linalg.norm(P - a - t[:, None] * d, axis=1) <= np.maximum(r + (q - r) * t, g * .62)
        V = inside.reshape([len(x) for x in ax]); W = np.pad(V, 1); core = W[2:, 1:-1, 1:-1] & W[:-2, 1:-1, 1:-1] & W[1:-1, 2:, 1:-1] & W[1:-1, :-2, 1:-1] & W[1:-1, 1:-1, 2:] & W[1:-1, 1:-1, :-2]; Q = P[(V & ~core).reshape(-1)]; n = noise2(Q[:, 0] * 5.1 + Q[:, 2] * 1.7, Q[:, 2] * 4.3 + Q[:, 1] * 3.1, 5); k = np.clip((n - .25) * 4 + R.uniform(-.6, .6, len(Q)), 0, 3).astype(int)
        lay(cubes(name + ' body', [(*q, g * 1.03, int(i)) for q, i in zip(Q, k)], lambda i: plain(f'{name} hide {i}', mix(dark, hide, .35 + i * .21), 0, .62)))
    else:
        V, F = [], []
        for a, c, r, q in L:
            d = c - a; h = np.linalg.norm(d); z = d / max(h, 1e-6); x = np.cross(z, (0, 0, 1) if abs(z[2]) < .9 else (0, 1, 0)); x /= np.linalg.norm(x); y = np.cross(z, x); n = 10; base = len(V)
            rings = [(a - z * r * .9, r * .45), (a - z * r * .4, r * .9), (a, r), (c, q), (c + z * q * .4, q * .9), (c + z * q * .9, q * .45)]
            for p, rr in rings: V += [tuple(p + (x * math.cos(t) + y * math.sin(t)) * rr) for t in np.linspace(0, 2 * math.pi, n, endpoint=False)]
            for j in range(len(rings) - 1): F += [(base + j * n + i, base + j * n + (i + 1) % n, base + (j + 1) * n + (i + 1) % n, base + (j + 1) * n + i) for i in range(n)]
            F += [tuple(base + i for i in range(n))[::-1], tuple(base + (len(rings) - 1) * n + i for i in range(n))]
        me = bpy.data.meshes.new(name); me.from_pydata(V, [], F); me.update(); x = bpy.data.objects.new(name + ' body', me); S.collection.objects.link(x); lay(x)
        m = x.modifiers.new('Skin', 'REMESH'); m.mode = 'VOXEL'; m.voxel_size = B.get('voxel', .022); m.use_smooth_shade = True
        t = bpy.data.textures.new(name + ' bumps', 'CLOUDS'); t.noise_scale = .14; t.noise_depth = 3; m = x.modifiers.new('Bumps', 'DISPLACE'); m.texture = t; m.strength = .045; m.mid_level = .5
        mm = plain(name + ' hide', hide, 0, B.get('rough', .42)); T = mm.node_tree; b = next(n for n in T.nodes if n.type == 'BSDF_PRINCIPLED'); c = node(T, 'ShaderNodeTexCoord'); nz = node(T, 'ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = 3.2; nz.inputs['Detail'].default_value = 8; nz.inputs['Roughness'].default_value = .68; T.links.new(c.outputs['Object'], nz.inputs['Vector']); r = node(T, 'ShaderNodeValToRGB'); e = r.color_ramp.elements; e[0].position, e[1].position = .38, .66; e[0].color, e[1].color = (*lin(dark), 1), (*lin(hide), 1); T.links.new(nz.outputs['Fac'], r.inputs[0]); T.links.new(r.outputs[0], b.inputs['Base Color']); bu = node(T, 'ShaderNodeBump'); bu.inputs['Strength'].default_value = .6; bu.inputs['Distance'].default_value = .03; T.links.new(nz.outputs['Fac'], bu.inputs['Height']); T.links.new(bu.outputs[0], b.inputs['Normal']); me.materials.append(mm)
    # the standing mouth with teeth, and the eyes: three on one side, one on the other
    def spike(name_, a, c, r, mat):
        d = np.subtract(c, a); z = d / np.linalg.norm(d); x = np.cross(z, (0, 0, 1) if abs(z[2]) < .9 else (0, 1, 0)); x /= np.linalg.norm(x); y = np.cross(z, x); V = [tuple(np.add(a, (x * math.cos(t) + y * math.sin(t)) * r)) for t in (0, 1.57, 3.14, 4.71)] + [tuple(c)]; me = bpy.data.meshes.new(name_); me.from_pydata(V, [], [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (3, 2, 1, 0)]); me.materials.append(mat); q = bpy.data.objects.new(name_, me); S.collection.objects.link(q); lay(q)
    front = lambda z: -.36 - .04 * (z - 2.72) / .8 - (.21 - .08 * (z - 2.72) / .8) - .012
    zz = np.linspace(2.74, 3.40, 16); wide = .085 * np.sin(np.linspace(.12, math.pi - .12, 16))
    me = bpy.data.meshes.new(name + ' mouth'); ring = [(-w, front(z) + .0, z) for z, w in zip(zz, wide)] + [(w, front(z), z) for z, w in zip(zz[::-1], wide[::-1])]; me.from_pydata([(float(a), float(c) - .012, float(d)) for a, c, d in ring], [], [tuple(range(len(ring)))]); me.materials.append(plain(name + ' throat', B.get('mouth', '#2a0306'), B.get('mouth_glow', .35), .3)); q = bpy.data.objects.new(name + ' mouth', me); S.collection.objects.link(q); lay(q)
    bone = plain(name + ' tooth', B.get('tooth', '#d9d2bd'), .08, .28)
    for i, (z, w) in enumerate(zip(zz[1:-1], wide[1:-1])):
        for s in (-1, 1):
            y = front(z) - .025; zq = z + (.018 if s > 0 else -.018); spike(f'{name} tooth {i} {s}', (s * (w + .012), y, zq), (-s * w * float(R.uniform(.05, .45)), y - float(R.uniform(.02, .07)), zq + float(R.uniform(-.03, .03))), .018, bone)
    eye = plain(name + ' eye', B.get('eyes', '#f4f0d0'), power, .3)
    for x, z, r in ((-.135, 3.27, .030), (-.15, 3.17, .020), (-.128, 3.09, .015), (.14, 3.22, .036)):
        me = bpy.data.meshes.new(name + ' eye'); me.from_pydata([(x + r * math.cos(t), front(z) - .02, z + r * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 12, endpoint=False)], [], [tuple(range(12))]); me.materials.append(eye); q = bpy.data.objects.new(name + ' eye', me); S.collection.objects.link(q); lay(q)
    k = B.get('scale', 1.); o.matrix_world = Matrix.Translation(B.get('at', [0, 0, 0])) @ rot(B.get('lean', 0), B.get('tip', 0), B.get('turn', 0)) @ Matrix.Scale(k, 4); return o


# ---------------------------------------------------------------- horror sets: own materials, no game textures
def surface(name, a, b, scale=2., rough=(.4, .8), bump=.4, wet=0., stretch=(1, 1, 1)):
    """A worn surface from noise. wet: share of it that lies under water and mirrors the light."""
    m = bpy.data.materials.new(name); t = m.node_tree; t.nodes.clear(); L = t.links.new; p = node(t, 'ShaderNodeBsdfPrincipled'); c = node(t, 'ShaderNodeNewGeometry'); v = node(t, 'ShaderNodeVectorMath', operation='MULTIPLY'); L(c.outputs['Position'], v.inputs[0]); v.inputs[1].default_value = stretch
    def noise(k, detail=10):
        n = node(t, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = k; n.inputs['Detail'].default_value = detail; n.inputs['Roughness'].default_value = .66; L(v.outputs[0], n.inputs['Vector']); return n.outputs['Fac']
    def ramp(src, p0, p1, c0, c1):
        r = node(t, 'ShaderNodeValToRGB'); e = r.color_ramp.elements; e[0].position, e[1].position = p0, p1; e[0].color, e[1].color = c0, c1; L(src, r.inputs[0]); return r.outputs[0]
    fine = noise(scale); col = ramp(fine, .36, .66, (*lin(a), 1), (*lin(b), 1)); grime = ramp(noise(scale * .23, 6), .42, .62, (.25, .25, .25, 1), (1, 1, 1, 1)); x = node(t, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); x.inputs[0].default_value = 1; L(col, x.inputs[6]); L(grime, x.inputs[7]); L(x.outputs[2], p.inputs['Base Color'])
    ro = ramp(fine, .3, .7, (rough[0],) * 3 + (1,), (rough[1],) * 3 + (1,)); bu = node(t, 'ShaderNodeBump'); bu.inputs['Strength'].default_value = bump; bu.inputs['Distance'].default_value = .06; L(noise(scale * 2.4), bu.inputs['Height'])
    if wet:
        pool = ramp(noise(scale * .2, 4), .56 - wet * .2, .60 - wet * .2, (1, 1, 1, 1), (0, 0, 0, 1)); q = node(t, 'ShaderNodeMix', data_type='RGBA'); L(pool, q.inputs[0]); L(ro, q.inputs[6]); q.inputs[7].default_value = (.03, .03, .03, 1); ro = q.outputs[2]; dry = node(t, 'ShaderNodeMath', operation='SUBTRACT'); dry.inputs[0].default_value = 1; L(pool, dry.inputs[1]); st = node(t, 'ShaderNodeMath', operation='MULTIPLY_ADD'); L(dry.outputs[0], st.inputs[0]); st.inputs[1].default_value = bump * .9; st.inputs[2].default_value = bump * .1; L(st.outputs[0], bu.inputs['Strength']); p.inputs['Specular IOR Level'].default_value = .9
    L(ro, p.inputs['Roughness']); L(bu.outputs[0], p.inputs['Normal']); finish(t, p.outputs[0]); return m


def solid(name, V, F, mat, smooth=False):
    me = bpy.data.meshes.new(name); me.from_pydata([tuple(map(float, v)) for v in V], [], F); me.materials.append(mat); me.update(); [setattr(p, 'use_smooth', smooth) for p in me.polygons]; o = bpy.data.objects.new(name, me); S.collection.objects.link(o); return o


def brick(name, at, size, mat, turn=(0, 0, 0), bevel=.012):
    """A box with worn edges, centred at at."""
    x, y, z = (v / 2 for v in size); V = [(a, b, c) for a in (-x, x) for b in (-y, y) for c in (-z, z)]; o = solid(name, V, [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)], mat); o.location = at; o.rotation_euler = [math.radians(v) for v in turn]
    if bevel: m = o.modifiers.new('Bevel', 'BEVEL'); m.width = bevel; m.segments = 2
    return o


def trunk(name, a, b, r, q, mat, R, rough=.18):
    """A crooked tapered pole: tree, branch, pipe."""
    a, b = np.array(a, float), np.array(b, float); d = b - a; z = d / np.linalg.norm(d); x = np.cross(z, (0, 0, 1) if abs(z[2]) < .9 else (0, 1, 0)); x /= np.linalg.norm(x); y = np.cross(z, x); n, k = 14, 10; V, F = [], []
    for j in range(k + 1):
        u = j / k; rr = (r + (q - r) * u) * (1.35 - .35 * min(1, u * 8) if rough else 1); c = a + d * u + (x * R.uniform(-1, 1) + y * R.uniform(-1, 1)) * r * rough * (j % k > 0)
        V += [c + (x * math.cos(t) + y * math.sin(t)) * rr * (1 + R.uniform(-rough, rough)) for t in np.linspace(0, 2 * math.pi, n, endpoint=False)]
    for j in range(k): F += [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for i in range(n)]
    return solid(name, V, F, mat, True)


def room(W):
    """kind: corridor, forest or door. The camera stands at y = -4 and looks towards +y."""
    R = np.random.default_rng(W.get('seed', 11)); kind = W.get('kind', 'corridor'); wet = W.get('wet', .8)
    if kind == 'forest':
        ground = surface('Mud', '#141310', '#3a352b', 1.6, (.45, .85), .8, wet); bark = surface('Bark', '#0f0d0b', '#3b332a', 5, (.6, .95), 1., stretch=(1, 1, .18)); leaf = surface('Litter', '#1c140b', '#4a3319', 9, (.5, .8), .3)
        brick('Ground', (0, 30, -.25), (90, 80, .5), ground, bevel=0)
        for i in range(W.get('trees', 90)):
            x = float(R.uniform(-22, 22)); y = float(R.uniform(-1, 40))
            if abs(x) < 2.2 + max(0, 6 - y) * .1 and y < 12: continue
            r = float(R.uniform(.10, .38)); top = (x + float(R.uniform(-1, 1)), y + float(R.uniform(-.6, .6)), float(R.uniform(8, 13))); trunk(f'Tree {i}', (x, y, -.2), top, r, r * .35, bark, R)
            for j in range(int(R.integers(2, 6))):
                z = float(R.uniform(2.2, 7)); u = z / top[2]; p = (x + (top[0] - x) * u, y + (top[1] - y) * u, z); e = (p[0] + float(R.uniform(-2.2, 2.2)), p[1] + float(R.uniform(-1.2, 1.2)), z + float(R.uniform(-.2, 1.6))); trunk(f'Branch {i} {j}', p, e, r * .3, .012, bark, R, .3)
        for i in range(700):
            x, y = float(R.uniform(-7, 7)), float(R.uniform(-3, 12)); brick(f'Leaf {i}', (x, y, .012), (float(R.uniform(.05, .13)), float(R.uniform(.03, .08)), .008), leaf, (float(R.uniform(-14, 14)), float(R.uniform(-14, 14)), float(R.uniform(0, 360))), 0)
        return
    wall = surface('Plaster', '#3b4038', '#7d8274', 2.2, (.55, .85), .55); low = surface('Paint', '#14231f', '#2c4a43', 3, (.25, .6), .4); floor = surface('Floor', '#171715', '#3d3b35', 3.5, (.25, .7), .45, wet); wood = surface('Wood', '#1d130c', '#4a2f1d', 6, (.35, .65), .5, stretch=(1, 1, .1)); metal = surface('Rust', '#1c1713', '#5a3a26', 7, (.3, .6), .4); trim = surface('Trim', '#202321', '#3a3f3a', 8, (.4, .7), .3)
    w, h = W.get('width', 4.4), W.get('height', 3.9)
    brick('Floor', (0, 12, -.2), (w + 4, 40, .4), floor, bevel=0); brick('Ceiling', (0, 12, h + .2), (w + 4, 40, .4), wall, bevel=0)
    if kind == 'door':
        y = W.get('wall_at', 1.6); o0, o1, top = -.55, 1.35, 3.1
        brick('Wall left', ((-w / 2 + o0) / 2 - .5, y, h / 2), (o0 + w / 2 + 1, .35, h), wall); brick('Wall right', ((w / 2 + o1) / 2 + .5, y, h / 2), (w / 2 - o1 + 1, .35, h), wall); brick('Lintel', ((o0 + o1) / 2, y, (top + h) / 2), (o1 - o0, .35, h - top), wall)
        for x in (o0 - .09, o1 + .09): brick(f'Jamb {x}', (x, y - .2, top / 2), (.18, .12, top), trim)
        brick('Head', ((o0 + o1) / 2, y - .2, top + .09), (o1 - o0 + .36, .12, .18), trim)
        a = math.radians(W.get('open', 68)); cx, cy = o0 + math.cos(a) * .9, y - .2 - math.sin(a) * .9; brick('Door', (cx, cy, top / 2), (1.8, .09, top - .03), wood, (0, 0, -math.degrees(a)))
        for z in (.75, 2.2): brick(f'Panel {z}', (cx - math.sin(a) * .06, cy - math.cos(a) * .06, z), (1.3, .03, 1.0), wood, (0, 0, -math.degrees(a)))
        brick('Knob', (o0 + math.cos(a) * 1.62 + .09, y - .2 - math.sin(a) * 1.62 + .05, 1.35), (.1, .1, .1), metal, bevel=.04)
        for s in (-1, 1): brick(f'Side {s}', (s * (w / 2 + .2), 8, h / 2), (.4, 30, h), wall, bevel=0)
        brick('Back', (0, y + 7, h / 2), (w, .3, h), wall, bevel=0)
    else:
        for s in (-1, 1):
            x = s * (w / 2 + .2); brick(f'Wall {s}', (x, 12, h / 2), (.4, 40, h), wall, bevel=0); brick(f'Skirt {s}', (s * (w / 2 - .02), 12, .6), (.06, 40, 1.2), low, bevel=0); brick(f'Rail {s}', (s * (w / 2 - .06), 12, 1.22), (.1, 40, .08), trim)
            for i, y in enumerate((-1.0, 3.2, 7.4, 11.6, 15.8, 20.)):
                y += .9 * (s > 0); brick(f'Door frame {s} {i}', (s * (w / 2 - .08), y, 1.45), (.18, 1.5, 2.9), trim); brick(f'Door leaf {s} {i}', (s * (w / 2 - .16), y + float(R.uniform(-.08, .08)), 1.38), (.08, 1.18, 2.7), wood, (0, 0, float(R.uniform(-6, 6)) * (i % 2))); brick(f'Handle {s} {i}', (s * (w / 2 - .23), y - .4, 1.3), (.06, .18, .05), metal)
        for i, y in enumerate((.8, 5.0, 9.2, 13.4, 17.6)):
            brick(f'Beam {i}', (0, y, h - .16), (w, .34, .32), trim); brick(f'Tube {i}', (0, y + 2.1, h - .09), (.16, 1.3, .08), metal)
        for i, (x, z, r) in enumerate(((-w / 2 + .18, h - .28, .09), (-w / 2 + .42, h - .14, .06), (w / 2 - .2, h - .22, .07))): trunk(f'Pipe {i}', (x, -4, z), (x, 26, z), r, r, metal, R, 0)
        brick('End', (0, 26, h / 2), (w + 1, .3, h), wall, bevel=0)
    for i in range(W.get('litter', 70)):
        x, y = float(R.uniform(-w / 2 + .15, w / 2 - .15)), float(R.uniform(-2.5, 14)); k = float(R.uniform(.03, .16)) * (1.6 - min(1, (w / 2 - abs(x)) / 1.5))
        brick(f'Litter {i}', (x, y, k * .15), (k, k * float(R.uniform(.4, 1.4)), k * .3), wall if i % 3 else wood, (float(R.uniform(-10, 10)), float(R.uniform(-10, 10)), float(R.uniform(0, 360))), .005)


# ---------------------------------------------------------------- light, camera, picture
def lamp(name, kind, at, power, colour, size, to=None):
    l = bpy.data.lights.new(name, kind); l.color = lin(colour); l.energy = power; o = bpy.data.objects.new(name, l); S.collection.objects.link(o); o.location = at
    if kind == 'SUN': l.angle = math.radians(size)
    elif kind == 'SPOT': l.spot_size = math.radians(size); l.spot_blend = .55; l.shadow_soft_size = .06
    elif kind == 'AREA': l.shape = 'DISK'; l.size = size
    else: l.shadow_soft_size = size
    if to is not None: o.rotation_euler = (Vector(to) - Vector(at)).to_track_quat('-Z', 'Y').to_euler()
    return o


def sky(W):
    w = bpy.data.worlds.new('Sky'); S.world = w; t = w.node_tree; t.nodes.clear(); L = t.links.new; o = node(t, 'ShaderNodeOutputWorld'); b = node(t, 'ShaderNodeBackground'); L(b.outputs[0], o.inputs[0]); g = node(t, 'ShaderNodeTexCoord'); z = node(t, 'ShaderNodeSeparateXYZ'); L(g.outputs['Generated'], z.inputs[0]); r = node(t, 'ShaderNodeValToRGB'); e = r.color_ramp.elements; C = W.get('colours', ['#bfe3ff', '#5fb4ff', '#1e6fe0']); e[0].position, e[1].position = .0, W.get('spread', .55); e[0].color, e[1].color = (*lin(C[0]), 1), (*lin(C[-1]), 1)
    for i, c in enumerate(C[1:-1]): q = e.new(W.get('spread', .55) * (i + 1) / (len(C) - 1)); q.color = (*lin(c), 1)
    L(z.outputs[2], r.inputs[0]); col = r.outputs[0]
    if W.get('clouds'):
        d = node(t, 'ShaderNodeVectorMath', operation='DIVIDE'); L(g.outputs['Generated'], d.inputs[0]); h = node(t, 'ShaderNodeCombineXYZ'); a = node(t, 'ShaderNodeMath', operation='ADD'); a.inputs[1].default_value = .12; L(z.outputs[2], a.inputs[0]); [L(a.outputs[0], h.inputs[i]) for i in range(2)]; h.inputs[2].default_value = 1; L(h.outputs[0], d.inputs[1]); n = node(t, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = W.get('cloud_scale', 1.3); n.inputs['Detail'].default_value = 10; n.inputs['Roughness'].default_value = .58; n.inputs['Distortion'].default_value = W.get('swirl', .5); L(d.outputs[0], n.inputs['Vector']); m = node(t, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); m.inputs['From Min'].default_value = .62 - .25 * W['clouds']; m.inputs['From Max'].default_value = .82 - .15 * W['clouds']; L(n.outputs[0], m.inputs['Value']); x = node(t, 'ShaderNodeMix', data_type='RGBA'); L(m.outputs[0], x.inputs[0]); L(col, x.inputs[6]); x.inputs[7].default_value = (*lin(W.get('cloud', '#ffffff')), 1); col = x.outputs[2]
    if W.get('stars'): v = node(t, 'ShaderNodeTexVoronoi'); v.inputs['Scale'].default_value = 170; L(g.outputs['Generated'], v.inputs['Vector']); m = node(t, 'ShaderNodeMapRange'); m.inputs['From Min'].default_value = .10; m.inputs['From Max'].default_value = .02; m.inputs['To Max'].default_value = 1.8 * W['stars']; L(v.outputs['Distance'], m.inputs['Value']); x = node(t, 'ShaderNodeMix', data_type='RGBA', blend_type='ADD'); x.inputs[0].default_value = 1; L(col, x.inputs[6]); L(m.outputs[0], x.inputs[7]); col = x.outputs[2]
    if W.get('sun'): k = node(t, 'ShaderNodeVectorMath', operation='DOT_PRODUCT'); L(g.outputs['Generated'], k.inputs[0]); k.inputs[1].default_value = Vector(W['sun']).normalized(); m = node(t, 'ShaderNodeMath', operation='POWER'); L(k.outputs['Value'], m.inputs[0]); m.inputs[1].default_value = W.get('sun_tight', 220); c = node(t, 'ShaderNodeMath', operation='MAXIMUM'); L(m.outputs[0], c.inputs[0]); c.inputs[1].default_value = 0; x = node(t, 'ShaderNodeMix', data_type='RGBA', blend_type='ADD'); x.clamp_factor = False; q = node(t, 'ShaderNodeMath', operation='MULTIPLY'); L(c.outputs[0], q.inputs[0]); q.inputs[1].default_value = W.get('sun_power', 6); L(q.outputs[0], x.inputs[0]); L(col, x.inputs[6]); x.inputs[7].default_value = (*lin(W.get('sun_colour', '#fff2c0')), 1); col = x.outputs[2]
    L(col, b.inputs[0]); b.inputs[1].default_value = W.get('power', 1.)


def main():
    c = J['camera']; cam = bpy.data.cameras.new('Camera'); co = bpy.data.objects.new('Camera', cam); S.collection.objects.link(co); S.camera = co; cam.sensor_fit = 'HORIZONTAL'; cam.angle = math.radians(c.get('fov', 55)); co.location = c['at']; q = (Vector(c['look']) - Vector(c['at'])).to_track_quat('-Z', 'Y'); co.rotation_mode = 'QUATERNION'; co.rotation_quaternion = q @ Matrix.Rotation(math.radians(c.get('roll', 0)), 4, 'Z').to_quaternion(); cam.clip_end = 2000; cam.clip_start = .02; cam.shift_x, cam.shift_y = c.get('shift', [0, 0])
    if c.get('blur'): cam.dof.use_dof = True; cam.dof.focus_distance = c.get('focus', (Vector(J['figures'][0]['at'] if J.get('figures') else c['look']) - co.location).length); cam.dof.aperture_fstop = c['blur']
    sky(J.get('sky') or {}); marks = []
    for i, F in enumerate(J.get('figures', [])): o = bpy.data.objects.new(f'Figure {i}', figure(F, f'Figure {i}')); S.collection.objects.link(o); k = F.get('scale', 1.); o.matrix_world = Matrix.Translation(F['at']) @ rot(F.get('lean', 0), F.get('tip', 0), F.get('turn', 0)) @ Matrix.Scale(k, 4); marks.append(o)
    for i, G in enumerate(J.get('crowds', [])):
        R = np.random.default_rng(G.get('seed', 1) + i); kinds = G.get('kinds') or [G['figure']]; M = []
        for a, F in enumerate(kinds):
            for v in range(G.get('variants', 3)): e = lambda s: float(R.normal(0, s)); P = dict(F); P['joints'] = {**dict(armR=[-14 + e(14), 5, 0, -18 + e(8)], armL=[e(12), 5, 0, -8], head=[e(9), e(7), 0], legR=[e(6), 1, 0], legL=[e(6), 1, 0]), **F.get('joints', {})}; M.append(figure(P, f'Crowd {i} {a} {v}'))
        x0, y0, z0 = G['at']; nx, ny = G['grid']; dx, dy = G.get('step', [1.1, 1.2]); gx, gy = G.get('group', [0, 0]); hx, hy = G.get('gap', [3, 3]); n = 0
        for b in range(ny):
            for a in range(nx): x = (a - (nx - 1) / 2) * dx + (0 if not gx else (a // gx - (nx // gx - 1) / 2) * hx); y = b * dy + (0 if not gy else (b // gy) * hy); w = G.get('loose', .05); o = bpy.data.objects.new('Crowd', M[int(R.integers(len(M)))]); o.location = (x0 + x + R.normal(0, w), y0 + y + R.normal(0, w), z0 + b * G.get('rise', 0.) + (G.get('bowl', 0) * (x / (nx * dx / 2)) ** 2)); o.rotation_euler = (0, 0, math.radians(G.get('turn', 0) + R.normal(0, G.get('wobble', 4)))); o.scale = (G.get('scale', 1.),) * 3; S.collection.objects.link(o); n += 1
        print('CROWD', n)
    for i, B in enumerate(J.get('blocks', [])):
        C = {}
        for q in (B if isinstance(B, list) else [B]):
            x, y, z = q['at']; w, d, h = q.get('size', [1, 1, 1]); R = np.random.default_rng(abs(int(q.get('seed', 1)))); mix = q['block'] if isinstance(q['block'], list) else [q['block']]
            for a in range(w):
                for b in range(d):
                    for e in range(h):
                        if q.get('hollow') and 0 < a < w - 1 and 0 < b < d - 1 and 0 < e < h - 1: continue
                        if q.get('rough') and R.random() < q['rough'] and (a in (0, w - 1) or b in (0, d - 1) or e in (0, h - 1)): continue
                        C[(x + a, y + b, z + e)] = mix[int(R.integers(len(mix)))]
        o = blocks(f'Blocks {i}', C, (B if isinstance(B, dict) else B[0]).get('glow'))
        if isinstance(B, dict) and B.get('turn'): c0 = Vector((B['at'][0] + B.get('size', [1, 1, 1])[0] / 2, B['at'][1] + B.get('size', [1, 1, 1])[1] / 2, B['at'][2] + B.get('size', [1, 1, 1])[2])); o.matrix_world = Matrix.Translation(c0) @ rot(*B['turn']) @ Matrix.Translation(-c0)
    if J.get('floor'): f = J['floor']; t, tint = faces(f['block'])[0]; k = f.get('size', 400); me = build('Floor', [(np.array([[(-k, -k, 0), (k, -k, 0), (k, k, 0), (-k, k, 0)]], float), np.array([[(0, 2 * k), (2 * k, 2 * k), (2 * k, 0), (0, 0)]], float), 0)], [cloth('Floor', image(t), f.get('rough', .85), tint=f.get('tint', tint))]); o = bpy.data.objects.new('Floor', me); o.location.z = f.get('z', 0); S.collection.objects.link(o)
    if J.get('land'): land(J['land'])
    for i, B in enumerate(J.get('creatures', [])): creature(B, f'Creature {i}')
    models(J.get('models', []))
    if J.get('room'): room(J['room'])
    for i, it in enumerate(J.get('items', [])): q_ = it.get('file') or f"{'block' if it.get('block') else 'item'}/{it['item']}.png"; im = dyed(q_, it['dye']) if it.get('dye') else image(q_); g = it.get('glint'); Q, T = flat(pixels(im), it.get('thick', 1.)); Q = (Q - np.array([8, 0, 8])) / 16 * it.get('size', 1.); o = bpy.data.objects.new(f'Item {i}', build(f'Item {i}', [(Q, T, 0)], [cloth(f'Big item {i}', im, .35, .25, glint=dict(colour=g, scale=2.2 / it.get('size', 1.)) if isinstance(g, str) else g, glow=it.get('glow', 0.), spec=.6)])); o.matrix_world = Matrix.Translation(it['at']) @ rot(*it.get('turn', [0, 0, 0])); S.collection.objects.link(o)
    for B in J.get('backdrops', []):
        for i, (x, y, z, rx, rz, col) in enumerate(B.get('windows', [])):
            n = 128; yy, xx = np.mgrid[0:n, 0:n]; u, v = (xx + .5) / n * 2 - 1, (yy + .5) / n * 2 - 1; r = np.hypot(u, v) * (1.08 + .13 * np.sin(np.arctan2(v, u) * 3 + i * 2) + .07 * np.sin(np.arctan2(v, u) * 5 + i)); R = np.random.default_rng(31 + i); cloud = cv2_like(R, n)
            core = np.clip((1 - r) / B.get('soft', .42), 0, 1); core = core * core * (3 - 2 * core); A = np.zeros((n, n, 4), np.float32); A[..., :3] = np.array(lin(col), np.float32) * (.30 + .70 * np.clip(1 - r * .85, 0, 1) + .35 * (cloud - .5))[..., None] + (np.clip(1 - r * 1.9, 0, 1) ** 2 * .35)[..., None]; A[..., 3] = core
            im = bpy.data.images.new(f'Window {i}', n, n, alpha=True, float_buffer=True); im.colorspace_settings.name = 'Linear Rec.709'; im.pixels.foreach_set(np.clip(A, 0, 4).ravel()); m = bpy.data.materials.new(f'Window {i}'); t = m.node_tree; t.nodes.clear(); q = node(t, 'ShaderNodeTexImage', image=im, interpolation='Cubic', extension='CLIP'); e = node(t, 'ShaderNodeEmission'); e.inputs[1].default_value = B.get('window_power', 1.); t.links.new(q.outputs[0], e.inputs[0]); tr = node(t, 'ShaderNodeBsdfTransparent'); xs = node(t, 'ShaderNodeMixShader'); t.links.new(q.outputs[1], xs.inputs[0]); t.links.new(tr.outputs[0], xs.inputs[1]); t.links.new(e.outputs[0], xs.inputs[2]); t.links.new(xs.outputs[0], node(t, 'ShaderNodeOutputMaterial').inputs[0])
            w_, h_ = rx * 1.2, rz * 1.2; me = build(f'Window {i}', [(np.array([[(-w_, 0, -h_), (w_, 0, -h_), (w_, 0, h_), (-w_, 0, h_)]], float), np.array([[(0, 1), (1, 1), (1, 0), (0, 0)]], float), 0)], [m]); o = bpy.data.objects.new(f'Window {i}', me); o.location = (x, y, z); o.rotation_euler = (math.radians(-28), math.radians(18 - 24 * i), 0); S.collection.objects.link(o)
    for B in J.get('backdrops', []): dict(web=web, eye=disc, hole=disc, eclipse=disc, eye3d=eye3d)[B['kind']](B)
    if J.get('catcher'): k = J['catcher']; me = bpy.data.meshes.new('Catcher'); r = k.get('size', 12); me.from_pydata([(-r, -r, 0), (r, -r, 0), (r, r, 0), (-r, r, 0)], [], [(0, 1, 2, 3)]); o = bpy.data.objects.new('Catcher', me); o.location = k.get('at', [0, 0, 0]); o.is_shadow_catcher = True; S.collection.objects.link(o)
    for i, l in enumerate(J.get('lights', [])): lamp(f'Lamp {i}', l.get('kind', 'AREA').upper(), l['at'], l['power'], l.get('colour', '#ffffff'), l.get('size', 2), l.get('to', [0, 0, 1.2]))
    bl = J.get('backlight')
    if bl:
        fw = Vector(c['look']) - Vector(c['at']); fw.z = 0; fw.normalize(); rt = Vector((fw.y, -fw.x, 0))
        for i, F in enumerate(J.get('figures', [])):
            k = F.get('scale', 1.); p = Vector(F['at'])
            for side, cl in ((-1, bl['colour']), (1, bl.get('second', bl['colour']))): lamp(f'Back {i} {side}', 'AREA', p + (fw * 1.3 + rt * side * 1.5 + Vector((0, 0, 2.3))) * k, bl.get('power', 260) * k * k, cl, 1.2 * k, p + Vector((0, 0, 1.3 * k)))
    r = S.render; r.engine = 'CYCLES'; y = S.cycles; y.samples = J.get('samples', 96); y.use_denoising = True; y.max_bounces = 6; y.transparent_max_bounces = 32; p = bpy.context.preferences.addons['cycles'].preferences
    for kind in ('OPTIX', 'CUDA'):
        try: p.compute_device_type = kind; p.get_devices(); [setattr(d, 'use', d.type == kind) for d in p.devices]; y.device = 'GPU'; break
        except TypeError: pass
    r.resolution_x, r.resolution_y = J['size']; r.film_transparent = bool(J.get('cut_out')); r.image_settings.file_format = 'PNG'; r.image_settings.color_mode = 'RGBA'; r.image_settings.color_depth = '16'; S.view_settings.view_transform = J.get('view', 'Standard'); S.view_settings.exposure = J.get('exposure', 0.); r.filepath = J['out']
    from bpy_extras.object_utils import world_to_camera_view as W; bpy.context.view_layer.update(); info = []
    for o in marks: P = [W(S, co, o.matrix_world @ v.co) for v in list(o.data.vertices)[::7]]; info.append([round(min(p[0] for p in P), 3), round(1 - max(p[1] for p in P), 3), round(max(p[0] for p in P), 3), round(1 - min(p[1] for p in P), 3)])
    bpy.ops.render.render(write_still=True); json.dump(dict(figures=info), open(J['out'] + '.json', 'w')); print('THUMB DONE')
main()
