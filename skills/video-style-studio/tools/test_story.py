"""python test_story.py     host, dark room, impact frames, labels, the check for made-up time. No game and no skin file needed."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os, sys, tempfile
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, cv2
import story as S, story_fx as X, mc_host as H

def skin(d):
    a = np.zeros((64, 64, 4), np.uint8); a[:16, :32] = (60, 120, 200, 255); a[16:32, :56] = (40, 160, 60, 255); a[48:64, 16:48] = (160, 60, 60, 255); f = os.path.join(d, 'skin.png'); cv2.imwrite(f, a); return f
def test_made_up_time():
    t = lambda s, **k: S.truth(dict(lines=[dict(say=s, **k)])); assert t('I spent three weeks on this') and t('It took 40 hours') and not t('It took 40 hours', fact='log') and not t('The sheep can fly')
def test_every_gesture_draws():
    with tempfile.TemporaryDirectory() as d:
        f = skin(d); bg = np.full((480, 270, 3), 40, np.uint8)
        for g in H.G:
            for z in H.SIZES:
                h = H.Host(f, [dict(t=0, do=g, size=z)]); a = h.paint(bg.copy(), 1.); assert a.shape == bg.shape and (np.abs(a.astype(int) - 40).sum(2) > 30).mean() > .005, (g, z)
def test_host_comes_and_goes():
    with tempfile.TemporaryDirectory() as d:
        h = H.Host(skin(d), [dict(t=1, do='talk', until=2)]); bg = np.zeros((480, 270, 3), np.uint8); q = [int(h.paint(bg.copy(), t).sum()) for t in (.5, 1.6, 2.5)]; assert q[0] == 0 and q[1] > 0 and q[2] == 0
        try: H.Host(skin(d), [dict(t=0, do='fly')])
        except ValueError: return
        raise AssertionError('unknown gesture was taken')
def test_effects_keep_the_size():
    im = np.random.default_rng(1).integers(0, 255, (480, 270, 3), np.uint8).astype(np.uint8)
    for p in X.PALETTES: assert X.impact(im.copy(), .05, look=p).shape == im.shape
    assert X.room(480, 270, 1., (70, 230, 170)).shape == im.shape and X.freeze(im.copy(), .3, True).shape == im.shape and X.slide(im, im.copy(), .1, way='up').shape == im.shape and X.no_sign(100, False).shape[2] == 4

if __name__ == '__main__':
    T = [(k, f) for k, f in list(globals().items()) if k.startswith('test_')]
    for k, f in T: f(); print('ok  ', k)
    print(len(T), 'story tests passed')
