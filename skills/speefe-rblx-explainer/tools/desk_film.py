"""A list film on one stage: the presenter at a desk, a beginner beside it, every point acted out on its own stand behind them, a recap out of the film's own pictures.

  python desk_film.py kinds                    what a line can show
  python desk_film.py check FORM.json          is the form filled in right?
  python desk_film.py cut FORM.json CUT.json   the cut file with lines and facts, before the voice is spoken
  python desk_film.py build FORM.json DIR      after `voice_cut.py words`: DIR/scene.json, and shots, graphics and sounds in DIR/cut.json

The form (examples/desk.form.json):
  "names": the points, one or two words each. "lines": say, part (0 opening, 1.. the points, "recap", "end"), show, title, items, feel, and for a fact "page" (the exact sentence) and "source".
Only words are chosen in the form. Where things stand, how they move and what the camera sees is decided here.
The camera stands at -z and looks to +z: +x is LEFT in the picture.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, math, os, re, sys
import numpy as np

KINDS = {
    'face': 'the presenter speaks at the desk, "title" are the key words',
    'laptop': 'the real page on the laptop with its sentence marked, "title" is the name of the page. Only for a line with "page"',
    'type': 'the laptop from the front, "title" is typed letter by letter: a command, a prompt, a file name',
    'compare': 'two stands, players run from the bad one to the good one: items are [bad, good]',
    'gate': 'a red gate stops players, then it turns green and they run through: items are [the trouble, on the red gate; what is GOOD afterwards, on the green gate], never two bad things',
    'swap': 'the same place twice: first grey, crooked and sad, then in a blink whole and colourful. For one thing done badly and then well: items are [before, after]',
    'pile': 'sheets pile up on the head of the beginner until everything falls down: too much of something',
    'break': 'a finished house blows up: something goes wrong',
    'build': 'a house builds itself: something works',
    'chest': 'a treasure chest opens: what one gets',
    'robots': '2 or 3 little robots build a wall together, one item is the name of each',
    'levels': '2 to 4 steps, each higher than the one before, one item each',
    'links': 'a net of 3 to 6 linked balls, each a thing with a name (a file, a tool, a page), the first item is the middle one',
    'crowd': 'a crowd of players reacts'}
MANY = dict(face=(0, 0), laptop=(0, 0), type=(0, 0), compare=(2, 2), gate=(2, 2), swap=(2, 2), pile=(0, 0), chest=(0, 0), robots=(2, 3), levels=(2, 4), links=(3, 6), crowd=(0, 0), **{'break': (0, 0), 'build': (0, 0)})
LETTERS = dict(compare=16, gate=16, swap=16, robots=12, levels=11, links=13); TITLE = 24; TYPED = 46; NAME = 16
WORSE = set('loses lose lost loss broken breaks break fail fails failed error errors wild slow messy mess wrong stuck hidden bad crash crashes crashed lag laggy dead ban banned blocked denied missing forgets empty late'.split())          # never on the green side
ACTED = ('compare', 'gate', 'swap', 'pile', 'break', 'build', 'chest', 'robots', 'levels', 'links', 'crowd')
FALLS_ = ('break', 'pile')
FEELS = ('calm', 'normal', 'hype', 'shock', 'dry')
LOOKS = [dict(a='#22c7de', key='a', b='#ff8a3d', floor='#a99bf2', wall='#5b4bd6', pad='#ffd34d'), dict(a='#ffb52e', key='y', b='#3d7bff', floor='#7fd9c0', wall='#167a68', pad='#ff8fb8'),
         dict(a='#ff9a3d', key='o', b='#6a5bff', floor='#9ec9ff', wall='#2456c4', pad='#8be98b'), dict(a='#59d96a', key='g', b='#ff5fa2', floor='#ffc9a3', wall='#b3502c', pad='#7fd4ff')]
DARK, GOOD, BAD = '#171b2e', '#2fd46a', '#ff4747'
STAND = {0: (27, 60), 1: (9.5, 28), 2: (-9.5, 28), 3: (0, 52), 4: (-24, 40), 5: (-27, 64)}          # where each point is acted out: all of them stay to the end and are seen behind the desk
RISE = .85; DESK = 2.2                                                                                             # height of the table
SHIRTS = ('red', 'cyan', 'purple', 'orange', 'pink', 'teal', 'white'); SKIN = ('yellow', '#f2c9a0', '#b87a4b', 'yellow')


def words(s): return re.findall(r"[a-z0-9']+", s.lower())
def points(form): return [x for x in form['names'] if x.strip()]
def tint(t):
    """The last word that carries something is coloured."""
    W = t.split(); k = max([i for i, w in enumerate(W) if len(w) > 2] or [len(W) - 1]); return ' '.join(f'*{w}*' if i == k and len(W) > 1 else w for i, w in enumerate(W))
def broken(t, most=13):
    """Key words in two lines when they are long."""
    W = t.split()
    if len(t) <= most or len(W) < 2: return t
    k = min(range(1, len(W)), key=lambda k: abs(len(' '.join(W[:k])) - len(' '.join(W[k:])))); return ' '.join(W[:k]) + '\n' + ' '.join(W[k:])


def check(form):
    """Faults of a form, in plain words."""
    if 'names' not in form or 'lines' not in form: return ['the form needs "names" and "lines"']
    if any(k not in x for x in form['lines'] for k in ('part', 'say', 'show')): return ['every line needs "part", "say" and "show"']
    o = []; N = points(form); L = form['lines']
    if not 2 <= len(N) <= 5: o.append(f'{len(N)} names, 2 to 5 points wanted')
    for n in N:
        if len(n) > NAME: o.append(f'the name "{n}" has {len(n)} letters, {NAME} at most')
    if not L: return o + ['no lines']
    if L[0]['part'] != 0 or L[0]['show'] not in ACTED or L[0]['show'] == 'links': o.append('line 1 must be acted out: ' + ', '.join(k for k in ACTED if k != 'links'))
    for p in range(1, len(N) + 1):
        X = [x for x in L if x['part'] == p]
        if not X: o.append(f'point {p} has no line')
        elif not any(x['show'] in ACTED for x in X): o.append(f'point {p} is only told: one of its lines must be acted out')
    for i, x in enumerate(L):  # the played pictures have the colours of the look: a colour that is said and not seen is a fault
        hue = re.search(r'\b(red|green|blue|yellow|orange|purple|pink)\b', x['say'].lower())
        if hue and x['show'] in ACTED: o.append(f'line {i + 1} says "{hue[0]}", but "{x["show"]}" is not painted {hue[0]}: say it without a colour, or show the face')
    seq = [{'recap': 90, 'end': 91}.get(x['part'], x['part']) for x in L]
    if seq != sorted(seq): o.append('the parts are not in order')
    if L[-1]['part'] != 'end': o.append('the last line must be part "end"')
    for i, x in enumerate(L, 1):
        k = x['show']; I = [y for y in x.get('items', []) if y.strip()]; t = x.get('title', '').strip()
        if k not in KINDS: o.append(f'line {i}: there is no show {k}'); continue
        lo, hi = MANY[k]
        if not lo <= len(I) <= hi: o.append(f'line {i}: {k} takes {lo} to {hi} items, not {len(I)}' if hi else f'line {i}: {k} takes no items')
        for y in I:
            if len(y) > LETTERS.get(k, 99): o.append(f'line {i}: "{y}" has {len(y)} letters, {k} takes {LETTERS[k]} at most')
        if k in ('gate', 'compare', 'swap') and len(I) == 2 and WORSE & set(words(I[1])) and not {'no', 'not', 'never', 'less', 'fixed'} & set(words(I[1])): o.append(f'line {i}: "{I[1]}" stands on the green side where players cheer, so it must be the good result; the trouble is item 1')
        if x['part'] != 'recap' and not 2 <= len(t) <= (TYPED if k == 'type' else TITLE): o.append(f'line {i}: the title of {k} needs 2 to {TYPED if k == "type" else TITLE} letters, it has {len(t)}')
        if k == 'laptop' and len(x.get('page', '').split()) < 4: o.append(f'line {i}: laptop needs the sentence of the page')
        if x.get('feel', 'normal') not in FEELS: o.append(f'line {i}: feel is one of ' + ', '.join(FEELS))
    return o


class Stage:
    def __init__(s, look, user): s.c, s.user, s.props, s.vis, s.people, s.acts, s.gfx, s.snd, s.n, s.turns = look, user, [], [], [], [], [], [], 0, {}
    def block(s, i, at, size, color, t=0., anim='pop', end=None, shape='Block', **k):
        """at is the middle."""
        s.props.append({'id': i, 'shape': shape, 'at': [round(at[0], 3), round(at[1] - size[1] / 2, 3), round(at[2], 3)], 'size': [round(v, 3) for v in size], 'color': color, 'in': {'t': round(max(0, t), 3), 'anim': anim if t > 0 else 'none'}, **({'out': {'t': round(end, 3), 'anim': 'none'}} if end else {}), **k})
    def text(s, i, words_, at, w, h, color='#ffffff', t=0., end=None, anim='pop', font=None): s.block(i, at, (w, h, .1), color, t, anim, end, 'Text', text=words_, turn=[180, 0, 0], **({'font': font} if font else {}))
    def pad(s, i, x, z, r, color, t=0.): s.block(i, (x, .06, z), (.5, 2 * r, 2 * r), color, t, 'pop', None, 'Cylinder', turn=[0, 0, 90])
    def noob(s, i, at, yaw=0, t=None, pose='idle', shirt=None, skin=None):
        s.n += 1; s.people.append(dict(id=i, at=[round(v, 3) for v in at], yaw=yaw, pose=pose, look=dict(skin=skin or SKIN[s.n % 4], shirt=shirt or SHIRTS[s.n % 7], pants=('lime', 'blue', 'brown')[s.n % 3]), **({} if t is None or t <= 0 else dict(born=round(t, 3)))))
    def act(s, who, t, do, **k): s.n += 1; s.acts.append(dict(who=who, t=round(max(0, t), 3), do=do, id=f'n{s.n}', **k))
    def fx(s, i, kind, at, t, **k): s.vis.append(dict(type=kind, id=i, at=[round(v, 3) for v in at], t=round(t, 3), **k))
    def sound(s, t, name, db=-6, len=None):
        """db is meant as in a mixer, the cut file wants a factor: -7 written there was seven times too loud (2026-12-28). A tuple of names takes turns."""
        if not isinstance(name, str): s.turns[name] = s.turns.get(name, -1) + 1; name = name[s.turns[name] % sum(1 for _ in name)]
        s.snd.append(dict(at=round(max(0, t), 3), sound=name, gain=round(1.3 * 10 ** (db / 20), 2), **(dict(len=round(len, 2)) if len else {})))
    def bar(s, i, p, q, z, thick, color, t, end=None): d = math.hypot(q[0] - p[0], q[1] - p[1]); s.block(i, ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2, z), (thick, d, thick), color, t, 'pop', end, material='Neon', turn=[0, 0, -math.degrees(math.atan2(q[0] - p[0], q[1] - p[1]))])
    def mark(s, i, ok, x, y, z, k, t, end=None):
        for n, (p, q) in enumerate([((x + .9 * k, y), (x + .25 * k, y - .75 * k)), ((x + .32 * k, y - .72 * k), (x - 1.05 * k, y + k))] if ok else [((x - .8 * k, y - .8 * k), (x + .8 * k, y + .8 * k)), ((x + .8 * k, y - .8 * k), (x - .8 * k, y + .8 * k))]): s.bar(f'{i}{n}', p, q, z, .42 * k, GOOD if ok else BAD, t + .1 * n, end)


def house(c, x, z):
    """(middle, size, colour) of every block, from the ground up."""
    B = [((0, .3), (6.4, .6, 3.4), c['pad'])] + [((u, 1.7), (1.5, 2.2, 3), c['a']) for u in (2.4, -2.4)] + [((u, 1.7), (.7, 2.2, 3), c['b']) for u in (1.1, -1.1)] + [((0, 3.2), (6.4, .8, 3), c['a']), ((0, 4.05), (7, .9, 3.8), c['wall']), ((0, 4.9), (4.8, .8, 3.4), c['wall']), ((0, 5.6), (2.4, .6, 3), c['wall'])]
    return [((x + a, y, z), size, col) for (a, y), size, col in B]


def play(S, i, L, t, b, end, when, at, near=None, hold=None):
    """One acted line on its stand. t to b: the line. end: when the stand is needed for something else. when(k, n): second at which item k of n is named."""
    k, c, p = L['show'], S.c, f'd{i}'; I = [y.strip() for y in L.get('items', []) if y.strip()]; n = len(I); x, z = at; d = b - t; key = lambda v: round(v, 3); off = min(end or 9e9, b + .15)          # signs go with their line, things stay
    after = lambda q, room: max(q, min(hold + .04, b - room)) if hold else q          # a face shot opens the film: nothing bursts, falls or runs into the lens before it ends (2026-12-28)
    if k == 'compare':
        q = max(when(1, 2), t + .5); go = max(q, hold - .1) if hold else q          # hold: the face shot ends. Nobody runs past the lens before
        for j, (u, col) in enumerate(((x + 2.7, '#8f94a8'), (x - 2.7, c['pad']))):
            s0 = t if not j else min(q, t + .15) if t <= 0 else t + .12; S.pad(f'{p}p{j}', u, z, 2.5, col, s0); S.text(f'{p}t{j}', I[j], (u, 7.6, z - .6), 4.9, 1.4, '#ffffff', s0 if not j else q, off if j or not near or near < q + .3 else near)
        for j, (y, a, w) in enumerate(((.8, 0, 1.6), (2.2, 9, 1.4), (3.4, -14, 1.2))): S.block(f'{p}b{j}', (x + 2.7 + .2 * (-1) ** j, y * .85, z - 1.3), (w, 1.2 if j < 2 else .9, 1.3), ('#6d7286', '#7c8196', '#8f94a8')[j], t, 'drop', end, turn=[12 * j, 0, a])
        for j in range(4): S.block(f'{p}g{j}', (x - 2.7, .65 + 1. * j, z - 1.3), (1.9 - .3 * j, 1., 1.9 - .3 * j), (c['a'], c['b'])[j % 2], q - .1 + .07 * j, 'drop', end)
        S.block(p + 's', (x - 2.7, 4.75, z - 1.3), (.8,) * 3, '#fff2a8', q + .2, 'pop', end, 'Ball', material='Neon', idle='bob')
        for j in range(6):
            u = x + 2.7 + (-1.75, .1, 1.75, -1., 1., 2.)[j]; w = z + (.5 if j != 1 and j < 3 else 1.4 if j == 1 else 2.6); S.noob(f'{p}n{j}', (u, 0, w), 180 if j % 2 else 150, t + .05 * j if t > 0 else None, 'sway')
            if j != 1: S.act(f'{p}n{j}', go + .1 + .09 * j, 'run', to=[round(x - 2.7 + (-1.75, 0, 1.75, -1., 1., 0)[j], 2), 0, round(w, 2)], speed=20); S.act(f'{p}n{j}', go + .75 + .09 * j, 'cheer', to=[x, 0, z - 30])
            else: S.act(f'{p}n{j}', go + .4, 'shrug', to=[x, 0, z - 30])
        S.mark(p + 'x', False, x + 2.7, 3.2, z - 2.3, .95, go + .35, end); S.sound(t + .1, 'slip'); S.sound(go, 'airfast'); S.sound(go + .38, 'wrong', -7); return [q]
    if k == 'gate':
        q = after(max(when(1, 2), t + .9), 1.); S.pad(p + 'p', x, z, 4.6, c['pad'], t); S.block(p + 'red', (x, 3.1, z), (5, 6.2, .3), BAD, t, 'pop', q, material='Neon', alpha=.15)
        for col, u, v in (('#f4f6ff', t, q), (GOOD, q, end)): [S.block(f'{p}{col[1:3]}{m}', (x + dx, y, z), size, col, u, 'pop' if u == t else 'none', v, **(dict(material='Neon') if u == q else {})) for m, (dx, y, size) in enumerate(((2.95, 3.1, (.9, 6.2, 1.1)), (-2.95, 3.1, (.9, 6.2, 1.1)), (0, 6.6, (6.8, .9, 1.1))))]
        S.text(p + 't0', I[0], (x, 8.2, z - .6), 6.2, 1.5, '#ff7676', t + .05, q); S.text(p + 't1', I[1], (x, 8.2, z - .6), 6.2, 1.5, '#7dffb0', q, off)
        for j in range(5):
            u = x + (0, 1.5, -1.5, 2.6, -2.6)[j]; w = z - (2.8, 3.8, 3.6, 4.8, 4.6)[j]; S.noob(f'{p}n{j}', (u, 0, w), 180, t + .05 * j if t > 0 else None, 'sway')
            if not j: S.act(p + 'n0', t + .3, 'run', to=[x, 0, z - 1.3], speed=14); S.act(p + 'n0', min(t + .75, q - .1), 'shrug', to=[x, 0, z - 30])
            S.act(f'{p}n{j}', q + .12 + .1 * j, 'run', to=[round(x + (0, 1.6, -1.6, .8, -.8)[j], 2), 0, round(z + (1.6, 2.6, 2.6, 3.8, 3.8)[j], 2)], speed=22); S.act(f'{p}n{j}', q + 1. + .1 * j, 'cheer', to=[x, 0, z - 30])
        S.sound(t + .7, 'wrong', -8); S.sound(q, 'correct', -4); S.sound(q + .15, 'airlow', -8); return [q]
    if k == 'swap':          # one place, one camera, one thing changed
        q = min(max(when(1, 2), t + max(.95, d * .36)), b - .8); B = house(c, x, z); G_ = ('#8b90a3', '#777c90', '#9a9fb1'); S.pad(p + 'p0', x, z, 4.8, '#8f94a8', t); S.block(p + 'p1', (x, .1, z), (.5, 9.6, 9.6), c['pad'], q, 'none', None, 'Cylinder', turn=[0, 0, 90])
        for j, (m, size, col) in enumerate(B):
            lean = (0, 9, -7, 5, -8, 0, 11, -13, 17)[j % 9] if j else 0; S.block(f'{p}a{j}', (m[0] + .35 * math.sin(2.1 * j) * bool(j), m[1] * (.9 if j else 1), m[2]), size, G_[j % 3], t, 'pop', q, turn=[0, lean / 2, lean]); S.block(f'{p}b{j}', m, size, col, q, 'none', end)
        for j, (u, w) in enumerate(((4.1, -1.4), (-4.1, -1.6))): S.noob(f'{p}n{j}', (x + u, 0, z + w), 180, None if t <= 0 else t, 'idle'); S.act(f'{p}n{j}', t + .1, ('shrug', 'facepalm')[j], to=[x, 0, z - 30]); S.act(f'{p}n{j}', q + .06 + .12 * j, 'cheer', to=[x, 0, z - 30])
        S.text(p + 't0', I[0], (x, 8.3, z - .6), 6.6, 1.5, '#ff7676', t + .05, q); S.text(p + 't1', I[1], (x, 8.3, z - .6), 6.6, 1.5, '#7dffb0', q, off); S.fx(p + 'f', 'sparks', (x, 5., z - 2.4), q, reach=6); S.sound(t + .15, 'wrong', -9); S.sound(q - .16, 'airfast', -5); S.sound(q, 'chime', -4); return [q]
    if k == 'pile':
        q = after(t + d * .72, .7); m = 13; S.pad(p + 'p', x, z, 4.2, c['pad'], t); S.noob(p + 'n', (x, 0, z), 0, None if t <= 0 else t, 'hold', 'blue', 'yellow'); S.act(p + 'n', t + .05, 'cheer'); S.act(p + 'n', t + d * .4, 'shock'); S.act(p + 'n', q + .06, 'oof')
        for j in range(m):
            s0 = max(0, t - .5 if t <= 0 else t) + (q - t - .25) * (j / m) ** .8; side = (-1) ** j; y = 5.35 + .42 * j; fall = [dict(t=key(q - s0), move=[0, 0, 0], turn=[0, 0, 0]), dict(t=key(q - s0 + .22 + .02 * j), move=[side * (1. + .23 * (j % 5)), -y * .45, -.6], turn=[40 * side, 30, 70 * side]), dict(t=key(q - s0 + .5 + .02 * j), move=[side * (1.8 + .42 * (j % 5)), .2 - y, -1. - .3 * (j % 3)], turn=[90 * side, 0, 0])]
            S.block(f'{p}b{j}', (x + .16 * side, y, z), (3.5, .34, 2.6), ('#ffffff', c['a'], '#dfe5f7')[j % 3], s0, 'drop' if s0 > 0 else 'none', end, keys=fall)
            if not j % 2: S.sound(s0 + .3, ('flip', 'plop', 'slip'), -9)
        S.fx(p + 'f', 'boom', (x, 4.6, z - .4), q); S.sound(q, 'subdrop', -5); S.sound(q + .04, 'boom', -6); return [q]
    if k in ('break', 'build'):
        B = house(c, x, z); S.pad(p + 'p', x, z, 4.8, c['pad'] if k == 'build' else '#8f94a8', t); S.noob(p + 'n', (x + 3.3, 0, z - 3.), 150, None if t <= 0 else t, 'idle', 'blue', 'yellow')
        if k == 'build':
            e = min(.15, d * .5 / len(B)); q = t + .1 + e * len(B); [S.block(f'{p}b{j}', m, size, col, t + .1 + e * j, 'drop', end) for j, (m, size, col) in enumerate(B)]; [S.sound(t + .4 + e * j, ('place', 'plop'), -9) for j in range(0, len(B), 2)]
            S.act(p + 'n', t + .05, 'lookup', to=[x, 0, z]); S.act(p + 'n', q + .2, 'cheer', to=[x, 0, z - 30]); S.mark(p + 'x', True, x, 8.1, z - .8, 1.1, q + .25, end); S.fx(p + 'f', 'sparks', (x, 7.2, z - 2), q + .3); S.sound(q + .25, 'correct', -5); return [q]
        q = after(t + max(.75, d * .42), 1.)
        for j, (m, size, col) in enumerate(B):
            w = 2 * math.pi * j / len(B) + .4; far = 4.2 + 1.3 * (j % 3); s0 = max(0, t); K = [dict(t=key(q - s0), move=[0, 0, 0], turn=[0, 0, 0]), dict(t=key(q - s0 + .32), move=[round(math.cos(w) * far * .6, 2), 3.2 + (j % 3), round(math.sin(w) * far * .35 - 1.2, 2)], turn=[80 * (-1) ** j, 60, 90]), dict(t=key(q - s0 + .78), move=[round(math.cos(w) * far, 2), round(size[1] / 2 - m[1] + .1, 2), round(math.sin(w) * far * .6 - 2, 2)], turn=[150 * (-1) ** j, 0, 180])]; S.block(f'{p}b{j}', m, size, col, t, 'pop', end, keys=K)
        S.act(p + 'n', t + .05, 'present', to=[x, 0, z - 30]); S.act(p + 'n', q + .05, 'shock', to=[x, 0, z]); S.act(p + 'n', q + .9, 'facepalm', to=[x, 0, z - 30]); S.fx(p + 'f', 'boom', (x, 3.4, z - .6), q, size=1.3); S.sound(q, 'deepboom', -5); S.sound(q + .9, 'door', -9); return [q]
    if k == 'chest':
        q = t + max(.45, d * .32); S.pad(p + 'p', x, z, 3.8, c['pad'], t); S.vis.append(dict(type='chest', id=p, at=[x, .3, z], open=key(q), t=key(t), color='brown', **(dict(until=key(end)) if end else {}))); S.fx(p + 'f', 'sparks', (x, 3.4, z - 1), q + .05, reach=5)
        for j, u in enumerate((3.4, -3.4)): S.noob(f'{p}n{j}', (x + u, 0, z - 1.6), 150 if not j else 210, None if t <= 0 else t, 'idle'); S.act(f'{p}n{j}', t + .1, 'think', to=[x, 0, z]); S.act(f'{p}n{j}', q + .1 * j, 'shock' if not j else 'cheer', to=[x, 0, z - 6]); S.act(f'{p}n{j}', q + .9, 'cheer', to=[x, 0, z - 30])
        for j in range(5): S.block(f'{p}c{j}', (x + (j - 2) * .8, 3.2, z - .2), (.35, 1.2, 1.2), '#ffd23f', q + .05 * j, 'pop', end, 'Coin', keys=[dict(t=.3, move=[(j - 2) * .5, 2.2 + .5 * (j % 2), -1.]), dict(t=.75, move=[(j - 2) * .9, 1.5, -1.6])], idle='spin')
        S.sound(q - .05, 'airlow', -9); S.sound(q, 'glint', -4); S.sound(q + .3, 'register', -9); return [q]
    if k == 'robots':
        S.pad(p + 'p', x, z, 5., c['pad'], t); Q = [when(j, n) for j in range(n)]
        for j, y in enumerate(I):
            u = x + (n - 1) * 1.75 - 3.5 * j; q = Q[j]; col = (c['a'], c['b'], GOOD)[j]; kw = dict(idle='bob'); w = z - 1.6
            for m, (dx, dy, dz, size, cc, mat) in enumerate(((0, 1.35, 0, (1.9, 1.7, 1.4), col, None), (0, 2.85, 0, (1.6, 1.25, 1.3), '#e9edf5', None), (-.4, 2.9, -.68, (.32, .42, .1), col, 'Neon'), (.4, 2.9, -.68, (.32, .42, .1), col, 'Neon'), (0, 3.75, 0, (.42,) * 3, col, 'Neon'))): S.block(f'{p}r{j}{m}', (u + dx, dy, w + dz), size, cc, q, 'drop', end, **kw, **(dict(material=mat) if mat else {}))
            S.text(f'{p}t{j}', y, (u, 5.1, w - .2), 3.4, 1.15, '#ffffff', q + .2, off); S.sound(q, 'pop')
        e = max(.08, min(.2, d * .6 / 12))
        for j in range(12): S.block(f'{p}w{j}', (x + 3. - 2 * (j % 4), .8 + 1.5 * (j // 4), z + 2.4), (1.95, 1.45, 1.4), (c['wall'], c['b'], c['a'])[(j + j // 4) % 3], Q[0] + .4 + e * j, 'drop', end)
        return Q
    if k == 'levels':
        Q = []; S.pad(p + 'p', x, z, 5.2, c['pad'], t)
        for j, y in enumerate(I):
            q = when(j, n); u = x + (n - 1) * 1.25 - 2.5 * j; h = 1. + 4.4 * j / max(1, n - 1); S.block(f'{p}r{j}', (u, h / 2 + .2, z), (2.4, h, 2.4), (GOOD, '#ffd23f', '#ff8a3d', BAD)[round(3 * j / max(1, n - 1))], q, 'grow', end); S.text(f'{p}t{j}', y, (u, h + 1.1 if j < n - 1 or n == 1 else h * .5 if n > 2 else h - 1., z - 1.5), 2.9, 1.5, '#ffffff', q + .1, off); Q.append(q); S.sound(q, 'ding', -7)
        S.noob(p + 'n', (x - (n - 1) * 1.25, 5.6 if n > 1 else 1.2, z), 0, Q[-1] + .25, 'idle', 'blue', 'yellow'); S.act(p + 'n', Q[-1] + .5, 'cheer'); return Q
    if k == 'links':
        P = [(x, 4.4)] + [(x + 3.5 * math.cos(a), 4.6 + 2.9 * math.sin(a)) for a in (math.pi / 2 - 2 * math.pi * j / max(1, n - 1) for j in range(n - 1))]; Q = []; S.pad(p + 'p', x, z, 4.6, c['pad'], t)
        for j, y in enumerate(I):
            q = when(j, n); r = 1.7 if not j else 1.2; S.block(f'{p}b{j}', (*P[j], z), (r,) * 3, c['a'] if not j else c['b'], q, 'pop', end, 'Ball', material='Neon'); S.text(f'{p}t{j}', y, (P[j][0], P[j][1] - r * .5 - .6, z - .9), 3.3, 1., '#ffffff', q + .05, off); Q.append(q); S.sound(q, 'pop')
            if j: S.bar(f'{p}l{j}', P[0], P[j], z + .3, .16, '#eef1ff', q, end)
        return Q
    for j, (u, w) in enumerate((u, 2.3 * r + .6 * (m % 2)) for r, Q in enumerate(((1.3, -1.3, 3.9, -3.9), (0, 2.6, -2.6), (1.3, -1.3, 3.9, -3.9))) for m, u in enumerate(Q)): S.noob(f'{p}n{j}', (x + u, 0, z - 3.6 + w), 0,          # room for the arms: side by side they lay in one plane and flickered, and hid the faces (2026-12-28)
        t + .03 * j if t > 0 else None, {'shock': 'shock', 'dry': 'cross', 'calm': 'clap'}.get(L.get('feel'), 'cheer'))
    S.pad(p + 'p', x, z, 5.6, c['pad'], t); return [t + .1]


def table(S, gone):
    """The desk and its laptop. gone: (from, to) in which the laptop shows its other side to the camera."""
    c = S.c; S.block('desk', (0, DESK - .15, -1.9), (7.4, .3, 3.6), '#d3daee'); S.block('front', (0, (DESK - .3) / 2, -3.3), (7., DESK - .3, .3), c['wall']); S.block('stripe', (0, DESK - .55, -3.48), (7., .16, .06), c['a'], material='Neon'); [S.block(f'leg{k}', (3.3 * k, (DESK - .3) / 2, -.4), (.35, DESK - .3, .35), '#dfe4f2') for k in (-1, 1)]
    S.block('step', (0, RISE / 2, .9), (4.4, RISE, 2.4), c['wall']); S.block('cup', (2.9, DESK + .45, -2.4), (.9, .7, .7), c['b'], shape='Cylinder', turn=[0, 0, 90]); t = 0.
    for j, (a, b) in enumerate([*gone, (None, None)]):
        if a is None or a > t + .01: S.block(f'base{j}', (0, DESK + .06, -1.5), (2.7, .12, 1.7), '#c7cee0', t, 'none', a); S.block(f'lid{j}', (0, DESK + .68, -2.42), (2.7, 1.25, .1), '#aab4cf', t, 'none', a, turn=[0, -10, 0]); S.block(f'logo{j}', (0, DESK + .7, -2.5), (.42, .42, .04), c['a'], t, 'none', a, material='Neon', turn=[45, -10, 0])
        t = b


KEEP = re.compile(r"\b(no|not|never|without|only|unless|don't|doesn't|cannot|can't)\b", re.I)
LOOSE = set('a an the to of or and that with for your its is are as in on it from by at be can will so if when which'.split())
def shown(page, about, most=12):
    """What the laptop shows of a long sentence: the piece with the most words of the spoken line, at most 12 words. Nobody reads 25 words in three seconds. The form keeps the whole sentence as proof. A "not" or "only" always stays."""
    W = page.split(); stem = lambda t: {w[:5] for w in re.findall(r'[a-z]{4,}', t.lower())} - {'this', 'that', 'with', 'your', 'when', 'then', 'from', 'them', 'they', 'into', 'what', 'will', 'have', 'does', 'every', 'each', 'just', 'also', 'only', 'like', 'main'}; K = stem(about); best = None
    if len(W) <= most: return ' '.join(W)
    edge = lambda i: i in (0, len(W)) or W[i - 1][-1] in ',;:.'
    for i in range(len(W)):
        for j in range(i + 5, min(len(W), i + most) + 1):
            s = ' '.join(W[i:j]); hit = len(K & stem(s))
            if hit and (edge(j) or W[j - 1].lower() not in LOOSE) and not {m.lower() for m in KEEP.findall(page)} - {m.lower() for m in KEEP.findall(s)} and (best is None or (hit, edge(i) + edge(j), j - i) > best[0]): best = ((hit, edge(i) + edge(j), j - i), i, j)
    if not best: return ' '.join(W[:26]) + (' ...' if len(W) > 26 else '')
    _, i, j = best; return ('... ' if i else '') + ' '.join(W[i:j]).rstrip(',;:') + ('' if j == len(W) else ' ...')
def screen(S, i, L, a, b):
    """The laptop from the viewer's side: a page with its sentence marked, or a line that types itself."""
    c, p, z, w, h = S.c, f'l{i}', -1.35, 4.7, 2.5; y = DESK + .1 + h / 2; T = L['title'].strip(); f = z - .1; kw = dict(anim='none', end=b); B = lambda n, at, size, col, t=a, **k: S.block(p + n, at, size, col, t, **{**kw, **k})
    B('lid', (0, y, z), (w + .2, h + .2, .12), '#7f8ab0'); B('scr', (0, y, z - .07), (w, h, .04), '#0f1220'); B('base', (0, DESK + .06, z - 1.75), (w + .2, .12, 3.4), '#7f8ab0'); B('keys', (0, DESK + .13, z - 1.2), (w - .4, .03, 1.7), '#1c2236'); B('pad', (0, DESK + .13, z - 2.75), (1.7, .03, .95), '#6c77a0')
    B('bar', (0, y + h / 2 - .17, f), (w, .34, .04), '#e3e8f6'); [B(f'o{j}', (w / 2 - .22 - .2 * j, y + h / 2 - .17, f - .04), (.13,) * 3, q, shape='Ball') for j, q in enumerate(('#ff5f57', '#febc2e', '#28c840'))]
    if L['show'] == 'laptop':
        S.text(p + 'u', T, (-.25, y + h / 2 - .17, f - .05), 3.4, .25, '#1b2140', a, b, 'none'); Q = shown(L['page'], L['say'] + ' ' + T); q = a + min(.45, (b - a) * .25); hh = min(1.72, .5 + .36 * math.ceil(len(Q) / 30))
        B('m', (0, y - .12, f), (w - .35, hh, .03), '#ffe14d', q, anim='pop'); S.text(p + 'x0', Q, (0, y - .12, f - .06), w - .6, hh - .2, '#f3f6ff', a, q, 'none'); S.text(p + 'x1', Q, (0, y - .12, f - .06), w - .6, hh - .2, '#14182a', q, b, 'none'); S.sound(a, 'mouse', -8); S.sound(q, 'slip', -6); return [q]
    m = min(10, max(3, len(T) // 3)); e = min(1.5, max(.5, (b - a) * .55)) / m
    for j in range(m): u = a + .12 + e * j; S.text(f'{p}x{j}', '> ' + T[:math.ceil(len(T) * (j + 1) / m)] + ('_' if j < m - 1 else ''), (0, y - .1, f - .06), w - .5, 1.5 if len(T) > 18 else .8, '#7dffb0', u, u + e if j < m - 1 else b, 'none', 'RobotoMono')
    S.sound(a + .12, 'typing', -8, len=e * m); S.sound(a + .16 + e * m, 'ping', -9); return [a + .12 + e * m]


TALK = dict(calm=('talk', 'think', 'explain'), normal=('explain', 'talk', 'present'), hype=('celebrate', 'explain', 'reveal'), shock=('shock', 'explain', 'nope'), dry=('shrug', 'cross', 'facepalm'))
MEAN = [({'no', 'not', 'never', 'dont', "don't", 'without', 'skip', 'stop', 'wrong', "isn't", "doesn't"}, 'nope', 'shrug'), ({'why', 'how', 'which', 'what', 'who'}, 'shrug', 'think'), ({'all', 'every', 'everything', 'whole', 'huge', 'big'}, 'reveal', 'present')]
def meant(mine, a, b, user):
    """The gesture that fits a word said between a and b, or None."""
    W = {w for x in mine if a - .1 <= x[1] < min(b, a + 1.2) for w in words(x[0])}; return next(((real if user else noob) for K, real, noob in MEAN if K & W), None)
KID = dict(calm='think', normal='sway', hype='cheer', shock='shock', dry='shrug')
PUSH = .05          # every shot goes in, by this share of its distance a second (measured on a film that held its viewers: 5 %)
def move(a, b, p, q, l, m, f, g, hit=None):
    """One push from p towards q. hit: the second of the key word; the camera jumps in a fifth just before it and stands still on the word."""
    p, q, l, m = (np.array(v, float) for v in (p, q, l, m)); d = np.linalg.norm(p - l); w = q - m; far = lambda t: d * (1 - PUSH * (t - a)); at = lambda t: m + w / np.linalg.norm(w) * far(t); K = lambda t, pos, look, fov: dict(t=round(t, 3), pos=[round(float(v), 3) for v in pos], look=[round(float(v), 3) for v in look], fov=round(fov, 2))
    mix = lambda t: p + (at(b) - p) * min(1, max(0, (t - a) / max(.1, b - a))); look = lambda t: l + (m - l) * min(1, max(0, (t - a) / max(.1, b - a)))
    if hit is None or hit - .3 < a + .35 or b - hit < .45: return dict(keys=[K(a - .4, p + (p - mix(b)) * .4 / max(.4, b - a), l, f), K(b + .4, mix(b) + (mix(b) - p) * .4 / max(.4, b - a), m, g)])
    u, v = hit - .3, hit - .13; near = lambda t: look(t) + (mix(t) - look(t)) * .8; return dict(keys=[K(a - .4, p, l, f), K(u, mix(u), look(u), f), K(v, near(v), look(v), f), K(b + .4, look(b) + (mix(b) - look(b)) * .77, m, f)])
def camera(kind, n, a, b, at, dx=0., hit=None):
    """One slow move from a to b. n: how often this kind came before, so that neighbours never look alike."""
    x, z = at
    if kind == 'mid': p, q, f = (((.5, 6., -12.6), (.3, 5.9, -11.7), 45), ((1.7, 6.6, -12.2), (1.1, 6.3, -11.5), 45))[n % 2]; return move(a, b, p, q, (0, 4.95, 0), (0, 5., 0), f, f - 1, hit)
    if kind == 'close': p, q, f = (((1.3, 5.9, -8.5), (1., 5.9, -7.9), 44), ((.2, 6.4, -8.1), (.1, 6.3, -7.6), 44))[n % 2]; return move(a, b, p, q, (0, 5.5, 0), (0, 5.55, 0), f, f, hit)
    if kind == 'duo': return move(a, b, (-1., 6.2, -14.8), (-1.2, 6.1, -14.2), (-1.85, 4.6, 0), (-1.85, 4.65, 0), 50, 49)
    if kind == 'laptop': return dict(keys=[dict(t=round(a - .1, 3), pos=[.5, 7.6, -13.6], look=[0, 4.8, -.5], fov=50), dict(t=round(a + .02, 3), pos=[.5, 7.55, -13.4], look=[0, 4.8, -.5], fov=50), dict(t=round(a + .42, 3), pos=[.22, 7.05, -9.75], look=[0, 4.25, -1.35], fov=57), dict(t=round(b + .4, 3), pos=[.05, 6.85, -9.75 + min(1., .35 * (b - a))], look=[0, 4.2, -1.35], fov=56)])          # a dive into the screen
    if kind == 'laptop-': return move(a, b, (.25, 7.1, -9.7), (.1, 6.95, -9.2), (0, 4.25, -1.35), (0, 4.2, -1.35), 57, 56)
    if kind == 'out': h = min(.75, (b - a) * .35); return dict(keys=[dict(t=round(a - .05, 3), pos=[.6, 5.9, -8.6], look=[0, 5.3, 0], fov=46), dict(t=round(a + h, 3), pos=[.5, 5.85, -8.2], look=[0, 5.3, 0], fov=46), dict(t=round(a + h + .95, 3), pos=[.8, 8.6, -19.], look=[0, 4.6, 2], fov=54), dict(t=round(b + .4, 3), pos=[.4, 9.2, -20.6], look=[0, 4.8, 4], fov=54)])          # close first, then back until everybody is in it
    if kind == 'nose': s = 1 if n < 0 else -1; return move(a, b, (x + dx + .9 * s, 4.9, z - 5.3), (x + dx + .6 * s, 4.8, z - 4.7), (x + dx, 4.3, z), (x + dx, 4.3, z), 42, 41)          # one face, half as wide as the picture. n below 0: from the other side, past the one who stands in front
    if kind == 'near': s = (-1, 1)[n % 2]; return move(a, b, (x + dx + 2.4 * s, 5., z - 14.2), (x + dx + 1.5 * s, 5.2, z - 13.2), (x + dx, 4.3, z), (x + dx, 4.4, z), 54, 53)
    p, q = (((1.9, 7.4, -19.4), (.9, 7., -17.9)), ((-2.4, 9.4, -18.8), (-1.2, 8.4, -17.9)), ((2.8, 5.2, -19.), (1.6, 5.6, -17.9)))[n % 3]; return move(a, b, (x + p[0], p[1], z + p[2]), (x + q[0], q[1], z + q[2]), (x, 4.4, z), (x, 4.4, z), 58 + 5 * bool(dx), 56 + 5 * bool(dx))          # two things side by side need more room


def cuts(a, b, mine, W, every=1.9):
    """Where a line is cut: on a word, about every two seconds. (second, the word as the cut file names it)"""
    k = max(1, min(3, max(round((b - a) / every), math.ceil((b - a) / 3.2)))); o = []; bare = lambda t: re.sub(r'[^a-z0-9]', '', t.lower())
    for j in range(1, k):
        L = [w for w in mine[1:] if words(w[0]) == [bare(w[0])] and w[1] - .08 - (o[-1][0] if o else a) > .9 and b - w[1] > .85]
        if not L: continue
        w = min(L, key=lambda w: abs(w[1] - a - (b - a) * j / k)); same = [x for x in W if bare(x[0]) == bare(w[0])]; o.append((w[1] - .08, ' '.join(words(w[0])) + (f'#{same.index(w) + 1}' if same.index(w) else '')))
    return o


NOSE = dict(compare=(.95, .5, 0), gate=(2.6, -4.8, -1), swap=(4.1, -1.4, -1), pile=(0, 0, 0), chest=(3.4, -1.6, -1), crowd=(1.3, -3.6, -1), **{k: (3.3, -3., -1) for k in ('break', 'build')})          # exactly one player with nobody and nothing in front (x and z on the stand), and the side to look from. It was aimed between them once: one saw shoulders and a block (2026-12-28)
def soon(a, b, mine, W, C):
    """The first line shows a second picture within its first second, a face very close: films that beat their own account did it after 0.3 to 0.9 s (2026-12-28). C: the cuts as they were. None: no word fits."""
    bare = lambda t: re.sub(r'[^a-z0-9]', '', t.lower()); ok = [w for w in mine[1:] if words(w[0]) == [bare(w[0])]]; name = lambda w: (w[1] - .08, ' '.join(words(w[0])) + (f'#{[x for x in W if bare(x[0]) == bare(w[0])].index(w) + 1}' if [x for x in W if bare(x[0]) == bare(w[0])].index(w) else ''))
    e = next((w for w in sorted(ok, key=lambda w: abs(w[1] - .95)) if .6 <= w[1] - .08 - a <= 1.25), None)
    if not e: return None
    u = e[1] - .08; rest = [c for c in C if c[0] - u > .82][:2] or [name(w) for w in ok if w[1] - .08 - u > .82 and b - w[1] > .85][:1]
    if rest and len(rest) < 2 and b - rest[-1][0] > 3: rest += sorted((name(w) for w in ok if w[1] - .08 - rest[-1][0] > .9 and b - w[1] > .85), key=lambda c: abs(c[0] - (rest[-1][0] + b) / 2))[:1]          # no picture longer than three seconds
    return [name(e), *rest] if rest else None


def icon():
    """find(word) of the picture stickers next door, or nothing when that skill is not there."""
    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'video-style-studio', 'tools')
    if d not in sys.path and os.path.exists(os.path.join(d, 'stickers.py')): sys.path.append(d)
    try: import stickers; return stickers.find
    except ImportError: return lambda w: None
def stuck(L, W, start, stop):
    """An own little picture beside the presenter for a word one can draw: folder, chat, key. At most two a line, never the same one twice in a row, the sides take turns."""
    find = icon(); G = []; last = None; side = 0
    for i, x in enumerate(L):
        if x['show'] in ACTED or x['part'] == 'recap': continue
        t = -9.
        for w in [w for w in W if w[3] == i]:
            n = find(w[0]) if words(w[0]) else None; u = round(max(start[i] + .05, w[1] - .1), 3)
            if not n or n == last or u - t < .9 or stop[i] - u < .5 or sum(g['line'] == i for g in G) > 1: continue
            for g in G[-1:]: g['until'] = min(g['until'], u - .02) if g['line'] == i else g['until']
            G.append(dict(kind='sticker', at=u, until=round(min(stop[i] - .03, u + 1.6), 3), name=n, x=(.84, .16)[side % 2], y=.29 if x['show'] in ('laptop', 'type') else .42, size=.95, line=i)); last, t = n, u; side += 1
    return [{k: v for k, v in g.items() if k != 'line'} for g in G]


FEEL = dict(turn=('think', 'bot_think', 'wait_what', 'cat_stare'), tip=('thumbs_up', 'cat_nod', 'big_brain', 'salute', 'cat_jump'), ask=('side_eye', 'popcorn', 'cat_stare', 'wait_what'))          # they take turns from film to film
def felt(L, start, stop, G, look=0):
    """Our own drawn figure feels with the viewer: thinks at the turn, is happy at the best tip, waits at the question: player, cat or robot. Three a film at most, each once, where an icon would stand. Speed lines in the first second. Without the reactions next door nothing is added."""
    icon()
    try: import reactions, memefx
    except ImportError: return G
    face = [i for i, x in enumerate(L) if x['show'] == 'face' and x['part'] != 'recap']; tips = [i for i in face if isinstance(L[i]['part'], int) and L[i]['part'] and i and L[i - 1]['show'] in ACTED]
    have = lambda k: [q for q in FEEL[k] if q in reactions.LOOPS] or ['think']; one = lambda k: have(k)[look % len(have(k))]; plan = {i: one('turn') for i in face if L[i]['part'] == 0 and i} | ({tips[-1]: one('tip')} if tips else {}) | {i: one('ask') for i in face if L[i]['part'] == 'end'}; used = set(); O = []
    for i, name in sorted(plan.items()):
        a, b = start[i] + .2, stop[i] - .1
        if name in used or b - a < .8: continue
        used.add(name); O.append(dict(kind='reaction', at=round(a, 3), until=round(min(b, a + 1.9), 3), name=name, x=(.83, .17)[len(O) % 2], y=.4, size=.62))
    near = lambda g: any(g['at'] < o['until'] + .1 and g['until'] > o['at'] - .1 for o in O)
    return [g for g in G if not near(g)] + O + ([dict(kind='speedlines', at=.05, until=.8, x=.5, y=.5, quiet=True)] if L[0]['show'] in ACTED else [])


def game(L, start, stop, G, hits, look, shots, own):
    """What a game shows: hearts fall when something breaks, a note slides in when something works, and a drawn change of picture opens each point. hits: the second of the event of each acted line. own: the line of every shot."""
    icon()
    try: import hud, vfx_more, stickers
    except ImportError: return G
    G = list(G)
    for i, x in enumerate(L):
        big = next((g for g in G if g['kind'] == 'big' and start[i] <= g['at'] < stop[i]), None); t = ' '.join(w[:1].upper() + w[1:] if w.isalpha() and w == w.lower() else w for w in x.get('title', '').split()); q = hits.get(i)
        if not i or not big or q is None or not t: continue
        if x['show'] in FALLS_ and q - start[i] > .45 and stop[i] - q > .7: G[G.index(big)] = dict(kind='hud_health', at=round(start[i] + .05, 3), until=round(stop[i] - .03, 3), **{'from': 4}, to=0 if x['show'] == 'break' else 1, of=4, wait=round(max(.2, q - start[i] - .05), 2), text=' '.join(broken(tint(t)).replace('*', '').split()), y=.2)
        elif x['show'] in ('build', 'chest') and stop[i] - q > 1.15: G[G.index(big)] = dict(kind='hud_toast', at=round(q, 3), until=round(stop[i] - .03, 3), title='Unlocked', text=' '.join(broken(tint(t)).replace('*', '').split()), icon=next((n for n in map(stickers.find, words(t)) if n), 'trophy'), y=.2)
    new = [next((k for k, i in enumerate(own) if L[i]['part'] == p), None) for p in sorted({x['part'] for x in L if isinstance(x['part'], int) and x['part']})]; kinds = (('shape_wipe', 'slide_push'), ('page_peel', 'shape_wipe'), ('zoom_through', 'shape_wipe'))[look % 3]
    return G + [dict(kind=kinds[j % 2], at=shots[k]['at'], **({'shape': 'stud'} if kinds[j % 2] == 'shape_wipe' else {})) for j, k in enumerate(new[:3]) if k]


def build(name, form, W, spans, user=None, look=0, scenes='scenes'):
    """W: (word, from, to, line). spans: (from, to) of each line. Returns the scene plan, and shots, graphics and sounds for the cut."""
    said = [[w for w in W if w[3] == i] for i in range(len(spans))]; spans = [(w[0][1], max(w[-1][2], a[1])) if w else tuple(a) for w, a in zip(said, spans)]          # a line begins with its first word, as the editor counts it: half a second of silence before it made a clip too short (2026-12-28)
    talk = {k: tuple(v if user else dict(celebrate='cheer', reveal='present', nope='shrug').get(v, v) for v in V) for k, V in TALK.items()}          # some moves only a real avatar has
    c = LOOKS[look % len(LOOKS)]; S = Stage(c, user); L = form['lines']; N = points(form); n = len(L); early = [0.] + [.08 + min(.12, max(0., (spans[i][0] - spans[i - 1][1] - .08) * .6)) for i in range(1, n)]; start = [0.] + [max(0, spans[i][0] - early[i]) for i in range(1, n)]; length = round(spans[-1][1] + .8, 3); stop = start[1:] + [length]; cams, shots, count, seen, best, gone = [], [], {}, {}, {}, []
    S.people.append(dict(id='me', at=[0, RISE, .9], yaw=0, pose='idle', **(dict(user=user) if user else dict(look=dict(skin='yellow', shirt='blue', pants='lime')))))
    S.people.append(dict(id='kid', at=[-4.7, 0, -.6], yaw=-25, pose='sway', look=dict(skin='yellow', shirt='orange', pants='blue'))); S.block('helmet', (0, 5.15, 0), (2.3, 1.1, 2.1), c['a'], shape='Ball', follow='kid'); S.block('brim', (0, 4.95, 0), (.18, 2.7, 2.6), c['a'], shape='Cylinder', turn=[0, 0, 90], follow='kid')
    def turn(d, k): seen[k] = seen.get(k, -1) + 1; return d[seen[k] % len(d)]
    acted = [i for i in range(n) if L[i]['show'] in ACTED]; last = [-9.]; said_at = {}; seq_ = []
    def punched(i, j, u, v, hit):          # a jump in on the key word, not more than one in six seconds
        ok = hit is not None and u + .65 < hit < v - .45 and hit - last[0] > 6; last[0] = hit if ok else last[0]; return ok
    for i, x in enumerate(L):
        a, b = start[i], stop[i]; mine = [w for w in W if w[3] == i]; k = x['show']; part = x['part']; it = [y for y in x.get('items', []) if y.strip()]; at = STAND.get(part, STAND[0]) if isinstance(part, int) else STAND[0]; feel = x.get('feel', 'normal'); title = x.get('title', '').strip(); title = title if k == 'type' else ' '.join(w[:1].upper() + w[1:] if w.isalpha() and w == w.lower() else w for w in title.split(' ')); T_ = [w for w in words(title) if len(w) > 2 and w not in ('the', 'and', 'your', 'for')]; keyed = [w[1] for w in mine if set(words(w[0])) & set(T_)]; hit = keyed[-1] if keyed else None; first = next((t for t in keyed if t > a + .1), None)
        def when(j, m, a=a, b=b, mine=mine, it=it):          # on the word that names it, else spread over the first two thirds
            q = [w for w in words(it[j]) if len(w) > 2]; hit = next((w[1] for w in mine if (words(w[0]) or [''])[0] in q), None); even = a + .1 + (b - a) * .6 * j / max(1, m); return 0. if not i and not j else round(min(max(a + .05, hit - .1) if hit is not None else even, b - .4, *([a + .25] if not j else [])), 3)
        parts = [(a if i else 0., (f'line {i + 1}-{early[i] - .08:.2f}' if early[i] > .085 else f'line {i + 1}') if i else 0)] + (cuts(a, b, mine, W) if k not in ('laptop', 'type') or b - a > 4 else []); face = soon(a, b, mine, W, parts[1:]) if not i and k in NOSE else None; parts = parts[:1] + face if face else parts; parts = [(p[0], parts[j + 1][0] if j + 1 < len(parts) else b, p[1]) for j, p in enumerate(parts)]
        if k in ACTED:
            end = next((start[j] for j in acted if j > i and L[j]['part'] == part), None); hits = play(S, i, x, 0. if not i else a + .02, b, end, when, at, parts[1 + bool(face)][0] if len(parts) > 1 else None, parts[1][1] if face and len(parts) > 1 else None); [S.act(q['id'], parts[1][0] - .1, 'shock', to=[at[0], 0, at[1] - 30]) for q in S.people if face and k in ('compare', 'gate', 'pile', 'crowd') and hits[0] > parts[1][0] + .5 and q['id'].startswith(f'd{i}n')]; kinds = ['wide', 'nose', *(('wide', 'near') if k == 'break' else ('near', 'wide'))] if face else ['wide', 'near', 'wide'] if k in ('compare', 'gate', 'swap', 'build', 'chest') and not x.get('clear') else ['wide'] * 3
        elif k in ('laptop', 'type'): e = parts[0][1]; gone.append((round(a, 3), round(e, 3))); hits = screen(S, i, x, round(a, 3), round(e, 3)); kinds = ['laptop', 'close', 'mid']
        elif part == 'end':
            kinds = ['out'] * 3; hits = [a + .1]; parts = [(a, b, parts[0][2])]
            for j, (u, w) in enumerate(((5.6, -1), (6.8, 1.8), (-6.4, 1.6), (4.6, 4.2), (-4.8, 4.4), (1.8, 6), (-1.9, 6.2), (7.6, 4.6), (-8, 4.2))): S.noob(f'fan{j}', (u, 0, w), 0, a + .12 + .05 * j, 'cheer')
        else: kinds = turn((['mid', 'close', 'mid'], ['duo', 'close', 'mid'], ['close', 'mid', 'close']), 'order'); hits = [a + .1]
        if k in ACTED: said_at[i] = hits[0]
        for j, (u, v, word) in enumerate(parts):
            seq_.append(i); q = kinds[j]; desk = q in ('mid', 'close', 'duo', 'out')
            if desk:
                m = (v - u) / 2 if v - u > 1.7 else 0; [S.act('me', t, meant(mine, t, t + (m or v - u), user) or turn(talk[feel], 't' + feel), to=[0, 0, -30]) for t in ([u, u + m] if m else [u])]; S.act('kid', u, 'cheer' if q == 'out' else KID[feel], to=[-1.5, 0, -30])
            else: S.act('me', u, 'type' if k == 'type' else 'talk', to=[0, 0, -30])
            count[q] = count.get(q, -1) + 1; name_ = f's{i + 1:02}{"abcd"[j]}'; f0 = max(0, round(u - .1, 3)); cams.append(dict(name=name_, **{'from': f0, 'to': round(min(length, v + .22), 3)}, **({'who': 'me'} if desk and q != 'out' else {}), **camera(q, NOSE[k][2] if q == 'nose' else 0 if x.get('clear') else count[q], u, v, (at[0], at[1] + NOSE[k][1]) if q == 'nose' else at, NOSE[k][0] if q == 'nose' else -2.7 if k == 'compare' else 0, hit if desk and punched(i, j, u, v, hit) else None)))
            shots.append(dict(at=word, clip=f'{name}/{name_}', **{'from': round(u - f0, 3)}, **({'open': True} if not shots else {}), **({'shake': [round(hits[0] - u, 2)]} if k in ('break', 'pile') and u <= hits[0] < v - .1 else {})))
            if k in ACTED and isinstance(part, int) and part and (part not in best or q == 'near'): best[part] = (name_, round(max(.2, (v - f0) - .35), 2))
        if part == 'recap': continue
        free = parts[1 + bool(face)][0] if k in ('compare', 'gate', 'swap') and len(parts) > 1 else 0 if k in ('levels', 'robots', 'links') else b          # signs on the stand and the big title never share a place
        if k not in ('laptop', 'type') and title and free - a > .9 and not (k in ('gate', 'swap') and '\n' in broken(tint(title))): S.gfx.append(dict(kind='big', at=round((max(a + .05, first - .07) if first and first < free - .9 else a + .12) if i else 0., 3), until=round(free - .02, 3), text=broken(tint(title)), y=.205, color='r' if k in ('break', 'pile') else c['key'], quiet=bool(i == 0)))
    table(S, gone); S.gfx += felt(L, start, stop, stuck(L, W, start, stop), look); S.gfx = game(L, start, stop, S.gfx, said_at, look, shots, seq_)
    for p in range(1, len(N) + 1):          # the row at the top: which point are we at
        X = [i for i in range(n) if L[i]['part'] == p]
        if X: S.gfx.append(dict(kind='chapters', at=round(start[X[0]], 3), until=round(stop[X[-1]], 3), items=N, now=p, color=c['key'], y=.082))
    R = next((i for i in range(n) if L[i]['part'] == 'recap'), None)
    if R is not None:
        mine = [w for w in W if w[3] == R]; last = start[R]
        for p, nm in enumerate(N, 1):
            hit = next((w[1] for w in mine if words(w[0]) and words(w[0])[0] == words(nm)[0] and w[1] > last), None); t = hit - .12 if hit else start[R] + (stop[R] - start[R]) * (p - .5) / (len(N) + .5); last = t + .1
            if p in best: S.gfx.append(dict(kind='recap', at=round(max(start[R] + .05, t), 3), until=round(stop[R], 3), file=f'{scenes}/{name}/{best[p][0]}.mp4', **{'from': best[p][1]}, n=p, of=len(N), text=nm, color=c['key'], row=.2, hold=.4))
    plan = dict(name=name, map='baseplate', at='open', length=length, mood='vivid', floor=c['floor'], sun='front', fps=30, people=S.people, actions=sorted(S.acts, key=lambda q: q['t']), props=S.props, visuals=S.vis, cameras=cams)
    return plan, shots, S.gfx, sorted(S.snd, key=lambda q: q['at'])


CAPTIONS = dict(caps=False, size=50, y=.8, pop=True)
def cutfile(form):
    """The cut file before the voice: lines and facts."""
    L = form['lines']; fact = lambda x: bool(x.get('page', '').strip() and x.get('source', '').strip())
    return dict(game='roblox', fps=30, scenes='scenes', voice='voice', facts={f'f{i}': dict(claim=x['say'], source=x['source'] + ' : ' + x['page'][:200], proof='docs') for i, x in enumerate(L) if fact(x)},
                lines=[dict(say=x['say'], **(dict(read=x['read']) if x.get('read', x['say']) != x['say'] else {}), feel=x.get('feel', 'normal'), **(dict(fact=f'f{i}') if fact(x) else dict(opinion=True))) for i, x in enumerate(L)], shots=[], captions=dict(CAPTIONS, keys={}), music=dict(on=False), sound_design=True, graphics=[], sounds=[])


def main(a):
    if any(x in ('-h', '--help') for x in a): print(__doc__); return 0
    if not a or a[0] == 'kinds': [print(f'{k:9}{v}') for k, v in KINDS.items()]; return 0
    form = json.load(open(a[1], encoding='utf-8')); B = check(form); [print('FAIL |', b) for b in B]
    if B or a[0] == 'check': print(f'{len(form["lines"])} lines, {len(points(form))} points, {sum(len(x["say"].split()) for x in form["lines"])} words,', 'fine' if not B else f'{len(B)} faults'); return bool(B)
    put = lambda f, o: open(f, 'w', encoding='utf-8', newline='\n').write(json.dumps(o, ensure_ascii=False, indent=1))
    if a[0] == 'cut': put(a[2], cutfile(form)); print('wrote', a[2]); return 0
    W = json.load(open(os.path.join(a[2], 'words.json'), encoding='utf-8')); f = os.path.join(a[2], 'cut.json'); C = json.load(open(f, encoding='utf-8')); P, C['shots'], C['graphics'], C['sounds'] = build('main', form, [tuple(x) for x in W['words']], [tuple(x) for x in W['lines']], form.get('user'), form.get('look', 0)); put(os.path.join(a[2], 'scene.json'), P); put(f, C); print(f'{len(P["cameras"])} cameras, {P["length"]} s, {len(P["props"])} props, {len(P["people"])} people, {len(C["graphics"])} graphics, {len(C["sounds"])} sounds'); return 0


if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
