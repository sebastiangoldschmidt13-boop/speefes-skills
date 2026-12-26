"""python test_devices.py [OUT.jpg]: the picture devices and sounds of story mode. With a file name it also draws them all on one sheet."""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import voice_cut as V, story as S, reel_sound as R
G = [dict(kind='item', item='iron_sword'), dict(kind='item', item='flint_and_steel', no=True, text='BANNED', color='r'), dict(kind='versus', items=['diamond', 'dirt']), dict(kind='tooltip', title='Old Bucket', text='Stops every creeper\n+0 Attack Damage'),
     *[dict(kind='level', n=i, of=4, text=f'LEVEL {i}') for i in (1, 2, 4)], dict(kind='ruler', text='6 BLOCKS', wide=.55, color='y'), dict(kind='note', text='What the game wrote down\nhealth before  20\nhealth after   1.9\nblocks broken  41', mark=2, source='my own test, Java 26.3')]
P = {'game': 'minecraft', '_dir': '.', 'graphics': []}
def main(out=None):
    font = V.font_file(P); Q = [V.graphic(P, g, 9., 9., font) for g in G]
    for g, q in zip(G, Q): assert q.ndim == 3 and q.shape[2] == 4 and q[..., 3].max() > 200 and q.shape[1] < 1080 * 1.05, (g, q.shape)
    assert V.graphic(P, G[-1], .3, 9., font).astype(int).sum() != Q[-1].astype(int).sum(), 'the marker must grow'
    im = np.full((1920, 1080, 3), (200, 90, 40), np.uint8); a = S.shot(im.copy(), {'gray': .1}, 1., None); assert abs(int(a[0, 0, 0]) - int(a[0, 0, 2])) < 3; a = S.shot(im.copy(), {'spot': [.5, .4, .2]}, 1., None); assert a[1900, 10].sum() < 100 < a[768, 540].sum()
    D = R.load_dsp()
    for n in ('suck', 'drop', 'heart', 'ding', 'rumble', 'halt', 'sparkle'):
        x = R.fx(n, 'block', 1); assert np.isfinite(x).all() and np.abs(x).max() > .1, n; assert n in R.LOUD and n in V.SOUNDS, n
    x = R.fx('suck', 'block', 0); e = np.abs(x).max(0); assert e[-len(e) // 5:].mean() > 4 * e[:len(e) // 3].mean(), 'suck must grow'
    try: S.slot(V, 'no_such_thing'); raise SystemExit('a missing item must stop')
    except ValueError: pass
    if out:
        from PIL import Image
        o = np.zeros((1500, 1800, 3), np.uint8); o[:] = (110, 150, 200); x = y = 20; h = 0
        for q in Q:
            if x + q.shape[1] > 1780: x, y, h = 20, y + h + 24, 0
            V.lay(o, q, x + q.shape[1] / 2, y + q.shape[0] / 2) if y + q.shape[0] < 1500 else None; x += q.shape[1] + 30; h = max(h, q.shape[0])
        Image.fromarray(o).save(out)
    print('devices and sounds fine')
if __name__ == '__main__': main(*sys.argv[1:2])
