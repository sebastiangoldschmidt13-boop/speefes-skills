"""A film of any 3D model being built: parts fly in, a mouse pointer grabs them, they click together, paint, lamps, turntable. Needs Blender 5 (free) and ffmpeg.

  build_film.py inspect MODEL                  parts, sizes, what is hidden inside, and the build order it would take. Writes views.jpg with camera angles
  build_film.py plan MODEL plan.json           a first plan. --seconds N for the whole film (30), --bpm N, --split auto|loose|slices|no
  build_film.py check plan.json                FAIL and WARN before anything is rendered
  build_film.py make plan.json OUT             preview: sheet.jpg, one picture for every kind of moment, and sound.wav
  build_film.py make plan.json OUT --go        the film: final.mp4 and share.mp4 (under 28 MB). Run it in the background
  build_film.py make plan.json OUT --go --size 4k    the same in 2160x3840. --render 1440 draws only the 3D smaller and enlarges it; pointer, effects and text stay full size
  build_film.py make plan.json OUT --draft     the whole film small and fast, to judge the rhythm

MODEL is .blend, .glb, .gltf, .fbx, .obj, .stl or .ply. It is only read. --music FILE lays your song under it, on its own beat.
Exit code 0: done. 1: a FAIL in the plan or in the finished film. 2: a file or program is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, hashlib, json, math, os, re, shutil, subprocess, sys, time
sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__)); PACK = os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE] + [os.path.join(PACK, *p) for p in (('game-beat-edit', 'tools'), ('motion-colour', 'tools'))]
import build_plan as B
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'; WORK = os.environ.get('BUILD_FILM_WORK') or os.path.join(os.path.expanduser('~'), 'speefe-work', 'blender-build-film'); SIZES = dict(hd=1080, qhd=1440, **{'4k': 2160}); KINDS = ('.blend', '.glb', '.gltf', '.fbx', '.obj', '.stl', '.ply')


def exe():
    import beat_3d
    return beat_3d.blender()


def run3d(job, folder, tag='job'):
    os.makedirs(folder, exist_ok=True); j = os.path.join(folder, tag + '.json'); json.dump(job, open(j, 'w', encoding='utf-8')); r = subprocess.run([exe(), '-b', '--factory-startup', '--python-exit-code', '3', '--python', os.path.join(HERE, 'build_3d.py'), '--', j], capture_output=True, text=True, errors='replace', env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}); open(os.path.join(folder, tag + '.log'), 'w', encoding='utf-8').write(r.stdout + r.stderr); return r


def why(r): L = [x for x in (r.stdout + r.stderr).splitlines() if x.strip()]; e = [x for x in L if 'Error' in x or 'error' in x]; return ' | '.join((e or L)[-4:])[-900:]


def scan(model, split='auto', blocks=18):
    """Parts of the model. Kept in the work folder until the file or the way it is split changes."""
    model = os.path.abspath(model)
    if not os.path.exists(model): raise FileNotFoundError(model)
    if os.path.splitext(model)[1].lower() not in KINDS: raise ValueError(f'{model}: use ' + ' '.join(KINDS))
    s = os.stat(model); k = hashlib.sha1(f'{model}|{s.st_size}|{s.st_mtime_ns}|{split}|{blocks}|5'.encode()).hexdigest()[:8]; d = os.path.join(WORK, os.path.splitext(os.path.basename(model))[0][:40] + '-' + k); f = os.path.join(d, 'parts.json')
    if not os.path.exists(f):
        r = run3d(dict(do='scan', model=model, out=d, split=split, blocks=blocks), d, 'scan')
        if not os.path.exists(f): raise ValueError('Blender could not read the model: ' + why(r))
        t = os.stat(model)
        if (t.st_size, t.st_mtime_ns) != (s.st_size, s.st_mtime_ns): raise ValueError('the model changed while it was read: stop and look')
    return json.load(open(f, encoding='utf-8')), d


def views(d):
    import cv2, numpy as np
    o = os.path.join(d, 'views.jpg')
    if not os.path.exists(o):
        r = run3d(dict(do='views', work=d, out=d), d, 'views'); I = [cv2.imread(os.path.join(d, f'view{k}.jpg')) for k in range(8)]
        if any(i is None for i in I): raise ValueError('no views: ' + why(r))
        I = [cv2.resize(i, (300, 400), interpolation=cv2.INTER_AREA) for i in I]; [cv2.putText(i, f'az {k * 45 - 10}', (10, 28), 0, .8, (255, 255, 255), 2, cv2.LINE_AA) for k, i in enumerate(I)]; cv2.imwrite(o, np.vstack([np.hstack(I[:4]), np.hstack(I[4:])]), [1, 88]); [os.remove(os.path.join(d, f'view{k}.jpg')) for k in range(8)]
    return o


def loadplan(f):
    P = json.load(open(f, encoding='utf-8')); m = P.get('model', '')
    if m and not os.path.isabs(m): P['model'] = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(f)), m))
    return P


def report(R): [print(*x, sep=' | ') for x in R]; n = sum(x[0] == 'FAIL' for x in R); print(f'{n} FAIL, {len(R) - n} WARN'); return n


# ---------------------------------------------------------------- pictures
def shadowless(log):
    """Pictures for which Blender's log says that the shadow memory was full. They can miss shadows or flicker."""
    R, i = set(), -1
    for x in log.splitlines():
        m = re.search(r'FRAME (\d{5})', x); i = int(m[1]) if m else i
        if 'Shadow buffer full' in x: R.add(i)
    return sorted(R)


