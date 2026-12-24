"""The photoreal side of a montage: physical sky with a moving sun, a wet stone plaza with grass and hills around it, weathered materials with rounded edges, dust, chips, glints, path tracing. Everything is made here, nothing is downloaded."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math
import bpy, bmesh, numpy as np
from mathutils import Matrix, Vector, noise
from build_3d import lin, node, math_, facts


def geom(t, n, out='Factor'): return node(t, 'ShaderNodeAttribute', attribute_type='GEOMETRY', attribute_name=n).outputs[out]
def layer(t, n): return node(t, 'ShaderNodeAttribute', attribute_type='VIEW_LAYER', attribute_name=n).outputs['Factor']
def rgb(t, f, a, b, how='MIX'):
    x = node(t, 'ShaderNodeMix', data_type='RGBA', blend_type=how); L = t.links.new
    for i, v in ((0, f), (6, a), (7, b)):
        if isinstance(v, (int, float)): x.inputs[i].default_value = v
        elif isinstance(v, tuple): x.inputs[i].default_value = (*v, 1)[:4]
        else: L(v, x.inputs[i])
    return x.outputs[2]
def fbm(t, vec, scale, detail=6, rough=.6, warp=0.):
    n = node(t, 'ShaderNodeTexNoise'); n.inputs['Scale'].default_value = scale; n.inputs['Detail'].default_value = detail; n.inputs['Roughness'].default_value = rough; n.inputs['Distortion'].default_value = warp; t.links.new(vec, n.inputs['Vector']); return n.outputs[0]
def span(t, x, a, b, c=0., d=1.):
    m = node(t, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); t.links.new(x, m.inputs['Value'])
    for k, v in zip(('From Min', 'From Max', 'To Min', 'To Max'), (a, b, c, d)): m.inputs[k].default_value = v
    return m.outputs[0]


# ---------------------------------------------------------------- materials
def edges(t, D, b, keep=True, strength=.35, scale=900.):
    """Rounded edges and a fine grain on the normal of a Principled node."""
    L = t.links.new; e = node(t, 'ShaderNodeBevel', samples=4); e.inputs['Radius'].default_value = .0011 * D; I = b.inputs['Normal']; g = node(t, 'ShaderNodeNewGeometry'); u = node(t, 'ShaderNodeBump'); u.inputs['Strength'].default_value = strength; u.inputs['Distance'].default_value = .0006 * D; L(fbm(t, g.outputs['Position'], scale / D, 8, .7), u.inputs['Height'])
    if I.is_linked:
        s = I.links[0].from_node; L(I.links[0].from_socket, u.inputs['Normal'])
        if s.type == 'BUMP' and not s.inputs['Normal'].is_linked: L(e.outputs[0], s.inputs['Normal'])
    else: L(e.outputs[0], u.inputs['Normal'])
    L(u.outputs[0], I)


def aged(t, D, colour, amount=1.):
    """Every stone its own tone, broad stains, dirt in the corners."""
    g = node(t, 'ShaderNodeNewGeometry'); w = node(t, 'ShaderNodeTexWhiteNoise', noise_dimensions='3D'); t.links.new(geom(t, 'mo_at', 'Vector'), w.inputs['Vector']); one = math_(t, 'ADD', 1 - .16 * amount, math_(t, 'MULTIPLY', w.outputs['Value'], .26 * amount)); st = span(t, fbm(t, g.outputs['Position'], 9 / D, 9, .68, .6), .34, .66, 1 - .34 * amount, 1.06); a = node(t, 'ShaderNodeAmbientOcclusion', samples=4); a.inputs['Distance'].default_value = .012 * D; dirt = span(t, a.outputs['AO'], .15, .85, 1 - .5 * amount, 1.); k = math_(t, 'MULTIPLY', math_(t, 'MULTIPLY', one, st), dirt); s = node(t, 'ShaderNodeVectorMath', operation='SCALE')
    if isinstance(colour, tuple): s.inputs[0].default_value = colour[:3]
    else: t.links.new(colour, s.inputs[0])
    t.links.new(k, s.inputs['Scale']); return s.outputs[0]


def weather(m, D):
    """An existing Principled material gets the marks of real things."""
    t = m.node_tree; L = t.links.new
    for b in [n for n in t.nodes if n.type == 'BSDF_PRINCIPLED']:
        metal = b.inputs['Metallic'].default_value > .5; c = b.inputs['Base Color']; L(aged(t, D, c.links[0].from_socket if c.is_linked else tuple(c.default_value), .45 if metal else 1.), c); r = b.inputs['Roughness']
        if not r.is_linked: g = node(t, 'ShaderNodeNewGeometry'); v = r.default_value; L(math_(t, 'ADD', max(.04, v - .09), math_(t, 'MULTIPLY', fbm(t, g.outputs['Position'], (70 if metal else 26) / D, 8, .72, .4), .22), True), r)
        edges(t, D, b, strength=.12 if metal else .4)


def raw(t, D):
    """Unpainted: pale cast stone."""
    b = node(t, 'ShaderNodeBsdfPrincipled'); b.inputs['Roughness'].default_value = .82; t.links.new(aged(t, D, (.46, .415, .345), 1.15), b.inputs['Base Color']); edges(t, D, b, strength=.8, scale=520.); return b.outputs[0]


# ---------------------------------------------------------------- the place
def ground(D, z, mid, rad, rings):
    """One surface: plaza of worn slabs with water in the hollows, earth and grass colour further out. rings: (seconds, x, y, strength) of the hits that make the water move."""
    m = bpy.data.materials.new('Ground'); t = m.node_tree; t.nodes.clear(); L = t.links.new; g = node(t, 'ShaderNodeNewGeometry'); q = node(t, 'ShaderNodeVectorMath', operation='SUBTRACT'); L(g.outputs['Position'], q.inputs[0]); q.inputs[1].default_value = (mid[0], mid[1], z); P = q.outputs[0]; r = node(t, 'ShaderNodeVectorMath', operation='LENGTH'); L(P, r.inputs[0]); r = r.outputs['Value']; edge = math_(t, 'ADD', r, math_(t, 'MULTIPLY', fbm(t, P, 18 / D, 6), .22 * rad)); far = span(t, edge, 2.28 * rad, 2.42 * rad)
    k = node(t, 'ShaderNodeTexBrick', offset=.5); L(P, k.inputs['Vector']); k.inputs['Scale'].default_value = 1; k.inputs['Mortar Size'].default_value = .0011 * D; k.inputs['Mortar Smooth'].default_value = .5; k.inputs['Brick Width'].default_value = .085 * D; k.inputs['Row Height'].default_value = .050 * D; k.inputs['Color1'].default_value = (.115, .108, .10, 1); k.inputs['Color2'].default_value = (.185, .172, .155, 1); k.inputs['Mortar'].default_value = (.03, .028, .025, 1)
    big = fbm(t, P, 5.5 / D, 5, .55); fine = fbm(t, P, 420 / D, 10, .72); mid_ = fbm(t, P, 60 / D, 8, .65); height = math_(t, 'ADD', math_(t, 'MULTIPLY', big, .9), math_(t, 'ADD', math_(t, 'MULTIPLY', mid_, .10), math_(t, 'MULTIPLY', k.outputs['Fac'], -.10))); pool = math_(t, 'MULTIPLY', span(t, height, .415, .455, 1., 0.), math_(t, 'SUBTRACT', 1., far)); damp = span(t, height, .42, .62, 1., 0.)
    slab = rgb(t, 1., k.outputs['Color'], rgb(t, mid_, (.62, .60, .58), (1.25, 1.2, 1.12)), 'MULTIPLY'); slab = rgb(t, math_(t, 'MULTIPLY', damp, .62), slab, (.022, .021, .02)); earth = rgb(t, mid_, (.030, .036, .012), (.085, .088, .034)); earth = rgb(t, span(t, fbm(t, P, 2.2 / D, 5), .4, .65), earth, (.13, .105, .045)); col = rgb(t, far, slab, earth); b = node(t, 'ShaderNodeBsdfPrincipled'); L(rgb(t, math_(t, 'MULTIPLY', pool, .8), col, (.008, .0085, .009)), b.inputs['Base Color'])
    L(math_(t, 'ADD', math_(t, 'MULTIPLY', math_(t, 'SUBTRACT', 1., pool), math_(t, 'ADD', math_(t, 'MULTIPLY', math_(t, 'SUBTRACT', 1., math_(t, 'MULTIPLY', damp, .55)), .55), math_(t, 'MULTIPLY', fine, .28))), .018, True), b.inputs['Roughness'])
    u = node(t, 'ShaderNodeBump'); u.inputs['Distance'].default_value = .0035 * D; u.inputs['Strength'].default_value = .8; L(math_(t, 'MULTIPLY', math_(t, 'SUBTRACT', 1., pool), math_(t, 'ADD', math_(t, 'ADD', math_(t, 'MULTIPLY', fine, .16), math_(t, 'MULTIPLY', mid_, .45)), math_(t, 'MULTIPLY', k.outputs['Fac'], -.65))), u.inputs['Height'])
    now = layer(t, 'mo_now'); wave = None; sp = node(t, 'ShaderNodeSeparateXYZ'); L(g.outputs['Position'], sp.inputs[0]); c = .42 * D
    for t0, x, y, s in rings:                                # circles that run out over the water
        d = node(t, 'ShaderNodeCombineXYZ'); L(math_(t, 'SUBTRACT', sp.outputs[0], float(x)), d.inputs[0]); L(math_(t, 'SUBTRACT', sp.outputs[1], float(y)), d.inputs[1]); l = node(t, 'ShaderNodeVectorMath', operation='LENGTH'); L(d.outputs[0], l.inputs[0]); age = math_(t, 'MAXIMUM', math_(t, 'SUBTRACT', now, float(t0)), 0.); ph = math_(t, 'SUBTRACT', math_(t, 'MULTIPLY', age, c), l.outputs['Value']); env = math_(t, 'MULTIPLY', math_(t, 'MULTIPLY', math_(t, 'GREATER_THAN', ph, 0.), math_(t, 'EXPONENT', math_(t, 'MULTIPLY', ph, -14 / D))), math_(t, 'EXPONENT', math_(t, 'MULTIPLY', age, -1.5))); a = math_(t, 'MULTIPLY', math_(t, 'MULTIPLY', math_(t, 'SINE', math_(t, 'MULTIPLY', ph, 260 / D)), env), s); wave = a if wave is None else math_(t, 'ADD', wave, a)
    if wave is not None: w = node(t, 'ShaderNodeBump'); w.inputs['Distance'].default_value = .0009 * D; w.inputs['Strength'].default_value = 1.; L(math_(t, 'MULTIPLY', wave, pool), w.inputs['Height']); L(u.outputs[0], w.inputs['Normal']); L(w.outputs[0], b.inputs['Normal'])
    else: L(u.outputs[0], b.inputs['Normal'])
    o = node(t, 'ShaderNodeOutputMaterial'); L(hazy(t, b.outputs[0], D), o.inputs[0]); k = 70 * D; me = bpy.data.meshes.new('Ground'); me.from_pydata([(mid[0] - k, mid[1] - k, z), (mid[0] + k, mid[1] - k, z), (mid[0] + k, mid[1] + k, z), (mid[0] - k, mid[1] + k, z)], [], [(0, 1, 2, 3)]); me.materials.append(m); return bpy.data.objects.new('Ground', me)


def hazy(t, s, D, near=75.):
    """Far things fade into the colour of the sky above the horizon, warmer on the side of the sun."""
    L = t.links.new; c = node(t, 'ShaderNodeCameraData'); lp = node(t, 'ShaderNodeLightPath'); f = math_(t, 'MULTIPLY', math_(t, 'SUBTRACT', 1., math_(t, 'EXPONENT', math_(t, 'DIVIDE', c.outputs['View Distance'], -near * D))), lp.outputs['Is Camera Ray']); g = node(t, 'ShaderNodeNewGeometry'); q = node(t, 'ShaderNodeSeparateXYZ'); L(g.outputs['Incoming'], q.inputs[0]); d = math_(t, 'MULTIPLY', math_(t, 'ADD', math_(t, 'MULTIPLY', q.outputs[0], layer(t, 'mo_sx')), math_(t, 'MULTIPLY', q.outputs[1], layer(t, 'mo_sy'))), -1.); C = []
    for i in range(2):
        k = node(t, 'ShaderNodeCombineColor'); [L(layer(t, f'mo_h{i}{a}'), k.inputs[a]) for a in range(3)]; C.append(k.outputs[0])
    e = node(t, 'ShaderNodeEmission'); L(rgb(t, span(t, d, -.6, .95), C[1], C[0]), e.inputs[0]); x = node(t, 'ShaderNodeMixShader'); L(f, x.inputs[0]); L(s, x.inputs[1]); L(e.outputs[0], x.inputs[2]); return x.outputs[0]


def hills(D, z, mid, seed):
    A = 420; Z = 46; R = np.geomspace(9 * D, 52 * D, Z); V = []; off = Vector((seed * 7.3, seed * 3.1, 0))
    for i, r in enumerate(R):
        for a in range(A): q = 2 * math.pi * a / A; x, y = r * math.cos(q), r * math.sin(q); p = Vector((x, y, 0)) / (11 * D) + off; h = noise.ridged_multi_fractal(p, 1., 2.1, 7, 1., 2.) * .55 + noise.fractal(p * .5, 1., 2., 4) * .5; V.append((mid[0] + x, mid[1] + y, z - .004 * D + max(0, h) * D * 3.6 * min(1, (i / 17) ** 1.7)))
    F = [(i * A + a, i * A + (a + 1) % A, (i + 1) * A + (a + 1) % A, (i + 1) * A + a) for i in range(Z - 1) for a in range(A)]; me = bpy.data.meshes.new('Hills'); me.from_pydata(V, [], F); me.shade_smooth(); m = bpy.data.materials.new('Hills'); t = m.node_tree; b = next(n for n in t.nodes if n.type == 'BSDF_PRINCIPLED'); g = node(t, 'ShaderNodeNewGeometry'); s = node(t, 'ShaderNodeSeparateXYZ'); t.links.new(g.outputs['Normal'], s.inputs[0]); n = fbm(t, g.outputs['Position'], 3 / D, 12, .7); ps = node(t, 'ShaderNodeSeparateXYZ'); t.links.new(g.outputs['Position'], ps.inputs[0]); rock = rgb(t, span(t, math_(t, 'ADD', s.outputs[2], math_(t, 'MULTIPLY', n, .35)), .95, 1.14), (.085, .078, .066), (.030, .046, .018)); t.links.new(rgb(t, span(t, math_(t, 'ADD', ps.outputs[2], math_(t, 'MULTIPLY', n, .5 * D)), z + .15 * D, z + .75 * D), (.085, .088, .036), rock), b.inputs['Base Color']); b.inputs['Roughness'].default_value = .95; b.inputs['Specular IOR Level'].default_value = .08; u = node(t, 'ShaderNodeBump'); u.inputs['Distance'].default_value = .25 * D; u.inputs['Strength'].default_value = .7; t.links.new(n, u.inputs['Height']); t.links.new(u.outputs[0], b.inputs['Normal']); o = t.get_output_node('CYCLES'); t.links.new(hazy(t, b.outputs[0], D), o.inputs[0]); me.materials.append(m); return bpy.data.objects.new('Hills', me)


def grass(D, z, mid, rad, seed, n=260000):
    """Single blades as one mesh, thick near the plaza, thinner further out. Some stand in the joints."""
    R = np.random.default_rng(seed); r = rad * (2.22 + 5.5 * R.random(n) ** 1.9); a = R.random(n) * 2 * np.pi; k = n // 160; r[:k] = rad * R.uniform(1.55, 2.3, k); c = R.normal(size=(n, 2)) * .006 * D; x = mid[0] + r * np.cos(a) + c[:, 0]; y = mid[1] + r * np.sin(a) + c[:, 1]; h = D * R.uniform(.004, .0135, n) * (1 + .7 * np.sin(x / D * 21) * np.sin(y / D * 17)); h[:k] *= .35; w = D * R.uniform(.00022, .00045, n) * (1 + r / rad * .16); q = R.random(n) * 2 * np.pi; lean = h[:, None] * R.normal(size=(n, 2)) * .32; d = np.stack([np.cos(q), np.sin(q)], 1) * w[:, None]; B = np.stack([x, y], 1); V = np.zeros((n, 5, 3), np.float32)
    V[:, 0, :2], V[:, 1, :2], V[:, 2, :2], V[:, 3, :2], V[:, 4, :2] = B - d, B + d, B + d * .7 + lean * .35, B - d * .7 + lean * .35, B + lean; V[:, :2, 2] = z; V[:, 2:4, 2] = (z + h * .55)[:, None]; V[:, 4, 2] = z + h; i = np.arange(n)[:, None] * 5; F = np.concatenate([i + [0, 1, 2], i + [0, 2, 3], i + [3, 2, 4]], 1).reshape(-1, 3); me = bpy.data.meshes.new('Grass'); me.vertices.add(n * 5); me.vertices.foreach_set('co', V.ravel()); me.loops.add(len(F) * 3); me.loops.foreach_set('vertex_index', F.astype(np.int32).ravel()); me.polygons.add(len(F)); me.polygons.foreach_set('loop_start', (np.arange(len(F)) * 3).astype(np.int32)); me.update(calc_edges=True); s = me.attributes.new('tone', 'FLOAT', 'POINT'); s.data.foreach_set('value', np.repeat(R.random(n), 5).astype(np.float32))
    m = bpy.data.materials.new('Grass'); t = m.node_tree; b = next(x for x in t.nodes if x.type == 'BSDF_PRINCIPLED'); f = geom(t, 'tone'); c = rgb(t, f, (.045, .072, .016), (.20, .17, .06)); t.links.new(c, b.inputs['Base Color']); b.inputs['Roughness'].default_value = .6; b.inputs['Specular IOR Level'].default_value = .08; tr = node(t, 'ShaderNodeBsdfTranslucent'); t.links.new(c, tr.inputs[0]); x = node(t, 'ShaderNodeMixShader'); x.inputs[0].default_value = .4; t.links.new(b.outputs[0], x.inputs[1]); t.links.new(tr.outputs[0], x.inputs[2]); t.links.new(x.outputs[0], t.get_output_node('CYCLES').inputs[0]); me.materials.append(m); return bpy.data.objects.new('Grass', me)


def trees(D, z, mid, rad, seed, n=3200):
    """Woods at the edge of the field: crowns of a few lumps each, small enough for a far view."""
    R = np.random.default_rng(seed + 4); b = bmesh.new(); bmesh.ops.create_icosphere(b, subdivisions=2, radius=1); b.verts.ensure_lookup_table(); S = np.array([v.co[:] for v in b.verts]); F = np.array([[v.index for v in f.verts] for f in b.faces]); b.free(); a = R.random(n) * 2 * np.pi; r = D * (3.6 + 7.5 * R.random(n) ** .8); a += .10 * np.sin(a * 9 + r / D * 2.1); keep = np.sin(a * 5 + 1.3 * np.sin(r / D * 1.4)) + .8 * np.sin(a * 13 + r / D) + (r / D - 5.5) * .35 > R.uniform(-.5, .7, n); a, r = a[keep], r[keep]; V = []
    for q, w in zip(a, r):
        h = D * R.uniform(.10, .24); slim = R.uniform(.28, .5); x, y = mid[0] + w * math.cos(q), mid[1] + w * math.sin(q)
        for k in range(3): s = S * (1 + .30 * np.sin(S @ R.normal(size=(3, 3)) * 3.4).mean(1))[:, None]; f = (.62, .5, .34)[k]; V.append(s * [h * slim * f * 1.5, h * slim * f * 1.5, h * f * .72] + [x + h * .12 * R.normal(), y + h * .12 * R.normal(), z + h * (.34, .62, .86)[k]])
    m_ = len(V); me = bpy.data.meshes.new('Trees'); me.from_pydata(np.concatenate(V).tolist(), [], (F[None] + np.arange(m_)[:, None, None] * len(S)).reshape(-1, 3).tolist()); m = bpy.data.materials.new('Trees'); t = m.node_tree; p = next(x for x in t.nodes if x.type == 'BSDF_PRINCIPLED'); g = node(t, 'ShaderNodeNewGeometry'); n_ = fbm(t, g.outputs['Position'], 260 / D, 5, .75); t.links.new(rgb(t, n_, rgb(t, g.outputs['Random Per Island'], (.012, .024, .008), (.040, .050, .014)), (.075, .085, .028)), p.inputs['Base Color']); p.inputs['Roughness'].default_value = .9; p.inputs['Specular IOR Level'].default_value = .08; u = node(t, 'ShaderNodeBump'); u.inputs['Distance'].default_value = .012 * D; t.links.new(n_, u.inputs['Height']); t.links.new(u.outputs[0], p.inputs['Normal']); t.links.new(hazy(t, p.outputs[0], D), t.get_output_node('CYCLES').inputs[0]); me.materials.append(m); return bpy.data.objects.new('Trees', me)


def pebbles(D, z, mid, rad, seed, n=2600):
    R = np.random.default_rng(seed + 1); b = bmesh.new(); bmesh.ops.create_icosphere(b, subdivisions=2, radius=1); b.verts.ensure_lookup_table(); S = np.array([v.co[:] for v in b.verts]); F = np.array([[v.index for v in f.verts] for f in b.faces]); b.free(); r = rad * R.uniform(1.25, 3.2, n); a = R.random(n) * 2 * np.pi; s = D * R.uniform(.0004, .0022, n) * R.random(n) ** .8; V = []
    for i in range(n): q = S * (1 + .22 * np.sin(S @ R.normal(size=(3, 3)) * 2.2).mean(1))[:, None] * [1, R.uniform(.6, 1), R.uniform(.35, .7)]; c, d = math.cos(a[i] * 5), math.sin(a[i] * 5); q = q @ np.array([[c, d, 0], [-d, c, 0], [0, 0, 1]]); V.append(q * s[i] + [mid[0] + r[i] * math.cos(a[i]), mid[1] + r[i] * math.sin(a[i]), z + s[i] * .25])
    me = bpy.data.meshes.new('Pebbles'); me.from_pydata(np.concatenate(V).tolist(), [], (F[None] + np.arange(n)[:, None, None] * len(S)).reshape(-1, 3).tolist()); me.shade_smooth(); m = bpy.data.materials.new('Pebbles'); t = m.node_tree; p = next(x for x in t.nodes if x.type == 'BSDF_PRINCIPLED'); g = node(t, 'ShaderNodeNewGeometry'); t.links.new(rgb(t, g.outputs['Random Per Island'], (.07, .065, .06), (.26, .235, .20)), p.inputs['Base Color']); p.inputs['Roughness'].default_value = .7; me.materials.append(m); return bpy.data.objects.new('Pebbles', me)


def sky(S, K, keys, look, f0, f1, T, go, soft):
    """Physical sky. The sun runs from f0 to f1 (azimuth, elevation in degrees) with `go` (0 to 1 for every frame): shadows sweep, colours turn. Exposure follows like a camera would."""
    w = bpy.data.worlds.new('Sky'); S.world = w; t = w.node_tree; t.nodes.clear(); L = t.links.new; g = node(t, 'ShaderNodeTexCoord'); z = node(t, 'ShaderNodeSeparateXYZ'); L(g.outputs['Generated'], z.inputs[0]); up = math_(t, 'MAXIMUM', z.outputs[2], .006); s = node(t, 'ShaderNodeTexSky', name='Sky', sky_type='MULTIPLE_SCATTERING'); s.sun_disc = True; s.sun_size = math.radians(.9); s.sun_intensity = look.get('sun', 1.); s.altitude = 400; s.air_density = 1.; s.aerosol_density = 1.6; s.ozone_density = 1.4
    d = math_(t, 'ADD', up, .10); h = node(t, 'ShaderNodeCombineXYZ'); L(math_(t, 'DIVIDE', z.outputs[0], d), h.inputs[0]); L(math_(t, 'DIVIDE', z.outputs[1], d), h.inputs[1]); L(math_(t, 'MULTIPLY', layer(t, 'mo_now'), .012), h.inputs[2]); st = node(t, 'ShaderNodeMapping'); st.inputs['Scale'].default_value = (.55, 1.5, 1); st.inputs['Rotation'].default_value = (0, 0, .5); L(h.outputs[0], st.inputs[0]); c = span(t, fbm(t, st.outputs[0], .85, 12, .62, .7), .50, .80); c = math_(t, 'MULTIPLY', c, span(t, z.outputs[2], .015, .16)); lit = rgb(t, 1., s.outputs[0], (1.55, 1.38, 1.28), 'MULTIPLY'); lp = node(t, 'ShaderNodeLightPath'); mix = rgb(t, math_(t, 'MULTIPLY', c, math_(t, 'MULTIPLY', lp.outputs['Is Camera Ray'], .9)), s.outputs[0], lit); b = node(t, 'ShaderNodeBackground'); L(mix, b.inputs[0]); b.inputs[1].default_value = .1; L(b.outputs[0], node(t, 'ShaderNodeOutputWorld').inputs[0]); w.cycles.sampling_method = 'MANUAL'; w.cycles.sample_map_resolution = 512
    H = horizon(w, s, f0, f1); n = len(T); az = np.radians(f0[0] + (f1[0] - f0[0]) * go); el = np.radians(f0[1] + (f1[1] - f0[1]) * go); fr = np.arange(n); keys.curve(t, 'nodes["Sky"].sun_rotation', 0, fr, az); keys.curve(t, 'nodes["Sky"].sun_elevation', 0, fr, el); q = np.linspace(0, 1, len(H))
    for i in range(2):
        for c in range(3): S[f'mo_h{i}{c}'] = 0.; keys.curve(S, f'["mo_h{i}{c}"]', 0, fr, np.interp(go, q, H[:, i, c]))
    for nm, x in (('mo_sx', np.sin(az)), ('mo_sy', np.cos(az))): S[nm] = 0.; keys.curve(S, f'["{nm}"]', 0, fr, x)
    return el


def horizon(w, s, f0, f1, steps=7):
    """Colour of the sky just above the horizon, towards the sun and away from it, for steps of the sun's way. Measured in tiny round pictures."""
    import os, tempfile
    T = bpy.data.scenes.new('Look'); T.world = w; c = bpy.data.cameras.new('Look'); o = bpy.data.objects.new('Look', c); T.collection.objects.link(o); T.camera = o; o.rotation_euler = (math.pi / 2, 0, 0); c.type = 'PANO'; c.panorama_type = 'EQUIRECTANGULAR'; T.render.engine = 'CYCLES'; T.cycles.samples = 8; T.cycles.use_denoising = False; T.render.resolution_x, T.render.resolution_y = 144, 72; T.render.resolution_percentage = 100; T.render.image_settings.file_format = 'OPEN_EXR'; T.view_settings.view_transform = 'Standard'; disc = s.sun_disc; s.sun_disc = False; R = []; f = os.path.join(tempfile.gettempdir(), f'look-{os.getpid()}.exr')
    for i in range(steps):
        u = i / (steps - 1); a = math.radians(f0[0] + (f1[0] - f0[0]) * u); s.sun_rotation = a; s.sun_elevation = math.radians(f0[1] + (f1[1] - f0[1]) * u); T.render.filepath = f; bpy.ops.render.render(write_still=True, scene='Look'); im = bpy.data.images.load(f); X = np.array(im.pixels[:], np.float32).reshape(72, 144, 4)[..., :3]; bpy.data.images.remove(im); os.remove(f)
        row = X[37:39].mean(0); az = (np.arange(144) + .5) / 144 * 2 * np.pi - np.pi; d = np.cos(az - a); R.append([row[d > .80].mean(0), row[d < -.5].mean(0)]); print('HORIZON', round(u, 2), np.round(R[-1], 2).tolist())
    s.sun_disc = disc; bpy.data.objects.remove(o); bpy.data.scenes.remove(T); return np.array(R)


