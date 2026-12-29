"""One short request at the end of a film: like, subscribe, follow, comment. The lines stand in references/asks.json.

  asks.py list   --place tiktok --about roblox      the lines that fit
  asks.py record FOLDER                             speaks every line once with the own voice (voice_cut.py say ... own)
  asks.py add    FILM_FOLDER FOLDER --place shorts --about minecraft [--used a,b,c]   puts one behind the last line of FILM_FOLDER/cut.json
  asks.py strip  FILM_FOLDER                        takes it out again

The film itself stays as it is: the request is a line of its own with its own voice file, over a clip the film already has, so it also works on a film that is filmed.
"""
import argparse, json, os, re, shutil, subprocess, sys, wave
H = os.path.dirname(os.path.abspath(__file__)); POOL = os.path.join(H, '..', 'references', 'asks.json'); COLOR = dict(like='y', subscribe='r', follow='y', send='a', save='a')
LONGEST = 58.          # seconds with the request: longer films keep their own ending


def read(f): return json.load(open(f, encoding='utf-8'))
def keep(f, x):
    with open(f + '.new', 'w', encoding='utf-8') as o: json.dump(x, o, indent=1, ensure_ascii=False)
    os.replace(f + '.new', f)
def pool(place=None, about=None): return [a for a in read(POOL)['asks'] if (not place or place in a['place']) and (not about or {'any', about} & set(a['about']))]


def pick(place, about, used=()):
    """The line that was not used for the longest time. used: ids, the oldest first. One about the topic itself wins against one that fits everywhere."""
    A = pool(place, about); used = list(used); age = lambda a: len(used) - 1 - max((i for i, u in enumerate(used) if u == a['id']), default=-1)
    if not A: raise ValueError(f'no request for {place} about {about}')
    return max(A, key=lambda a: (min(age(a), len(A)) if a['id'] in used else len(A) + 1, about in a['about'], -A.index(a)))


def seconds(f):
    with wave.open(f) as w: return w.getnframes() / w.getframerate()


def length(clip):
    import cv2
    v = cv2.VideoCapture(clip); return v.get(7) / (v.get(5) or 30)


def fillers(d, C, need, first=()):
    """[(clip, from, seconds)]: pictures the film already has, together long enough. One long clip if there is one, else the opening pictures again in their order, so the end runs into the beginning. first: clips that come before all others, for example those in which the presenter talks."""
    S = os.path.join(d, C.get('scenes', 'scenes')); Q = []; seen = set()
    for i, s in enumerate(C['shots']):
        f = os.path.join(S, s['clip']) + '.mp4'
        if s.get('ask') or s['clip'] in seen or not os.path.exists(f) or i and i == len(C['shots']) - 1: continue
        seen.add(s['clip']); n = length(f); a = float(s['from']) if isinstance(s.get('from', 0), (int, float)) else 0.; Q.append((s['clip'], a, n - a - .06, n))
    Q.sort(key=lambda q: list(first).index(q[0]) if q[0] in first else 99)
    whole = next(((c, round(max(0., min(a, n - need - .06)), 3), need) for c, a, left, n in Q[:1] if n >= need + .06), None)
    if whole: return [whole]
    out, t = [], 0.
    for c, a, left, n in Q:
        if left < .8: continue
        rest = need - t; take = min(left, rest); take = rest - .8 if 0 < rest - take < .8 and rest - .8 >= .8 else take; out.append((c, a, take)); t += take
        if t >= need - .01: return out
    raise ValueError('the clips are too short for a request')


def strip(d):
    """Takes the request out: line, voice file, shot, graphic. The kept word times go with it."""
    f = os.path.join(d, 'cut.json'); C = read(f); L = C['lines']
    if not L or not L[-1].get('ask'): return None
    old = L.pop(); was = old['ask']; [C.get('captions', {}).get('keys', {}).pop(w, 0) for w in old.get('keys', [])]; n = len(L) + 1; [os.path.exists(x) and os.remove(x) for x in (os.path.join(d, C.get('voice', 'voice'), f'{n:02}.wav'),)]
    for k in ('shots', 'graphics', 'sounds'): C[k] = [x for x in C.get(k, []) if not x.get('ask')]
    keep(f, C); w = os.path.join(d, 'words.json')
    if os.path.exists(w):
        W = read(w)
        if len(W['lines']) == n: W['lines'].pop(); W['words'] = [x for x in W['words'] if x[3] < n - 1]; W['seconds'] = W['lines'][-1][1]; K = W['key']; W['key'] = [x for x in K if isinstance(x, list)][:-1] + [x for x in K if not isinstance(x, list)][:-1]; keep(w, W)
    return was


