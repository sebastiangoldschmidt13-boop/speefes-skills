"""The Blender side of a build film, in the background, no window. build_film.py starts it with a job file:

scan    open a model read only, turn everything visible into plain parts, measure them, save parts.blend and parts.json in the work folder
stage   parts.blend and the movement from build_plan.py become scene.blend: clay, wire, paint wipes, lamps, floor, camera, all keyed
render  pictures (NNNNN.jpg) and the mask of the held part (NNNNN.png) of the frames in the job
views   the finished model from eight sides, to choose the camera angle
The owner's file is only read. Nothing is ever saved over it.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, math, os, sys
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy, numpy as np
from mathutils import Matrix, Vector
lin = lambda h: [((v / 255 + .055) / 1.055) ** 2.4 if v > 10 else v / 255 / 12.92 for v in bytes.fromhex(h.lstrip('#'))]
hexa = lambda c: '#' + ''.join('%02x' % round(255 * min(1, max(0, 12.92 * v if v < .0031308 else 1.055 * v ** (1 / 2.4) - .055))) for v in c[:3])


# ---------------------------------------------------------------- scan
def load(f):
    e = os.path.splitext(f)[1].lower(); bpy.ops.wm.read_factory_settings(use_empty=True)
    if e == '.blend': bpy.ops.wm.open_mainfile(filepath=f, load_ui=False)
    elif e in ('.glb', '.gltf'): bpy.ops.import_scene.gltf(filepath=f)
    elif e == '.fbx':
        try: bpy.ops.wm.fbx_import(filepath=f)
        except RuntimeError: bpy.ops.import_scene.fbx(filepath=f)                # the older reader takes some files the new one refuses
    elif e == '.obj': bpy.ops.wm.obj_import(filepath=f)
    elif e == '.stl': bpy.ops.wm.stl_import(filepath=f)
    elif e == '.ply': bpy.ops.wm.ply_import(filepath=f)
    else: raise ValueError(f'{e}: use .blend, .glb, .gltf, .fbx, .obj, .stl or .ply')


def freeze(m):
    """Material values that a rig drives stay as they look now."""
    t = m.node_tree
    if not t or not t.animation_data: return
    ev = m.evaluated_get(bpy.context.evaluated_depsgraph_get()).node_tree
    for d in list(t.animation_data.drivers):
        try:
            v = ev.path_resolve(d.data_path); o = d.data_path.rsplit('.', 1); w = t.path_resolve(o[0]); setattr(w, o[1], v if not hasattr(v, '__len__') else tuple(v))
        except (ValueError, AttributeError, TypeError, IndexError): pass
    t.animation_data_clear()


def facts(m):
    """What a material looks like and what it would sound like."""
    r = dict(name=m.name, color=hexa(m.diffuse_color), luma=.2126 * m.diffuse_color[0] + .7152 * m.diffuse_color[1] + .0722 * m.diffuse_color[2], glow=False, clear=False); w = m.name.lower(); metal = m.metallic; rough = m.roughness
    for n in (m.node_tree.nodes if m.node_tree else []):
        if n.type == 'BSDF_PRINCIPLED':
            I = n.inputs; c = I['Base Color']; metal = I['Metallic'].default_value; rough = I['Roughness'].default_value
            if not c.is_linked: v = c.default_value; r.update(color=hexa(v), luma=.2126 * v[0] + .7152 * v[1] + .0722 * v[2])
            r['clear'] |= I['Transmission Weight'].default_value > .4 or (not I['Alpha'].is_linked and I['Alpha'].default_value < .6); e = I['Emission Strength']; r['glow'] |= (e.is_linked or e.default_value > .05) and (I['Emission Color'].is_linked or max(I['Emission Color'].default_value[:3]) > .02)
            if r['glow'] and not I['Emission Color'].is_linked and r['luma'] < .1: r['color'] = hexa(I['Emission Color'].default_value)
        elif n.type == 'EMISSION' and n.outputs[0].is_linked: r['glow'] = True; r['color'] = hexa(n.inputs['Color'].default_value) if not n.inputs['Color'].is_linked else r['color']
        elif n.type in ('BSDF_GLASS', 'BSDF_TRANSPARENT') and n.outputs[0].is_linked: r['clear'] = r['clear'] or n.type == 'BSDF_GLASS'
    has = lambda *k: any(q in w for q in k); r['stuff'] = 'glass' if r['clear'] or has('glass', 'lens', 'window') else 'rubber' if has('rubber', 'tyre', 'tire', 'fabric', 'cloth', 'leather', 'seat') else 'metal' if metal > .5 or has('metal', 'steel', 'chrome', 'alu', 'iron', 'gold', 'brass') else 'wood' if has('wood', 'plank', 'log', 'bark') else 'stone' if has('stone', 'rock', 'brick', 'concrete', 'marble') else 'plastic'
    r['kind'] = 'lights' if r['glow'] else 'glass' if r['stuff'] == 'glass' else 'rubber' if r['stuff'] == 'rubber' else 'metal' if r['stuff'] == 'metal' and not has('paint', 'body') else 'accent' if _sat(r['color']) > .55 and r['luma'] > .03 else 'dark' if r['luma'] < .03 and not has('paint', 'body') else 'paint'; return r


def _sat(h): c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]; return 0 if max(c) == 0 else (max(c) - min(c)) / max(c)


def islands(me):
    """Number of the loose piece for every face."""
    n = len(me.vertices); E = np.empty(len(me.edges) * 2, np.int64); me.edges.foreach_get('vertices', E); E = E.reshape(-1, 2); co = np.empty(n * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(-1, 3); q = max(1e-6, float(np.ptp(co, 0).max()) * 1e-5); _, same = np.unique(np.round(co / q).astype(np.int64), axis=0, return_inverse=True); same = same.reshape(-1); E = same[E]; k = same.max() + 1; p = np.arange(k)      # vertices split by a file format count as one
    while True:                                                                  # the lowest number spreads along the edges
        m = np.minimum(p[E[:, 0]], p[E[:, 1]]); q = p.copy(); np.minimum.at(q, E[:, 0], m); np.minimum.at(q, E[:, 1], m); q = q[q]
        if np.array_equal(q, p): break
        p = q
    s = np.empty(len(me.polygons), np.int64); me.polygons.foreach_get('loop_start', s); v = np.empty(len(me.loops), np.int64); me.loops.foreach_get('vertex_index', v); return np.unique(p[same[v[s]]], return_inverse=True)[1].reshape(-1)


def subset(me, mask, name):
    import bmesh
    b = bmesh.new(); b.from_mesh(me); b.faces.ensure_lookup_table(); bmesh.ops.delete(b, geom=[f for f, k in zip(b.faces, mask) if not k], context='FACES'); r = me.copy(); r.name = name; b.to_mesh(r); b.free(); return r


def slices(me, want):
    """One welded mesh, cut into blocks by planes, always through the longest block."""
    import bmesh
    b = bmesh.new(); b.from_mesh(me); B = [b]; box = lambda q: np.array([v.co[:] for v in q.verts])
    while len(B) < want:
        S = [np.ptp(box(q), 0).max() for q in B]; k = int(np.argmax(S)); q = B[k]; c = box(q); a = int(np.argmax(np.ptp(c, 0))); at = (c[:, a].min() + c[:, a].max()) / 2; no = [0, 0, 0]; no[a] = 1; co = [0, 0, 0]; co[a] = at; h = []
        for s in (True, False): x = q.copy(); bmesh.ops.bisect_plane(x, geom=x.verts[:] + x.edges[:] + x.faces[:], plane_co=co, plane_no=no, clear_inner=s, clear_outer=not s); (h.append(x) if len(x.faces) else x.free())
        if len(h) < 2: [x.free() for x in h]; break
        B.pop(k).free(); B += h
    R = []
    for i, q in enumerate(B): m = me.copy(); m.name = f'block_{i + 1:02}'; q.to_mesh(m); q.free(); R.append(m)
    return R


def scan(J):
    load(J['model']); S = bpy.context.scene; view = S.view_settings.view_transform if J['model'].lower().endswith('.blend') else ''; [freeze(m) for m in bpy.data.materials]; bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); raw = []; seen = {}; same = set()
    for q in dg.object_instances:
        o = q.object; r = o.original
        if o.type not in ('MESH', 'CURVE', 'SURFACE', 'FONT', 'META') or r.hide_render or (q.is_instance and q.parent and q.parent.original.hide_render) or r.display_type in ('WIRE', 'BOUNDS'): continue
        k = (r.name, tuple(round(v, 5) for w in q.matrix_world for v in w))             # a curve comes twice: as itself and as the mesh made from it
        if k in same: continue
        same.add(k)
        try: me = bpy.data.meshes.new_from_object(o, preserve_all_data_layers=True, depsgraph=dg)
        except RuntimeError: continue
        if not len(me.polygons): continue
        M = q.matrix_world.copy(); me.transform(M); M.determinant() < 0 and me.flip_normals(); n = r.name; seen[n] = seen.get(n, 0) + 1; raw.append((n if seen[n] == 1 else f'{n}#{seen[n]}', me))
    if not raw: raise ValueError('nothing visible in this file: no mesh, curve or text that renders')
    for o in list(bpy.data.objects): bpy.data.objects.remove(o)
    for c in list(bpy.data.collections): bpy.data.collections.remove(c)
    for w in list(bpy.data.scenes)[1:]: bpy.data.scenes.remove(w)
    whole = None; note = ''; split = J.get('split', 'auto'); few = sum(len(m.polygons) for _, m in raw)
    if split == 'loose' or split == 'auto' and len(raw) < 8:
        R = []
        for n, me in raw:
            I = islands(me); k = I.max() + 1; note = f'split {len(raw)} objects into loose pieces' if k > 1 else note
            if k == 1: R.append((n, me)); continue
            C = np.empty(len(me.polygons) * 3, np.float32); me.polygons.foreach_get('center', C); C = C.reshape(-1, 3); size = np.array([np.linalg.norm(np.ptp(C[I == j], 0)) for j in range(min(k, 4000))]); top = np.argsort(-size)[:J.get('most_pieces', 400)]; mid = np.array([C[I == j].mean(0) for j in top]); own = {j: a for a, j in enumerate(top)}
            for j in range(k):                                                   # crumbs stay with the nearest big piece
                if j not in own: own[j] = int(np.argmin(np.linalg.norm(mid - C[I == j].mean(0), axis=1)))
            G = np.array([own[j] for j in range(k)])[I]; R += [(f'{n}_piece_{a + 1:03}', subset(me, G == a, f'{n}_{a}')) for a in range(len(top))]
        raw = R
    if split == 'slices' or split == 'auto' and len(raw) == 1:
        n, me = raw[0]; whole = me; raw = [(f'{n}_{m.name}', m) for m in slices(me.copy(), J.get('blocks', 18))]; note = f'one welded mesh: cut into {len(raw)} blocks for the build, whole again from the last snap on'
    parts = []; mats = {}; C = S.collection
    for i, (n, me) in enumerate(raw):
        v = np.empty(len(me.vertices) * 3, np.float32); me.vertices.foreach_get('co', v); v = v.reshape(-1, 3); lo, hi = v.min(0), v.max(0); at = (lo + hi) / 2; me.transform(Matrix.Translation(-Vector(at.tolist()))); o = bpy.data.objects.new(f'P{i:04}', me); C.objects.link(o); o.location = at.tolist()
        if not me.materials or all(m is None for m in me.materials): me.materials.clear(); g = bpy.data.materials.get('plain') or bpy.data.materials.new('plain'); g.diffuse_color = (.6, .6, .6, 1); me.materials.append(g)
        a = np.empty(len(me.polygons), np.float32); me.polygons.foreach_get('area', a); mi = np.empty(len(me.polygons), np.int32); me.polygons.foreach_get('material_index', mi); A = {}
        for k in np.unique(mi): m = me.materials[min(int(k), len(me.materials) - 1)]; m and A.__setitem__(m.name, round(float(a[mi == k].sum()), 6))
        for m in A: mats.setdefault(m, facts(bpy.data.materials[m]))
        first = max(A, key=A.get) if A else 'plain'; parts.append(dict(name=n, at=at.tolist(), lo=lo.tolist(), hi=hi.tolist(), size=(hi - lo).tolist(), diag=float(np.linalg.norm(hi - lo)), faces=len(me.polygons), mats=A, stuff=mats.get(first, {}).get('stuff', 'plastic')))
    med = np.median([p['diag'] for p in parts]); D = [p['diag'] for p in parts]
    for i, p in enumerate(parts):                                                # a floor or a backdrop is no part of the thing
        s = sorted(p['size']); others = [q for q in range(len(parts)) if q != i]
        if others and s[0] < .012 * s[2] and s[1] > 1.9 * max(D[q] for q in others) / 1.42 and p['at'][2] <= min(parts[q]['at'][2] for q in others) + .05 * p['diag']: p['stage'] = True
    bpy.context.view_layer.update(); dg = bpy.context.evaluated_depsgraph_get(); rng = np.random.default_rng(1); real = [p for p in parts if not p.get('stage')]; far = 4 * max(np.ptp([p['lo'] for p in real] + [p['hi'] for p in real], 0)); dirs = [Vector((math.cos(a) * math.cos(e), math.sin(a) * math.cos(e), math.sin(e))) for e in (.12, .6, 1.2) for a in np.arange(0, 6.28, 1.05)]
    hides = []
    for i, p in enumerate(parts):                                                # how much of it is seen from outside, and what stands in the way
        me = bpy.data.objects[f'P{i:04}'].data; k = rng.integers(0, len(me.vertices), 14); hit = 0; way = {}; hides.append(way)
        for a in k:
            v = me.vertices[int(a)]; w = Vector(p['at']) + v.co
            for d in dirs:
                if v.normal.dot(d) < -.2: continue
                r = S.ray_cast(dg, w + d * p['diag'] * .004 + v.normal * p['diag'] * .002, d, distance=far); hit += not r[0]
                if r[0] and r[4].name != f'P{i:04}': way[r[4].name] = way.get(r[4].name, 0) + 1
        p['see'] = round(hit / (len(k) * len(dirs)), 3)
    deep = [w for w, p in zip(hides, parts) if p['see'] < .3]; total = max(1, sum(sum(w.values()) for w in deep))      # only what really lies inside counts: a base that stands under something covers nothing
    for i, p in enumerate(parts): p['hides'] = round(sum(w.get(f'P{i:04}', 0) for w in deep) / total, 4)
    if whole is not None: o = bpy.data.objects.new('WHOLE', whole); C.objects.link(o)
    for m in bpy.data.materials: m.use_fake_user = False
    parts[0]['matinfo'] = list(mats.values()); bpy.data.orphans_purge(do_recursive=True); out = J['out']; bpy.ops.file.pack_all(); bpy.ops.wm.save_as_mainfile(filepath=os.path.join(out, 'parts.blend'), copy=True, compress=False); json.dump(dict(model=J['model'], view=view, note=note, whole=whole is not None, parts=parts), open(os.path.join(out, 'parts.json'), 'w', encoding='utf-8'))


# ---------------------------------------------------------------- shared by stage and views
def node(t, k, **s):
    n = t.nodes.new(k)
    for a, b in s.items(): setattr(n, a, b)
    return n


def halo(t, colour):
    """The back colour, brighter behind the model and darker to the edges. The same on wall and floor, so no line shows between them."""
    L = t.links.new; g = node(t, 'ShaderNodeTexCoord'); s = node(t, 'ShaderNodeVectorMath', operation='SUBTRACT'); L(g.outputs['Window'], s.inputs[0]); s.inputs[1].default_value = (.5, .54, 0); m = node(t, 'ShaderNodeVectorMath', operation='MULTIPLY'); L(s.outputs[0], m.inputs[0]); m.inputs[1].default_value = (.85, 1., 0); d = node(t, 'ShaderNodeVectorMath', operation='LENGTH'); L(m.outputs[0], d.inputs[0]); r = node(t, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); r.inputs['From Min'].default_value = 0; r.inputs['From Max'].default_value = .62; r.inputs['To Min'].default_value = 1.75; r.inputs['To Max'].default_value = .16; L(d.outputs['Value'], r.inputs['Value']); c = node(t, 'ShaderNodeRGB', name='tone'); c.outputs[0].default_value = colour; x = node(t, 'ShaderNodeVectorMath', operation='SCALE'); L(c.outputs[0], x.inputs[0]); L(r.outputs['Result'], x.inputs['Scale']); return x.outputs[0]


def world(S, back, D):
    """A studio for shiny things: dark room, three soft boxes. The camera itself sees only the plain back colour."""
    w = bpy.data.worlds.new('Studio'); S.world = w; w.probe_resolution = '4096'; t = w.node_tree; t.nodes.clear(); L = t.links.new; g = node(t, 'ShaderNodeTexCoord'); o = node(t, 'ShaderNodeOutputWorld'); acc = None
    for d, e0, e1, c, s in (((-.55, -.65, .55), .72, .86, (1, .93, .84), 2.6), ((.9, .1, .35), .80, .90, (.75, .87, 1), 2.2), ((-.2, .95, .30), .74, .88, (.85, .92, 1), 2.4), ((0, 0, 1), .80, .97, (1, 1, 1), 1.5)):
        n = Vector(d).normalized(); p = node(t, 'ShaderNodeVectorMath', operation='DOT_PRODUCT'); L(g.outputs['Generated'], p.inputs[0]); p.inputs[1].default_value = n; r = node(t, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); r.inputs['From Min'].default_value = e0; r.inputs['From Max'].default_value = e1; L(p.outputs['Value'], r.inputs['Value']); m = node(t, 'ShaderNodeMix', data_type='RGBA'); m.inputs[6].default_value = (0, 0, 0, 1); m.inputs[7].default_value = (*[v * s for v in c], 1); L(r.outputs['Result'], m.inputs[0]); a = node(t, 'ShaderNodeVectorMath', operation='ADD'); L(m.outputs[2], a.inputs[0]); acc and L(acc, a.inputs[1]); acc = a.outputs[0]
    a = node(t, 'ShaderNodeVectorMath', operation='ADD'); L(acc, a.inputs[0]); a.inputs[1].default_value = (.05, .06, .08); env = node(t, 'ShaderNodeBackground', name='env'); L(a.outputs[0], env.inputs[0]); bg = node(t, 'ShaderNodeBackground', name='back'); L(halo(t, (*lin(back), 1)), bg.inputs[0]); p = node(t, 'ShaderNodeLightPath'); x = node(t, 'ShaderNodeMixShader'); L(p.outputs['Is Camera Ray'], x.inputs[0]); L(env.outputs[0], x.inputs[1]); L(bg.outputs[0], x.inputs[2]); L(x.outputs[0], o.inputs[0]); return env.inputs[1], bg


def lamps(S, mid, D, az):
    """Soft lamps placed round the camera side. Each can be keyed by its name."""
    R = {}; a0 = math.radians(az)
    for n, da, el, r, size, power, c in (('key', -48, 42, 1.5, .85, 11, (1, .90, .78)), ('fill', 62, 18, 1.7, 1.3, 2.6, (.72, .84, 1)), ('rim', 152, 28, 1.5, .7, 15, (.55, .78, 1)), ('rim2', -140, 20, 1.5, .7, 11, (1, .62, .36)), ('top', 180, 82, 1.35, 1.1, 7, (1, 1, 1))):
        a = a0 + math.radians(da); e = math.radians(el); d = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))); l = bpy.data.lights.new(n, 'AREA'); l.shape = 'RECTANGLE' if n != 'top' else 'DISK'; l.size = size * D; l.size_y = size * D * .5; l.energy = power * D * D * 1.55; l.color = c; l.specular_factor = {'rim': .55, 'rim2': .35, 'top': .6}.get(n, .8); o = bpy.data.objects.new(n, l); S.collection.objects.link(o); o.location = Vector(mid) + d * r * D; o.rotation_euler = (-d).to_track_quat('-Z', 'Y').to_euler(); R[n] = l
    return R


def ground(S, lo, mid, D, back):
    """Floor with a fine grid that fades into the back colour, so there is no horizon."""
    m = bpy.data.materials.new('Floor'); t = m.node_tree; t.nodes.clear(); L = t.links.new; o = node(t, 'ShaderNodeOutputMaterial'); b = node(t, 'ShaderNodeBsdfPrincipled', name='floor'); b.inputs['Base Color'].default_value = (*[v * .45 for v in lin(back)], 1); b.inputs['Roughness'].default_value = .34; b.inputs['Specular IOR Level'].default_value = .45; g = node(t, 'ShaderNodeNewGeometry'); u = node(t, 'ShaderNodeVectorMath', operation='SUBTRACT'); L(g.outputs['Position'], u.inputs[0]); u.inputs[1].default_value = (mid[0], mid[1], lo[2]); d = node(t, 'ShaderNodeVectorMath', operation='LENGTH'); L(u.outputs[0], d.inputs[0]); r = node(t, 'ShaderNodeMapRange', interpolation_type='SMOOTHSTEP'); r.inputs['From Min'].default_value = .62 * D; r.inputs['From Max'].default_value = 1.75 * D; L(d.outputs['Value'], r.inputs['Value']); e = node(t, 'ShaderNodeEmission', name='back'); L(halo(t, (*lin(back), 1)), e.inputs[0]); x = node(t, 'ShaderNodeMixShader'); L(r.outputs['Result'], x.inputs[0]); L(e.outputs[0], x.inputs[2])
    s = node(t, 'ShaderNodeSeparateXYZ'); L(u.outputs[0], s.inputs[0]); K = []
    for q in (0, 1): a = node(t, 'ShaderNodeMath', operation='PINGPONG'); L(s.outputs[q], a.inputs[0]); a.inputs[1].default_value = D * .05; h = node(t, 'ShaderNodeMath', operation='LESS_THAN'); L(a.outputs[0], h.inputs[0]); h.inputs[1].default_value = D * .0007; K.append(h)
    w = node(t, 'ShaderNodeMath', operation='MAXIMUM'); L(K[0].outputs[0], w.inputs[0]); L(K[1].outputs[0], w.inputs[1]); f = node(t, 'ShaderNodeMath', operation='MULTIPLY'); L(w.outputs[0], f.inputs[0]); gv = node(t, 'ShaderNodeValue', name='grid'); gv.outputs[0].default_value = 0; L(gv.outputs[0], f.inputs[1]); L(f.outputs[0], b.inputs['Emission Strength']); b.inputs['Emission Color'].default_value = (.35, .7, 1, 1); L(b.outputs[0], x.inputs[1]); L(x.outputs[0], o.inputs[0]); me = bpy.data.meshes.new('Floor'); z = lo[2] - .0008 * D; k = 3.2 * D; me.from_pydata([(mid[0] - k, mid[1] - k, z), (mid[0] + k, mid[1] - k, z), (mid[0] + k, mid[1] + k, z), (mid[0] - k, mid[1] + k, z)], [], [(0, 1, 2, 3)]); me.materials.append(m); o = bpy.data.objects.new('Floor', me); S.collection.objects.link(o); no = bpy.data.collections.new('Lit'); no.objects.link(o); no.collection_objects[0].light_linking.link_state = 'EXCLUDE'
    for q in S.collection.objects:                                               # side lamps would draw bright pools on the floor: only the top lamp and the room light it
        if q.type == 'LIGHT' and q.name != 'top': q.light_linking.receiver_collection = no
    return gv.outputs[0], b, e


def setup(S, J, view):
    r = S.render; r.engine = 'BLENDER_EEVEE'; e = S.eevee; e.taa_render_samples = J.get('samples', 24); e.use_raytracing = J.get('ray', True); e.ray_tracing_options.resolution_scale = '1'; e.use_fast_gi = True; e.fast_gi_method = 'AMBIENT_OCCLUSION_ONLY' if J.get('ao', True) else 'GLOBAL_ILLUMINATION'; r.use_motion_blur = J.get('blur', True); r.motion_blur_shutter = .42; e.motion_blur_steps = 1; r.resolution_x, r.resolution_y = J['size']; r.resolution_percentage = J.get('scale', 100); r.fps = J.get('fps', 60); r.dither_intensity = 1.; v = S.view_settings; names = ['AgX', 'Khronos PBR Neutral', 'Standard', 'Filmic']
    want = J.get('view', 'auto'); want = (view if view in names else 'Khronos PBR Neutral') if want == 'auto' else want; v.view_transform = want; v.look = 'AgX - Medium High Contrast' if want == 'AgX' else 'None'; v.exposure = J.get('exposure', 0); r.image_settings.file_format = 'JPEG'; r.image_settings.quality = 97; r.image_settings.color_mode = 'RGB'; r.film_transparent = False; r.use_persistent_data = True


def camera(S, J):
    c = bpy.data.cameras.new('Cam'); o = bpy.data.objects.new('Cam', c); S.collection.objects.link(o); S.camera = o; c.sensor_fit = 'VERTICAL'; c.angle = math.radians(J['lens']); o.rotation_mode = 'QUATERNION'; return o


# ---------------------------------------------------------------- stage
class Keys:
    def __init__(self): self.a = {}
    def curve(self, d, path, i, fr, v, how='LINEAR'):
        a = self.a.get(d) or self.a.setdefault(d, bpy.data.actions.new(d.name[:40])); ad = d.animation_data_create(); ad.action = a if ad.action is None else ad.action; c = ad.action.fcurve_ensure_for_datablock(d, path, index=i); n = len(fr); c.keyframe_points.add(n); co = np.empty(n * 2, np.float32); co[0::2] = np.asarray(fr) + 1; co[1::2] = v; c.keyframe_points.foreach_set('co', co); k = bpy.types.Keyframe.bl_rna.properties['interpolation'].enum_items[how].value; c.keyframe_points.foreach_set('interpolation', np.full(n, k, np.int32)); c.update()
    def show(self, o, spans):
        """Visible only inside these spans of frames."""
        fr, v = [-1], [1]
        for a, b in spans: fr += [a, b]; v += [0, 1]
        self.curve(o, 'hide_render', -1 if False else 0, fr, v, 'CONSTANT')


def tubes(me, width, most):
    """Edges of a light copy of a mesh as thin three sided tubes: one mesh, no curves."""
    n = len(me.polygons); o = bpy.data.objects.new('t', me.copy()); bpy.context.scene.collection.objects.link(o)
    if n > most: m = o.modifiers.new('d', 'DECIMATE'); m.ratio = max(.002, most / max(1, sum(len(p.vertices) - 2 for p in me.polygons) if n < 60000 else n)); m.use_collapse_triangulate = False
    q = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh(); E = np.empty(len(q.edges) * 2, np.int64); q.edges.foreach_get('vertices', E); E = E.reshape(-1, 2); V = np.empty(len(q.vertices) * 3, np.float32); q.vertices.foreach_get('co', V); V = V.reshape(-1, 3); a, b = V[E[:, 0]], V[E[:, 1]]; k = np.linalg.norm(b - a, axis=1) > width * 1.5; a, b = a[k], b[k]; o.to_mesh_clear(); w = o.data; bpy.data.objects.remove(o); bpy.data.meshes.remove(w); r = bpy.data.meshes.new('wire')
    if not len(a): return r
    d = b - a; d /= np.linalg.norm(d, axis=1)[:, None]; s = np.where(np.abs(d[:, 2:3]) < .9, [[0, 0, 1.]], [[1., 0, 0]]); u = np.cross(d, s); u /= np.linalg.norm(u, axis=1)[:, None]; v = np.cross(d, u); P = []
    for p in (a, b):
        for g in (0, 2.094, 4.189): P.append(p + (u * math.cos(g) + v * math.sin(g)) * width / 2)
    m = len(a); P = np.stack(P, 1).reshape(-1, 3); F = np.concatenate([np.arange(m)[:, None] * 6 + np.array(q)[None] for q in ((0, 1, 4, 3), (1, 2, 5, 4), (2, 0, 3, 5))]); r.vertices.add(len(P)); r.vertices.foreach_set('co', P.astype(np.float32).ravel()); r.loops.add(F.size); r.loops.foreach_set('vertex_index', F.astype(np.int32).ravel()); r.polygons.add(len(F)); r.polygons.foreach_set('loop_start', (np.arange(len(F)) * 4).astype(np.int32)); r.update(calc_edges=True); return r


def attr(t, n, out='Factor'): return node(t, 'ShaderNodeAttribute', attribute_type='OBJECT', attribute_name=n).outputs[out]


def math_(t, op, a, b=None, clamp=False):
    m = node(t, 'ShaderNodeMath', operation=op, use_clamp=clamp)
    for i, x in enumerate((a, b)):
        if x is None: continue
        if isinstance(x, (int, float)): m.inputs[i].default_value = x
        else: t.links.new(x, m.inputs[i])
    return m.outputs[0]


def dress(m, look, D):
    """The own look of a material, with clay over it. A ball of 'own look' grows from the point that was clicked."""
    t = m.node_tree; L = t.links.new; o = t.get_output_node('EEVEE') or node(t, 'ShaderNodeOutputMaterial'); src = o.inputs['Surface'].links[0].from_socket if o.inputs['Surface'].is_linked else None; f = facts(m)
    if src is None: d = node(t, 'ShaderNodeBsdfPrincipled'); d.inputs['Base Color'].default_value = m.diffuse_color; src = d.outputs[0]
    power = node(t, 'ShaderNodeValue', name='bf_power'); power.outputs[0].default_value = 1
    for n in list(t.nodes):                                                      # its own lights wait for their switch
        s = n.inputs.get('Emission Strength') if n.type == 'BSDF_PRINCIPLED' else n.inputs.get('Strength') if n.type == 'EMISSION' else None
        if s is None: continue
        if s.is_linked: l = s.links[0].from_socket; q = math_(t, 'MULTIPLY', l, power.outputs[0])
        elif s.default_value > 0: q = math_(t, 'MULTIPLY', float(s.default_value), power.outputs[0])
        else: continue
        L(q, s)
    clay = node(t, 'ShaderNodeBsdfPrincipled'); c = node(t, 'ShaderNodeMix', data_type='RGBA', blend_type='MULTIPLY'); c.inputs[0].default_value = 1; c.inputs[6].default_value = (*lin(look['clay']), 1); tone = node(t, 'ShaderNodeCombineColor'); [L(attr(t, 'bf_tone'), tone.inputs[i]) for i in range(3)]; L(tone.outputs[0], c.inputs[7]); L(c.outputs[2], clay.inputs['Base Color']); clay.inputs['Roughness'].default_value = .52; clay.inputs['Specular IOR Level'].default_value = .35; cl = clay.outputs[0]
    if f['clear']: a = node(t, 'ShaderNodeBsdfTransparent'); x = node(t, 'ShaderNodeMixShader'); x.inputs[0].default_value = .30; L(a.outputs[0], x.inputs[1]); L(cl, x.inputs[2]); cl = x.outputs[0]
    r = node(t, 'ShaderNodeValue', name='bf_wipe'); r.outputs[0].default_value = 0; g = node(t, 'ShaderNodeNewGeometry'); s = node(t, 'ShaderNodeVectorMath', operation='SUBTRACT', name='bf_from'); L(g.outputs['Position'], s.inputs[0]); n = node(t, 'ShaderNodeVectorMath', operation='LENGTH'); L(s.outputs[0], n.inputs[0]); z = node(t, 'ShaderNodeTexNoise'); z.inputs['Scale'].default_value = 9 / D; L(g.outputs['Position'], z.inputs['Vector']); dist = math_(t, 'ADD', n.outputs['Value'], math_(t, 'MULTIPLY', z.outputs[0], .10 * D)); k = math_(t, 'DIVIDE', math_(t, 'SUBTRACT', r.outputs[0], dist), .012 * D, True); band = math_(t, 'SUBTRACT', 1., math_(t, 'DIVIDE', math_(t, 'ABSOLUTE', math_(t, 'SUBTRACT', r.outputs[0], dist)), .035 * D, True)); x = node(t, 'ShaderNodeMixShader'); L(k, x.inputs[0]); L(cl, x.inputs[1]); L(src, x.inputs[2])
    e = node(t, 'ShaderNodeEmission'); e.inputs[0].default_value = (*lin(look['accent']), 1); fl = attr(t, 'bf_flash'); lw = node(t, 'ShaderNodeLayerWeight'); lw.inputs[0].default_value = .45; L(math_(t, 'ADD', math_(t, 'MULTIPLY', fl, math_(t, 'ADD', math_(t, 'MULTIPLY', lw.outputs['Facing'], 1.6), .30)), math_(t, 'MULTIPLY', band, node_value(t, 'bf_band'))), e.inputs[1]); a = node(t, 'ShaderNodeAddShader'); L(x.outputs[0], a.inputs[0]); L(e.outputs[0], a.inputs[1]); L(a.outputs[0], o.inputs['Surface']); v = node(t, 'ShaderNodeOutputAOV'); v.aov_name = 'sel'; L(attr(t, 'bf_sel'), v.inputs['Value']); return r, s, power


def node_value(t, name): v = node(t, 'ShaderNodeValue', name=name); v.outputs[0].default_value = 0; return v.outputs[0]


def stage(J):
    import build_plan as B
    bpy.ops.wm.open_mainfile(filepath=os.path.join(J['work'], 'parts.blend'), load_ui=False); I = json.load(open(os.path.join(J['work'], 'parts.json'), encoding='utf-8')); P = J['plan']; parts = I['parts']; M = B.Motion(P, parts); T = M.T; S = bpy.context.scene; K = Keys(); look = {**B.LOOK, **P.get('look', {})}; D = M.D; n = T['frames']; f = T['fps']; L = T['L']; F = lambda t: int(round(t * f)); setup(S, dict(J, size=P.get('size', [1080, 1920]), fps=f, view=look.get('view', 'auto')), I.get('view')); S.view_settings.exposure = look.get('exposure', 0); S.frame_start, S.frame_end = 1, n; rng = np.random.default_rng(P.get('seed', 3)); env, bgw = world(S, look['back'], D); lamp = lamps(S, M.mid, D, M.P.get('camera', {}).get('az', 35)); grid = None
    if look.get('floor', True): grid, floor, bgf = ground(S, M.lo, M.mid, D, look['back'])
    V = {m: dress(m, look, D) for m in list(bpy.data.materials) if m.name != 'Floor' and m.users}; build0, build1, end = F(L['wire'][0]), F(L['build'][1]), n; hook = 'hook' in L; h1 = F(L['hook'][1]) if hook else 0
    # parts
    for i, p in enumerate(parts):
        o = bpy.data.objects[f'P{i:04}']
        if i not in M.path: o.hide_render = True; continue
        o.rotation_mode = 'QUATERNION'; h = M.path[i]; fr = list(range(h['f0'], h['f0'] + len(h['at']))); X, Q, s = h['at'], h['q'], h['s']; spans = [(h['f0'], n + 5)]
        if hook: b = M.hook[i]; g = list(range(b['f0'], b['f0'] + len(b['at']))); fr = [0] + g + fr; X = np.concatenate([[p['at']], b['at'], X]); Q = np.concatenate([[[1, 0, 0, 0]], b['q'], Q]); s = np.concatenate([[1], b['s'], s]); spans.insert(0, (-1, g[-1]))
        for a in range(3): K.curve(o, 'location', a, fr, X[:, a]); K.curve(o, 'scale', a, fr, s)
        for a in range(4): K.curve(o, 'rotation_quaternion', a, fr, Q[:, a])
        o['bf_tone'] = float(rng.uniform(.80, 1.12)); o['bf_flash'] = 0.; o['bf_sel'] = 0.; own = T['fly'][i]['lead'] or T['fly'][i]['move'] in ('run', 'swarm'); g, l = h['grab'], h['land']; top = 1.5 if own else .7; fr, v = [0, l - 1], [0, 0]; ts = np.arange(0, 40, 3); fr += (l + ts).tolist(); v += (top * np.exp(-ts / 7.5)).tolist(); v[-1] = 0
        if hook: c = F(L['click']); w = np.arange(0, 28, 3); fr = [0, c] + (c + 1 + w).tolist() + fr[1:]; v = [0, 0] + (0 * w).tolist()[:-1] + [0] + v[1:]
        K.curve(o, '["bf_flash"]', 0, fr, v); d = F(L['build'][1]) + (F(L['paint'][0]) - F(L['build'][1])) // 2
        if own: K.curve(o, '["bf_sel"]', 0, [0, g - 5, g, l, l + 9, d, d + 2, d + 22], [0, 0, 1, 1, 0, 0, 1, 0])
        else: K.curve(o, '["bf_sel"]', 0, [0, d, d + 2, d + 22], [0, 0, 1, 0])
        o['spans'] = json.dumps(spans)
    whole = bpy.data.objects.get('WHOLE')
    for i in M.path:
        o = bpy.data.objects[f'P{i:04}']; s = json.loads(o['spans']); del o['spans']
        if whole: s[-1] = (s[-1][0], build1 + 4)
        if whole and hook: s[0] = (F(L['click']) + 1, s[0][1])
        K.show(o, s)
    if whole: whole['bf_tone'] = .98; whole['bf_flash'] = 0.; whole['bf_sel'] = 0.; K.show(whole, ([(-1, F(L['click']) + 1)] if hook else []) + [(build1 + 4, n + 5)])
    # wires: the drawing of what will stand here
    wm = bpy.data.materials.new('Wire'); t = wm.node_tree; t.nodes.clear(); W = t.links.new; o = node(t, 'ShaderNodeOutputMaterial'); e = node(t, 'ShaderNodeEmission'); c = node(t, 'ShaderNodeMix', data_type='RGBA'); W(attr(t, 'bf_hot'), c.inputs[0]); c.inputs[6].default_value = (*lin(look['wire']), 1); c.inputs[7].default_value = (*lin(look['accent']), 1); W(c.outputs[2], e.inputs[0]); a = node(t, 'ShaderNodeBsdfTransparent'); x = node(t, 'ShaderNodeMixShader'); g = node(t, 'ShaderNodeNewGeometry'); z = node(t, 'ShaderNodeSeparateXYZ'); W(g.outputs['Position'], z.inputs[0]); top = node_value(t, 'bf_scan'); d = math_(t, 'SUBTRACT', top, z.outputs[2]); on = math_(t, 'GREATER_THAN', d, 0.); hot = math_(t, 'SUBTRACT', 1., math_(t, 'DIVIDE', math_(t, 'ABSOLUTE', d), .05 * D, True)); st = math_(t, 'ADD', math_(t, 'MULTIPLY', hot, 4.), math_(t, 'ADD', .9, math_(t, 'MULTIPLY', attr(t, 'bf_hot'), 1.6))); W(st, e.inputs[1]); al = node_value(t, 'bf_alpha'); W(math_(t, 'MULTIPLY', on, math_(t, 'MAXIMUM', math_(t, 'ADD', al, hot), attr(t, 'bf_hot')), True), x.inputs[0]); W(a.outputs[0], x.inputs[1]); W(e.outputs[0], x.inputs[2]); W(x.outputs[0], o.inputs[0]); wm.surface_render_method = 'BLENDED'; wm.use_transparent_shadow = True; many = min(1, len(M.path) / 150); k = max(24, min(420, int(36000 / max(1, len(M.path)))))
    if L['wire'][1] > L['wire'][0]:
        for i in M.path:
            o = bpy.data.objects[f'P{i:04}']; r = tubes(o.data, D * (.0016 - .0006 * many), k)
            if not len(r.polygons): continue
            r.materials.append(wm); q = bpy.data.objects.new(f'W{i:04}', r); S.collection.objects.link(q); q.location = parts[i]['at']; q.visible_shadow = False; l, g = T['fly'][i]['land'], T['fly'][i]['grab']; K.show(q, [(build0, l)]); q['bf_hot'] = 0.; own = T['fly'][i]['lead'] or T['fly'][i]['move'] == 'run'; own and K.curve(q, '["bf_hot"]', 0, [0, g - 6, g + 4], [0, 0, .85])
        w0, w1 = F(L['wire'][0]), F(L['wire'][1]); u = np.linspace(0, 1, 30); K.curve(t, 'nodes["bf_scan"].outputs[0].default_value', 0, (w0 + u * (w1 - w0) * .82).round().tolist() + [w1 + 5], (M.lo[2] - .01 * D + (.35 * u + .65 * u ** 1.6) * (M.hi[2] - M.lo[2] + .16 * D)).tolist() + [M.hi[2] + 9 * D]); K.curve(t, 'nodes["bf_alpha"].outputs[0].default_value', 0, [w0, w1 - 20, w1 + 40, F(L['build'][1])], [.75, .75, .20 - .09 * many, .10 - .05 * many])
    # paint
    far = 1.7 * D; done = set()
    for s in T['paint']:
        for m, (r, c, _) in V.items():
            import fnmatch
            if m in done or not any(q == '*' or m.name == q or fnmatch.fnmatch(m.name, q) for q in s['materials']): continue
            done.add(m); c.inputs[1].default_value = s['point']; t = m.node_tree; u = np.linspace(0, 1, 24); a = s['hit']; q = (a + u * s['d'] * f).round().tolist(); v = (far * (u * .35 + .65 * u ** 1.9)).tolist(); K.curve(t, 'nodes["bf_wipe"].outputs[0].default_value', 0, ([0, h1 + 1, h1 + 2] if hook else [0]) + q + [q[-1] + 2], ([99 * D, 99 * D, -1] if hook else [-1]) + v + [99 * D]); K.curve(t, 'nodes["bf_band"].outputs[0].default_value', 0, [0, a - 1, a, q[-1], q[-1] + 1], [0, 0, 1.6, .5, 0])
    for m, (r, c, _) in V.items():                                               # never clicked: it stays as it is from the start of the paint
        if m not in done: a = F(L['paint'][0]); K.curve(m.node_tree, 'nodes["bf_wipe"].outputs[0].default_value', 0, [0, h1 + 1, h1 + 2, a, a + 20] if hook else [0, a, a + 20], [99 * D, 99 * D, -1, -1, 99 * D] if hook else [-1, -1, 99 * D])
    # light
    full = {q: l.energy for q, l in lamp.items()}; on = {}; own_on = None; dark = F(L['dark']) if 'dark' in L else None; bk = np.array(lin(look['back'])); hero = look.get('hero_gain', 1.)
    for s in T['lights']:
        for q in s.get('lamps', []):
            if q == 'own': own_on = s['on']
            for r in ((q, 'rim2') if q == 'rim' else (q,)): on.setdefault(r, s['on'])
    for q, l in lamp.items():
        v = {'key': 1, 'fill': 1.3, 'rim': .55, 'rim2': .5, 'top': .7}[q] * min(1, hero * 1.2); w = {'key': .30, 'fill': .35, 'rim': 1., 'rim2': 1., 'top': .3}[q]; h = {'key': .9, 'fill': .8, 'rim': .95, 'rim2': .9, 'top': .8}[q] * hero; b0 = F(L['build'][0]); fr = ([0, h1 - 20, h1 + 10] if hook else [0]) + [b0 - 20, b0 + 40]; v_ = ([h, h, w * .4] if hook else [w * .4]) + [w * .4, v]
        if dark is not None: a = on.get(q, max(on.values(), default=dark + 30)); fr += [dark, dark + 10, a, a + 5]; v_ += [v, .02, .02, h]
        else: a = F(L['hero'][0]); fr += [a, a + 40]; v_ += [v, h]
        K.curve(l, 'energy', 0, fr, np.array(v_) * full[q])
    b0 = F(L['build'][0]); fr = ([0, h1 - 20, h1 + 10] if hook else [0]) + [b0 - 20, b0 + 40]; e = ([1, 1, .12] if hook else [.12]) + [.12, .55]; g = ([1, 1, .35] if hook else [.35]) + [.35, .9]
    if dark is not None:
        O = sorted({s['on'] for s in T['lights']}); fr += [dark, dark + 10]; e += [.55, .07]; g += [.9, .16]
        for j, a in enumerate(O): fr += [a, a + 6]; u = (j + 1) / len(O); e += [e[-1], .07 + .93 * u ** 1.5]; g += [g[-1], .16 + .84 * u ** 1.3]
    K.curve(S.world.node_tree, f'nodes["env"].inputs[1].default_value', 0, fr, np.array(e) * look.get('env', 1.)); base = lin(look['back'])
    for j in range(3):
        K.curve(S.world.node_tree, 'nodes["tone"].outputs[0].default_value', j, fr, np.array(g) * base[j])
        if grid is not None: ft = bpy.data.materials['Floor'].node_tree; K.curve(ft, 'nodes["tone"].outputs[0].default_value', j, fr, np.array(g) * base[j]); K.curve(ft, 'nodes["floor"].inputs[0].default_value', j, fr, np.array(g) * base[j] * .45)
    if grid is not None: a = F(L['paint'][0]); K.curve(bpy.data.materials['Floor'].node_tree, 'nodes["grid"].outputs[0].default_value', 0, ([0, h1 - 10] if hook else [0]) + [build0 + 20, b0 + 30, a, a + 60], ([0, 0] if hook else [0]) + [.55, .22, .22, 0])
    for m, (_, _, pw) in V.items():
        if own_on is not None and facts_glow(m): K.curve(m.node_tree, 'nodes["bf_power"].outputs[0].default_value', 0, ([0, h1 + 1, h1 + 2] if hook else [0]) + [own_on, own_on + 5], ([1, 1, 0] if hook else [0]) + [0, 1])
    c = camera(S, dict(lens={**B.CAM, **P.get('camera', {})}['lens'])); q = []
    for a in range(n): m = Matrix((M.r[a], M.up[a], M.b[a])).transposed(); z = m.to_quaternion(); z = -z if q and z.dot(q[-1]) < 0 else z; q.append(z)
    fr = np.arange(n); [K.curve(c, 'location', a, fr, M.pos[:, a]) for a in range(3)]; q = np.array([z[:] for z in q]); [K.curve(c, 'rotation_quaternion', a, fr, q[:, a]) for a in range(4)]; c.data.clip_start = D * .01; c.data.clip_end = D * 40
    # mask of the held part, written next to the picture
    vl = S.view_layers[0]; v = vl.aovs.add(); v.name = 'sel'; v.type = 'VALUE'; S.compositing_node_group = ct = bpy.data.node_groups.new('Post', 'CompositorNodeTree'); ct.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor'); rl = ct.nodes.new('CompositorNodeRLayers'); go = ct.nodes.new('NodeGroupOutput'); ct.links.new(rl.outputs['Image'], go.inputs[0]); fo = ct.nodes.new('CompositorNodeOutputFile'); fo.name = 'Mask'; fo.format.media_type = 'IMAGE'; fo.format.file_format = 'PNG'; fo.format.color_mode = 'BW'; fo.format.color_depth = '8'; fo.format.compression = 30; fo.file_output_items.new('FLOAT', 'm'); ct.links.new(rl.outputs['sel'], fo.inputs[0]); S.render.use_compositing = True; bpy.ops.wm.save_as_mainfile(filepath=J['scene'], compress=False)


def facts_glow(m): return any(n.name == 'bf_power' and n.outputs[0].is_linked for n in m.node_tree.nodes)


# ---------------------------------------------------------------- render
def render(J):
    bpy.ops.wm.open_mainfile(filepath=J['scene'], load_ui=False); S = bpy.context.scene; r = S.render; out = J['out']; r.resolution_percentage = round(J.get('scale', 100)); S.eevee.taa_render_samples = J.get('samples', 24); fo = S.compositing_node_group.nodes['Mask']; fo.directory = out
    S.eevee.shadow_pool_size = J.get('pool', '2048')                                # the default 512 overflows in 4K: shadows go missing for single frames
    import ctypes; c = ctypes.CDLL('ucrtbase' if os.name == 'nt' else None)
    for i in J['frames']:
        if os.path.exists(os.path.join(out, f'{i:05}.jpg')): continue
        c.fflush(None); print(f'FRAME {i:05}', flush=True); S.frame_set(i + 1); fo.file_name = f'k{i:05}_'; r.filepath = os.path.join(out, f't{i:05}.jpg'); bpy.ops.render.render(write_still=True)
        for x in os.listdir(out) if i == J['frames'][0] else []: x.startswith(f'k{i:05}_') and print('MASK', x)
        x = next((x for x in (f'k{i:05}_m{i + 1:04}.png', f'k{i:05}_m.png', f'k{i:05}_{i + 1:04}.png') if os.path.exists(os.path.join(out, x))), None); x and os.replace(os.path.join(out, x), os.path.join(out, f'{i:05}.png')); os.replace(r.filepath, os.path.join(out, f'{i:05}.jpg'))
    c.fflush(None)                                                                  # Blender keeps its errors back in blocks: without this they stand at the wrong frame


def views(J):
    import build_plan as B
    bpy.ops.wm.open_mainfile(filepath=os.path.join(J['work'], 'parts.blend'), load_ui=False); I = json.load(open(os.path.join(J['work'], 'parts.json'), encoding='utf-8')); parts = I['parts']; S = bpy.context.scene; use = [i for i, p in enumerate(parts) if not p.get('stage')]; lo = np.min([parts[i]['lo'] for i in use], 0); hi = np.max([parts[i]['hi'] for i in use], 0); D = float(np.linalg.norm(hi - lo)); mid = (lo + hi) / 2; J = dict(J, size=[540, 720], lens=38, samples=12, blur=False); setup(S, J, I.get('view')); world(S, '#5a6478', D); L = lamps(S, mid, D, 0); ground(S, lo, mid, D, '#5a6478'); c = camera(S, J); [setattr(bpy.data.objects[f'P{i:04}'], 'hide_render', True) for i, p in enumerate(parts) if p.get('stage')]; w = bpy.data.objects.get('WHOLE'); w and setattr(w, 'hide_render', True)
    for k in range(8):
        az = k * 45. - 10; r, u, b = B.basis(np.array(az), np.array(16.)); X = np.array([[(lo, hi)[m[j]][j] for j in range(3)] for m in np.ndindex(2, 2, 2)]) - mid; t = math.tan(math.radians(19)); d = max(np.max(X @ b + np.abs(X @ r) / (t * .75 * .9)), np.max(X @ b + np.abs(X @ u) / (t * .9))); c.location = mid + b * d; c.rotation_quaternion = Matrix((r, u, b)).transposed().to_quaternion(); c.data.clip_end = 40 * D
        for q, o in ((q, bpy.data.objects[q]) for q in L): da = math.radians(az) - (0 if k == 0 else last); o.location = Matrix.Translation(Vector(mid)) @ Matrix.Rotation(da, 4, 'Z') @ Matrix.Translation(-Vector(mid)) @ o.location; o.rotation_euler.z += da
        last = math.radians(az); S.render.filepath = os.path.join(J['out'], f'view{k}.jpg'); bpy.ops.render.render(write_still=True)


if __name__ == '__main__':
    J = json.load(open(sys.argv[sys.argv.index('--') + 1], encoding='utf-8')); dict(scan=scan, stage=stage, render=render, views=views)[J['do']](J); print('BUILD3D DONE')
