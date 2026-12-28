"""Give a silent film its own sound: a cue list from the plan, sound effects and original music made in code, one mix, laid under the picture.

Commands: cues PLAN.json CUES.json --style NAME [--video FILM.mp4]    list what sounds when (edit this file freely)
          make CUES.json OUTDIR                                       write music.wav, sfx.wav and mix.wav
          mux FILM.mp4 MIX.wav OUT.mp4                                put the mix under the picture, picture untouched
          check CUES.json OUTDIR [--video FILM.mp4]                   levels, and whether effects sit on the picture changes
          styles                                                      list the voices
Tones are built in code, nothing is downloaded. Minecraft films also use the sounds of the owner's installed game, read while it runs ("game_sounds": false in the plan turns that off).
The tones come from scripts/dsp.py of the installed skill "sound" (or --dsp FOLDER).
Exit code 0: fine. 1: a check failed. 2: a file, the skill "sound" or a package is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, importlib, json, math, os, shutil, subprocess, sys
import numpy as np
sys.dont_write_bytecode = True
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'; D = None
NOTE = lambda m: 440 * 2 ** ((m - 69) / 12)
# voice: what the style's world is made of. chords are MIDI notes, root first; drums is the pulse; lead, bed and low name the players below
VOICES = {
 'neon':  dict(job='night drive: analog bass in eighths, gated drums, wide pad, a slow lead', bpm=120, chords=[(45, 57, 60, 64, 67), (41, 57, 60, 65, 69), (48, 55, 60, 64, 67), (43, 55, 59, 62, 69)], low='saw', bed='pad', lead='glass', drums='gated', tune=[76, None, 79, 76, None, 74, 72, None, 69, None, 72, 74, 76, None, None, None], room=(1.8, .02, .5), swing=0),
 'warm':  dict(job='morning in a small workshop: nylon strings, upright bass, brushes', bpm=120, chords=[(43, 55, 59, 62, 66), (40, 55, 59, 64, 66), (36, 55, 60, 64, 67), (38, 54, 57, 62, 66)], low='string', bed='nylon', lead='bar', drums='brush', tune=[74, None, 71, None, 78, None, 76, 74, None, None, 71, None, 69, None, None, None], room=(.9, .01, .6), swing=.12),
 'crisp': dict(job='clean product world: short glassy plucks, tight low kick, air', bpm=120, chords=[(38, 57, 62, 66, 69), (35, 57, 62, 66, 71), (31, 55, 59, 62, 69), (33, 57, 61, 64, 71)], low='sub', bed='fm', lead='glass', drums='tight', tune=[81, None, None, 78, None, None, 76, None, 74, None, None, 78, None, 76, None, None], room=(1.1, .012, .4), swing=0),
 'grit':  dict(job='street poster: stomps, claps, a torn bass riff, no pretty chords', bpm=100, chords=[(40, 52, 59, 64), (40, 52, 59, 64), (43, 55, 62, 67), (38, 50, 57, 62)], low='torn', bed=None, lead=None, drums='stomp', tune=[], room=(.6, .004, .5), swing=.06),
 'paper': dict(job='late night at a desk: worn electric piano, soft lazy drums, tape', bpm=120, chords=[(41, 57, 60, 64, 67), (40, 55, 59, 62, 67), (38, 57, 60, 65, 69), (43, 53, 59, 62, 69)], low='round', bed='epiano', lead='bar', drums='lazy', tune=[72, None, None, 76, None, 74, None, None, 72, None, 69, None, None, None, 67, None], room=(.8, .01, .7), swing=.16),
 'chip':  dict(job='small console: pulse waves, quick arps, noise drums', bpm=120, chords=[(40, 64, 67, 71), (43, 67, 71, 74), (45, 69, 72, 76), (47, 66, 71, 74)], low='pulse', bed='arp', lead='pulse', drums='noise', tune=[76, 79, None, 83, None, 81, 79, None, 76, None, 74, 76, None, None, None, None], room=(.4, .004, .5), swing=0),
 'block': dict(job='open sky over a small island: felt keys with a lot of room, slow bells', bpm=80, chords=[(41, 60, 64, 69, 72), (43, 59, 62, 67, 74), (45, 60, 64, 67, 76), (36, 55, 62, 64, 71)], low='round', bed='felt', lead='bell', drums=None, tune=[84, None, None, None, 79, None, None, 81, None, None, None, None, 76, None, None, None], room=(2.8, .03, .55), swing=.04),
 'play':  dict(job='desk toys: tuned bars, finger snaps, a rubber bass', bpm=120, chords=[(36, 60, 64, 67, 74), (45, 60, 64, 67, 72), (41, 60, 65, 69, 72), (43, 59, 62, 65, 74)], low='rubber', bed='bar', lead='bar', drums='snap', tune=[79, None, 76, None, None, 74, 76, None, 72, None, None, 74, None, None, None, None], room=(.7, .006, .5), swing=.1),
 'talk':  dict(job='under a voice: soft pulse and low keys, the middle left empty', bpm=120, chords=[(45, 57, 64), (41, 53, 60), (48, 55, 64), (43, 55, 62)], low='round', bed='felt', lead=None, drums='tight', tune=[], room=(.6, .006, .6), swing=0)}
STYLE = {'synthwave-lyric-edit': 'neon', 'warm-brand-story': 'warm', 'saas-launch-film': 'crisp', 'pixel-reveal-promo': 'crisp', 'red-collage-reel': 'grit', 'mixed-media-lyric': 'paper', 'pixel-lyric-video': 'chip', 'block-world-song-film': 'block', 'speefe-mc': 'block',
         'icon-type-explainer': 'play', 'ui-depth-explainer': 'paper', 'matte-type-tutorial': 'talk', 'storyboard-breakdown': 'play'}
# what a kind of shot sounds like when it starts: (sound, seconds after the start, gain)
KIND = {'deck': [('needle', .55, 1)], 'sunset': [('swell', 0, .8)], 'drive': [('pass', .2, 1)], 'phone': [('shutter', .9, 1)], 'glass': [('clink', .25, 1)], 'shape': [('boom', 0, .9)], 'ring': [('buzz', .15, 1)], 'comic': [('page', 0, 1)],
        'paper': [('page', .05, .6)], 'tunnel': [('riser', 0, .7)], 'room': [('swell', 0, .5)], 'stack': [('cards', .1, 1)], 'bands': [('boom', 0, .7)], 'letter': [('whoosh', 0, 1)], 'scatter': [('cards', .1, .8)], 'hills': [('swell', 0, .6)], 'eyes': [('pop', .1, 1), ('pop', .28, .8)],
        'noise': [('riser', .2, .6)], 'prompt': [('click', .2, 1)], 'fan': [('cards', .1, 1)], 'code': [('tick', .2, 1)], 'logo': [('chime', .1, 1)], 'brand': [('chime', .1, 1)], 'strip': [('film', 0, 1)], 'spell': [('film', 0, .6)], 'heat': [('swell', 0, .6)], 'rebuild': [('click', .3, 1)],
        'dots': [('grain', 0, .8)], 'cards': [('cards', .1, 1)], 'globe': [('swell', 0, .6)], 'hold': [('chime', 0, .8)], 'mark': [('click', .1, 1)], 'panels': [('cards', 0, .8)], 'count': [('tick', 0, 1)], 'torn': [('tear', 0, 1)], 'stamps': [('stamp', .1, 1)], 'chat': [('pop', .2, .8)], 'lamp': [('buzz', .1, .7)],
        'sign': [('buzz', .1, 1)], 'page': [('page', 0, 1)], 'blocks': [('stamp', .1, .9)], 'shout': [('boom', 0, .8)], 'heart': [('beat', .1, 1)], 'dust': [('grain', 0, .8)], 'hook': [('boom', 0, .9)]}


def load_dsp(folder=None):
    global D
    if D: return D
    for f in [folder, os.path.expanduser('~/.claude/skills/sound/scripts'), os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'sound', 'scripts')]:
        if f and os.path.exists(os.path.join(f, 'dsp.py')):
            sys.path.insert(0, f)
            try: D = importlib.import_module('dsp'); return D
            except ImportError as e: raise OSError(f'a package of the skill "sound" is missing: {e.name}. Install what its scripts/requirements.txt lists')
    raise OSError('the skill "sound" is missing. It is a separate skill and not part of this pack: its scripts/dsp.py builds the tones. Put it into ~/.claude/skills/sound, or name the folder that holds dsp.py with --dsp FOLDER. Without it: make_film.py with --sound YOUR_SONG or --mute')


# ---------- cues
def _words(s):
    w = s.get('words') or s.get('text') or s.get('line') or s.get('bubble') or ''
    if isinstance(w, list): return [(x.get('t', .1 + .3 * i), x.get('text', '')) if isinstance(x, dict) else (.1 + .3 * i, str(x)) for i, x in enumerate(w)]
    return [(.15, str(w))] if w else []


def fit_bpm(S, want):
    """Without a tempo in the plan: the one near the voice's own speed that puts the most cuts on a beat."""
    T = np.array([s['start'] for s in S[1:]] or [0.]); off = lambda b: np.abs(T * b / 60 - np.round(T * b / 60)).mean() * 60 / b; return float(min(np.arange(max(70, want - 25), want + 26, .5), key=lambda b: off(b) + abs(b - want) * .0002))