def add(d, takes, place, about, used=(), graphic=True, first=()):
    """Puts one request behind the last line of d/cut.json. Returns its id, or None when the film would get too long."""
    strip(d); f = os.path.join(d, 'cut.json'); C = read(f); a = pick(place, about, used); wav = os.path.join(takes, a['id'] + '.wav')
    if not os.path.exists(wav): raise OSError(f'{a["id"]} was never spoken: asks.py record {takes}')
    V = os.path.join(d, C.get('voice', 'voice')); said = sum(seconds(os.path.join(V, f'{i + 1:02}.wav')) + .07 for i in range(len(C['lines']))); s = seconds(wav)
    if said + s > LONGEST: return None
    n = len(C['lines']) + 1; F = fillers(d, C, s + float(C.get('tail', .4)) + .2, first); shutil.copy(wav, os.path.join(V, f'{n:02}.wav'))
    C['lines'].append(dict(say=a['say'], feel='normal', opinion=True, ask=a['id'])); t = -.01
    lit = {s['clip']: s['grade'] for s in C['shots'] if s.get('grade') and s.get('clip')}      # a clip that was made brighter in the film stays as bright here
    for c, x, take in F: C['shots'].append({'at': f'line {n}{t:+.2f}', 'clip': c, 'from': x, **({'grade': lit[c]} if c in lit else {}), 'ask': True}); t += take
    K = C.setdefault('captions', {}).setdefault('keys', {}); more = {w: c for w, c in COLOR.items() if w not in K and re.search(rf'\b{w}\b', a['say'].lower())}; K.update(more); C['lines'][-1]['keys'] = list(more)
    if graphic and 'hud_ask' in open(os.path.join(H, 'hud2.py'), encoding='utf-8').read(): C.setdefault('graphics', []).append(dict(kind='hud_ask', at=f'line {n}', dur=round(s + .2, 2), do=a['do'], ask=True, **({'y': .66} if float(C.get('captions', {}).get('y') or 0) > .72 else {})))   # captions low: the button on the chest, never on the face
    keep(f, C); return a['id']


def record(to):
    """Speaks what is not there yet, each line as TO/<id>.wav."""
    A = [a for a in pool() if not os.path.exists(os.path.join(to, a['id'] + '.wav'))]; w = os.path.join(to, 'work'); os.makedirs(w, exist_ok=True)
    if not A: print('all spoken'); return 0
    shutil.rmtree(w); os.makedirs(w); keep(os.path.join(w, 'cut.json'), dict(game='roblox', voice='voice', facts={}, lines=[dict(say=a['say'], feel='normal', opinion=True) for a in A], shots=[]))
    r = subprocess.run([sys.executable, os.path.join(H, 'voice_cut.py'), 'say', os.path.join(w, 'cut.json'), 'own']).returncode
    for i, a in enumerate(A):
        f = os.path.join(w, 'voice', f'{i + 1:02}.wav')
        if os.path.exists(f): shutil.copy(f, os.path.join(to, a['id'] + '.wav')); print(a['id'], f'{seconds(f):.2f} s')
    return r


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='c', required=True)
    a = q.add_parser('list'); a.add_argument('--place'); a.add_argument('--about'); a = q.add_parser('record'); a.add_argument('to'); a = q.add_parser('strip'); a.add_argument('film')
    a = q.add_parser('add'); a.add_argument('film'); a.add_argument('takes'); a.add_argument('--place', required=True); a.add_argument('--about', default='any'); a.add_argument('--used', default=''); a.add_argument('--no-graphic', action='store_true')
    a = p.parse_args(argv)
    try:
        if a.c == 'list': [print(x['id'], '|', x['say'], '|', ' + '.join(x['do'])) for x in pool(a.place, a.about)]; return 0
        if a.c == 'record': return record(a.to)
        if a.c == 'strip': print(strip(a.film) or 'there was none'); return 0
        print(add(a.film, a.takes, a.place, a.about, [x for x in a.used.split(',') if x], not a.no_graphic) or 'the film is too long for a request'); return 0
    except (OSError, ValueError) as e: print('FAIL |', e); return 1


if __name__ == '__main__': sys.exit(main())
