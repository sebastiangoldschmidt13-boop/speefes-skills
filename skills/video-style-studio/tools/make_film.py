"""One command from plan to finished film, for every style of the pack. It prints a dozen lines, not a log.

  make_film.py STYLE PLAN OUTDIR            checks the plan and writes OUTDIR/sheet.jpg. Look at it.
  make_film.py STYLE PLAN OUTDIR --go       renders, adds sound, checks it and writes OUTDIR/final.mp4 (and share.mp4 when final is big)

STYLE is the name of the skill. PLAN is its plan file: plan.json, short.json for speefe-mc, film.py for pixel-lyric-video (add --cards cards.json).
--at 1,2.5    times for the sheet instead of one picture a shot
--sound FILE  your own song or finished sound instead of the made one, --start SECOND of it at the first picture. --voice PATH lowers the music under a speaker. --mute leaves the sound out
--ref REEL    also scores the film against a reference and prints the biggest gaps
--mb 28       size limit of share.mp4. --again renders even when nothing changed. --jobs N processes
OUTDIR is a folder outside the skills. It keeps cues.json: edit it and run --go again, then only the sound is made again.
Exit code 0: done. 1: a check failed. 2: a file or program is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, hashlib, json, os, shutil, subprocess, sys, time
HERE = os.path.dirname(os.path.abspath(__file__)); PACK = os.path.dirname(os.path.dirname(HERE)); FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'
TOOL = {'pixel-lyric-video': 'pixel_film', 'block-world-song-film': 'block_film', 'mixed-media-lyric': 'mixed_media', 'synthwave-lyric-edit': 'synth_lyric', 'ui-depth-explainer': 'depth_explainer', 'icon-type-explainer': 'icon_type', 'matte-type-tutorial': 'matte_type', 'speefe-mc': 'explainer', 'red-collage-reel': 'red_collage', 'saas-launch-film': 'saas_launch', 'pixel-reveal-promo': 'pixel_reveal', 'warm-brand-story': 'warm_story', 'storyboard-breakdown': 'storyboard', 'game-beat-edit': 'beat_edit'}
JOBS = {'red-collage-reel': '--workers', 'ui-depth-explainer': '--workers', 'pixel-lyric-video': '--workers'}
SIDE = 1400                                                              # long side of the sheet: enough to judge, cheap to read


class Stop(Exception):
    def __init__(self, code, text=''): self.code = code; super().__init__(text)


def tool(style, name=None): return os.path.join(PACK, style, 'tools', (name or TOOL[style]) + '.py')


def run(args, ok=(0,), keep=400):
    r = subprocess.run([str(a) for a in args], capture_output=True, text=True, encoding='utf-8', errors='replace', env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'})
    if r.returncode not in ok: raise Stop(2 if r.returncode == 2 else 1, (r.stdout + r.stderr).strip()[-keep:])
    return r.stdout


def seconds(P): return float(P.get('seconds') or P.get('end') or max([s['end'] for s in P.get('shots', []) if 'end' in s] or [0]))


def times(P, n=12):
    """One moment a shot, late enough that its words have arrived; without shots, moments spread evenly."""
    S = [(s['start'], s['end']) for s in P.get('shots', []) if 'start' in s and 'end' in s]
    if not S: d = seconds(P) or 8; return [round(d * (i + .5) / 8, 2) for i in range(8)]
    while len(S) > n: S = S[::2]
    return sorted(round(a + (b - a) * k, 2) for a, b in S for k in ((.4, .85) if len(S) < 6 else (.65,)))


def paths(v, base):
    """Every file or folder the plan names, so a changed picture also counts as a change."""
    if isinstance(v, dict): return [p for x in v.values() for p in paths(x, base)]
    if isinstance(v, list): return [p for x in v for p in paths(x, base)]
    p = os.path.join(base, v) if isinstance(v, str) and 1 < len(v) < 260 and '\n' not in v else ''
    return [p] if p and os.path.exists(p) else []


def full(v, base):
    """The same plan with whole paths, for a copy that lies in another folder."""
    if isinstance(v, dict): return {k: full(x, base) for k, x in v.items()}
    if isinstance(v, list): return [full(x, base) for x in v]
    return paths(v, base)[0].replace('\\', '/') if isinstance(v, str) and '.' in v and paths(v, base) else v


def mark(style, plan, P, extra=()):
    h = hashlib.sha256(open(plan, 'rb').read())
    for f in sorted(glob.glob(os.path.join(PACK, style, 'tools', '*.py'))) + ([tool('block-world-song-film')] if style == 'speefe-mc' else []): h.update(open(f, 'rb').read())
    for f in sorted(set(paths(P, os.path.dirname(os.path.abspath(plan)))) | set(extra)): s = os.stat(f); h.update(f'{os.path.basename(f)}{s.st_size}{int(s.st_mtime)}'.encode())
    return h.hexdigest()


def small(src, out):
    from PIL import Image
    im = Image.open(src).convert('RGB'); bg = im.getbbox(); im = im.crop((0, 0, bg[2], bg[3])) if bg else im; im.thumbnail((SIDE, SIDE)); im.save(out, quality=88); return im.size


def report(text, most=6):
    L = [l for l in text.splitlines() if l.startswith(('FAIL', 'WARN'))]; [print('  ' + l[:220]) for l in L[:most]]
    if len(L) > most: print(f'  and {len(L) - most} more: run the check of the style tool')
    return sum(l.startswith('FAIL') for l in L), sum(l.startswith('WARN') for l in L)


def make(a):
    st = a.style; T = tool(st); py = sys.executable; O = lambda n: os.path.join(a.out, n); j = lambda n: [JOBS.get(st, '--jobs'), n]; pixel = st == 'pixel-lyric-video'; mc = st == 'speefe-mc'
    for f in [T, a.plan] + ([a.cards] if a.cards else []):
        if not os.path.exists(f): raise Stop(2, 'no file ' + f)
    if os.path.normcase(os.path.realpath(a.out)).startswith(os.path.normcase(os.path.realpath(PACK)) + os.sep): raise Stop(2, 'OUTDIR lies inside the skills folder. Name a work folder somewhere else')
    os.makedirs(a.out, exist_ok=True); src = a.cards if pixel else a.plan
    if pixel and not a.cards: raise Stop(2, 'pixel-lyric-video also needs --cards cards.json')
    P = json.load(open(src, encoding='utf-8')); text = run([py, T, 'check', src], ok=(0, 1)); bad, warn = report(text); print(f'check  {bad} FAIL, {warn} WARN')
    if bad: raise Stop(1)
    plan, film = a.plan, T
    if mc: plan = O('film.json'); run([py, T, 'plan', a.plan, plan]); film = tool('block-world-song-film', 'block_film'); P = full(json.load(open(plan, encoding='utf-8')), os.path.dirname(os.path.abspath(a.plan))); json.dump(P, open(plan, 'w', encoding='utf-8'), indent=1)
    block = mc or st == 'block-world-song-film'; work = ['--work', O('work')] if block else []; ff = ['--ffmpeg', a.ffmpeg]
    if not a.go:
        at = a.at or ','.join(map(str, times(P))); run([py, film, 'sheet', plan, O('sheet.png'), '--at', at] + (['--scale', 35] + work + ff if block else [])); w, h = small(O('sheet.png'), O('sheet.jpg')); os.remove(O('sheet.png'))
        print(f'sheet  {O("sheet.jpg")} ({w}x{h}, at {at})\nnext   look at it, fix the plan, then the same command with --go'); return 0
    if not (a.mute or a.sound or st == 'storyboard-breakdown') and not any(os.path.exists(os.path.join(q, 'dsp.py')) for q in (os.path.expanduser('~/.claude/skills/sound/scripts'), os.path.join(PACK, 'sound', 'scripts'))): raise Stop(2, 'the skill "sound" (scripts/dsp.py, not part of this pack) is not there. Nothing was drawn yet: name your own song with --sound FILE, or take --mute')
    state = O('state.json'); old = json.load(open(state)) if os.path.exists(state) else {}; key = mark(st, a.plan, json.load(open(a.plan, encoding='utf-8')) if not pixel else P, [a.cards] if pixel else []); pic = O('picture.mp4')
    if a.again or old.get('picture') != key or not os.path.exists(pic):
        t0 = time.time(); raw = O('raw.mp4') if mc else pic; run([py, film, 'render', plan, raw] + ff + (['--scale', 75 if mc else 100] + work + j(a.jobs or 3) if block else j(a.jobs or 6))); print(f'render {time.time() - t0:.0f} s')
        if mc: run([py, T, 'captions', a.plan, raw, pic] + ff)
        json.dump({'picture': key}, open(state, 'w'))
    else: print('render unchanged, kept')
    R = os.path.join(HERE, 'reel_sound.py'); final = O('final.mp4'); own = st == 'storyboard-breakdown' and 'Audio:' in subprocess.run([a.ffmpeg, '-i', pic], capture_output=True, text=True, errors='replace').stderr; code = 0
    if a.mute or own: import shutil; shutil.copyfile(pic, final); print('sound  ' + ('of the film itself' if own else 'none'))
    elif a.sound:
        n = length(pic, a.ffmpeg); run([a.ffmpeg, '-v', 'error', '-y', '-ss', a.start, '-i', a.sound, '-af', f'loudnorm=I=-14:TP=-1.5:LRA=11,apad,afade=t=out:st={max(0, n - .4):.3f}:d=0.4', '-t', f'{n:.3f}', '-ar', 48000, O('song.wav')]); run([py, R, 'mux', pic, O('song.wav'), final] + ff); print(f'sound  yours from second {a.start}, set to about -14 LUFS')
    else:
        cues, snd = O('cues.json'), O('snd')
        if old.get('picture') != key or not os.path.exists(cues): run([py, R, 'cues', plan if mc else src, cues, '--style', st] + ([] if mc else ['--video', pic]) + ff)
        voice = a.voice or (os.path.join(os.path.dirname(os.path.abspath(a.plan)), P0['voice']) if mc and (P0 := json.load(open(a.plan, encoding='utf-8'))).get('voice') else None)
        made = run([py, R, 'make', cues, snd] + (['--voice', voice] if voice else []) + ff).strip().splitlines()[-1]; text = run([py, R, 'check', cues, snd] + ([] if mc else ['--video', pic]) + ff, ok=(0, 1)); bad, warn = report(text); code = int(bad > 0); print(f'sound  {bad} FAIL, {warn} WARN' + (' |' + made.split('|', 1)[1] if '|' in made else '')); run([py, R, 'mux', pic, os.path.join(snd, 'mix.wav'), final] + ff)
    f = run([py, tool('motion-colour', 'motion_colour'), 'flash', final] + ff, ok=(0, 1)).strip().splitlines()[-1]; print('flash  ' + f[-60:]); d = seconds(P)
    if a.ref: print('\n'.join('  ' + l[:150] for l in run([py, os.path.join(HERE, 'style_compare.py'), 'score', a.ref, final] + ff, ok=(0, 1)).strip().splitlines()[:5]))
    N = [str(c) for c in P.get('credits') or []] + (['NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.'] if block else [])
    if N: open(O('description.txt'), 'w', encoding='utf-8').write('\n'.join(N) + '\n'); print('text   ' + O('description.txt') + ' must go into the description')
    mb = os.path.getsize(final) / 1e6; print(f'final  {final} ({mb:.1f} MB)')
    if mb > a.mb: print('share  %s (%.1f MB)' % share(final, O('share.mp4'), a.mb, a.ffmpeg))
    return code


def length(film, ff):
    import re
    m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', subprocess.run([ff, '-i', film], capture_output=True, text=True, errors='replace').stderr)
    if not m: raise Stop(2, 'cannot read ' + film)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3])


def share(film, out, mb, ff=FF):
    """A copy that fits under the size limit, in one pass with a ceiling."""
    k = max(600, int(mb * 8000 / length(film, ff) * .90) - 192); run([ff, '-v', 'error', '-y', '-i', film, '-c:v', 'libx264', '-preset', 'medium', '-crf', 19, '-maxrate', f'{k}k', '-bufsize', f'{k}k', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart', out]); return out, os.path.getsize(out) / 1e6


def beat(a):
    """This style brings its own sheet, sound and checks, because everything hangs on the measured song."""
    if a.at or a.voice or a.ref or a.start or a.mute: print('  --at, --voice, --ref, --start and --mute do nothing for this style')
    r = subprocess.run([sys.executable, tool(a.style), 'make', a.plan, a.out, '--mb', str(a.mb), '--ffmpeg', a.ffmpeg] + (['--go'] if a.go else []) + (['--song', a.sound] if a.sound else []) + (['--jobs', str(a.jobs)] if a.jobs else []), env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8'}); return r.returncode


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('style', choices=sorted(TOOL)); p.add_argument('plan'); p.add_argument('out'); p.add_argument('--go', action='store_true'); p.add_argument('--again', action='store_true'); p.add_argument('--mute', action='store_true')
    for n in ('at', 'sound', 'voice', 'ref', 'cards'): p.add_argument('--' + n)
    p.add_argument('--mb', type=float, default=28); p.add_argument('--start', type=float, default=0); p.add_argument('--jobs', type=int); p.add_argument('--ffmpeg', default=FF); a = p.parse_args(argv)
    try: return beat(a) if a.style == 'game-beat-edit' else make(a)
    except Stop as e: print('STOP  ', e) if str(e) else None; return e.code
    except (OSError, ValueError, KeyError) as e: print('ERROR', e); return 2


if __name__ == '__main__': sys.exit(main())
