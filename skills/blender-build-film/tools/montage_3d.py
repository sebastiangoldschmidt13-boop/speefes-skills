"""The Blender side of a montage film, in the background, no window. montage.py starts it with a job file:

stage   parts.blend (from build_3d.py scan) becomes montage.blend: every part cut into stones, a cube that unfolds, tiles, sky, light, fog,
        3D letters, the drone camera, all moved by three clocks. Writes events.json for the sound
render  pictures (NNNNN.jpg) of the frames in the job
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, math, os, sys
sys.dont_write_bytecode = True; HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import bpy, numpy as np
from mathutils import Matrix, Vector
import montage_plan as M, montage_real as RE, montage_actors as AC, montage_physics as PH
from build_3d import lin, node, math_, facts, Keys
ANY = {'FLOAT': ('value', 1, np.float32), 'FLOAT_VECTOR': ('vector', 3, np.float32), 'FLOAT2': ('vector', 2, np.float32), 'FLOAT_COLOR': ('color', 4, np.float32), 'BYTE_COLOR': ('color', 4, np.float32)}


# ---------------------------------------------------------------- stones
def get(c, k, n, t=np.float32): a = np.empty(len(c) * n, t); c.foreach_get(k, a); return a.reshape(-1, n) if n > 1 else a


def soup(me):
    """A mesh as loose triangles: places, normals, everything the materials read, and for each corner the distance to the opposite edge."""
    me.calc_loop_triangles(); T = me.loop_triangles; L = get(T, 'loops', 3, np.int32); V = get(T, 'vertices', 3, np.int32); F = get(T, 'polygon_index', 1, np.int32); co = get(me.vertices, 'co', 3)[V]; no = get(me.corner_normals, 'vector', 3)[L]; mi = get(me.polygons, 'material_index', 1, np.int32)[F]; X = {}
    for a in me.attributes:
        if a.data_type not in ANY or a.name.startswith('.') or a.name in ('position', 'custom_normal') or not len(a.data): continue
        k, n, t = ANY[a.data_type]; v = get(a.data, k, n, t).reshape(-1, n); X[a.name, a.data_type] = v[{'POINT': V, 'CORNER': L}.get(a.domain, np.repeat(F[:, None], 3, 1))] if a.domain != 'EDGE' else None
    X = {k: v for k, v in X.items() if v is not None}; ls = get(me.polygons, 'loop_start', 1, np.int32)[F]; lt = get(me.polygons, 'loop_total', 1, np.int32)[F]; real = np.zeros((len(L), 3), bool); le = get(me.loops, 'edge_index', 1, np.int32); pn = get(me.polygons, 'normal', 3); pt = get(me.polygons, 'loop_total', 1, np.int32); lf = np.repeat(np.arange(len(pt)), pt); o_ = np.argsort(le, kind='stable'); se = le[o_]; two = np.bincount(le, minlength=len(me.edges)) == 2; first = np.searchsorted(se, np.arange(len(me.edges))); first = np.minimum(first, len(se) - 1); nx = np.minimum(first + 1, len(se) - 1); dot = np.einsum('ij,ij->i', pn[lf[o_[first]]], pn[lf[o_[nx]]]); sharp = ~two | (dot < math.cos(math.radians(24)))
    for i in range(3):                                                           # the edge opposite to corner i is drawn when it is a border or a real bend, never the net of a smooth skin
        a, b = L[:, (i + 1) % 3] - ls, L[:, (i + 2) % 3] - ls; d = (b - a) % lt; real[:, i] = ((d == 1) & sharp[le[ls + a]]) | ((d == lt - 1) & sharp[le[ls + b]])
    return co, no, mi, X, real


def cut(co, no, mi, X, real, lo, cell, grid):
    """Triangles cut along a grid of planes, so that big walls become blocks with straight joints."""
    for a in range(3):
        for k in range(1, grid[a]):
            c = lo[a] + k * cell[a]; d = co[:, :, a] - c; d[np.abs(d) < 1e-6 * (cell[a] + 1e-9)] = 0; hit = (d.min(1) < 0) & (d.max(1) > 0)
            if not hit.any(): continue
            keep = ~hit; I = np.where(hit)[0]; s = np.sign(d[I]); lone = np.where((s == 0).any(1), np.argmax(s == 0, 1), np.argmax(s == -np.sign(s.sum(1))[:, None], 1)); r = np.arange(len(I)); A, B, C = lone, (lone + 1) % 3, (lone + 2) % 3; z = (s == 0).any(1); dA, dB, dC = d[I, A], d[I, B], d[I, C]
            tb = np.where(z, 0, dA / np.where(dA - dB == 0, 1, dA - dB)); tc = np.where(z, 0, dA / np.where(dA - dC == 0, 1, dA - dC)); m = np.where(z, dB / np.where(dB - dC == 0, 1, dB - dC), 0)
            def parts(v): a_, b_, c_ = v[I, A], v[I, B], v[I, C]; e = (slice(None),) + (None,) * (a_.ndim - 1); ab = a_ + (b_ - a_) * tb[e]; ac = a_ + (c_ - a_) * tc[e]; bc = b_ + (c_ - b_) * m[e]; o = np.concatenate([np.stack([a_, ab, ac], 1)[~z], np.stack([ab, b_, c_], 1)[~z], np.stack([ab, c_, ac], 1)[~z], np.stack([a_, b_, bc], 1)[z], np.stack([a_, bc, c_], 1)[z]]); return np.concatenate([v[keep], o]).astype(v.dtype)
            ra, rb, rc = real[I, A], real[I, B], real[I, C]; Y = np.ones(len(I), bool); N = ~Y; R2 = np.concatenate([np.stack([Y, rb, rc], 1)[~z], np.stack([ra, N, rc], 1)[~z], np.stack([rb, Y, N], 1)[~z], np.stack([ra, Y, rc], 1)[z], np.stack([ra, rb, Y], 1)[z]]); q = np.concatenate([I[~z], I[~z], I[~z], I[z], I[z]]); co, no = parts(co), parts(no); X = {k_: parts(v) for k_, v in X.items()}; mi = np.concatenate([mi[keep], mi[q]]); real = np.concatenate([real[keep], R2])
    return co, no, mi, X, real


def plan_cells(parts, target):
    """Edge length of a stone so that the whole model gives about as many as wanted."""
    S = np.array([p['size'] for p in parts]); n = lambda c: np.maximum(1, np.round(S / c)); shell = lambda c: (lambda g: np.minimum(g.prod(1), 2 * (g[:, 0] * g[:, 1] + g[:, 1] * g[:, 2] + g[:, 0] * g[:, 2])))(n(c)).sum(); a, b = S.max() / 400, S.max() * 2
    for _ in range(40):
        c = math.sqrt(a * b); a, b = (c, b) if shell(c) > target else (a, c)
    return b


def stones(me, cell, at, floor=False):
    """Cut mesh as arrays, with the number of the stone for each triangle."""
    co, no, mi, X, real = soup(me); lo, hi = co.min((0, 1)), co.max((0, 1)); s = hi - lo; g = np.maximum(1, np.round(s / cell)).astype(int)
    if floor: g[2] = 1
    step = s / g; co, no, mi, X, real = cut(co, no, mi, X, real, lo, step, g); mid = co.mean(1); q = np.clip(((mid - lo) / np.maximum(step, 1e-9)).astype(int), 0, g - 1); k = np.unique(q @ np.array([1, 4096, 4096 ** 2]), return_inverse=True)[1].reshape(-1); n = np.linalg.norm(no, axis=2); no[n < 1e-6] = (0, 0, 1); return dict(co=co, no=no, mi=mi, X=X, real=real, k=k, n=int(k.max()) + 1 if len(k) else 0, step=float(max(step[0], step[1])))


def boxes(S):
    lo = np.full((S['n'], 3), 1e9); hi = -lo; np.minimum.at(lo, S['k'], S['co'].min(1)); np.maximum.at(hi, S['k'], S['co'].max(1)); return lo, hi


def mesh(name, S, F, sel, mats, at):
    """Arrays back to a mesh. Corners of one stone at one place share a vertex. F: the flights of these stones."""
    co, k = S['co'], np.repeat(S['k'][:, None], 3, 1); n = len(co); q = np.round(co.reshape(-1, 3) / (1e-5 * max(1e-9, np.ptp(co.reshape(-1, 3), 0).max()))).astype(np.int64); key = np.concatenate([q, k.reshape(-1, 1)], 1); _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True); inv = inv.reshape(-1); V = co.reshape(-1, 3)[first]; kv = k.reshape(-1)[first]; tri = inv.reshape(-1, 3); ok = (tri[:, 0] != tri[:, 1]) & (tri[:, 1] != tri[:, 2]) & (tri[:, 0] != tri[:, 2]); T = tri[ok]; m = len(T); r = bpy.data.meshes.new(name); r.vertices.add(len(V)); r.vertices.foreach_set('co', V.astype(np.float32).ravel()); r.loops.add(m * 3); r.loops.foreach_set('vertex_index', T.astype(np.int32).ravel()); r.polygons.add(m); r.polygons.foreach_set('loop_start', (np.arange(m) * 3).astype(np.int32)); r.polygons.foreach_set('material_index', S['mi'][ok].astype(np.int32)); r.polygons.foreach_set('use_smooth', np.ones(m, bool)); [r.materials.append(x) for x in mats]; r.update(calc_edges=True)
    for (nm, t), v in S['X'].items():
        a = r.attributes.new(nm, t, 'CORNER')
        if a is None or len(a.data) != m * 3: continue
        a.data.foreach_set(ANY[t][0], v[ok].reshape(-1).astype(np.float32))
    c = co[ok]; e = np.stack([c[:, 2] - c[:, 1], c[:, 0] - c[:, 2], c[:, 1] - c[:, 0]], 1); l = np.linalg.norm(e, axis=2); ar = np.linalg.norm(np.cross(e[:, 0], e[:, 1]), axis=1)[:, None]; h = ar / np.maximum(l, 1e-12); real = S['real'][ok]; D = np.zeros((m, 3, 3), np.float32)
    for i in range(3): D[:, :, i] = np.where(real[:, i:i + 1], 0, 1e3); D[:, i, i] = np.where(real[:, i], h[:, i], 1e3)
    a = r.attributes.new('mo_edge', 'FLOAT_VECTOR', 'CORNER'); a.data.foreach_set('vector', D.reshape(-1)); s = sel[kv]; put = lambda nm, v: (lambda a: a.data.foreach_set('vector', np.asarray(v, np.float32).reshape(-1)))(r.attributes.new(nm, 'FLOAT_VECTOR', 'POINT')); off = np.asarray(at); put('mo_at', F['at'][s] - off); put('mo_src', F['src'][s] - off); put('mo_mid', F['mid'][s] - off); put('mo_rot', F['rot'][s]); put('mo_hop', F['hop'][s] if 'hop' in F else np.zeros((len(s), 3))); put('mo_t', np.stack([F['t0'][s], F['t1'][s], F['w'][s]], 1)); N = S['no'][ok].reshape(-1, 3); N = N / np.maximum(np.linalg.norm(N, axis=1), 1e-9)[:, None]; r.normals_split_custom_set(N.tolist()); return r


def flight(clock, fps, hop=.125):
    """The node group that moves the stones. Same sum as montage_plan.place()."""
    g = bpy.data.node_groups.new('Stones ' + clock.name, 'GeometryNodeTree'); g.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry'); g.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry'); L = g.links.new; i, o = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput'); inf = node(g, 'GeometryNodeObjectInfo'); inf.inputs['Object'].default_value = clock; x = node(g, 'ShaderNodeSeparateXYZ'); L(inf.outputs['Location'], x.inputs[0]); T = x.outputs[0]
    def attr(n): a = node(g, 'GeometryNodeInputNamedAttribute', data_type='FLOAT_VECTOR'); a.inputs['Name'].default_value = n; return next(s for s in a.outputs if s.enabled and s.name == 'Attribute')
    def vm(op, a, b=None, k=None):
        n = node(g, 'ShaderNodeVectorMath', operation=op); L(a, n.inputs[0])
        if b is not None: L(b, n.inputs[1])
        if k is not None: L(k, n.inputs['Scale'])
        return n.outputs['Value' if op == 'LENGTH' else 'Vector']
    f = lambda op, a, b=None, c=False: math_(g, op, a, b, c); t = node(g, 'ShaderNodeSeparateXYZ'); L(attr('mo_t'), t.inputs[0]); t0, t1 = t.outputs[0], t.outputs[1]; u = f('DIVIDE', f('SUBTRACT', T, t0), f('MAXIMUM', f('SUBTRACT', t1, t0), 1e-5), True); uu = f('MULTIPLY', u, u); u3 = f('MULTIPLY', uu, u); w = f('ADD', f('MULTIPLY', f('MULTIPLY', uu, f('SUBTRACT', 3., f('MULTIPLY', u, 2.))), .3), f('MULTIPLY', u3, .7)); v = f('SUBTRACT', 1., w); pos = node(g, 'GeometryNodeInputPosition').outputs[0]; at = attr('mo_at'); rot = attr('mo_rot')
    P = vm('ADD', vm('ADD', vm('SCALE', attr('mo_src'), k=f('MULTIPLY', v, v)), vm('SCALE', attr('mo_mid'), k=f('MULTIPLY', f('MULTIPLY', w, v), 2.))), vm('SCALE', at, k=f('MULTIPLY', w, w))); r = node(g, 'ShaderNodeVectorRotate', rotation_type='AXIS_ANGLE'); L(vm('SUBTRACT', pos, at), r.inputs['Vector']); L(rot, r.inputs['Axis']); L(f('MULTIPLY', vm('LENGTH', rot), v), r.inputs['Angle']); p = f('SUBTRACT', f('MULTIPLY', f('SUBTRACT', T, t0), 6.5, True), 1.); s = f('ADD', 1., f('MULTIPLY', f('MULTIPLY', p, p), f('ADD', f('MULTIPLY', p, 2.9), 1.9)));          # grows a little too big, then right
    age = f('SUBTRACT', T, t1); done = f('GREATER_THAN', age, 0.); b1 = f('DIVIDE', age, hop, True); b2 = f('DIVIDE', f('SUBTRACT', age, hop), hop * .55, True); arc = lambda x: f('MULTIPLY', f('MULTIPLY', x, f('SUBTRACT', 1., x)), 4.); P = vm('ADD', P, vm('SCALE', attr('mo_hop'), k=f('ADD', arc(b1), f('MULTIPLY', arc(b2), .22))))          # lands, hops, lands again
    sq = f('MULTIPLY', f('MULTIPLY', done, f('MULTIPLY', f('EXPONENT', f('MULTIPLY', age, -13.)), f('COSINE', f('MULTIPLY', age, 50.)))), f('SUBTRACT', .30, f('MULTIPLY', t.outputs[2], .20))); wide = f('MULTIPLY', s, f('ADD', 1., f('MULTIPLY', sq, .5))); cz = node(g, 'ShaderNodeCombineXYZ'); L(wide, cz.inputs[0]); L(wide, cz.inputs[1]); L(f('MULTIPLY', s, f('SUBTRACT', 1., sq)), cz.inputs[2]); new = vm('ADD', P, vm('MULTIPLY', r.outputs[0], cz.outputs[0])); hot = f('MAXIMUM', f('MULTIPLY', f('GREATER_THAN', u, 0.), f('LESS_THAN', u, 1.)), f('MULTIPLY', f('EXPONENT', f('MULTIPLY', f('SUBTRACT', T, t1), -6.5)), f('GREATER_THAN', T, t1)), True)
    sp = node(g, 'GeometryNodeSetPosition'); L(i.outputs[0], sp.inputs['Geometry']); L(new, sp.inputs['Position']); st = node(g, 'GeometryNodeStoreNamedAttribute', data_type='FLOAT', domain='POINT'); st.inputs['Name'].default_value = 'mo_hot'; L(sp.outputs[0], st.inputs['Geometry']); L(hot, next(x for x in st.inputs if x.enabled and x.name == 'Value')); L(st.outputs[0], o.inputs[0]); return g


# ---------------------------------------------------------------- materials
def layer(t, n): return node(t, 'ShaderNodeAttribute', attribute_type='VIEW_LAYER', attribute_name=n).outputs['Factor']
def geom(t, n, out='Factor'): return node(t, 'ShaderNodeAttribute', attribute_type='GEOMETRY', attribute_name=n).outputs[out]


def front(t, O, D, noise=.07):
    """How much of the finished look is here: a ball that grows from O (mo_wave), eaten from the cube outwards at the end (mo_back). Also the bright rim of the ball."""
    L = t.links.new; g = node(t, 'ShaderNodeNewGeometry'); z = node(t, 'ShaderNodeTexNoise'); z.inputs['Scale'].default_value = 7 / D; L(g.outputs['Position'], z.inputs['Vector']); n = math_(t, 'MULTIPLY', math_(t, 'SUBTRACT', z.outputs[0], .5), noise * D)
    def ball(p, r): s = node(t, 'ShaderNodeVectorMath', operation='DISTANCE'); L(g.outputs['Position'], s.inputs[0]); s.inputs[1].default_value = p; d = math_(t, 'SUBTRACT', layer(t, r), math_(t, 'ADD', s.outputs['Value'], n)); return math_(t, 'DIVIDE', d, .02 * D, True), math_(t, 'SUBTRACT', 1., math_(t, 'DIVIDE', math_(t, 'ABSOLUTE', d), .055 * D, True))
    a, ra = ball(O[0], 'mo_wave'); b, rb = ball(O[1], 'mo_back'); return math_(t, 'MULTIPLY', a, math_(t, 'SUBTRACT', 1., b)), math_(t, 'MAXIMUM', ra, math_(t, 'MULTIPLY', rb, .35))


def view(t, look, D, tint=None, quiet=False, lines=True):
    """The grey working view: light that belongs to the eye, thin drawn edges, orange while a stone moves, copper inside."""
    L = t.links.new; g = node(t, 'ShaderNodeNewGeometry'); c = node(t, 'ShaderNodeCameraData'); v = node(t, 'ShaderNodeVectorTransform', vector_type='NORMAL', convert_from='WORLD', convert_to='CAMERA'); L(g.outputs['Normal'], v.inputs[0]); d = node(t, 'ShaderNodeVectorMath', operation='DOT_PRODUCT'); L(v.outputs[0], d.inputs[0]); d.inputs[1].default_value = Vector((-.35, .62, -.70)).normalized(); ao = node(t, 'ShaderNodeAmbientOcclusion', samples=6); ao.inputs['Distance'].default_value = .035 * D; sh = math_(t, 'MULTIPLY', math_(t, 'ADD', math_(t, 'MULTIPLY', math_(t, 'MAXIMUM', d.outputs['Value'], 0.), .78), .22), math_(t, 'ADD', .42, math_(t, 'MULTIPLY', ao.outputs['AO'], .58))); base = node(t, 'ShaderNodeMix', data_type='RGBA'); base.inputs[6].default_value = (*(tint or lin(look['stone'])), 1); base.inputs[7].default_value = (*lin(look['copper']), 1); hot = geom(t, 'mo_hot'); L(math_(t, 'MULTIPLY', hot, math_(t, 'ADD', math_(t, 'MULTIPLY', g.outputs['Backfacing'], .75), .25)), base.inputs[0])
    e = node(t, 'ShaderNodeSeparateXYZ'); L(geom(t, 'mo_edge', 'Vector'), e.inputs[0]); m = math_(t, 'MINIMUM', math_(t, 'MINIMUM', e.outputs[0], e.outputs[1]), e.outputs[2]); px = math_(t, 'MULTIPLY', c.outputs['View Distance'], .00085); w = math_(t, 'MULTIPLY', px, math_(t, 'ADD', 1., math_(t, 'MULTIPLY', hot, 1.6))); ln = math_(t, 'SUBTRACT', 1., math_(t, 'DIVIDE', math_(t, 'SUBTRACT', m, w), math_(t, 'MULTIPLY', px, .7), True)); ln = ln if lines else math_(t, 'MULTIPLY', ln, 0.); lc = node(t, 'ShaderNodeMix', data_type='RGBA'); lc.inputs[6].default_value = (*lin(look['line']), 1); lc.inputs[7].default_value = (*[1.5 * q for q in lin(look['hot'])], 1); L(math_(t, 'MAXIMUM', hot, layer(t, 'mo_select')), lc.inputs[0]); s = node(t, 'ShaderNodeVectorMath', operation='SCALE'); L(base.outputs[2], s.inputs[0]); L(sh, s.inputs['Scale']); x = node(t, 'ShaderNodeMix', data_type='RGBA'); L(s.outputs[0], x.inputs[6]); L(lc.outputs[2], x.inputs[7]); L(math_(t, 'MULTIPLY', ln, math_(t, 'ADD', 0. if quiet else .62, math_(t, 'MULTIPLY', hot, 1. if quiet else .38))), x.inputs[0]); o = node(t, 'ShaderNodeEmission'); L(x.outputs[2], o.inputs[0]); return o.outputs[0], hot, ln


def airy(m):
    o = m.node_tree and (m.node_tree.get_output_node('EEVEE')); return bool(o and o.inputs['Volume'].is_linked and not o.inputs['Surface'].is_linked)


def dress(m, look, D, O, glow=True, lines=True):
    """The own look of a material under the working view, joined by the wave."""
    t = m.node_tree; L = t.links.new; o = t.get_output_node('EEVEE') or node(t, 'ShaderNodeOutputMaterial'); src = o.inputs['Surface'].links[0].from_socket if o.inputs['Surface'].is_linked else None; f = facts(m)
    if src is None: d = node(t, 'ShaderNodeBsdfPrincipled'); d.inputs['Base Color'].default_value = m.diffuse_color; src = d.outputs[0]
    for n in list(t.nodes):                                                      # its own lamps wait for their beat
        s = n.inputs.get('Emission Strength') if n.type == 'BSDF_PRINCIPLED' else n.inputs.get('Strength') if n.type == 'EMISSION' else None
        if s is None or not glow: continue
        if s.is_linked: q = math_(t, 'MULTIPLY', s.links[0].from_socket, layer(t, 'mo_power'))
        elif s.default_value > 0: q = math_(t, 'MULTIPLY', float(s.default_value), layer(t, 'mo_power'))
        else: continue
        L(q, s)
    clear = f['clear']; RE.weather(m, D); src = o.inputs['Surface'].links[0].from_socket if o.inputs['Surface'].is_linked else src; k, rim = front(t, O, D); v, hot, ln = view(t, look, D, lin('#6f8fd0') if clear else lin('#ff8f2e') if m.name == 'Letters count' else (.62, .60, .56) if m.name == 'Letters' else None, m.name.startswith('Letters'), lines)
    if clear: a = node(t, 'ShaderNodeBsdfTransparent'); x = node(t, 'ShaderNodeMixShader'); L(math_(t, 'MAXIMUM', ln, .34), x.inputs[0]); L(a.outputs[0], x.inputs[1]); L(v, x.inputs[2]); v = x.outputs[0]
    if m.name[0] == '~': v = node(t, 'ShaderNodeBsdfTransparent').outputs[0]; rim = math_(t, 'MULTIPLY', rim, .15)
    x = node(t, 'ShaderNodeMixShader'); L(k, x.inputs[0]); L(v, x.inputs[1]); L(src, x.inputs[2]); e = node(t, 'ShaderNodeEmission'); e.inputs[0].default_value = (*lin(look['wave']), 1); L(math_(t, 'MULTIPLY', math_(t, 'POWER', rim, 3.), look.get('rim', 5.)), e.inputs[1]); a = node(t, 'ShaderNodeAddShader'); L(x.outputs[0], a.inputs[0]); L(e.outputs[0], a.inputs[1]); L(a.outputs[0], o.inputs['Surface'])


def working_floor(m, look, D, O, mid):
    """The floor of an empty Blender file, grid and two coloured axes, until the wave lays the real ground over it."""
    t = m.node_tree; L = t.links.new; o = next(n for n in t.nodes if n.type == 'OUTPUT_MATERIAL'); src = o.inputs[0].links[0].from_socket; g = node(t, 'ShaderNodeNewGeometry'); c = node(t, 'ShaderNodeCameraData'); s = node(t, 'ShaderNodeSeparateXYZ'); q = node(t, 'ShaderNodeVectorMath', operation='SUBTRACT'); L(g.outputs['Position'], q.inputs[0]); q.inputs[1].default_value = (mid[0], mid[1], 0); L(q.outputs[0], s.inputs[0]); px = math_(t, 'MULTIPLY', c.outputs['View Distance'], .0010); step = .065 * D; prev = None
    def grid(st, w): return [math_(t, 'SUBTRACT', 1., math_(t, 'DIVIDE', math_(t, 'PINGPONG', s.outputs[a], st / 2), math_(t, 'MULTIPLY', px, w), True)) for a in (0, 1)]
    fade = math_(t, 'EXPONENT', math_(t, 'DIVIDE', c.outputs['View Distance'], -2.4 * D)); fine = math_(t, 'MULTIPLY', math_(t, 'MAXIMUM', *grid(step, 1.)), fade); main = math_(t, 'MULTIPLY', math_(t, 'MAXIMUM', *grid(step * 10, 1.3)), fade); ax = [math_(t, 'MULTIPLY', math_(t, 'SUBTRACT', 1., math_(t, 'DIVIDE', math_(t, 'ABSOLUTE', s.outputs[a]), math_(t, 'MULTIPLY', px, 1.7), True)), fade) for a in (1, 0)]
    for f_, h, amt in ((fine, '#6b6c6f', .85), (main, '#84858a', .9), (ax[0], '#c4404f', 1.), (ax[1], '#7dac34', 1.)): x = node(t, 'ShaderNodeMix', data_type='RGBA'); L(math_(t, 'MULTIPLY', f_, amt), x.inputs[0]); x.inputs[7].default_value = (*lin(h), 1); L(prev, x.inputs[6]) if prev else setattr(x.inputs[6], 'default_value', (*lin(look['back']), 1)); prev = x.outputs[2]
    e = node(t, 'ShaderNodeEmission'); L(prev, e.inputs[0]); k, rim = front(t, O, D); x = node(t, 'ShaderNodeMixShader'); L(k, x.inputs[0]); L(e.outputs[0], x.inputs[1]); L(src, x.inputs[2]); r = node(t, 'ShaderNodeEmission'); r.inputs[0].default_value = (*lin(look['wave']), 1); L(math_(t, 'MULTIPLY', math_(t, 'POWER', rim, 3.), look.get('rim', 5.)), r.inputs[1]); a = node(t, 'ShaderNodeAddShader'); L(x.outputs[0], a.inputs[0]); L(r.outputs[0], a.inputs[1]); L(a.outputs[0], o.inputs[0])


def arrive(m, D, O, far=False):
    """Grass, pebbles and bushes are not there before the wave; hills and woods come with the sky."""
    t = m.node_tree; L = t.links.new; o = t.get_output_node('CYCLES'); src = o.inputs[0].links[0].from_socket; k = math_(t, 'MULTIPLY', layer(t, 'mo_sky'), 1.) if far else front(t, O, D)[0]; a = node(t, 'ShaderNodeBsdfTransparent'); x = node(t, 'ShaderNodeMixShader'); L(k, x.inputs[0]); L(a.outputs[0], x.inputs[1]); L(src, x.inputs[2]); L(x.outputs[0], o.inputs[0])


def grey_world(w, look):
    """The eye sees the plain grey of a new file until the sky comes. The light is there from the start."""
    t = w.node_tree; L = t.links.new; o = next(n for n in t.nodes if n.type == 'OUTPUT_WORLD'); src = o.inputs[0].links[0].from_socket; v = node(t, 'ShaderNodeBackground'); v.inputs[0].default_value = (*lin(look['back']), 1); lp = node(t, 'ShaderNodeLightPath'); g = node(t, 'ShaderNodeTexCoord'); z = node(t, 'ShaderNodeSeparateXYZ'); L(g.outputs['Generated'], z.inputs[0]); f = math_(t, 'DIVIDE', math_(t, 'SUBTRACT', math_(t, 'MULTIPLY', layer(t, 'mo_sky'), 1.5), math_(t, 'MULTIPLY', math_(t, 'MAXIMUM', z.outputs[2], 0.), .8)), .5, True); f = math_(t, 'SUBTRACT', 1., math_(t, 'MULTIPLY', lp.outputs['Is Camera Ray'], math_(t, 'SUBTRACT', 1., f))); x = node(t, 'ShaderNodeMixShader'); L(f, x.inputs[0]); L(v.outputs[0], x.inputs[1]); L(src, x.inputs[2]); L(x.outputs[0], o.inputs[0])


def plain(name, h, metal=0., rough=.5, emit=0.):
    m = bpy.data.materials.new(name); b = next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'); b.inputs['Base Color'].default_value = (*lin(h), 1); b.inputs['Metallic'].default_value = metal; b.inputs['Roughness'].default_value = rough
    if emit: b.inputs['Emission Color'].default_value = (*lin(h), 1); b.inputs['Emission Strength'].default_value = emit
    return m


def together(jel):
    """All stone objects that only follow the building become one: the renderer then takes one thing per picture and not hundreds."""
    use = [o for o in bpy.data.objects if o.name[0] == 'S' and o.name[1:].isdigit() and o.parent == jel]
    if len(use) < 2: return
    for o in use:
        me, at = o.data, np.array(o.location)
        if me.users > 1: me = o.data = me.copy()
        me.transform(Matrix.Translation(at)); o.location = (0, 0, 0)
        for nm in ('mo_at', 'mo_src', 'mo_mid'): a = me.attributes[nm]; a.data.foreach_set('vector', (get(a.data, 'vector', 3) + at.astype(np.float32)).ravel())
    n = len(use)
    with bpy.context.temp_override(object=use[0], active_object=use[0], selected_objects=use, selected_editable_objects=use): bpy.ops.object.join()
    print('TOGETHER', n, 'objects in one,', len(use[0].data.vertices), 'points')


# ---------------------------------------------------------------- stage
def text(words, font, width, depth, name):
    """Real letters: outline with bevel, made to a mesh, as wide as asked."""
    c = bpy.data.curves.new(name, 'FONT'); c.body = words.replace('|', '\n'); c.align_x = 'CENTER'; c.space_line = .92; c.resolution_u = 6
    if font and os.path.exists(font): c.font = bpy.data.fonts.load(font)
    c.extrude = depth; c.bevel_depth = .018; c.bevel_resolution = 2; o = bpy.data.objects.new(name, c); bpy.context.scene.collection.objects.link(o); bpy.context.view_layer.update(); me = bpy.data.meshes.new_from_object(o.evaluated_get(bpy.context.evaluated_depsgraph_get())); bpy.data.objects.remove(o); v = get(me.vertices, 'co', 3); k = width / max(1e-6, np.ptp(v[:, 0])); me.transform(Matrix.Rotation(math.pi / 2, 4, 'X') @ Matrix.Scale(k, 4)); v = get(me.vertices, 'co', 3); me.transform(Matrix.Translation((-(v[:, 0].min() + v[:, 0].max()) / 2, 0, -v[:, 2].min()))); return me


def glyphs(me):
    """The letters of a word mesh, line by line from left to right: (points, triangles, middle of the foot, size)."""
    me.calc_loop_triangles(); v = get(me.vertices, 'co', 3); e = get(me.edges, 'vertices', 2, np.int32).reshape(-1, 2); t = get(me.loop_triangles, 'vertices', 3, np.int32).reshape(-1, 3); g = np.arange(len(v))
    while True:                                                                  # what hangs together is one piece
        m = np.minimum(g[e[:, 0]], g[e[:, 1]]); h = g.copy(); np.minimum.at(h, e[:, 0], m); np.minimum.at(h, e[:, 1], m); h = h[h]
        if (h == g).all(): break
        g = h
    B = [[np.flatnonzero(g == u)] for u in np.unique(g)]; box = lambda I: (v[np.concatenate(I)].min(0), v[np.concatenate(I)].max(0)); H = np.median([np.ptp(v[I[0]][:, 2]) for I in B])
    while True:                                                                  # the dot belongs to its i
        for i, j in ((i, j) for i in range(len(B)) for j in range(i)):
            (a, b), (c, d) = box(B[i]), box(B[j]); w = min(b[0], d[0]) - max(a[0], c[0]); gap = max(a[2], c[2]) - min(b[2], d[2])
            if w > .3 * min(b[0] - a[0], d[0] - c[0]) and gap < .12 * H: B[j] += B.pop(i); break
        else: break
    R = []
    for I in B: a, b = box(I); I = np.concatenate(I); own = np.zeros(len(v), bool); own[I] = True; new = np.cumsum(own) - 1; R.append((v[own], new[t[own[t].all(1)]], np.array([(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, a[2]]), b - a))
    top = max(r[2][2] for r in R); foot = sorted({round(r[2][2] / max(1e-9, .6 * H)) for r in R}); low = [r for r in R if r[2][2] < .5 * H]; base = float(np.median([r[2][2] for r in low])); R = [(p - c, f, c - [0, 0, base if c[2] >= base else c[2]], z) for p, f, c, z in R]; return sorted(R, key=lambda r: (-round(r[2][2] / H), r[2][0]))


def unfold(K, c, z0, mid, th):
    """Six sides of the cube, hinge by hinge, for every frame: place and quaternion of each side. Side 0 is the bottom, 5 the lid that hangs on side 1."""
    H = np.linspace(K.t['fold'], K.t['flat'] - .5 * K.beat, 5); B = K.build; ang = lambda i, d=.42: np.pi / 2 * (lambda u: 1 - (u ** 2.6))(np.clip((B - (H[i] - d)) / d, 0, 1)); slap = lambda i: (lambda d: np.where(d > 0, .20 * np.exp(-np.maximum(d, 0) / .10) * np.abs(np.sin(np.pi * np.maximum(d, 0) / .125)), 0))(B - H[i]) * (B < H[i] + .6); up = [ang(i) + slap(i) for i in range(4)]; lid = ang(4) + slap(4); R = lambda ax, a: np.array([Matrix.Rotation(q, 4, Vector(ax)) for q in a]); T = lambda v: np.array(Matrix.Translation(Vector(v))); h = c / 2; O = []; hop, sq, tilt = K.hop; hop = hop * c; n = len(B); base = np.tile(np.eye(4), (n, 1, 1)); C = np.array([Matrix.Translation((mid[0], mid[1], z0 + hop[i])) @ Matrix.Diagonal((1 / math.sqrt(sq[i]), 1 / math.sqrt(sq[i]), sq[i], 1)) @ Matrix.Translation((0, 0, h)) @ Matrix.Rotation(tilt[i], 4, 'Z') @ Matrix.Translation((0, 0, -h)) for i in range(n)]); O.append(C @ base)
    for i, (d, ax) in enumerate((((0, -1), (-1, 0, 0)), ((1, 0), (0, -1, 0)), ((0, 1), (1, 0, 0)), ((-1, 0), (0, 1, 0)))):
        e = (d[0] * h, d[1] * h, 0); M0 = C @ T(e) @ R(ax, up[i]) @ T(e); O.append(M0)
        if i == 1: E = (2 * h * 0 + h, 0, 0); O5 = M0 @ T(E) @ R(ax, lid) @ T(E)
    O.append(O5); return O


def stage(J):
    bpy.ops.wm.open_mainfile(filepath=os.path.join(J['work'], 'parts.blend'), load_ui=False); I = json.load(open(os.path.join(J['work'], 'parts.json'), encoding='utf-8')); P = J['plan']; parts = M.mark(P, I['parts']); S = bpy.context.scene; look = {**M.LOOK, **P.get('look', {})}; K = M.Clock(P); f = K.fps; n = K.n; lo, hi, D = M.box(parts); mid = (lo + hi) / 2; k = Keys(); rng = np.random.default_rng(P.get('seed', 3)); place = P.get('kind') == 'place'; import fnmatch; skip = {i for i, p in enumerate(parts) if any(fnmatch.fnmatch(p['name'], q) for q in P.get('skip', []))}; back = [i for i, p in enumerate(parts) if p.get('back') and i not in skip]; skip |= set(back)
    for o in list(bpy.data.objects): (o.name == 'WHOLE') and setattr(o, 'hide_render', True)
    jel = bpy.data.objects.new('Jelly', None); S.collection.objects.link(jel)
    rad = max(float(np.linalg.norm([max(abs(p['at'][0] - mid[0]) + p['size'][0] / 2 * .72, 0), max(abs(p['at'][1] - mid[1]) + p['size'][1] / 2 * .72, 0)])) for i, p in enumerate(parts) if not p.get('stage') and i not in skip); own = [i for i, p in enumerate(parts) if p.get('stage') and i not in skip and p['size'][0] < 5 * rad and p['size'][1] < 5 * rad]; th = .012 * D; z0 = lo[2] - (0 if own else th); cs = P.get('cube', .13) * D * (min(1, .55 + rad / D)); cam = M.Camera(P, K, lo, hi, D, dict(s=cs, z=z0)); O = (tuple(P['wave_from']) if 'wave_from' in P else (mid[0], mid[1], lo[2] + .35 * (hi[2] - lo[2])), (mid[0], mid[1], z0 + cs / 2))
    [o.hide_render or setattr(o, 'hide_render', bool(o.type != 'LIGHT')) for o in bpy.data.objects]; vl = S.view_layers[0]; C = {}
    for nm, v in (('build', K.build),): c = bpy.data.objects.new('Clock ' + nm, None); S.collection.objects.link(c); k.curve(c, 'location', 0, np.arange(n), v); C[nm] = c
    twin = {}
    for i in back:                                                               # backdrop: no stones, it comes with the light wave
        o = bpy.data.objects[f'P{i:04}']; o.name = f'Back {i:04}'; o.hide_render = False
        if o.data.users > 1: o.data = o.data.copy()
        ms = [m for m in o.data.materials if m]
        if ms and all(airy(m) for m in ms): a_, b_ = int((K.t['wave'] + K.beat) * f), int((K.t['cube'] - K.beat) * f); k.curve(o, 'hide_render', 0, np.array([0, a_, b_]), np.array([1., 0., 1.]), 'CONSTANT'); continue
        for q, m in enumerate(o.data.materials):
            if m is None: continue
            if m.name not in twin: twin[m.name] = m.copy(); twin[m.name].name = '~' + m.name[:50]
            o.data.materials[q] = twin[m.name]
    jel.location = (mid[0], mid[1], z0); G = {a: flight(c, f, K.beat / 4) for a, c in C.items()}; col = S.collection; mats = [m for m in bpy.data.materials if m.users]
    def put(name, data, at, clock):
        o = bpy.data.objects.new(name, data); col.objects.link(o); o.location = at; q = o.modifiers.new('Stones', 'NODES'); q.node_group = G[clock]
        o.parent = jel; o.matrix_parent_inverse = Matrix.Translation((-mid[0], -mid[1], -z0))
        return o
    # the model
    use = [i for i, p in enumerate(parts) if i not in skip and (not p.get('stage') or i in own)]; body = [i for i in use if i not in own]; cell = plan_cells([parts[i] for i in body], P['stones']); A = []
    for i in use: p = parts[i]; o = bpy.data.objects[f'P{i:04}']; s = stones(o.data, cell * (1.3 if i in own else 1), p['at'], i in own); a, b = boxes(s); A.append((i, s, a + p['at'], b + p['at']))
    at = np.concatenate([(a + b) / 2 for _, _, a, b in A]); dg = np.concatenate([np.linalg.norm(b - a, axis=1) for _, _, a, b in A]); fl = np.concatenate([np.full(s['n'], i in own) for i, s, _, _ in A]); tile = np.concatenate([np.full(s['n'], s['step']) for _, s, _, _ in A]); F = M.schedule(dict(at=at, diag=dg, floor=fl, tile=tile), P, K, lo, hi, D); F['stuff'] = [parts[i].get('stuff', 'stone') for i, s, _, _ in A for _ in range(s['n'])]; j = 0
    for i, s, _, _ in A: o = bpy.data.objects[f'P{i:04}']; put(f'S{i:04}', mesh(f'S{i:04}', s, F, np.arange(j, j + s['n']), list(o.data.materials), parts[i]['at']), parts[i]['at'], 'build'); j += s['n']
    # what stands near the camera, and is there a roof over it
    from mathutils.bvhtree import BVHTree
    V_, F_, j = [], [], 0
    for o in col.objects:
        if o.name[0] == 'S' and o.name[1:].isdigit(): v = get(o.data.vertices, 'co', 3) + np.array(o.location); t = get(o.data.loops, 'vertex_index', 1, np.int32).reshape(-1, 3); V_.append(v); F_.append(t + j); j += len(v)
    tree = BVHTree.FromPolygons(np.concatenate(V_).tolist(), np.concatenate(F_).tolist(), all_triangles=True); 
    gap_ = P.get('clear', .022) * D; T = K.T; w0 = K.t['wave']; free = (T > w0 - 1) & (T < K.t['rewind'] + .5); moved = 0
    for turn_ in range(8):                                                       # pushed away where it comes too close, then smoothed again
        push = np.zeros((n, 3))
        for i in np.where(free)[0]:
            p = Vector(cam.pos[i]); q_ = tree.find_nearest(p, gap_ * 1.6)
            if q_[0] is not None and q_[3] < gap_ * 1.6: d_ = p - q_[0]; d_ = d_.normalized() if d_.length > 1e-9 else q_[1]; push[i] = d_ * (gap_ * 1.6 - q_[3])
        if np.linalg.norm(push, axis=1).max() < .3 * gap_: break
        moved += 1; push = M.soft(push, .10 * f) * 1.6; cam.pos += push
    moved and cam.frame(); near = np.full(n, 9.); roof = np.zeros(n); fly = free
    for i in range(n):
        if fly[i]: r = tree.find_nearest(Vector(cam.pos[i])); near[i] = (r[3] if r[3] is not None else 9 * D) / D; roof[i] = tree.ray_cast(Vector(cam.pos[i]), Vector((0, 0, 1)))[0] is not None
    [bpy.data.objects.remove(bpy.data.objects[f'P{i:04}']) for i in range(len(parts)) if i not in back]; groups = [('model', F)]; lettering = plain('Letters', *M.METALS[look['letters']][:3], emit=3.2 if look['letters'] == 'glow' else 0); font = P.get('font') or next((x for x in ('C:/Windows/Fonts/bahnschrift.ttf', 'C:/Windows/Fonts/ROCKEB.TTF', 'C:/Windows/Fonts/impact.ttf') if os.path.exists(x)), None)
    # plinth of tiles where the model has no floor of its own
    if not own:
        g = P.get('tile', .058) * D; m = int(math.ceil((rad * 1.12 + .02 * D) / g)); T_ = [(x * g, y * g) for x in range(-m, m + 1) for y in range(-m, m + 1) if math.hypot(x, y) * g <= rad * 1.12 + .02 * D]; import bmesh; b = bmesh.new(); [bmesh.ops.create_cube(b, size=1, matrix=Matrix.Translation((x, y, 0)) @ Matrix.Diagonal((g * .985, g * .985, th * .98, 1))) for x, y in T_]; bmesh.ops.bevel(b, geom=b.edges[:], offset=th * .10, segments=1, affect='EDGES'); me = bpy.data.meshes.new('Plinth'); b.to_mesh(me); b.free(); me.materials.append(plain('Plinth', '#57524a', 0., .62)); co, no, mi, X, real = soup(me); q = np.round(co.mean(1)[:, :2] / g).astype(int); u, ks = np.unique(q, axis=0, return_inverse=True); s = dict(co=co, no=no, mi=mi, X=X, real=real, k=ks.reshape(-1), n=len(u), step=g); c0 = np.array([mid[0], mid[1], lo[2] - th / 2]); pa = np.concatenate([u * g, np.zeros((len(u), 1))], 1) + c0; Q = M.schedule(dict(at=pa, diag=np.full(len(u), g * 1.4), floor=np.ones(len(u), bool), tile=np.full(len(u), g)), P, K, lo, hi, D); Q['w'] *= .5; put('Plinth', mesh('Plinth', s, Q, np.arange(len(u)), list(me.materials), c0), c0, 'build'); groups.append(('floor', Q)); Q['stuff'] = ['stone'] * len(u)
    # the cube, six sides
    skin = plain('Cube', '#d9d4ca', 0., .5); import bmesh; W6 = unfold(K, cs, z0 + .0006 * D, mid, th); t6 = cs * .02; full = K.t['ripple'] + .75 * (K.t['stones'] - K.t['ripple']); hide = [(a, bool(v)) for a, v in enumerate(K.build > full)]; E = np.array([x for x in hide if x[0] == 0 or x[1] != hide[x[0] - 1][1]])
    for a in range(6):
        b = bmesh.new(); bmesh.ops.create_cube(b, size=1, matrix=Matrix.Translation((0, 0, t6 / 2)) @ Matrix.Diagonal((cs, cs, t6, 1))); bmesh.ops.delete(b, geom=[x for x in b.faces if abs(x.normal.z) < .5], context='FACES'); me = bpy.data.meshes.new(f'Side {a}'); b.to_mesh(me); b.free(); me.materials.append(skin); co, no, mi, X, real = soup(me); no = np.repeat(np.cross(co[:, 1] - co[:, 0], co[:, 2] - co[:, 0])[:, None], 3, 1); s = dict(co=co, no=no, mi=mi, X=X, real=real, k=np.zeros(len(co), int)); z3 = np.zeros((1, 3)); me = mesh(f'Side {a}', s, dict(at=z3, src=z3, mid=z3, rot=z3, t0=np.zeros(1) - 9, t1=np.zeros(1) - 8, w=np.zeros(1)), np.zeros(1, int), [skin], (0, 0, 0)); o = bpy.data.objects.new(f'Side {a}', me); col.objects.link(o); o.rotation_mode = 'QUATERNION'; X_ = [Matrix(x).decompose() for x in W6[a]]; fr = np.arange(n); q = np.array([x[1][:] for x in X_])
        for i in range(1, n): q[i] = -q[i] if q[i] @ q[i - 1] < 0 else q[i]
        [k.curve(o, 'location', c, fr, [x[0][c] for x in X_]) for c in range(3)]; [k.curve(o, 'rotation_quaternion', c, fr, q[:, c]) for c in range(4)]; [k.curve(o, 'scale', c, fr, [x[2][c] for x in X_]) for c in range(3)]; k.curve(o, 'hide_render', 0, E[:, 0], E[:, 1].astype(float), 'CONSTANT')
    # letters
    def word(name, w, i, width, where, moves, lettering=lettering, depth=P.get('depth', .13), b=None, home=None):
        """Every letter is an own body that stays at its place. moves(letters, x along the word, sizes) gives the motion of each from montage_plan.letter()."""
        b = cam.b[i].copy() if b is None else b.copy(); b[2] = 0; b /= np.linalg.norm(b); r = np.cross([0, 0, 1.], b); yaw = math.atan2(r[1], r[0]); me = text(w, font, width, depth, name); Z = glyphs(me); bpy.data.meshes.remove(me); foot = np.array([where + r * c[0] - b * c[1] + np.array([0, 0, c[2]]) for _, _, c, _ in Z]); size = np.array([z for *_, z in Z]); L_ = moves(len(Z), foot, size)
        for j_, ((p, t, _, _), m) in enumerate(zip(Z, L_)):
            me = bpy.data.meshes.new(f'{name} {j_}'); me.from_pydata(p.tolist(), [], t.tolist()); me.materials.append(lettering); o = bpy.data.objects.new(f'{name} {j_}', me); col.objects.link(o); on = m['show']; E = np.flatnonzero(np.diff(on.astype(int))) + 1; busy = np.flatnonzero(on); fr = np.arange(max(0, busy[0] - 2), min(n, busy[-1] + 3)); X = foot[j_] + m['go'][:, None] * ((home if home is not None else foot[j_]) - foot[j_]); X[:, 2] += m['z']
            [k.curve(o, 'location', c, fr, X[fr, c]) for c in range(3)]; [k.curve(o, 'scale', c, fr, m['tall' if c == 2 else 'wide'][fr]) for c in range(3)]; [k.curve(o, 'rotation_euler', c, fr, v[fr]) for c, v in enumerate((m['tilt'], m['roll'], yaw + m['spin']))]; e_ = np.concatenate([[0], E]); k.curve(o, 'hide_render', 0, e_, (~on[e_]).astype(float), 'CONSTANT')
        return foot, size
    count = f"{sum(len(g_[1]['t1']) for g_ in groups if g_[0] == 'model'):,}"
    if P.get('title') and cam.title is not None:
        i = min(n - 1, int(round(K.t['title_lock'] * f)) + 40); b = cam.b[i].copy(); b[2] = 0; b /= np.linalg.norm(b); tall = cam.tall; gap = (np.abs(b[:2]) @ (hi - lo)[:2] / 2 + .24 * D) * (1 if tall else 0); where = np.array([mid[0], mid[1], 0]) + b * gap; where[2] = z0 if tall else hi[2] + .10 * (hi[2] - lo[2]); dl = -(where - cam.pos[i]) @ cam.b[i]; wd = .70 * 2 * cam.tw[i] * dl * P.get('title_size', 1.); land = []
        def fall(m, foot, size):
            ends = foot[[0, -1]] + [0, 0, .5 * size[0, 2]]; J = range(int(K.t['title'] * f), int(K.t['title_lock'] * f)); seen = [np.abs(cam.project(ends, j_)[0][:, 0]).max() < .97 for j_ in J]; a_ = K.t['title'] + (seen.index(True) if True in seen else 0) / f - .10          # the first letter lands when the camera has the whole place in view
            land.append(M.landings(K, m, min(max(K.t['title'], a_), K.t['title_lock'] - .09 * m))); h_ = float(np.median(size[:, 2])); print('TITLE letters land', np.round(land[0], 2).tolist()); return [M.letter(T, land[0][j_], K.t['rewind'] + .05 + .055 * j_, h_, 'drop', 'home', (-1.) ** j_) for j_ in range(m)]
        foot, size = word('Title', P['title'].replace('{stones}', count), i, wd, where, fall, home=np.array([mid[0], mid[1], z0 + cs / 2])); q = dict(at=foot + size[:, 2:] * [0, 0, .5], t1=land[0], w=np.minimum(1, .45 + .4 * np.prod(size[:, ::2], 1) / np.prod(size[:, ::2], 1).max()), foot=foot, size=size, stuff=['metal' if look['letters'] in ('brass', 'steel', 'copper') else 'stone'] * len(foot)); groups.append(('title', q)); e_ = np.array([(q['at'] - size * .5).min(0), (q['at'] + size * .5).max(0)]); B_ = np.array([[e_[x, 0], e_[y, 1], e_[z, 2]] for x in (0, 1) for y in (0, 1) for z in (0, 1)]); m_ = np.max([np.abs(cam.project(B_, j_)[0]).max(0) for j_ in range(int(K.t['title_lock'] * f), int(K.t['rewind'] * f), 5)], 0); print('TITLE reaches', np.round(m_, 2).tolist(), 'WARN too near the edge, give the title beats of the flight a larger r' if m_.max() > .95 else 'ok')
    said = []; tm = np.sort(F['t1']); lit = plain('Letters count', '#ff9d3c', 0., .35);           # solid orange, shaded like every other body in the grey view
    for z_, m_ in enumerate(m_ for m_ in P.get('counts', [500, 1000, 1500]) if m_ < .93 * len(tm)):
        t0_ = float(tm[m_ - 1]); i = min(n - 1, int((t0_ + .58) * f)); b = cam.b[i].copy(); b[2] = 0; b /= np.linalg.norm(b); where = np.array([mid[0], mid[1], 0]) + b * P.get('count_at', 1.6) * rad; where[2] = z0; dl = -(where - cam.pos[i]) @ cam.b[i]; w_ = f'{m_:,}'
        if dl < .12 * D: continue
        # the number stands still on the ground while the camera goes past: take the place and size that stay in the picture for the whole pass
        a0_ = math.atan2(b[1], b[0]); best = (0.,)
        for span, low_ in ((1.30, .86), (1.05, .86), (1.05, .93), (.80, .90), (.60, .93)):
          seen = range(int((t0_ + .12) * f), min(n, int((t0_ + span + .05) * f)), 4)
          for off in np.radians(np.arange(-45, 46, 5)):
              for far_ in np.arange(1.04, P.get('count_at', 1.6) + .01, .07):
                  b_ = np.array([math.cos(a0_ + off), math.sin(a0_ + off), 0.]); w3 = np.array([mid[0], mid[1], 0.]) + b_ * far_ * rad; w3[2] = z0
                  for turn in np.radians((-20, 0, 20)):
                      fr_ = np.array([math.cos(a0_ + off * .5 + turn), math.sin(a0_ + off * .5 + turn), 0.]); sd = np.cross([0, 0, 1.], fr_); wd = .5 * D
                      for _ in range(16):
                          B_ = np.array([w3 + sd * x * wd / 2 + np.array([0, 0, z]) * wd * .36 for x in (-1, 1) for z in (0, 1)]); R_ = [cam.project(B_, j_) for j_ in seen]; X4 = np.array([r_[0] for r_ in R_]); reach = np.abs(X4).max((0, 1))
                          if min(r_[1].min() for r_ in R_) > .10 * D and reach[0] < .90 and reach[1] < low_: break
                          wd *= .86
                      else: continue
                      face = min(abs(X4[k_, 2:, 0].mean() - X4[k_, :2, 0].mean()) for k_ in range(len(X4)))                 # how wide it is in the picture where it is seen worst
                      if face * (span / 1.05) ** 2 > best[0] * 1.03: best = (face * (span / 1.05) ** 2, w3, fr_, wd, reach, span)
        if not best[0]: print('COUNT', w_, 'left out: no place on the ground stays in the picture'); continue
        _, where, b, wd, reach, span = best; wd = min(wd, P.get('count_size', .40) * 2 * cam.tw[i] * -(where - cam.pos[i]) @ cam.b[i])
        def spring(m, foot, size): return [M.letter(T, t0_ + .045 * j_, t0_ + span - .10 + .04 * j_, float(np.median(size[:, 2])), 'rise', 'pop', (-1.) ** j_) for j_ in range(m)]
        print('COUNT', w_, 'width', round(wd / D, 3), 'in the picture', round(float(best[0]) / 2, 2), 'reaches', np.round(reach, 2).tolist(), 'stands', span, 's'); foot, _ = word('Count ' + w_, w_, i, wd, where, spring, lit, P.get('count_depth', .22), b); said.append((t0_, w_, foot, span))
    if P.get('start'):
        b = cam.b[0].copy(); b[2] = 0; b /= np.linalg.norm(b); where = np.array([mid[0], mid[1], 0]) + b * cs * 1.35; where[2] = z0; dl = -(where - cam.pos[0]) @ cam.b[0]
        ta, to = K.t['cube'] + .10, K.t['fold'] - .25 * K.beat
        def stand(m, foot, size): return [M.letter(T, ta + .05 * j_, to + .05 * j_, float(np.median(size[:, 2])), 'rise', 'pop', (-1.) ** j_, jump=K.t['slam'] + .02 + .022 * abs(j_ - (m - 1) / 2), lead=True) for j_ in range(m)]
        feet, _ = word('Start', P['start'], 0, .60 * 2 * cam.tw[0] * dl, where, stand); m_ = len(feet)
        said_start = [dict(t=round(K.t['slam'] + .32, 4), k='word_hit', w=.4, n=m_, d=.10), dict(t=round(to + .09, 4), k='word_out', w=.4, n=m_, d=.05 * m_), dict(t=round(ta + .15, 4), k='word_hit', w=.5, n=m_, d=round(.05 * (m_ - 1) / .8, 3))]
    else: said_start = []
    # looks
    for m in [m for m in bpy.data.materials if m.users and not airy(m) ]: dress(m, look, D, O)
    own_light = False; kind = 'real'
    # values that everything reads: wave, sky, fog, lamps
    T = K.T; w0, w1 = K.t['wave'], K.t['wave'] + 3.5 * K.beat; u = np.clip((T - w0) / (w1 - w0), 0, 1); far = 7. * D; wave = np.where(T < w0, -.1 * D, far * (.07 * u + .93 * u ** 2.9)); wave = np.where(u >= 1, 1e3 * D, wave); c0 = K.t['cube'] + .15 * K.beat; c1 = K.t['cube'] + 1.7 * K.beat; q = np.clip((T - c0) / (c1 - c0), 0, 1); back = np.where(T < c0, -.1 * D, far * q ** 1.9); back = np.where(q >= 1, 1e3 * D, back); s = np.clip((T - w0 - 1.1 * K.beat) / (2.2 * K.beat), 0, 1) * (1 - np.clip((T - c0 - .3 * K.beat) / (1.2 * K.beat), 0, 1)); pw = np.zeros(n)
    for i in range(3): pw += np.clip((T - (w1 + i * K.beat)) / .08, 0, 1) / 3
    pw *= 1 - np.clip((T - K.t['rewind']) / 1.5, 0, 1); sel = np.where((T >= K.t['hush']) & (T < w0), np.exp(-(T - K.t['hush']) * 7), 0); sel = np.maximum(sel, np.maximum(np.clip((K.t['fold'] - T) / .15, 0, 1), np.clip((T - K.t['cube'] - .25) / .12, 0, 1)))      # the cube is selected, as in a new file
    for nm, v in (('mo_wave', wave), ('mo_back', back), ('mo_sky', s), ('mo_fog', np.clip((T - w0 - .8 * K.beat) / (2 * K.beat), 0, 1) * (1 - np.clip((T - K.t['cube'] + 1.5 * K.beat) / (1.5 * K.beat), 0, 1)) * (.16 + .84 * np.clip(M.soft(roof.astype(float), .55 * f), 0, 1) if place else 1)), ('mo_power', pw), ('mo_select', sel)): S[nm] = 0.; k.curve(S, f'["{nm}"]', 0, np.arange(n), v)
    # the place, the sun, water rings, wobble
    S['mo_now'] = 0.; k.curve(S, '["mo_now"]', 0, np.arange(n), T); seed = P.get('seed', 3); t_ = K.t; H = M.hits(P, K, groups); jw = M.jelly(K, H); cam.th = cam.th * (1 - P.get('kick', .9) * jw - .05 * np.exp(-np.maximum(T - t_['slam'], 0) / .10) * (T >= t_['slam'])); [k.curve(jel, 'scale', a, np.arange(n), 1 + jw * (.5 if a < 2 else -1)) for a in range(3)]
    here = (mid[0], mid[1]); rings = [(t_['slam'], *here, 1.), (t_['flat'], *here, .7), (t_['last'], *here, 1.), (t_['wave'], *here, .8), (t_['cube'], *here, .9)] + ([(t_['title_lock'], *here, .7)] if P.get('title') else []); gr = RE.ground(D, z0 - .0002 * D, mid, rad, rings); col.objects.link(gr); working_floor(gr.data.materials[0], look, D, O, mid)
    for o in (RE.hills(D, z0, mid, seed), RE.grass(D, z0, mid, rad, seed), RE.pebbles(D, z0, mid, rad, seed), RE.trees(D, z0, mid, rad, seed)):
        col.objects.link(o); [arrive(m, D, O, o.name[:4] in ('Hill', 'Tree')) for m in o.data.materials]; a_, b_ = int((w0 + (1.1 * K.beat if o.name[:4] in ('Hill', 'Tree') else 0)) * f) + 1, int((K.t['cube'] + 1.8 * K.beat) * f); k.curve(o, 'hide_render', 0, np.array([0, a_, b_]), np.array([1., 0., 1.]), 'CONSTANT')
    [bpy.data.objects.remove(o) for o in [o for o in bpy.data.objects if o.type == 'LIGHT']]; a_, b_ = P.get('sun_start', M.SUN['start']), P.get('sun_end', M.SUN['end']); go = M.ease((T - w0) / (t_['title'] - w0)) * (1 - M.ease((T - t_['rewind']) / (t_['cube'] - t_['rewind']))); el = RE.sky(S, K, k, look, a_, b_, T, go, M.soft); grey_world(S.world, look)
    # everything small that flies: E = rows of start, life, place, speed, size, pull
    R = np.random.default_rng(seed + 9); C_, W_, U_ = [], [], []
    def burst(t0, at_, m, v, size, life, pull, to, flat=.9):
        d = R.normal(size=(m, 3)); d[:, 2] = np.abs(d[:, 2]) * flat; d = d / np.linalg.norm(d, axis=1)[:, None] * R.uniform(.25, 1., m)[:, None] * v * D
        for q in d: to.append([t0, R.uniform(*life), *at_, *q, size * D * R.uniform(.5, 1.4), pull])
    def ring(t0, c_, r_, m, v, size, life, up=.12):
        for a in np.linspace(0, 2 * np.pi, m, endpoint=False) + R.random() * 6: d = np.array([math.cos(a), math.sin(a), up * R.uniform(.3, 1.6)]); U_.append([t0, R.uniform(*life), c_[0] + d[0] * r_, c_[1] + d[1] * r_, c_[2] + size * D * .3, *(d * v * D * R.uniform(.6, 1.2)), size * D * R.uniform(.7, 1.3)])
    base = np.array([mid[0], mid[1], z0]); order = [i for i in np.argsort(-F['w']) if not fl[i]]
    for i in order[:150]: w_ = float(F['w'][i]); foot = F['at'][i] - np.array([0, 0, dg[i] * .3]); burst(float(F['t1'][i]), foot, int(5 + 16 * w_), .16 + .26 * w_, .00075 + .0007 * w_, (.35, 1.0), 1., C_)
    for i in order[:90]: w_ = float(F['w'][i]); foot = F['at'][i] - np.array([0, 0, dg[i] * .35]); [U_.append([float(F['t1'][i]), R.uniform(.45, .9), *foot, *(R.normal(size=3) * [.07, .07, .02] * D), D * (.010 + .022 * w_)]) for _ in range(2)]
    for t0, r_, v, size in ((t_['slam'], .62 * cs, .34, .016), (t_['cube'], .62 * cs, .28, .014)): ring(t0, base, r_, 22, v, size, (.6, 1.2)); [burst(t0, base + [math.cos(a) * r_, math.sin(a) * r_, .002 * D], 9, .34, .0009, (.4, 1.), 1., C_) for a in np.linspace(0, 6.28, 9)[:-1]]
    ring(t_['flat'], base, 1.5 * cs, 26, .30, .018, (.6, 1.2)); ring(t_['last'], base, 1.02 * rad, 40, .34, .040, (.9, 1.7)); ring(t_['wave'], base, 1.05 * rad, 34, .30, .030, (.9, 1.6)); top_ = F['at'][F['last']] if F.get('last') is not None else base; burst(t_['last'], top_, 90, .50, .0011, (.6, 1.5), .8, W_); burst(t_['last'], top_, 60, .45, .0012, (.6, 1.4), 1., C_)
    for i in R.choice(len(at), min(340, len(at)), replace=False):                    # glints where the light wave passes
        q_ = np.linalg.norm(at[i] - np.array(O[0])); j_ = int(np.argmax(wave > q_)); burst(j_ / f, at[i] + (at[i] - mid) * .02, 2, .10, .00055, (.4, 1.1), -.05, W_)
    for _ in range(170): a = R.random() * 6.28; r_ = rad * R.uniform(.2, 2.0); W_.append([R.uniform(t_['sky'] + 1, t_['rewind'] - .5), R.uniform(2., 4.5), mid[0] + r_ * math.cos(a), mid[1] + r_ * math.sin(a), z0 + D * R.uniform(.02, .5), *(R.normal(size=3) * .012 * D), D * R.uniform(.0003, .0006), -.004])
    for t0_, w_, feet_, sp_ in said:
        ring(t0_ + .2, feet_.mean(0), .02 * D, 10, .10, .008, (.4, .8))
        for j_, p_ in enumerate(feet_): burst(t0_ + .045 * j_ + .03, p_, 5, .16, .0007, (.3, .8), 1., C_); burst(t0_ + sp_ + .20 + .04 * j_, p_ + [0, 0, .06 * D], 6, .14, .0006, (.2, .5), .4, W_)
    if P.get('title') and cam.title is not None:
        q_ = groups[-1][1]
        for i in range(len(q_['t1'])): burst(float(q_['t1'][i]), q_['foot'][i], 12, .22, .0008, (.3, .8), 1., W_ if i % 2 else C_); ring(float(q_['t1'][i]), q_['foot'][i], .02 * D, 6, .10, .006, (.3, .7))
        i = int(np.argmax(q_['t1'])); burst(float(q_['t1'][i]), q_['at'][i], 60, .4, .0009, (.5, 1.2), .8, W_)
    out_ = [i for i in range(21, n - 20) if K.t['wave'] < i / f < K.t['rewind'] and roof[i - 20:i].all() and not roof[i:i + 20].any()]; crew = AC.Crew(open=(out_[0] / f if out_ else K.t['wave'] + 5.5 * K.beat), wave=wave, P=P, K=K, cam=cam, D=D, mid=mid, z0=z0, rad=rad, cube=cs, k=k, col=col, F=dict(F, diag=dg)); AC.play(crew, {parts[i]['name']: bpy.data.objects[f'S{i:04}'] for i, _, _, _ in A}, jel); together(jel); U_ += crew.puffs; C_ += crew.chips; W_ += crew.glints
    E_ = []; outer = [i for i in order if np.hypot(*(F['at'][i][:2] - np.array(mid[:2]))) > .74 * rad][:P.get('debris', 150)]
    def throw(t0, at_, m, v, size, up=.5):
        for _ in range(m): a = R.random() * 6.28; w_ = v * D * R.uniform(.35, 1.); E_.append([t0, *(np.asarray(at_) + R.normal(size=3) * [.004, .004, 0] * D + [0, 0, size * D]), math.cos(a) * w_, math.sin(a) * w_, w_ * up * R.uniform(.5, 1.6), size * D * R.uniform(.6, 1.5)])
    for a in np.linspace(0, 2 * np.pi, 34, endpoint=False): r_ = .74 * cs; w_ = D * R.uniform(.12, .42); E_.append([t_['slam'] + .01, mid[0] + r_ * math.cos(a), mid[1] + r_ * math.sin(a), z0 + .008 * D, math.cos(a) * w_, math.sin(a) * w_, w_ * R.uniform(.4, 1.3), D * R.uniform(.0035, .0095)])
    for i in outer: q_ = F['at'][i] - mid; g = math.atan2(q_[1], q_[0]) + R.normal() * .4; w_ = D * R.uniform(.10, .30); d_ = np.array([math.cos(g), math.sin(g)]); rr = max(np.hypot(*q_[:2]) + .5 * dg[i], 1.06 * rad); [E_.append([float(F['t1'][i]), mid[0] + d_[0] * rr, mid[1] + d_[1] * rr, max(z0 + .01 * D, F['at'][i][2] - .3 * dg[i]), d_[0] * w_, d_[1] * w_, w_ * R.uniform(.2, 1.), D * R.uniform(.003, .0085)]) for _ in range(1 + (R.random() < .5))]
    throw(t_['last'], top_ + [0, 0, .006 * D], P.get('roll', 70), .16, .0065, 1.1)
    solid_ = (np.concatenate(V_), np.concatenate(F_)); X_, Q_, M_ = PH.solve(E_, f, t_['rewind'] + .1, D, z0, solid_, t_['last'] - .15, (np.array([mid[0], mid[1], z0 + cs / 2]), cs, t_['fold']), [(t_['wave'] + .12, (mid[0], mid[1], z0 - .05 * D), P.get('blast', 3.2) * D)], seed); hit_ = PH.bounces(X_, E_, f, D, z0); print('PHYSICS', len(E_), 'pieces,', len(hit_), 'bounces heard')
    piece = plain('Piece', '#b7ab97', 0., .85); PH.put(X_, Q_, M_, E_, K, k, col, piece, f); mx = max([h[2] for h in hit_] or [1.])
    for h in hit_: crew.say(h[0], 'tick', X_[int(h[0] * f), h[1]], .15 + .85 * min(1., h[2] / (.5 * mx)), n=int(h[1] % 12))
    chip = plain('Chip', '#b7ab97', 0., .85); glint = plain('Glint', '#ffc46a', emit=26.); col.objects.link(RE.chips('Chips', C_, D, z0, f, chip)); o = RE.chips('Glints', W_, D, z0, f, glint); o.visible_shadow = False; col.objects.link(o); col.objects.link(RE.dust(U_, D, f)); [dress(m, look, D, O, False, False) for m in {m for o_ in crew.made for m in o_.data.materials} | {piece, chip} if m and m.users and m.name.split('.')[0] not in ('Flame', 'Wick', 'Paper', 'Lamp red', 'Lamp green')]; print('FLYING', len(C_), 'chips', len(W_), 'glints', len(U_), 'puffs')
    # shake on the heavy ones, then the camera
    for t_, a in [(K.t['slam'], .013), (K.t['flat'], .008), (K.t['last'], .013), (K.t['cube'], .008)] + ([(K.t['title_lock'], .005)] if P.get('title') else []): cam.shake(int(round(t_ * f)), a, f)
    c = bpy.data.cameras.new('Drone'); o = bpy.data.objects.new('Drone', c); col.objects.link(o); S.camera = o; c.sensor_fit = 'VERTICAL'; o.rotation_mode = 'QUATERNION'; q = np.array([Matrix((cam.r[i], cam.u[i], cam.b[i])).transposed().to_quaternion()[:] for i in range(n)])
    for i in range(1, n): q[i] = -q[i] if q[i] @ q[i - 1] < 0 else q[i]
    fr = np.arange(n); [k.curve(o, 'location', a, fr, cam.pos[:, a]) for a in range(3)]; [k.curve(o, 'rotation_quaternion', a, fr, q[:, a]) for a in range(4)]; k.curve(c, 'lens', 0, fr, c.sensor_height / 2 / cam.th if c.sensor_fit == 'VERTICAL' else 50); c.clip_start = .0008 * D; c.clip_end = 90 * D; c.dof.use_dof = P.get('dof', True);  hit = np.array([(lambda r: r[3] if r[0] is not None and T[i] > w0 else cam.dist[i])(tree.ray_cast(Vector(cam.pos[i]), Vector(-cam.b[i]))) for i in range(n)]); hit = np.exp(M.soft(np.log(np.maximum(hit, .02 * D)), .25 * f)); k.curve(c, 'dof.focus_distance', 0, fr, hit); mm = c.sensor_height / 2 / cam.th; k.curve(c, 'dof.aperture_fstop', 0, fr, np.clip(mm ** 2 / (1000 * hit * c.sensor_height * P.get('blur', .010)), .02, 64)); c.dof.aperture_blades = 7
    # picture settings
    r = S.render; RE.camera_settings(S, P.get('samples', 48)); r.use_motion_blur = True; r.motion_blur_shutter = .5; r.resolution_x, r.resolution_y = P.get('size', [1080, 1920]); r.fps = f; S.frame_start, S.frame_end = 1, n; r.image_settings.file_format = 'JPEG'; r.image_settings.quality = 97; r.film_transparent = False; r.use_persistent_data = True; v = S.view_settings; v.view_transform = look.get('view', 'AgX'); v.look = 'AgX - Medium High Contrast' if v.view_transform == 'AgX' else 'None'; k.curve(S, 'view_settings.exposure', 0, np.arange(n), look['exposure'] + P.get('exposure_day', 0.) * (1 - go) + P.get('exposure_dusk', 1.2) * go + P.get('adapt', .75) * M.soft((roof > 0).astype(float), .40 * f) * np.clip((T - w0 - K.beat) / K.beat, 0, 1)); r.dither_intensity = 1.
    ct = bpy.data.node_groups.new('Post', 'CompositorNodeTree'); S.compositing_node_group = ct; ct.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor'); a = ct.nodes.new('CompositorNodeRLayers'); b = ct.nodes.new('NodeGroupOutput'); gl = ct.nodes.new('CompositorNodeGlare')
    for nm, val in (('Type', 'Bloom'), ('Quality', 'High'), ('Threshold', 2.2), ('Smoothness', .5), ('Strength', .32 * look['bloom']), ('Size', .55), ('Saturation', 1.)):
        if nm in gl.inputs:
            try: gl.inputs[nm].default_value = val
            except (TypeError, ValueError): print('GLARE', nm, 'not set')
    ct.links.new(a.outputs['Image'], gl.inputs['Image']); ct.links.new(gl.outputs[0], b.inputs[0]); r.use_compositing = True
    stuff = max(set(F['stuff']), key=F['stuff'].count); ev = M.events(P, K, cam, [g_ for g_ in groups], near, roof, stuff); ev['ev'] += said_start + [dict(t=round(t0_ + .15, 4), k='word_hit', w=.6, n=len(ft_), d=round(.045 * (len(ft_) - 1) / .8, 3)) for t0_, w_, ft_, _ in said] + [dict(t=round(t0_ + sp_ - .01, 4), k='word_out', w=.4, n=len(ft_), d=round(.04 * len(ft_), 3)) for t0_, w_, ft_, sp_ in said] + ([dict(t=round(float(a_), 4), k='letter', w=round(float(w_), 3), n=i_, pan=round(-.5 + i_ / max(1, len(groups[-1][1]['t1']) - 1), 2)) for i_, (a_, w_) in enumerate(zip(groups[-1][1]['t1'], groups[-1][1]['w']))] + [dict(t=round(K.t['rewind'] + .14, 4), k='letters_home', w=.6, n=len(groups[-1][1]['t1']), d=round(.055 * len(groups[-1][1]['t1']), 3))] if groups[-1][0] == 'title' else []) + crew.ev; ev['ev'].sort(key=lambda e: e['t']); total = sum(len(g_[1]['t1']) for g_ in groups if g_[0] == 'model'); json.dump(ev, open(os.path.join(J['out'], 'events.json'), 'w')); json.dump(dict(stones=total, parts=len(body), cell=cell, D=D, lo=lo.tolist(), hi=hi.tolist(), near=[round(float(x), 3) for x in near], pos=np.round(cam.pos, 4).tolist()), open(os.path.join(J['out'], 'stage.json'), 'w')); bpy.data.orphans_purge(do_recursive=True); bpy.ops.wm.save_as_mainfile(filepath=J['scene'], compress=False); tight = np.where(near < .4 * gap_ / D)[0]; print('STONES', total, 'PARTS', len(body), 'NEAREST', round(float(near.min()), 4), 'at', round(float(near.argmin() / f), 2), 's', ('TOO CLOSE ' + ' '.join(f'{x / f:.1f}' for x in tight[::12])) if len(tight) else ''); print('SIZE', 'TRIS', sum(len(x[1]['co']) for x in A))


def render(J):
    bpy.ops.wm.open_mainfile(filepath=J['scene'], load_ui=False); S = bpy.context.scene; r = S.render; out = J['out']; r.resolution_percentage = round(J.get('scale', 100)); S.cycles.samples = J.get('samples', 48); r.use_motion_blur = J.get('blur', True); RE.card()
    import ctypes; c = ctypes.CDLL('ucrtbase' if os.name == 'nt' else None)
    for i in J['frames']:
        f = os.path.join(out, f'{i:05}.jpg')
        if os.path.exists(f): continue
        c.fflush(None); print(f'FRAME {i:05}', flush=True); S.frame_set(i + 1); r.filepath = os.path.join(out, f't{i:05}.jpg'); bpy.ops.render.render(write_still=True); os.replace(r.filepath, f)
    c.fflush(None)


if __name__ == '__main__':
    J = json.load(open(sys.argv[sys.argv.index('--') + 1], encoding='utf-8')); dict(stage=stage, render=render)[J['do']](J); print('MONTAGE3D DONE')
