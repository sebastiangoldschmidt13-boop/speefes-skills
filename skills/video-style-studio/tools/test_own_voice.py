"""python test_own_voice.py: the parts that need no voice model"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import os, sys
sys.dont_write_bytecode = True; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, own_voice as V


def test_words():
    assert V.misses('Stay for 5 minutes.', 'stay for five minutes') == 0 and V.misses("Don't run.", 'dont run') == 0
    assert V.misses('the house did not survive', 'the host did not survive') == 1 and V.misses('one two three', 'one three') == 1 and V.misses('one', '') == 1
    for a, b in (('forty eight studs', '48 studs'), ('three point oh two seconds', '3.02 seconds'), ('eighty percent', '80%'), ('sixteen studs', '16 studs'), ('two hundred', 'two hundred')): assert V.misses(a, b) == 0, (V.words(a), V.words(b))
    assert V.misses('forty eight', '40') == 1
def test_tone():
    r = np.random.default_rng(1); x = r.normal(size=48000) * .1; X = np.fft.rfft(x); f = np.fft.rfftfreq(48000, 1 / 24000); dull = np.fft.irfft(X / (1 + (f / 300) ** 2)); g = V.tilt(dull); assert g[1] > 3 and g[2] > 3 and all(-7 <= v <= 7 for v in g); assert V.tilt(x)[1] == 0



def sing(sr=24000, wobble=.8):
    t = np.arange(sr * 2) / sr; s = wobble * 1.41 * np.sin(2 * np.pi * .9 * t); p = np.cumsum(110 * 2 ** (s / 12)) / sr; return sum(np.sin(2 * np.pi * k * p) / k for k in range(1, 12)) * .1


def test_feeling():
    try: import librosa
    except ImportError: print('skipped: feeling needs librosa, run this with the Python of the voice'); return
    import feeling as F
    x = sing(); f, m = F.melody(x, 24000); y, k = F.lift(x, 24000, 1.6); g, n = F.melody(y, 24000); assert 100 < m < 120 and .5 < F.move(f, m) < 1.1, (m, F.move(f, m)); assert len(y) == len(x) and k > 1.5 and F.move(g, n) > 1.4 * F.move(f, m) and abs(12 * np.log2(n / m)) < 1.5, (k, F.move(g, n), n, m); assert F.lift(x, 24000, .3)[1] == 1.


def test_keeps_notes():
    """One new line at the start: the notes of the old lines behind it stay in the report."""
    import json, pathlib, tempfile
    d = pathlib.Path(tempfile.mkdtemp()); (d / 'report.json').write_text(json.dumps([dict(line=x, wrong_words=0) for x in 'abc'])); [(d / f'{i:02}.wav').write_bytes(b'') for i in (1, 2, 3)]
    if V.sf is None: print('skipped: notes need soundfile, run this with the Python of the voice'); return
    import types; m = types.SimpleNamespace(sr=24000, prepare_conditionals=lambda *a, **k: None); old = V.sf.read, V.pitch; V.sf.read = lambda *a, **k: (0, 0); V.pitch = lambda *a: 1
    try: V.make(['a', 'b', 'c'], str(d), m=m)
    finally: V.sf.read, V.pitch = old
    assert [x['line'] for x in json.loads((d / 'report.json').read_text())] == ['a', 'b', 'c']


def test_feel_names(): assert set(V.FEEL) == {'calm', 'normal', 'hype', 'shock', 'dry'} and all(len(s) == 4 and 1 < w < 4 for s, w in V.FEEL.values())


if __name__ == '__main__':
    n = 0
    for k, f in list(globals().items()):
        if k.startswith('test_') and callable(f): f(); n += 1
    print(f'{n} own voice tests passed')