# ---------------------------------------------------------------- small things that fly
class Tree:
    def __init__(s, name):
        s.g = g = bpy.data.node_groups.new(name, 'GeometryNodeTree'); g.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry'); g.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry'); s.L = g.links.new; s.i, s.o = g.nodes.new('NodeGroupInput'), g.nodes.new('NodeGroupOutput'); s.T = node(g, 'GeometryNodeInputSceneTime').outputs['Seconds']; s.p = node(g, 'GeometryNodeInputPosition').outputs[0]
    def attr(s, n): a = node(s.g, 'GeometryNodeInputNamedAttribute', data_type='FLOAT_VECTOR'); a.inputs['Name'].default_value = n; return next(x for x in a.outputs if x.enabled and x.name == 'Attribute')
    def f(s, op, a, b=None, c=False): return math_(s.g, op, a, b, c)
    def v(s, op, a, b=None, k=None):
        n = node(s.g, 'ShaderNodeVectorMath', operation=op); s.L(a, n.inputs[0])
        if b is not None: s.L(b, n.inputs[1])
        if k is not None: s.L(k, n.inputs['Scale']) if not isinstance(k, (int, float)) else setattr(n.inputs['Scale'], 'default_value', k)
        return n.outputs['Vector']
    def xyz(s, a): x = node(s.g, 'ShaderNodeSeparateXYZ'); s.L(a, x.inputs[0]); return x.outputs
    def vec(s, *q):
        x = node(s.g, 'ShaderNodeCombineXYZ'); [s.L(a, x.inputs[i]) if not isinstance(a, (int, float)) else setattr(x.inputs[i], 'default_value', a) for i, a in enumerate(q)]; return x.outputs[0]
    def end(s, new, store=None):
        p = node(s.g, 'GeometryNodeSetPosition'); s.L(s.i.outputs[0], p.inputs['Geometry']); s.L(new, p.inputs['Position']); g = p.outputs[0]
        if store: a = node(s.g, 'GeometryNodeStoreNamedAttribute', data_type='FLOAT', domain='POINT'); a.inputs['Name'].default_value = store[0]; s.L(g, a.inputs['Geometry']); s.L(store[1], next(x for x in a.inputs if x.enabled and x.name == 'Value')); g = a.outputs[0]
        s.L(g, s.o.inputs[0]); return s.g


