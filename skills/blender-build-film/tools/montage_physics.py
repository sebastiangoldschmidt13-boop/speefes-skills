"""Debris with real physics: Blender's own rigid bodies, calculated once when the scene is built, then kept as plain keys.

Every hit throws pieces off. They fall, bounce, knock into each other, roll down the finished roof, lie still, are blown away by the light wave, and
fly back in the rewind. Every bounce that can be heard goes into the sound list, at the picture where it happens.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math
import bpy, bmesh, numpy as np
from mathutils import Euler, Matrix, Quaternion, Vector


def clock(K):
    """Physics time for every picture: runs with the film, then back in the rewind together with the stones."""
    t = K.t; T = K.T; u = np.clip((T - t['rewind']) / (t['cube'] - t['rewind']), 0, 1); q = np.clip(u / .28, 0, 1); s = q * q * (3 - 2 * q); e = np.clip((u - .55) / .45, 0, 1); e = e * e * (3 - 2 * e); return np.where(T < t['rewind'], T, K.build + (1 - s) * (t['rewind'] - K.build[int(t['rewind'] * K.fps)]) - e * max(0., K.closed - .05 - t['slam'] + .03))          # the pieces of the slam are back in the cube when it closes


def solve(E, fps, sec, D, z0, solid, solid_at, box, blast, seed=3):
    """E: rows of start, x y z, vx vy vz, size. solid: (points, triangles) of the finished thing, there from solid_at on. box: the cube (centre, size, until). blast: (time, centre, strength).
    Gives place and turn of every piece for every picture of the simulation."""
    main = bpy.context.scene; S = bpy.data.scenes.new('Physics'); S.render.fps = fps; S.gravity = (0, 0, -1.25 * D); N = int(sec * fps) + 2; S.frame_start, S.frame_end = 1, N; R = np.random.default_rng(seed); win = bpy.context.window
    if win: win.scene = S
    ctx = dict(scene=S, view_layer=S.view_layers[0]); col = S.collection
    def op(f, o, **k):
        with bpy.context.temp_override(**ctx, object=o, active_object=o, selected_objects=[o], selected_editable_objects=[o]): S.view_layers[0].objects.active = o; f(**k)
    with bpy.context.temp_override(**ctx): bpy.ops.rigidbody.world_add()
    W = S.rigidbody_world; W.substeps_per_frame = 12; W.solver_iterations = 16; W.point_cache.frame_start, W.point_cache.frame_end = 1, N; park = -40 * D
    def body(o, kind, shape, fr=.6, re=.42): col.objects.link(o); op(bpy.ops.rigidbody.object_add, o, type=kind); b = o.rigid_body; b.collision_shape = shape; b.friction = fr; b.restitution = re; b.use_margin = True; b.collision_margin = .00012 * D; return b
    def cube(size): b = bmesh.new(); bmesh.ops.create_cube(b, size=1, matrix=Matrix.Diagonal((*size, 1))); me = bpy.data.meshes.new('Piece'); b.to_mesh(me); b.free(); return me
    def jump(o, at, keys):
        for f_, z in keys: o.location = (at[0], at[1], at[2] + z); o.keyframe_insert('location', frame=f_)
        for c in o.animation_data.action.layers[0].strips[0].channelbags[0].fcurves: [setattr(k, 'interpolation', 'CONSTANT') for k in c.keyframe_points]
    g = bpy.data.objects.new('Floor', cube((60 * D, 60 * D, .4 * D))); g.location = (0, 0, z0 - .2 * D); body(g, 'PASSIVE', 'BOX', .75, .5)
    if solid is not None: me = bpy.data.meshes.new('Solid'); me.from_pydata(solid[0].tolist(), [], solid[1].tolist()); o = bpy.data.objects.new('Solid', me); b = body(o, 'PASSIVE', 'MESH', .45, .5); b.mesh_source = 'BASE'; b.kinematic = True; jump(o, (0, 0, 0), [(1, park), (int(solid_at * fps) + 1, 0)])
    c, cs, until = box; o = bpy.data.objects.new('Box', cube((cs, cs, cs))); b = body(o, 'PASSIVE', 'BOX', .5, .5); b.kinematic = True; jump(o, c, [(1, 0), (int(until * fps) + 1, park)]); P = []; dt = 1 / fps
    for i, r in enumerate(E):
        o = bpy.data.objects.new(f'Piece {i}', cube(r[7] * R.uniform(.55, 1.35, 3))); b = body(o, 'ACTIVE', 'BOX', .62, .46); b.mass = max(.02, (r[7] / (.01 * D)) ** 3); b.linear_damping = .05; b.angular_damping = .08; b.use_deactivation = True; f0 = max(3, int(round(r[0] * fps)) + 1); o.rotation_mode = 'XYZ'; turn = R.uniform(0, 6.28, 3); spin = R.normal(size=3) * 9; b.kinematic = True; b.keyframe_insert('kinematic', frame=1); b.keyframe_insert('kinematic', frame=f0); b.kinematic = False; b.keyframe_insert('kinematic', frame=f0 + 1)
        o.location = (r[1], r[2], park - i * .05 * D); o.keyframe_insert('location', frame=1); o.keyframe_insert('location', frame=f0 - 2)
        for j in (-1, 0): o.location = Vector(r[1:4]) + Vector(r[4:7]) * dt * j; o.rotation_euler = turn + spin * dt * j; o.keyframe_insert('location', frame=f0 + j); o.keyframe_insert('rotation_euler', frame=f0 + j)
        P.append(o)
    for t_, at, k in blast:                                                          # the air that pushes
        e = bpy.data.objects.new('Air', None); col.objects.link(e); e.location = at; op(bpy.ops.object.forcefield_toggle, e); F = e.field; F.type = 'FORCE'; F.shape = 'POINT'; F.falloff_power = 0; F.use_max_distance = True; F.distance_max = 6 * D; F.noise = .3; a = int(t_ * fps) + 1; o_ = 0.
        for f_, v in ((1, 0), (a - 1, 0), (a, k), (a + 5, k), (a + 10, 0)): F.strength = v; e.keyframe_insert('field.strength', frame=f_)
    n = len(P); X = np.zeros((N, n, 3), np.float32); Q = np.zeros((N, n, 4), np.float32)
    for f_ in range(1, N + 1):
        S.frame_set(f_); dg = S.view_layers[0].depsgraph
        for i, o in enumerate(P): m = o.evaluated_get(dg).matrix_world; l, q, _ = m.decompose(); X[f_ - 1, i] = l; Q[f_ - 1, i] = q
    sizes = [np.array(o.dimensions) for o in P]; meshes = [o.data for o in P]
    if win: win.scene = main
    for o in list(col.objects): bpy.data.objects.remove(o)
    bpy.data.scenes.remove(S); return X, Q, meshes


def bounces(X, E, fps, D, z0, top=320):
    """Moments at which a falling piece is turned round: (second, piece, strength)."""
    V = np.diff(X[:, :, 2], axis=0) * fps / D; H = []
    for i in range(X.shape[1]):
        a = int(E[i][0] * fps) + 3; v = V[a:, i]; d = v[1:] - v[:-1]
        for j in np.where((v[:-1] < -.05) & (d > .10))[0]: H.append(((a + j + 1) / fps, i, float(d[j]) * (E[i][7] / (.010 * D)) ** .7))
    H.sort(key=lambda h: -h[2]); keep = []; used = {}
    for h in H:
        q = round(h[0] * 90)
        if used.get(q, 0) < 2: used[q] = used.get(q, 0) + 1; keep.append(h)
        if len(keep) >= top: break
    return sorted(keep)


def put(X, Q, meshes, E, K, k, col, mat, fps, name='Debris'):
    """The pieces as ordinary objects with keys, only where something moves."""
    s = clock(K) * fps; i0 = np.clip(np.floor(s).astype(int), 0, len(X) - 2); u = np.clip(s - i0, 0, 1)[:, None]; fr = np.arange(K.n); made = []
    for j, me in enumerate(meshes):
        me.materials.clear(); me.materials.append(mat); p = X[i0, j] * (1 - u) + X[i0 + 1, j] * u; a, b = Q[i0, j], Q[i0 + 1, j].copy(); b[np.einsum('ij,ij->i', a, b) < 0] *= -1; q = a * (1 - u) + b * u; q /= np.linalg.norm(q, axis=1)[:, None]
        for i in range(1, len(q)):
            if q[i] @ q[i - 1] < 0: q[i] = -q[i]
        on = s > E[j][0] * fps; Z = np.c_[p, q]; ch = np.abs(np.diff(Z, axis=0)).max(1) > 1e-5; use = np.r_[True, ch] | np.r_[ch, True]; use &= np.r_[on[1:], True] | on; use[0] = True
        o = bpy.data.objects.new(f'{name} {j}', me); col.objects.link(o); o.rotation_mode = 'QUATERNION'; [k.curve(o, 'location', c, fr[use], p[use, c]) for c in range(3)]; [k.curve(o, 'rotation_quaternion', c, fr[use], q[use, c]) for c in range(4)]; h = np.r_[0, np.where(on[1:] != on[:-1])[0] + 1]; k.curve(o, 'hide_render', 0, h, (~on[h]).astype(float), 'CONSTANT'); made.append(o)
    return made
