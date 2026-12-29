"""One unbroken film from any Blender model or scene: a cube wakes, unfolds into a floor plan, the thing builds itself from stones, light and materials roll in, a drone flies through, 3D letters stand up, everything runs back into the cube. It loops.
No mouse pointer, no screen texts: every letter is a real object in the scene. Needs Blender 5 (free) and ffmpeg.

  montage.py plan MODEL plan.json              a first plan. --title "TWO|LINES" --seconds 28 --bpm 120 --kind object|place --stones 1600
  montage.py check plan.json                   FAIL and WARN before anything is rendered
  montage.py map plan.json map.jpg             the parts from above and from the side, with the drone's way and its seconds. For routes through a place
  montage.py make plan.json OUT                scene, events.json and sheet.jpg: 28 pictures over the whole film
  montage.py make plan.json OUT --at 12,13.5   pictures of these seconds in full size
  montage.py make plan.json OUT --draft        the whole film small and fast, with sound
  montage.py make plan.json OUT --go           the film: final.mp4 and share.mp4 (under 28 MB). --size 4k for 2160x3840. Run it in the background

MODEL is .blend, .glb, .gltf, .fbx, .obj, .stl or .ply. It is only read. The sound is made of effects only, there is no music: put a song of your own on it in your editor if you ever want one.
Exit code 0: done. 1: a FAIL in the plan or in the finished film. 2: a file or program is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, hashlib, json, math, os, subprocess, sys, time
sys.dont_write_bytecode = True; HERE = os.path.dirname(os.path.abspath(__file__)); PACK = os.environ.get('SPEEFE_PACK') or os.path.dirname(os.path.dirname(HERE)); sys.path[:0] = [HERE] + [os.path.join(PACK, *p) for p in (('game-beat-edit', 'tools'), ('motion-colour', 'tools'))]
import build_film as F, montage_plan as M
FF = F.FF; SIZES = F.SIZES


def load(f):
    P = json.load(open(f, encoding='utf-8')); m = P.get('model', '')
    if m and not os.path.isabs(m): P['model'] = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(f)), m))
    return P


def blender(job, folder, tag):
    os.makedirs(folder, exist_ok=True); j = os.path.join(folder, tag + '.json'); json.dump(job, open(j, 'w', encoding='utf-8')); return [F.exe(), '-b', '--factory-startup', '--python-exit-code', '3', '--python', os.path.join(HERE, 'montage_3d.py'), '--', j], os.path.join(folder, tag + '.log')


def stage(P, d, out):
    """The scene is made again only when the plan or the tools changed."""
    k = hashlib.sha1((json.dumps(P, sort_keys=True) + ''.join(open(os.path.join(HERE, x), encoding='utf-8').read() for x in ('montage_3d.py', 'montage_plan.py', 'montage_real.py', 'montage_actors.py', 'montage_physics.py')) + d).encode()).hexdigest(); s = os.path.join(out, 'montage.blend'); m = os.path.join(out, 'scene.key')
    if not (os.path.exists(s) and os.path.exists(m) and open(m).read() == k):
        [os.remove(x) for x in [s, m] + glob.glob(os.path.join(out, 'pictures*', '*.jpg')) if os.path.exists(x)]; c, l = blender(dict(do='stage', plan=P, work=d, scene=s, out=out), out, 'stage'); r = subprocess.run(c, capture_output=True, text=True, errors='replace', env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'}); open(l, 'w', encoding='utf-8').write(r.stdout + r.stderr)
        if r.returncode or not os.path.exists(s): raise ValueError('Blender could not build the scene: ' + F.why(r))
        open(m, 'w').write(k); [print(x) for x in r.stdout.splitlines() if x.startswith(('COUNT', 'TITLE', 'STONES', 'GLARE', 'FLYING', 'ACTORS', 'PHYSICS'))]
    return s


def pictures(s, I, out, jobs, scale, samples, blur=True):
    os.makedirs(out, exist_ok=True); have = lambda i: os.path.exists(os.path.join(out, f'{i:05}.jpg'))
    for go in range(3):
        miss = [i for i in I if not have(i)]
        if not miss: return
        n = max(1, min(jobs if go == 0 else 1, len(miss))); size = math.ceil(len(miss) / n); Q = []
        for k in range(n): c, l = blender(dict(do='render', scene=s, out=out, frames=miss[k * size:(k + 1) * size], scale=scale, samples=samples, blur=blur, pool='2048' if scale > 100 else '1024'), out, f'r{k}'); Q.append(subprocess.Popen(c, stdout=open(l, 'w', encoding='utf-8'), stderr=subprocess.STDOUT))
        [q.wait() for q in Q]; low = sorted({i for k in range(n) for i in F.shadowless(open(os.path.join(out, f'r{k}.log'), encoding='utf-8', errors='replace').read())})
        if low: [os.remove(x) for i in low if os.path.exists(x := os.path.join(out, f'{i:05}.jpg'))]; raise ValueError(f'shadow memory full in {len(low)} pictures: {F.runs(low)}. They were thrown away. Fewer stones or a smaller size')
    miss = [i for i in I if not have(i)]
    if miss: raise ValueError(f'Blender stopped, {len(miss)} pictures missing: ' + open(os.path.join(out, 'r0.log'), encoding='utf-8', errors='replace').read()[-500:])


def sheet(pic, I, fps, out, cols=7):
    from PIL import Image, ImageDraw
    w = 1540 // cols; T = [Image.open(os.path.join(pic, f'{i:05}.jpg')).convert('RGB') for i in I]; h = round(w * T[0].height / T[0].width); O = Image.new('RGB', (w * cols, h * math.ceil(len(I) / cols)))
    for k, (a, i) in enumerate(zip(T, I)): a = a.resize((w, h), Image.LANCZOS); d = ImageDraw.Draw(a); d.rectangle((0, 0, 52, 15), fill=(0, 0, 0)); d.text((4, 2), f'{i / fps:.2f}', fill=(255, 255, 255)); O.paste(a, (w * (k % cols), h * (k // cols)))
    O.save(out, quality=90)


def moments(K):
    b = K.beat; t = K.t; T = [0, t['hop'] + .3 * b, t['slam'] + .04, t['fold'] + 1. * b, t['flat'] - .3 * b, t['ripple'] + 1 * b]; T += list(np_lin(t['stones'] + .5 * b, t['last'] - .6 * b, 6)) + [t['last'] - .1, t['hush'] + .06, t['wave'] + 1.2 * b, t['wave'] + 2 * b]; T += list(np_lin(t['wave'] + 3.6 * b, t['title'] + .5 * b, 6)) + [t['title_lock'] - 1.2 * b, t['title_lock'] + 1.5 * b, t['rewind'] - .1]; q = t['cube'] - t['rewind']; T += [t['rewind'] + .45 * q, t['rewind'] + .8 * q, t['cube'] + .9 * b]; return sorted({min(K.n - 1, max(0, int(round(x * K.fps)))) for x in T})


def np_lin(a, b, n): return [a + (b - a) * i / (n - 1) for i in range(n)]


def silent(pic, n, fps, w, out):
    """Pictures to video. A little edge darkening, no other change."""
    subprocess.run([FF, '-v', 'error', '-y', '-framerate', str(fps), '-i', os.path.join(pic, '%05d.jpg'), '-frames:v', str(n), '-vf', f'vignette=a=PI/7:eval=init,scale={w}:-2:flags=lanczos:in_range=pc:out_range=tv:out_color_matrix=bt709,format=yuv420p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv', '-c:v', 'libx264', '-profile:v', 'high', '-preset', 'medium', '-crf', '15', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-colorspace', 'bt709', '-color_range', 'tv', '-movflags', '+faststart', out], check=True)


def map_(a):
    """Top and side view of the parts with the way of the camera. Numbers on the edge are the ones used by "at" and "look"."""
    from PIL import Image, ImageDraw
    import numpy as np
    P = load(a.plan); I, _ = F.scan(P['model'], P.get('split', 'no'), P.get('blocks', 18)); L = M.mark(P, I['parts']); K = M.Clock(P); lo, hi, D = M.box(L); C = M.Camera(P, K, lo, hi, D, dict(s=.13 * D, z=lo[2])); mid, half = (lo + hi) / 2, (hi - lo) / 2; W = 1500; k = W / (4.2 * max(half[0], half[1])); H2 = int(2.6 * (hi[2] - lo[2]) * k) + 60; H = int(4.2 * half[1] * k) if half[1] > .5 * half[0] else W // 2; O = Image.new('RGB', (W, H + H2), '#15171c'); d = ImageDraw.Draw(O, 'RGBA'); top = lambda p: (W / 2 + (p[0] - mid[0]) * k, H / 2 - (p[1] - mid[1]) * k); side = lambda p: (W / 2 + (p[0] - mid[0]) * k, H + H2 - 30 - (p[2] - lo[2]) * k)
    i0, i1 = int(K.t['wave'] * K.fps), int(K.t['rewind'] * K.fps)
    for f, i in ((top, 1), (side, 2)):
        if f is side: d.rectangle((0, H, W, H + H2), fill='#1b1e25')
        for p in sorted((p for p in L if not p.get('back')), key=lambda p: -p['diag']): (x0, y0), (x1, y1) = f(p['lo']), f(p['hi']); d.rectangle((min(x0, x1), min(y0, y1), max(x0, x1) + 1, max(y0, y1) + 1), fill=(150, 160, 180, 22), outline=(170, 180, 200, 90))
        for v in (np.arange(-2, 2.01, .5) if f is top else (0, .5, 1, 1.5, 2)):
            if f is top: x = top(mid + half * [v, 0, 0])[0]; y = top(mid + half * [0, v, 0])[1]; d.text((x, 2), f'x {v:g}', fill='#7f8aa0'); d.line((x, 0, x, H), fill=(120, 130, 150, 40)); w = f'y {v:g}'
            else: y = side(lo + (hi - lo) * [0, 0, v])[1]; w = f'z {v:g}'
            d.text((2, y - 12), w, fill='#7f8aa0'); d.line((0, y, W, y), fill=(120, 130, 150, 50))
        d.line([f(p) for p in C.pos[i0:i1:4]], fill='#ff9a3c', width=3)
        for i in range(i0, i1, K.fps // 2): p, q = C.pos[i], C.pos[i] - C.b[i] * .06 * D; x, y = f(p); d.line((x, y, *f(q)), fill='#59c2ff', width=2); (i - i0) % K.fps < K.fps // 2 and d.text((x + 5, y + 3), f'{i / K.fps:.1f}', fill='white')
    d.line((0, H, W, H), fill='#ffffff'); O.save(a.out, quality=92); print('look at', a.out); return 0


def sync(film, E):
    """Do hits in the finished sound lie on the heavy contacts? The same places moved by 70 ms must do worse."""
    import build_sound as N, numpy as np
    o = N.onsets(film, FF); w = 25; C = [e['t'] for e in E['ev'] if e['k'] in ('slam', 'flat', 'last', 'title_lock', 'cube')] + [t for t, a in zip(E['stones']['t'], E['stones']['w']) if a > .45]; C = np.unique(np.round(C, 3))
    def look(S): return np.array([(int(np.argmax(o[max(0, int(s * 1000) - w):int(s * 1000) + w])) - min(w, int(s * 1000)), o[max(0, int(s * 1000) - w):int(s * 1000) + w].max()) for s in S if s * 1000 + w < len(o)])
    r = look(C); hit = (np.abs(r[:, 0]) <= 17) & (r[:, 1] > .35); s = float(hit.mean()); return dict(ok=s >= .8, share=s, text=f'sound on contact: {hit.sum()} of {len(r)} heavy ones within one frame' + ('' if s >= .8 else ' | FAIL'))


def make(a):
    P = load(a.plan); a.out = os.path.abspath(a.out)
    if os.path.normcase(a.out).startswith(os.path.normcase(PACK)): raise ValueError('films and pictures do not belong in the skills folder: choose another OUT')
    if F.report(M.check(P)): return 1
    if not os.path.exists(P['model']): raise ValueError(f"the model {P['model']} is not there")
    if a.go or a.draft: import montage_sound; montage_sound.dsp()  # no sound skill: say so now, not after the pictures
    I, d = F.scan(P['model'], P.get('split', 'no'), P.get('blocks', 18))
    M.mark(P, I['parts'])
    if F.report(M.check(P, I['parts'])): return 1
    os.makedirs(a.out, exist_ok=True); K = M.Clock(P); t0 = time.time(); s = stage(P, d, a.out); E = json.load(open(os.path.join(a.out, 'events.json'))); print(f"{K.sec:.1f} s, {K.n} pictures, {len(E['stones']['t'])} contacts, scene after {time.time() - t0:.0f} s"); W = P.get('size', [1080, 1920])[0]
    if a.at: J = [min(K.n - 1, int(round(float(x) * K.fps))) for x in a.at.split(',')]; pic = os.path.join(a.out, 'pictures-full'); pictures(s, J, pic, 1, 100, a.samples or 32); print('look at', *[os.path.join(pic, f'{i:05}.jpg') for i in J]); return 0
    if not (a.go or a.draft): J = moments(K); pic = os.path.join(a.out, 'pictures-sheet'); pictures(s, J, pic, min(2, a.jobs), 40, a.samples or 16); sheet(pic, J, K.fps, os.path.join(a.out, 'sheet.jpg')); print(f'look at {os.path.join(a.out, "sheet.jpg")} ({time.time() - t0:.0f} s)'); return 0
    import montage_sound as N, build_sound as O
    wav = os.path.join(a.out, 'sound.wav'); print(N.make(E, wav)); w = SIZES[a.size] if a.go else round(W * .4); scale = w * 100 / W; pic = os.path.join(a.out, f'pictures-{w}'); pictures(s, list(range(K.n)), pic, a.jobs, scale, a.samples or (32 if a.go else 10)); print(f'3D done after {time.time() - t0:.0f} s'); film = os.path.join(a.out, 'film.mp4' if a.go else 'draft-silent.mp4'); silent(pic, K.n, K.fps, w, film); final = os.path.join(a.out, 'final.mp4' if a.go else 'draft.mp4'); print(O.finish(film, wav, final, None, K.sec, FF).replace('own bed and effects', 'effects only')); bad = 0; import motion_colour as C; _, x = C.flash(final, FF); print(f'flashes: {x:g} a second at worst (limit 3)' + ('' if x <= 3 else ' | FAIL')); bad += x > 3; r = sync(final, E); print(r['text']); bad += not r['ok']; sheet(pic, moments(K), K.fps, os.path.join(a.out, 'film-sheet.jpg'))
    if a.go: O.share(final, os.path.join(a.out, 'share.mp4'), K.sec, FF); print(f"share.mp4 {os.path.getsize(os.path.join(a.out, 'share.mp4')) / 1e6:.1f} MB"); a.keep or [os.remove(x) for x in glob.glob(os.path.join(pic, '*.jpg'))]
    print(f'done after {time.time() - t0:.0f} s:', final); return int(bad > 0)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); q = s.add_parser('plan'); q.add_argument('model'); q.add_argument('plan'); q.add_argument('--title'); q.add_argument('--start', default='1 CUBE'); q.add_argument('--seconds', type=float, default=28); q.add_argument('--bpm', type=float, default=120); q.add_argument('--kind', choices=M.KINDS, default='object'); q.add_argument('--stones', type=int, default=1600); q = s.add_parser('check'); q.add_argument('plan'); q = s.add_parser('map'); q.add_argument('plan'); q.add_argument('out'); q = s.add_parser('make'); q.add_argument('plan'); q.add_argument('out'); q.add_argument('--go', action='store_true'); q.add_argument('--draft', action='store_true'); q.add_argument('--keep', action='store_true', help='keep the single pictures'); q.add_argument('--at'); q.add_argument('--size', choices=list(SIZES), default='hd'); q.add_argument('--jobs', type=int, default=2); q.add_argument('--samples', type=int); a = p.parse_args(argv)
    try:
        if a.c == 'plan': I, _ = F.scan(a.model, 'no'); L = I['parts']; core = M.heart(L) if a.kind == 'place' else None; core and M.mark(dict(core=core), L); P = M.draft(L, os.path.abspath(a.model).replace('\\', '/'), a.seconds, a.bpm, a.title, a.stones, a.kind, a.start); core and P.update(core=core); json.dump(P, open(a.plan, 'w', encoding='utf-8'), indent=1, ensure_ascii=False); core and print('core', core, 'backdrop parts:', sum(bool(x.get('back')) for x in L)); st = [x['name'] for x in L if x.get('stage') and not x.get('back')]; print(f"wrote {a.plan}: {len(L)} parts" + (f', floor: {", ".join(st)}' if st else ', gets a round plinth')); return int(F.report(M.check(P, L)) > 0)
        if a.c == 'check': q = load(a.plan); os.path.exists(q['model']) or print('NOTE only the plan is checked, the model is not there:', q['model']); return int(F.report(M.check(q)) > 0)
        return map_(a) if a.c == 'map' else make(a)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e: print('stopped:', type(e).__name__, e, file=sys.stderr); return 2


if __name__ == '__main__': sys.exit(main())
