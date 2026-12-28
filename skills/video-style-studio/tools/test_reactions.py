"""Tests of reactions.py: python test_reactions.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import sys; sys.dont_write_bytecode = True
import os, tempfile
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_cut as V, overlay as O, reactions as R
P = {'fps': 30, '_dir': '.'}; blank = lambda: np.full((V.H_, V.W, 3), 90, np.uint8)

# every loop: 0.6 to 1.5 s, own size for all frames, nothing cut off at the edge of the drawing, the end meets the start
assert len(R.LOOPS) == 34
small = {}
for name, (f, sec, box, beat) in R.LOOPS.items():
    assert .6 <= sec <= 1.5 and 0 <= beat < 1, name
    k = 2.1; n = round(sec * R.RATE); F = []
    for i in range(n): p = R.Toon(box, k, False); f(p, i / n, R.PURPLE); q = p.done(); F.append(q.astype(np.float32)); a = q[..., 3]; assert max(a[0].max(), a[-1].max(), a[:, 0].max(), a[:, -1].max()) == 0, (name, i, 'touches the edge')
    step = [np.abs(F[i][..., :3] * (F[i][..., 3:] > 0) - F[i - 1][..., :3] * (F[i - 1][..., 3:] > 0)).mean() for i in range(n)]; assert max(step) > .3, (name, 'does not move'); assert step[0] <= max(step[1:]) * 1.1, (name, 'jumps at the seam', step[0], max(step[1:])); small[name] = np.mean(F, 0)
    p = R.Toon(box, k, False); f(p, 1 - 1e-5, R.PURPLE); q = p.done().astype(np.float32); d = np.abs(q - F[0]).mean(); assert d < .25 * max(step) + .1 or name == 'loading', (name, 'the last moment is not the first one', d)          # not only no jump: the drawing really closes. loading moves in eight steps
names = list(small)
for i, a in enumerate(names):          # no two loops look alike
    for b in names[i + 1:]:
        if small[a].shape == small[b].shape: assert np.abs(small[a] - small[b]).mean() > 2, (a, b)

# words: feelings are found, everyday words are not
for w, n in dict(laughing='laugh', LOL='laugh', crying='cry', cringe='facepalm', unbelievable='mindblown', nervous='sweat', boring='sleep', shocked='shock', suspicious='side_eye', jackpot='money_rain', celebrate='party', disaster='on_fire', buffering='loading', hmm='think').items(): assert R.find(w) == n, w
assert R.find('side eye') == R.find('side-eye') == 'side_eye' and R.find('thumbs up') == 'thumbs_up' and R.find('on fire') == 'on_fire' and all(R.find(n) == n for n in R.LOOPS)
for w in 'the a you can this is it how why what see look next never good bad nice right money fire time work make file rules folder block pressure stress wait win cool fun game play stop start first last build code agent hacker endless forever think­ing cryptic laughter­less sleeper party­goer sideways'.replace('\u00ad', '-x-').split() + ['', '!', None]: assert R.find(w) is None, w
import stickers as S
assert not [w for v in R.WORDS.values() for w in v.split() if S.find(w) and w not in R.LOOPS]          # a word belongs to a sticker or to a reaction, not to both

# the second set: the same for its words, and the first set kept every word it had
for w, n in dict(furious='rage', huh='wait_what', applause='slow_clap', nailed='mic_drop', scared='panic_run', drama='popcorn', respect='salute', clever='big_brain', judging='cat_stare', agreed='cat_nod', mischief='cat_cup', exhausted='cat_sleep', excited='cat_jump', computing='bot_think', hallucination='bot_error', adorable='bot_love', overload='bot_lift').items(): assert R.find(w) == n, w
assert R.find('mic drop') == 'mic_drop' and R.find('keyboard cat') == 'cat_type' and R.find('big-brain') == 'big_brain' and R.find('heavy lifting') == 'bot_lift'
for w, n in dict(panic='on_fire', chaos='on_fire', genius='mindblown', confusing='think', keyboard='typing', oops='facepalm', sleepy='sleep', awesome='thumbs_up', suspicious='side_eye', dumb='facepalm').items(): assert R.find(w) == n, w
W = [R.flat(w) for v in R.WORDS.values() for w in set(map(R.flat, v.split()))]; assert len(W) == len(set(W)), 'a word belongs to one loop'
for w in 'robot ai error exactly run running fast head cup push fall lift files pile gear eyes jump keyboardshortcut slow table'.split(): assert R.find(w) is None, w

# colour and mirror
def one(name, i, **k): return R.frames(name, .3, **k)[0][i]
a, b = one('sleep', 8), one('sleep', 8, color=(20, 200, 90)); assert np.abs(a.astype(int) - b).max() > 60
for n in ('cat_nod', 'bot_love', 'rage'): a, b = one(n, 3), one(n, 3, color=(20, 200, 90)); assert np.abs(a.astype(int) - b).max() > 60, n          # the colour reaches cat and robot too
a, b = one('laugh', 0), one('laugh', 0, flip=True); h, w = np.minimum(a.shape[:2], b.shape[:2]); a, b = a[:h, :w], b[:h, :w]; assert np.abs(a.astype(int) - b[:, ::-1]).mean() < np.abs(a.astype(int) - b).mean()

# on the frame: inside, gone at the end, still while nothing else moves
for x, y in ((0, 0), (1, 1), (.5, .3)):
    im = blank(); g = dict(kind='reaction', name='shock', x=x, y=y, size=.4); R.draw(V, P, im, g, .5, 1.5, {}); d = np.abs(im.astype(int) - 90).max(2) > 40; assert d.any() and not d[:4].any() and not d[-4:].any() and not d[:, :4].any() and not d[:, -4:].any()
    x0, y0, x1, y1 = R.area(V, P, g, 1.5); yy, xx = np.nonzero(np.abs(im.astype(int) - 90).max(2) > 110); assert x0 - 9 <= xx.min() and xx.max() <= x1 + 9 and y0 - 9 <= yy.min() and yy.max() <= y1 + 9
im = blank(); R.draw(V, P, im, dict(kind='reaction', name='shock', size=.4), 1.5 - 1 / 30, 1.5, {}); assert (np.abs(im.astype(int) - 90).max(2) > 40).mean() < .03

# gif: the file's own times, in all three kinds of file
with tempfile.TemporaryDirectory() as d:
    C = [(220, 30, 30), (30, 200, 30), (40, 60, 230)]; ms = [60, 300, 120]; I = [Image.new('RGBA', (60, 40), (*c, 255)) for c in C]
    for ext, kw in (('gif', dict(disposal=2)), ('png', {}), ('webp', dict(lossless=True))):
        f = f'{d}/a.{ext}'; I[0].save(f, save_all=True, append_images=I[1:], duration=ms, loop=0, **kw); R.reel.cache_clear(); F, T = R.reel(f, 200, 200, 9.); assert len(F) == 3 and np.allclose(T, [.06, .36, .48], atol=.002), (ext, T); assert [int(np.argmax(q[20, 30, :3])) for q in F] == [0, 1, 2], ext
        for u, want in ((.03, 0), (.07, 1), (.35, 1), (.37, 2), (.47, 2), (.49, 0), (.55, 1)):
            im = blank(); R.draw(V, {'fps': 30, '_dir': d}, im, dict(kind='gif', file=f, still=True), u, 9., {}); c = im[round(V.H_ * .3), V.W // 2]; assert np.argmax(c) == want and c.max() > 150, (ext, u, c)
        im = blank(); R.draw(V, P, im, dict(kind='gif', file=f, still=True, speed=2), .04, 9., {}); assert np.argmax(im[round(V.H_ * .3), V.W // 2]) == 1
        ok = R.check(V, P, dict(kind='gif', file=f, own=True)); assert not ok, ok; assert any('whose' in m for _, m in R.check(V, P, dict(kind='gif', file=f)))
    q = np.zeros((40, 60, 4), np.uint8); q[8:32, 10:50] = (255, 255, 255, 255); Image.fromarray(q).save(d + '/cut.png', save_all=True, append_images=[Image.fromarray(q[:, ::-1])], duration=100)
    R.reel.cache_clear(); F, _ = R.reel(d + '/cut.png', 300, 300, 1.); e = F[0][(F[0][..., 3] > 30)]; assert e[:, :3].min() > 235, 'a dark line round the cut-out'
    assert any('one frame' in m for _, m in (I[0].save(d + '/s.png'), R.check(V, P, dict(kind='gif', file=d + '/s.png', own=True)))[1])
    open(d + '/x.gif', 'w').write('no picture'); assert any(l == 'FAIL' for l, _ in R.check(V, P, dict(kind='gif', file=d + '/x.gif', own=True)))

bad = lambda **g: any(l == 'FAIL' for l, _ in R.check(V, P, g))
assert not R.check(V, P, dict(kind='reaction', name='laughing')) and bad(kind='reaction') and bad(kind='reaction', name='the') and bad(kind='reaction', name='cry', size=9) and bad(kind='reaction', name='cry', color='zz') and bad(kind='gif') and bad(kind='gif', file='none.gif') and bad(kind='reaction', name='cry', x='left')
assert all(n in V.SOUNDS for n in [q[0] for q in R.SOUND.values()] + ['pop']) and set(R.SOUND) <= set(R.LOOPS)
print('all tests passed,', len(R.LOOPS), 'loops')
