"""Make a Minecraft explainer Short: one script file in, a filmed, captioned and scored video out.

Commands:
  check SHORT.json                       words, facts, pace, pictures and blocked camera views
  plan SHORT.json FILM.json              times every line to the voice and writes the film plan for block_film.py
  captions SHORT.json PICTURE.mp4 OUT.mp4   captions in the letters of the game, the word that matters lights up, plus fact cards
  still SHORT.json LINE OUT.png --picture PICTURE.mp4   one captioned frame from the middle of a line
SHORT.json: title, version (of the game), voice, facts, lines, and sets / sky / clouds as in block_film.py. Every field: references/short-format.md.
"voice" is a folder with one WAV per line (01.wav, 02.wav ...) or one WAV of the whole script. Left out: times are estimated.
Exit code 0: fine. 1: a FAIL. 2: a file cannot be read or a program is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, functools, importlib, json, math, os, re, shutil, subprocess, sys, wave
import numpy as np
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'; SIZE = {'close': 2.3, 'medium': 4.2, 'wide': 8.5, 'huge': 17}; MOVES = ('push', 'pull', 'orbit', 'hold'); GAP = .07; PACE = 3.7
H = os.path.dirname(os.path.abspath(__file__))


def film_tool():
    """block_film.py and mc_data.py of the skill block-world-song-film: they read the owner's own game and draw it."""
    for d in (os.path.join(H, '..', '..', 'block-world-song-film', 'tools'), os.path.expanduser('~/.claude/skills/block-world-song-film/tools')):
        if os.path.exists(os.path.join(d, 'block_film.py')):
            if d not in sys.path: sys.path.insert(0, d)
            return importlib.import_module('block_film'), importlib.import_module('mc_data')
    raise OSError('the skill block-world-song-film is not installed. It films the scenes')


def words(s): return re.findall(r"[\w'’.-]*\w[\w'’%]*", s)
def weight(w): return 1.2 + len(w) * .42 + (2.2 if re.search(r'\d', w) else 0)
def load(p): P = json.load(open(p, encoding='utf-8')); P['_dir'] = os.path.dirname(os.path.abspath(p)); return P


# ---------- time
def wav(p):
    with wave.open(p) as w:
        if w.getsampwidth() != 2: raise ValueError(p + ': needs a 16 bit WAV')
        return np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, w.getnchannels()).mean(1) / 32768, w.getframerate()


