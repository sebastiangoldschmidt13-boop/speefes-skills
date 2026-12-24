"""Block trailer films: an original little story in a soft-lit block world, from one plan file.

  trailer.py ideas                       shot presets, places, acting, moods and three story shapes
  trailer.py check plan.json             reads the plan and names every problem before anything is rendered
  trailer.py make plan.json OUT          three small pictures of each shot on one sheet: OUT/preview.jpg
  trailer.py make plan.json OUT --go --size 4k     the final in 2160x3840, one 4K render at a time on this machine
  trailer.py make plan.json OUT --go     the film: pictures, sound, loudness and flash check, final.mp4, share.mp4, description.txt

The world, the cast and the creatures are the tool's own. It makes no copy of a game, its characters or its trailers.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, contextlib, copy, glob, json, math, os, shutil, subprocess, sys, time
import numpy as np
HERE = os.path.dirname(os.path.abspath(__file__)); SK = os.path.dirname(os.path.dirname(HERE)); sys.dont_write_bytecode = True; sys.path[:0] = [HERE, os.path.join(SK, 'game-beat-edit', 'tools')]
import trailer_motion as M, trailer_scene as W
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'
NOTE = 'NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.'
# places are steps from the subject: right, towards the viewer, up. They turn with the subject.
PRESETS = {
 'hero_push': ('low, slow push towards a standing figure', dict(move='push', **{'from': (-.6, 3.7, .5), 'to': (-.35, 2.8, .75)}, lens=30, fstop=2.0, offset=(0, 0, -.15))),
 'face_close': ('face fills the frame, small drift, very soft background', dict(move='push', **{'from': (-.4, 3.0, 1.35), 'to': (-.25, 2.6, 1.38)}, lens=48, fstop=2.6)),
 'run_track': ('camera runs along in front', dict(move='track', **{'from': (-1.4, 4.2, -.7), 'to': (-2.2, 3.4, -.1)}, lens=28, fstop=2.4, offset=(0, 0, -.3), hand=.03)),
 'orbit': ('half circle round the figure', dict(move='orbit', angle=(-50, 25), radius=(3.8, 3.2), height=(.7, 1.5), lens=32, fstop=2.0)),
 'whip_reveal': ('fast turn from the figure to something behind it', dict(move='whip', whip=(.22, .38), **{'from': (-1.0, 3.4, 1.1), 'to': (-1.2, 3.9, .7)}, lens=24, fstop=3.2, hand=.02)),
 'crane_up': ('rises from the ground to a wide view', dict(move='crane', **{'from': (-1.5, 6, .6), 'to': (-2.5, 11, 5)}, lens=(30, 26), fstop=4)),
 'wide_title': ('high and wide, room for words above', dict(move='crane', **{'from': (-2, 12, 2), 'to': (-3, 15, 4.5)}, lens=(30, 28), fstop=5.6, offset=(0, 0, 1.5)))}
STORIES = [('the light goes out', 'lamp dies in the first second, something glows behind the child, it becomes a friend, the friend wakes the cave, the hill turns out to be alive'), ('the small one and the big one', 'a tiny creature steals the lamp, a run through crystals, it brings the lamp to a sleeping giant, the giant opens one eye, everybody holds still, the giant smiles'), ('one seed', 'a glowing seed falls, the child plants it, nothing, the child turns away, light grows behind, wide view of a valley of light')]
SIZES = {'1080': [1080, 1920], '1440': [1440, 2560], '4k': [2160, 3840]}
LOCK = os.environ.get('GPU4K_LOCK') or os.path.join(os.path.expanduser('~'), '.gpu4k.lock')
@contextlib.contextmanager
def turn_4k(on, lock=None, name='block-trailer-animation', wait=.2):
    """One 4K render at a time: makes the lock folder, waits while somebody else has it, removes only its own."""
    lock = lock or LOCK
    if not on: yield; return
    os.makedirs(os.path.dirname(os.path.abspath(lock)), exist_ok=True); me = f'{name} {os.getpid()}'; said = False
    while True:
        try: os.mkdir(lock); break
        except FileExistsError:
            if not said: print('waiting for the 4K lock', flush=True); said = True
            time.sleep(wait)
    f = os.path.join(lock, 'owner.txt')
    try: open(f, 'w', encoding='utf-8').write(me); yield
    finally:
        if os.path.exists(f) and open(f, encoding='utf-8').read() == me: os.remove(f); os.rmdir(lock)
def subject(S):
    c = S.get('camera', {}); n = c.get('subject', c.get('look')); n = n.split('.')[0] if isinstance(n, str) else None
    for k in ('characters', 'creatures'):
        for q in S.get(k, []):
            if q.get('name', q.get('kind')) == n: p = (q.get('path') or [q])[0]; return np.array(p.get('at', (0, 0, 0)), float), math.radians(p.get('yaw', 0))
    return np.zeros(3), 0.
def expand(P, song=None):
    """Fills presets and moves cuts onto the hits of a song map, at most .15 s."""
    P = copy.deepcopy(P); hits = []
    if song: hits = [n*song['eighth'] for n, s in song['hits'] if s > .45]
    S = P['shots']
    for a, b in zip(S, S[1:]):
        h = min(hits, key=lambda q: abs(q-a['end']), default=None)
        if h is not None and abs(h-a['end']) <= .15: a['end'] = b['start'] = round(h*P.get('fps', 30))/P.get('fps', 30)
    for s in S:
        c = s.get('camera', {})
        if 'preset' not in c: continue
        d = {k: v for k, v in PRESETS[c['preset']][1].items() if k not in c}; at, y = subject(s)
        for k in ('from', 'to'):
            if k in d: r, f, u = d[k]; q = np.array((math.cos(y)*r+math.sin(y)*f, math.sin(y)*r-math.cos(y)*f, u)); d[k] = [round(float(v), 3) for v in (q if d['move'] == 'track' else q+at)]
        s['camera'] = {**d, **c}
    return P
def check(P, song=None):
    """(errors, warnings)"""
    E, H = [], []; S = P.get('shots') or []; fps = P.get('fps', 30)
    if not S: return ['no shots'], []
    for i, s in enumerate(S, 1):
        w = f'shot {i}: '; c = s.get('camera') or {}
        if s.get('place') not in W.PLACES: E.append(w+f"place must be one of {', '.join(W.PLACES)}")
        if s.get('time', 'day') not in W.TIMES: E.append(w+f"time must be one of {', '.join(W.TIMES)}")
        if not isinstance(s.get('start'), (int, float)) or not isinstance(s.get('end'), (int, float)) or s['end'] <= s['start']: E.append(w+'needs start and end in seconds, end after start'); continue
        if c.get('preset') and c['preset'] not in PRESETS: E.append(w+f"no camera preset called {c['preset']}")
        elif not c.get('preset') and c.get('move') not in M.CAMS: E.append(w+f"camera needs a preset or a move: {', '.join(M.CAMS)}")
        if 'look' not in c: E.append(w+'camera needs look: a name or a point')
        N = [q.get('name', q.get('kind')) for q in s.get('characters', [])+s.get('creatures', [])]
        for q in s.get('characters', []):
            if not q.get('name'): E.append(w+'a character has no name')
            for b in q.get('beats', []):
                if b.get('act', 'idle') not in M.POSES: E.append(w+f"no acting called {b['act']}")
                if b.get('mood', 'calm') not in M.MOODS: E.append(w+f"no mood called {b['mood']}")
                if isinstance(b.get('look'), str) and b['look'].split('.')[0] not in N: E.append(w+f"looks at {b['look']}, who is not in this shot")
            if q.get('skin') and not os.path.exists(q['skin']): E.append(w+f"skin file not found: {q['skin']}")
        for q in s.get('creatures', []):
            if q.get('kind', 'glim') not in M.KINDS: E.append(w+f"no creature called {q['kind']}: {', '.join(M.KINDS)}")
        for k in ('look', 'look_to', 'round'):
            if isinstance(c.get(k), str) and c[k].split('.')[0] not in N: E.append(w+f"camera {k} is {c[k]}, who is not in this shot")
        for q in s.get('words', []):
            import beat_3d as BE
            m = BE.missing(q.get('text', ''))
            if m: E.append(w+'letters without a block shape: '+' '.join(m))
        if s['end']-s['start'] > 6: H.append(w+f"{s['end']-s['start']:.1f} s is long: the studied trailers hold 1.75 s at the median")
    for i, (a, b) in enumerate(zip(S, S[1:]), 1):
        if 'end' in a and 'start' in b and abs(a['end']-b['start']) > .5/fps: E.append(f'shot {i} ends at {a["end"]} and shot {i+1} starts at {b["start"]}: no gaps, no overlap')
    if S[0].get('start') != 0: E.append('the first shot must start at 0')
    if E: return E, H
    f = S[0]; ev = [b.get('t', 0) for q in f.get('characters', [])+f.get('creatures', []) for b in q.get('beats', [])]+[k['t'] for q in f.get('characters', []) for k in q.get('flame', [])]+[q.get('t', 0) for q in f.get('particles', []) if q.get('kind') == 'burst']
    if not any(0 < t < 1 for t in ev): H.append('nothing changes in the first second: give the first shot a hook (a flame that dies, a burst, a scare)')
    if not 10 <= S[-1]['end'] <= 60: H.append(f"{S[-1]['end']} s long: 10 to 60 s suits a reel")
    Q = expand(P, song); lands = {}
    for i, s in enumerate(Q['shots'], 1):
        w = f'shot {i}: '; K = M.solve(s, fps); T = s['end']-s['start']; A = K['camera']; L = lands.setdefault(s['place'], W.land(s['place'], P.get('seed', 1))[0])
        hit = [n for n, r in enumerate(A) if tuple(int(math.floor(v)) for v in r[:3]) in L]
        if hit: E.append(w+f'the camera is inside the ground or a wall at {hit[0]/fps:.2f} s')
        for q in s.get('characters', [])+s.get('creatures', []):
            n = q.get('name', q.get('kind'))
            if q.get('off_screen') or s['camera'].get('move') == 'whip': continue
            seen = [M.project(A[int(u*(len(A)-1))], K['seen'](n, u*T)) for u in (.1, .5, .9)]; ins = [p is not None and abs(p[0]) < .92 and abs(p[1]) < .92 for p in seen]
            if n == s['camera'].get('look') and not all(ins): E.append(w+f'{n} is what the camera looks at, but leaves the picture')
            elif not any(ins): H.append(w+f'{n} is never in the picture: move it, or set off_screen')
        for q in s.get('words', []):
            z = q.get('size', .09); L_ = max(len(t) for t in q['text'].split('|'))*6*z/2; e = [M.project(A[-1], np.array(q['at'], float)+(x, 0, 0)) for x in (-L_, L_)]
            if any(p is None or abs(p[0]) > .9 for p in e): E.append(w+f"the words {q['text']} do not fit the picture: smaller size or further away")
    return E, H
def whole(f, size=None):
    """True when the picture file exists, opens to its last byte and has the right size."""
    from PIL import Image
    try:
        with Image.open(f) as im: im.load(); return size is None or im.size == tuple(size)
    except (OSError, SyntaxError, ValueError): return False
def frames(P, i, out, which, exe=None, engine='eevee', scale=100, samples=48, tell=None):
    """Runs Blender in the background for one shot. One more try for missing pictures.
    Blender only logs 'Shadow buffer full' and goes on, and then the light flickers from picture to picture. So the log is read: the whole shot is made again with half the shadow detail, or the render stops."""
    import beat_3d as BE
    os.makedirs(out, exist_ok=True); j, lg, sf = (os.path.join(out, x) for x in ('job.json', 'blender.log', 'shadow.txt')); every = sorted(set(which) | {int(f[:-4]) for f in os.listdir(out) if f[:-4].isdigit() and f.endswith('.png')}); size = P.get('size', [1080, 1920]); miss = list(which); again = 0
    sh = float(open(sf).read()) if os.path.exists(sf) else 1.; full = lambda: os.path.exists(lg) and 'Shadow buffer full' in open(lg, encoding='utf-8', errors='replace').read()
    while True:
        if full():
            if sh <= .25: raise SystemExit(f'shot {i+1}: the shadows do not fit in memory, the light would flicker: fewer lamps, or a smaller size')
            sh /= 2; open(sf, 'w').write(str(sh)); os.remove(lg); miss = every; [os.remove(os.path.join(out, f'{n:05}.png')) for n in every if os.path.exists(os.path.join(out, f'{n:05}.png'))]; print(f'shot {i+1}: shadows did not fit, the whole shot again with shadow detail {sh}', flush=True)
        json.dump(dict(plan={k: v for k, v in P.items() if k != 'shots'}, shot=P['shots'][i], engine=engine, scale=scale, samples=samples, size=size, shadow=sh, frames=miss), open(j, 'w', encoding='utf-8'))
        with open(lg, 'a', encoding='utf-8') as f: r = subprocess.run([BE.blender(exe), '-b', '--factory-startup', '--python-exit-code', '3', '--python', os.path.join(HERE, 'trailer_scene.py'), '--', j, out], stdout=f, stderr=subprocess.STDOUT)
        if full(): continue
        miss = [n for n in every if not whole(os.path.join(out, f'{n:05}.png'))]
        if not miss or again: break
        again = 1
    if r.returncode or miss: raise SystemExit(f'shot {i+1}: Blender stopped, {len(miss)} pictures missing\n'+open(lg, encoding='utf-8', errors='replace').read()[-1500:])
def sheet(rows, out, w=270):
    from PIL import Image, ImageDraw
    I = [[Image.open(f).convert('RGB') for f in r] for r in rows]; h = int(w*I[0][0].height/I[0][0].width); n = max(map(len, I)); s = Image.new('RGB', (w*len(I)+4*(len(I)-1), h*n), (16, 16, 18))
    for x, r in enumerate(I):
        for y, im in enumerate(r): s.paste(im.resize((w, h), 1), (x*(w+4), y*h))
        ImageDraw.Draw(s).text((x*(w+4)+8, 6), str(x+1), fill=(255, 255, 255))
    s.save(out, quality=92); return out
def cues(P):
    """Sound events in film time: a soft whoosh on each cut, then the sounds of the plan, then feet and landings read from the motion."""
    S = P['shots']; E = []; add = lambda t, n, g=.5, pan=0, **k: E.append(dict(t=round(max(0, t), 3), sound=n, gain=g, pan=pan, **k)); fps = P.get('fps', 30)
    for i, s in enumerate(S):
        if i: add(s['start'], s.get('cut_sound', 'pass'), .5)
        for q in s.get('sounds', []): add(s['start']+q['t'], q['sound'], q.get('gain', .6), q.get('pan', 0), **{k: q[k] for k in ('len',) if k in q})
        for q in s.get('words', []): [add(s['start']+q.get('t', 0)+k*q.get('lag', .045), 'pop', .3) for k in range(0, len(q['text'].replace('|', '').replace(' ', '')), 2)]
        for c in s.get('characters', []):
            if any(b.get('act') in M.STEP for b in c.get('beats', [])):
                r = M.act(c, s['end']-s['start'], fps); th = r['thighR'][:, 0]; [add(s['start']+k/fps, 'step', .35) for k in range(1, len(th)-1) if abs(th[k]) >= abs(th[k-1]) and abs(th[k]) > abs(th[k+1]) and abs(th[k]) > 20]
    m = P.get('sound', {}); return dict(style='block-trailer-animation', voice=m.get('voice', 'block'), job='reel', seconds=S[-1]['end'], bpm=m.get('bpm', 80), end_hit=m.get('end_hit', S[-1]['start']+.4), loop=bool(m.get('loop')), game_sounds=False, events=sorted(E, key=lambda e: e['t']), music_db=m.get('music_db', 0), sfx_db=m.get('sfx_db', 0))
def run(*a, ok=False):
    r = subprocess.run([str(x) for x in a], capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode and not ok: raise SystemExit(f'{os.path.basename(str(a[1] if "python" in str(a[0]).lower() else a[0]))} failed\n'+(r.stdout+r.stderr)[-1500:])
    return r
def make(P, out, go=False, song=None, ff=FF, exe=None, engine='eevee', scale=None, samples=None, only=None, mb=28, size=None):
    E, H = check(P, song); [print('note:', h) for h in H]
    if E: raise SystemExit('\n'.join('fix: '+e for e in E))
    Q = expand(P, song); fps = Q.get('fps', 30); Q['size'] = SIZES[size] if size and go else Q.get('size', SIZES['1080']) if go else SIZES['1080']; os.makedirs(out, exist_ok=True); json.dump(Q, open(os.path.join(out, 'plan.used.json'), 'w', encoding='utf-8'), indent=1); sh = [i for i in range(len(Q['shots'])) if not only or i+1 in only]; n = [int(round(s['end']*fps))-int(round(s['start']*fps)) for s in Q['shots']]
    if not go:
        R = []
        for i in sh: d = os.path.join(out, 'preview', f'{i+1:02}'); shutil.rmtree(d, True); w = [int(n[i]*u) for u in (.12, .5, .9)]; frames(Q, i, d, w, exe, engine, scale or 40, samples or 24); R.append([os.path.join(d, f'{k:05}.png') for k in w]); print(f'shot {i+1} seen')
        print(sheet(R, os.path.join(out, 'preview.jpg'))); return
    with contextlib.ExitStack() as st:
        held = False
        for i in sh:                                                 # a shot is rendered again only when its part of the plan changed
            d = os.path.join(out, 'frames', f'{i+1:02}'); key = json.dumps([Q['shots'][i], {k: v for k, v in Q.items() if k not in ('shots', 'title', 'sound')}, engine, scale or 100, samples or 48, [os.path.getmtime(os.path.join(HERE, f)) for f in ('trailer_scene.py', 'trailer_motion.py')]]); kf = os.path.join(d, 'key.txt')
            if not (os.path.exists(kf) and open(kf, encoding='utf-8').read() == key): shutil.rmtree(d, True)
            os.makedirs(d, exist_ok=True); z = [int(v*(scale or 100)/100) for v in Q['size']]; w = [k for k in range(n[i]) if not whole(os.path.join(d, f'{k:05}.png'), z)]; open(kf, 'w', encoding='utf-8').write(key)
            if w:
                if not held: st.enter_context(turn_4k(max(Q['size'])*(scale or 100)/100 > 3000)); held = True   # one turn for the whole film: a turn per shot would have to be won again each time
                frames(Q, i, d, w, exe, engine, scale or 100, samples or 48)
            print(f'shot {i+1}: {n[i]} pictures', flush=True)
    if only: return
    seg = []; w, h = Q.get('size', [1080, 1920])
    for i in range(len(n)): f = os.path.join(out, 'frames', f'{i+1:02}.mp4'); run(ff, '-v', 'error', '-y', '-framerate', fps, '-i', os.path.join(out, 'frames', f'{i+1:02}', '%05d.png'), '-frames:v', n[i], '-vf', f'scale={w}:{h}:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-profile:v', 'high', '-crf', 15, '-preset', 'slow', '-color_range', 'tv', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', f); seg.append(f)
    lst = os.path.join(out, 'frames', 'list.txt'); open(lst, 'w', encoding='utf-8').write(''.join(f"file '{os.path.basename(f)}'\n" for f in seg)); pic = os.path.join(out, 'picture.mp4'); run(ff, '-v', 'error', '-y', '-f', 'concat', '-safe', 0, '-i', lst, '-c', 'copy', pic)
    RS = os.path.join(SK, 'video-style-studio', 'tools', 'reel_sound.py'); cf = os.path.join(out, 'cues.json'); so = os.path.join(out, 'sound'); json.dump(cues(Q), open(cf, 'w', encoding='utf-8'), indent=1); print(run(sys.executable, RS, 'make', cf, so, '--ffmpeg', ff).stdout[-300:].strip()); fin = os.path.join(out, 'final.mp4'); run(sys.executable, RS, 'mux', pic, os.path.join(so, 'mix.wav'), fin, '--ffmpeg', ff)
    a = run(sys.executable, RS, 'check', cf, so, '--video', fin, '--ffmpeg', ff, ok=True); b = run(sys.executable, os.path.join(SK, 'motion-colour', 'tools', 'motion_colour.py'), 'flash', fin, '--ffmpeg', ff, ok=True); print('sound:', (a.stdout+a.stderr).strip()[-600:]); print('flash:', (b.stdout+b.stderr).strip()[-300:])
    T = Q['shots'][-1]['end']; k = max(600, int(mb*8000/T*.90)-192); k = min(k, 14000); share = os.path.join(out, 'share.mp4'); run(ff, '-v', 'error', '-y', '-i', fin, '-vf', "scale='min(1080,iw)':-2:flags=lanczos", '-c:v', 'libx264', '-crf', 19, '-maxrate', f'{k}k', '-bufsize', f'{k}k', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', share); size = os.path.getsize(share)/1e6
    open(os.path.join(out, 'description.txt'), 'w', encoding='utf-8').write(f"{Q.get('title', 'Block film')}\n\nAn original animated short. World, characters and sound made from scratch.\n\n{NOTE}\n"); sheet([[os.path.join(out, 'frames', f'{i+1:02}', f'{int(n[i]*u):05}.png') for u in (.12, .5, .9)] for i in range(len(n))], os.path.join(out, 'sheet.jpg')); print(f'{fin}\n{share} {size:.1f} MB')
    if a.returncode or b.returncode or size > mb: raise SystemExit('the film is written, but a check failed: read the lines above')
def ideas():
    print('CAMERA PRESETS'); [print(f'  {k:12} {v[0]}') for k, v in PRESETS.items()]; print('PLACES      ', ', '.join(W.PLACES)); print('TIMES       ', ', '.join(W.TIMES)); print('CHARACTERS  ', ', '.join(W.CLOTH)); print('CREATURES   ', ', '.join(M.KINDS)); print('ACTING      ', ', '.join(M.POSES)); print('MOODS       ', ', '.join(M.MOODS)); print('PARTICLES    motes, petals, trail, burst'); print('STORIES'); [print(f'  {a}: {b}') for a, b in STORIES]
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); s.add_parser('ideas'); q = s.add_parser('check'); q.add_argument('plan'); q.add_argument('--song'); q = s.add_parser('make'); q.add_argument('plan'); q.add_argument('out'); q.add_argument('--go', action='store_true'); q.add_argument('--song', help='map made by game-beat-edit song_map.py: cuts move onto its hits'); q.add_argument('--engine', choices=['eevee', 'cycles'], default='eevee'); q.add_argument('--size', choices=list(SIZES), help='4k is 2160x3840. Films only, previews stay small'); q.add_argument('--scale', type=int); q.add_argument('--samples', type=int); q.add_argument('--only', help='shots, like 2,4'); q.add_argument('--ffmpeg', default=FF); q.add_argument('--blender'); a = p.parse_args(argv)
    if a.c == 'ideas': ideas(); return 0
    P = json.load(open(a.plan, encoding='utf-8')); song = json.load(open(a.song, encoding='utf-8')) if a.song else None
    if a.c == 'check': E, H = check(P, song); [print('fix: '+e) for e in E]; [print('note: '+h) for h in H]; print('not ready' if E else 'ready'); return int(bool(E))
    make(P, a.out, a.go, song, a.ffmpeg, a.blender, a.engine, a.scale, a.samples, [int(v) for v in a.only.split(',')] if a.only else None, size=a.size); return 0
if __name__ == '__main__': sys.exit(main())
