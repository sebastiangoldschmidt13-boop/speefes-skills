"""The story mode of voice_cut.py: host, impact frames, freeze, slide, particle room, labels, picture cards, no-sign. Read by voice_cut.py, fields in references/story-format.md."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, glob, io, os, re, sys, zipfile
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import story_fx as X, mc_host as H
KINDS = ('label', 'inset', 'no', 'item', 'tooltip', 'ruler', 'level', 'note', 'versus')
SPAN = re.compile(r"\b(\d+|an?|one|two|three|four|five|six|seven|eight|nine|ten|twelve|few|several|last|this|whole|entire|all)\s+(minute|hour|day|night|week|month|year)s?\b", re.I)


def truth(P):
    """Lines that tell the viewer how long something took or when it was, without a fact behind them."""
    return [(i + 1, m.group(0)) for i, l in enumerate(P.get('lines', [])) if (m := SPAN.search(l.get('say', ''))) and not l.get('fact')]


def check(V, P, O, A, end):
    o = [('FAIL', f'line {n}', f'"{w}" says how long or when. Give it a fact with its source, or cut it') for n, w in truth(P)]
    for i, s in enumerate(A):
        n = f'shot {i + 1}'; d = s['_e'] - s['_t']
        for h in s.get('impact', []):
            if h + X.IMPACT_SEC > d + .02: o.append(('WARN', n, f'impact at {h} s is cut off, the shot has {d:.2f} s'))
        if s.get('look', 'gold') not in X.PALETTES: o.append(('FAIL', n, 'look: ' + ' '.join(X.PALETTES)))
        if s.get('slide') not in (None, 'up', 'down'): o.append(('FAIL', n, 'slide: up or down'))
        if 'freeze' in s and s['freeze'] > d - .2: o.append(('WARN', n, 'freezes in the last moment, nobody sees it'))
    T = sorted(s['_t'] + h for s in A for h in s.get('impact', []))
    if any(b - a < 1 for a, b in zip(T, T[1:])): o.append(('FAIL', 'impact', 'two hits within a second flash too often'))
    if len(T) > max(4, end / 7): o.append(('WARN', 'impact', f'{len(T)} hits in {end:.0f} s wear out. Keep them for the big moments'))
    if P.get('host'):
        try: h = host(V, P, O); H.skin(h.path)
        except (OSError, ValueError, KeyError) as e: return o + [('FAIL', 'host', str(e))]
        for a in h.acts:
            if a.get('until', 1e9) <= a['t']: o.append(('FAIL', 'host', f"{a['do']} at {a['t']:.1f} s ends before it starts"))
        same = [b['t'] for a, b in zip(h.acts, h.acts[1:]) if a['do'] == b['do'] and b['t'] - a.get('until', 1e9) < 0]
        if same: o.append(('WARN', 'host', 'does the same twice in a row at ' + ', '.join(f'{t:.1f}' for t in same) + ' s'))
        if not P['host'].get('owner'): o.append(('WARN', 'host', 'whose skin is it? Put "owner": "own skin" or the permission into host'))
    for g in P.get('graphics', []):
        for n in [g['item']] if g.get('kind') == 'item' and g.get('item') else g.get('items', []) if g.get('kind') == 'versus' else []:
            if texture(V, n) is None: o.append(('FAIL', g['kind'], f'the installed game has no picture of "{n}"'))
        need = {'item': ('item',), 'versus': ('items',), 'tooltip': ('title',), 'level': ('n', 'of'), 'ruler': ('text',), 'note': ('text',)}.get(g.get('kind'), ()); miss = [x for x in need if x not in g]
        if miss: o.append(('FAIL', g['kind'], 'needs ' + ', '.join(miss)))
        if g.get('kind') == 'inset' and not g.get('clip') and not os.path.exists(V.rel(P, g.get('file', ''))): o.append(('FAIL', 'inset', f"no picture {g.get('file')}"))
    return o


def hushes(V, P, O, A):
    """(moment of the hit, seconds of near silence before it): shot field "hush", and with sound_design every impact."""
    return [(s['_t'] + h, .16) for s in A for h in s.get('impact', []) if P.get('sound_design')] + [(s['_t'] + s['hush'], .22) for s in A if s.get('hush') is not None]


SOUND_OF = {'item': 'click', 'versus': 'cards', 'tooltip': 'pop', 'level': 'ding', 'ruler': 'tick', 'note': 'shutter', 'label': 'tick', 'inset': 'shutter', 'no': 'stamp', 'stamp': 'stamp', 'toast': 'chime', 'key': 'key', 'board': 'cards', 'chat': 'tick'}


def design(V, P, O, A, end):
    """Sounds that follow from the cut ("sound_design": true): (second, sound, loudness). Every hit has air before it and weight after it, the ladder climbs, a number that falls ticks faster."""
    E = []; hits = sorted((s['_t'] + h, len(s.get('impact', [])) and s.get('gray') is not None) for s in A for h in s.get('impact', [])); G = P.get('graphics', [])
    for i, (t, top) in enumerate(hits):
        E += [(t, 'suck', .7), (t, 'boom', .5)]
        if top or len(hits) > 1 and i == len(hits) - 1: E.append((t + .03, 'drop', .5))
    E += [(s['_t'] + s['gray'], 'rumble', .5) for s in A if s.get('gray') is not None]
    E += [(s['_t'] + s['freeze'], 'halt', .8) for s in A if 'freeze' in s] + [(s['_t'] + s.get('spot_at', (0, 9))[0], 'swell', .8) for s in A if s.get('spot')] + [(s['_t'] + q[0], 'step', .8) for s in A for q in s.get('puff', [])] + [(s['_t'] + q[0], 'sparkle', 1.) for s in A for q in s.get('confetti', [])]
    for g in G:
        if g.get('quiet'): continue
        a, b = V.span(P, g, O, end); n = SOUND_OF.get(g['kind']) or ({True: 'chime', False: 'stamp'}[bool(g.get('ok', True))] if g['kind'] == 'mark' else None)
        if n: E.append((a + .03, n, .7))
        if g['kind'] == 'timer':
            d = min(b - a, g.get('take', b - a)); t = 0.
            while t < d and len(E) < 400: E.append((a + t, 'tick', .55)); t += max(.07, .24 * (1 - .75 * t / d)) if g.get('end', 10) < g.get('start', 0) else .2
        if g['kind'] == 'bar' and g.get('end', .2) <= .25 < g.get('start', 1.): E.append((a + g.get('wait', .3) + g.get('take', .4), 'heart', .8))
    return E


def host(V, P, O):
    h = P['host']; A = []
    for a in h['acts']:
        t = V.moment(P, a['at'], O); b = dict(a, t=max(0., t - .08 + (P.get('cuts_late', 0) + .4) / P.get('fps', 30)) if t > 0 else 0.)
        if 'until' in a: b['until'] = V.moment(P, a['until'], O) - .08
        A.append(b)
    return H.Host(V.rel(P, h['skin']), A, h.get('slim', False), h.get('eyes'))


def room(n, t0, fps, w, h, tint=(70, 230, 170)):
    for i in range(n): yield X.room(h, w, t0 + i / fps, tuple(tint))


def shot(im, s, u, prev):
    """What a shot does to its own picture, before host, graphics and captions."""
    if s.get('slide'): im = X.slide(prev, im, u, way=s['slide'])
    if 'freeze' in s and u >= s['freeze']:
        if s.get('_held') is None: s['_held'] = im.copy()
        im = X.freeze(s['_held'], u - s['freeze'], s.get('pause', True))
    if s.get('dim'): im = (im * (1 - s['dim'])).astype(np.uint8)
    if s.get('spot'):                                        # everything dark but one place: [x, y, radius], "spot_at" [from, to]
        x, y, r = s['spot']; a, b = s.get('spot_at', (0, 9)); e = min(1., max(0., (u - a) / .18)) * min(1., max(0., (b - u) / .18)); h, w = im.shape[:2]; yy, xx = np.ogrid[:h, :w]; d = np.sqrt((xx - x * w) ** 2 + (yy - y * h) ** 2) / (r * w); im = (im * (1 - .78 * e * np.clip((d - .85) / .3, 0, 1))[..., None]).astype(np.uint8)
    if s.get('gray') is not None and u >= s['gray']:         # the colour goes out at the biggest hit
        e = min(1., (u - s['gray']) / .12); q = im.astype(np.float32); m = q @ np.array([.299, .587, .114], np.float32); im = np.clip(q * (1 - e) + ((m[..., None] - 128) * 1.18 + 128) * e, 0, 255).astype(np.uint8)
    for h in s.get('impact', []):
        if 0 <= u - h < X.IMPACT_SEC: im = X.impact(im, u - h, at=tuple(s.get('impact_at', (.5, .45))), look=s.get('look', 'gold'), box=s.get('impact_box'))
    if s.get('lines'): q = s['lines']; q = q if isinstance(q, list) else [0, 9]; im = X.lines(im, u - q[0], tuple(s.get('lines_at', (.5, .45)))) if q[0] <= u < q[1] else im
    for q in s.get('puff', []): im = X.puff(im, u - q[0], *q[1:4], drift=tuple(q[4:6]) or (0., 0.))
    for q in s.get('confetti', []): im = X.confetti(im, u - q[0], *q[1:3])
    if s.get('fringe'): im = X.fringe(im, s['fringe'] * max(0., 1 - u / .4))
    return im


@functools.lru_cache(64)
def texture(V, name):
    """A 16 x 16 picture of an item or block out of the owner's installed game: "shield" is none (a 3D model), "iron_sword", "stone" are. None when it is not there."""
    from PIL import Image
    g, m = V.mc_dirs()
    for j in sorted(glob.glob(g + '/caches/fabric-loom/*/minecraft-client.jar') + glob.glob(m + '/versions/*/*.jar'), key=os.path.getmtime, reverse=True):
        try:
            with zipfile.ZipFile(j) as f:
                have = set(f.namelist())
                for d in ('item', 'block'):
                    for n in (name, name + '_front', name + '_side', name + '_top'):
                        p = f'assets/minecraft/textures/{d}/{n}.png'
                        if p in have: im = Image.open(io.BytesIO(f.read(p))).convert('RGBA'); w = im.width; return np.array(im.crop((0, 0, w, w)).resize((16, 16), Image.NEAREST))
        except (OSError, zipfile.BadZipFile): pass
    return None