def pauses(x, sr):
    """Quiet stretches as (start, end) in seconds."""
    k = int(sr * .01); e = np.sqrt((x[:len(x) // k * k].reshape(-1, k) ** 2).mean(1)); q = e < max(np.percentile(e, 90) * .06, 1e-4); o = []; a = None
    for i, v in enumerate(list(q) + [False]):
        if v and a is None: a = i
        if not v and a is not None:
            if i - a >= 6: o.append((a * .01, i * .01))
            a = None
    return o


def timing(P):
    """[(start, end)] of every line, and the length of the voice. One WAV: the cuts go to the pauses that fit the word counts best."""
    L = P['lines']; v = P.get('voice'); v = v and os.path.join(P.get('_dir', '.'), v)
    if v and os.path.isdir(v):
        t = 0; o = []
        for i in range(len(L)): x, sr = wav(os.path.join(v, f'{i + 1:02}.wav')); d = len(x) / sr; o.append((t, t + d)); t += d + GAP
        return o, t - GAP
    if v:
        x, sr = wav(v); T = len(x) / sr; W = np.cumsum([sum(map(weight, words(l['say']))) for l in L]); Q = [p for p in pauses(x, sr) if p[0] > .15 and p[1] < T - .1]; n = len(L) - 1
        if len(Q) < n: raise ValueError(f'the voice has {len(Q)} pauses, {n} are needed. Leave a short pause after each line or give one WAV per line')
        want = W[:-1] / W[-1] * T; cost = np.full((n + 1, len(Q) + 1), 1e9); cost[0] = 0; back = {}
        for i in range(1, n + 1):
            for j in range(i, len(Q) + 1):
                a, b = Q[j - 1]; c = cost[i - 1, j - 1] + abs((a + b) / 2 - want[i - 1]) - 2.5 * min(b - a, .5); cost[i, j] = min(cost[i, j - 1], c); back[i, j] = c <= cost[i, j - 1]
        i, j, C = n, len(Q), []
        while i:
            if back[i, j]: C.append(Q[j - 1]); i -= 1
            j -= 1
        C = C[::-1]; return list(zip([0] + [b for _, b in C], [a for a, _ in C] + [T])), T
    t = 0; o = []
    for l in L: d = max(.8, len(words(l['say'])) / PACE + .12 * len(re.findall(r'[,.!?]', l['say']))); o.append((t, t + d)); t += d + GAP
    return o, t - GAP


def spans(P):
    """Line spans without holes: a picture stays until the next line starts. The film ends a moment after the voice."""
    S, T = timing(P); end = round(T + P.get('tail', .5), 2); a = [0] + [max(0, s[0] - .03) for s in S[1:]] + [end]; return S, [(round(x, 3), round(y, 3)) for x, y in zip(a, a[1:])], end


# ---------- picture
def acts(P, spans_):
    """Player keys: a line's "act" says where a player is and what it does from that line on."""
    o = []
    for p in P.get('players', []):
        K = [dict(t=0, at=p.get('at', [0, 0, 0]), yaw=p.get('yaw', 0), pose=p.get('pose', 'idle'))]
        for l, (a, b) in zip(P['lines'], spans_):
            q = l.get('act', {}).get(p['name'])
            if not q: continue
            n = {**{k: K[-1][k] for k in ('at', 'yaw', 'pose')}, 't': a, **{k: v for k, v in q.items() if k in ('at', 'yaw', 'pose')}}; K = K[:-1] if a <= K[-1]['t'] else K
            if K and n['at'] != K[-1]['at']: K.append({**K[-1], 't': round(a - .001, 3)})
            K.append(n)
            if q.get('to'): K.append(dict(t=round(min(b, a + q.get('take', b - a)) - .02, 3), at=q['to'], yaw=q.get('then_yaw', n['yaw']), pose=q.get('then', 'idle')))
        if K[-1]['t'] < spans_[-1][1]: K.append({**K[-1], 't': spans_[-1][1]})
        o.append({**{k: v for k, v in p.items() if k not in ('at', 'yaw', 'pose')}, 'keys': K})
    return o


def aim(P, film, l, t):
    s = l.get('shot', {}); w = s.get('who')
    if w:
        bf, _ = film_tool(); p = next((q for q in film if q['name'] == w), None)
        if not p: raise ValueError(f"shot looks at {w}, but there is no such player")
        at = bf.player_at(p, t)[0]; k = p.get('scale', 1); return np.array(at, float) + [0, {'close': 1.55, 'medium': 1.15}.get(s.get('size', 'medium'), .95) * k, 0]
    return np.array(s.get('at', [0, 1, 0]), float)


def eye(look, s, k=1., turn=0.): d = SIZE[s.get('size', 'medium')] / .923 * k; a, b = math.radians(s.get('side', 25) + turn), math.radians(s.get('height', 12)); return look + d * np.array([math.sin(a) * math.cos(b), math.sin(b), math.cos(a) * math.cos(b)])


def cuts(P, sp):
    """(line, start, end, extra turn, distance) of every camera view. A line over 2.6 s gets a second view, so the picture never rests."""
    o = []
    for l, (a, b) in zip(P['lines'], sp):
        two = l.get('shot', {}).get('cut', b - a > 2.6); m = round(a + (b - a) * .52, 3); o += [(l, a, m, 0, 1), (l, m, b, l.get('shot', {}).get('turn', -38), .72)] if two else [(l, a, b, 0, 1)]
    return o


def camera(P, film, sp):
    K = []; f = P.get('fps', 30)
    for l, a, b, turn, k in cuts(P, sp):
        s = l.get('shot', {}); m = s.get('move', 'push'); A, B = aim(P, film, l, a), aim(P, film, l, b - .05); k0, k1 = {'push': (1.08, .92), 'pull': (.92, 1.1)}.get(m, (1, 1)); t0, t1 = {'orbit': (-11, 11), 'hold': (-1.5, 1.5)}.get(m, (-3, 3)); r = lambda v: [round(float(x), 3) for x in v]
        K += [dict(t=a, pos=r(eye(A, s, k * k0, turn + t0)), look=r(A), move='still'), dict(t=round(b - 1 / f, 3), pos=r(eye(B, s, k * k1, turn + t1)), look=r(B), move='orbit')]
    K[0].pop('move'); K.append({**K[-1], 't': sp[-1][1], 'move': 'flow'}); return K


def film(P):
    S, sp, end = spans(P); pl = acts(P, sp); D = []
    for l, (a, b) in zip(P['lines'], sp):
        for d in l.get('drops', []):
            n = d.get('count', 1)
            for i in range(n): g = i * 2 * math.pi / n; r = d.get('spread', .45) * (n > 1); D.append(dict(texture=d['texture'], at=[round(d['at'][0] + r * math.cos(g), 2), d['at'][1], round(d['at'][2] + r * math.sin(g), 2)], size=d.get('size', .55), spin=90, float=.08, start=round(a + d.get('after', .25) + i * .09, 3), end=round(b, 3)))
    return {**{k: P[k] for k in ('fps', 'samples', 'sets', 'sky', 'clouds', 'fog', 'sun', 'packs', 'jar', 'exposure') if k in P}, 'fps': P.get('fps', 30), 'seconds': end, 'loop': False, 'players': pl, 'words': [], 'sprites': D, 'camera': camera(P, pl, sp), 'sky': P.get('sky', [{'t': 0, 'look': 'day'}])}


# ---------- check
def check(P):
    o = []; add = lambda lv, w, t: o.append((lv, w, t)); L = P.get('lines', [])
    if not L: return [('FAIL', 'lines', 'the script is empty')]
    if not P.get('version'): add('FAIL', 'version', 'say which game version the facts are for')
    facts = P.get('facts', {})
    for k, f in facts.items():
        if not f.get('claim') or not f.get('source'): add('FAIL', 'fact ' + k, 'needs claim and source')
        if f.get('proof') not in ('game', 'game files'): add('WARN', 'fact ' + k, 'not proved in the game or its files yet: the script may be wrong')
    used = set(); NUM = r'\d|\b(half|double|twice|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|fifty|hundred|thousand|every|never|always|only|exactly|average)\b'
    for i, l in enumerate(L):
        n = f'line {i + 1}'; s = l.get('say', ''); W = words(s)
        if not W: add('FAIL', n, 'has no words'); continue
        used.add(l.get('fact')); q = l.get('fact')
        if q and q not in facts: add('FAIL', n, f'fact {q} is not in the list')
        if re.search(NUM, s.lower()) and not q and not l.get('opinion'): add('FAIL', n, 'makes a claim with a number or an absolute word. Give it a fact, or mark it "opinion": true')
        if len(W) > 14: add('WARN', n, f'{len(W)} words: split it, the ear loses the start after about 14')
        if l.get('key') and l['key'].lower() not in s.lower(): add('FAIL', n, f"the key word {l['key']} is not said")
        if re.search(r'[;:()\[\]]', s): add('WARN', n, 'has a sign that nobody can hear. Say it as its own sentence')
        if not s.isascii(): add('WARN', n, 'has letters outside the game font: the caption uses a system font for this line')
        if l.get('shot', {}).get('size', 'medium') not in SIZE: add('FAIL', n, 'shot size must be one of ' + ', '.join(SIZE))
        if l.get('shot', {}).get('move', 'push') not in MOVES: add('FAIL', n, 'move must be one of ' + ', '.join(MOVES))
        if not l.get('shot'): add('FAIL', n, 'has no picture. Say what the viewer sees')
        if i and L[i - 1].get('shot') == l.get('shot') and l.get('shot'): add('WARN', n, 'shows the same view as the line before')
        if i and words(L[i - 1].get('say', ''))[:1] == W[:1]: add('WARN', n, f'starts with "{W[0]}" like the line before')
    if len(words(L[0].get('say', ''))) > 10: add('WARN', 'hook', 'is over 10 words. The first two seconds decide')
    for k in facts:
        if k not in used: add('WARN', 'fact ' + k, 'is not used by any line')
    if any(x[0] == 'FAIL' for x in o): return o
    S, sp, end = spans(P)
    if not 12 <= end <= 90: add('WARN', 'length', f'{end:.0f} s. Aim for 20 to 60')
    for i, (l, (a, b)) in enumerate(zip(L, S)):
        v = len(words(l['say'])) / max(b - a, .1)
        if v > 5: add('WARN', f'line {i + 1}', f'{v:.1f} words a second is too fast to follow')
    F = film(P); bf, D = film_tool(); F['_dir'] = P.get('_dir', '.'); o += [('WARN' if x[0] == 'WARN' else 'FAIL', 'film ' + x[1], x[2]) for x in bf.check(F) if not re.search('no new camera key|only sky|one sky', x[2])]; full = set()
    for s in P.get('sets', []):
        if 'blocks' not in s or s.get('scale', 1) != 1 or s.get('yaw'): continue
        A = np.array(s.get('at', [0, 0, 0])); full |= {tuple(np.add(p, A).astype(int)) for p, k in bf.cells_of(s, None, D, P.get('_dir', '.')).items() if not re.search(r'glass|torch|lantern|rail|carpet|petals|grass$|flower|air|fence|chain|slab|poppy|allium|short_|vine|button|pot', D.name(k))}
    for i, (l, a, b, turn, k) in enumerate(cuts(P, sp)):
        for t in (a, b - .06):
            c, q, _ = bf.view(F['camera'], t + .001); d = np.array(q) - c; n = np.linalg.norm(d); hit = [tuple(np.floor(c + d * x / n).astype(int)) in full for x in np.arange(0, max(n - .75, .1), .1)]
            if any(hit): add('FAIL', f'line {L.index(l) + 1}', f'a block is between the camera and the subject at {t:.1f} s. Change side, height or size'); break
    return o


# ---------- captions
@functools.lru_cache(64)
def lettering(txt, px, jar=None):
    """White mask of a text in the game's own font (read from the owner's game), or in a system font for other letters."""
    _, D = film_tool()
    if txt.isascii():
        G = game(jar); g, w = G.glyphs(txt); m = np.zeros((9, w + 1), np.uint8); [m.__setitem__((7 - y, x), 255) for q in g for x, y in q if 0 <= 7 - y < 9]; return m.repeat(px, 0).repeat(px, 1)
    from PIL import Image, ImageDraw, ImageFont
    p = next((f for f in ('C:/Windows/Fonts/ariblk.ttf', '/System/Library/Fonts/Supplemental/Arial Black.ttf', '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf') if os.path.exists(f)), None); f = ImageFont.truetype(p, px * 8) if p else ImageFont.load_default(px * 8); im = Image.new('L', (int(f.getlength(txt)) + 4, px * 9)); ImageDraw.Draw(im).text((0, -px * 1.5), txt, 255, f); return np.array(im)


@functools.lru_cache(2)
def game(jar): return film_tool()[1].Game(jar)


def groups(P):
    """(start, end, [words], key word) for every caption: up to three words (a key phrase stays whole), timed by the length of the words inside the spoken line."""
    S, _ = timing(P); o = []
    for l, (a, b) in zip(P['lines'], S):
        W = l['say'].split(); w = np.array([weight(x) for x in W]); T = a + np.r_[0, np.cumsum(w)] / w.sum() * (b - a); i = 0; key = set(words(l.get('key', '').lower()))
        while i < len(W):
            n = 1
            while n < 3 and i + n < len(W) and sum(map(len, W[i:i + n + 1])) + n <= 15 and not re.search(r'[,.!?]$', W[i + n - 1]): n += 1
            hot = lambda j: j < len(W) and bool(set(words(W[j].lower())) & key)
            while n > 1 and hot(i + n - 1) and hot(i + n): n -= 1  # keep a name such as Silk Touch in one caption
            while hot(i + n - 1) and hot(i + n): n += 1
            o.append((T[i], T[i + n], W[i:i + n], key)); i += n
    return [(a, min(b + .04, o[i + 1][0]) if i + 1 < len(o) else b + .3, w, k) for i, (a, b, w, k) in enumerate(o)]


def stamp(im, m, x, y, col, px):
    """A letter mask with the game's hard shadow and a dark edge, drawn at x, y (left, top)."""
    import cv2
    h, w = m.shape; q = px * 2; M = np.zeros((h + 2 * q, w + 2 * q), np.uint8); M[q:q + h, q:q + w] = m; edge = np.maximum(cv2.dilate(M, np.ones((px + 1, px + 1), np.uint8)), np.roll(M, (px, px), (0, 1)))
    for A, c, k in ((edge, (12, 12, 16), .86), (M, col, 1)):
        x0, y0 = int(x - q), int(y - q); a, b = max(0, -y0), max(0, -x0); r = im[y0 + a:y0 + A.shape[0], x0 + b:x0 + A.shape[1]]; A = A[a:a + r.shape[0], b:b + r.shape[1], None] / 255. * k; r[:] = r * (1 - A) + np.array(c, float) * A


def paint(P, im, t, G_, C_):
    """Captions and the fact card of moment t, on an RGB picture."""
    H_, W_ = im.shape[:2]; u = W_ / 1080; hx = lambda c: tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)); hot = hx(P.get('accent', '#ffd83d')); jar = P.get('jar')
    for a, b, W, key in G_:
        if a <= t < b:
            W = [re.sub(r'[,.]+$', '', w) for w in W]; px = max(2, round(11 * u)); total = lambda q: sum(lettering(w, q, jar).shape[1] for w in W) + (len(W) - 1) * 4 * q
            while total(px) > W_ * .86 and px > 2: px -= 1
            pop = 1 + .10 * max(0, 1 - (t - a) / .09); px2 = max(2, round(px * pop)); x = (W_ - total(px2)) / 2; y = H_ * P.get('caption_y', .66) - 4.5 * px2
            for w in W: m = lettering(w, px2, jar); stamp(im, m, x, y, hot if set(words(w.lower())) & key else (255, 255, 255), px2); x += m.shape[1] + 4 * px2
            break
    for a, b, c in C_:
        if a <= t < b:
            import cv2
            k = min(1, (t - a) / .16); k = 1 + .25 * math.sin(k * math.pi) if k < 1 else 1; q = max(2, round(7 * u * k)); m = lettering(c['text'], q, jar); ic = None
            if c.get('icon'): ic = np.asarray(game(jar).image(c['icon'])); ic = ic[:ic.shape[1]]; r = max(1, round(17 * q / ic.shape[1])); ic = ic.repeat(r, 0).repeat(r, 1)
            iw = ic.shape[1] + 4 * q if ic is not None else 0; w = iw + m.shape[1] + 8 * q; h = max(m.shape[0], ic.shape[0] if ic is not None else 0) + 6 * q; x0, y0 = int((W_ - w) / 2), int(H_ * .17 - h / 2); r = im[max(0, y0):y0 + h, max(0, x0):x0 + w]; r[:] = r * .14 + np.array([16, 0, 16]) * .86
            for e, col in ((0, (18, 4, 20)), (q // 2 + 1, (74, 24, 160))): cv2.rectangle(im, (x0 + e, y0 + e), (x0 + w - e, y0 + h - e), col, max(1, q // 2 + 1))
            if ic is not None: yy = y0 + (h - ic.shape[0]) // 2; xx = x0 + 4 * q; r = im[yy:yy + ic.shape[0], xx:xx + ic.shape[1]]; A = ic[:r.shape[0], :r.shape[1], 3:] / 255.; r[:] = r * (1 - A) + ic[:r.shape[0], :r.shape[1], :3] * A
            stamp(im, m, x0 + 4 * q + iw, y0 + (h - m.shape[0]) / 2 + q, hot, q)
    return im


def cards(P): _, sp, _ = spans(P); return [(a + l['card'].get('after', .2), b, l['card']) for l, (a, b) in zip(P['lines'], sp) if l.get('card')]


def size_of(ff, f):
    r = subprocess.run([ff, '-i', f], capture_output=True, text=True, errors='replace').stderr; m = re.search(r'Video:.*? (\d{2,5})x(\d{2,5}).*?([\d.]+) fps', r, re.S)
    if not m: raise OSError('cannot read ' + f)
    return int(m[1]), int(m[2]), float(m[3])


def captions(P, src, out, ff):
    if os.path.abspath(src) == os.path.abspath(out): raise OSError('the output must be a new file')
    w, h, f = size_of(ff, src); G_, C_ = groups(P), cards(P); a = subprocess.Popen([ff, '-v', 'error', '-i', src, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE); b = subprocess.Popen([ff, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{w}x{h}', '-r', str(f), '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', out], stdin=subprocess.PIPE); n = 0
    while True:
        q = a.stdout.read(w * h * 3)
        if len(q) < w * h * 3: break
        b.stdin.write(paint(P, np.frombuffer(q, np.uint8).reshape(h, w, 3).copy(), n / f, G_, C_).tobytes()); n += 1
    b.stdin.close()
    if b.wait() or not n: raise OSError('ffmpeg could not write ' + out)
    return n


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True)
    for c, more in (('check', ()), ('plan', ('out',)), ('captions', ('picture', 'out')), ('still', ('line', 'out'))):
        q = s.add_parser(c); q.add_argument('short'); [q.add_argument(m) for m in more]; q.add_argument('--ffmpeg', default=FF)
        if c == 'still': q.add_argument('--picture', required=True)
    a = p.parse_args(argv)
    try:
        P = load(a.short); r = check(P); bad = sum(x[0] == 'FAIL' for x in r)
        if a.c == 'check' or bad:
            [print(*x, sep=' | ') for x in r]; print(f'{bad} FAIL, {len(r) - bad} WARN')
            if not bad: [print(f'{x:6.2f} {y:6.2f}  {l["say"]}') for l, (x, y) in zip(P['lines'], timing(P)[0])]
            return int(bad > 0)
        if a.c == 'plan': F = film(P); json.dump(F, open(a.out, 'w', encoding='utf-8'), indent=1); print(f"wrote {a.out}: {F['seconds']} s, {len(cuts(P, spans(P)[1]))} views"); return 0
        if a.c == 'captions': print('wrote', a.out, captions(P, a.picture, a.out, a.ffmpeg), 'frames'); return 0
        from PIL import Image
        x, y = timing(P)[0][int(a.line) - 1]; t = (x + y) / 2; w, h, _ = size_of(a.ffmpeg, a.picture); q = subprocess.run([a.ffmpeg, '-v', 'error', '-ss', str(t), '-i', a.picture, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], capture_output=True).stdout; Image.fromarray(paint(P, np.frombuffer(q, np.uint8).reshape(h, w, 3).copy(), t, groups(P), cards(P))).save(a.out); print('wrote', a.out); return 0
    except (OSError, ValueError, KeyError, IndexError) as e: print('ERROR', e); return 2


if __name__ == '__main__': sys.exit(main())
