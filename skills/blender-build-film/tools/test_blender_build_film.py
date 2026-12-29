"""Tests for the build film tools. No network: models are made here. Needs Blender and ffmpeg, about a minute. With --blender also a whole small film, five to nine minutes. Run: python tools/test_blender_build_film.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, hashlib, io, json, os, subprocess, sys, tempfile
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); sys.dont_write_bytecode = True
MODELS = '''
import bpy, bmesh, math, sys
out = sys.argv[-1]; new = lambda: bpy.ops.wm.read_factory_settings(use_empty=True)
def mat(n, c, m=0, e=0): x = bpy.data.materials.new(n); b = x.node_tree.nodes["Principled BSDF"]; b.inputs["Base Color"].default_value = (*c, 1); b.inputs["Metallic"].default_value = m; b.inputs["Emission Color"].default_value = (*c, 1); b.inputs["Emission Strength"].default_value = e; return x
def cube(n, at, s, m): bpy.ops.mesh.primitive_cube_add(size=1, location=at); o = bpy.context.object; o.name = n; o.scale = s; o.data.materials.append(m); return o
new(); a, b, c = mat("red", (.8, .1, .05)), mat("steel", (.7, .7, .7), 1), mat("lamp", (1, .8, .3), 0, 4)
cube("base", (0, 0, .5), (2, 2, 1), a); cube("tower", (0, 0, 2), (1, 1, 2), b); cube("light", (0, 0, 3.2), (.6, .6, .4), c); cube("stage", (0, 0, -.02), (30, 30, .02), a); cube("hidden", (5, 0, 1), (1, 1, 1), a).hide_render = True
bpy.context.scene.collection.objects.link(o := bpy.data.objects.new("pipe", bpy.data.curves.new("pipe", "CURVE"))); o.data.dimensions = "3D"; o.data.bevel_depth = .08; s = o.data.splines.new("POLY"); s.points.add(1); s.points[0].co = (1.2, 0, 0, 1); s.points[1].co = (1.2, 0, 2, 1); o.data.materials.append(b)
bpy.ops.wm.save_as_mainfile(filepath=out + "/few.blend")
new(); a, b = mat("wall", (.6, .3, .2)), mat("glass", (.5, .7, .9))
for z in range(10):
    for i in range(30): t = i / 30 * 6.283; cube(f"brick_{z}_{i}", (3 * math.cos(t), 3 * math.sin(t), .2 + z * .4), (.3, .55, .38), a if i % 3 else b).rotation_euler.z = t
bpy.ops.export_scene.gltf(filepath=out + "/many.glb")
new(); bpy.ops.mesh.primitive_monkey_add(size=2); o = bpy.context.object; bm = bmesh.new(); bm.from_mesh(o.data)
bm.free(); bpy.data.objects.remove(o); bpy.ops.mesh.primitive_torus_add(major_radius=1, minor_radius=.35); bpy.ops.wm.obj_export(filepath=out + "/welded.obj")
new(); m = mat("p", (.2, .5, .8)); [cube(f"c{i}", (i * 1.5, 0, .5 + i * .2), (1, 1, 1), m) for i in range(12)]; bpy.ops.object.select_all(action="SELECT"); bpy.ops.object.join(); bpy.ops.export_scene.fbx(filepath=out + "/loose.fbx")
'''

if __name__ == '__main__':                                                       # the tools start worker processes, which load this file again
    T = tempfile.mkdtemp(); os.environ['BUILD_FILM_WORK'] = os.path.join(T, 'work'); import build_film as F, build_plan as B, build_sound as N, build_look as K; F.WORK = os.environ['BUILD_FILM_WORK']; J = lambda *p: os.path.join(T, *p); n = 0


    def ok(c, w):
        global n; n += 1; print('ok  ' if c else 'FAIL', w, flush=True)
        if not c: print(o if 'o' in globals() else ''); sys.exit(1)


    def cli(*a):
        o = io.StringIO()
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(o): c = F.main([str(x) for x in a])
        return c, o.getvalue()


    # order and time, without Blender
    box = lambda n, at, s, **k: dict(name=n, at=list(at), lo=[a - b / 2 for a, b in zip(at, s)], hi=[a + b / 2 for a, b in zip(at, s)], size=list(s), diag=float(np.linalg.norm(s)), faces=6, mats={'m': 1.}, stuff='metal', see=.6, hides=0, **k)
    L = [box('roof', (0, 0, 3), (2, 2, .4)), box('ground', (0, 0, .2), (3, 3, .4)), box('wall', (0, 0, 1.6), (2, 2, 2.4))] + [box(f'bolt_{i}', (np.cos(i), np.sin(i), .5), (.1, .1, .1)) for i in range(9)]; P = B.draft(L, 'x.glb'); O = [s['parts'][0] for s in P['steps']]
    ok(O.index('ground') < O.index('wall') < O.index('roof'), 'what carries comes before what stands on it'); ok(any(s['move'] == 'run' and len(s['parts']) == 9 for s in P['steps']), 'nine equal bolts become one run'); C = B.compile_(P, L); ok(set(C['fly']) == set(range(12)), 'every part flies exactly once')
    e = [x for x in C['ev'] if x['k'] == 'snap']; ok(all(abs(x['t'] / (C['beat'] / 8) - round(x['t'] / (C['beat'] / 8))) < .27 for x in e), 'contacts lie on the beat grid'); ok(all(q['grab'] < q['land'] for q in C['fly'].values()), 'nothing lands before it is grabbed')
    M = B.Motion(P, L); ok(all(np.allclose(M.path[i]['at'][M.path[i]['land'] - M.path[i]['f0']], L[i]['at']) for i in M.path), 'each part sits in its place on the contact frame'); ok(max(np.abs(M.project(np.array(q), i)[0][0] - M.W / 2) for i in range(0, C['frames'], 25) for q in (M.lo, M.hi)) < M.W * .75, 'the camera keeps the model in the picture')
    a = np.array([M.cur[s['grab']] for s in C['steps']]); b = np.array([M.project(M.where(s['parts'][0], s['grab']), s['grab'])[0] for s in C['steps']]); ok(np.abs(a - np.clip(b, [M.W * .05, M.H * .06], [M.W * .94, M.H * .90])).max() < 2, 'the pointer is on the part when it grabs')
    def bad(w, f): Q = json.loads(json.dumps(P)); f(Q); R = B.check(Q, L); ok(any(w in r[2] for r in R if r[0] == 'FAIL'), 'the check says: ' + w)
    bad('never arrive', lambda Q: Q['steps'].pop()); bad('twice', lambda Q: Q['steps'][0]['parts'].append(Q['steps'][1]['parts'][0])); bad('use drag', lambda Q: Q['steps'][0].update(move='jump')); bad('no free part', lambda Q: Q['steps'][0]['parts'].append('nothing*')); bad('at least 0.5', lambda Q: Q['steps'][0].update(beats=.1)); bad('not a colour', lambda Q: Q['look'].update(clay='red')); bad('no material', lambda Q: Q['paint'][0].update(materials=['zinc'])); bad('use rim', lambda Q: Q['lights'][0].update(lamps=['sun']))
    ok(cli('make', J('no.json'), J('o'))[0] == 2 and cli('inspect', J('no.glb'))[0] == 2, 'a missing file ends with code 2')

    # Blender's log: full shadow memory stops the film and names the pictures
    W = 'Error: Shadow buffer full, may result in missing shadows and lower performance. (2061 / 2048)\n'; log = 'Blender 5.2\nFRAME 00041\nSaved\nFRAME 00042\n' + W * 3 + 'FRAME 00043\n' + W + 'Saved\nFRAME 00044\nSaved\nFRAME 00050\n' + W; ok(F.shadowless(log) == [42, 43, 50] and F.shadowless('FRAME 00001\nSaved\n') == [] and F.runs([42, 43, 50]) == '42-43, 50', 'a full shadow memory is found in the log, at the right pictures')
    class Fake:
        text = log
        def __init__(s, c, stdout, **k): stdout.write(s.text); stdout.close(); [open(J('pics', f'{i:05}.jpg'), 'w').close() for i in json.load(open(c[-1]))['frames']]
        def wait(s): return 0
    real = F.subprocess.Popen; F.subprocess.Popen = Fake
    try:
        try: F.frames3d('x', [41, 42, 43, 44, 50], J('pics'), 1, 100, 1); m = ''
        except ValueError as e: m = str(e)
        ok('42-43, 50' in m and sorted(f[:5] for f in os.listdir(J('pics')) if f.endswith('jpg')) == ['00041', '00044'], 'the film stops, names them and keeps only the good pictures')
        Fake.text = 'FRAME 00042\nSaved\n'; F.frames3d('x', [41, 42, 43, 44, 50], J('pics'), 1, 100, 1); ok(len([f for f in os.listdir(J('pics')) if f.endswith('jpg')]) == 5, 'a clean log goes through')
    finally: F.subprocess.Popen = real

    # four very different models
    open(J('m.py'), 'w').write(MODELS); r = subprocess.run([F.exe(), '-b', '--factory-startup', '--python-exit-code', '3', '--python', J('m.py'), '--', T], capture_output=True, text=True, errors='replace'); ok(r.returncode == 0, 'test models are made'); S = lambda f: hashlib.sha1(open(J(f), 'rb').read()).hexdigest(); before = {f: S(f) for f in ('few.blend', 'many.glb', 'welded.obj', 'loose.fbx')}
    I, _ = F.scan(J('few.blend')); q = [p['name'] for p in I['parts']]; ok(sorted(p['name'] for p in I['parts'] if not p.get('stage')) == ['base', 'light', 'pipe', 'tower'] and 'hidden' not in q, 'few.blend: four parts, a curve counts once, the floor is left out, hidden things stay away'); g = {m['name']: m for m in I['parts'][0]['matinfo']}; ok(g['lamp']['glow'] and g['steel']['stuff'] == 'metal' and not g['red']['glow'], 'lamps and metal are recognised')
    I, _ = F.scan(J('many.glb')); ok(len(I['parts']) == 300, 'many.glb: 300 parts'); D = B.draft(I['parts'], J('many.glb')); t = B.compile_(D, I['parts']); ok(len(t['fly']) == 300 and t['sec'] < 40, f"many.glb: a plan with {len(D['steps'])} steps and {t['sec']:.0f} s")
    I, _ = F.scan(J('welded.obj')); ok(I['whole'] and 8 <= len(I['parts']) <= 24, f"welded.obj: one mesh, cut into {len(I['parts'])} blocks"); I, _ = F.scan(J('loose.fbx')); ok(len(I['parts']) == 12, 'loose.fbx: one object, twelve loose pieces'); ok(before == {f: S(f) for f in before}, 'no input file was changed')

    if '--blender' not in sys.argv: print(n, 'tests passed (the whole small film is skipped, it needs --blender)'); sys.exit(0)
    # a whole small film, 4K in the end
    c, o = cli('plan', J('few.blend'), J('plan.json'), '--seconds', '14'); ok(c == 0, 'a plan is written'); P = json.load(open(J('plan.json'))); P.update(size=[270, 480], fps=30, wire=1, settle=1, hero=dict(beats=3)); json.dump(P, open(J('plan.json'), 'w')); c, o = cli('make', J('plan.json'), J('out'), '--jobs', '1'); ok(c == 0 and os.path.getsize(J('out', 'sheet.jpg')) > 3000, 'the preview is drawn'); ok(cli('make', J('plan.json'), os.path.join(H, 'x'))[0] == 2, 'a work folder inside the skills is refused')
    c, o = cli('make', J('plan.json'), J('out'), '--go', '--jobs', '1', '--samples', '4', '--size', '4k', '--render', '270'); ok(os.path.exists(J('out', 'final.mp4')) and 'not native' in o, 'the film is made and enlarged material is named'); s = subprocess.run([F.FF, '-hide_banner', '-i', J('out', 'final.mp4')], capture_output=True, text=True, errors='replace').stderr; ok('2160x3840' in s and 'bt709' in s and 'unknown' not in s.split('Video:')[1].split(' fps')[0] and 'High' in s, 'the master is 2160x3840, H.264 High, bt709'); ok('snaps within one frame' in o and ' | FAIL' not in o, 'sounds lie on the contacts, few flashes: ' + next(x for x in o.splitlines() if 'snaps within' in x)); i, p = __import__('edit_sound').loud(J('out', 'final.mp4')); ok(-15.5 < i < -12.5 and p <= -1, f'{i} LUFS, peak {p} dBTP'); ok(os.path.getsize(J('out', 'share.mp4')) < 28e6, 'share.mp4 is under 28 MB')
    C = B.compile_(F.loadplan(J('plan.json')), F.scan(J('few.blend'))[0]['parts']); C['ev'] = [dict(x, t=x['t'] + .11) for x in C['ev']]; ok(not N.sync(J('out', 'final.mp4'), C, F.FF)['ok'], 'the proof notices a sound that is 110 ms off')
    k = os.path.getmtime(J('out', 'pictures-270', '00005.jpg')); cli('make', J('plan.json'), J('out'), '--go', '--size', '4k', '--render', '270'); ok(k == os.path.getmtime(J('out', 'pictures-270', '00005.jpg')), 'nothing is rendered twice')
    import soundfile; x = np.zeros(48000 * 40); u = np.arange(4800) / 48000; [x.__setitem__(slice(int(b * 24000), int(b * 24000) + 4800), np.sin(2 * np.pi * 55 * u) * np.exp(-u * 30) * (.9 if b > 30 else .2)) for b in range(78)]; x += np.random.default_rng(1).normal(0, .004, len(x)); soundfile.write(J('song.wav'), x, 48000); s = N.song(J('song.wav'), 120, None, F.FF, 6); ok(s['bpm'] == 120 and abs((s['start'] * 2) % 1 - .0) < .12 or abs((s['start'] * 2) % 1 - 1) < .12, 'the grid of a song is found and the film starts on a beat')
    print(n, 'tests passed')
