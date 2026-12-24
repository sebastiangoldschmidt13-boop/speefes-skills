"""Real 3D for a beat edit, made with Blender in the background (free, no window). beat_edit.py calls it for every shot with "scene" or "title".

  beat_3d.py demo OUT.png [--scene box|twist|tunnel|title] [--text "GAME ON"] [--at 0.5]    one picture to try a look
  beat_3d.py letters "TEXT"                                                          which letters the block font has

box     the running picture turns out to be the side of a block. The camera whips round it by a quarter on every kick and dives into the next picture
twist   the picture is the front of a tower cut into slabs. On every kick the slabs whip round one after the other, every second one the other way,
        and the next picture falls into place while the camera swings round. Bars of light rush past
tunnel  the picture breaks into blocks, the camera flies past playing clips and words, and lands in the next picture
title   block words slam in on the kicks while the camera moves round them. Transparent, lies over a game clip
Exit code 0: done. 2: Blender is missing or stopped.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, math, os, random, re, shutil, subprocess, sys, tempfile, zlib
W, H, LENS, SENS = 9., 16., 24., 24.                                             # the picture is 9 by 16 blocks; at this distance it fills the frame
FAR = H * LENS / SENS; SCENES = ('box', 'twist', 'tunnel')
F = {'A': 'e11111f111111', 'B': '1e11111e11111e', 'C': 'e11101010110e', 'D': '1e11111111111e', 'E': '1f10101e10101f', 'F': '1f10101e101010', 'G': 'e11101711110f', 'H': '1111111f111111', 'I': 'e04040404040e', 'J': '0702020202120c', 'K': '11121418141211', 'L': '1010101010101f', 'M': '111b1515111111', 'N': '11191513111111', 'O': 'e11111111110e', 'P': '1e11111e101010', 'Q': 'e11111115120d', 'R': '1e11111e141211', 'S': '0f10100e01011e', 'T': '1f040404040404', 'U': '1111111111110e', 'V': '11111111110a04', 'W': '1111111515150a', 'X': '11110a040a1111', 'Y': '1111110a040404', 'Z': '1f01020408101f',
     '0': 'e11131519110e', '1': '040c040404040e', '2': 'e11010204081f', '3': '1f02040201110e', '4': '02060a121f0202', '5': '1f101e0101110e', '6': '0608101e11110e', '7': '1f010204080808', '8': 'e11110e11110e', '9': 'e11110f01020c', '!': '04040404040004', '?': 'e110102040004', '.': '00000000000c0c', '-': '0000001f000000', '+': '0004041f040400', "'": '04040800000000', ':': '000c0c000c0c00', '&': '0c12140815120d', '/': '00010204081000', '#': '0a0a1f0a1f0a0a'}
F = {k: [int(v.zfill(14)[i:i + 2], 16) for i in range(0, 14, 2)] for k, v in F.items()}


def missing(t): return sorted({c for c in t.upper() if c not in F and c not in ' |'})


def cells(word):
    """Lit cells of a word, x to the right, y up, and its width in cells."""
    return [(i * 6 + x, 6 - y) for i, c in enumerate(word.upper()) for y, r in enumerate(F.get(c, [0] * 7)) for x in range(5) if r >> (4 - x) & 1], len(word) * 6 - 1


def ease(u): u = min(1, max(0, u)); return u * u * (3 - 2 * u)
def snap(u, k=1.4): u = min(1, max(0, u)) - 1; return 1 + (k + 1) * u ** 3 + k * u ** 2        # fast, a little too far, back


def pulse(t, K, tau, rise=.03): return max([s * min(1, (t - q) / rise) * math.exp(-max(0, t - q - rise) / tau) for q, s in K if t > q] or [0])


def turns(K, T):
    """Kicks that turn the camera: not the first moment and not the last, where the pictures must fit."""
    R = []
    for q, s in K:
        if q > .02 and T - q > .24 and s > .3 and (not R or q - R[-1] > .12): R.append(q)
    return R or [T * .4]


def orbit(t, K, T):
    """Box: angle in quarter turns, distance to the axis, height, roll."""
    A = turns(K, T); a = sum(snap((t - q + .02) / .30, 1.1) for q in A); o = ease(t / .24) * ease((T - t) / .26); d = W / 2 + FAR + o * (13 + 2.5 * math.sin(t * 5)) - 3 * o * pulse(t, K, .1); n = len(A)
    return a, d, o * 7.5 * math.sin(t / T * math.pi * 1.6 + .4), o * (9 * math.sin(t * 6.1) + 10 * sum(((-1) ** i) * math.exp(-max(0, t - q) / .16) * (t > q) for i, q in enumerate(A)))


def slabs(t, K, T, n=8):
    """Twist: the turn of every slab in quarters (the sign is the side it turns to), and how far the slabs stand apart."""
    A = turns(K, T); o = ease(t / .22) * ease((T - t) / .24); R = []
    for i in range(n):
        a = 0
        for j, q in enumerate(A): late = min(.14, max(0, T - q - .26)) * ((n - 1 - i) if j % 2 else i) / (n - 1); a += snap((t - q + .02 - late) / .24, 1.0)
        R.append(a * (-1) ** i)
    return R, o * (.16 + .55 * pulse(t, K, .12)), o


def flight(T, K, fps, way):
    """Tunnel: place of the camera for each picture. A burst after each kick, gentle at the end, exactly from start to landing."""
    n = round(T * fps) + 1; v = [(.25 + ease(i / fps / .15)) * (.55 + 2.0 * pulse(i / fps, K, .16)) * (.04 + ease((T - i / fps) / .34)) for i in range(n)]; c = [0]
    for a, b in zip(v, v[1:]): c.append(c[-1] + (a + b) / 2)
    return [-FAR + way * x / c[-1] for x in c]


# ---------------------------------------------------------------- inside Blender
def inside(job, out):
    import bpy
    from mathutils import Euler, Matrix, Vector
    J = json.load(open(job, encoding='utf-8')); R = random.Random(J.get('seed', 1)); bpy.ops.wm.read_factory_settings(use_empty=True); S = bpy.context.scene; C = S.collection; T, fps, K = J['seconds'], J['fps'], J['kicks']; N = round(T * fps); Q = J['scene']; kind = Q['type']; lin = lambda h: [((v / 255 + .055) / 1.055) ** 2.4 if v > 10 else v / 255 / 12.92 for v in bytes.fromhex(h.lstrip('#'))]
    cols = Q.get('colors') or ['#35e0ff', '#b43cff', '#ff4fd8']; dark = Q.get('dark', '#0a0618')

    def obj(name, me, at=(0, 0, 0)): o = bpy.data.objects.new(name, me); C.objects.link(o); o.location = at; return o

    def mesh(name, V, Fc, M, uv=None, slot=None, tone=None):
        m = bpy.data.meshes.new(name); m.from_pydata(V, [], Fc); [m.materials.append(x) for x in M]
        if slot: m.polygons.foreach_set('material_index', slot)
        if uv: m.uv_layers.new(name='u').data.foreach_set('uv', [c for f in uv for p in f for c in p])
        if tone: a = m.color_attributes.new('tone', 'FLOAT_COLOR', 'CORNER'); a.data.foreach_set('color', [c for t, f in zip(tone, Fc) for _ in f for c in (t, t, t, 1)])
        m.update(); return m

    def node(m, k, **s):
        n = m.node_tree.nodes.new(k)
        for a, b in s.items(): setattr(n, a, b)
        return n

    def material(name): m = bpy.data.materials.new(name); m.use_nodes = True; m.node_tree.nodes.clear(); return m, node(m, 'ShaderNodeOutputMaterial'), m.node_tree.links.new

    def picture(folder, light=1.):                                               # one picture for each frame of the shot, shown exactly as it is
        m, o, link = material('Picture'); e = node(m, 'ShaderNodeEmission'); f = sorted(os.listdir(folder)); im = bpy.data.images.load(os.path.join(folder, f[0])); x = node(m, 'ShaderNodeTexImage', image=im, extension='EXTEND')
        if len(f) > 1: im.source = 'SEQUENCE'; u = x.image_user; u.frame_duration = len(f); u.frame_start = 1; u.frame_offset = -1; u.use_auto_refresh = True
        e.inputs['Strength'].default_value = light; link(x.outputs['Color'], e.inputs['Color']); link(e.outputs[0], o.inputs[0]); return m

    def solid(name, color, glow=0., tone=False, tex=None, fog=0):
        m, o, link = material(name); b = node(m, 'ShaderNodeBsdfPrincipled'); b.inputs['Base Color'].default_value = (*lin(color), 1); b.inputs['Roughness'].default_value = .45; c = None
        if tex: x = node(m, 'ShaderNodeTexImage', image=bpy.data.images.load(tex), interpolation='Closest'); c = x.outputs['Color']
        if tone: a = node(m, 'ShaderNodeVertexColor', layer_name='tone'); y = node(m, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); y.inputs[0].default_value = 1; y.inputs[6].default_value = (*lin(color), 1); link(a.outputs[0], y.inputs[7]); c = y.outputs[2]
        if c: link(c, b.inputs['Base Color'])
        if glow: b.inputs['Emission Strength'].default_value = glow; b.inputs['Emission Color'].default_value = (*lin(color), 1); c and link(c, b.inputs['Emission Color'])
        if fog: d = node(m, 'ShaderNodeCameraData'); r = node(m, 'ShaderNodeMapRange'); r.inputs['From Min'].default_value = fog * .25; r.inputs['From Max'].default_value = fog; e = node(m, 'ShaderNodeEmission'); e.inputs[0].default_value = (*lin(dark), 1); z = node(m, 'ShaderNodeMixShader'); link(d.outputs['View Distance'], r.inputs['Value']); link(r.outputs['Result'], z.inputs[0]); link(b.outputs[0], z.inputs[1]); link(e.outputs[0], z.inputs[2]); link(z.outputs[0], o.inputs[0])
        else: link(b.outputs[0], o.inputs[0])
        return m, b

    def key(o, i, **v): [(setattr(o, k, x), o.keyframe_insert(k, frame=i + 1)) for k, x in v.items()]

    def lamp(kind_, at, power, color, size=4., parent=None): l = bpy.data.lights.new('Lamp', kind_); l.energy = power; l.color = lin(color); (kind_ == 'AREA' and setattr(l, 'size', size)); o = obj('Lamp', l, at); o.parent = parent; return o

    CUBE = [((0, 1, 2, 3), (0, -1, 0)), ((5, 4, 7, 6), (0, 1, 0)), ((4, 0, 3, 7), (-1, 0, 0)), ((1, 5, 6, 2), (1, 0, 0)), ((3, 2, 6, 7), (0, 0, 1)), ((4, 5, 1, 0), (0, 0, -1))]; box8 = lambda x, y, z, a, b, c: [(x, y, z), (x + a, y, z), (x + a, y, z + c), (x, y, z + c), (x, y + b, z), (x + a, y + b, z), (x + a, y + b, z + c), (x, y + b, z + c)]; U4 = [(0, 0), (1, 0), (1, 1), (0, 1)]

    def word(w, color, size, deep=2.):
        """Block letters: bright front in two tones, dark sides, no faces between touching cells."""
        P, wd = cells(w); P_ = set(P); V, Fc, sl, tn = [], [], [], []
        for x, y in P:
            b = len(V); V += [((p[0] - wd / 2) * size, (p[1] - deep / 2) * size, (p[2] - 3.5) * size) for p in box8(x, 0, y, 1, deep, 1)]; s = .72 + .28 * y / 6 + R.uniform(-.05, .05)
            for f, d in CUBE:
                if d[1] == 0 and (x + d[0], y + d[2]) in P_: continue
                Fc.append([b + q for q in f]); sl.append(0 if d[1] < 0 else 1); tn.append(s if d[1] < 0 else 1.)
        return mesh(w, V, Fc, [solid('Front', color, .85, True)[0], solid('Side', Q.get('side') or '#%02x%02x%02x' % tuple(int(v * .30) for v in bytes.fromhex(color.lstrip('#'))), .22)[0]], slot=sl, tone=tn)

    cam = bpy.data.cameras.new('Cam'); cam.sensor_fit = 'VERTICAL'; cam.sensor_height = SENS; cam.lens = LENS; cam.clip_end = 400; co = obj('Cam', cam); co.rotation_mode = 'QUATERNION'; S.camera = co; wo = bpy.data.worlds.new('World'); S.world = wo; wo.use_nodes = True; bg = wo.node_tree.nodes.get('Background') or wo.node_tree.nodes.new('ShaderNodeBackground'); ou = next((n for n in wo.node_tree.nodes if n.type == 'OUTPUT_WORLD'), None) or wo.node_tree.nodes.new('ShaderNodeOutputWorld'); wo.node_tree.links.new(bg.outputs[0], ou.inputs[0]); bg.inputs[0].default_value = (*lin(dark), 1); bg.inputs[1].default_value = 1.
    look = lambda at, to, roll: (Vector(to) - Vector(at)).to_track_quat('-Z', 'Y') @ Euler((0, 0, math.radians(roll))).to_quaternion()
    tex = J.get('textures') or []; stones = [solid(f'Block{i}', '#ffffff', .0, tex=t, fog=J.get('fog', 95))[0] for i, t in enumerate(tex)] or [solid(f'Block{i}', c, .0, fog=J.get('fog', 95))[0] for i, c in enumerate(Q.get('stones') or ['#1b1330', '#2a1c4a', '#15102a'])]; glows = [solid(f'Glow{i}', c, 2.6, fog=J.get('fog', 95)) for i, c in enumerate(cols)]
    cube = lambda m, s=1.: mesh('Block', box8(-s / 2, -s / 2, -s / 2, s, s, s), [list(f) for f, _ in CUBE], [m], uv=[U4] * 6)

    def screen(m, w=W, h=H, back=None): return mesh('Screen', [(-w / 2, 0, -h / 2), (w / 2, 0, -h / 2), (w / 2, 0, h / 2), (-w / 2, 0, h / 2)], [[0, 1, 2, 3]], [m], uv=[U4])

    def rim(w, h, m, t=.35):                                                     # a frame of glowing blocks round a screen
        V, Fc = [], []
        for x, z, a, c in ((-w / 2 - t, -h / 2 - t, w + 2 * t, t), (-w / 2 - t, h / 2, w + 2 * t, t), (-w / 2 - t, -h / 2, t, h), (w / 2, -h / 2, t, h)): b = len(V); V += box8(x, -.1, z, a, .5, c); Fc += [[b + q for q in f] for f, _ in CUBE]
        return mesh('Rim', V, Fc, [m])

    if kind == 'box':
        hub = [Matrix.Rotation(math.pi / 2 * j, 4, 'Z') @ Matrix.Translation((0, -W / 2, 0)) for j in range(4)]
        for j, m in enumerate(hub): o = obj('Side', screen(picture(J['pictures'][j]))); o.matrix_world = m
        for z in (-1, 1): obj('Lid', mesh('Lid', box8(-W / 2, -W / 2, 0, W, W, .5), [list(f) for f, _ in CUBE], [glows[0][0]]), (0, 0, H / 2 if z > 0 else -H / 2 - .5))
        for i in range(340):                                                     # blocks around it give the camera move something to pass
            r, a, z = R.uniform(13, 75), R.uniform(0, 6.283), R.uniform(-34, 34); s = R.choice((1., 1.5, 2.2, 3.2, 5.)); z = math.copysign(max(abs(z), 15 + s), z) if r < 42 else z; o = obj('Float', cube(glows[i % len(glows)][0] if i % 6 == 0 else R.choice(stones), s), (r * math.cos(a), r * math.sin(a), z)); e = (R.uniform(0, 6), R.uniform(0, 6), R.uniform(0, 6)); key(o, 0, rotation_euler=e); key(o, N, rotation_euler=(e[0] + R.uniform(-2, 2), e[1] + R.uniform(-2, 2), e[2]))
        for i in range(8): a = i * math.pi / 4; lamp('AREA', (30 * math.cos(a), 30 * math.sin(a), 14 * (-1) ** i), 22000, cols[i % len(cols)], 9).rotation_euler = Vector((-math.cos(a), -math.sin(a), -.4 * (-1) ** i)).to_track_quat('-Z', 'Y').to_euler()
        for i in range(N + 1): t = i / fps; a, d, z, ro = orbit(t, K, T); a = a * math.pi / 2 - math.pi / 2; p = (d * math.cos(a), d * math.sin(a), z); key(co, i, location=p, rotation_quaternion=look(p, (0, 0, z * .15), ro)); key(cam, i, lens=LENS * (1 - .16 * pulse(t, K, .12) * ease((T - t) / .2)))
    elif kind == 'twist':
        n = Q.get('slabs', 8); h = H / n; mats = [picture(J['pictures'][j]) for j in range(4)] + [solid(f'Lid{i}', c, .9)[0] for i, c in enumerate((cols[0], cols[-1]))]; S_ = []; c_ = (n - 1) / 2
        for k in range(n):                                                       # side j comes to the front after j quarters, for both ways of turning
            V, Fc, uv, sl = [], [], [], []
            for j in range(4): m = Matrix.Rotation(math.pi / 2 * j * (-1) ** k, 4, 'Z'); b = len(V); V += [tuple(m @ Vector(p)) for p in ((-W / 2, -W / 2, -h / 2), (W / 2, -W / 2, -h / 2), (W / 2, -W / 2, h / 2), (-W / 2, -W / 2, h / 2))]; Fc.append([b, b + 1, b + 2, b + 3]); uv.append([(0, k / n), (1, k / n), (1, (k + 1) / n), (0, (k + 1) / n)]); sl.append(j)
            for z, g in ((-h / 2, 4), (h / 2, 5)): b = len(V); V += [(x * W / 2, y * W / 2, z) for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))]; Fc.append([b, b + 1, b + 2, b + 3]); uv.append(U4); sl.append(g)
            S_.append(obj('Slab', mesh('Slab', V, Fc, mats, uv=uv, slot=sl)))
        for i in range(150):                                                     # bars of light that rush past, upright and flat
            r, a = R.uniform(13, 60), R.uniform(0, 6.283); up = i % 3 == 0; l = R.uniform(5, 30); d = R.uniform(.07, .24) * (1 + r / 40); z = R.uniform(-32, 32); z = math.copysign(max(abs(z), 13), z) if r < 34 else z; o = obj('Bar', mesh('Bar', box8(-l / 2, -d / 2, -d / 2, l, d, d) if not up else box8(-d / 2, -d / 2, -l / 2, d, d, l), [list(f) for f, _ in CUBE], [glows[i % len(glows)][0] if i % 4 else stones[i % len(stones)]])); e = a + math.pi / 2; w = R.choice((-1, 1)) * R.uniform(18, 60)
            for f, u in ((0, -T / 2), (N, T / 2)): key(o, f, location=(r * math.cos(a) + (0 if up else math.cos(e) * w * u), r * math.sin(a) + (0 if up else math.sin(e) * w * u), z + (w * u if up else 0)), rotation_euler=(0, 0, e))
            for q in o.animation_data.action.fcurves if hasattr(o.animation_data.action, 'fcurves') else []: [setattr(k_, 'interpolation', 'LINEAR') for k_ in q.keyframe_points]
        for i in range(N + 1):
            t = i / fps; G, gap, o = slabs(t, K, T, n); u = t / T * math.pi
            for k, q in enumerate(S_): key(q, i, location=(0, 0, (k - c_) * (h + gap)), rotation_euler=(0, 0, -math.pi / 2 * G[k]))
            a = o * math.radians(30) * math.sin(u * 2.2 - .5) - math.pi / 2; d = W / 2 + FAR + o * 9.5 - 2.6 * o * pulse(t, K, .1); z = o * 7 * math.sin(u * 1.5 + .3); p = (d * math.cos(a), d * math.sin(a), z); key(co, i, location=p, rotation_quaternion=look(p, (0, 0, z * .12), o * (9 * math.sin(u * 2.7) + 5 * pulse(t, K, .12)))); key(cam, i, lens=LENS * (1 - .12 * pulse(t, K, .12) * ease((T - t) / .2)))
    elif kind == 'tunnel':
        P = J['pictures']; n = len(P) - 2; words = [w for w in (Q.get('text') or '').split('|') if w]; gap = 19.; way = gap * (n + 1) + FAR + 6; end = way; Y = flight(T, K, fps, way); m = picture(P[0])
        for x in range(9):
            for z in range(16):                                                  # the last picture breaks into blocks
                uv = [[((x + a) / 9, (z + b) / 16) for a, b in U4]] + [[((x + .5) / 9, (z + .5) / 16)] * 4] * 5; o = obj('Piece', mesh('Piece', box8(-.5, -.5, -.5, 1, 1, 1), [list(f) for f, _ in CUBE], [m], uv=uv), (x - 4, .5, z - 7.5)); p = Vector(o.location); r = math.hypot(p.x, p.z) + .5; v = Vector((p.x / r * R.uniform(9, 26), R.uniform(4, 24), p.z / r * R.uniform(9, 30))); w = [R.uniform(-9, 9) for _ in 'xyz']; late = .015 * r / 2
                for i in range(0, N + 1, 2): t = max(0, i / fps - late); key(o, i, location=p + v * t + Vector((0, 0, -14 * t * t)), rotation_euler=[q * t for q in w], scale=(max(.001, 1 - ease((t - .3) / .45)),) * 3)
        cam.clip_start = 3.4                                                     # what passes closer than this would fill the picture with one bright colour
        ring = [(x, z) for x in range(-5, 6) for z in range(-7, 8) if max(abs(x) / 5, abs(z) / 7) == 1]; B = {}
        for y in range(3, int(end / 2.2) + 9):
            for x, z in ring:
                if R.random() < .93: g = R.random() < .035; B.setdefault((g, R.randrange(len(glows if g else stones))), []).append((x * 2.2 * (1 + R.uniform(0, .10)), y * 2.2, z * 2.2 * (1 + R.uniform(0, .08))))
        for (g, k), L_ in B.items():
            V, Fc = [], []
            for p in L_: b = len(V); V += box8(p[0] - 1.1, p[1] - 1.1, p[2] - 1.1, 2.2, 2.2, 2.2); Fc += [[b + q for q in f] for f, _ in CUBE]
            obj('Wall', mesh('Wall', V, Fc, [glows[k][0] if g else stones[k]], uv=[U4] * len(Fc)))
        for i in range(n): s = -1 if i % 2 else 1; at = (s * 5.6, gap * (i + 1), R.uniform(-1.5, 1.5)); e = (0, 0, -s * math.radians(38)); o = obj('Screen', screen(picture(P[i + 1], 1.1), 7.9, 14), at); o.rotation_euler = e; o = obj('Rim', rim(7.9, 14, glows[i % len(glows)][0]), at); o.rotation_euler = e
        obj('Next', screen(picture(P[-1])), (0, end, 0)); hits = [q for q, s in K if s > .15 and q < T - .5] or [T * .3]
        for i, w in enumerate(words):
            o = obj('Word', word(w, cols[i % len(cols)] if Q.get('text_color') is None else Q['text_color'], min(.30, 5.2 / cells(w)[1])), (0, 0, 0)); q = hits[min(len(hits) - 1, i + (len(hits) > len(words)))]; f = min(N, int(q * fps)); y = gap * (round((Y[min(N, f + round(.36 * fps))] + 1.5) / gap - .5) + .5); key(o, 0, scale=(.001,) * 3); key(o, max(0, f - 1), scale=(.001,) * 3); key(o, f + 3, scale=(1.25,) * 3); key(o, f + 7, scale=(1,) * 3); s = (-1) ** i; o.location = (.9 * (1 if round(y / gap - .5) % 2 == 0 else -1), y, 1.2 - 2.4 * i)     # beside the screen it hangs behind; o.rotation_euler = (math.radians(-6), math.radians(4 * s), math.radians(9 * s))
        for i in range(0, int(end), 15): lamp('POINT', (R.uniform(-5, 5), i + 8, R.uniform(-9, 9)), 5200, cols[(i // 15) % len(cols)])
        head = lamp('POINT', (0, 2, 3), 900, '#ffffff', parent=co)
        for i in range(N + 1): t = i / fps; o = ease(t / .3) * ease((T - t) / .36); u = t / T * math.pi; p = (o * 2.3 * math.sin(u * 2.4), Y[i], o * 2.6 * math.sin(u * 1.7 + .7)); key(co, i, location=p, rotation_quaternion=look(p, (p[0] * .55 - o * 1.6 * math.sin(u * 2.4 + 1.2), Y[i] + 16, p[2] * .5), o * (26 * math.sin(u * 2.1) + 9 * pulse(t, K, .12)))); key(cam, i, lens=LENS * (1 - o * (.22 + .16 * pulse(t, K, .13))))
    else:
        S.render.film_transparent = True; words = [w for w in Q['text'].split('|') if w]; Z = [min(.40, 7.9 / cells(w)[1]) for w in words]; tall = sum(7 * z for z in Z) + .75 * (len(Z) - 1); top = tall / 2 + (.5 - Q.get('y', .5)) * H; hit = [q for q, s in K if s > .3 and q < T - .1]
        if len(hit) < len(words): hit = [T * .8 * i / len(words) for i in range(len(words))]
        for i, (w, z) in enumerate(zip(words, Z)):
            o = obj('Word', word(w, cols[i % len(cols)] if Q.get('text_color') is None else Q['text_color'], z, 2.4)); at = Vector((0, 0, top - 3.5 * z)); top -= 7 * z + .75; q = hit[i] if i else min(hit[0], .06); s = (-1) ** i
            for f in range(N + 1):
                u = (f / fps - q) / .17; k = snap(u, 1.7) if u > 0 else 0; b = pulse(f / fps, [x for x in K if x[0] > q + .1], .1); out_ = Q.get('out', True) * max(0, 1 - (T - f / fps) / .11) ** 2; key(o, f, location=at + Vector((s * 5 * (1 - k), -12 * (1 - k) - 1.2 * b - 13 * out_, 0)), rotation_euler=(math.radians(-24 * (1 - k) * s), math.radians(16 * (1 - k)), math.radians(48 * (1 - k) * s)), scale=(.0001,) * 3 if u <= 0 else (1,) * 3)
        lamp('AREA', (-7, -11, 9), 1500, '#ffffff', 5).rotation_euler = Vector((7, 11, -9)).to_track_quat('-Z', 'Y').to_euler(); lamp('AREA', (9, -6, -7), 1300, cols[-1], 5).rotation_euler = Vector((-9, 6, 7)).to_track_quat('-Z', 'Y').to_euler(); side = Q.get('side_from', 1)
        for i in range(N + 1): t = i / fps; u = t / T; a = math.radians(side * (-17 + 34 * ease(u))); d = 18.5 - 2.6 * u - .9 * pulse(t, K, .1); p = (d * math.sin(a), -d * math.cos(a), -3.2 + 5 * u); key(co, i, location=p, rotation_quaternion=look(p, (0, 0, 0), side * (4 - 8 * u) + 2.5 * pulse(t, K, .09)))
    if kind != 'title':
        for i in range(N + 1):
            for q, (m, b) in enumerate(glows): b.inputs['Emission Strength'].default_value = 1.6 + 5 * pulse(i / fps, K, .13); b.inputs['Emission Strength'].keyframe_insert('default_value', frame=i + 1)
    r = S.render; r.engine = 'BLENDER_EEVEE'; S.eevee.taa_render_samples = J.get('samples', 16); S.eevee.use_raytracing = False; S.eevee.shadow_pool_size = J.get('shadow_pool', '2048'); r.use_motion_blur = J.get('blur', True); r.motion_blur_shutter = .5; r.resolution_x, r.resolution_y = J['size']; r.resolution_percentage = J.get('scale', 100); r.fps = fps; S.frame_start, S.frame_end = 1, N; S.view_settings.view_transform = 'Standard'; r.image_settings.file_format = 'PNG'; r.image_settings.color_mode = 'RGBA' if kind == 'title' else 'RGB'; r.image_settings.compression = 10; J.get('save') and bpy.ops.wm.save_as_mainfile(filepath=J['save'])
    for i in J['frames']: S.frame_set(i + 1); r.filepath = os.path.join(out, f'{i:05}.png'); bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------- outside
def blender(p=None):
    for q in [p, os.environ.get('BLENDER'), shutil.which('blender')] + sorted(glob.glob('C:/Program Files/Blender Foundation/*/blender.exe'), reverse=True) + ['/Applications/Blender.app/Contents/MacOS/Blender']:
        if q and os.path.exists(q): return q
    raise FileNotFoundError('Blender. It is free: blender.org, or set BLENDER to its path')


def found():
    try: return blender()
    except FileNotFoundError: return None


def textures(names, folder):
    """Block pictures of the installed Minecraft, copied to the work folder for this render only."""
    t = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'block-world-song-film', 'tools'); sys.path.insert(0, t); R = []
    try: import mc_data; G = mc_data.Game()
    except Exception: return []
    for n in names:
        b = G.read(f'assets/minecraft/textures/block/{n}.png')
        if b: f = os.path.join(folder, n + '.png'); open(f, 'wb').write(b); R.append(f)
    return R


def whole(p):
    """Is this PNG there and complete? Every part carries its own checksum. One damaged picture once stopped a 4K film half way."""
    try: b = open(p, 'rb').read()
    except OSError: return False
    i = 8
    while b[:8] == b'\x89PNG\r\n\x1a\n' and i + 12 <= len(b):
        n = int.from_bytes(b[i:i + 4], 'big'); e = i + 8 + n
        if e + 4 > len(b) or zlib.crc32(b[i + 4:e]) != int.from_bytes(b[e:e + 4], 'big'): return False
        if b[i + 4:i + 8] == b'IEND': return True
        i = e + 4
    return False


def render(job, out, exe=None):
    os.makedirs(out, exist_ok=True); j = os.path.join(out, 'job.json'); miss = job['frames']; full = 0
    for go in range(3):                                                          # with several Blenders on one graphics card one of them can stop, or a picture is damaged: once more, only these pictures
        json.dump({**job, 'frames': miss}, open(j, 'w', encoding='utf-8')); r = subprocess.run([blender(exe), '-b', '--factory-startup', '--python-exit-code', '3', '--python', os.path.abspath(__file__), '--', '@inside', j, out], capture_output=True, text=True, errors='replace'); miss = [i for i in job['frames'] if not whole(os.path.join(out, f'{i:05}.png'))]
        full += len(re.findall('Shadow buffer full', r.stdout + r.stderr))
        if not miss: break
    if r.returncode or miss: raise ValueError(f'Blender stopped, {len(miss)} pictures missing: ' + (r.stdout + r.stderr)[-700:])
    k = (job.get('scene') or {}).get('type') or 'words'; print(f'WARN | 3D {k} | shadow memory full in {full} messages: shadows can be missing or flicker' if full else f'3D     {k}, {len(job["frames"])} pictures, shadow memory enough', flush=True)
    return out


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('c', choices=['demo', 'letters']); p.add_argument('x'); p.add_argument('--scene', choices=['box', 'twist', 'tunnel', 'title'], default='title'); p.add_argument('--text', default='GAME|ON'); p.add_argument('--at', type=float, default=.5); p.add_argument('--blocks', default='obsidian,crying_obsidian,amethyst_block'); p.add_argument('--blender'); a = p.parse_args(argv)
    if a.c == 'letters': m = missing(a.x); print('missing: ' + ' '.join(m) if m else 'all letters are there'); return int(bool(m))
    with tempfile.TemporaryDirectory() as t:
        P = []
        if a.scene != 'title':
            import cv2, numpy as np
            for i in range(4): d = os.path.join(t, f'p{i}'); os.makedirs(d); y, x = np.mgrid[0:480, 0:270]; im = np.uint8(np.dstack([80 + 40 * i + (x // 30 + y // 30) % 2 * 60, 200 - 45 * i + y * 0, 60 + y * .3])); cv2.putText(im, str(i), (95, 270), 0, 4, (255, 255, 255), 8); cv2.imwrite(os.path.join(d, '0.jpg'), im); P.append(d)
        try: render(dict(seconds=1.41, fps=60, size=[540, 960], kicks=[[0, 1], [.353, 1], [.706, .8]], frames=[round(a.at * 60)], scene=dict(type=a.scene, text=a.text), pictures=P, textures=textures(a.blocks.split(','), t)), os.path.join(t, 'o'), a.blender); shutil.copy(os.path.join(t, 'o', f'{round(a.at * 60):05}.png'), a.x); print('wrote', a.x); return 0
        except (OSError, ValueError) as e: print('stopped:', e, file=sys.stderr); return 2


if __name__ == '__main__':
    if '@inside' in sys.argv: i = sys.argv.index('@inside'); inside(sys.argv[i + 1], sys.argv[i + 2])
    else: sys.exit(main())