def big(q, n): return np.repeat(np.repeat(q, n, 0), n, 1)


def ink(q):
    """White letters with a dark edge turned into dark letters without one, for paper."""
    o = np.zeros_like(q); m = q[..., :3].min(-1).astype(np.uint16) * (q[..., 3] > 0); o[..., :3] = (38, 38, 46); o[..., 3] = np.where(m > 90, m, 0).astype(np.uint8); return o


def onto(o, q, x, y):
    h, w = q.shape[:2]; s = o[y:y + h, x:x + w]; q = q[:s.shape[0], :s.shape[1]]; a = q[..., 3:] / 255.; s[..., :3] = s[..., :3] * (1 - a) + q[..., :3] * a; s[..., 3] = np.maximum(s[..., 3], q[..., 3])


def slot(V, name, px=10):
    """The item in an inventory slot, drawn from rectangles: light and dark edge, the game's own item picture in the middle."""
    n = 22 * px; o = np.zeros((n, n, 4), np.uint8); o[:] = (20, 20, 24, 255); o[px:-px, px:-px] = (198, 198, 198, 255); o[2 * px:-2 * px, 2 * px:-2 * px] = (139, 139, 139, 255); o[2 * px:3 * px, 2 * px:-2 * px, :3] = 55; o[2 * px:-2 * px, 2 * px:3 * px, :3] = 55
    t = texture(V, name)
    if t is None: raise ValueError(f'the installed game has no picture of "{name}". Use the file name of an item or block, such as iron_sword')
    onto(o, big(t, px), 3 * px, 3 * px); return o


