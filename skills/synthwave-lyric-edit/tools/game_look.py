"""Research a game from clips and turn it into the look of a film: colours, pace, screen layout, best moments, frames and a first plan.

Commands: find "GAME" [--n 10]                         free clips on Wikimedia Commons with licence, length and size
          peek LINK sheet.png [--n 12]                 small pictures across a long clip, to choose seconds. Reads small stills, not the video
          pull LINK DIR --at 120,300 [--len 4]         fetch only these seconds in 1080p. Refuses clips without a free licence
          add FILE DIR --rights own|permission|policy --owner NAME [--proof LINK] [--at 5,20] [--len 4]    use a file you already have
          study DIR                                    writes game.json and moments.png: palette, light, cuts, movement, fixed screen parts, best moments
          plan DIR out.json --title "TWO WORDS" --lines "one|two|three|four" [--bpm 120] [--hud race]     frames and a plan for synth_lyric.py
DIR is a work folder outside your notes. It keeps clips.json with source, author, licence and date of every clip.
Exit code 0: done. 1: refused or nothing found. 2: input or network could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, datetime, json, math, os, re, shutil, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
import cv2
import numpy as np

AGENT = 'game-look/1.0 (offline video tool)'; API = 'https://commons.wikimedia.org/w/api.php?'; FF = shutil.which('ffmpeg') or 'ffmpeg'; HUDS = ('race', 'action', 'quest', 'none')


def licence(name):
    """film: may be shown in a film with credit. alike: the film must then carry the same licence. no: only look at it."""
    n = (name or '').lower().replace('-', ' ')
    if 'nc' in n.split() or 'nd' in n.split() or 'fair use' in n: return 'no'
    if re.search(r'\bcc0\b|public domain|^pd\b', n): return 'film'
    if re.search(r'\bcc by sa\b|gfdl|gpl', n): return 'alike'
    return 'film' if re.search(r'\bcc by\b|\bmit\b|\bapache\b|\bbsd\b', n) else 'no'


def ask(**q):
    u = API + urllib.parse.urlencode(dict(action='query', format='json', prop='videoinfo', viprop='url|size|derivatives|extmetadata', **q))
    for i in range(4):                                                    # a busy archive says 429: wait, then ask again. Never several questions at once
        try:
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': AGENT}), timeout=30) as r: J = json.load(r)
            if J.get('error'): raise OSError(J['error'].get('info', 'the archive refused the question'))
            return list(J.get('query', {}).get('pages', {}).values())
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == 3: raise
            time.sleep(min(60, int(e.headers.get('Retry-After') or 0) or 10 * (i + 1)))


def fact(p):
    i = p['videoinfo'][0]; m = i.get('extmetadata', {}); g = lambda k: re.sub(r'<[^>]+>|\s+', ' ', m.get(k, {}).get('value', '')).strip(); D = {}
    for x in i.get('derivatives', []):
        if x.get('type', '').startswith('video/') and x.get('height'): D[int(x['height'])] = x['src']
    D.setdefault(int(i.get('height') or 0), i['url']); return dict(title=p['title'][5:], page=i['descriptionurl'], author=g('Artist')[:80], licence=g('LicenseShortName'), licence_link=g('LicenseUrl'), seconds=round(i.get('duration') or 0), height=i.get('height'), thumb=i.get('thumburl'), files=D)


def one(link, **q):
    t = urllib.parse.unquote(link.split('/wiki/')[-1]).replace('_', ' '); t = t if t.startswith('File:') else 'File:' + t; P = [p for p in ask(titles=t, **q) if p.get('videoinfo')]
    if not P: raise ValueError('not a video page on Wikimedia Commons: ' + link[:90] + '. For a file on this computer use add')
    return fact(P[0])


def ff(*a, **k):
    r = subprocess.run([FF, '-v', 'error', '-y', *a], capture_output=True, timeout=k.get('timeout', 170))
    if r.returncode: raise OSError(r.stderr.decode(errors='replace')[-300:])
    return r.stdout


def book(d): f = os.path.join(d, 'clips.json'); return json.load(open(f, encoding='utf-8')) if os.path.exists(f) else []
def save(d, B): open(os.path.join(d, 'clips.json'), 'w', encoding='utf-8').write(json.dumps(B, indent=1, ensure_ascii=False))


def piece(url, a, b=None):
    """One part of a file on the web. A busy archive says 429: wait as long as it asks, then try again."""
    for i in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': AGENT, 'Range': f'bytes={a}-{"" if b is None else b - 1}'}), timeout=60) as r: return r.read()
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == 4: raise
            time.sleep(min(30, max(3 * 2 ** i, int(e.headers.get('retry-after') or 0))))


def ebml(b, p, end):
    """The parts of a WebM file: (id, start of the content, its size)."""
    while p < end - 2:
        n = 9 - b[p].bit_length(); k = int.from_bytes(b[p:p + n], 'big'); p += n; m = 9 - b[p].bit_length(); z = int.from_bytes(b[p:p + m], 'big') & ((1 << 7 * m) - 1); p += m; yield k, p, z; p += z


def webm(url):
    """Head of the file and its list of (second, byte), read with two requests."""
    h = piece(url, 0, 1 << 20); num = lambda b, p, z: int.from_bytes(b[p:p + z], 'big'); seg = next(p for k, p, _ in ebml(h, 0, len(h)) if k == 0x18538067); cues = first = None
    for k, p, z in ebml(h, seg, len(h)):
        if k == 0x114D9B74:
            for _, q, y in ebml(h, p, p + z):
                v = {i: num(h, o, w) for i, o, w in ebml(h, q, q + y)}
                if v.get(0x53AB) == 0x1C53BB6B: cues = seg + v[0x53AC]
        if k == 0x1F43B675: first = p; break
    if cues is None or first is None: raise ValueError('this file has no index. Download it yourself and use add')
    while h[first - 4:first] and h[first:first + 4] != b'\x1f\x43\xb6\x75': first -= 1
    c = piece(url, cues, cues + (4 << 20)); _, p, z = next(ebml(c, 0, len(c))); T = []
    for k, q, y in ebml(c, p, min(len(c), p + z)):
        if k == 0xBB: v = {i: (o, w) for i, o, w in ebml(c, q, q + y)}; x = {i: num(c, o, w) for i, o, w in ebml(c, v[0xB7][0], sum(v[0xB7]))}; T.append((num(c, *v[0xB3]) / 1000, seg + x[0xF1]))
    return h[:first], sorted(set(T))


def part(url, head, T, t, n, out):
    """Only the bytes from the last key picture before t to the end of the piece. Returns where in the new file second t lies."""
    i = max([j for j, q in enumerate(T) if q[0] <= t] or [0]); e = next((q[1] for q in T if q[0] > t + n + .5), None)
    with open(out, 'wb') as o: o.write(head + piece(url, T[i][1], e))
    return t - T[i][0]


def cut(src, d, at, n, f, limit=1080):
    """Copy a few seconds out of a file or link. Only these seconds are read."""
    os.makedirs(d, exist_ok=True); B = book(d); new = []; far = src.startswith('http'); tmp = os.path.join(d, 'part.webm'); H = webm(src) if far else None
    for t in at:
        name = f'clip{len(B) + 1:02}.mp4'; w = ['-i', tmp, '-ss', f'{part(src, *H, t, n, tmp):.3f}', '-t', str(n)] if far else ['-ss', str(t), '-t', str(n), '-i', src]; ff(*w, '-an', '-vf', f"scale=-2:'min({limit},ih)'", '-c:v', 'libx264', '-crf', '17', '-preset', 'fast', '-pix_fmt', 'yuv420p', os.path.join(d, name))
        if os.path.getsize(os.path.join(d, name)) < 3000: os.remove(os.path.join(d, name)); raise ValueError(f'nothing at {t} s: the clip is {f.get("seconds", "?")} s long')
        e = {**{k: v for k, v in f.items() if k not in ('files', 'thumb')}, 'file': name, 'from': t, 'len': n, 'date': datetime.date.today().isoformat()}; B.append(e); new.append(e); save(d, B)
    if far and os.path.exists(tmp): os.remove(tmp)
    return new


def pixels(f, w=160, h=90, fps=6): return np.frombuffer(ff('-i', f, '-vf', f'fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},format=rgb24', '-f', 'rawvideo', '-'), np.uint8).reshape(-1, h, w, 3)


def hexa(c): return '#' + ''.join(f'{int(np.clip(v, 0, 255)):02x}' for v in c)


def palette(X):
    """Five colours that carry the game, light to dark. Strong colours count more than large ones: a flame or a kerb says more about a game than grey road. Gaps are filled with the style's own neon."""
    p = X.reshape(-1, 3)[::29].astype(np.float32); L = cv2.cvtColor(p[None] / 255, cv2.COLOR_RGB2LAB)[0]; ch = np.hypot(L[:, 1], L[:, 2]); hue = np.degrees(np.arctan2(L[:, 2], L[:, 1])) % 360; h, _ = np.histogram(hue, 72, (0, 360), weights=np.clip(ch - 18, 0, 70) ** 1.5); h = np.convolve(np.r_[h[-3:], h, h[:3]], [.1, .2, .4, .2, .1], 'valid')[1:-1]; pick = []; far = lambda a, b: abs((a - b + 180) % 360 - 180)
    for i in np.argsort(-h):
        if len(pick) < 4 and h[i] > h.max() * .02 and all(far(i * 5 + 2.5, a) > 34 for a, _ in pick): m = (np.abs((hue - i * 5 - 2.5 + 180) % 360 - 180) < 9) & (ch > 18); q = np.quantile(ch[m], .85) if m.any() else 40; pick.append((i * 5 + 2.5, (float(np.median(L[m & (ch >= q * .9), 0])) if (m & (ch >= q * .9)).any() else 60., max(58., float(q)))))
    n = len(pick); [pick.append((a, (l, c))) for a, l, c in ((330., 62., 78.), (285., 40., 85.), (55., 72., 75.), (210., 70., 45.)) if len(pick) < 4 and all(far(a, b) > 30 for b, _ in pick)]; Q = np.float32([[np.clip(l, 50, 84), c * math.cos(math.radians(a)), c * math.sin(math.radians(a))] for a, (l, c) in pick]); Q = Q[np.argsort(-Q[:, 0])]; d = Q[-1].copy(); d[0] = 24; d[1:] *= .8
    C = [hexa(c * 255) for c in np.clip(cv2.cvtColor(np.vstack([Q, d])[None].astype(np.float32), cv2.COLOR_LAB2RGB)[0], 0, 1)]; return C, n