def points(name, X, shape, faces, mats, group):
    """X: dict of arrays (n, 3) named pt_*. The shape is copied for each with its own size."""
    n = len(X['pt_at']); me = bpy.data.meshes.new(name); k = len(shape[0]); V = (X['pt_at'][:, None] + shape * 1.).reshape(-1, 3); F = (np.asarray(faces)[None] + np.arange(n)[:, None, None] * k).reshape(-1, len(faces[0])); me.from_pydata(V.tolist(), [], F.tolist()); me.shade_smooth() if k > 8 else None
    for a, v in X.items(): me.attributes.new(a, 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', np.repeat(np.asarray(v, np.float32), k, 0).ravel())
    me.materials.append(mats); o = bpy.data.objects.new(name, me); o.modifiers.new(name, 'NODES').node_group = group; return o


def chips(name, E, D, zg, fps, mat):
    """E: rows of (start, life, x y z, vx vy vz, size, pull). They fall, hit the ground, hop once and shrink away."""
    E = np.asarray(E, float); n = len(E); R = np.random.default_rng(n); q = np.array([[1, 1, 1], [-1, -1, 1], [-1, 1, -1], [1, -1, -1]], float); sh = q[None] * E[:, 8][:, None, None] * R.uniform(.5, 1.3, (n, 1, 3)); s = Tree(name); f = s.f; a = s.xyz(s.attr('pt_t')); d = f('SUBTRACT', f('SUBTRACT', s.T, 1. / fps), a[0]); u = f('DIVIDE', d, a[1], True); on = f('MULTIPLY', f('GREATER_THAN', d, 0.), f('MULTIPLY', f('LESS_THAN', u, 1.), f('SUBTRACT', 1., f('MULTIPLY', u, f('MULTIPLY', u, u))))); at = s.attr('pt_at'); p = s.xyz(s.v('ADD', at, s.v('SCALE', s.attr('pt_v'), k=f('MULTIPLY', d, f('SUBTRACT', 1., f('MULTIPLY', u, .35)))))); h = f('SUBTRACT', f('SUBTRACT', p[2], f('MULTIPLY', f('MULTIPLY', f('MULTIPLY', d, d), a[2]), 1.1 * D)), zg); bounce = f('MAXIMUM', h, f('MULTIPLY', f('PINGPONG', f('MULTIPLY', h, -.35), .012 * D), f('LESS_THAN', h, 0.))); new = s.v('ADD', s.vec(p[0], p[1], f('ADD', bounce, zg)), s.v('SCALE', s.v('SUBTRACT', s.p, at), k=on)); return points(name, dict(pt_at=E[:, 2:5], pt_v=E[:, 5:8], pt_t=E[:, [0, 1, 9]]), sh, [(0, 1, 2), (0, 3, 1), (0, 2, 3), (1, 3, 2)], mat, s.end(new))


def dust(E, D, fps, colour=(.30, .30, .31)):
    """E: rows of (start, life, x y z, vx vy vz, size). Balls whose rim is invisible: soft from every side."""
    E = np.asarray(E, float); n = len(E); b = bmesh.new(); bmesh.ops.create_icosphere(b, subdivisions=3, radius=1); b.verts.ensure_lookup_table(); V = np.array([v.co[:] for v in b.verts]); F = [[v.index for v in f.verts] for f in b.faces]; b.free(); s = Tree('Dust'); f = s.f; a = s.xyz(s.attr('pt_t')); d = f('SUBTRACT', f('SUBTRACT', s.T, 1. / fps), a[0]); u = f('DIVIDE', d, a[1], True); live = f('MULTIPLY', f('GREATER_THAN', d, 0.), f('LESS_THAN', u, 1.)); at = s.attr('pt_at'); go = f('DIVIDE', f('SUBTRACT', 1., f('EXPONENT', f('MULTIPLY', d, -3.2))), 3.2); k = f('MULTIPLY', f('MULTIPLY', a[2], f('ADD', .30, f('MULTIPLY', f('SQRT', u), 1.25))), live); new = s.v('ADD', s.v('ADD', at, s.v('SCALE', s.attr('pt_v'), k=go)), s.v('SCALE', s.v('SUBTRACT', s.p, at), k=k)); fade = f('MULTIPLY', live, f('POWER', f('SUBTRACT', 1., u), 1.7)); g = s.end(new, ('pt_fade', fade)); m = bpy.data.materials.new('Dust'); t = m.node_tree; t.nodes.clear(); L = t.links.new; w = node(t, 'ShaderNodeLayerWeight'); w.inputs[0].default_value = .5; q = node(t, 'ShaderNodeNewGeometry'); soft = math_(t, 'POWER', math_(t, 'SUBTRACT', 1., w.outputs['Facing']), 2.2); cl = span(t, fbm(t, q.outputs['Position'], 46 / D, 7, .66, .8), .30, .72); al = math_(t, 'MULTIPLY', math_(t, 'MULTIPLY', math_(t, 'MULTIPLY', soft, cl), geom(t, 'pt_fade')), math_(t, 'MULTIPLY', math_(t, 'SUBTRACT', 1., q.outputs['Backfacing']), .62)); df = node(t, 'ShaderNodeBsdfDiffuse'); df.inputs[0].default_value = (*colour, 1); tl = node(t, 'ShaderNodeBsdfTranslucent'); tl.inputs[0].default_value = (*colour, 1); a_ = node(t, 'ShaderNodeMixShader'); a_.inputs[0].default_value = .5; L(df.outputs[0], a_.inputs[1]); L(tl.outputs[0], a_.inputs[2]); x = node(t, 'ShaderNodeMixShader'); L(al, x.inputs[0]); L(node(t, 'ShaderNodeBsdfTransparent').outputs[0], x.inputs[1]); L(a_.outputs[0], x.inputs[2]); L(x.outputs[0], node(t, 'ShaderNodeOutputMaterial').inputs[0]); o = points('Dust', dict(pt_at=E[:, 2:5], pt_v=E[:, 5:8], pt_t=E[:, [0, 1, 8]]), np.repeat(V[None], n, 0), F, m, g); o.visible_shadow = False; o.visible_glossy = False; return o


# ---------------------------------------------------------------- picture
def camera_settings(S, samples=48):
    """Path tracing on the graphics card, cleaned by the denoiser."""
    S.render.engine = 'CYCLES'; c = S.cycles; c.samples = samples; c.use_adaptive_sampling = True; c.adaptive_threshold = .03; c.adaptive_min_samples = 12; c.use_denoising = True; c.denoiser = 'OPENIMAGEDENOISE'; c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'; c.denoising_prefilter = 'FAST'; c.denoising_use_gpu = True; c.max_bounces = 7; c.diffuse_bounces = 3; c.glossy_bounces = 4; c.transmission_bounces = 6; c.transparent_max_bounces = 48; c.sample_clamp_indirect = 6; c.caustics_reflective = c.caustics_refractive = False; c.use_light_tree = False;                                 # with it some pictures get no light at all (Blender 5.2)
    c = S.cycles; S.render.motion_blur_position = 'CENTER'; S.render.use_persistent_data = True


def card():
    """Turns the graphics card on for this run. Says which one, or that the processor has to do it."""
    p = bpy.context.preferences.addons['cycles'].preferences
    for k in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'):
        try: p.compute_device_type = k
        except TypeError: continue
        p.get_devices(); D = [d for d in p.devices if d.type == k]
        if D:
            for d in p.devices: d.use = d.type == k
            bpy.context.scene.cycles.device = 'GPU'; print('CARD', k, D[0].name); return True
    bpy.context.scene.cycles.device = 'CPU'; print('CARD none, the processor renders'); return False
