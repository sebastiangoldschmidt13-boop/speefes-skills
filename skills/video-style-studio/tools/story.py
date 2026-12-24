"""The story mode of voice_cut.py: host, impact frames, freeze, slide, particle room, labels, picture cards, no-sign. Read by voice_cut.py, fields in references/story-format.md."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os, re, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import story_fx as X, mc_host as H
KINDS = ('label', 'inset', 'no')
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
        if g.get('kind') == 'inset' and not g.get('clip') and not os.path.exists(V.rel(P, g.get('file', ''))): o.append(('FAIL', 'inset', f"no picture {g.get('file')}"))
    return o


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
    for h in s.get('impact', []):
        if 0 <= u - h < X.IMPACT_SEC: im = X.impact(im, u - h, at=tuple(s.get('impact_at', (.5, .45))), look=s.get('look', 'gold'), box=s.get('impact_box'))
    if s.get('lines'): q = s['lines']; q = q if isinstance(q, list) else [0, 9]; im = X.lines(im, u - q[0], tuple(s.get('lines_at', (.5, .45)))) if q[0] <= u < q[1] else im
    for q in s.get('puff', []): im = X.puff(im, u - q[0], *q[1:4], drift=tuple(q[4:6]) or (0., 0.))
    for q in s.get('confetti', []): im = X.confetti(im, u - q[0], *q[1:3])
    if s.get('fringe'): im = X.fringe(im, s['fringe'] * max(0., 1 - u / .4))
    return im


def graphic(V, P, g, font):
    """RGBA of the still kinds."""
    k = g['kind']; z = g.get('size', 1.); W = V.W
    if k == 'no': return X.no_sign(round(W * .42 * z), g.get('white', False))
    if k == 'label':                                         # a tag with version, time or name: dark plate, one light edge
        c = V.COL.get(g.get('color', 'w'), V.COL['w']); q = V.letters(str(g['text']), round(56 * z), c, font); return V.stackpic([q], 22, lambda w, h: V.box(w, h, (12, 12, 16), c, 0, 5, 225))
    if g.get('clip'): f, _, _ = V.scene_log(P, g['clip']); im = next(V.frames(f, V.clip_time(P, g['clip'], g.get('from', 0)), 1, 30))
    else:
        import cv2
        im = cv2.imdecode(np.fromfile(V.rel(P, g['file']), np.uint8), cv2.IMREAD_COLOR); im = cv2.cvtColor(im, cv2.COLOR_BGR2RGB)
    if g.get('crop'): h, w = im.shape[:2]; x0, y0, x1, y1 = g['crop']; im = im[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]
    return X.card(im, round(W * .8 * z))
