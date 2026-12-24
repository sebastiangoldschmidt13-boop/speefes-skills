"""Models that move on their own in a montage film. Each one brings its motion, its small effects and its sound cues from the same numbers, so they
cannot drift apart. The plan names them:

  "actors": [{"model": "birds", "count": 11}, {"model": "drone"}, {"model": "balloon"}, {"model": "lanterns", "count": 24}]
  "moves":  [{"parts": ["Tube*", "Glass"], "pivot": "Fork", "axis": [0, 0, 1], "turn": [[28.6, 0], [30, -24], [32, 0]]},
             {"parts": ["Lantern*", "Chain*"], "sway": 6}]

Everybody is back in the place of the first picture at the end: the film is a loop.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import fnmatch, math, re
import bpy, bmesh, numpy as np
from mathutils import Euler, Matrix, Vector
import montage_plan as M
from build_3d import lin, node
tau = 2 * math.pi
MODELS = ('birds', 'drone', 'balloon', 'lanterns')


# ---------------------------------------------------------------- shapes
def paint(name, h, rough=.6, metal=0., emit=0., glow=None):
    m = bpy.data.materials.new(name); b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); b.inputs['Base Color'].default_value = (*lin(h), 1); b.inputs['Roughness'].default_value = rough; b.inputs['Metallic'].default_value = metal
    if emit: b.inputs['Emission Color'].default_value = (*lin(glow or h), 1); b.inputs['Emission Strength'].default_value = emit
    return m


def lathe(prof, n, mat=None, gore=0., pick=None):
    """A turned body. gore: how much the cloth bulges between the seams."""
    b = bmesh.new(); V = []; k = 4 if gore else 1
    for r, z in prof: V.append([b.verts.new((r * (1 + gore * abs(math.sin(math.pi * i / k))) * math.cos(tau * i / (n * k)), r * (1 + gore * abs(math.sin(math.pi * i / k))) * math.sin(tau * i / (n * k)), z)) for i in range(n * k)])
    for j, (p, q) in enumerate(zip(V, V[1:])):
        for i in range(n * k): f = b.faces.new((p[i], p[(i + 1) % (n * k)], q[(i + 1) % (n * k)], q[i])); f.smooth = True; f.material_index = pick(i // k, j) if pick else 0
    bmesh.ops.remove_doubles(b, verts=b.verts[:], dist=1e-6); me = bpy.data.meshes.new('Body'); b.to_mesh(me); b.free(); [me.materials.append(m) for m in (mat if isinstance(mat, (list, tuple)) else [mat])]; return me


def brick(size, mat, at=(0, 0, 0), bevel=.1):
    b = bmesh.new(); bmesh.ops.create_cube(b, size=1, matrix=Matrix.Translation(at) @ Matrix.Diagonal((*size, 1))); bmesh.ops.bevel(b, geom=b.edges[:], offset=min(size) * bevel, segments=2, affect='EDGES'); me = bpy.data.meshes.new('Brick'); b.to_mesh(me); b.free(); me.materials.append(mat); return me


class Crew:
    """What every model needs: the film clock, the camera, the ground, keys, and the lists for effects and sounds."""
    def __init__(s, **k):
        s.__dict__.update(k); s.ev, s.puffs, s.chips, s.glints, s.made = [], [], [], [], []; s.f = s.K.fps; s.n = s.K.n; s.T = s.K.T; s.fr = np.arange(s.n); s.R = np.random.default_rng(s.P.get('seed', 3) + 40)
    def new(s, name, data, up=None, at=(0, 0, 0)): o = bpy.data.objects.new(name, data); s.col.objects.link(o); o.parent = up; o.location = at; data is not None and hasattr(data, 'materials') and s.made.append(o); return o
    def path(s, o, X, E=None, size=None):
        o.rotation_mode = 'XYZ'; [s.k.curve(o, 'location', a, s.fr, X[:, a]) for a in range(3)]
        if E is not None: [s.k.curve(o, 'rotation_euler', a, s.fr, E[:, a]) for a in range(3)]
        if size is not None: [s.k.curve(o, 'scale', a, s.fr, np.maximum(size, 1e-4)) for a in range(3)]
    def show(s, objs, on):
        on = np.asarray(on, bool); j = np.r_[0, np.where(on[1:] != on[:-1])[0] + 1]
        for o in objs: s.k.curve(o, 'hide_render', 0, j, (~on[j]).astype(float), 'CONSTANT')
    def seen(s, X, i, grow=0.): p, z = s.cam.project(np.asarray(X), i); return bool(z > 1e-3 and abs(p[0]) < 1 + grow and abs(p[1]) < 1 + grow)
    def say(s, t, kind, X=None, w=.5, **x):
        """A sound, placed left to right and near to far where the camera hears it."""
        i = int(np.clip(round(t * s.f), 0, s.n - 1)); pan = 0.
        if X is not None: p, z = s.cam.project(np.asarray(X), i); far = np.linalg.norm(np.asarray(X) - s.cam.pos[i]) / s.D; pan = float(np.clip(p[0], -1, 1)) if z > 1e-3 else 0.; w = w / (.6 + .4 * max(.3, far))
        s.ev.append(dict(t=round(float(t), 4), k=kind, w=round(float(np.clip(w, .02, 1)), 3), pan=round(pan, 3), **{a: round(v, 3) if isinstance(v, float) else v for a, v in x.items()}))
    def puff(s, t, X, v=.2, size=.012, m=12):
        for a in np.linspace(0, tau, m, endpoint=False) + s.R.random(): s.puffs.append([t, s.R.uniform(.5, 1.1), X[0], X[1], X[2] + .3 * size * s.D, math.cos(a) * v * s.D, math.sin(a) * v * s.D, .1 * v * s.D, size * s.D * s.R.uniform(.7, 1.3)])


def ease(u): return M.ease(np.asarray(u, float))
def heading(V): return np.unwrap(np.arctan2(V[:, 1], V[:, 0]))


# ---------------------------------------------------------------- birds
def birds(c, a):
    """They fly up where the light wave reaches them, then cross the open sky in front of the camera."""
    D, T, t, R, n = c.D, c.T, c.K.t, c.R, int(a.get('count', 11)); s = a.get('size', .026) * D; grey = [paint(f'Feather {i}', h, .75) for i, h in enumerate(('#5b626d', '#777c85', '#3c4048', '#b9b4aa'))]; beak = paint('Beak', '#c08a4a', .5); i0 = int(a.get('cross', (c.open + .25) / c.K.beat) * c.K.beat * c.f); t0 = i0 / c.f; cs = c.cube
    body = [lathe([(0, -.62), (.05, -.60), (.10, -.42), (.20, -.15), (.235, .08), (.19, .28), (.11, .40), (.125, .50), (.10, .60), (.03, .66), (0, .66)], 12, g) for g in grey]; bill = lathe([(.035, .62), (.02, .72), (0, .76)], 6, beak)
    def wing(side, g):
        b = bmesh.new(); P_ = [(.22, 0), (.26, .42), (.10, .95), (-.06, .98), (-.20, .55), (-.24, 0)]; V = [b.verts.new((x, side * y, .015 * (1 - y))) for x, y in P_]; b.faces.new(V if side > 0 else V[::-1]); me = bpy.data.meshes.new('Wing'); b.to_mesh(me); b.free(); me.materials.append(g); return me
    up = [(wing(1, g), wing(-1, g)) for g in grey]; cr = c.cam; mid_ = cr.pos[i0] - cr.b[i0] * 1.15 * D + cr.u[i0] * .10 * D; side = cr.r[i0] * np.array([1, 1, .15])
    iw = int((t['wave'] + .6) * c.f); front = math.atan2(cr.b[iw][1], cr.b[iw][0])                                   # nobody stands between the camera and the words
    for j in range(n):
        g = (0, 1, 2, 0, 1, 3)[j % 6]; ang = front + math.pi + (1 if j % 2 else -1) * (.25 + 1.9 * (j + R.random()) / n); r0 = c.rad * R.uniform(1.12, 1.75); p0 = np.array([c.mid[0] + r0 * math.cos(ang), c.mid[1] + r0 * math.sin(ang), c.z0]); out = np.array([math.cos(ang), math.sin(ang), 0]); off = t['wave'] + float(np.interp(r0, np.maximum.accumulate(c.wave[int(t['wave'] * c.f):int(t['wave'] * c.f) + 200]), np.arange(200) / c.f)); go_ = off + R.uniform(.10, .30); d = np.maximum(T - go_, 0); X = p0 + out * (.10 * D * d + .16 * D * d ** 2)[:, None]; X[:, 2] += (.30 * D * d ** 1.1) + .32 * s
        row = (j + 1) // 2 * (1 if j % 2 else -1); w = T - t0; Z = mid_ + side * ((w * .52 * D - abs(row) * .055 * D)[:, None]) + cr.u[i0] * (row * .040 * D + .012 * D * np.sin(w * 2.1 + j))[:, None] + cr.b[i0] * (R.normal() * .05 * D)
        fly1 = (T >= off) & (T < go_ + 2.6); fly2 = (np.abs(w) < 2.4) & ~fly1; P_ = np.where(fly2[:, None], Z, X); on = fly1 | fly2; still = T < go_; V = np.gradient(P_, axis=0) * c.f; look = ang + 2.2 + R.random(); H = np.where(still, look, np.arctan2(V[:, 1], V[:, 0])); fast = ~still; late = 0
        peck = np.where(still, np.maximum(0, np.sin(T * tau * 1.5 + j * 1.7)) ** 6 * .9, 0); shy = np.ones(c.n); hz = R.uniform(6.5, 8.); flap = np.where(fast, np.sin(tau * hz * T + j) * np.where(np.abs(w) < 2.4, .62, 1.05) + .15, -.12)
        rise = np.where(fast, np.arctan2(V[:, 2], np.linalg.norm(V[:, :2], axis=1) + 1e-6) * .45, .18 + shy * .2 - peck * (1 - shy)); root = c.new(f'Bird {j}', None); c.path(root, P_, np.stack([np.zeros(c.n), -rise, H], 1), np.full(c.n, s)); Q = Matrix.Rotation(math.pi / 2, 4, 'Y'); o = c.new(f'Bird {j} body', body[g], root); o.rotation_euler = Q.to_euler(); q = c.new(f'Bird {j} bill', bill, root); q.rotation_euler = Q.to_euler(); parts = [o, q]
        for k_, sd in enumerate((1, -1)):
            wg = c.new(f'Bird {j} wing {sd}', up[g][k_], root); fold = np.where(fast, 0, 1.42); c.path(wg, np.tile([.06, sd * .10, .10], (c.n, 1)), np.stack([sd * flap, np.zeros(c.n), sd * fold], 1)); parts.append(wg)
        c.show(parts, on)
    c.say(t['wave'] + .75, 'wings', [c.mid[0], c.mid[1], c.z0], .9, d=1.6, n=n); c.say(t0 - .9, 'wings', mid_, .8, d=1.9, n=max(3, n // 2), pan1=.8); return [('birds cross', t0)]


# ---------------------------------------------------------------- drone
def drone(c, a):
    """A heavy lifter: it comes in, takes the last stone, lets it go above its place and leaves."""
    if c.F.get('last') is None: return []
    D, T, F, i = c.D, c.T, c.F, c.F['last']; s = a.get('size', .118) * D; carbon, alu, rubber = paint('Carbon', '#17191c', .35), paint('Alloy', '#a8adb3', .3, 1.), paint('Cable', '#0c0c0d', .8); red, green = paint('Lamp red', '#ff2a1a', emit=14.), paint('Lamp green', '#2aff5a', emit=14.); t0, t1 = float(F['t0'][i]), float(F['t1'][i]); one = {k: np.asarray(F[k])[i:i + 1] for k in ('t0', 't1', 'src', 'mid', 'at')}; S = np.array([M.place(one, x)[0] for x in np.minimum(T, t1)]); hang = np.array([0, 0, .5 * float(F['diag'][i]) + .42 * s])
    go = one['mid'][0] - c.mid; go = np.array([go[0], go[1], 0]); go = go / np.linalg.norm(go) if np.linalg.norm(go) > 1e-6 else c.cam.r[int(t1 * c.f)] * [1, 1, 0]; loose = t1 - .10; q = np.maximum(t0 - T, 0)[:, None]; w = np.maximum(T - loose, 0)[:, None]; X = S + hang; stop = np.array([M.place(one, loose)[0]]) + hang; X = np.where(T[:, None] > loose, stop, X); X = X + go * (.22 * D * q + .20 * D * q ** 2) + np.array([0, 0, 1]) * (.10 * D * q + .05 * D * q ** 2) + go * (.05 * D * w + .34 * D * w ** 2) + np.array([0, 0, 1]) * (.34 * D * w + .10 * D * w ** 2); X += np.stack([np.sin(T * 5.1), np.sin(T * 4.3 + 1), np.sin(T * 6.2 + 2)], 1) * .0016 * D
    X = M.soft(X, .035 * c.f); V = np.gradient(X, axis=0) * c.f / D; A = M.soft(np.gradient(V, axis=0) * c.f, .06 * c.f); E = np.stack([np.clip(-A[:, 1] * .22, -.5, .5), np.clip(A[:, 0] * .22, -.5, .5), .4 + .25 * np.sin(T * .9)], 1); on = (T > t0 - 1.7) & (T < loose + 1.7); root = c.new('Drone model', None); c.path(root, X, E, np.full(c.n, s)); P_ = [c.new('Hull', lathe([(0, -.10), (.16, -.09), (.22, -.02), (.20, .05), (.10, .10), (0, .11)], 24, carbon), root), c.new('Hook', lathe([(0, -.40), (.012, -.40), (.012, -.08), (0, -.08)], 8, rubber), root)]
    for j in range(6):
        g = tau * (j + .5) / 6; d = Vector((math.cos(g), math.sin(g), 0)); r = c.new(f'Arm {j}', brick((.50, .045, .035), carbon), root, d * .36); r.rotation_euler = (0, 0, g); m = c.new(f'Motor {j}', lathe([(0, 0), (.05, 0), (.05, .07), (.03, .09), (0, .09)], 16, alu), root, d * .60); L_ = c.new(f'Lamp {j}', lathe([(0, -.03), (.016, -.02), (.016, 0), (0, 0)], 10, green if math.cos(g) > 0 else red), root, d * .60); b = c.new(f'Blade {j}', brick((.50, .035, .008), carbon), root, d * .60 + Vector((0, 0, .095))); b.rotation_mode = 'XYZ'; c.k.curve(b, 'rotation_euler', 2, np.array([0, c.n]), np.array([0, c.K.sec * 17.3 * tau * (-1) ** j])); P_ += [r, m, L_, b]
    c.show(P_, on); X0 = X[int(np.clip(t0 * c.f, 0, c.n - 1))]; c.say(max(0, t0 - 1.6), 'rotor', X[int(np.clip((t0 + t1) / 2 * c.f, 0, c.n - 1))], .8, d=float(loose + 1.6 - max(0, t0 - 1.6)), near=float(loose - max(0, t0 - 1.6))); c.say(t0, 'grab', X0, .6); c.say(loose, 'release', stop[0], .7); c.puff(t0 - .1, [S[int(t0 * c.f)][0], S[int(t0 * c.f)][1], c.z0], .26, .012, 14); return [('drone', t1)]


# ---------------------------------------------------------------- balloon
def balloon(c, a):
    """A hot air balloon far behind the thing, where the camera looks into the open sky. Its burner lights up and is heard."""
    D, T, t = c.D, c.T, c.K.t; i = int(a.get('beat', (c.open + .45) / c.K.beat) * c.K.beat * c.f); s = a.get('size', .50) * D; far = a.get('far', 2.5) * D; cam = c.cam; x_, y_ = a.get('place', [-.18, .10]); at = cam.pos[i] - cam.b[i] * far + cam.r[i] * x_ * 2 * cam.tw[i] * far + cam.u[i] * y_ * 2 * cam.th[i] * far; at[2] = max(at[2], c.z0 + .45 * D); e_ = min(c.n - 1, int(t['title_lock'] * c.f) + 40)
    for _ in range(60):                                                            # under the title it stands whole in the picture
        p, z = cam.project(at + [0, 0, 1.08 * s], e_)
        if z < 1e-3 or p[1] < .90 or at[2] < c.z0 + .35 * D: break
        at[2] -= .03 * D
    v = cam.r[i] * np.array([1, 1, 0]) * .020 * D; back = np.maximum(T - t['rewind'], 0)[:, None]
    X = at + v * (T - i / c.f)[:, None] + np.array([0, 0, 1]) * (.010 * D * np.sin(T * .7))[:, None] - v * 14 * back ** 2 + np.array([0, 0, 1]) * .10 * D * back ** 2; X = np.asarray(X); cloth = [paint(f'Balloon {j}', h, .62) for j, h in enumerate(('#b5482f', '#ecdcbb', '#1f5560'))]; wick = paint('Basket', '#7a5230', .85); steel = paint('Burner', '#8a8d90', .35, 1.); rope = paint('Rope', '#2b241c', .9)
    for m in cloth: b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); b.inputs['Subsurface Weight'].default_value = .15; b.inputs['Subsurface Radius'].default_value = (.05 * D, .03 * D, .02 * D)
    prof = [(.055, 0), (.10, .07), (.20, .22), (.31, .40), (.385, .58), (.40, .72), (.36, .86), (.25, .97), (.11, 1.03), (0, 1.045)]; q = np.linspace(0, len(prof) - 1, 40); prof = [(float(np.interp(z, range(len(prof)), [p[0] for p in prof])), float(np.interp(z, range(len(prof)), [p[1] for p in prof]))) for z in q]; prof = [tuple(np.mean(prof[max(0, j - 2):j + 3], 0)) if 1 < j < 38 else p for j, p in enumerate(prof)]
    root = c.new('Balloon', None); sway = np.stack([.025 * np.sin(T * .9), .02 * np.sin(T * .75 + 1), T * .035], 1); c.path(root, X, sway, np.full(c.n, s)); P_ = [c.new('Envelope', lathe(prof, 16, cloth, .035, lambda g, j: 2 if 21 <= j < 25 else g % 2), root), c.new('Basket', brick((.085, .085, .07), wick, (0, 0, -.165), .12), root), c.new('Rim', brick((.092, .092, .010), rope, (0, 0, -.128), .3), root), c.new('Burner', lathe([(0, -.075), (.012, -.075), (.016, -.05), (0, -.05)], 12, steel), root)]
    for x in (-1, 1):
        for y in (-1, 1): p, q_ = Vector((x * .040, y * .040, -.13)), Vector((x * .038, y * .038, .012)); o = c.new('Line', lathe([(.0014, 0), (.0014, (q_ - p).length)], 5, rope), root, p); o.rotation_euler = (q_ - p).to_track_quat('Z', 'Y').to_euler(); P_.append(o)
    burn = [b * c.K.beat for b in a.get('burn', [i / c.f / c.K.beat - .4, i / c.f / c.K.beat + 2.2, t['title_lock'] / c.K.beat + 1.5])]; P1 = np.zeros(c.n)
    for b in burn: d = T - b; P1 = np.maximum(P1, np.clip(d / .05, 0, 1) * np.clip((.85 - d) / .22, 0, 1)); j = int(np.clip(b * c.f, 0, c.n - 1)); c.say(b, 'burner', X[j], .9 if c.seen(X[j], j, .4) else .45, d=.85)
    flame = paint('Flame', '#ffb14a', emit=1., glow='#ff9a3a'); b = next(n for n in flame.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); c.k.curve(flame.node_tree, f'nodes["{b.name}"].inputs[{list(b.inputs).index(b.inputs["Emission Strength"])}].default_value', 0, c.fr, 60. * P1 * (1 + .25 * np.sin(T * 71) * np.sin(T * 43))); fl = c.new('Flame', lathe([(0, 0), (.010, .01), (.014, .035), (.008, .07), (0, .10)], 12, flame), root, (0, 0, -.05)); c.k.curve(fl, 'scale', 2, c.fr, np.maximum(.001, P1 * (1 + .2 * np.sin(T * 57)))); lm = bpy.data.lights.new('Burner light', 'POINT'); lm.color = (1, .55, .2); lm.shadow_soft_size = .02 * s; c.k.curve(lm, 'energy', 0, c.fr, P1 * 9. * s ** 2); c.new('Burner light', lm, root, (0, 0, .10))
    on = np.zeros(c.n, bool); on[max(0, i - 1):] = True                                                       # it is there from the last moment nobody looks, until it is out of the picture
    first = i
    first_ = int((t['wave'] + 1.2 * c.K.beat) * c.f)
    while first > first_ and (c.seen(X[first] + [0, 0, .5 * s], first, .5) or first > i - 5): first -= 1
    on[:] = False; on[first:int((t['cube'] - .3) * c.f)] = True
    if c.seen(X[first] + [0, 0, .5 * s], first, .2): d = np.maximum(T - first / c.f, 0); q = np.clip(d / .22, 0, 1); [c.k.curve(o, 'scale', x, c.fr, np.maximum(1e-3, q * (1 + .5 * np.exp(-d / .16) * np.sin(d * 24)))) for o in P_ for x in range(3)]; c.say(first / c.f, 'pop', X[first], .8)          # blown up in one breath
    c.show(P_ + [fl], on); return [('balloon', i / c.f)]


# ---------------------------------------------------------------- lanterns
def lanterns(c, a):
    """Paper lanterns that rise round the title at dusk and sink again when time runs back."""
    D, T, t, R, n = c.D, c.T, c.K.t, c.R, int(a.get('count', 24)); s = a.get('size', .034) * D; paper = bpy.data.materials.new('Paper'); tr = paper.node_tree; L = tr.links.new; b = next(x for x in tr.nodes if x.type == 'BSDF_PRINCIPLED'); g = node(tr, 'ShaderNodeTexCoord'); z = node(tr, 'ShaderNodeSeparateXYZ'); L(g.outputs['Object'], z.inputs[0]); r = node(tr, 'ShaderNodeValToRGB'); L(z.outputs[2], r.inputs[0]); e = r.color_ramp.elements; e[0].position, e[0].color = .0, (1., .50, .12, 1); e[1].position, e[1].color = 1., (.55, .10, .015, 1); L(r.outputs[0], b.inputs['Emission Color']); b.inputs['Base Color'].default_value = (.8, .45, .2, 1); b.inputs['Roughness'].default_value = .8; b.inputs['Emission Strength'].default_value = a.get('glow', 2.6)
    me = lathe([(.30, 0), (.33, .10), (.40, .45), (.42, .75), (.34, .93), (.14, 1.), (0, 1.01)], 14, paper); fire = lathe([(0, .02), (.05, .04), (.05, .12), (0, .20)], 8, paint('Wick', '#ffd58a', emit=45.)); i = int(t['title_lock'] * c.f) + 30; cb = c.cam.b[i] * [1, 1, 0]; cb = cb / np.linalg.norm(cb); cr = c.cam.r[i] * [1, 1, 0]; cr = cr / np.linalg.norm(cr); begin = t['title'] - .5; down = np.clip((T - t['rewind']) / (.62 * (t['cube'] - t['rewind'])), 0, 1)
    for j in range(n):
        u = (j + .5) / n; x = (R.uniform(.55, 1.5) if j % 5 else R.uniform(.15, .5)) * (1 if j % 2 else -1); y = R.uniform(-1.7, .15); p = np.array([c.mid[0], c.mid[1], 0]) + cr * x * c.rad * 1.15 + cb * y * c.rad; p[2] = c.z0; t0 = begin + u * (t['title_lock'] - begin) * 1.15; d = np.maximum(T - t0, 0) * (1 - ease(down)); h = (.045 * d + .030 * d ** 1.5) * D * R.uniform(.8, 1.2); ph = R.random() * 6.28; X = p + np.stack([.02 * D * np.sin(d * 1.1 + ph) - .02 * D * math.sin(ph), .02 * D * np.sin(d * .9 + 2 * ph) - .02 * D * math.sin(2 * ph), h], 1); q = np.clip((T - t0) / .16, 0, 1); pop = q * (1 + .55 * np.exp(-np.maximum(T - t0, 0) / .12) * np.sin(np.maximum(T - t0, 0) * 28)) * (1 - ease(np.clip((down - .8) / .2, 0, 1)))
        root = c.new(f'Paper lantern {j}', None); c.path(root, X, np.stack([.07 * np.sin(T * 1.3 + ph), .07 * np.sin(T * 1.1 + 2 * ph), ph + .2 * T], 1), s * np.maximum(pop, 1e-3)); P_ = [c.new(f'Paper {j}', me, root), c.new(f'Wick {j}', fire, root)]; c.show(P_, (T >= t0) & (pop > .002)); c.say(t0, 'lantern', p, .5 + .3 * R.random(), n=j)
        if j % 2 == 0: c.puffs.append([t0, .7, *p, *(cr * .03 * D), .012 * D])
    return [('lanterns', begin)]


# ---------------------------------------------------------------- parts of the finished thing
def moves(c, names, jel):
    """names: part name -> stone object. Parts turn round a pivot, or hang and sway after every hit and when the camera passes."""
    done = []
    for q, w in enumerate(c.P.get('moves', [])):
        use = [(nm, o) for nm, o in names.items() if any(fnmatch.fnmatch(nm, p) for p in w['parts'])]
        if not use: done.append((f'move {q + 1} finds no part', -1)); continue
        def free(o, pivot, nm):
            e = c.new(nm, None, jel, Vector(pivot)); e.matrix_parent_inverse = Matrix.Translation((-c.mid[0], -c.mid[1], -c.z0)); o.parent = e; o.matrix_parent_inverse = Matrix.Translation(-Vector(pivot)); return e
        def box(o): V = np.array([v.co[:] for v in o.data.vertices]) + np.array(o.location); return V.min(0), V.max(0)
        if 'sway' in w:
            G = {}; [G.setdefault((re.findall(r'\d+', nm) or ['0'])[0], []).append(o) for nm, o in use]; amp = math.radians(w['sway'])
            for g, O in G.items():
                B = [box(o) for o in O]; lo, hi = np.min([b[0] for b in B], 0), np.max([b[1] for b in B], 0); pv = np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, hi[2]]); hz = .5 * (9.8 / max(.2, (hi[2] - lo[2]) * 5.3 / c.D * 4)) ** .5 / 2; e = c.new(f'Hang {q}-{g}', None, jel, pv); e.matrix_parent_inverse = Matrix.Translation((-c.mid[0], -c.mid[1], -c.z0)); W = np.zeros((c.n, 2)); d_ = np.linalg.norm(c.cam.pos - pv, axis=1) / c.D; k_ = np.where((d_ < .16) & (c.T > c.K.t['wave']))[0]; H = [(c.K.t['last'], 1., c.R.normal(size=2)), (c.K.t['wave'], .7, c.R.normal(size=2)), (c.K.t['title_lock'], .5, c.R.normal(size=2))]
                if len(k_): i = k_[np.argmin(d_[k_])]; v = (c.cam.pos[min(c.n - 1, i + 1)] - c.cam.pos[i - 1])[:2]; H.append((i / c.f, 1.3, 1.2 * v / max(1e-9, np.linalg.norm(v)))); c.say(i / c.f + .1, 'chain', pv, .6)
                for t_, a_, d in H: x = np.maximum(c.T - t_, 0); W += (a_ * amp * np.exp(-x / 1.7) * np.sin(tau * hz * x))[:, None] * np.clip(d, -1.2, 1.2)
                W *= (1 - ease((c.T - c.K.t['rewind'] + .5) / .5))[:, None]; c.path(e, np.tile(pv, (c.n, 1)), np.stack([W[:, 1], -W[:, 0], np.zeros(c.n)], 1))
                for o in O: o.parent = e; o.matrix_parent_inverse = Matrix.Translation(-Vector(pv))
            done.append((f'{len(G)} hang and sway', c.K.t['wave'])); continue
        pv = w['pivot']
        if isinstance(pv, str): B = [box(o) for nm, o in names.items() if fnmatch.fnmatch(nm, pv)]; pv = (np.min([b[0] for b in B], 0) + np.max([b[1] for b in B], 0)) / 2
        pv = np.asarray(pv, float); ax = Vector(w.get('axis', [0, 0, 1])).normalized(); tk = np.array([x[0] for x in w['turn']]) * c.K.beat; vk = np.array([x[1] for x in w['turn']], float); A = np.interp(c.T, tk, vk); m = np.zeros(c.n)
        for i in range(len(tk) - 1):
            u = np.clip((c.T - tk[i]) / (tk[i + 1] - tk[i]), 0, 1); s = (c.T >= tk[i]) & (c.T < tk[i + 1]); A[s] = (vk[i] + (vk[i + 1] - vk[i]) * ease(u))[s]
            if abs(vk[i + 1] - vk[i]) > .5: d = np.maximum(c.T - tk[i + 1], 0); nx = tk[i + 2] if i + 2 < len(tk) else c.K.t['rewind']; A += np.where((c.T >= tk[i + 1]) & (c.T < nx), np.sign(vk[i + 1] - vk[i]) * min(2.4, abs(vk[i + 1] - vk[i]) * .08) * np.exp(-d / .10) * np.sin(d * 36), 0)      # it overshoots and settles
        O = [o for _, o in use]; pts = np.concatenate([np.array([v.co[:] for v in o.data.vertices])[::7] + np.array(o.location) for o in O]) - pv; free_ = 1.
        for turn_ in range(6):                                                                                # never through the camera
            near = min((np.linalg.norm(pts @ np.array(Matrix.Rotation(math.radians(A[i] * free_), 3, ax)).T + pv - c.cam.pos[i], axis=1).min() for i in range(0, c.n, 4) if abs(A[i]) > .2), default=9 * c.D)
            if near > c.P.get('clear', .022) * c.D * 1.3: break
            free_ *= .72
        A *= free_; e = c.new(f'Turn {q}', None, jel, pv); e.matrix_parent_inverse = Matrix.Translation((-c.mid[0], -c.mid[1], -c.z0)); E = np.array([Matrix.Rotation(math.radians(x), 3, ax).to_euler('XYZ')[:] for x in A]); E = np.unwrap(E, axis=0); c.path(e, np.tile(pv, (c.n, 1)), E)
        for o in O: o.parent = e; o.matrix_parent_inverse = Matrix.Translation(-Vector(pv))
        for i in range(len(tk) - 1):
            if abs(vk[i + 1] - vk[i]) > .5: c.say(tk[i], 'gear', pv, .8, d=float(tk[i + 1] - tk[i]), n=int(np.clip(abs(vk[i + 1] - vk[i]) * free_ / 1.6, 5, 34))); c.say(tk[i + 1], 'gear_lock', pv, .8); far = pv + (pts[np.argmax(np.linalg.norm(pts, axis=1))]); [c.glints.append([tk[i + 1], c.R.uniform(.3, .8), *(pv + c.R.normal(size=3) * .02 * c.D), *(c.R.normal(size=3) * .05 * c.D), .0006 * c.D, .4]) for _ in range(14)]
        done.append((f'{len(O)} parts turn, {free_:.2f} of the angle', float(tk[0])))
    return done


def play(c, names, jel):
    """All actors and moves of the plan. The lists in c then hold their effects and sounds."""
    out = moves(c, names, jel)
    for a in c.P.get('actors', []): out += globals()[a['model']](c, a)
    print('ACTORS', '; '.join(f'{n} at {t:.1f} s' for n, t in out) or 'none', '|', len(c.ev), 'sounds'); return out
