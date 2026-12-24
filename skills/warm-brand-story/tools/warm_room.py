"""Render the warm 3D room for warm_story.py with Blender (no window opens, no add-on needed).

Commands: render OUTDIR [--view room|side] [--seconds 3] [--fps 30] [--scale 70] [--samples 32] [--still 0.5] [--picture screen.png] [--save room.blend] [--blender PATH]
room: desk, chair, rug, notes, clock, plant, window light with leaf shadow; the camera pushes in.
side: the desk seen close from the side; coloured glass panels lift off the screen.
OUTDIR gets 0001.png ... Name that folder as "frames" in the plan of warm_story.py.
Exit code 0: rendered. 2: Blender or a file is missing, or the render failed.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, math, os, shutil, subprocess, sys


def find_blender(p=None):
    for q in [p, os.environ.get('BLENDER'), shutil.which('blender')] + sorted(glob.glob('C:/Program Files/Blender Foundation/*/blender.exe'), reverse=True) + ['/Applications/Blender.app/Contents/MacOS/Blender']:
        if q and os.path.exists(q): return q
    raise OSError('Blender not found: give --blender PATH')


def inside(A):
    import bpy, random
    from mathutils import Vector
    random.seed(4); bpy.ops.wm.read_factory_settings(use_empty=True); S = bpy.context.scene; C = S.collection; F = max(2, int(A['seconds'] * A['fps']))
    lin = lambda h: tuple((lambda v: v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4)(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5)) + (1,)
    def mat(n, c, rough=.6, noise=None, emit=0, img=None, glass=0, metal=0, bump=0):
        m = bpy.data.materials.new(n); m.use_nodes = True; t = m.node_tree; b = next(x for x in t.nodes if x.type == 'BSDF_PRINCIPLED'); I = b.inputs; I['Base Color'].default_value = lin(c); I['Roughness'].default_value = rough; I['Metallic'].default_value = metal
        if noise:
            N = t.nodes.new('ShaderNodeTexNoise'); N.inputs['Scale'].default_value = noise[1]; N.inputs['Detail'].default_value = 8; co = t.nodes.new('ShaderNodeTexCoord'); mp = t.nodes.new('ShaderNodeMapping'); mp.inputs['Scale'].default_value = noise[2]; R = t.nodes.new('ShaderNodeValToRGB'); R.color_ramp.elements[0].color = lin(noise[0]); R.color_ramp.elements[1].color = lin(c); R.color_ramp.elements[0].position = .32; R.color_ramp.elements[1].position = .66; t.links.new(co.outputs['Object'], mp.inputs[0]); t.links.new(mp.outputs[0], N.inputs[0]); t.links.new(N.outputs[0], R.inputs[0]); t.links.new(R.outputs[0], I['Base Color'])
            if bump: B = t.nodes.new('ShaderNodeBump'); B.inputs['Strength'].default_value = bump; B.inputs['Distance'].default_value = .02; t.links.new(N.outputs[0], B.inputs['Height']); t.links.new(B.outputs[0], I['Normal'])
        if img: T = t.nodes.new('ShaderNodeTexImage'); T.image = bpy.data.images.load(img); t.links.new(T.outputs[0], I['Emission Color']); I['Emission Strength'].default_value = emit
        elif emit: I['Emission Color'].default_value = lin(c); I['Emission Strength'].default_value = emit
        if glass: I['Alpha'].default_value = glass; m.surface_render_method = 'BLENDED'
        return m
    def link(o, m, par=None): o.data.materials.append(m); C.objects.link(o); o.parent = par; return o
    def box(n, x, y, z, w, d, h, m, bev=.006, rot=(0, 0, 0), par=None):
        v = [(a * w / 2, b * d / 2, c * h / 2) for a in (-1, 1) for b in (-1, 1) for c in (-1, 1)]; me = bpy.data.meshes.new(n); me.from_pydata(v, [], [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]); o = bpy.data.objects.new(n, me); o.location = (x, y, z); o.rotation_euler = rot; link(o, m, par)
        if bev: q = o.modifiers.new('b', 'BEVEL'); q.width = min(bev, min(w, d, h) * .45); q.segments = 3
        return o
    def tube(n, a, b, r, m, par=None, seg=20, r2=None):
        a, b = Vector(a), Vector(b); k = (b - a); l = k.length; r2 = r if r2 is None else r2; v = [(math.cos(i / seg * 6.2832) * q, math.sin(i / seg * 6.2832) * q, z) for z, q in ((0, r), (l, r2)) for i in range(seg)]; f = [(i, (i + 1) % seg, seg + (i + 1) % seg, seg + i) for i in range(seg)] + [tuple(range(seg))[::-1], tuple(range(seg, 2 * seg))]; me = bpy.data.meshes.new(n); me.from_pydata(v, [], f); [setattr(p, 'use_smooth', len(p.vertices) == 4) for p in me.polygons]; o = bpy.data.objects.new(n, me); o.location = a; o.rotation_mode = 'QUATERNION'; o.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(k); return link(o, m, par)
    def leaf(n, x, y, z, l, yaw, tilt, m, par=None):
        v, f, N = [], [], 9
        for i in range(N): u = i / (N - 1); w = l * .17 * math.sin(math.pi * min(1, u * .94 + .05)) ** .8; bend = -l * .55 * u * u; v += [(-w, l * u, bend), (0, l * u, bend - w * .3), (w, l * u, bend)]
        for i in range(N - 1): f += [(3 * i, 3 * i + 1, 3 * i + 4, 3 * i + 3), (3 * i + 1, 3 * i + 2, 3 * i + 5, 3 * i + 4)]
        me = bpy.data.meshes.new(n); me.from_pydata(v, [], f); [setattr(p, 'use_smooth', True) for p in me.polygons]; o = bpy.data.objects.new(n, me); o.location = (x, y, z); o.rotation_euler = (tilt, 0, yaw); return link(o, m, par)
    wall = mat('wall', '#d9cbbd', .9, ('#cfbfae', 3, (1, 1, 1))); white = mat('white', '#f1ebe2', .5); wood = mat('wood', '#b5663a', .38, ('#8a4524', 5, (.7, 9, 9)), bump=.08); dark = mat('dark', '#17181b', .35); org = mat('orange', '#dd6d1c', .55, ('#c95a12', 60, (1, 1, 1)), bump=.12); rug = mat('rug', '#c9581f', 1, ('#8f3510', 90, (1, 1, 1)), bump=1.); floor = mat('floor', '#8a5a3e', .22, ('#6d432c', 4, (.5, 7, 1))); green = mat('green', '#3f7f3c', .5); steel = mat('steel', '#d6d6d8', .28, metal=1); slat = mat('slat', '#8c5a34', .5)
    box('floor', 0, -2, -.05, 12, 10, .1, floor, 0); box('wall', 0, 2.05, 1.6, 12, .1, 3.4, wall, 0); L = [box('left', -3.05, -2, 1.6, .1, 8, 3.4, wall, 0), box('ceiling', 0, -2, 3.3, 12, 10, .1, white, 0)]; [setattr(o, 'visible_shadow', False) for o in L]; box('skirt', 0, 1.985, .06, 12, .03, .12, white)
    for i in range(12): box('slat', -1.55 - i * .085, 1.97, 1.6, .045, .05, 3.2, slat, .004)
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=2, y_subdivisions=2, size=1); r = bpy.context.object; r.scale = (2.9, 1.9, 1); r.location = (.1, .55, .02); r.data.materials.append(rug); box('rugedge', .1, .55, .01, 2.94, 1.94, .02, rug, .01)
    box('desk', 0, 1.45, .76, 1.9, .78, .045, wood, .012); [box('side', s * .90, 1.45, .37, .045, .70, .735, white, .006) for s in (-1, 1)]; box('panel', 0, 1.78, .50, 1.76, .02, .48, white); box('drawer', .62, 1.45, .62, .50, .68, .22, white); box('knob', .62, 1.10, .62, .12, .02, .015, steel)
    scr = bpy.data.objects.new('screen', None); C.objects.link(scr); scr.location = (-.12, 1.58, 1.10); box('mon', 0, 0, 0, .80, .035, .47, dark, .012, par=scr); me = bpy.data.meshes.new('pic'); me.from_pydata([(-.385, -.0205, -.22), (.385, -.0205, -.22), (.385, -.0205, .22), (-.385, -.0205, .22)], [], [(0, 1, 2, 3)]); uv = me.uv_layers.new(); [setattr(uv.data[i], 'uv', q) for i, q in enumerate([(0, 0), (1, 0), (1, 1), (0, 1)])]; link(bpy.data.objects.new('pic', me), mat('pic', '#101010', .3, emit=1.25, img=A['picture']), scr); box('neck', 0, .03, -.26, .07, .03, .12, steel, par=scr); box('foot', 0, 0, -.305, .26, .18, .012, steel, par=scr)
    box('keys', -.12, 1.24, .793, .44, .14, .016, white, .006); [box('key', -.315 + .0325 * a, 1.19 + .031 * b, .805, .026, .024, .008, steel if (a + b) % 7 == 0 else white, .003) for a in range(13) for b in range(4)]; box('mouse', .20, 1.24, .797, .06, .10, .026, white, .012); tube('cup', (.50, 1.52, .785), (.50, 1.52, .875), .038, org, r2=.042)
    for i in range(7): tube('pen', (.66 + .01 * i, 1.60, .80), (.64 + .02 * i, 1.60 + .01 * (i % 3), .97), .005, [org, dark, white, green][i % 4])
    tube('penpot', (.69, 1.60, .785), (.69, 1.60, .88), .040, dark); box('books', -.72, 1.60, .81, .24, .17, .03, org, .004); box('books2', -.71, 1.60, .84, .22, .16, .028, white, .004)
    def plant(x, y, z, s, n, pot): tube('pot', (x, y, z), (x, y, z + .16 * s), .07 * s, pot, r2=.09 * s); [leaf('leaf', x, y, z + .16 * s, s * (.30 + .22 * random.random()), i * 2.4, .5 + .6 * random.random(), green) for i in range(n)]
    plant(-.70, 1.58, .856, .55, 16, white); plant(-1.75, 1.45, 0, 2.6, 22, org); plant(1.75, 1.55, 0, 2.2, 18, white)
    N = [mat('note%d' % i, c, .8) for i, c in enumerate(('#f0a63a', '#f7cf6e', '#e8772e', '#f3e2b0'))]
    for i in range(22): a = random.uniform(-.95, .95); box('note', a, 1.992, 1.62 + .22 * random.random() + .18 * abs(a) + .12 * (i % 3), .082, .004, .082, N[i % 4], .001, (random.uniform(-.12, 0), random.uniform(-.22, .22), 0))
    tube('clock', (.02, 2.0, 2.42), (.02, 1.96, 2.42), .155, dark, seg=48); tube('face', (.02, 1.965, 2.42), (.02, 1.952, 2.42), .140, white, seg=48); box('h1', .02 + .03, 1.948, 2.45, .09, .004, .010, dark, .001, (0, -.8, 0)); box('h2', .02 - .02, 1.946, 2.47, .008, .004, .12, dark, .001, (0, -.2, 0)); [box('tick', .02 + math.sin(i * .5236) * .12, 1.950, 2.42 + math.cos(i * .5236) * .12, .006, .003, .020, dark, 0, (0, i * .5236, 0)) for i in range(12)]
    tube('l0', (.86, 1.62, .785), (.86, 1.62, .80), .07, steel); tube('l1', (.86, 1.62, .80), (1.0, 1.62, 1.22), .009, steel); tube('l2', (1.0, 1.62, 1.22), (.74, 1.55, 1.50), .009, steel); tube('l3', (.77, 1.56, 1.53), (.64, 1.50, 1.42), .030, steel, r2=.085); 
    ch = bpy.data.objects.new('chair', None); C.objects.link(ch); ch.location = (.36, .62, 0); ch.rotation_euler = (0, 0, -.45); v, f, U, W = [], [], 28, 9
    for i in range(U + 1):
        a = math.pi * (-.08 + 1.16 * i / U)
        for j in range(W): h = j / (W - 1); top = .30 * (.62 + .38 * math.sin(max(0, min(math.pi, a)))); rr = .27 + .045 * h; v.append((math.cos(a) * rr * 1.05, -math.sin(a) * rr * .95 + .06, .47 + top * h))
    f = [(i * W + j, i * W + j + 1, (i + 1) * W + j + 1, (i + 1) * W + j) for i in range(U) for j in range(W - 1)]; me = bpy.data.meshes.new('back'); me.from_pydata(v, [], f); [setattr(p, 'use_smooth', True) for p in me.polygons]; o = link(bpy.data.objects.new('back', me), org, ch); q = o.modifiers.new('s', 'SOLIDIFY'); q.thickness = .035; q.offset = 0; q = o.modifiers.new('b', 'BEVEL'); q.width = .014; q.segments = 3; box('seat', 0, .05, .46, .52, .50, .08, org, .038, par=ch); [tube('leg', (a * .17, .05 + b * .16, .43), (a * .25, .05 + b * .24, 0), .013, slat, ch, r2=.009) for a in (-1, 1) for b in (-1, 1)]
    # window behind the camera on the left: bars and leaves throw the shadow
    sun = bpy.data.lights.new('sun', 'SUN'); sun.energy = 6.5; sun.angle = .012; sun.color = (1, .80, .56); so = bpy.data.objects.new('sun', sun); C.objects.link(so); dr = Vector((.62, 1.0, -.46)).normalized(); so.rotation_euler = dr.to_track_quat('-Z', 'Y').to_euler(); hide = mat('hide', '#000000'); P0 = Vector((-.15, 2.0, 1.05)) - dr * 4.4; right = Vector((dr.y, -dr.x, 0)).normalized(); up = right.cross(dr).normalized(); gobo = bpy.data.objects.new('gobo', None); C.objects.link(gobo); gobo.location = P0; gobo.rotation_euler = dr.to_track_quat('-Z', 'Y').to_euler(); G = []
    for x, y, w, h in ((-3.4, 0, 5.0, 9), (3.35, 0, 5.0, 9), (0, 3.0, 9, 4.0), (0, -3.2, 9, 4.0), (0, 0, .05, 9), (0, .22, 9, .045)): G.append(box('bar', x, y, 0, w, h, .02, hide, 0, par=gobo))
    for i in range(16): G.append(leaf('gl', .55 + .5 * random.random(), -.9 + .9 * random.random(), .3, .45 + .35 * random.random(), random.uniform(-1.2, 1.2), .2, hide, gobo))
    for g in G: g.visible_camera = False; g.visible_glossy = False
    for n, e, sz, loc, c, tgt in (('fill', 90, 4.5, (1.5, -3.6, 2.7), (1, .90, .80), (0, 1.5, .8)), ('bounce', 26, 2.5, (-2.2, .2, .5), (1, .62, .38), (0, 1.6, 1)), ('sky', 30, 3, (-2.6, -1.5, 2.8), (.72, .85, 1), (0, 1, .6))): l = bpy.data.lights.new(n, 'AREA'); l.energy = e; l.size = sz; l.color = c; o = bpy.data.objects.new(n, l); C.objects.link(o); o.location = loc; o.rotation_euler = (Vector(tgt) - Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    w = bpy.data.worlds.new('w'); S.world = w; w.use_nodes = True; b = next(x for x in w.node_tree.nodes if x.type == 'BACKGROUND'); b.inputs[0].default_value = (1, .86, .74, 1); b.inputs[1].default_value = .28
    cam = bpy.data.cameras.new('cam'); co = bpy.data.objects.new('cam', cam); C.objects.link(co); S.camera = co; cam.dof.use_dof = True; cam.dof.aperture_fstop = 2.8; side = A['view'] == 'side'; ease = lambda x: x * x * (3 - 2 * x)
    if side:
        K = [mat('g%d' % i, c, .12, glass=.42, emit=.25) for i, c in enumerate(('#7fd6c6', '#4a8fe0', '#8fe0c8', '#5ab0e8', '#9adfd0'))]; B = [mat('u%d' % i, c, .4, glass=.88, emit=.7) for i, c in enumerate(('#e6559a', '#8fe05a', '#f0c23c', '#eef6f4', '#2f6fd0'))]; hold = []
        for i in range(5):
            e = bpy.data.objects.new('sheet', None); C.objects.link(e); e.parent = scr; box('pane', 0, 0, 0, .70 - .03 * i, .004, .40 - .02 * i, K[i], .002, par=e)
            for j in range(7): wd = random.uniform(.10, .30); box('ui', -.28 + wd / 2 + (.30 if j % 3 == 2 else 0), -.006, .15 - j * .046, wd, .003, .020, B[(i + j * 2) % 5], .001, par=e)
            hold.append(e)
        cam.lens = 38
    for k in range(1, F + 1):
        u = (k - 1) / (F - 1); e = ease(u)
        if side:
            for i, h in enumerate(hold): q = ease(max(0, min(1, u * 1.5 - .06 * i))); h.location = (-.05 * i * q + .02 * i, -.03 - (.055 + .085 * i) * q, (.05 + .035 * i) * q); h.rotation_euler = (.05 * q, 0, (.12 - .05 * i) * q); h.keyframe_insert('location', frame=k); h.keyframe_insert('rotation_euler', frame=k)
            p = Vector((-1.18 + .28 * e, .50 + .10 * e, 1.36 - .05 * e)); a = Vector((-.10, 1.34, 1.10)); fd = (Vector((-.12, 1.42, 1.12)) - p).length
        else: p = Vector((.10 - .10 * e, -4.1 + 1.75 * e, 1.30 - .06 * e)); a = Vector((.02, 2, 1.20 - .06 * e)); fd = (Vector((0, 1.5, 1)) - p).length
        co.location = p; co.rotation_euler = (a - p).to_track_quat('-Z', 'Y').to_euler(); cam.dof.focus_distance = fd; co.keyframe_insert('location', frame=k); co.keyframe_insert('rotation_euler', frame=k); cam.dof.keyframe_insert('focus_distance', frame=k)
    if not side: cam.lens = 30
    R = S.render; R.engine = 'BLENDER_EEVEE'; S.eevee.taa_render_samples = A['samples']; S.eevee.shadow_pool_size = '2048'; S.eevee.use_raytracing = True; R.resolution_x, R.resolution_y, R.resolution_percentage = 1080, 1920, A['scale']; R.fps = A['fps']; S.frame_start, S.frame_end = 1, F; R.use_motion_blur = True; R.motion_blur_shutter = .4; S.view_settings.view_transform = 'AgX'; S.view_settings.look = 'AgX - Medium High Contrast'; S.view_settings.exposure = .55; R.image_settings.file_format = 'PNG'; R.filepath = os.path.join(A['out'], '####')
    if A['save']: bpy.ops.wm.save_as_mainfile(filepath=A['save'])
    if A['still'] is not None: S.frame_set(1 + int(A['still'] * (F - 1))); R.filepath = os.path.join(A['out'], 'still.png'); bpy.ops.render.render(write_still=True)
    else: bpy.ops.render.render(animation=True)
    print('ROOM OK')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='cmd', required=True); r = s.add_parser('render'); r.add_argument('out'); r.add_argument('--view', choices=('room', 'side'), default='room'); r.add_argument('--seconds', type=float, default=3); r.add_argument('--fps', type=int, default=30); r.add_argument('--scale', type=int, default=70); r.add_argument('--samples', type=int, default=32); r.add_argument('--still', type=float); r.add_argument('--picture'); r.add_argument('--save'); r.add_argument('--blender'); a = p.parse_args(argv)
    try:
        B = find_blender(a.blender); out = os.path.abspath(a.out); os.makedirs(out, exist_ok=True); pic = a.picture and os.path.abspath(a.picture)
        if pic and not os.path.exists(pic): raise OSError(f'no file {a.picture}')
        if not pic:
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import cv2, warm_story as w; pic = os.path.join(out, '_screen.jpg'); q = w.land(1, 1280, 720)[..., :3].copy(); w.say(q, 'good morning', 640, 340, 90, '#ffffff', 9, {}); cv2.imwrite(pic, (q[..., ::-1].clip(0, 1) * 255).astype('uint8'))
        A = dict(out=out, view=a.view, seconds=a.seconds, fps=a.fps, scale=a.scale, samples=a.samples, still=a.still, picture=pic, save=a.save and os.path.abspath(a.save)); r = subprocess.run([B, '-b', '--factory-startup', '--python-exit-code', '1', '-P', os.path.abspath(__file__), '--', json.dumps(A)], capture_output=True, text=True, errors='replace')
        if r.returncode or 'ROOM OK' not in r.stdout: print((r.stdout + r.stderr)[-2500:]); return 2
        if not a.picture: os.remove(pic)
        print('wrote', out); return 0
    except OSError as e: print('ERROR', e); return 2


if __name__ == '__main__':
    if 'bpy' in sys.modules or '--' in sys.argv and sys.argv[-1].startswith('{'): inside(json.loads(sys.argv[-1]))
    else: sys.exit(main())
