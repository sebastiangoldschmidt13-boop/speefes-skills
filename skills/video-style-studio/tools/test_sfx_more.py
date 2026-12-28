"""python test_sfx_more.py: every sound of sfx_more.py is clean, and measures like what its name says. Needs numpy and scipy (for the loudness meter)."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os, sys
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, sfx_more as X, voice_mix as M
SR = X.SR; TAKES = range(7)          # reel_sound.effects uses the seeds 0 to 6
LEN = dict(deepboom=1.3, subdrop=1.25, door=.75, risehit=1.5, tapestop=.75, correct=1., register=1.2, typing=1.25, spring=.85, airlow=.9, ooh=1.3, cheer=1.75, glint=.8)      # longest allowed, .75 s for the rest
S = {n: [f(s) for s in TAKES] for n, f in X.MORE.items()}


def spec(x): x = x.mean(0) if x.ndim == 2 else x; return np.fft.rfftfreq(max(len(x), SR // 4), 1 / SR), np.abs(np.fft.rfft(x, max(len(x), SR // 4))) ** 2
def share(x, lo, hi): f, p = spec(x); return p[(f >= lo) & (f < hi)].sum() / p.sum()
def centre(x): f, p = spec(x); return (f * p).sum() / p.sum()
def top(x, lo=60, hi=16000): f, p = spec(x); k = (f >= lo) & (f < hi); return f[k][p[k].argmax()]
def part(x, a, b): n = x.shape[-1]; return x[..., int(n * a):int(n * b)]
def level(x, sec=.01): k = int(sec * SR); return np.sqrt(np.convolve((x ** 2).sum(0), np.ones(k) / k, 'same'))
def onsets(x, gap=.05, over=.25):
    """Seconds at which a new hit starts."""
    e = np.r_[np.zeros(480), level(x, .004)]; e = e / e.max(); o = []
    for i in range(480, len(e), 48):
        if e[i] > over and e[i] > 2.2 * e[i - 480] and (not o or i / SR - .01 - o[-1] > gap): o.append(i / SR - .01)
    return o


def test_lists():
    assert set(X.MORE) == set(X.LOUD) == set(X.use) and set(X.PEAK) <= set(X.MORE) and len(X.MORE) >= 25
    assert all(0 < v <= .62 for v in X.LOUD.values()) and all(v.strip() and '\n' not in v and len(v) < 110 for v in X.use.values())


def test_names_are_free():
    import re
    here = os.path.dirname(os.path.abspath(__file__)); a, b = (open(os.path.join(here, f), encoding='utf-8').read() for f in ('reel_sound.py', 'voice_cut.py')); loud = re.search(r'^LOUD = \{(.*?)\}', a, re.M).group(1); mc = re.search(r'MC_SOUNDS = \{(.*?)\}', b).group(1)
    old = set(re.findall(r"'(\w+)':", loud + mc)); assert len(old) > 30 and not old & set(X.MORE), old & set(X.MORE)


def test_clean():
    for n, Q in S.items():
        for x in Q:
            assert x.dtype == np.float32 and x.ndim == 2 and x.shape[0] == 2 and np.isfinite(x).all(), n; m = np.abs(x).max(); assert m > .5 and M.true_peak(x) < -1., (n, m, M.true_peak(x)); assert .1 <= x.shape[1] / SR <= LEN.get(n, .75) * (1.5 if n == 'risehit' else 1), (n, x.shape[1] / SR)
            assert np.abs(x[:, 0]).max() < .003 and np.abs(x[:, -1]).max() < .003, (n, 'click at an end'); assert np.abs(x.mean(1)).max() < 1e-3, (n, 'offset', x.mean(1))
            if n != 'reverse': assert np.sqrt((x[:, -96:] ** 2).mean()) < .01, (n, 'ends loud')


def test_takes_differ():
    for n, Q in S.items():
        L = [x.shape[1] for x in Q]; assert max(L) < 1.35 * min(L), n
        for i in range(7):
            for k in range(i):
                a, b = (Q[j].mean(0)[:min(L)].astype(float) for j in (i, k)); c = abs(a @ b) / np.sqrt((a @ a) * (b @ b)); assert c < .97, (n, i, k, c)
        assert (X.MORE[n](3) == Q[3]).all(), (n, 'the same seed must give the same sound')


def test_level():
    """Highest 0.4 s in the bed. The voice is at -14 and voice_mix still pushes the bed down."""
    for n, Q in S.items(): v = [M.loudness(np.pad(x / np.abs(x).max() * X.LOUD[n] * .72, ((0, 0), (SR // 2, SR // 2))), False).max() for x in Q]; assert -40 < min(v) and max(v) < -18, (n, v)


def test_moment():
    for n, Q in S.items():
        for x in Q: e = level(x); at = e.argmax() / len(e); want = X.PEAK.get(n); assert abs(at - want) < .13 if want else True, (n, at)
    for d in (.6, 1., 1.5): x = X.risehit(1, d); assert abs(level(x).argmax() / SR - d) < .06, d
    for x in S['reverse']: e = level(x); assert part(e, .8, .99).mean() > 4 * part(e, 0, .33).mean()


def test_low_ones():
    for n in ('deepboom', 'subdrop', 'heartbeat', 'door', 'thud'):
        for x in S[n]: assert share(x, 0, 200) > .6, (n, share(x, 0, 200)); assert share(x, 200, 2000) > .004, (n, 'nothing left on a phone')
    for x in S['subdrop']: q = [top(part(x, a, a + .2), 25, 400) for a in (0, .3, .6)]; assert q[0] > 1.25 * q[1] > 1.4 * q[2], q
    for x in S['deepboom']: q = [centre(X.band(part(x, a, b), None, 160)) for a, b in ((0, .06), (.12, .22), (.55, .8))]; assert q[0] > q[1] and q[2] > q[1] + 5, q      # down, then up again
    for x in S['heartbeat']: assert len(onsets(x)) == 2, onsets(x)


def test_rising_and_falling():
    for x in S['risehit']: q = [centre(part(x, a, a + .15)) for a in (.1, .3, .5)]; assert q[0] < q[1] < q[2], q; assert share(part(x, .72, 1), 0, 200) > .5
    for x in S['tapestop']: q = [centre(part(x, a, a + .2)) for a in (0, .3, .6)]; assert q[0] > q[1] > q[2], q
    for x in S['plop']: assert top(part(x, .35, .6)) > 1.5 * top(part(x, 0, .15)), [top(part(x, 0, .15)), top(part(x, .35, .6))]


def test_answers():
    for x in S['correct']: q = [top(x[:, int(a * SR):int((a + .07) * SR)]) for a in (0, .092, .19)]; assert q[0] * 1.2 < q[1] and q[1] * 1.15 < q[2], q
    for x in S['wrong']: a, b = top(part(x, .02, .22), 60, 260), top(part(x, .4, .9), 60, 260); assert b < a < 230, (a, b); e = level(x); assert share(x, 0, 600) > .6 and e[int(.17 * SR):int(.19 * SR)].max() < .05 * e.max(), 'two separate tones'
    for x in S['glint']: assert centre(part(x, 0, .06)) < centre(part(x, .2, .4)) and share(x, 1800, 16000) > .9


def test_air():
    c = {n: np.array([centre(x) for x in S[n]]) for n in ('airlow', 'airsoft', 'airfast')}; assert c['airlow'].max() * 1.5 < c['airsoft'].min() and c['airsoft'].max() * 1.5 < c['airfast'].min(), c
    d = [np.mean([x.shape[1] for x in S[n]]) for n in c]; assert d[0] > d[1] > d[2]
    for n in c:
        for i, x in enumerate(S[n]): w = [(part(x, a, a + .25) ** 2).sum(1) for a in (.05, .7)]; assert (w[0][0] > w[0][1]) != (w[1][0] > w[1][1]), (n, i, 'must cross the picture')


def test_small_ones():
    for n, lo, hi in (('mouse', 1500, 16000), ('glass', 1800, 16000), ('countdown', 700, 8000), ('camera', 700, 16000), ('flip', 700, 12000), ('slip', 700, 12000), ('ping', 700, 4000)):
        for x in S[n]: assert share(x, lo, hi) > .7, (n, share(x, lo, hi))
    for x in S['mouse']: assert len(onsets(x, .04)) == 2, onsets(x, .04)
    for x in S['typing']: assert share(x, 1000, 9000) > .35 and share(x, 0, 200) < .05, ('keys click', share(x, 1000, 9000), share(x, 0, 200))
    k = [len(onsets(X.typing(2, d))) for d in (.6, 1.2, 2.4)]; assert k[0] < k[1] < k[2] and k[2] >= 3 * k[0], k
    for d in (.4, 1.2, 3.): assert abs(X.typing(0, d).shape[1] / SR - d) < .001
    for x in S['register']: assert share(x, 1900, 16000) > .4 and share(x, 60, 300) > .02
    for x in S['spring']:                                                 # the pitch swings to and fro at least five times
        w = 2400; f = np.array([top(x[:, i:i + w] * np.hanning(w), 60, 700) for i in range(0, w * 11, 480)]); d = np.sign(np.diff(f)); d = d[d != 0]; assert (np.diff(d) != 0).sum() >= 5, f
    for x in S['scratch']: e = level(x, .008); assert e[int(.1 * len(e)):int(.3 * len(e))].min() < .55 * e.max() and e[int(.38 * len(e)):int(.55 * len(e))].min() < .55 * e.max(), 'the record turns round twice'
    for x in S['glitch']: q = [centre(x[:, i:i + 960]) for i in range(0, x.shape[1] - 2400, 960)]; assert max(q) > 2.5 * min(q), q


def test_people():
    for n, F in (('ooh', (375, 840, 2350)), ('cheer', (700, 1250, 2700))):       # three bands with less between them, like a mouth
        for x in S[n]:
            f, p = spec(x); g = lambda c: p[(f > c / 1.08) & (f < c * 1.08)].mean(); a = [g(c) for c in F]; assert g((F[1] * F[2]) ** .5) < .6 * min(a[1], a[2]) or a[1] > 4 * g((F[1] * F[2]) ** .5), n; assert a[0] > a[2] and share(x, 200, 4000) > .9, (n, a)


if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_') and callable(f): f(); n += 1
    print(f'{n} tests passed, {len(X.MORE)} sounds with {len(TAKES)} takes each')