def fixed(X):
    """Screen parts that stay while the world moves: the game's own display. Boxes as shares of the picture."""
    G = X.mean(3); s = G.std(0); e = np.abs(np.diff(G.mean(0), axis=1, append=0)) + np.abs(np.diff(G.mean(0), axis=0, append=0)); H, W = s.shape
    if len(X) < 8 or np.median(s) < 6: return []
    m = cv2.dilate(((s < np.median(s) * .45) & (e > 14)).astype(np.uint8), np.ones((5, 9), np.uint8)); n, _, st, _ = cv2.connectedComponentsWithStats(m); B = [(x / W, y / H, w / W, h / H, a) for x, y, w, h, a in st[1:] if a > 60 and w < W * .6 and h < H * .6]; return [[round(float(v), 2) for v in b[:4]] for b in sorted(B, key=lambda b: -b[4])[:6]]


def study(d):
    B = book(d); A = []; M = []; T = []; J = {'clips': []}
    if not B: raise ValueError('no clips in ' + d + ': use pull or add first')
    for c in B:
        X = pixels(os.path.join(d, c['file'])); D = np.abs(np.diff(X.astype(np.int16), axis=0)).mean((1, 2, 3)); cuts = [i + 1 for i in range(len(D)) if D[i] > max(26, np.median(D) * 4)]; g = X.astype(np.float32); col = (g.max(3) - g.min(3)).mean((1, 2)); sharp = np.array([cv2.Laplacian(q, cv2.CV_32F).var() for q in g.mean(3)]); A.append(X[::2]); w = 8
        for i in range(0, max(1, len(X) - w), 3):
            if any(i < q < i + w for q in cuts): continue
            M.append(dict(file=c['file'], at=round(i / 6, 2), score=float(min(D[i:i + w].mean(), 30) / 30 + col[i:i + w].mean() / 90 + min(sharp[i:i + w].mean(), 900) / 900), i=len(T)));
            if i % 3 == 0: T.append(X[min(len(X) - 1, i + w // 2)])
        J['clips'].append(dict(file=c['file'], cuts=len(cuts), movement=round(float(D.mean()), 1), screen_parts=fixed(X)))
    P = np.concatenate(A); c, own = palette(P); V = P.astype(np.float32).max(3) / 255; best = []
    for m in sorted(M, key=lambda m: -m['score']):
        if all(m['file'] != b['file'] or abs(m['at'] - b['at']) > 1.4 for b in best) and len(best) < 12: best.append(m)
    J.update(colors=c, from_game=own, light=round(float(V.mean()), 2), saturation=round(float(((P.max(3).astype(float) - P.min(3)) / np.maximum(P.max(3), 1)).mean()), 2), moments=[{k: (round(v, 2) if k == 'score' else v) for k, v in m.items() if k != 'i'} for m in best])
    J['light_word'] = 'dark' if J['light'] < .35 else 'middle' if J['light'] < .6 else 'bright'; im = [cv2.resize(T[m['i']], (240, 135), interpolation=cv2.INTER_CUBIC).copy() for m in best]
    for q, m in zip(im, best): cv2.putText(q, f"{m['file'][:6]} {m['at']}", (6, 128), 0, .45, (255, 255, 255), 1, cv2.LINE_AA)
    while len(im) % 4: im.append(np.zeros((135, 240, 3), np.uint8))
    bar = np.concatenate([np.full((40, 192, 3), [int(h[i:i + 2], 16) for i in (1, 3, 5)], np.uint8) for h in c], 1); cv2.imencode('.png', np.vstack([bar] + [np.hstack(im[i:i + 4]) for i in range(0, len(im), 4)])[..., ::-1])[1].tofile(os.path.join(d, 'moments.png'))
    open(os.path.join(d, 'game.json'), 'w', encoding='utf-8').write(json.dumps(J, indent=1)); return J


def frames(d, m, n, out, fps):
    """Pictures for one shot, cropped to tall later. Kept as jpg so a film's folder stays small."""
    o = os.path.join(d, out); shutil.rmtree(o, ignore_errors=True) if os.path.exists(os.path.join(o, '.game-look')) else None; os.makedirs(o, exist_ok=True); open(os.path.join(o, '.game-look'), 'w').close(); ff('-ss', str(m['at']), '-t', f'{n:.3f}', '-i', os.path.join(d, m['file']), '-vf', f'fps={fps}', '-q:v', '2', os.path.join(o, '%04d.jpg')); return out


ORDER = [('clip', 2., 'grade'), ('clip', 1.5, 'duo'), ('comic', 2., ''), ('clip', 1.5, 'wire'), ('phone', 1.5, ''), ('clip', 1.5, 'poster'), ('ring', 2., ''), ('clip', 2., 'panels')]


def plan(d, title, lines, bpm=120, hud='none', fps=30):
    J = json.load(open(os.path.join(d, 'game.json'), encoding='utf-8')); B = {c['file']: c for c in book(d)}; M = J['moments']; b = 60 / bpm; S = []; t = 0; j = 0; k = 0
    for i, (kind, n, look) in enumerate(ORDER):
        n = max(2, round(n / b / 2) * 2) * b; s = dict(start=round(t, 3), end=round(t + n, 3), kind=kind); need = {'comic': 4, 'clip': 3 if look == 'panels' else 1}.get(kind, 1); F = []
        for q in range(need): m = M[j % len(M)]; j += 1; left = B[m['file']]['len'] - m['at']; F.append(frames(d, m, min(n, max(.4, left)), f'f{len(S) + 1}{"abcd"[q]}', fps))
        if kind == 'clip': s.update(look=look, frames=F if look == 'panels' else F[0]); i == 0 and s.update(title=title); hud != 'none' and look in ('grade', 'poster') and s.update(hud=hud)
        else: s.update(screen=F if need > 1 else F[0])
        if kind == 'ring': s['words'] = title.split()[:3]
        elif i and k < len(lines): s['bubble' if kind == 'comic' else 'text'] = lines[k]; k += 1
        if i == 1: s['enter'] = 'push'
        S.append(s); t += n
    used = sorted({c['page' if c.get('page') else 'title'] + ' | ' + c['author'] + ' | ' + c['licence'] for c in B.values()}); return dict(size=[1080, 1920], fps=fps, bpm=bpm, stars=False, colors=J['colors'], credits=used, share_alike=any(licence(c['licence']) == 'alike' for c in B.values() if c.get('page')), shots=S)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); a = s.add_parser('find'); a.add_argument('game'); a.add_argument('--n', type=int, default=10); a = s.add_parser('whole'); a.add_argument('link'); a.add_argument('dir'); a.add_argument('name'); a = s.add_parser('peek'); a.add_argument('link'); a.add_argument('out'); a.add_argument('--n', type=int, default=12)
    for n in ('pull', 'add'): a = s.add_parser(n); a.add_argument('link'); a.add_argument('dir'); a.add_argument('--at', required=n == 'pull', default='0'); a.add_argument('--len', type=float, default=4)
    a.add_argument('--rights', required=True, choices=['own', 'permission', 'policy']); a.add_argument('--owner', required=True); a.add_argument('--proof', default=''); s.add_parser('study').add_argument('dir'); a = s.add_parser('plan'); a.add_argument('dir'); a.add_argument('out'); a.add_argument('--title', required=True); a.add_argument('--lines', default=''); a.add_argument('--bpm', type=float, default=120); a.add_argument('--hud', choices=HUDS, default='none'); a = p.parse_args(argv)
    try:
        if a.c == 'find':
            F = {}
            for w in (f'intitle:"{a.game}" filetype:video', a.game + ' filetype:video'):       # the title first: the plain search misses files
                for q in ask(generator='search', gsrsearch=w, gsrnamespace=6, gsrlimit=max(20, min(a.n, 50))):
                    if q.get('videoinfo'): F.setdefault(q['title'], fact(q))
                time.sleep(1.5)
            F = list(F.values()); F.sort(key=lambda f: ['film', 'alike', 'no'].index(licence(f['licence'])))
            for f in F[:a.n]: print({'film': 'OK    ', 'alike': 'ALIKE ', 'no': 'LOOK  '}[licence(f['licence'])], f"{f['seconds']} s | {f['height']}p | {f['licence']} | {f['author'][:28]} | {f['page']}")
            print('OK: may be shown with credit. ALIKE: the film must carry the same licence. LOOK: only watch it. Check that each clip really shows the game' if F else 'no free clip found. Record the game yourself (add --rights own), or watch the official trailer and type its colours into the plan'); return 0 if F else 1
        if a.c == 'peek':
            f = one(a.link, viurlwidth=330, viurlparam='330px-seek=1'); T = [int(f['seconds'] * (i + .5) / a.n) for i in range(a.n)]
            from concurrent.futures import ThreadPoolExecutor
            def grab(t):                                                  # the archive draws a small picture for any second, so no video is read
                x = None
                for wait in (0, 3):
                    try:
                        time.sleep(wait); v = f['thumb'].replace('330px-seek%3D1-', f'330px-seek%3D{t}-')
                        with urllib.request.urlopen(urllib.request.Request(v, headers={'User-Agent': AGENT}), timeout=30) as r: x = cv2.imdecode(np.frombuffer(r.read(), np.uint8), 1); break
                    except OSError: pass
                x = np.zeros((135, 240, 3), np.uint8) if x is None else cv2.resize(x, (240, 135), interpolation=cv2.INTER_AREA); cv2.putText(x, f'{t} s', (6, 128), 0, .5, (255, 255, 255), 1, cv2.LINE_AA); return x
            with ThreadPoolExecutor(2) as E: im = list(E.map(grab, T))
            while len(im) % 6: im.append(np.zeros((135, 240, 3), np.uint8))
            cv2.imencode('.png', np.vstack([np.hstack(im[i:i + 6]) for i in range(0, len(im), 6)]))[1].tofile(a.out); print('wrote', a.out, '|', f['title'][:60], '|', f['licence']); return 0
        if a.c == 'whole':
            f = one(a.link); L = licence(f['licence'])
            if L == 'no': print(f"REFUSED: licence is {f['licence'] or 'not stated'}. Watch it, do not use it"); return 1
            os.makedirs(a.dir, exist_ok=True); W = f['files']; h = max([q for q in W if q <= 1080] or [min(W)]); u = W[h]; name = re.sub(r'[^a-z0-9]+', '-', a.name.lower()).strip('-') + os.path.splitext(u.split('?')[0])[1]; o = os.path.join(a.dir, name)
            with urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': AGENT}), timeout=60) as r, open(o + '.part', 'wb') as w:
                while b := r.read(1 << 20): w.write(b)
            os.replace(o + '.part', o); save(a.dir, [c for c in book(a.dir) if c['file'] != name] + [{**{k: v for k, v in f.items() if k not in ('files', 'thumb')}, 'file': name, 'from': 0, 'len': f['seconds'], 'date': datetime.date.today().isoformat()}]); print(f"{o} | {f['seconds']} s, {h}p, {os.path.getsize(o) / 2 ** 20:.0f} MB | {f['licence']} | {f['author']}"); return 0
        if a.c == 'pull':
            f = one(a.link); L = licence(f['licence'])
            if L == 'no': print(f"REFUSED: licence is {f['licence'] or 'not stated'}. Watch it, do not use it"); return 1
            W = {q: u for q, u in f['files'].items() if u.split('?')[0].endswith('.webm')} or f['files']; h = max([q for q in W if q <= 1080] or [min(W)]); N = cut(f['files'][h], a.dir, [float(t) for t in a.at.split(',')], a.len, f); print(f"pulled {len(N)} clips of {a.len:g} s, {sum(os.path.getsize(os.path.join(a.dir, e['file'])) for e in N) / 2 ** 20:.1f} MB | {f['licence']} | {f['author']}" + (' | share alike: the finished film needs the same licence' if L == 'alike' else '')); return 0
        if a.c == 'add':
            if not os.path.exists(a.link): raise OSError('no such file: ' + a.link)
            if a.rights != 'own' and not a.proof: print('REFUSED: permission and policy need --proof with a link or a file name'); return 1
            N = cut(a.link, a.dir, [float(t) for t in a.at.split(',')], a.len, dict(title=os.path.basename(a.link), author=a.owner, licence={'own': 'own recording', 'permission': 'used with permission', 'policy': 'publisher video policy'}[a.rights], proof=a.proof)); print(f'added {len(N)} clips'); return 0
        if a.c == 'study':
            J = study(a.dir); print('colours', ' '.join(J['colors']), f"({J['from_game']} from the game)", '| light', J['light'], J['light_word'], '| saturation', J['saturation']); [print(c['file'], '| cuts', c['cuts'], '| movement', c['movement'], '| screen parts', len(c['screen_parts'])) for c in J['clips']]; print('best', ', '.join(f"{m['file'][:6]}@{m['at']}" for m in J['moments'][:8]), '| wrote game.json, moments.png'); return 0
        P = plan(a.dir, a.title, [q for q in a.lines.split('|') if q], a.bpm, a.hud); o = os.path.abspath(a.out)
        if os.path.dirname(o) != os.path.abspath(a.dir): raise ValueError('keep the plan in the same folder as the clips: ' + a.dir)
        open(o, 'w', encoding='utf-8').write(json.dumps(P, indent=1, ensure_ascii=False)); print(f"wrote {a.out}: {len(P['shots'])} shots, {P['shots'][-1]['end']} s. Credit in the description: " + '; '.join(P['credits'])); return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e: print('cannot read:', str(e)[:300], file=sys.stderr); return 2


if __name__ == '__main__': sys.exit(main())