def runs(L):
    """[3, 4, 5, 9] -> 3-5, 9"""
    R = []
    for i in L: R[-1].__setitem__(1, i) if R and i == R[-1][1] + 1 else R.append([i, i])
    return ', '.join(f'{a}-{b}' if b > a else f'{a}' for a, b in R)


def frames3d(J, F, out, jobs, scale, samples):
    """Pictures from two or three Blenders at once. What is there already is kept, what is missing is tried once more."""
    os.makedirs(out, exist_ok=True); have = lambda i: os.path.exists(os.path.join(out, f'{i:05}.jpg')); r = None
    for go in range(3):
        miss = [i for i in F if not have(i)]
        if not miss: return
        n = max(1, min(jobs if go == 0 else 1, len(miss))); size = math.ceil(len(miss) / n); P = []
        for k in range(n): j = os.path.join(out, f'r{k}.json'); json.dump(dict(do='render', scene=J, out=out, frames=miss[k * size:(k + 1) * size], scale=scale, samples=samples), open(j, 'w', encoding='utf-8')); P.append(subprocess.Popen([exe(), '-b', '--factory-startup', '--python-exit-code', '3', '--python', os.path.join(HERE, 'build_3d.py'), '--', j], stdout=open(os.path.join(out, f'r{k}.log'), 'w', encoding='utf-8'), stderr=subprocess.STDOUT))
        [p.wait() for p in P]; low = sorted({i for k in range(n) for i in shadowless(open(os.path.join(out, f'r{k}.log'), encoding='utf-8', errors='replace').read())})
        if low:
            [os.remove(f) for i in low for e in ('jpg', 'png') if os.path.exists(f := os.path.join(out, f'{i:05}.{e}'))]
            raise ValueError(f'shadow memory full in {len(low)} pictures: {runs(low)}. Shadows can be missing or flicker, so these pictures were thrown away. Use fewer lamps, or render the 3D smaller with --render')
    miss = [i for i in F if not have(i)]
    if miss: raise ValueError(f'Blender stopped, {len(miss)} pictures missing. See ' + os.path.join(out, 'r0.log') + ': ' + open(os.path.join(out, 'r0.log'), encoding='utf-8', errors='replace').read()[-400:])


