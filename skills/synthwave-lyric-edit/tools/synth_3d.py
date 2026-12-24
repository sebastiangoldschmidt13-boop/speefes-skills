"""Render the 3D scenes for synth_lyric.py with Blender (no window opens, no add-on needed).

Commands: render OUTDIR [--view deck|glass|phone] [--seconds 2.5] [--fps 30] [--scale 70] [--samples 32] [--still 0.5] [--save scene.blend] [--blender PATH]
deck:  a record floats down on a record player in orange and pink light, the camera circles and ends above it.
phone: a hand holds a phone with a sunset on it in front of city lights. Needs the free Blender add-on MPFB (it makes the hand). --screen PICTURE puts your own picture on it, --screen FOLDER plays a clip on it (frames from game_look.py).
glass: a cocktail glass with ice and a red drink in front of soft teal and orange lights.
OUTDIR gets 0001.png ... Name that folder as "frames" in the plan of synth_lyric.py.
Exit code 0: rendered. 2: Blender or MPFB is missing or the render failed.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, math, os, shutil, subprocess, sys


def find_blender(p=None):
    for q in [p, os.environ.get('BLENDER'), shutil.which('blender')] + sorted(glob.glob('C:/Program Files/Blender Foundation/*/blender.exe'), reverse=True) + ['/Applications/Blender.app/Contents/MacOS/Blender']:
        if q and os.path.exists(q): return q
    raise OSError('Blender not found: give --blender PATH')


def hand_mesh(G):
    """Right hand and forearm of a CC0 MakeHuman body, posed by the solved grip, in phone space (metres)."""
    import addon_utils, bpy, numpy as np
    n = next((m.__name__ for m in addon_utils.modules() if m.__name__.split('.')[-1] == 'mpfb'), None)
    if not n: raise OSError('NEEDS MPFB')
    import importlib; bpy.context.preferences.use_preferences_save = False; addon_utils.enable(n, default_set=True, persistent=False); HS = importlib.import_module(n + '.services.humanservice').HumanService
    m = HS.create_human(mask_helpers=True, detailed_helpers=False, extra_vertex_groups=False, feet_on_ground=False, scale=.1, macro_detail_dict=dict(gender=.45, age=.5, muscle=.5, weight=.45, proportions=.6, height=.5, cupsize=.4, firmness=.5, race=dict(asian=.33, caucasian=.33, african=.34))); r = HS.add_builtin_rig(m, 'game_engine'); bpy.context.view_layer.update(); bpy.context.view_layer.objects.active = m
    if m.data.shape_keys: bpy.ops.object.shape_key_remove(all=True, apply_mix=True)
    H = np.linalg.inv(np.array(r.matrix_world @ r.data.bones['hand_r'].matrix_local)); rest = {b: H @ np.array(r.matrix_world @ r.data.bones[b].matrix_local) for b in G['rel']}; mv = {b: np.array(G['rel'][b]) @ np.linalg.inv(rest[b]) for b in rest}; names = [g.name for g in m.vertex_groups]; keep, V = {}, []; at = np.array(G['hand']) @ H
    for v in m.data.vertices:
        w = {names[g.group]: g.weight for g in v.groups}; a = sum(x for k, x in w.items() if k in mv or k in ('hand_r', 'lowerarm_r'))
        if 'body' not in w or a < .5: continue
        p = H @ np.array((*v.co, 1.)); t = sum(x for k, x in w.items() if k in mv); q = p * (1 - min(t / a, 1)) + sum(x / a * (mv[k] @ p) for k, x in w.items() if k in mv); keep[v.index] = len(V); V.append(tuple((np.array(G['hand']) @ q)[:3]))
    F = [[keep[i] for i in p.vertices] for p in m.data.polygons if all(i in keep for i in p.vertices)]
    for o in (m, r): bpy.data.objects.remove(o)
    return V, F


def inside(A):
    import bpy, random
    from mathutils import Vector
    random.seed(7); bpy.ops.wm.read_factory_settings(use_empty=True); S = bpy.context.scene; C = S.collection; F = max(2, int(A['seconds'] * A['fps'])); ease = lambda x: (lambda v: v * v * (3 - 2 * v))(max(0, min(1, x)))
    lin = lambda h: tuple((lambda v: v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5)) + (1,)
    def mat(n, c, rough=.5, metal=0, emit=0, trans=0, ior=1.45, coat=0):
        m = bpy.data.materials.new(n); m.use_nodes = True; I = next(x for x in m.node_tree.nodes if x.type == 'BSDF_PRINCIPLED').inputs; I['Base Color'].default_value = lin(c); I['Roughness'].default_value = rough; I['Metallic'].default_value = metal; I['Coat Weight'].default_value = coat; I['IOR'].default_value = ior
        if emit: I['Emission Color'].default_value = lin(c); I['Emission Strength'].default_value = emit
        if trans: I['Transmission Weight'].default_value = trans; m.use_raytrace_refraction = True
        return m
    def put(o, m, par=None): o.data.materials.append(m); C.objects.link(o); o.parent = par; return o
    def box(n, loc, size, m, bev=.01, rot=(0, 0, 0), par=None):
        v = [(a * size[0] / 2, b * size[1] / 2, c * size[2] / 2) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]; me = bpy.data.meshes.new(n); me.from_pydata(v, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]); o = bpy.data.objects.new(n, me); o.location = loc; o.rotation_euler = rot; put(o, m, par); q = o.modifiers.new('b', 'BEVEL'); q.width = min(bev, min(size) * .45); q.segments = 4; return o
    def lathe(n, prof, m, par=None, seg=96, loc=(0, 0, 0)):
        k = len(prof); v = [(math.cos(i / seg * 6.28319) * r, math.sin(i / seg * 6.28319) * r, z) for i in range(seg) for r, z in prof]; f = [(i * k + j, ((i + 1) % seg) * k + j, ((i + 1) % seg) * k + j + 1, i * k + j + 1) for i in range(seg) for j in range(k - 1)]; me = bpy.data.meshes.new(n); me.from_pydata(v, [], f); [setattr(p, 'use_smooth', True) for p in me.polygons]; me.validate(); o = bpy.data.objects.new(n, me); o.location = loc; return put(o, m, par)
    def light(n, e, size, loc, c, tgt=(0, 0, 0)): l = bpy.data.lights.new(n, 'AREA'); l.energy = e; l.size = size; l.color = c; o = bpy.data.objects.new(n, l); C.objects.link(o); o.location = loc; o.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler(); return o
    w = bpy.data.worlds.new('w'); S.world = w; w.use_nodes = True; B = next(x for x in w.node_tree.nodes if x.type == 'BACKGROUND').inputs; cam = bpy.data.cameras.new('cam'); co = bpy.data.objects.new('cam', cam); C.objects.link(co); S.camera = co; cam.dof.use_dof = True; emp = lambda n: (lambda o: (C.objects.link(o), o)[1])(bpy.data.objects.new(n, None))
    if A['view'] == 'deck':
        B[0].default_value = (.35, .10, .12, 1); B[1].default_value = .25; body = mat('body', '#c4523a', .42, coat=.3); dark = mat('dark', '#140c0e', .4); cream = mat('cream', '#efd9bf', .45); metal = mat('metal', '#e8d8cc', .22, 1); table = mat('table', '#d98a62', .75); vin = mat('vinyl', '#0b0a0b', .22, coat=.6); lab = mat('label', '#e8582c', .5)
        me = bpy.data.meshes.new('table'); me.from_pydata([(-9, -9, 0), (9, -9, 0), (9, 9, 0), (-9, 9, 0)], [], [(0, 1, 2, 3)]); put(bpy.data.objects.new('table', me), table); box('case', (0, 0, .13), (1.30, 1.02, .22), body, .04); box('trim', (0, 0, .035), (1.32, 1.04, .03), dark, .01); box('top', (0, 0, .243), (1.24, .96, .012), cream, .02); [box('foot', (x, y, .01), (.10, .10, .03), dark, .01) for x in (-.55, .55) for y in (-.42, .42)]
        lathe('platter', [(0, .250), (.44, .250), (.45, .256), (.45, .275), (.44, .280), (0, .280)], metal, loc=(-.10, 0, 0)); lathe('mat', [(0, .281), (.425, .281), (.425, .285), (0, .285)], dark, loc=(-.10, 0, 0)); lathe('pin', [(0, .335), (.008, .333), (.010, .28)], metal, seg=16, loc=(-.10, 0, 0))
        rec = emp('rec'); prof = [(.012, .004), (.15, .004)] + [(.155 + i * .0035, .004 + (.0014 if i % 2 else 0)) for i in range(76)] + [(.425, .004), (.428, 0), (.425, -.004), (.012, -.004)]; lathe('vinyl', prof, vin, rec, 128); lathe('label', [(.012, .0062), (.145, .0062), (.145, .003)], lab, rec, 64); lathe('ring', [(.075, .0068), (.090, .0068)], cream, rec, 64); box('mark', (.112, 0, .0072), (.05, .012, .001), cream, 0, par=rec); lathe('base', [(0, .33), (.055, .33), (.06, .32), (.06, .25)], dark, seg=40, loc=(.50, .34, 0))
        arm = emp('arm'); arm.location = (.50, .34, .345); cu = bpy.data.curves.new('tube', 'CURVE'); cu.dimensions = '3D'; cu.bevel_depth = .009; sp = cu.splines.new('BEZIER'); P = [(0, .10, 0), (0, -.30, 0), (-.13, -.52, -.012)]; sp.bezier_points.add(2)
        for b, p in zip(sp.bezier_points, P): b.co = p; b.handle_left_type = b.handle_right_type = 'AUTO'
        put(bpy.data.objects.new('tube', cu), metal, arm); box('head', (-.155, -.565, -.022), (.045, .10, .022), dark, .006, (0, 0, -.5), arm); lathe('weight', [(0, -.04), (.032, -.04), (.032, .04), (0, .04)], dark, arm, 32, (0, .13, 0)).rotation_euler = (math.pi / 2, 0, 0); [lathe('knob', [(0, .275), (.030, .275), (.034, .268), (.034, .248)], k, seg=32, loc=(.50 - .10 * i, -.38, 0)) for i, k in enumerate((metal, lab))]
        box('lid', (0, .52, .66), (1.24, .025, .84), mat('lid', '#2a1216', .15, coat=.5), .012, (-.18, 0, 0)); light('key', 150, 1.2, (-2.4, -1.4, 2.4), (1, .52, .26)); light('pink', 90, 1.6, (2.4, -.6, 1.4), (1, .20, .42)); light('rim', 70, 1.2, (.4, 2.6, 1.6), (1, .60, .36)); light('violet', 34, 2, (-1.6, 2.0, .8), (.45, .22, 1)); cam.lens = 38; cam.dof.aperture_fstop = 3.2
    elif A['view'] == 'phone':
        G = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'phone-grip.json'), encoding='utf-8')); V, Fc = hand_mesh(G); hold = emp('hold'); K = 10; me = bpy.data.meshes.new('hand'); me.from_pydata([(a * K, b * K, c * K) for a, b, c in V], [], Fc); [setattr(p, 'use_smooth', True) for p in me.polygons]; me.validate(); skin = mat('skin', '#c98d6e', .44); I = next(x for x in skin.node_tree.nodes if x.type == 'BSDF_PRINCIPLED').inputs; I['Subsurface Weight'].default_value = .10; I['Subsurface Radius'].default_value = (.06, .03, .02); h = put(bpy.data.objects.new('hand', me), skin, hold); q = h.modifiers.new('s', 'SUBSURF'); q.levels = q.render_levels = 2
        def slab(n, w, hh, r, y0, y1, m):
            P_ = [(sx * (w / 2 - r) + r * math.cos(a0 + i * math.pi / 24), sz * (hh / 2 - r) + r * math.sin(a0 + i * math.pi / 24)) for sx, sz, a0 in ((1, 1, 0), (-1, 1, math.pi / 2), (-1, -1, math.pi), (1, -1, math.pi * 1.5)) for i in range(13)]; k = len(P_); v = [(x, y, z) for y in (y0, y1) for x, z in P_]; f = [tuple(range(k)), tuple(range(2 * k - 1, k - 1, -1))] + [(i, i + k, (i + 1) % k + k, (i + 1) % k) for i in range(k)]; e = bpy.data.meshes.new(n); e.from_pydata(v, [], f); uv = e.uv_layers.new(); [setattr(uv.data[l], 'uv', (v[e.loops[l].vertex_index][0] / w + .5, v[e.loops[l].vertex_index][2] / hh + .5)) for l in range(len(e.loops))]; return put(bpy.data.objects.new(n, e), m, hold)
        q = slab('frame', .74, 1.52, .11, -.0425, .0425, mat('frame', '#3a3f4c', .25, 1)); b = q.modifiers.new('b', 'BEVEL'); b.width = .014; b.segments = 3; slab('front', .715, 1.495, .10, -.0436, -.042, mat('front', '#050507', .08, coat=1)); sm = mat('screen', '#000000', .1, coat=.6); T = sm.node_tree; im = T.nodes.new('ShaderNodeTexImage'); im.image = bpy.data.images.load(A['screen'][0])
        if A['screen'][1] > 1: im.image.source = 'SEQUENCE'; v = im.image_user; v.frame_duration = A['screen'][1]; v.frame_start = 1; v.frame_offset = 0; v.use_auto_refresh = True
        I = next(x for x in T.nodes if x.type == 'BSDF_PRINCIPLED').inputs; T.links.new(im.outputs[0], I['Emission Color']); I['Emission Strength'].default_value = 1.5; slab('screen', .675, 1.455, .085, -.0446, -.0438, sm); slab('island', .17, .046, .0229, -.0452, -.0447, mat('island', '#000000', .2)).location = (0, 0, .665)
        B[0].default_value = (.03, .03, .10, 1); B[1].default_value = .5; em = [mat('e%d' % i, c, emit=7) for i, c in enumerate(('#ff7a2a', '#16c4d8', '#ff3f7a', '#ffc46a', '#5a3fff'))]
        for i in range(80): r = .02 + .05 * random.random(); lathe('spot', [(0, -r), (r * .7, -r * .7), (r, 0), (r * .7, r * .7), (0, r)], em[i % 5], seg=12, loc=(random.uniform(-3.6, 3.6), 5 + 3 * random.random(), random.uniform(-3.2, 2.6)))
        light('hot', 44, .8, (2.0, -1.5, 1.1), (1, .56, .38)); light('teal', 34, .7, (-1.7, .9, .5), (.12, .72, 1)); light('rim', 40, .6, (.9, 1.6, 1.3), (1, .25, .52)); light('fill', 26, 1.8, (-1.2, -3.0, -.4), (.62, .56, 1)); cam.lens = 50; cam.dof.aperture_fstop = .9
    else:
        B[0].default_value = (.02, .03, .12, 1); B[1].default_value = .6; gl = mat('glass', '#cfeaff', .02, coat=1); gl.surface_render_method = 'BLENDED'; next(x for x in gl.node_tree.nodes if x.type == 'BSDF_PRINCIPLED').inputs['Alpha'].default_value = .24; drink = mat('drink', '#e0183a', .06, emit=.55, coat=.6); ice = mat('ice', '#a9dcf2', .16, emit=.22, coat=1); bar = mat('bar', '#120c1c', .12, coat=.8)
        me = bpy.data.meshes.new('bar'); me.from_pydata([(-9, -3, 0), (9, -3, 0), (9, 2.2, 0), (-9, 2.2, 0)], [], [(0, 1, 2, 3)]); put(bpy.data.objects.new('bar', me), bar); out = [(0, .0), (.30, .0), (.31, .012), (.08, .035), (.022, .08), (.018, .60), (.05, .66), (.20, .74), (.36, .88), (.42, 1.02), (.44, 1.14)]; lathe('glass', out + [(r - .012, z + .004) for r, z in out[::-1][:4]] + [(.04, .69), (0, .685)], gl); lathe('drink', [(0, .693), (.045, .697), (.185, .752), (.340, .889), (.386, .985), (0, .985)], drink)
        cubes = []; 
        for i in range(6): a = i * 1.05; o = box('ice', (math.cos(a) * .20 * (i > 0), math.sin(a) * .20 * (i > 0), .985 + .02 * (i % 2)), (.135, .135, .135), ice, .022, (random.random() * 3, random.random() * 3, random.random() * 3)); cubes.append((o, tuple(o.location), tuple(o.rotation_euler)))
        lathe('straw', [(.012, 0), (.012, .95)], mat('straw', '#ff8a2a', .4), seg=16, loc=(.10, .05, .74)).rotation_euler = (.12, .42, 0); lathe('cherry', [(0, -.045), (.03, -.035), (.045, 0), (.035, .035), (0, .042)], mat('cherry', '#d0101f', .15, coat=.8), seg=32, loc=(-.20, -.16, 1.05)); BC = ('#ff7a2a', '#16c4d8', '#ff3f7a', '#ffc46a', '#2f5fff')
        em = [mat('e%d' % i, c, emit=9) for i, c in enumerate(BC)]
        for i in range(60): r = .025 + .05 * random.random(); lathe('spot', [(0, -r), (r * .7, -r * .7), (r, 0), (r * .7, r * .7), (0, r)], em[i % 5], seg=12, loc=(random.uniform(-3.4, 3.4), 4 + 2.5 * random.random(), random.uniform(-.2, 4.2)))
        light('teal', 60, 1.2, (-1.8, .8, 1.8), (.10, .80, 1), (0, 0, .9)); light('hot', 70, 1.0, (1.8, .6, 1.4), (1, .30, .20), (0, 0, .9)); light('front', 18, 1.6, (.4, -2.4, 2.0), (1, .80, .70), (0, 0, .9)); light('back', 60, .8, (0, 1.6, 2.2), (1, .35, .55), (0, 0, .95)).data.specular_factor = .15; cam.lens = 50; cam.dof.aperture_fstop = 1.6
    for k in range(1, F + 1):
        u = (k - 1) / (F - 1); e = ease(u); q = lambda o, *p: [o.keyframe_insert(x, frame=k) for x in p]
        if A['view'] == 'deck':
            d = ease((u - .15) / .45); rec.location = (-.10 - .35 * (1 - d), -.12 * (1 - d), .292 + .62 * (1 - d)); rec.rotation_euler = (.55 * (1 - d), .30 * (1 - d), -u * 9); q(rec, 'location', 'rotation_euler'); arm.rotation_euler = (0, 0, -.42 * ease((u - .6) / .3)); q(arm, 'rotation_euler'); a = -1.05 + .75 * e; r = 3.3 - .9 * e; z = 1.15 + 1.75 * ease((u - .35) / .65); p = Vector((math.sin(a) * r * (1 - .72 * ease((u - .35) / .65)), -math.cos(a) * r * (1 - .72 * ease((u - .35) / .65)), z)); t = Vector((-.04, 0, .28))
        elif A['view'] == 'phone':
            w1 = 5.2 * u * A['seconds'] / 2; hold.location = (.012 * math.sin(w1), 0, .016 * math.sin(w1 * 1.3 + 1) - .10 * (1 - ease(u / .3))); hold.rotation_euler = (-.10 + .02 * math.sin(w1 * .9), -.10 + .025 * math.sin(w1 * .7 + 2) + .10 * (1 - ease(u / .3)), .30 - .22 * e); q(hold, 'location', 'rotation_euler'); p = Vector((-.45 + .55 * e, -4.6 + .75 * e, .12)); t = Vector((.06, 0, -.10))
        else:
            for i, (o, l, ro) in enumerate(cubes): o.location = (l[0], l[1], l[2] + .012 * math.sin(u * 9 + i)); o.rotation_euler = (ro[0] + u * .5, ro[1] + u * .4, ro[2]); q(o, 'location', 'rotation_euler')
            a = -.35 + .7 * e; p = Vector((math.sin(a) * 3.3 + .25, -math.cos(a) * 3.3, 1.30 - .25 * e)); t = Vector((.20, 0, .72))
        co.location = p; co.rotation_euler = (t - p).to_track_quat('-Z', 'Y').to_euler(); cam.dof.focus_distance = (t - p).length; q(co, 'location', 'rotation_euler'); cam.dof.keyframe_insert('focus_distance', frame=k)
    R = S.render; R.engine = 'BLENDER_EEVEE'; S.eevee.taa_render_samples = A['samples']; S.eevee.shadow_pool_size = '2048'; S.eevee.use_raytracing = True; R.resolution_x, R.resolution_y, R.resolution_percentage = 1080, 1920, A['scale']; R.fps = A['fps']; S.frame_start, S.frame_end = 1, F; R.use_motion_blur = True; R.motion_blur_shutter = .45; S.view_settings.view_transform = 'AgX'; S.view_settings.look = 'AgX - Punchy'; S.view_settings.exposure = .3; R.image_settings.file_format = 'PNG'; R.filepath = os.path.join(A['out'], '####')
    if A['save']: bpy.ops.wm.save_as_mainfile(filepath=A['save'])
    if A['still'] is not None: S.frame_set(1 + int(A['still'] * (F - 1))); R.filepath = os.path.join(A['out'], 'still.png'); bpy.ops.render.render(write_still=True)
    else: bpy.ops.render.render(animation=True)
    print('SCENE OK')


def screen(a):
    """The picture on the phone: the user's own, or the sunset of this style."""
    if a.screen:
        if not os.path.exists(a.screen): raise OSError('no picture ' + a.screen)
        if not os.path.isdir(a.screen): return os.path.abspath(a.screen), 1
    import tempfile, cv2, numpy as np
    if a.screen:                                                          # a clip: cut every frame to the shape of the screen
        F = sorted(f for f in os.listdir(a.screen) if f.lower().endswith(('.png', '.jpg'))); d = tempfile.mkdtemp(prefix='synth3d')
        if not F: raise OSError('no pictures in ' + a.screen)
        for i, f in enumerate(F): x = cv2.imdecode(np.fromfile(os.path.join(a.screen, f), np.uint8), 1); h, w = x.shape[:2]; c = min(w, int(h * 675 / 1455)); x = x[:, (w - c) // 2:(w + c) // 2]; cv2.imwrite(os.path.join(d, f'{i + 1:04}.png'), cv2.resize(x, (675, 1455), interpolation=cv2.INTER_CUBIC))
        return os.path.join(d, '0001.png'), len(F)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import synth_lyric as sl
    p = os.path.join(tempfile.mkdtemp(prefix='synth3d'), 'screen.png'); cv2.imwrite(p, (np.clip(sl.phone_picture(675, 1455), 0, 1)[..., ::-1] * 255).astype(np.uint8)); return p, 1


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='cmd', required=True); r = s.add_parser('render'); r.add_argument('out'); r.add_argument('--view', choices=('deck', 'glass', 'phone'), default='deck'); r.add_argument('--seconds', type=float, default=2.5); r.add_argument('--fps', type=int, default=30); r.add_argument('--scale', type=int, default=70); r.add_argument('--samples', type=int, default=32); r.add_argument('--still', type=float); r.add_argument('--save'); r.add_argument('--screen'); r.add_argument('--blender'); a = p.parse_args(argv)
    try:
        B = find_blender(a.blender); out = os.path.abspath(a.out); os.makedirs(out, exist_ok=True); A = dict(out=out, view=a.view, seconds=a.seconds, fps=a.fps, scale=a.scale, samples=a.samples, still=a.still, save=a.save and os.path.abspath(a.save), screen=screen(a) if a.view == 'phone' else None); r = subprocess.run([B, '-b', '--factory-startup', '--python-exit-code', '1', '-P', os.path.abspath(__file__), '--', json.dumps(A)], capture_output=True, text=True, errors='replace')
        if 'NEEDS MPFB' in r.stderr + r.stdout: print('ERROR the hand needs the free Blender add-on MPFB (extensions.blender.org). Without it leave "frames" out: the phone is then drawn in 2D'); return 2
        if r.returncode or 'SCENE OK' not in r.stdout: print((r.stdout + r.stderr)[-2500:]); return 2
        print('wrote', out); return 0
    except OSError as e: print('ERROR', e); return 2


if __name__ == '__main__':
    if '--' in sys.argv and sys.argv[-1].startswith('{'): inside(json.loads(sys.argv[-1]))
    else: sys.exit(main())
