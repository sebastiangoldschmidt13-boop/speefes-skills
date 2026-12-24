"""Builds one shot inside Blender and renders its pictures. trailer.py starts it: blender -b --factory-startup -P trailer_scene.py -- job.json OUTDIR

Everything is made in code: three places, block surfaces, plants, crystals, the cast, the light. No picture file is needed. An own 64 by 64 skin is the only one that can be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, math, os, random, sys
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE); sys.dont_write_bytecode = True
import trailer_motion as M
# top, horizon, sky light, sun colour, sun power, sun [turn, height], haze colour, haze density
TIMES = {'day': ('#2f7fe0', '#bfe6f5', .85, '#fff0cf', 5.2, (-52, 46), '#cfe6f5', .006), 'dawn': ('#2450b8', '#ff8a45', .55, '#ffb060', 5.0, (150, 15), '#ff9f66', .010), 'dusk': ('#2a2c6b', '#ff8d6e', .42, '#ff9a5c', 3.6, (-128, 11), '#c98aa0', .013), 'night': ('#050a24', '#12306b', .30, '#8fb2ff', .9, (-40, 42), '#3d63b8', .013)}
ROCK = {'hollow': ('#39436b', '#2e3557', '#475282', '#333a5e'), 'glade': ('#c58a6c', '#b2705f', '#d8a57f', '#a6635c'), 'ridge': ('#8d93b8', '#767ca6', '#a8aecb', '#6a6f99')}
TOP = {'hollow': ('#2f8274', '#27705f', '#3f9a7c'), 'glade': ('#7cc04f', '#6bb14b', '#97d15a'), 'ridge': ('#eef3ff', '#dfe8fb', '#f8fbff')}
CLOTH = {'nori': dict(coat='#e4513f', lining='#f7e3c2', skin='#eeb08d', hair='#2c2442', boots='#2f3a66', trim='#f3b43c', eye='#2f7d6d', ears=True), 'bram': dict(coat='#3a78b5', lining='#dfe9ee', skin='#a86a48', hair='#f0e2c8', boots='#5b3d3a', trim='#ef7f4e', eye='#5a3a22', ears=False), 'suki': dict(coat='#7a55b8', lining='#fbe0ec', skin='#f3c9a8', hair='#d9643f', boots='#2c3350', trim='#7fe0c4', eye='#6a3fa0', ears=True)}
PLACES = tuple(ROCK)
hexc = lambda h: tuple(int(h[i:i+2], 16)/255 for i in (1, 3, 5)); lin = lambda c: tuple(v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4 for v in c); L = lambda h: lin(hexc(h)) if isinstance(h, str) else tuple(h)
def noise(x, y, s=0.):
    """Smooth and repeatable, about -1 to 1."""
    return (np.sin(x*.71+s)+np.sin(y*.83+s*1.7+1.3)+np.sin((x+y)*.47+s*.6)+np.sin((x-y*1.3)*.39+s*2.1))/2.6
DIR = [((1, 0, 0), ((1, 0, 0), (1, 1, 0), (1, 1, 1), (1, 0, 1))), ((-1, 0, 0), ((0, 1, 0), (0, 0, 0), (0, 0, 1), (0, 1, 1))), ((0, 1, 0), ((1, 1, 0), (0, 1, 0), (0, 1, 1), (1, 1, 1))), ((0, -1, 0), ((0, 0, 0), (1, 0, 0), (1, 0, 1), (0, 0, 1))), ((0, 0, 1), ((0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))), ((0, 0, -1), ((0, 1, 0), (1, 1, 0), (1, 0, 0), (0, 0, 0)))]
class Blocks:
    """Collects faces with a colour and a glow, then becomes one mesh."""
    def __init__(s): s.v, s.c = [], []
    def cells(s, C, size=1., off=(0, 0, 0)):
        """{(x, y, z): (r, g, b, glow)}: only faces that can be seen."""
        for p, c in C.items():
            for d, q in DIR:
                if (p[0]+d[0], p[1]+d[1], p[2]+d[2]) not in C: s.v.append([[(p[i]+a[i])*size+off[i] for i in range(3)] for a in q]); s.c.append(c)
        return s
    def box(s, mid, size, c, rot=None, glow=0., taper=1.):
        m, z = np.array(mid, float), np.array(size, float)/2
        for d, q in DIR:
            w = (np.array(q, float)*2-1)*z; w[:, :2] *= np.where(w[:, 2:] > 0, taper, 1)
            if rot is not None: w = w@np.array(rot).T
            s.v.append((w+m).tolist()); s.c.append((*c[:3], c[3] if len(c) > 3 else glow))
        return s
def turn(x=0, y=0, z=0):
    a, b, c = (math.radians(v) for v in (x, y, z)); X = np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]]); Y = np.array([[math.cos(b), 0, math.sin(b)], [0, 1, 0], [-math.sin(b), 0, math.cos(b)]]); Z = np.array([[math.cos(c), -math.sin(c), 0], [math.sin(c), math.cos(c), 0], [0, 0, 1]]); return Z@Y@X
def land(place, seed=1):
    """The ground of a place. Round x = 0, y = 0 the floor is flat at z = 0, so a cast can stand there. Returns cells, height(x, y) and the open air test."""
    R = random.Random(seed); C = {}; rock, top = [L(h) for h in ROCK[place]], [L(h) for h in TOP[place]]; pick = lambda x, y, z: rock[int((noise(x*.6, y*.6, 3)+z*.5) % len(rock))]; H = {}
    if place == 'hollow':
        X, Y = range(-15, 16), range(-12, 27)
        def free(x, y, z):
            e = (x/(8.4+1.1*noise(y*.9, z*.8, 5)))**2+((y-6)/(15.5+1.2*noise(x, z*.7, 2)))**2; roof = 10.6+1.5*noise(x*1.1, y*1.1, 7)-3.2*e**2; return e < 1 and z < roof or (x-1.5)**2+(y-10)**2 < 7.5 and z > 4
        def floor_(x, y):
            r = max(0, abs(x)-4.4)*.55+max(0, y-15)*.4+max(0, -y-6)*.4; pool = (x+2.2)**2/14+(y-10.5)**2/16 < 1+.2*noise(x*2, y*2, 4); return -2 if pool else int(round(r+.35*max(0, noise(x*1.7, y*1.7, 9))*(r > .3)))
        for x in X:
            for y in Y:
                h = H[x, y] = floor_(x, y)
                for z in range(-3, 16):
                    if z < h or not free(x+.5, y+.5, z): C[x, y, z] = (*(top[R.randrange(3)] if z == h-1 and free(x+.5, y+.5, h) and h > -2 and noise(x*.9, y*.9, 12) > -.35 else pick(x, y, z)), 0)
        air = free
    else:
        ridge = place == 'ridge'; X, Y = (range(-34, 35), range(-10, 74))
        def hgt(x, y):
            r = math.hypot(x*1.0, y*.8); flat = 6 if ridge else 7.5; h = 0 if r < flat else (r-flat)*(-.75 if ridge else .10)+1.6*noise(x*.55, y*.5, seed)*min(1, (r-flat)/5)
            if ridge: h = max(h, -16+8*max(0, noise(x*.33, y*.3, 4)-.25)*max(0, (y-14)/12)); return int(round(h))
            c = max(0, abs(x+1.5*noise(y*.5, 0, 2))-11-.05*y); h += min(9, c*1.7)*(.7+.3*noise(y*.6, x*.2, 6)); pond = (x-6.5)**2/16+(y-12)**2/30 < 1; far = max(0, y-46)*.9*max(0, noise(x*.42, 3, 8)+.2); return -2 if pond else int(round(h+far))
        for x in X:
            for y in Y: H[x, y] = hgt(x, y)
        for (x, y), h in H.items():
            lo = min(H.get((x+a, y+b), h) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            for z in range(min(lo, h-1)-1, h): C[x, y, z] = (*(top[int((noise(x*1.3, y*1.3, 5)+1)*1.4) % 3] if z == h-1 and h > -2 else pick(x, y, z)), 0)
        air = lambda x, y, z: True
    return C, (lambda x, y: H.get((int(math.floor(x)), int(math.floor(y))), 0)), air
def crystal(B, at, h, c, R, n=5):
    for i in range(n):
        a = i/n*6.28+R.random(); t = R.uniform(8, 32)*(i > 0); k = h*(1 if i == 0 else R.uniform(.35, .7)); w = k*R.uniform(.17, .24); r = turn(z=math.degrees(a))@turn(y=t); d = r@np.array((0, 0, 1.)); b = np.array(at)+np.array((math.cos(a), math.sin(a), 0))*(.16*h*(i > 0)); g = R.uniform(.75, 1.15); B.box(b+d*k*.36, (w, w, k*.8), [v*g for v in c], r); B.box(b+d*k*.87, (w, w, k*.22), [v*g*1.2 for v in c], r, taper=.18)
def tree(B, at, h, R, cols):
    """Flat stepped crowns on a leaning trunk."""
    x, y, z = at; trunk = L('#6d4658'); lean = R.uniform(-.12, .12); n = max(3, int(h))
    for i in range(n*2): B.box((x+lean*i*.5, y, z+i*.5+.25), (.62-.02*i, .62-.02*i, .5), [v*(.85+.3*R.random()) for v in trunk])
    for j, (rad, dz) in enumerate(((h*.62, 0), (h*.48, .85), (h*.28, 1.7))):
        cx = x+lean*n+R.uniform(-.4, .4)
        for a in np.arange(-rad, rad+.01, .5):
            for b in np.arange(-rad, rad+.01, .5):
                q = math.hypot(a, b)/rad+.18*noise(a*3, b*3, j+x)
                if q < 1 and not (q < .55 and j < 2 and R.random() < .6): c = cols[R.randrange(len(cols))]; B.box((cx+a, y+b, z+n+dz+R.uniform(-.06, .06)-(q > .8)*.28), (.5, .5, .5), [v*(.8+.35*R.random()) for v in c])
# ---------------------------------------------------------------- Blender
def inside(jobfile, out):
    import bpy
    from mathutils import Vector
    J = json.load(open(jobfile, encoding='utf-8')); P, S_ = J['plan'], J['shot']; fps = P.get('fps', 30); T = S_['end']-S_['start']; N = int(round(T*fps)); K = M.solve(S_, fps); seen = K['seen']; bpy.ops.wm.read_factory_settings(use_empty=True); S = bpy.context.scene; Co = S.collection.objects; R = random.Random(S_.get('seed', P.get('seed', 1))); place = S_['place']; TM = list(TIMES[S_.get('time', 'day')]); LK = S_.get('light', {}); FR = np.arange(N+1)+1.; cyc = J.get('engine') == 'cycles'
    def track(o, prop, V, fs=None, kind=1):
        V = np.asarray(V, np.float32); V = V[:, None] if V.ndim == 1 else V; fs = FR if fs is None else np.asarray(fs, np.float32); o.animation_data_create(); a = o.animation_data.action
        if a is None: a = bpy.data.actions.new(o.name); o.animation_data.action = a
        for i in range(V.shape[1]):
            c = a.fcurve_ensure_for_datablock(o, prop, index=i); x = V[:, i]; f = fs
            if np.ptp(x) < 1e-6: x, f = x[:1], fs[:1]
            c.keyframe_points.add(len(f)); c.keyframe_points.foreach_set('co', np.stack([f, x], 1).ravel()); c.keyframe_points.foreach_set('interpolation', np.full(len(f), kind, np.int32)); c.update()
    # ---- surfaces
    mats = {}
    def surface(kind):
        """block: rough, with small squares of light and dark like cut stone. cloth: soft. glow: own light. gem: smooth, light scaled by the object's 'lit'."""
        if kind in mats: return mats[kind]
        m = bpy.data.materials.new(kind); m.use_nodes = True; n, k = m.node_tree.nodes, m.node_tree.links; b = n['Principled BSDF']; at = n.new('ShaderNodeAttribute'); at.attribute_name = 'Col'; col = at.outputs['Color']; b.inputs['Roughness'].default_value = {'gem': .12, 'cloth': .72, 'eye': .18, 'water': .06}.get(kind, .82); b.inputs['Specular IOR Level'].default_value = {'gem': .7, 'eye': .6, 'water': .6}.get(kind, .28)
        if kind in ('block', 'leaf'):                            # eight squares to a block, taken from the place in space, so no picture is needed
            g, ge = n.new('ShaderNodeTexCoord'), n.new('ShaderNodeNewGeometry'); mm = lambda op, *v: (lambda q: ([q.inputs.__getitem__(i).__setattr__('default_value', x) if isinstance(x, tuple) else k.new(x, q.inputs[i]) for i, x in enumerate(v)], q.outputs[0])[1])((lambda q: (setattr(q, 'operation', op), q)[1])(n.new('ShaderNodeVectorMath')))
            p = mm('ADD', g.outputs['Object'], mm('MULTIPLY', ge.outputs['Normal'], (-.02, -.02, -.02))); val = []
            for f, lo, hi in ((8., .80, 1.12), (2., .88, 1.10)):
                w = n.new('ShaderNodeTexWhiteNoise'); w.noise_dimensions = '3D'; k.new(mm('FLOOR', mm('MULTIPLY', p, (f, f, f))), w.inputs['Vector']); r = n.new('ShaderNodeMapRange'); r.inputs['To Min'].default_value, r.inputs['To Max'].default_value = lo, hi; k.new(w.outputs['Value'], r.inputs['Value']); val.append(r.outputs[0])
            t = n.new('ShaderNodeMath'); t.operation = 'MULTIPLY'; k.new(val[0], t.inputs[0]); k.new(val[1], t.inputs[1]); q = n.new('ShaderNodeVectorMath'); q.operation = 'SCALE'; k.new(col, q.inputs[0]); k.new(t.outputs[0], q.inputs['Scale']); col = q.outputs[0]
        if kind in ('leaf', 'cloth'): b.inputs['Subsurface Weight'].default_value = .12; b.inputs['Subsurface Radius'].default_value = (.1, .05, .03)
        k.new(col, b.inputs['Base Color']); k.new(col, b.inputs['Emission Color']); em = n.new('ShaderNodeMath'); em.operation = 'MULTIPLY'; k.new(at.outputs['Alpha'], em.inputs[0]); em.inputs[1].default_value = 1.
        if kind in ('gem', 'glow'): o = n.new('ShaderNodeAttribute'); o.attribute_type = 'OBJECT'; o.attribute_name = 'lit'; k.new(o.outputs['Fac'], em.inputs[1])
        k.new(em.outputs[0], b.inputs['Emission Strength'])
        if kind == 'water': b.inputs['Base Color'].default_value = (*L('#0f4d7a'), 1); [k.remove(l) for l in list(b.inputs['Base Color'].links)]; no = n.new('ShaderNodeTexNoise'); no.noise_dimensions = '4D'; no.inputs['Scale'].default_value = 1.1; bu = n.new('ShaderNodeBump'); bu.inputs['Strength'].default_value = .16; k.new(no.outputs[0], bu.inputs['Height']); k.new(bu.outputs[0], b.inputs['Normal']); w = no.inputs['W']; w.default_value = 0; w.keyframe_insert('default_value', frame=1); w.default_value = T*.5; w.keyframe_insert('default_value', frame=N+1)
        mats[kind] = m; return m
    def mesh(name, B, kind='block', parent=None, at=(0, 0, 0), bevel=0., seg=2, lit=None):
        V = np.array(B.v, np.float32).reshape(-1, 3); me = bpy.data.meshes.new(name); n = len(V)//4; me.vertices.add(len(V)); me.vertices.foreach_set('co', V.ravel()); me.loops.add(len(V)); me.loops.foreach_set('vertex_index', np.arange(len(V), dtype=np.int32)); me.polygons.add(n); me.polygons.foreach_set('loop_start', np.arange(0, len(V), 4, dtype=np.int32)); a = me.color_attributes.new('Col', 'FLOAT_COLOR', 'CORNER'); c = np.repeat(np.array(B.c, np.float32), 4, 0); a.data.foreach_set('color', c.ravel()); me.update(calc_edges=True); me.materials.append(surface(kind)); o = bpy.data.objects.new(name, me); Co.link(o); o.parent = parent; o.location = at
        if bevel:
            w = o.modifiers.new('Weld', 'WELD'); w.merge_threshold = .0005; b = o.modifiers.new('Round', 'BEVEL'); b.width = bevel; b.segments = seg; b.limit_method = 'ANGLE'; b.angle_limit = math.radians(50); b.use_clamp_overlap = True
            if seg > 1: b.harden_normals = False; me.polygons.foreach_set('use_smooth', np.ones(n, bool)); q = o.modifiers.new('Flat', 'WEIGHTED_NORMAL'); q.keep_sharp = False; q.weight = 80
        if lit is not None: o['lit'] = float(lit)
        return o
    def empty(name, parent=None, at=(0, 0, 0)): o = bpy.data.objects.new(name, None); Co.link(o); o.parent = parent; o.location = at; return o
    def lamp(name, typ, col, power, size=.3, parent=None, at=(0, 0, 0), aim=None, **kw):
        l = bpy.data.lights.new(name, typ); l.color = L(col) if isinstance(col, str) else col; l.energy = power; o = bpy.data.objects.new(name, l); Co.link(o); o.parent = parent; o.location = at
        if typ == 'AREA': l.shape = 'DISK'; l.size = size
        else: l.shadow_soft_size = size
        for a, b in kw.items(): setattr(l, a, b)
        if aim is not None: o.rotation_euler = (Vector(aim)-Vector(at)).to_track_quat('-Z', 'Y').to_euler()
        return o
    # ---- the place
    C, ground, air = land(place, P.get('seed', 1)); cam = K['camera']; mesh('Ground', Blocks().cells(C), 'block', bevel=.045, seg=1); gems = []; keep = [np.array(c.get('at', (99, 99, 0)))[:2] for c in S_.get('characters', [])]
    clear = S_.get('clear', 2.2); near_cam = lambda x, y, r=1.4: np.hypot(cam[:, 0]-x, cam[:, 1]-y).min() < r; lane = [seen(c.get('name', c.get('kind')), t)[:2] for c in S_.get('characters', [])+[c for c in S_.get('creatures', []) if c.get('kind') == 'mossback'] for t in np.linspace(0, T, 7)]; free = lambda x, y, r=.7: all(math.hypot(x-a, y-b) > r for a, b in lane) and not near_cam(x, y, clear*.6)
    water = Blocks(); fl = Blocks(); G = Blocks()
    if place == 'hollow':
        water.box((-2.2, 10.5, -.62), (13, 13, .5), L('#0f4d7a'))
        for i in range(26):                                      # vines with warm buds
            x, y = R.uniform(-7, 7), R.uniform(2, 19); z = next((z for z in range(4, 15) if not air(x, y, z)), None)
            if z is None: continue
            n = R.randint(5, 17); sx = R.uniform(-.02, .02)
            for j in range(n):
                g = [v*(.7+.6*R.random()) for v in L('#3c8f6a')]; fl.box((x+sx*j+R.uniform(-.05, .05), y+R.uniform(-.05, .05), z-.13-.26*j), (.2, .2, .27), g, turn(z=R.uniform(0, 90)))
                if R.random() < .5: fl.box((x+sx*j+R.choice((-.2, .2)), y, z-.13-.26*j), (.24, .06, .18), g, turn(z=R.uniform(0, 180)))
                if R.random() < .11: G.box((x+sx*j, y-.12, z-.2-.26*j), (.17, .17, .2), L('#ff9c3a'), glow=7)
        spots = [(-5.2, 1.5), (5.4, 2.6), (-4.7, 5.2), (4.6, 6.2), (6.4, 9.5), (-6.6, 9.), (3.6, 13.6), (-1., 16.6), (5.5, 16), (-5.4, 15.4), (-5.9, -3.2), (5.8, -2.6)]; cc = [L('#38d6ff'), L('#4be8d0'), L('#38d6ff'), L('#8a7bff')]
    elif place == 'glade':
        water.box((6.5, 12, -.62), (12, 14, .5), L('#0f4d7a')); cols = [[L('#f0a13c'), L('#f7bd55'), L('#e0813a')], [L('#2fa38a'), L('#3fbf95'), L('#248877')], [L('#f7bd55'), L('#f0a13c'), L('#ffd98a')]]; put = 0
        for i in range(160):
            x, y = R.uniform(-15, 15), R.uniform(4, 44)
            if put < 20 and abs(x) > 3.4+.02*y and ground(x, y) >= 0 and free(x, y, 3) and not near_cam(x, y, 4): B = Blocks(); tree(B, (x, y, ground(x, y)), R.uniform(3.2, 6), R, cols[R.randrange(3)]); mesh('Tree', B, 'leaf'); put += 1
        for i in range(2600):
            x, y = R.gauss(0, 7), R.uniform(-7, 26); h = ground(x, y)
            if h < 0 or not free(x, y, .55): continue
            c = L(R.choice(('#8fd05a', '#6fb54a', '#b5de6a', '#5aa348')))
            for j in range(R.randint(2, 4)): q = R.uniform(.25, .75); fl.box((x+R.uniform(-.2, .2), y+R.uniform(-.2, .2), h+q/2-.02), (.09, .09, q), [v*(.75+.5*R.random()) for v in c], turn(R.uniform(-12, 12), R.uniform(-12, 12), R.uniform(0, 90)))
            if R.random() < .10:
                q = R.uniform(.5, 1.); f = L(R.choice(('#ff6f91', '#fff1d6', '#8f7bff'))); fl.box((x, y, h+q/2), (.07, .07, q), L('#4f9a4a')); [fl.box((x+a*.12, y+b*.12, h+q), (.13, .13, .1), f) for a, b in ((1, 0), (-1, 0), (0, 1), (0, -1))]; fl.box((x, y, h+q+.03), (.12, .12, .1), L('#ffd45e'))
        spots = [(-7, 6), (7.4, 4.5), (-8.5, 14)]; cc = [L('#4be8d0')]
    else:
        for i in range(140):
            x, y = R.uniform(-7, 7), R.uniform(-5, 7); h = ground(x, y)
            if free(x, y, .8) and h > -5: q = R.uniform(.12, .4); fl.box((x, y, h+q/2-.03), (q*1.3, q*1.3, q), [v*R.uniform(.8, 1.) for v in L('#a8aecb')], turn(z=R.uniform(0, 90)))
        spots = [(-4.6, 3), (4.8, 1.5)]; cc = [L('#38d6ff')]
    if fl.v: mesh('Plants', fl, 'leaf')
    if G.v: mesh('Buds', G, 'glow', lit=1)
    if water.v: mesh('Water', water, 'water')
    if place != 'hollow':                                        # stepped clouds and far needles of rock
        B = Blocks(); up = 24 if place == 'glade' else -9
        for i in range(26 if place == 'glade' else 60):
            x, y, z = R.uniform(-90, 90), R.uniform(45, 150) if place == 'glade' else R.uniform(16, 150), up+R.uniform(-3, 14 if place == 'glade' else 2); s = R.uniform(1.6, 3.4)
            for j in range(R.randint(4, 9)): B.box((x+R.uniform(-3, 3)*s, y+R.uniform(-2, 2)*s, z+R.uniform(-.3, .8)*s), (R.uniform(2, 4)*s, R.uniform(1.5, 3)*s, R.uniform(.8, 1.4)*s), L('#fff3ea') if S_.get('time') != 'night' else L('#4a5c9c'))
        mesh('Clouds', B, 'cloth'); B = Blocks(); c = [L(h) for h in ROCK[place]]
        for i in range(22):
            x, y = R.uniform(-80, 80), R.uniform(70, 140); h = R.uniform(14, 46)*(1 if place == 'glade' else .8); w = h*R.uniform(.2, .34); z = -14 if place == 'ridge' else 0
            while w > 1.2: g = R.choice(c); q = h*R.uniform(.16, .28); B.box((x, y, z+q/2), (w, w, q), g); B.box((x, y, z+q), (w*1.02, w*1.02, .7), L(TOP[place][0])); z += q; w *= R.uniform(.66, .84); x += R.uniform(-.2, .2)*w
        mesh('Needles', B, 'block')
    wk = S_.get('wake'); who = wk.get('by') if wk else None
    for i, (x, y) in enumerate(spots+[tuple(q) for q in S_.get('crystals', [])]):
        if not free(x, y, .9): continue
        B = Blocks(); c = cc[i % len(cc)]; h = R.uniform(1., 2.3) if place != 'glade' else R.uniform(.8, 1.4); crystal(B, (0, 0, 0), h, (*c, 1), R); B.c = [(*q[:3], 1.9) for q in B.c]; o = mesh('Crystal', B, 'gem', at=(x, y, ground(x, y)-.08), bevel=.02, seg=1, lit=1); lv = S_.get('crystal_light', .25); l = lamp('Crystal light', 'POINT', c, 60*h*lv, .5, at=(x, y, ground(x, y)+h*.75), use_shadow=i < 8)
        if wk:                                                   # they wake as the light passes
            v = 0.; Lx = []; g = 0.; on = False
            for f in range(N+1):
                d = np.linalg.norm(np.array(seen(who, f/fps))[:2]-(x, y)); on = on or d < wk.get('reach', 4.5) and f/fps >= wk.get('from', 0); v += ((1 if on else 0)-g)*.10-v*.24; g += v; Lx.append(lv*.3+max(0, g)*wk.get('power', 1.))
            track(o, '["lit"]', Lx); track(l.data, 'energy', np.array(Lx)*70*h)
        else: o['lit'] = lv
    for q in S_.get('props', []):                                # a box or a crystal anywhere: foreground, seat, step
        B = Blocks(); c = L(q.get('color', ROCK[place][1]))
        if q.get('kind') == 'crystal': crystal(B, (0, 0, 0), q.get('size', 1.5), (*L(q.get('color', '#38d6ff')), 1), R); B.c = [(*z[:3], 5.) for z in B.c]; mesh('Prop', B, 'gem', at=q['at'], bevel=.02, seg=1, lit=q.get('glow', .5))
        else: n = q.get('size', (1, 1, 1)); B.cells({(x, y, z): (*[v*R.uniform(.85, 1.1) for v in c], 0) for x in range(int(n[0])) for y in range(int(n[1])) for z in range(int(n[2]))}, 1, (-n[0]/2, -n[1]/2, 0)); o = mesh('Prop', B, 'block', at=q['at'], bevel=.045, seg=1); o.rotation_euler[2] = math.radians(q.get('yaw', 0))
    # ---- cast
    def rounded(name, parts, parent, at=(0, 0, 0), kind='cloth', bevel=.032):
        B = Blocks(); [B.box(m, s, L(c) if isinstance(c, str) else c, turn(*r) if r else None) for m, s, c, r in ((*q, None)[:4] for q in parts)]; return mesh(name, B, kind, parent, at, bevel, 3)
    def eyes(parent, y, z, dx, w, h, iris, skin, wide=1.):
        """Two eyes with white, iris, pupil, a light spot and a lid. Returns what moves."""
        O = []
        for s in (-1, 1):
            e = empty('Eye', parent, (s*dx, y, z)); Bw = Blocks().box((0, 0, 0), (w, .03, h), (.93, .93, .95)); mesh('White', Bw, 'eye', e, bevel=.006, seg=1); i = empty('Look', e); B = Blocks().box((0, -.009, 0), (w*.60, .018, h*.70), L(iris)); B.box((0, -.011, -.005*h), (w*.36, .018, h*.46), L('#15101f')); B.box((-w*.13, -.013, h*.18), (w*.17, .018, w*.17), (1, 1, 1, 1.4)); mesh('Iris', B, 'eye', i); d = mesh('Lid', Blocks().box((0, -.008, -h*.52), (w*1.06, .032, h*1.04), [v*.9 for v in L(skin)]).box((0, -.012, -h*.98), (w*1.08, .040, h*.13), L('#2a1a24')), 'cloth', e, (0, 0, h*.53)); O.append((e, i, d, w, h, s))
        return O
    def drive_eyes(O, gaze, lids):
        for e, i, d, w, h, s in O: g = np.clip(gaze, -1, 1); track(i, 'location', np.stack([g[:, 0]*w*.22, g[:, 0]*0, g[:, 1]*h*.15], 1)); u = np.clip(lids, 0, 1); track(d, 'scale', np.stack([np.where(u > .02, 1, .001), np.where(u > .02, 1, .001), np.maximum(u, .001)], 1)); w_ = 1+np.clip(-lids, 0, .5)*.45; track(e, 'scale', np.stack([1+(w_-1)*.5, w_*0+1, w_], 1))
    deg = lambda a: np.radians(np.asarray(a, float)); spr = []
    for C_ in S_.get('characters', []):
        X = K['characters'][C_['name']]; W = {**CLOTH[C_.get('look_as', C_['name'] if C_['name'] in CLOTH else 'nori')], **C_.get('colors', {})}; sc = C_.get('scale', 1); r = empty(C_['name']); track(r, 'location', X['at']); track(r, 'rotation_euler', deg(X['yaw'])); sq = empty('Squash', r); q = X['squash'][:, 0]; track(sq, 'scale', np.stack([(1+q)**-.5, (1+q)**-.5, 1+q], 1)*sc); hip = empty('Hip', sq); track(hip, 'location', np.stack([q*0, q*0, M.LEG-X['dip'][:, 0]], 1)); coat, trim, lining = W['coat'], W['trim'], W['lining']; skin = W['skin']
        tex = C_.get('skin')
        if tex:                                                  # an own 64 by 64 skin: the main colours of each part dress the figure
            im = bpy.data.images.load(tex); w_, h_ = im.size; px = np.array(im.pixels[:], np.float32).reshape(h_, w_, 4)[::-1]; u_ = w_//64; mid = lambda x0, y0, x1, y1: (lambda a: tuple(float(v) for v in np.median(a[a[:, 3] > .5][:, :3], 0)) if (a[:, 3] > .5).any() else (.5, .5, .5))(px[y0*u_:y1*u_, x0*u_:x1*u_].reshape(-1, 4)); tl = lambda *b: lin(mid(*b)); coat, trim, lining, skin = tl(20, 20, 28, 28), tl(44, 20, 48, 24), tl(20, 28, 28, 32), tl(10, 12, 14, 15); W = {**W, 'hair': tl(8, 0, 16, 8), 'boots': tl(4, 28, 8, 32), 'ears': False}
        body = empty('Body', hip); rounded('Coat', [((0, 0, .27), (.50, .34, .56), coat), ((0, 0, .02), (.56, .40, .12), coat), ((0, -.176, .27), (.07, .03, .46), lining), ((.0, -.19, .42), (.09, .03, .07), trim), ((0, -.19, .24), (.09, .03, .07), trim), ((0, 0, .555), (.44, .40, .13), trim), ((.13, -.21, .45), (.13, .05, .26), trim, (4, -8, 0))], body); track(body, 'rotation_euler', deg(X['body'])); head = empty('Head', body, (0, 0, .60)); track(head, 'rotation_euler', deg(X['head'])); hd = C_.get('hood', W['ears'] or not tex)
        rounded('Face', [((0, 0, .31), (.60, .54, .56), skin)], head, bevel=.05); rounded('Hair', [((0, -.255, .55), (.60, .09, .12), W['hair']), ((-.20, -.275, .48), (.20, .06, .13), W['hair'], (0, 14, 0)), ((.10, -.275, .505), (.26, .06, .09), W['hair'], (0, -9, 0)), ((-.285, -.2, .36), (.05, .16, .34), W['hair']), ((.285, -.2, .36), (.05, .16, .34), W['hair'])]+([] if hd else [((0, .03, .60), (.64, .58, .12), W['hair']), ((0, .27, .36), (.64, .08, .50), W['hair'])]), head, bevel=.02)
        if hd: rounded('Hood', [((0, .05, .645), (.74, .62, .11), coat), ((-.345, .05, .33), (.10, .62, .66), coat), ((.345, .05, .33), (.10, .62, .66), coat), ((0, .325, .33), (.74, .11, .70), coat), ((0, -.262, .655), (.77, .05, .10), lining), ((-.35, -.262, .33), (.10, .05, .66), lining), ((.35, -.262, .33), (.10, .05, .66), lining)], head, bevel=.04)
        for s, k in (('R', -1), ('L', 1)):
            if W['ears']: e = empty('Ear', head, (k*.22, .06, .69)); rounded('Ear', [((0, 0, .15), (.17, .11, .32), coat), ((0, -.056, .14), (.09, .02, .20), lining)], e, bevel=.035); x = X['ear'+s].copy(); track(e, 'rotation_euler', deg(np.stack([x[:, 0], k*12+x[:, 1]*k, x[:, 2]], 1)))
            a = X['arm'+s]; o = empty('Arm', body, (k*.315, 0, .485)); track(o, 'rotation_euler', deg(np.stack([a[:, 0], -k*a[:, 1], k*a[:, 2]], 1))); rounded('Upper', [((0, 0, -.125), (.17, .18, .33), coat)], o); f = empty('Fore', o, (0, 0, -.27)); track(f, 'rotation_euler', deg(X['fore'+s])); rounded('Lower', [((0, 0, -.09), (.185, .195, .25), coat), ((0, 0, -.215), (.20, .21, .05), lining), ((0, -.005, -.29), (.15, .16, .14), skin)], f)
            if s == 'R' and C_.get('hold') == 'lantern': hand = empty('Hand', f, (0, -.03, -.36)); spr.append((C_, X, hand, sc))
            t_ = X['thigh'+s]; o = empty('Thigh', hip, (k*.125, 0, 0)); track(o, 'rotation_euler', deg(np.stack([t_[:, 0], t_[:, 1], k*np.abs(t_[:, 2])], 1))); rounded('Thigh', [((0, 0, -.12), (.20, .21, .30), W['boots'])], o); f = empty('Shin', o, (0, 0, -.27)); track(f, 'rotation_euler', deg(X['shin'+s])); rounded('Boot', [((0, 0, -.10), (.195, .205, .22), W['boots']), ((0, -.04, -.215), (.215, .29, .11), [v*.7 for v in (L(W['boots']) if isinstance(W['boots'], str) else W['boots'])])], f)
        F = X['face']; E = eyes(head, -.272, .315, .138, .165, .185, W['eye'], skin); drive_eyes(E, X['eye'], F[:, 0]); blush = rounded('Blush', [((-.215, -.270, .195), (.10, .012, .05), (.86, .30, .24)), ((.215, -.270, .195), (.10, .012, .05), (.86, .30, .24))], head, bevel=.004)
        for k in (-1, 1): b = empty('Brow', head, (k*.138, -.292, .44)); mesh('Brow', Blocks().box((0, 0, 0), (.17, .04, .038), L(W['hair']) if isinstance(W['hair'], str) else W['hair']), 'cloth', b, bevel=.008, seg=2); track(b, 'location', np.stack([F[:, 1]*0+k*.138, F[:, 1]*0-.292, .435+.045*F[:, 1]], 1)); track(b, 'rotation_euler', np.stack([F[:, 2]*0, k*np.radians(17)*F[:, 2], F[:, 2]*0], 1))
        mo = empty('Mouth', head, (0, -.274, .125)); dk, tg = L('#5a1622'), L('#e0606a'); mb = mesh('Mouth', Blocks().box((0, 0, 0), (1, .03, 1), dk), 'cloth', mo); mt = mesh('Tongue', Blocks().box((0, -.004, 0), (1, .03, 1), tg), 'cloth', mo); w_, op, sm_ = F[:, 3]*.24, F[:, 4]*.15+.026, F[:, 5]; track(mb, 'scale', np.stack([w_, w_*0+1, op], 1)); track(mb, 'location', np.stack([w_*0, w_*0, -op*.35], 1)); tv = np.clip(op-.07, .0005, 1); track(mt, 'scale', np.stack([w_*.6, w_*0+1, tv*.5], 1)); track(mt, 'location', np.stack([w_*0, w_*0, -op*.35-op*.5+tv*.27], 1))
        te = mesh('Teeth', Blocks().box((0, -.005, 0), (1, .03, 1), (.92, .90, .88)), 'cloth', mo); hv = np.clip((op-.05)*4, .0005, 1)*np.clip(sm_*2, .0005, 1); track(te, 'scale', np.stack([w_*.82, w_*0+1, .030*hv], 1)); track(te, 'location', np.stack([w_*0, w_*0, op*.15-.018*hv], 1))
        for k in (-1, 1): c = mesh('Corner', Blocks().box((0, 0, 0), (.036, .03, .036), dk), 'cloth', mo); track(c, 'location', np.stack([k*(w_*.5+.006), w_*0-.001, np.where(sm_ > 0, np.minimum(op*.15, .012)+.018*sm_, -op*.6+.022*sm_)], 1)); track(c, 'scale', np.stack([np.clip((np.abs(sm_)-.35)*3, .001, 1)]*3, 1))
    for C_, X, hand, sc in spr:                                  # the lantern hangs from the hand and swings late
        fl_ = C_.get('flame', [{'t': 0, 'power': 1}]); col = C_.get('flame_color', '#ffa040'); lt = empty('Lantern'); c = lt.constraints.new('COPY_LOCATION'); c.target = hand; lt.scale = [sc]*3; a = X['armR'][:, 0]+X['foreR'][:, 0]; v = np.gradient(a)*fps; q = qv = 0; sw = []
        for f in range(N+1):
            for _ in range(4): qv += (-(2*math.pi*1.7)**2*q-2*.09*2*math.pi*1.7*qv-v[f]*9)/fps/4; q += qv/fps/4
            sw.append(max(-50, min(50, q*.6)))
        track(lt, 'rotation_euler', deg(np.stack([sw, np.array(sw)*.4, np.zeros(N+1)], 1))); cg = rounded('Cage', [((0, 0, -.09), (.20, .20, .045), '#3a2b33'), ((0, 0, -.40), (.22, .22, .05), '#3a2b33'), ((0, 0, -.03), (.05, .05, .09), '#f3b43c')]+[((x*.085, y*.085, -.245), (.03, .03, .28), '#3a2b33') for x in (-1, 1) for y in (-1, 1)], lt, bevel=.01)
        cg.visible_shadow = False; pw = np.array([np.interp(f/fps, [k['t'] for k in fl_], [k['power'] for k in fl_])*(1+.10*math.sin(f*1.9)+.08*math.sin(f*3.1+1)) for f in range(N+1)]); g = mesh('Flame', Blocks().box((0, 0, -.25), (.12, .12, .2), L(col), glow=9), 'glow', lt, bevel=.02, lit=1); g.visible_shadow = False; track(g, '["lit"]', np.maximum(pw, .004)); l = lamp('Flame light', 'POINT', col, 1, .09, lt, (0, 0, -.25)); track(l.data, 'energy', pw*C_.get('flame_power', 55))
    # ---- creatures
    for C_ in S_.get('creatures', []):
        nm = C_.get('name', C_.get('kind', 'glim')); X = K['creatures'][nm]; sc = C_.get('scale', 1); r = empty(nm); track(r, 'location', X['at']); q = X['squash']
        if C_.get('kind', 'glim') == 'glim':
            q = X['squash']; vz = np.where((FR-1)/fps > C_.get('vanish', 1e9), .001, 1.)
            track(r, 'rotation_euler', np.stack([deg(X['tilt']), deg(X['tilt'])*0, deg(X['yaw'])], 1)); track(r, 'scale', np.stack([(1+q)**-.5*vz, (1+q)**-.5*vz, (1+q)*vz], 1)*sc); gc = L(C_.get('color', '#ffb347')); B = Blocks().box((0, 0, 0), (.40, .36, .36), (*gc, .75)); B.box((0, -.03, -.13), (.30, .32, .16), (1, .62, .22, 2.2)); b = mesh('Body', B, 'glow', r, bevel=.06, seg=3, lit=1); b.visible_shadow = False; track(b, '["lit"]', X['light']); leaf = L('#2fa38a'); E = eyes(r, -.185, .04, .095, .10, .135, '#6a3b1a', '#ffcf80'); lk = C_.get('gaze', [0, 0]); drive_eyes(E, np.tile(lk, (N+1, 1)), X['lid'])
            for k in (-1, 1): e = empty('Leaf', r, (k*.11, .02, .17)); rounded('Leaf', [((0, 0, .11), (.12, .05, .22), leaf), ((0, 0, .27), (.17, .05, .16), [v*1.25 for v in leaf]), ((0, 0, .40), (.09, .045, .12), [v*1.5 for v in leaf])], e, bevel=.018); track(e, 'rotation_euler', np.stack([-deg(12+X['ear'][:, 0]), k*deg(24+X['ear'][:, 1]*.6), q*0], 1)); rounded('Foot', [((k*.10, -.03, -.22), (.09, .12, .08), leaf)], r, bevel=.02)
            t_ = empty('Tail', r, (0, .19, -.03)); rounded('Tail', [((0, .11, .03), (.05, .24, .05), leaf)], t_, bevel=.015); g = mesh('Seed', Blocks().box((0, .28, .07), (.13, .13, .13), gc, glow=9), 'glow', t_, bevel=.03, lit=1); track(g, '["lit"]', X['light']); track(t_, 'rotation_euler', np.stack([deg(X['ear'][:, 0]*.7), q*0, deg(X['ear'][:, 1]*2)], 1)); l = lamp('Glim light', 'POINT', C_.get('color', '#ffb347'), 1, .22, r, (0, -.32, .02)); track(l.data, 'energy', X['light']*C_.get('power', 42)*sc)
        else:                                                    # mossback: a hill that is an animal
            track(r, 'rotation_euler', np.stack([q*0, q*0, deg(X['yaw'])], 1)); r.scale = [sc]*3; up = empty('Up', r); rs = X['rise']; track(up, 'location', np.stack([.05*np.sin(X['walk']*2.6), rs*0, -1.0+1.5*rs+.06*np.sin(X['walk']*5.2)], 1)); track(up, 'rotation_euler', np.stack([deg((1-rs)*rs*14), deg(1.5*np.sin(X['walk']*2.6)), rs*0], 1)); rock, moss = [L(h) for h in ('#54598a', '#474c78', '#666ca0')], [L(h) for h in ('#3f9a7c', '#2f8274', '#58b589')]; C3 = {}
            for x in range(-6, 7):
                for y in range(-7, 8):
                    for z in range(0, 7):
                        e = (x/5.6)**2+(y/6.6)**2+(z/5.4)**2+.10*noise(x*1.6, y*1.6+z, 4)
                        if e < 1: C3[x, y, z] = (*(moss[R.randrange(3)] if (x/5.6)**2+(y/6.6)**2+((z+1)/5.4)**2 >= .93 and noise(x*1.1, y*1.1, 3) > -.6 else rock[R.randrange(3)]), 0)
            mesh('Shell', Blocks().cells(C3, .5, (-.25, -.25, .1)), 'block', up, bevel=.05, seg=2); B = Blocks(); B.box((0, 0, .05), (4.7, 5.6, .5), L('#7b6a86')); mesh('Belly', B, 'block', up, bevel=.09, seg=2)
            for i, (x, y, h) in enumerate(((-1.3, .6, 1.5), (1.2, 1.5, 1.8), (1.5, -1.0, 1.), (-.5, 2., 1.2))): B = Blocks(); crystal(B, (0, 0, 0), h, L('#4be8d0'), R); B.c = [(*c[:3], 1.9) for c in B.c]; o = mesh('Shell crystal', B, 'gem', up, (x, y, 2.75-.28*(abs(x)+abs(y)*.6)), bevel=.02, seg=1, lit=1); track(o, '["lit"]', X['light']); l = lamp('Shell light', 'POINT', '#4be8d0', 1, .5, up, (x, y-.4, 4.)); track(l.data, 'energy', X['light']*45*h*sc)
            nk = empty('Neck', up, (0, -2.7, .75)); track(nk, 'rotation_euler', np.stack([deg(X['neck'][:, 0]+(1-rs)*18), q*0, deg(X['neck'][:, 1])], 1)); hide = '#8a7d9c'; B = [((0, -.25, .1), (1.15, 1.2, .95), hide), ((0, -1.15, .32), (1.55, 1.35, 1.12), '#9488a8'), ((0, -1.72, .08), (1.22, .55, .62), '#a79bb8'), ((0, -.95, .92), (1.30, .95, .16), moss[0]), ((.3, -1.05, 1.04), (.55, .5, .14), moss[2])]; rounded('Head', B, nk, bevel=.09); jw = empty('Jaw', nk, (0, -.75, -.22)); rounded('Jaw', [((0, -.62, -.06), (1.15, 1.2, .24), hide)], jw, bevel=.06); track(jw, 'rotation_euler', np.stack([-deg(4+6*np.clip(rs, 0, 1)), q*0, q*0], 1)); rounded('Nose', [((-.28, -2.01, .22), (.13, .04, .10), '#4a3f58'), ((.28, -2.01, .22), (.13, .04, .10), '#4a3f58')], nk, bevel=.01); E = eyes(nk, -1.85, .52, .52, .34, .40, C_.get('eye', '#e8912a'), '#9488a8'); drive_eyes(E, np.tile(C_.get('gaze', [0, .1]), (N+1, 1)), X['lid'])
            for i, (x, y) in enumerate(((-1.65, -1.9), (1.65, -1.9), (-1.65, 1.9), (1.65, 1.9))): ph = X['walk']*1.6+(0 if i in (0, 3) else 1)*math.pi; g = empty('Leg', r, (x, y, 0)); track(g, 'location', np.stack([ph*0+x, y-.35*np.cos(ph)*(np.ptp(X['walk']) > .05), -1.0+rs*1.0+np.maximum(0, np.sin(ph))*.28*(np.ptp(X['walk']) > .05)], 1)); rounded('Leg', [((0, 0, .75), (1.0, 1.05, 1.6), hide), ((0, -.08, .12), (1.16, 1.24, .28), '#6d6180')], g, bevel=.08)
    # ---- air: motes, trails and bursts are small cubes with their own light
    def bits(n, col, glow, size, where, kind='glow'):
        for i in range(n):
            pts = where(i)
            if not pts: continue
            f, p, s = zip(*pts); o = mesh('Bit', Blocks().box((0, 0, 0), (1, 1, 1), L(col), glow=glow), kind, lit=1); o.visible_shadow = False; z = size*R.uniform(.6, 1.4); track(o, 'location', p, np.array(f)+1); track(o, 'scale', np.array(s)[:, None]*np.ones(3)*z, np.array(f)+1); a = R.uniform(0, 6); track(o, 'rotation_euler', [[a+v*.05, a*2+v*.07, a] for v in f], np.array(f)+1)
    for q in S_.get('particles', []):
        k = q.get('kind', 'motes'); n = q.get('count', 60); col = q.get('color', '#ffd9a0')
        if k in ('motes', 'petals'):
            def way(i, q=q):
                j = R.randrange(N+1); a = cam[j]; d = (a[3:6]-a[:3]); d = d/np.linalg.norm(d); rr = R.uniform(1.2, q.get('depth', 9)); p = a[:3]+d*rr+np.array([R.uniform(-1, 1)*rr*.34, R.uniform(-.4, .4), R.uniform(-1, 1)*rr*.55]); w = [R.uniform(0, 6) for _ in range(3)]; v = np.array((R.uniform(-.12, .12), 0, R.uniform(-.02, .16))) if k == 'motes' else np.array((.7, -.2, -.55)); return [(f, p+v*(f/fps-T/2)+.10*np.array([math.sin(f/fps*1.3+w[0]), math.sin(f/fps*.9+w[1]), math.sin(f/fps*1.1+w[2])]), .6+.4*math.sin(f/fps*3+w[0])) for f in range(0, N+5, 4)]
            bits(n, col, q.get('glow', 3.5 if k == 'motes' else .15), q.get('size', .022 if k == 'motes' else .06), way, 'glow')
        elif k == 'trail':
            def way(i, q=q):
                t0 = R.uniform(-.2, T); p = np.array(seen(q['on'], max(0, t0)))+[R.uniform(-.14, .14) for _ in range(3)]; v = np.array([R.uniform(-.35, .35), R.uniform(-.35, .35), R.uniform(-.1, .4)]); le = R.uniform(.5, 1.1); f0 = max(0, int(t0*fps)); m = int(le*fps); return [(f0-1, p, 0.)]+[(f0+j, p+v*(j/fps)+np.array((0, 0, -.5))*(j/fps)**2, (1-j/m)) for j in range(0, m+1, 3)]+[(f0+m+1, p, 0.)]
            bits(n, col, q.get('glow', 12), q.get('size', .04), way)
        elif k == 'burst':
            def way(i, q=q):
                t0 = q['t']; p = np.array(seen(q['on'], t0) if 'on' in q else q['at'], float)+[R.uniform(-1, 1)*w for w in q.get('spread', (.1, .1, .1))]; a = R.uniform(0, 6.28); sp = q.get('speed', 3)*R.uniform(.4, 1); v = np.array((math.cos(a)*sp*.7, math.sin(a)*sp*.7, sp*R.uniform(.5, 1.3))); le = R.uniform(.6, 1.3); f0 = int(t0*fps); m = int(le*fps); fl0 = q.get('floor', 0)+.04; return [(max(0, f0-1), p, 0.)]+[(f0+j, np.array((*(p+v*(j/fps))[:2], max(fl0, p[2]+v[2]*(j/fps)-q.get('fall', 6)/2*(j/fps)**2))), 1-(j/m)**2) for j in range(0, m+1, 2)]+[(f0+m+1, p, 0.)]
            bits(n, col, q.get('glow', 9), q.get('size', .06), way, 'glow')
    # ---- words
    for w in S_.get('words', []):
        import beat_3d as BE
        z = w.get('size', .09); root = empty('Words', None, w['at']); root.rotation_euler = (math.radians(w.get('pitch', 0)), 0, math.radians(w.get('yaw', 0))); lines = w['text'].split('|'); t0 = w.get('t', 0); k_ = 0
        for li, tx in enumerate(lines):
            n = len(tx)*6-1
            for ci, ch in enumerate(tx):
                Q = BE.cells(ch)[0]
                if not Q: continue
                face, edge = L(w.get('color', '#fff0cf')), L(w.get('edge', '#d1552f')); B = Blocks(); have = {(x, y) for x, y in Q}; B.cells({(x, 0, y): (*[v*(.93+.1*((x+y) % 2)) for v in face], w.get('glow', .55)) for x, y in Q}, z, (-2.5*z, -.5*z, 0)); B.cells({(x, y0, y): (*edge, .05) for x, y in Q for y0 in (1, 2)}, z, (-2.5*z, -.5*z, 0)); o = mesh('Letter', B, 'cloth', root, bevel=z*.10, seg=2); home = np.array(((ci*6+2.5-n/2)*z, 0, (len(lines)-1-li)*8.6*z)); t1 = t0+k_*w.get('lag', .045); k_ += 1; u = np.clip((FR-1)/fps-t1, 0, None); s = np.where(u <= 0, .0001, 1-np.exp(-u*15)*np.cos(u*24)); track(o, 'location', home+np.stack([u*0, -1.6*np.exp(-u*13), -.5*np.exp(-u*9)*np.cos(u*20)], 1)); track(o, 'scale', np.stack([s]*3, 1)); track(o, 'rotation_euler', np.stack([-.9*np.exp(-u*9)*np.cos(u*18), u*0, .12*np.exp(-u*5)*np.sin(u*15)], 1))
    # ---- light, haze, camera
    TM[7] = LK.get('haze', TM[7]); wo = bpy.data.worlds.new('Sky'); S.world = wo; wo.use_nodes = True; n, k = wo.node_tree.nodes, wo.node_tree.links; bg = n['Background']; tc, se, mr, mx = (n.new(x) for x in ('ShaderNodeTexCoord', 'ShaderNodeSeparateXYZ', 'ShaderNodeMapRange', 'ShaderNodeMix')); mr.inputs['From Min'].default_value = -.04; mr.inputs['From Max'].default_value = .42; mx.data_type = 'RGBA'; a, b = [i for i in mx.inputs if i.type == 'RGBA']; a.default_value = (*L(TM[1]), 1); b.default_value = (*L(TM[0]), 1); k.new(tc.outputs['Generated'], se.inputs[0]); k.new(se.outputs['Z'], mr.inputs['Value']); k.new(mr.outputs[0], mx.inputs[0]); k.new([o for o in mx.outputs if o.type == 'RGBA'][0], bg.inputs['Color']); bg.inputs['Strength'].default_value = LK.get('sky', TM[2])*(.55 if place == 'hollow' else 1)
    tu, he = LK.get('sun_at', TM[5]); a, e = math.radians(tu), math.radians(he); d = Vector((math.sin(a)*math.cos(e), -math.cos(a)*math.cos(e), math.sin(e)))
    if place == 'hollow': mc = LK.get('beam_color', {'day': '#dff1ff', 'dawn': '#ffd2a0', 'dusk': '#ffab8a', 'night': '#8fb8ff'}[S_.get('time', 'day')]); be = lamp('Beam', 'SPOT', mc, 26000*LK.get('beam', 1), .35, at=(4.5, 13, 24), aim=(-.6, 8.6, 0), spot_size=math.radians(26), spot_blend=.25); lamp('Bounce', 'AREA', '#4d7ae0', 620*LK.get('fill', 1), 9, at=(0, 6, 9), aim=(0, 5, 0), use_shadow=False)
    else: o = lamp('Sun', 'SUN', TM[3], LK.get('sun', TM[4]), .3, at=d*30, aim=(0, 0, 0)); o.data.angle = .02
    tm = S_.get('time', 'day'); soft = {'day': (55, 70), 'dawn': (45, 130), 'dusk': (45, 130), 'night': (26, 150)}[tm]; kc = {'day': '#fff1dc', 'dawn': '#ffd9b8', 'dusk': '#ffc9b0', 'night': '#a9bcff'}[tm]; rc = {'day': '#cfe8ff', 'dawn': '#ffb070', 'dusk': '#ff8f6a', 'night': '#5fa8ff'}[tm]
    for C_ in S_.get('characters', []):                          # a soft key from the camera side and a hard rim from behind follow each figure
        g = empty('Lights'); track(g, 'location', K['characters'][C_['name']]['at']); a = cam[len(cam)//2]; v = a[:2]-K['characters'][C_['name']]['at'][len(cam)//2][:2]; v = v/max(np.linalg.norm(v), .01); sd = np.array((-v[1], v[0]))*LK.get('key_side', 1); sc = C_.get('scale', 1)
        for nm, p, pw, col, sz in (('Key', (*(v*2.2+sd*1.6), 2.5), soft[0]*LK.get('key', 1), LK.get('key_color', kc), 1.3), ('Rim', (*(-v*1.9-sd*1.3), 2.7), soft[1]*LK.get('rim', 1), LK.get('rim_color', rc), .5)):
            if pw > 0: o = lamp(nm, 'AREA', col, pw*sc*sc, sz, g, np.array(p)*sc, (0, 0, 1.15*sc)); o.data.volume_factor = 0
    for q in LK.get('lamps', []):
        p = q['at']; o = lamp('Lamp', q.get('type', 'AREA').upper(), q.get('color', '#ffffff'), q.get('power', 60), q.get('size', 1.5), at=p, aim=seen(q['aim'], q.get('t', T/2)) if isinstance(q.get('aim'), str) else q.get('aim', (0, 0, 1)))
        if q.get('keys'): track(o.data, 'energy', [np.interp(f/fps, [z['t'] for z in q['keys']], [z['power'] for z in q['keys']]) for f in range(N+1)])
        if q.get('air') is not None: o.data.volume_factor = q['air']
    if TM[7] > 0:
        far = {'hollow': (0, 7, 6, 32, 42, 20), 'glade': (0, 60, 18, 190, 160, 44), 'ridge': (0, 60, 4, 190, 160, 44)}[place]; hz = mesh('Haze', Blocks().box(far[:3], far[3:], (1, 1, 1)), 'block'); vm = bpy.data.materials.new('Haze'); vm.use_nodes = True; n, k = vm.node_tree.nodes, vm.node_tree.links; [n.remove(x) for x in list(n) if x.type == 'BSDF_PRINCIPLED']; vs = n.new('ShaderNodeVolumeScatter'); vs.inputs['Color'].default_value = (*L(LK.get('haze_color', TM[6])), 1); vs.inputs['Anisotropy'].default_value = .35; k.new(vs.outputs[0], n['Material Output'].inputs['Volume']); ge, sx, mp = n.new('ShaderNodeNewGeometry'), n.new('ShaderNodeSeparateXYZ'), n.new('ShaderNodeMapRange'); k.new(ge.outputs['Position'], sx.inputs[0]); k.new(sx.outputs['Z'], mp.inputs['Value']); lo, hi, m0, m1 = {'hollow': (0, 11, 1.25, .8), 'glade': (0, 16, 1.5, .25), 'ridge': (-9, 3, 7, .35)}[place]; mp.inputs['From Min'].default_value, mp.inputs['From Max'].default_value, mp.inputs['To Min'].default_value, mp.inputs['To Max'].default_value = lo, hi, TM[7]*m0, TM[7]*m1; k.new(mp.outputs[0], vs.inputs['Density']); hz.data.materials[0] = vm; hz.visible_shadow = False
    cd = bpy.data.cameras.new('Camera'); co = bpy.data.objects.new('Camera', cd); Co.link(co); S.camera = co; cd.sensor_fit = 'VERTICAL'; cd.sensor_height = 24; cd.clip_start = .05; cd.clip_end = 600; cd.dof.use_dof = True; cd.dof.aperture_blades = 0; co.rotation_mode = 'QUATERNION'; Q = []; last = None
    from mathutils import Quaternion
    for c in cam:
        q = Vector(c[3:6]-c[:3]).to_track_quat('-Z', 'Y')@Quaternion((0, 0, 1), math.radians(c[9])); q = -q if last is not None and last.dot(q) < 0 else q; last = q.copy(); Q.append(tuple(q))
    track(co, 'location', cam[:, :3]); track(co, 'rotation_quaternion', Q); track(cd, 'lens', cam[:, 6]); track(cd, 'dof.focus_distance', cam[:, 7]); track(cd, 'dof.aperture_fstop', cam[:, 8]*.34)      # blocks are treated like a model of a third of the size: that is the soft trailer focus
    r = S.render; r.resolution_x, r.resolution_y = J.get('size', (1080, 1920)); r.resolution_percentage = J.get('scale', 100); r.fps = fps; S.frame_start, S.frame_end = 1, N; r.use_motion_blur = True; r.motion_blur_shutter = P.get('shutter', .45); r.image_settings.file_format = 'PNG'; r.image_settings.color_mode = 'RGB'; r.image_settings.compression = 10; S.view_settings.view_transform = 'AgX'; S.view_settings.look = P.get('film_look', 'AgX - Medium High Contrast'); S.view_settings.exposure = LK.get('exposure', 0); r.use_persistent_data = True; r.dither_intensity = 1.; big = r.resolution_y*r.resolution_percentage/100 > 2000
    if cyc:
        r.engine = 'CYCLES'; p = bpy.context.preferences.addons['cycles'].preferences; p.compute_device_type = 'OPTIX'; p.refresh_devices(); [setattr(x, 'use', x.type == 'OPTIX') for x in p.devices]; c = S.cycles; c.device = 'GPU'; c.samples = J.get('samples', 64); c.use_adaptive_sampling = True; c.adaptive_threshold = .03; c.use_denoising = True; c.denoiser = 'OPTIX'; c.max_bounces = 5; c.diffuse_bounces = 3; c.glossy_bounces = 2; c.volume_bounces = 0; c.sample_clamp_indirect = 4; c.caustics_reflective = c.caustics_refractive = False; print('CYCLES', [(x.name, x.type) for x in p.devices if x.use])
    else:
        r.engine = 'BLENDER_EEVEE'; e = S.eevee; e.taa_render_samples = J.get('samples', 48); e.use_raytracing = True; e.ray_tracing_options.resolution_scale = J.get('trace', '2'); e.fast_gi_distance = 0; e.fast_gi_ray_count = 3; e.fast_gi_step_count = 10; e.use_volumetric_shadows = True; e.volumetric_samples = 96; e.volumetric_tile_size = J.get('tile', '8' if big else '4'); e.volumetric_end = 60 if place == 'hollow' else 150; e.volumetric_shadow_samples = 24; e.shadow_pool_size = '2048'; e.shadow_resolution_scale = J.get('shadow', 1.); e.shadow_ray_count = 2; e.volumetric_light_clamp = 0; e.clamp_surface_indirect = 6; e.bokeh_max_size = 240 if big else 120
    g = bpy.data.node_groups.new('Finish', 'CompositorNodeTree'); g.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor'); rl, gl, go = (g.nodes.new(x) for x in ('CompositorNodeRLayers', 'CompositorNodeGlare', 'NodeGroupOutput')); gl.inputs['Type'].default_value = 'Bloom'; gl.inputs['Quality'].default_value = 'High'; gl.inputs['Threshold'].default_value = P.get('bloom_from', .9); gl.inputs['Smoothness'].default_value = .4; gl.inputs['Strength'].default_value = P.get('bloom', .32); gl.inputs['Size'].default_value = .62; gl.inputs['Maximum'].default_value = 12; g.links.new(rl.outputs['Image'], gl.inputs['Image']); g.links.new(gl.outputs['Image'], go.inputs[0]); S.compositing_node_group = g; r.use_compositing = True; r.compositor_device = 'GPU'
    if J.get('save'): bpy.ops.wm.save_as_mainfile(filepath=J['save'])
    import time
    for i in J['frames']: t0 = time.time(); S.frame_set(i+1); r.filepath = os.path.join(out, f'{i:05}.png'); bpy.ops.render.render(write_still=True); print(f'FRAME {i} {time.time()-t0:.2f}', flush=True)
if __name__ == '__main__':
    A = sys.argv[sys.argv.index('--')+1:]; sys.path[:0] = [os.path.join(HERE, '..', '..', 'game-beat-edit', 'tools')]; inside(A[0], A[1])