def graphic(V, P, g, font, u=9.):
    """RGBA of the still kinds; note and ruler grow with u, the seconds since they came."""
    k = g['kind']; z = g.get('size', 1.); W = V.W
    if k == 'item':                                          # what is being talked about: "item", "no" crosses it out, "text" under it
        o = slot(V, g['item'], max(3, round(10 * z)))
        if g.get('no'): q = X.no_sign(round(o.shape[0] * .96), False); y, x = (o.shape[0] - q.shape[0]) // 2, (o.shape[1] - q.shape[1]) // 2; onto(o, q, max(0, x), max(0, y))
        return V.stackpic([o, V.letters(str(g['text']), round(62 * z), V.COL.get(g.get('color', 'w')), font)], 0, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8)) if g.get('text') else o
    if k == 'versus':                                        # two items against each other
        a, b = (slot(V, n, max(3, round(9 * z))) for n in g['items']); m = V.letters('VS', round(70 * z), V.COL['y'], font); gap = round(40 * z); h = max(a.shape[0], m.shape[0]); o = np.zeros((h, a.shape[1] + b.shape[1] + m.shape[1] + 2 * gap, 4), np.uint8)
        onto(o, a, 0, 0); onto(o, m, a.shape[1] + gap, (h - m.shape[0]) // 2); onto(o, b, o.shape[1] - b.shape[1], 0); return o
    if k == 'tooltip':                                       # name and lines as the game shows an item: dark plate, violet edge
        R = [V.letters(str(g['title']), round(50 * z), V.COL.get(g.get('color', 'a')), font)] + [V.letters(s, round(40 * z), (170, 170, 178) if i % 2 == 0 else (110, 130, 255), font) for i, s in enumerate(str(g.get('text', '')).split('\n')) if s]
        return V.stackpic(R, 30, lambda w, h: V.box(w, h, (18, 4, 22), (74, 24, 190), 0, 8, 238), left=True)
    if k == 'level':                                         # where we are on the ladder: "n" of "of", with a name
        n, of = int(g['n']), int(g['of']); c = V.COL[g.get('color') or ('g', 'a', 'y', 'o', 'r')[min(4, round(4 * (n - 1) / max(1, of - 1)))]]; s = round(58 * z); o = np.zeros((s, of * s + (of - 1) * s // 3, 4), np.uint8)
        for i in range(of): x = i * (s + s // 3); o[:, x:x + s] = (12, 12, 16, 235); e = max(4, s // 9); o[e:-e, x + e:x + s - e] = (*(c if i < n else (62, 62, 70)), 255)
        return V.stackpic([o, *([V.letters(str(g['text']), round(56 * z), c, font)] if g.get('text') else [])], 0, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8), gap=round(24 * z))
    if k == 'ruler':                                         # a bracket that grows to its width, with the measured distance
        w = round(W * g.get('wide', .5)); e = min(1., u / .3); e = e * e * (3 - 2 * e); a = max(24, round(w * e)); t = max(6, round(9 * z)); h = round(52 * z); o = np.zeros((h, w, 4), np.uint8); x0 = (w - a) // 2; c = V.COL.get(g.get('color', 'w'))
        for grow, col in ((0, (12, 12, 16)), (max(2, t // 4), c)):
            for y0, y1, xa, xb in ((h // 2 - t, h // 2 + t, x0, x0 + a), (0, h, x0, x0 + 2 * t), (0, h, x0 + a - 2 * t, x0 + a)): o[y0 + grow:y1 - grow, xa + grow:xb - grow] = (*col, 255)
        return V.stackpic([V.letters(str(g['text']), round(56 * z), c, font), o], 0, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8), gap=round(12 * z))
    if k == 'note':                                          # a page with one passage marked: own words or a source named in "from_"
        s = round(38 * z); rows = [ink(V.letters(q, s, (255, 255, 255), font)) for q in str(g['text']).split('\n')]; m = g.get('mark'); L = str(g['text']).split('\n'); pad = 44
        o = V.stackpic(rows, pad, lambda w, h: V.box(w, h, (246, 243, 232), (24, 24, 30), 0, 6, 252), gap=18, left=True)
        if m is not None:
            y = pad + sum(r.shape[0] + 18 for r in rows[:m]); w = round(rows[m].shape[1] * min(1., max(0., (u - .25) / .45)))
            if w > 4: q = o[y:y + rows[m].shape[0], pad:pad + w]; light = q[..., :3].min(-1) > 170; q[light] = (255, 226, 74, 252)
        if g.get('source'): o = V.stackpic([o, V.letters(str(g['source']), round(26 * z), V.COL['w'], font)], 0, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8), gap=10)
        return o
    if k == 'no': return X.no_sign(round(W * .42 * z), g.get('white', False))
    if k == 'label':                                         # a tag with version, time or name: dark plate, one light edge
        c = V.COL.get(g.get('color', 'w'), V.COL['w']); q = V.letters(str(g['text']), round(56 * z), c, font); return V.stackpic([q], 22, lambda w, h: V.box(w, h, (12, 12, 16), c, 0, 5, 225))
    if g.get('clip'): f, _, _ = V.scene_log(P, g['clip']); im = next(V.frames(f, V.clip_time(P, g['clip'], g.get('from', 0)), 1, 30))
    else:
        import cv2
        im = cv2.imdecode(np.fromfile(V.rel(P, g['file']), np.uint8), cv2.IMREAD_COLOR); im = cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
    if g.get('crop'): h, w = im.shape[:2]; x0, y0, x1, y1 = g['crop']; im = im[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
    return X.card(im, round(W * .8 * z))