def moments(T):
    """Frames for the sheet: contacts first, then one of each other stage."""
    L = T['L']; f = T['fps']; S = [s for s in T['steps']]; pick = lambda A, n: [A[round(i * (len(A) - 1) / max(1, n - 1))] for i in range(min(n, len(A)))]; R = []
    if 'hook' in L: R += [0, int((L['click'] + .22) * f)]
    R += [int((L['wire'][0] + .5 * (L['wire'][1] - L['wire'][0])) * f)]; H = pick(S, 7); R += [x for s in H for x in ((s['grab'] + s['land']) // 2, s['land'] + 1)]; R += [int((L['build'][1] + .5 * (L['paint'][0] - L['build'][1])) * f) + 3]; R += [int(s['hit'] + .55 * s['d'] * f) for s in pick(T['paint'], 3)]; R += [s['on'] + 12 for s in pick(T['lights'], 2)]; h0, h1 = L['hero']; R += [int((h0 + q * (h1 - h0)) * f) for q in (.12, .40, .70, .98)]; return sorted({min(T['frames'] - 1, max(0, r)) for r in R})


def stage(P, d, out):
    """scene.blend is written again only when something in the plan or in the tool changed that it depends on."""
    k = hashlib.sha1((json.dumps(P, sort_keys=True) + open(os.path.join(HERE, 'build_3d.py'), encoding='utf-8').read() + open(os.path.join(HERE, 'build_plan.py'), encoding='utf-8').read() + d).encode()).hexdigest(); s = os.path.join(out, 'scene.blend'); m = os.path.join(out, 'scene.key'); same = os.path.exists(s) and os.path.exists(m) and open(m).read() == k
    if not same:
        [os.remove(x) for x in [s, m] + glob.glob(os.path.join(out, 'pictures*', '*.*')) if os.path.exists(x)]; r = run3d(dict(do='stage', plan=P, work=d, scene=s), out, 'stage')
        if r.returncode or not os.path.exists(s): raise ValueError('Blender could not build the scene: ' + why(r))
        open(m, 'w').write(k)
    return s


def make(a):
    import build_look as K, build_sound as N
    P = loadplan(a.plan); a.out = os.path.abspath(a.out)
    if os.path.normcase(a.out).startswith(os.path.normcase(PACK)): raise ValueError('films and pictures do not belong in the skills folder: choose another OUT')
    os.makedirs(a.out, exist_ok=True); I, d = scan(P.get('model', ''), P.get('split', 'auto'), P.get('blocks', 18)); R = B.check(P, I['parts'])
    if report(R): return 1
    if a.bpm: P['bpm'] = a.bpm
    song = None
    if a.music: song = N.song(a.music, a.bpm, a.music_start, FF, (P.get('hook') or {}).get('beats', 0) + P.get('wire', 4)); P['bpm'] = song['bpm']; P['offset'] = song['offset']; print(f"song: {song['bpm']} BPM, from {song['start']:.2f} s, first beat at {song['offset']:.3f} s of the film")
    t0 = time.time(); M = B.Motion(P, I['parts']); T = M.T; print(f"{T['sec']:.1f} s, {T['frames']} pictures, {len(T['steps'])} steps, {len(M.use)} parts, {sum(e['k'] in ('snap', 'tick') for e in T['ev'])} contacts"); s = stage(P, d, a.out); wav = os.path.join(a.out, 'sound.wav'); print(N.make(M, wav, bed=not a.music)); full = SIZES[a.size] * 100 / M.W if a.go else 40 if a.draft else 50; F = list(range(T['frames'])) if a.go or a.draft else moments(T); scale = (a.render or SIZES[a.size]) * 100 / M.W if a.go else full; pic = os.path.join(a.out, 'pictures' + (f'-{round(M.W * scale / 100)}' if a.go else '-draft' if a.draft else '-sheet')); frames3d(s, F, pic, a.jobs, scale, a.samples or (24 if a.go else 8 if a.draft else 16)); print(f'3D done after {time.time() - t0:.0f} s')
    if not (a.go or a.draft): K.sheet(M, pic, F, os.path.join(a.out, 'sheet.jpg')); print('look at', os.path.join(a.out, 'sheet.jpg')); return 0
    film = os.path.join(a.out, 'film.mp4' if a.go else 'draft-silent.mp4'); K.film(M, pic, film, FF, full); a.go and scale != full and print(f'3D rendered at {round(M.W * scale / 100)} wide and enlarged to {SIZES[a.size]}: not native, say so when you hand it over'); final = os.path.join(a.out, 'final.mp4' if a.go else 'draft.mp4'); print(N.finish(film, wav, final, song, T['sec'], FF)); bad = 0; import motion_colour as C; _, w = C.flash(final, FF); print(f'flashes: {w:g} a second at worst (limit 3)' + ('' if w <= 3 else ' | FAIL')); bad += w > 3; r = N.sync(final, T, FF); print(r['text']); bad += not r['ok']; K.contact(final, T, moments(T), os.path.join(a.out, 'film-sheet.jpg'), FF)
    if a.go: N.share(final, os.path.join(a.out, 'share.mp4'), T['sec'], FF); print(f"share.mp4 {os.path.getsize(os.path.join(a.out, 'share.mp4')) / 1e6:.1f} MB")
    print(f'done after {time.time() - t0:.0f} s:', final); return int(bad > 0)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True)
    for c in ('inspect', 'plan'):
        q = s.add_parser(c); q.add_argument('model'); q.add_argument('--split', choices=['auto', 'loose', 'slices', 'no'], default='auto'); q.add_argument('--blocks', type=int, default=18)
        if c == 'plan': q.add_argument('plan'); q.add_argument('--seconds', type=float, default=30); q.add_argument('--bpm', type=float, default=120); q.add_argument('--steps', type=int, default=42)
        else: q.add_argument('--no-views', action='store_true')
    q = s.add_parser('check'); q.add_argument('plan'); q = s.add_parser('make'); q.add_argument('plan'); q.add_argument('out'); q.add_argument('--go', action='store_true'); q.add_argument('--draft', action='store_true'); q.add_argument('--music'); q.add_argument('--music-start', type=float); q.add_argument('--bpm', type=float); q.add_argument('--size', choices=list(SIZES), default='hd'); q.add_argument('--render', type=int, help='width of the 3D pictures when it is smaller than --size'); q.add_argument('--jobs', type=int, default=3); q.add_argument('--samples', type=int); a = p.parse_args(argv)
    try:
        if a.c in ('inspect', 'plan'):
            I, d = scan(a.model, a.split, a.blocks); L = I['parts']; D = B._diag(L); P = B.draft(L, os.path.abspath(a.model).replace('\\', '/'), getattr(a, 'bpm', 120), getattr(a, 'seconds', 30), most=getattr(a, 'steps', 42))
            if a.split != 'auto': P['split'] = a.split
            if a.blocks != 18: P['blocks'] = a.blocks
            print(f"{len(L)} parts, {sum(p['faces'] for p in L)} faces, size {' x '.join(f'{b - c:.3g}' for b, c in zip([max(p['hi'][i] for p in L if not p.get('stage')) for i in range(3)], [min(p['lo'][i] for p in L if not p.get('stage')) for i in range(3)]))}" + (f" | {I['note']}" if I['note'] else '')); st = [p['name'] for p in L if p.get('stage')]; st and print('left out as floor or backdrop:', ', '.join(st))
            if a.c == 'plan': json.dump(P, open(a.plan, 'w', encoding='utf-8'), indent=1, ensure_ascii=False); T = B.compile_(P, L); print(f"wrote {a.plan}: {len(P['steps'])} steps, {T['sec']:.0f} s"); return int(report(B.check(P, L)) > 0)
            for i, q in enumerate(P['steps']): n = {x['name']: x for x in L}; z = n[q['parts'][0]]; print(f"{i + 1:3} {q['move']:5} {q['beats']:<4} {q['label'][:18]:18} {len(q['parts']):3} + {len(q.get('with', [])):<3} size {z['diag'] / D:.2f} seen {z['see']:.2f} {z['stuff']}")
            print('paint: ' + ', '.join(f"{x['label']} ({len(x['materials'])})" for x in P['paint'])); a.no_views or print('camera angles:', views(d)); return 0
        if a.c == 'check': P = loadplan(a.plan); R = B.check(P); return int(report(R if any(x[0] == 'FAIL' for x in R) else B.check(P, scan(P['model'], P.get('split', 'auto'), P.get('blocks', 18))[0]['parts'])) > 0)
        return make(a)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e: print('stopped:', type(e).__name__, e, file=sys.stderr); return 2


if __name__ == '__main__': sys.exit(main())
