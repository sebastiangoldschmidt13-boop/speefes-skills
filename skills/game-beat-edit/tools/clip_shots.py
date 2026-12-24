"""List the camera shots of every clip in a folder, so the edit can pick whole moments and never crosses a cut by accident.

  clip_shots.py DIR           writes NAME.shots.json and NAME.jpg (contact sheet: shot number and second) for each video in DIR
  clip_shots.py DIR --only a,b    only these clips. Finished ones are skipped, --again reads them once more
Each shot: a, b (seconds), move (0 calm to 30 wild), light (0 to 1), x (where the action is, 0 left to 1 right), text (from and to second of letters burned in at the bottom).
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, os, shutil, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import cv2
import numpy as np
FF = os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg'


def bright(l):
    """Light dots with a dark neighbour: the strokes of small letters."""
    k = np.zeros(l.shape, bool)
    for d in (1, 2): e = l[:, d:] - l[:, :-d]; k[:, d:] |= e > 70; k[:, :-d] |= e < -70
    return (l > 195) & k


def letters(M, g=6):
    """First and last picture with subtitles, or nothing. They stay in their place while the picture moves."""
    if len(M) <= g: return (0, len(M)) if M[0].sum() > 60 and (M[0] & M[-1]).sum() > .75 * M[0].sum() else None
    n = M[g:].sum((1, 2)); k = np.flatnonzero((n > 25) & ((M[g:] & M[:-g]).sum((1, 2)) > .75 * n)); return (int(k[0]), int(k[-1]) + g + 1) if len(k) > max(4, .15 * len(n) if len(n) < 60 else 8) else None


def study(f):
    cv2.setNumThreads(2); v = cv2.VideoCapture(f); fps = v.get(5) or 30; size = [int(v.get(3)), int(v.get(4))]; v.release(); step = 2 if fps > 45 else 1; n = 0
    v = subprocess.Popen([FF, '-v', 'error', '-i', f, '-an', '-vf', f'framestep={step},scale=256:144:flags=area', '-fps_mode', 'passthrough', '-pix_fmt', 'bgr24', '-f', 'rawvideo', '-'], stdout=subprocess.PIPE); P = None; D = []; S = []; T = []; CX = []
    while True:
        q = v.stdout.read(256 * 144 * 3)
        if len(q) < 256 * 144 * 3: break
        n += step; q = np.frombuffer(q, np.uint8).reshape(144, 256, 3); im = q; s = cv2.resize(im, (96, 54), interpolation=cv2.INTER_AREA); h = cv2.calcHist([cv2.cvtColor(s, cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [8, 4, 4], [0, 180, 0, 256, 0, 256]).ravel(); h /= h.sum(); s = s.astype(np.int16)
        d = abs(s - P[1]).sum(2) if P is not None else np.zeros((54, 96)); D.append((0, 0) if P is None else (.5 * abs(h - P[0]).sum(), d.mean() / 3)); g = s.sum(2) / 3; e = abs(np.diff(g, axis=1, prepend=g[:, :1])); CX.append((d + e * .6).sum(0)); P = (h, s)
        S.append(q); T.append(bright(q[116:142, 50:206].min(2).astype(np.int16)))
    if n < 3: raise ValueError('cannot read ' + f)
    r = fps / step; D = np.array(D); N = len(D); cut = [0]
    for i in range(1, N):
        if D[i, 0] > .32 and D[i, 1] > 14 and i - cut[-1] > .16 * r: cut.append(i)
    cut.append(N); R = []; Z = []
    for j, (a, b) in enumerate(zip(cut, cut[1:])):
        w = letters(np.array(T[a:b])); c = np.sum(CX[a + 1:b] or CX[a:b], 0); c = np.maximum(c - np.median(c), 0) + 1e-6; R.append(dict(a=round(a / r, 3), b=round(b / r, 3), move=round(float(np.mean(D[a + 1:b, 1])) if b - a > 2 else 0, 1), light=round(float(np.mean([S[i].mean() for i in range(a, b, max(1, (b - a) // 5))]) / 255), 2), x=round(float((c * np.arange(96)).sum() / c.sum() / 95), 2), text=w and [round((a + w[0]) / r, 2), round((a + w[1]) / r, 2)]))
        m = max(1, min(4, round((b - a) / r / 1.2)))
        for q in range(m): i = int(a + (b - a) * (q + .5) / m); im = S[i].copy(); cv2.rectangle(im, (0, 0), (118, 17), (0, 0, 0), -1); cv2.putText(im, f'{j}  {i / r:.1f}s', (4, 13), 0, .45, (255, 255, 255), 1, cv2.LINE_AA); Z.append(im)
    while len(Z) % 7: Z.append(np.zeros_like(Z[0]))
    o = os.path.splitext(f)[0]; cv2.imencode('.jpg', np.vstack([np.hstack(Z[i:i + 7]) for i in range(0, len(Z), 7)]), [1, 80])[1].tofile(o + '.jpg'); json.dump(dict(fps=fps, seconds=round(n / fps, 3), size=size, shots=R), open(o + '.shots.json', 'w')); return f'{os.path.basename(o)}: {n / fps:.0f} s, {fps:.0f} fps, {len(R)} shots, sheet {o}.jpg'


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('dir'); p.add_argument('--only'); p.add_argument('--again', action='store_true'); a = p.parse_args(argv)
    F = [f for k in ('webm', 'mp4', 'mov', 'mkv') for f in sorted(glob.glob(os.path.join(glob.escape(a.dir), '*.' + k)))]; F = [f for f in F if not a.only or os.path.splitext(os.path.basename(f))[0] in a.only.split(',')]
    if not F: print('no video in', a.dir, file=sys.stderr); return 2
    F = [f for f in F if a.again or not os.path.exists(os.path.splitext(f)[0] + '.shots.json')]
    if len(F) == 1: print(study(F[0]))
    elif F:
        with ProcessPoolExecutor(min(4, len(F))) as X: [print(r) for r in X.map(study, F)]
    else: print('all clips are listed already')
    return 0


if __name__ == '__main__': sys.exit(main())