BEHIND = {'fan': 'cards', 'app': 'pop', 'canvas': 'click', 'timeline': 'film', 'panel': 'click'}


def block_tool():
    """The Minecraft film tool next door: its feet decide when a step sounds."""
    import importlib
    for d in (os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'block-world-song-film', 'tools'), os.path.expanduser('~/.claude/skills/block-world-song-film/tools')):
        if os.path.exists(os.path.join(d, 'block_film.py')): sys.path.insert(0, d); return importlib.import_module('block_film')
    raise OSError('block-world-song-film is not installed: its tools/block_film.py sets the footsteps')


def block_life(P, add):
    """Minecraft: strokes, breaks, pickups, steps, animals and places, each with the name of the game's own sound for it."""
    B = block_tool(); Y = B.LIFE; L = P['seconds']; D_ = {}; cells = []
    def ground():                                                         # which blocks lie where, read once and only when a step needs it
        if not D_:
            D_['ok'] = 1
            for s in P.get('sets', []):
                try: import mc_data; cells.append((np.array(s.get('at', (0, 0, 0)), float), s, B.cells_of(s, None, mc_data, P.get('_dir', '.'))))
                except (OSError, ValueError, KeyError): pass
        return cells
    def under(at):
        for o, s, c in ground():
            if s.get('yaw') or s.get('scale', 1) != 1: continue
            q = np.array(at) - o
            for dy in (.2, 1.2):
                k = c.get((math.floor(q[0]), math.floor(q[1] - dy), math.floor(q[2])))
                if k: return Y.sound_of(k)
        return 'grass'
    pan = lambda x: max(-.6, min(.6, x / 12))
    for p in P.get('players', []):
        if p.get('scale', 1) < 10: [add(t, 'step', .5, pan(p['keys'][0]['at'][0]), game=f"block.{under(B.player_at(p, t)[0])}.step") for t in B.footsteps(p)]
    M = Y.digs(P); busy = {m.get('by') for m in M}
    for m in M:
        c = next((c for _, s, c in ground() if s.get('name') == m.get('set', P['sets'][0].get('name'))), {}); k = Y.sound_of(c.get(tuple(m['block']), 'stone')); x = pan(m['block'][0]); [add(t, 'dig', .6, x, game=f'block.{k}.hit') for t in m['hits'][:-1]]; add(m['end'], 'dig', 1., x, game=f'block.{k}.break')
        if m.get('drop'): add(m.get('take', m['end'] + 1.1) + .12, 'pop', .8, x, game='entity.item.pickup')
    for p in P.get('players', []): [add(t, 'dig', .7, pan(p['keys'][0]['at'][0]), game='block.stone.hit') for t in Y.hits(p) if p.get('name') not in busy or not p.get('name')]
    for m in P.get('animals', []): [add(t, 'cry', .7, pan(m['keys'][0]['at'][0]), game=n) for t, n in Y.cries(m, L)]
    if P.get('camera'):                                                    # portals, fires, water and enchanting tables are heard when the camera is close
        for o, s, c in ground() if not P.get('quiet') else []:
            by = {}; a0, a1 = s.get('show', [0, L])
            for q, k in c.items():
                n = k.split('[')[0]; n = {'nether_portal': 'block.portal.ambient', 'campfire': 'block.campfire.crackle', 'fire': 'block.fire.ambient', 'lava': 'block.lava.ambient', 'water': 'block.water.ambient', 'enchanting_table': 'block.enchantment_table.use'}.get(n)
                if n: by.setdefault(n, []).append(q)
            for n, q in by.items():
                t = max(.2, a0)
                while t < min(L - 1, a1):
                    d = float(np.linalg.norm((np.array(q[::max(1, len(q) // 40)]) + o - B.view(P['camera'], t)[0]), axis=1).min())
                    if d < 11: add(t, 'ambience', min(1, 3 / (d + 1)), 0, game=n, len=3.2); t += 3
                    else: t += .5


def cues(P, style):
    """What sounds when: a move on each cut, the sound of the thing shown, and small ticks for typed words."""
    v = STYLE.get(style, style); E = []; add = lambda t, n, g=1., pan=0., **k: E.append(dict(t=round(float(t), 3), sound=n, gain=round(g, 2), pan=round(pan, 2), **k))
    if v not in VOICES: raise ValueError('style must be one of ' + ', '.join(list(STYLE) + list(VOICES)))
    S = [s for s in P.get('shots', []) if 'start' in s]; L = float(P.get('seconds') or (S[-1]['end'] if S else 0))
    for i, s in enumerate(S):
        side = -.35 if i % 2 else .35
        if i: add(s['start'], 'whoosh' if (s.get('transition') or s.get('enter')) not in ('cut', None) or i % 2 == 0 else 'cut', .8, side)
        for n, o, g in KIND.get(s.get('kind'), []): add(s['start'] + o, n, g, -side * .5)
        if s.get('kind') == 'clip':                                       # a scene of the owner's game: what the picture does decides
            n = s['end'] - s['start']; k = s.get('look', 'grade'); add(s['start'] + (.12 if s.get('title') else 0), 'stamp' if s.get('title') else {'wire': 'buzz', 'panels': 'cards', 'poster': 'boom'}.get(k, 'pass'), .8, -side * .4)
            if s.get('hud') == 'race' or k in ('panels', 'wire') and any(q.get('hud') == 'race' for q in S): add(s['start'], 'motor', .8 if s.get('hud') else .5, side * .3, len=round(n, 2))
            if s.get('hud') == 'race': add(s['start'] + .46 * n, 'chime', .7, .3)
            if s.get('hud') == 'action': add(s['start'] + .5 * n, 'tick', .8)
            if s.get('hud') == 'quest': add(s['start'] + .08, 'chime', .7)
        if s.get('behind') in BEHIND: add(s['start'] + .12, BEHIND[s['behind']], .8, -side * .4)
        if s.get('stage') == 'overlap': add(s['start'] + .5 * (s['end'] - s['start']), 'stamp', .7)
        if s.get('giant') or s.get('subject'): add(s['start'] + (.02 if i else .12), 'boom' if i % 2 == 0 else 'stamp', .8); add(s['start'] + .42, 'tick', .8, side); add(s['start'] + .55, 'tick', .6, -side)
        if s.get('cards') and not s.get('kind'): add(s['start'] + .2, 'page', .7, -side)
        if s.get('cursor'): add(s['start'] + .6 * (s['end'] - s['start']), 'click', .8)
        for o, w in _words(s):
            if s.get('kind') in ('deck', 'sunset', 'drive', 'phone', 'say', 'spell', 'code', 'prompt'):
                for j in range(min(len(w.replace('\n', '')), 24)): add(s['start'] + .15 + j * .055, 'key', .5, .1 * math.sin(j)) if s['start'] + .15 + j * .055 < s['end'] - .1 else None
            elif w: add(s['start'] + o, 'pop' if v in ('play', 'warm') else 'tick', .55, .15 * math.sin(i * 2 + o * 9))
    if P.get('bpm') and P.get('cards') and not S:  # pixel lyric film: word cards and hits on the beat grid, [bar, beat] or seconds
        at = lambda q: (P.get('pickup', 0) + (q[0] - 1) * 4 + (q[1] if len(q) > 1 else 1) - 1) * 60 / P['bpm'] if isinstance(q, list) else q
        for i, c in enumerate(P['cards']): add(at(c['at']), 'stamp' if c.get('key') else 'pop', .8 if c.get('key') else .6, .15 * math.sin(i * 2))
        for q, k in P.get('hits', []): add(at(q), 'boom' if k >= 5 else 'pass', min(1., .5 + k * .06)); k >= 8 and add(max(0, at(q) - .9), 'riser', .6, len=.9)
    C = P.get('camera', []) if not S else []
    for a, b in zip(C, C[1:]):
        if b.get('move') == 'whip': add(a['t'] + .12, 'whoosh', .8, .4 if len(E) % 2 else -.4, len=round(b['t'] - a['t'] + .25, 2))
        if b.get('move') == 'push': add(a['t'], 'riser', .7, len=round(b['t'] - a['t'], 2))
        if b.get('stop'): add(b['t'], 'boom', .8)
    if style == 'speefe-mc': [add(b['t'], 'tick', .5) for a, b in zip(C, C[1:]) if b.get('move') == 'still']
    if not S:
        for w in P.get('words', []): add(w['start'], 'place', .8, .1)
        for s in P.get('sprites', []): add(s['start'], 'chime' if 'heart' in s['texture'] else 'pop', .4, max(-.6, min(.6, s['at'][0] / (20 if style != 'speefe-mc' else 8))))
        for s in P.get('sets', []):
            if s.get('swap'): q = s['swap']; n = int((q['end'] - q['start']) * 14); [add(q['start'] + (i + .4 * math.sin(i * 7)) / 14, 'place', .45 + .2 * math.sin(i * 3), .6 * math.sin(i * 5)) for i in range(max(n, 1))]
        if P.get('camera'): block_life(P, add)
    if not L: raise ValueError('the plan has no times: give the finished film with --video')
    E = sorted((e for e in E if 0 <= e['t'] < L - .05), key=lambda e: e['t']); peak = max(S, key=lambda s: s.get('energy', 0), default=None)
    return dict(style=style, voice=v, job=VOICES[v]['job'], seconds=L, bpm=P.get('bpm') or (fit_bpm(S, VOICES[v]['bpm']) if S else VOICES[v]['bpm']), end_hit=round(max(S[-1]['start'], L - 3.2), 3) if S else round(max(L * .78, L - 3.2), 3), loop=bool(P.get('loop')), **({'game_sounds': False} if P.get('game_sounds') is False else {}), events=E, music_db=0, sfx_db=0)


# ---------- effects: each returns stereo (2, n)
def fx(name, v, i, length=None):
    """One sound effect. i varies it, so quick repeats are never the same file."""
    r = np.random.default_rng([sum(map(ord, name + v)), i]); j = lambda a=.05: 1 + a * r.uniform(-1, 1); N = D.n_of; q = lambda x, a=0.: D.pan(D.fade(x, .001, .02), a) if x.ndim == 1 else D.fade(x, .001, .02)
    soft = {'neon': .35, 'warm': .8, 'crisp': .25, 'grit': .3, 'paper': .75, 'chip': .1, 'block': .8, 'play': .5, 'talk': .7}[v]
    def air(sec, lo, hi, peak=.55, wide=.8, bw=.9):                       # something passes: level, brightness and place follow one path
        n = N(sec); u = np.linspace(0, 1, n); d = np.sqrt((u - peak) ** 2 * 14 + .06); near = (.245 / d); e = near ** 1.6 * np.sin(np.pi * np.clip(u, 0, 1)) ** .5; c = lo + (hi - lo) * near ** 1.3
        a = D.norm(D.sweep(D.noise(n, r), 'bp', c, bw)) * e; b = D.norm(D.sweep(D.noise(n, r), 'lp', c * .35, .7)) * e * .5; p = (u - peak) * 2 * wide * (1 if i % 2 else -1); m = D.norm(a + b); th = (np.clip(p, -1, 1) + 1) * np.pi / 4; return np.stack([m * np.cos(th), m * np.sin(th)])
    def modes(f, ratio, t60, g, hit=.0012, sec=1.0, rough=.2):
        n = N(sec); x = D.filt(D.contact(n, hit, r, rough), 'hp', f * .7); return D.norm(D.resonate(x, [f * k * j(.004) for k in ratio], [t60 * k ** -.6 for k in ratio], g))
    GLASS, METAL, WOOD, BAR = (1, 2.32, 4.25, 6.63, 9.38), (1, 1.51, 2.27, 2.94, 4.1, 5.43), (1, 2.57, 4.9), (1, 3.93, 9.2)
    def thump(f0, f1, tau, t60, sec): n = N(sec); return D.sine(D.glide(n, f0, f1, tau)) * D.decay(n, t60) * D.attack(n, .002)
    def grains(sec, rate, f, fall=1.):
        n = N(sec); o = np.zeros((2, n))
        for _ in range(int(rate * sec)):
            t = sec * r.random() ** (1 + fall) * .92; k = N(r.uniform(.004, .014)); g = D.filt(D.noise(k, r) * np.hanning(k), 'bp', f * r.uniform(.6, 1.6), 1.4); D.place(o, D.pan(g, r.uniform(-.8, .8)) * r.uniform(.3, 1), t)
        return D.norm(o)
    if name == 'whoosh': return air(length or .55 * j(.12), 260, 2600 - 1500 * soft, .6)
    if name == 'cut': return q(D.norm(thump(120, 55, .02, .16, .3) * .8 + D.filt(D.noise(N(.3), r), 'bp', 2400 - 1400 * soft, .8) * D.decay(N(.3), .05) * .25))
    if name == 'pass': x = air(1.5, 180, 1300, .45, 1); n = x.shape[1]; e = D.filt(D.saw(D.glide(n, 104, 78, .5)), 'lp', 520) * np.abs(x).max(0); return D.norm(x + D.stereo(D.norm(e)) * .5)
    if name == 'boom':
        n = N(1.1); b = D.drive(thump(105, 41, .045, .75, 1.1), 1.6); c = np.stack([D.filt(D.noise(n, r), 'bp', 1900 - 1200 * soft, .6) * D.decay(n, .07) for _ in range(2)]); w = D.stereo(D.norm(modes(142 * j(.05), (1, 1.59, 2.14, 2.65), .22, (1, .6, .4, .25), .0025, 1.1, .4)))  # a drum skin: heard on a phone, where the low end is not
        return D.norm(D.stereo(D.norm(b)) + w * .5 + c * .22)
    if name == 'suck':                                                    # air pulled in before a hit: ends hard, the hit follows
        n = N(length or .5); u = np.linspace(0, 1, n); return D.norm(np.stack([D.sweep(D.noise(n, r), 'bp', 260 * 14 ** u, 1.1) for _ in range(2)]) * u ** 3.2 * D.fade(np.ones(n), 0, .004))
    if name == 'drop':                                                    # the floor falls away: a low tone that sinks, for the biggest moment only
        n = N(1.5); return D.stereo(D.norm(D.drive(D.sine(D.glide(n, 92, 31, .32)) * D.decay(n, 1.3) * D.attack(n, .004), 1.5)))
    if name == 'heart': o = np.zeros(N(1.7)); [D.place(o, thump(f, 40, .03, .17, .3) * g, t) for t, f, g in ((0, 72, 1), (.2, 60, .7), (.86, 74, 1), (1.05, 61, .7))]; return q(D.norm(o))
    if name == 'ding':                                                    # one step higher each time it is used: the ladder is heard
        f = NOTE([72, 76, 79, 84, 88, 91, 96][min(i, 6)]); return D.stereo(D.fade(D.norm(modes(f, BAR, .7, (1, .3, .1), .0008, 1., .1)), .001, .1))
    if name == 'rumble':                                                  # something huge moves
        n = N(length or 2.2); u = np.linspace(0, 1, n); return D.norm(np.stack([D.filt(D.noise(n, r), 'lp', 130, .8) * (1 + .5 * np.sin(2 * np.pi * (7.5 + k) * u * n / D.SR)) for k in (0, .7)]) * np.sin(np.pi * u) ** .7)
    if name == 'halt':                                                    # a tape that stops: "but there was one problem"
        n = N(.55); u = np.linspace(0, 1, n); x = D.saw(330 * (1 - u) ** 1.7 + 22) + .6 * D.saw(495 * (1 - u) ** 1.7 + 33); return q(D.norm(D.filt(x, 'lp', 1500) * (1 - u) ** .5))
    if name == 'sparkle':
        o = np.zeros((2, N(1.1))); [D.place(o, D.pan(modes(NOTE([84, 88, 91, 96, 100][int(r.integers(5))]) * j(.004), GLASS, .3, (1, .4, .2, .1, .05), .0004, .35) * (1 - .06 * k), r.uniform(-.7, .7)), k * .055 * j(.3)) for k in range(11)]; return D.norm(o)
    if name == 'riser': n = N(length or 1.3); u = np.linspace(0, 1, n); return D.norm(np.stack([D.sweep(D.noise(n, r), 'bp', 300 * 12 ** u, 1.6) for _ in range(2)]) * u ** 2.2 * D.fade(np.ones(n), 0, .03))
    if name == 'swell': n = N(1.4); u = np.linspace(0, 1, n); return D.norm(np.stack([D.sweep(D.noise(n, r), 'lp', 500 + 1700 * np.sin(np.pi * u) ** 2 * (1.2 - soft), .7) for _ in range(2)]) * np.sin(np.pi * u) ** 1.5)
    if name in ('tick', 'key'):
        if v == 'chip': n = N(.05); return q(D.square(D.glide(n, 1400 * j(), 900, .01)) * D.decay(n, .04) * .5)
        a = D.filt(D.noise(N(.09), r), 'bp', (3300 - 1900 * soft) * j(.12), 1.1) * D.decay(N(.09), .022); b = modes((720 - 330 * soft) * j(.06), (1, 1.9, 3.2), .05, (1, .4, .2), .0009, .09); return q(D.norm(D.norm(a) * .7 + b * (.7 if name == 'key' else .4)))
    if name == 'click': a = modes(1250 * j(), (1, 1.7, 2.9), .03, (1, .5, .3), .0006, .14); b = np.zeros(N(.14)); D.place(b, modes(1700 * j(), (1, 1.7, 2.9), .025, (1, .5, .3), .0005, .06) * .6, .062); return q(D.norm(a + b))
    if name == 'pop': n = N(.16); f = (420 + 260 * (1 - soft)) * j(.18); return q(D.sine(D.glide(n, f, f * 1.9, .03)) * D.decay(n, .10) * D.attack(n, .003))
    if name == 'clink': a = modes(1870 * j(.02), GLASS, 1.1, (1, .7, .5, .3, .2), .0004, 1.5); b = np.zeros(N(1.5)); D.place(b, modes(2310, GLASS, .7, (1, .6, .5, .2, .1), .0004, 1.2) * .45, .11); return D.stereo(D.fade(D.norm(a + b), .001, .1))
    if name == 'needle': n = N(1.7); x = np.zeros((2, n)); D.place(x, D.stereo(thump(90, 60, .02, .12, .25)) * .8, 0); D.place(x, grains(1.6, 26, 2600, 0) * .5, .05); h = np.stack([D.filt(D.noise(n, r), 'bp', 900, .5) for _ in range(2)]); return D.norm(x) + D.norm(h) * .05 * D.fade(np.ones(n), .05, .7)
    if name == 'shutter': o = np.zeros(N(.26)); [D.place(o, D.norm(D.filt(D.noise(N(.05), r), 'bp', f, 1.2) * D.decay(N(.05), .03)) * g, t) for t, f, g in ((0, 3100, .8), (.028, 1500, .7), (.105, 2500, 1), (.128, 900, .6))]; return q(D.norm(o))
    if name == 'motor':                                                   # a small engine going through its gears: firing pulses, body, exhaust air
        n = N(length or 1.5); u = np.arange(n) / n; g = 3; q = (u * g) % 1; f = (62 + 16 * np.floor(u * g)) * (1 + .95 * q ** .8) * (1 + .006 * np.sin(u * 91)); ph = np.cumsum(f) / D.SR; x = sum(np.sin(2 * np.pi * ph * h + h * .7) * a for h, a in ((.5, .5), (1, 1.), (1.5, .35), (2, .7), (3, .45), (4, .28), (6, .16), (8, .08))); x = np.tanh(1.7 * x * (1 + .35 * np.sin(2 * np.pi * ph * .5))); a = D.filt(D.noise(n, r), 'bp', 900, .6) * (.5 + .5 * np.sin(2 * np.pi * ph)) * .35; x = D.filt(D.filt(x + a, 'lp', 2100, .7), 'hp', 80); return D.fade(D.norm(x) * (.62 + .38 * q), .06, .14)
    if name == 'buzz':
        n = N(.95); g = np.ones(n); t = 0
        for on, off in ((.05, .06), (.03, .05), (.09, .04)): g[N(t + on):N(t + on + off)] = .06; t += on + off
        x = D.filt(D.square(np.full(n, 120.)), 'bp', 1500, .8) + .3 * D.filt(D.square(np.full(n, 240.7)), 'hp', 1200); return q(D.norm(D.norm(x) * D.filt(g, 'lp', 160) * D.fade(np.ones(n), .001, .55)))
    if name in ('page', 'tear'): d = .34 if name == 'page' else .55; x = grains(d, 260 if name == 'tear' else 130, 3000 if name == 'tear' else 2100, -.2 if name == 'tear' else .1); y = air(d, 500, 2600, .4, .5); n = min(x.shape[1], y.shape[1]); return D.norm(x[:, :n] * .7 + y[:, :n] * .6)
    if name == 'cards': o = np.zeros((2, N(.62))); [D.place(o, D.pan(D.norm(D.filt(D.noise(N(.06), r), 'bp', 1500 + 260 * k, .9) * D.decay(N(.06), .035)), -.5 + .2 * k) * (.6 + .08 * k), k * .075 * j(.1)) for k in range(6)]; return D.norm(o)
    if name == 'stamp': return q(D.norm(thump(150, 72, .015, .12, .3) + D.filt(D.noise(N(.3), r), 'lp', 1400, .7) * D.decay(N(.3), .045) * .35))
    if name == 'film': o = np.zeros(N(.8)); [D.place(o, D.norm(D.filt(D.noise(N(.03), r), 'bp', 2300 * j(.1), 1.3) * D.decay(N(.03), .018)) * (.5 + .3 * math.sin(k)), k / 22) for k in range(17)]; return q(D.fade(D.norm(o), .02, .25), .1)
    if name == 'grain': return grains(.8, 90, 3400, .3)
    if name == 'beat': o = np.zeros(N(.6)); D.place(o, thump(78, 46, .03, .16, .3), 0); D.place(o, thump(66, 42, .03, .16, .3) * .7, .19); return q(D.norm(o))
    if name == 'chime': f = NOTE([79, 83, 86, 74][i % 4]) if v != 'block' else NOTE([84, 88, 91, 79][i % 4]); o = np.zeros(N(1.9)); [D.place(o, D.norm(np.pad(modes(f * m, BAR if soft > .6 else GLASS, 1.2, (1, .28, .1, .05, .03)[:3 if soft > .6 else 5], (.0009 if f * m < 900 else .0005) + .0006 * soft, 1.6), (0, 0))) * g, t) for m, t, g in ((1, 0, .8), (1.498, .09, .7))]; return D.stereo(D.fade(D.norm(o), .001, .2))
    if name == 'step': return q(D.norm(D.filt(D.noise(N(.12), r), 'bp', 700 * j(.2), .7) * D.decay(N(.12), .06) + grains(.12, 220, 2300, .5).sum(0)[:N(.12)] * .35))
    if name == 'dig': return q(D.norm(modes(410 * j(.08), (1, 1.62, 2.7, 4.4), .09, (1, .7, .5, .3), .0011, .3, .6) + np.pad(grains(.22, 150, 1700, .8).sum(0), (0, N(.3)))[:N(.3)] * .3))
    if name == 'place': return q(D.norm(modes((330, 392, 494, 294)[i % 4] * j(.03), (1, 2.1, 3.3), .11, (1, .4, .2), .0022, .25, .3) + D.filt(D.noise(N(.25), r), 'lp', 1500, .7) * D.decay(N(.25), .03) * .3))
    if name in sfx_more.MORE: return sfx_more.MORE[name](i, length)
    raise ValueError('no sound called ' + name)


# ---------- players: f in hertz, d in seconds, v is how hard (0 to 1), returns mono
def fm(f, d, ratio, index, t60, r2=None):
    from scipy.signal import resample_poly
    n = D.n_of(d) * 2; t = np.arange(n) / (D.SR * 2); e = np.exp(-6.9 * t / t60); y = np.sin(2 * np.pi * f * t + index * np.exp(-6.9 * t / (t60 * .35)) * np.sin(2 * np.pi * f * ratio * t))
    if r2: y = y + .35 * np.sin(2 * np.pi * f * t + index * .8 * np.exp(-6.9 * t / .12) * np.sin(2 * np.pi * f * r2 * t))
    return resample_poly(y * e, 1, 2)[:n // 2]


def play(kind, f, d, v, r):
    N = D.n_of; det = lambda c: 2 ** (c / 1200)
    if kind == 'saw': n = N(d); x = D.saw(np.full(n, f)) + .6 * D.saw(np.full(n, f * det(7))); return D.fade(D.sweep(x, 'lp', 240 + (900 + 1500 * v) * D.decay(n, .28), 1.3), .003, .02) * v
    if kind == 'sub': n = N(d); return D.fade(D.drive(D.sine(np.full(n, f)) * .8, 1.4) * D.attack(n, .006), .004, .05) * v
    if kind == 'round': n = N(d); return D.fade((D.sine(np.full(n, f)) + .28 * v * D.sine(np.full(n, 2 * f)) * D.decay(n, .5) + .10 * v * D.sine(np.full(n, 3 * f)) * D.decay(n, .2)) * D.decay(n, 2.6), .008, .06) * v
    if kind == 'string': n = N(d); x = D.pluck(f, d, r, .90 - .15 * v, .9965); x = x + .5 * D.filt(x, 'bp', 105, 1.1); return D.fade(D.filt(x, 'lp', 1300 + 1200 * v), .002, .06) * v
    if kind == 'torn': n = N(d); x = D.saw(np.full(n, f)) + .8 * D.saw(np.full(n, f * 1.4983)) + .4 * D.square(np.full(n, f / 1)); return D.fade(D.filt(D.filt(D.drive(D.filt(x, 'hp', 60) * .7, 5), 'lp', 1500 + 1300 * v), 'hp', 45) * D.decay(n, 1.4), .002, .03) * v
    if kind == 'pulse': n = N(d); return D.fade(D.square(D.sine(5.5, n) * f * .004 * D.attack(n, .16) + f) * .5 * D.decay(n, 1.1), .002, .012) * v
    if kind == 'rubber': n = N(d); x = D.saw(D.glide(n, f * 1.35, f, .025)); return D.fade(D.sweep(x, 'lp', 160 + 1300 * v * D.decay(n, .16), 2.4) * D.decay(n, .7), .003, .03) * v
    if kind == 'pad': n = N(d); t = np.arange(n) / D.SR; x = sum(D.saw(np.full(n, f * det(c)), ph0=.3 * k) for k, c in enumerate((-9, 0, 8))); return D.fade(D.sweep(x, 'lp', 520 + 620 * v * (.5 - .5 * np.cos(2 * np.pi * t / max(d, 1))), .8), min(.35, d * .3), min(.5, d * .35)) * v
    if kind == 'nylon': x = D.pluck(f, d, r, .62 - .35 * v, .9972); x = x + .35 * D.filt(x, 'bp', 210, 1.6) + .22 * D.filt(x, 'bp', 430, 2); return D.fade(D.filt(D.filt(x, 'hp', 90), 'lp', 2600 + 3200 * v), .001, .08) * v
    if kind == 'fm': return D.fade(fm(f, d, 2, 1.6 * v + .4, .55), .002, .03) * v
    if kind == 'epiano': n = N(d); return D.fade(fm(f, d, 1, .5 + 1.5 * v, 2.6, 14) * (1 + .12 * np.sin(2 * np.pi * 4.6 * np.arange(n) / D.SR)), .003, .12) * v
    if kind == 'arp': n = N(d); return D.fade(D.square(np.full(n, f)) * D.decay(n, .16) * .5, .001, .008) * v
    if kind == 'felt':
        n = N(d); k = np.arange(1, 9); k = k[f * k < 9000]; ra = k * np.sqrt(1 + .0004 * k ** 2); x = D.filt(D.contact(n, .0042 - .0022 * v, r, .12), 'hp', f * .6); y = sum(D.resonate(x, f * ra * det(c), np.maximum(.25, (3.4 - f / 420) * k ** -.75), k ** -(1.5 - .5 * v)) for c in (-1.6, 1.4)); h = D.filt(D.noise(n, r), 'bp', 380, .8) * D.decay(n, .05)
        return D.fade(D.norm(y) + .05 * D.norm(h), .001, .15) * v
    if kind == 'bar': n = N(d); x = D.filt(D.contact(n, .0024 - .0013 * v, r, .1), 'hp', f * .6); return D.fade(D.norm(D.resonate(x, [f, f * 3.93, f * 9.2], [.75, .22, .07], [1, .22 + .2 * v, .08 * v])), .001, .05) * v
    if kind == 'glass': n = N(d); return D.fade(fm(f * (1 + .0015), d, 3.01, .5 + .7 * v, 1.5) + fm(f * (1 - .0015), d, 2, .3 * v, 1.9) * .7, .004, .12) * v
    if kind == 'bell': n = N(d); x = D.filt(D.contact(n, .0016, r, .1), 'hp', f * .4); m = np.array([.5, 1, 1.19, 1.5, 2, 2.74, 4.07]); return D.fade(D.norm(D.resonate(x, f * m, 3.2 * m ** -.8, [.35, 1, .5, .3, .5, .2, .1])), .001, .3) * v
    raise ValueError(kind)


def drum(kind, name, v, r):
    N = D.n_of; hit = lambda f0, f1, tau, t60, s, dr=1.4: D.fade(D.drive(D.sine(D.glide(N(s), f0, f1, tau)) * D.decay(N(s), t60), dr), .001, .02); ns = lambda s, k, f, q, t: D.filt(D.noise(N(s), r), k, f * (1 + .06 * r.uniform(-1, 1)), q) * D.decay(N(s), t)
    if kind == 'k': f = {'gated': (170, 47, .03, .34), 'brush': (95, 58, .03, .22), 'tight': (150, 50, .022, .24), 'stomp': (120, 44, .05, .42), 'lazy': (110, 52, .035, .28), 'noise': (300, 55, .03, .14), 'snap': (110, 60, .03, .18)}[name]; x = hit(*f, f[3] * 1.4); c = ns(.02, 'bp', 2600, .8, .012) * (.10 if name in ('brush', 'lazy', 'snap') else .22); x[:len(c)] += c; return D.stereo(D.norm(x)) * v
    if kind == 's':
        if name == 'gated': n = N(.34); b = hit(230, 176, .02, .16, .34) * .6; w = np.stack([ns(.34, 'bp', 1900, .5, .9) for _ in range(2)]); g = D.fade(np.ones(n), .001, .035); g[N(.24):] *= np.exp(-np.arange(n - N(.24)) / (D.SR * .012)); return D.norm(D.stereo(b) + D.norm(w) * .55 * g) * v
        if name == 'brush': n = N(.26); u = np.linspace(0, 1, n); return D.norm(np.stack([D.sweep(D.noise(n, r), 'bp', 2600 + 1700 * u, .7) for _ in range(2)]) * np.sin(np.pi * u ** .5) ** 2) * v * .8
        if name == 'stomp': o = np.zeros((2, N(.4))); [D.place(o, D.pan(ns(.24, 'bp', 1250 + 260 * k, .9, .09), r.uniform(-.9, .9)), .004 * k * r.uniform(.6, 1.6)) for k in range(7)]; return D.norm(o) * v
        if name == 'noise': return D.stereo(D.norm(ns(.16, 'hp', 1700, .7, .11))) * v
        if name == 'snap': x = D.norm(D.resonate(D.contact(N(.16), .0005, r, .5), [1720, 2480, 3900], [.03, .025, .02], [1, .7, .4])) + ns(.16, 'bp', 2300, 1.2, .05) * .5; return D.pan(D.fade(D.norm(x), .001, .02), .2) * v
        x = hit(210, 180, .02, .09, .22) * .5 + ns(.22, 'bp', 1700 if name == 'lazy' else 2300, .7, .11); return D.stereo(D.fade(D.norm(x), .001, .03)) * v
    t = {'brush': .06, 'lazy': .045, 'noise': .025}.get(name, .035); return D.pan(D.fade(D.norm(ns(.12, 'hp' if name != 'brush' else 'bp', 7000 if name != 'brush' else 5200, .8, t * (2.2 if kind == 'o' else 1))), .001 if name != 'brush' else .012, .01), .25) * v


GROOVE = {  # sixteenths of one bar: k kick, s snare, h hat. Two bars that answer each other
 'gated': ({'k': [0, 8], 's': [4, 12], 'h': [0, 2, 4, 6, 8, 10, 12, 14]}, {'k': [0, 7, 10], 's': [4, 12], 'h': [0, 2, 4, 6, 8, 10, 12, 14]}), 'brush': ({'k': [0, 8], 's': [4, 12], 'h': [2, 6, 10, 14]}, {'k': [0, 10], 's': [4, 12], 'h': [2, 6, 7, 10, 14]}),
 'tight': ({'k': [0, 6, 8], 's': [4, 12], 'h': [2, 6, 10, 14]}, {'k': [0, 8, 11], 's': [4, 12], 'h': [2, 3, 6, 10, 14]}), 'stomp': ({'k': [0, 3, 8], 's': [4, 12], 'h': []}, {'k': [0, 6, 8, 10], 's': [4, 12, 15], 'h': []}),
 'lazy': ({'k': [0, 7], 's': [4, 12], 'h': [0, 2, 4, 6, 8, 10, 12, 14]}, {'k': [0, 10], 's': [4, 12], 'h': [0, 2, 4, 6, 8, 11, 12, 14]}), 'noise': ({'k': [0, 8, 10], 's': [4, 12], 'h': [0, 2, 4, 6, 8, 10, 12, 14]}, {'k': [0, 6, 8], 's': [4, 12, 14], 'h': [0, 2, 4, 6, 8, 10, 12, 14]}),
 'snap': ({'k': [0, 6, 10], 's': [4, 12], 'h': []}, {'k': [0, 8, 11], 's': [4, 12], 'h': [14]})}
BASS = {'saw': [(i, 1.7, 12 * (i % 8 == 6)) for i in range(0, 16, 2)], 'string': [(0, 6, 0), (6, 2, 7), (8, 5, 0), (14, 2, 7)], 'sub': [(0, 5, 0), (6, 2, 0), (8, 3, 0), (11, 4, 0)], 'torn': [(0, 2.5, 0), (3, 1.4, 0), (6, 1.6, 3), (8, 2.5, 0), (11, 1.2, 5), (12, 1.5, 3), (14, 1.5, 0)], 'round': [(0, 7, 0), (10, 5, 0)], 'pulse': [(0, 1.7, 0), (3, 1.5, 0), (6, 1.7, 12), (8, 1.7, 0), (11, 1.5, 7), (14, 1.7, 12)], 'rubber': [(0, 3, 0), (6, 2, 12), (8, 3, 0), (11, 2, 7), (14, 1.6, 0)]}


def music(C):
    """Original music for one film: a thin start, the full band, one breath, the full band again, then a last chord that rings on the final shot."""
    V = VOICES[C['voice']]; r = np.random.default_rng(sum(map(ord, C['style']))); B = 60. / C['bpm']; X = B / 4; bar = 4 * B; L = C['seconds']; loop = C.get('loop'); end = L if loop else round(C['end_hit'] / B) * B; hand = {'neon': 0, 'crisp': 0, 'chip': 0}.get(C['voice'], .008); n = D.n_of(L + 4)
    T = {k: np.zeros((2, n)) for k in ('low', 'bed', 'lead', 'k', 'drums')}; bars = max(1, math.ceil(end / bar - 1e-6)); rest = round(bars * .62) if bars >= 5 else -1; hits = []
    at = lambda b, s: b * bar + s * X + (V['swing'] * X if s % 2 and V['swing'] else (V['swing'] * X * .6 if s % 4 == 2 else 0)); hum = lambda: r.normal(0, hand) if hand else 0.
    acc = lambda s: 1. if s % 8 == 0 else .82 if s % 4 == 0 else .68 if s % 2 == 0 else .55
    def put(k, x, t, p=0.):
        if t < end - .02: D.place(T[k], D.pan(x, p) if x.ndim == 1 else x, max(0, t))
    for b in range(bars):
        ch = V['chords'][b % len(V['chords'])]; full = b >= 1 and b != rest; notes = ch[1:]; late = b > rest > 0
        if V['low'] and (full or V['low'] in ('round', 'string')) and b != rest:
            for s, d, up in BASS[V['low']]: put('low', play(V['low'], NOTE(ch[0] + up if ch[0] + up < 62 else ch[0]), d * X, acc(s) * r.uniform(.92, 1.), r), at(b, s) + hum() * .6)
        bed = V['bed']
        if bed in ('pad', 'epiano', 'felt'):
            spread = {'pad': 0, 'epiano': .012, 'felt': .03}[bed]; strokes = [(0, 8), (8, 8)] if C['voice'] == 'talk' else [(0, 16)] if bed == 'pad' else [(0, 7), (7, 9)] if bed == 'epiano' else [(0, 16)]
            for s, d in strokes:
                for i, m in enumerate(notes): put('bed', play(bed, NOTE(m), d * X + (.4 if bed == 'pad' else .9 if bed == 'felt' else .15), (.72 if s == 0 else .5) * r.uniform(.88, 1), r), at(b, s) + i * spread + hum(), -.45 + .9 * i / max(1, len(notes) - 1))
            if bed == 'felt' and C['voice'] == 'block':
                for i, s in enumerate((6, 8, 11, 14)): put('bed', play('felt', NOTE(notes[(i * 2 + b) % len(notes)]), 1.6, .38 + .12 * r.random(), r), at(b, s) + hum() * 2, .4 * math.sin(i * 2 + b))
        elif bed:
            order = {'nylon': [0, 2, 1, 3, 2, 1, 3, 2], 'fm': [0, None, 2, 3, None, 1, 3, None], 'bar': [0, None, 2, None, 3, 1, None, 2], 'arp': None}[bed]
            if order is None: [put('bed', play('arp', NOTE(notes[(s + b) % len(notes)] + 12 * (s % 8 > 5)), X * .9, acc(s) * .8, r), at(b, s), .4 * (-1) ** s) for s in range(16)]
            else:
                for i, k in enumerate(order):
                    if k is not None: put('bed', play(bed, NOTE(notes[k % len(notes)]), 1.3 if bed == 'nylon' else .7, acc(2 * i) * r.uniform(.72, .9), r), at(b, 2 * i) + hum(), -.4 + .27 * k)
        if V['lead'] and (b % 2 == 0) and b >= 2 and b != rest and V['tune']:
            tune = V['tune']; up = 0 if not late else (12 if C['voice'] in ('neon', 'crisp') and b == bars - 2 else 0); run = [i for i, m in enumerate(tune) if m]; step = 1 if C['voice'] in ('chip', 'play') else 2
            for a, i in enumerate(run):
                gap = ((run[a + 1] if a + 1 < len(run) else len(tune)) - i) * step; put('lead', play(V['lead'], NOTE(tune[i] + up), gap * X + .6, .60 + .3 * math.sin(math.pi * (a + 1) / (len(run) + 1)), r), at(b, i * step) + hum() * 1.3, .18)
        if V['drums'] and (full or V['drums'] == 'stomp') and not (b == 0 and V['drums'] != 'stomp'):
            G = GROOVE[V['drums']][b % 2]
            for k in 'ksh':
                for s in G[k]:
                    t = at(b, s) + (.010 if V['drums'] == 'lazy' and k == 's' else 0) + hum() * .5; x = drum(k, V['drums'], (acc(s) if k == 'h' else .95) * r.uniform(.9, 1) * (.42 if k == 'h' else .8 if k == 's' else 1), r); put('k' if k == 'k' else 'drums', x, t); hits += [t] if k == 'k' else []
            if b + 1 in (rest, bars) and b > 0: [put('drums', drum('s', V['drums'], .35 + .12 * i, r), at(b, 13 + i)) for i in range(3)]
    if not loop:                                                          # the ending the piece was written for: root, chord and one high note, left to ring
        ch = V['chords'][0]; e0 = end; ring = L - e0 + 1; D.place(T['low'], D.stereo(play(V['low'] or 'round', NOTE(ch[0]), ring, 1., r)), e0)
        for i, m in enumerate(ch[1:]): D.place(T['bed'], D.pan(play(V['bed'] if V['bed'] not in (None, 'arp') else ('torn' if V['bed'] is None else 'pulse'), NOTE(m), ring, .8, r), -.4 + .27 * i), e0 + i * .02)
        if V['lead']: D.place(T['lead'], D.stereo(play(V['lead'], NOTE(ch[-1] + 12), ring, .7, r)), e0 + B)
        if C['voice'] in ('chip', 'play', 'grit'):  # short instruments: a soft tail holds the last picture
            for i, m in enumerate(ch[1:4] if V['bed'] else [ch[0] + 12, ch[0] + 19]): x = play('pad', NOTE(m), ring, .3, r); D.place(T['bed'], D.pan(x * D.decay(len(x), ring * 2.4) * .8, -.3 + .3 * i), e0)
        if V['drums']: D.place(T['k'], drum('k', V['drums'], 1., r), e0)
    AIM = {'low': -23, 'bed': -24, 'lead': -25, 'k': -22, 'drums': -25}; ADJ = {'neon': {'bed': -2, 'lead': 1}, 'warm': {'bed': 2.5, 'drums': -5, 'k': -4}, 'crisp': {'bed': 1, 'drums': -3}, 'grit': {'drums': 4, 'k': 3, 'low': 1}, 'paper': {'bed': 2, 'drums': -2}, 'chip': {'bed': -4, 'lead': 1}, 'block': {'bed': 3, 'low': -3}, 'play': {'bed': 1, 'lead': 1}, 'talk': {'k': -3, 'drums': -5, 'bed': 2}}[C['voice']]
    live = lambda x: np.abs(x).max() > 1e-6; ir = D.space(*V['room'], seed=4)
    for k in T:
        if live(T[k]): T[k] = D.level(T[k], AIM[k] + ADJ.get(k, 0))
    if live(T['bed']): T['bed'] = D.filt(T['bed'], 'hp', 150 if V['low'] else 90)
    if C['voice'] == 'neon': T['bed'] = D.chorus(T['bed'], .5, .003, .012, .45); T['lead'] = D.pingpong(T['lead'], B * .75, .5, -9)
    if C['voice'] in ('crisp', 'chip') and live(T['lead']): T['lead'] = D.pingpong(T['lead'], B * .75, .4, -12)
    wet = {'neon': -13, 'warm': -17, 'crisp': -15, 'grit': -20, 'paper': -18, 'chip': -24, 'block': -8, 'play': -18, 'talk': -18}[C['voice']]
    if C['voice'] in ('neon', 'crisp'): g = D.duck(n, hits, .38, .11); T['bed'] *= g; T['low'] *= D.duck(n, hits, .5, .07)
    x = D.reverb(T['bed'] + T['lead'], ir, wet, 260, 7000) + D.reverb(T['drums'], ir, wet - 6, 400, 8000) + D.filt(T['k'], 'hp', 32) + D.filt(T['low'], 'hp', 34)
    if C['voice'] == 'paper':
        x = D.wow(x, .0016, .55, .00012, 6.1); h = D.filt(np.stack([D.noise(n, r) for _ in range(2)]), 'bp', 2500, .4) * .0022; c = np.zeros((2, n)); [D.place(c, D.pan(D.filt(D.noise(70, r) * np.hanning(70), 'bp', 3000, 1), r.uniform(-.7, .7)) * r.uniform(.01, .06), r.uniform(0, L)) for _ in range(int(L * 7))]; x = D.filt(x, 'lp', 7800) + h + c
    x = D.compress(x, -20, 1.8, 25, 160); k = D.n_of(L)
    if loop: x[:, :n - k] += x[:, k:]; x = x[:, :k]
    else: x = D.fade(x[:, :k], .003, min(.7, max(.1, (L - end) * .3)))
    return D.level(x, -17 if C['voice'] != 'talk' else -20)


GAME = {}


def game_sound(name, i, r, length=None):
    """The game's own sound for an event, read from the owner's installed game. None when the game or the sound is not there."""
    if 'S' not in GAME:
        try: GAME['S'] = block_tool().LIFE.Sounds()
        except (OSError, ValueError): GAME['S'] = None
    F = GAME['S'].files(name) if GAME['S'] else []
    if not F: GAME.setdefault('miss', set()).add(name); return None
    import soundfile
    from scipy.signal import resample
    f, vol, pitch = F[int(r.integers(len(F)))] if hasattr(r, 'integers') else F[i % len(F)]
    if f not in GAME: x, sr = soundfile.read(f, dtype='float64', always_2d=True); GAME[f] = (x.T, sr)
    x, sr = GAME[f]; k = pitch * (1 + .05 * math.sin(i * 2.4)); y = resample(x, max(8, round(x.shape[1] * D.SR / sr / k)), axis=1); y = D.stereo(y[0]) if len(y) == 1 else y[:2]
    if length: y = y[:, :D.n_of(length)]
    else: a = int(np.argmax(np.abs(y).max(0) > .08 * np.abs(y).max())); y = y[:, max(0, a - 96):]  # the hit itself lands on the picture
    GAME['used'] = GAME.get('used', 0) + 1; return D.fade(y / max(np.abs(y).max(), 1e-6), .001, .25 if length else .01)


def effects(C):
    n = D.n_of(C['seconds']); o = np.zeros((2, n + D.SR * 3)); seen = {}; cache = {}; r = np.random.default_rng(4)
    for e in C['events']:
        k = seen[e['sound']] = seen.get(e['sound'], -1) + 1; key = (e['sound'], k % 7, e.get('len'), e.get('game')); g = e.get('game') and C.get('game_sounds', True)
        if key not in cache and g: x = game_sound(e['game'], k % 7, r, e.get('len')); cache[key] = x
        if cache.get(key) is None and e['sound'] in ('cry', 'ambience'): continue  # only the real sound makes sense here
        if cache.get(key) is None: x = fx(e['sound'], C['voice'], k % 7, e.get('len')); cache[key] = D.norm(D.stereo(x) if x.ndim == 1 else x)
        x = cache[key]; p = (e.get('pan', 0) + 1) * np.pi / 4; lead = PEAK.get(e['sound'], 0) * x.shape[1] / D.SR; D.place(o, x * np.array([[np.cos(p)], [np.sin(p)]]) * 1.41 * LOUD.get(e['sound'], .30) * e.get('gain', 1) * .72, e['t'] - lead)
    ir = D.space(*VOICES[C['voice']]['room'], seed=9); o = D.reverb(D.filt(o, 'hp', 35), ir, -19 if C['voice'] != 'block' else -18 if GAME.get('used') else -13, 350, 7500)[:, :n]; return D.fade(o, .001, .05)


PEAK = {'suck': 1., 'whoosh': .55, 'riser': 0, 'pass': .3}                           # share of the sound that comes before the cut, so its loudest point lands on it
LOUD = {'suck': .26, 'drop': .60, 'heart': .42, 'ding': .20, 'rumble': .34, 'halt': .24, 'sparkle': .14, 'whoosh': .34, 'cut': .34, 'pass': .34, 'boom': .62, 'riser': .22, 'swell': .16, 'tick': .20, 'key': .13, 'click': .34, 'pop': .26, 'clink': .24, 'needle': .30, 'shutter': .36, 'buzz': .20, 'page': .28, 'tear': .30, 'cards': .30, 'stamp': .46, 'film': .20, 'grain': .13, 'beat': .5, 'chime': .26, 'step': .16, 'dig': .28, 'place': .24, 'cry': .2, 'ambience': .1, 'motor': .13}
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import sfx_more; LOUD.update(sfx_more.LOUD); PEAK.update(sfx_more.PEAK)


def true_peak(x):
    from scipy.signal import resample_poly
    return 20 * math.log10(max(np.abs(resample_poly(x, 4, 1, axis=-1)).max(), 1e-9))


def speech(folder, n, gap=.07):
    """A voice track of n samples: one WAV, or a folder with 01.wav, 02.wav ... (one line each, the same gap as in explainer.py)."""
    from scipy.signal import resample_poly
    fs = sorted(os.path.join(folder, f) for f in os.listdir(folder) if f.lower().endswith('.wav')) if os.path.isdir(folder) else [folder]; o = np.zeros(n + D.SR * 60); t = 0.
    for f in fs:
        x, sr = read(f); g = math.gcd(sr, D.SR); y = resample_poly(x.mean(0), D.SR // g, sr // g); a = round(t * D.SR); y = y[:len(o) - a]; o[a:a + len(y)] += y; t += x.shape[1] / sr + gap
    v = D.compress(D.stereo(D.filt(o[:n], 'hp', 85)), -22, 2.6, 6, 120); return D.level(v, -16)


def under(v):
    """Gain for the music below a voice: down 11 dB while somebody speaks, back up in 0.4 s."""
    k = D.n_of(.02); e = np.sqrt(np.convolve((v ** 2).mean(0), np.ones(k) / k, 'same')); on = (e > e.max() * .05).astype(float); step = 480; q = on[:len(on) // step * step].reshape(-1, step).max(1); g = np.zeros(len(q)); c = 0.
    for i, x in enumerate(q): c = c + (x - c) * (.35 if x > c else .025); g[i] = c
    return D.db(-11 * np.interp(np.arange(len(on)), (np.arange(len(q)) + .5) * step, g))


def mix(m, s, C, v=None):
    if v is not None: g = under(v); m = m * g; s = s * (.55 + .45 * g); x = m * D.db(C.get('music_db', 0)) + s * D.db(C.get('sfx_db', 0)) + v; y = D.level(D.limit(D.level(x, -15), -2.5, 90), -14); return y * D.db(min(0, -1.3 - true_peak(y)))
    n = m.shape[1]; big = [e['t'] for e in C['events'] if e['sound'] in ('boom', 'whoosh', 'pass', 'stamp', 'shutter')]; x = m * D.db(C.get('music_db', 0)) * D.duck(n, big, .30, .12) + s * D.db(C.get('sfx_db', 0))
    for push in (-2.5, -4, -6, -8):                                       # push into the limiter only as far as the loudness needs
        y = D.level(D.limit(D.level(x, -15), push, 90), -14); p = true_peak(y)
        if p <= -1.3: break
    return y * D.db(min(0, -1.3 - p))


def write(path, x):
    import wave
    a = (np.clip(x, -1, 1).T * 32767).round().astype('<i2')
    with wave.open(path, 'wb') as w: w.setnchannels(2); w.setsampwidth(2); w.setframerate(D.SR); w.writeframes(a.tobytes())


def read(path):
    import wave
    with wave.open(path) as w: return np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, w.getnchannels()).T / 32768., w.getframerate()


# ---------- checks
def changes(ff, film):
    """Times of the picture's hard changes, read at the film's own frame rate."""
    r = subprocess.run([ff, '-i', film], capture_output=True, text=True, errors='replace').stderr; import re
    f = float(re.search(r'([\d.]+) fps', r).group(1)); a = np.frombuffer(subprocess.run([ff, '-v', 'error', '-i', film, '-vf', 'scale=36:64,format=rgb24', '-f', 'rawvideo', '-'], capture_output=True).stdout, np.uint8).reshape(-1, 64 * 36 * 3).astype(np.float32)
    d = np.abs(np.diff(a, axis=0)).mean(1); lim = max(14., np.median(d) * 5); return [round((i + 1) / f, 3) for i in range(len(d)) if d[i] > lim and d[i] == d[max(0, i - 4):i + 5].max()], len(a), f


def check(C, folder, film=None, ff=FF):
    out = []; add = lambda lv, w, t: out.append((lv, w, t)); x, sr = read(os.path.join(folder, 'mix.wav')); m, _ = read(os.path.join(folder, 'music.wav')); s, _ = read(os.path.join(folder, 'sfx.wav')); lu = D.loudness(x); tp = true_peak(x)
    add('ok' if abs(lu + 14) <= 2 else 'FAIL', 'loudness', f'{lu:.1f} LUFS (target -14, 2 either way, house value of video-qc-check)'); add('ok' if tp <= -1 else 'FAIL', 'true peak', f'{tp:.2f} dBTP (limit -1)')
    if abs(x.shape[1] / sr - C['seconds']) > .02: add('FAIL', 'length', f"{x.shape[1] / sr:.2f} s, the plan has {C['seconds']} s")
    if not C.get('loop') and np.abs(x[:, -48:]).max() > .02: add('FAIL', 'end', 'the sound is cut off at the end')
    f = np.fft.rfftfreq(x.shape[1], 1 / sr); P = (np.abs(np.fft.rfft(m.mean(0))) ** 2); sh = lambda a, b: 100 * P[(f >= a) & (f < b)].sum() / P.sum(); lo, mi, hi = sh(20, 120), sh(120, 2000), sh(2000, 16000); add('ok' if lo < 85 and mi > 8 else 'WARN', 'balance', f'music energy: low {lo:.0f}%, middle {mi:.0f}%, high {hi:.1f}%')
    e = np.sqrt((m ** 2).mean(0)); w = D.n_of(.5); q = [20 * math.log10(e[i:i + w].mean() + 1e-6) for i in range(0, len(e) - w, w)]; g = max(q) - min(q[1:-1] or q); add('ok' if 2 < g < 32 else 'WARN', 'shape', f'music moves over {g:.1f} dB from its thinnest to its fullest half second' + (': a hole. Move end_hit later' if g >= 32 else ''))
    if film:
        c, k, fps = changes(ff, film); T = np.array([v['t'] for v in C['events']] or [-9]); miss = [t for t in c if np.abs(T - t).min() > 1.01 / fps + .001]; add('ok' if len(miss) <= max(1, .2 * len(c)) else 'WARN', 'sync', f'{len(c) - len(miss)} of {len(c)} hard picture changes have a sound within one frame' + (f'; without: {miss[:8]}' if miss else ''))
        if abs(k / fps - C['seconds']) > .05: add('FAIL', 'film', f"{k / fps:.2f} s of film, {C['seconds']} s of sound")
    return out


def mux(film, wav, out, ff=FF):
    if os.path.abspath(film) == os.path.abspath(out): raise OSError('the output must be a new file')
    r = subprocess.run([ff, '-v', 'error', '-y', '-i', film, '-i', wav, '-map', '0:v:0', '-map', '1:a:0', '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k', '-ar', '48000', '-movflags', '+faststart', out], capture_output=True, text=True)
    if r.returncode: raise OSError(r.stderr[-400:])


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='cmd', required=True)
    a = s.add_parser('cues'); a.add_argument('plan'); a.add_argument('out'); a.add_argument('--style', required=True); a.add_argument('--video'); a = s.add_parser('make'); a.add_argument('cues'); a.add_argument('out'); a.add_argument('--dsp'); a.add_argument('--voice')
    a = s.add_parser('mux'); a.add_argument('film'); a.add_argument('wav'); a.add_argument('out'); a = s.add_parser('check'); a.add_argument('cues'); a.add_argument('out'); a.add_argument('--video'); a.add_argument('--dsp'); s.add_parser('styles')
    for q in s.choices.values(): q.add_argument('--ffmpeg', default=FF)
    a = p.parse_args(argv)
    try:
        if a.cmd == 'styles': [print(f"{k}: {v['job']}. Used by {', '.join(x for x, y in STYLE.items() if y == k)}") for k, v in VOICES.items()]; return 0
        if a.cmd == 'mux': mux(a.film, a.wav, a.out, a.ffmpeg); print('wrote', a.out); return 0
        if a.cmd == 'cues':
            P = json.load(open(a.plan, encoding='utf-8')); P['_dir'] = os.path.dirname(os.path.abspath(a.plan))
            if a.video: c, k, f = changes(a.ffmpeg, a.video)
            if a.video and not P.get('shots') and not P.get('seconds'): P['seconds'] = round(k / f, 3)  # a plan without times: the film gives them
            C = cues(P, a.style)
            if a.video:
                T = [e['t'] for e in C['events']]; new = [t for t in c if not T or min(abs(t - x) for x in T) > 1.01 / f]; C['events'] = sorted(C['events'] + [dict(t=t, sound='cut', gain=.6, pan=0) for t in new], key=lambda e: e['t']); print(f'{len(new)} picture changes had no sound: added a soft cut for each')
            with open(a.out, 'w', encoding='utf-8') as o: o.write(json.dumps({k: v for k, v in C.items() if k != 'events'})[:-1] + ', "events": [\n' + ',\n'.join(' ' + json.dumps(e) for e in C['events']) + '\n]}\n')
            print(f"wrote {a.out}: {len(C['events'])} sounds, voice {C['voice']} ({C['job']})"); return 0
        C = json.load(open(a.cues, encoding='utf-8')); load_dsp(a.dsp)
        if a.cmd == 'make':
            os.makedirs(a.out, exist_ok=True); m = music(C); e = effects(C); [write(os.path.join(a.out, f), x) for f, x in (('music.wav', m), ('sfx.wav', e), ('mix.wav', mix(m, e, C, speech(a.voice, m.shape[1]) if a.voice else None)))]; print('wrote music.wav, sfx.wav and mix.wav in', a.out, f"| {GAME['used']} sounds from your own game" if GAME.get('used') else '', f"| not in your game: {', '.join(sorted(GAME['miss']))}" if GAME.get('miss') else ''); return 0
        R = check(C, a.out, a.video, a.ffmpeg); [print(*r, sep=' | ') for r in R]; return 1 if any(r[0] == 'FAIL' for r in R) else 0
    except (OSError, ValueError, KeyError) as e: print('ERROR', e); return 2


if __name__ == '__main__': sys.exit(main())
