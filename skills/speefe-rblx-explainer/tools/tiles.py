"""Sharp tall pictures from a wide, low window.

Studio's view is wide and only a few hundred pixels high, and its edit camera drops any roll, so the camera cannot
lie on its side. Instead one frame is taken as several horizontal strips: the camera stays where it is and only tips
up or down, each strip has a narrow field of view, and a pinhole homography (rotation about the eye, so it is exact
for geometry) puts the strips into one upright picture. Neighbouring strips overlap; the overlap is blended and also
measured, which catches a capture that shows an old frame.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import functools, math, os
import numpy as np

N, OVER = int(os.environ.get('SPEEFE_STRIPS', 4)), 40          # strips per picture, pixels two neighbours share


def pitch(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg)); return np.array([[1, 0, 0], [0, c, -s], [0, s, c]])


def rays(W, H, fov, x0, x1, y0, y1):
    """Directions, in the main camera's own axes, through the middles of the pixels x0..x1, y0..y1."""
    f = H / 2 / math.tan(math.radians(fov) / 2); u, v = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5); return np.stack([(u - W / 2) / f, (H / 2 - v) / f, -np.ones_like(u)], -1)


@functools.lru_cache(64)
def layout(fov, cw, ch, W=1080, H=1920, n=N, over=OVER):
    """The strips for a picture W x H with vertical field of view `fov`, taken from captures cw x ch.
    Each: pitch (degrees), fov (of the capture), rows (y0, y1), map (x, y in the capture for every pixel), weight, density."""
    f = H / 2 / math.tan(math.radians(fov) / 2); out = []
    for i in range(n):
        y0, y1 = max(0, round(H * i / n) - over // 2 * (i > 0)), min(H, round(H * (i + 1) / n) + over // 2 * (i < n - 1))
        a = (math.atan((H / 2 - y0) / f) + math.atan((H / 2 - y1) / f)) / 2; R = pitch(math.degrees(a)); d = rays(W, H, fov, 0, W, y0, y1) @ R   # d @ R = R.T applied to every ray
        x, y = d[..., 0] / -d[..., 2], d[..., 1] / -d[..., 2]; t = 1.012 * max(np.abs(y).max(), np.abs(x).max() * ch / cw); ft = ch / 2 / t
        mx, my = (x * ft + cw / 2 - .5).astype(np.float32), (ch / 2 - y * ft - .5).astype(np.float32)
        w = np.ones(y1 - y0, np.float32); r = np.arange(over, dtype=np.float32)
        if i: w[:over] = (r + .5) / over
        if i < n - 1: w[-over:] = (over - r - .5) / over
        out.append(dict(pitch=math.degrees(a), fov=math.degrees(2 * math.atan(t)), rows=(y0, y1), mx=mx, my=my, w=w[:, None, None], density=ft / f))
    return out


def stitch(caps, L, W=1080, H=1920, over=OVER):
    """(picture, worst mean difference of two strips where they overlap). caps: one RGB array per strip of L."""
    import cv2
    acc = np.zeros((H, W, 3), np.float32); parts = []
    for im, t in zip(caps, L):
        q = cv2.remap(im, t['mx'], t['my'], cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE); parts.append(q); y0, y1 = t['rows']; acc[y0:y1] += q * t['w']
    soft = lambda q: cv2.resize(q, (q.shape[1] // 6, max(1, q.shape[0] // 6)), interpolation=cv2.INTER_AREA).astype(np.float32)          # thin hair and letters differ by half a pixel between two strips, a stale capture differs as a whole
    worst = max((float(np.abs(soft(a[-over:]) - soft(b[:over])).mean()) for a, b in zip(parts, parts[1:])), default=0.)
    return np.clip(acc + .5, 0, 255).astype(np.uint8), worst
