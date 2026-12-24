"""Pick a video style by purpose, and compare your render with a reference video, round after round.

Commands: list [--cat music|explainer|product|support]        the styles in this pack, by category
          pick "<what the video is for>"                      the best fitting styles, with the command to type
          sheet REF MINE out.png --ffmpeg PATH [--n 8] [--ref-at 1,2 --mine-at 1,2]   reference row over your row
          score REF MINE --ffmpeg PATH [--log rounds.md]      measured gaps, biggest first
Exit code 0: ran (score: closeness at or above --pass, default 0). 1: below --pass. 2: input could not be read.
The closeness number is a house value for tracking rounds. It measures look and pace, not quality.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, datetime, json, pathlib, re, subprocess, sys
import numpy as np

STYLES = json.loads((pathlib.Path(__file__).resolve().parent / 'styles.json').read_text(encoding='utf-8'))
SW, SH = 64, 64


def listing(cat=None):
    return [s for s in STYLES if not cat or s['category'] == cat]


def pick(text):
    words = set(re.findall(r'[a-z0-9]+', text.lower()))
    out = []
    for s in STYLES:
        hit = [k for k in s['keys'] if all(w in words or any(x.startswith(w) and len(w) > 3 and len(x) - len(w) <= 3 for x in words) for w in k.split())]
        if hit:
            out.append((sum((1 + k.count(' ')) * (3 if sum(k in q['keys'] for q in STYLES) == 1 else 1) for k in hit), s, hit))   # a key only one style has counts three times
    return sorted(out, key=lambda r: -r[0])


def probe(ff, path):
    e = subprocess.run([ff, '-hide_banner', '-i', str(path)], capture_output=True, text=True, encoding='utf-8', errors='replace').stderr
    v, d = re.search(r'Video:.*?(\d{3,5})x(\d{3,5})', e), re.search(r'Duration: (\d+):(\d+):([\d.]+)', e)
    if not v or not d:
        raise ValueError(f'cannot read video {path}')
    f = re.search(r'([\d.]+) fps', e)
    return int(v[1]), int(v[2]), int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]), float(f[1]) if f else 0.0


def frames(ff, path, fps=10):
    r = subprocess.run([ff, '-v', 'error', '-i', str(path), '-vf', f'fps={fps},scale={SW}:{SH}:flags=area', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'], capture_output=True, timeout=110)
    a = np.frombuffer(r.stdout, np.uint8)
    if a.size < SW * SH * 3:
        raise ValueError(f'no frames in {path}')
    return a[:a.size // (SW * SH * 3) * SW * SH * 3].reshape(-1, SH, SW, 3)


def oklab(rgb):
    c = np.asarray(rgb, float) / 255
    c = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    m = c @ np.array([[.4122214708, .2119034982, .0883024619], [.5363325363, .6806995451, .2817188376], [.0514459929, .1073969566, .6299787005]])
    m = np.cbrt(m)
    return m @ np.array([[.2104542553, 1.9779984951, .0259040371], [.7936177850, -2.4285922050, .7827717662], [-.0040720468, .4505937099, -.8086757660]])


def palette(a, k=8):
    from PIL import Image
    q = Image.fromarray(a[::max(1, len(a) // 60)].reshape(-1, SW, 3)).quantize(k)
    p, n = q.getpalette(), q.width * q.height
    return [(tuple(p[i * 3:i * 3 + 3]), c / n) for c, i in sorted(q.getcolors(), reverse=True)]


def palette_gap(p, q):
    """Weighted distance from each colour to its nearest one on the other side, both ways."""
    A, B = oklab([c for c, _ in p]), oklab([c for c, _ in q])
    d = np.linalg.norm(A[:, None] - B[None], axis=2)
    return float((d.min(1) * [w for _, w in p]).sum() + (d.min(0) * [w for _, w in q]).sum()) / 2


def measure(a, fps=10):
    f = a.astype(float)
    d = np.abs(np.diff(f, axis=0)).mean((1, 2, 3)) if len(f) > 1 else np.zeros(1)
    lab = oklab(a[::2])
    L, C = lab[..., 0], np.hypot(lab[..., 1], lab[..., 2])
    g = f.mean(3)
    edge = (np.abs(np.diff(g, axis=1)).mean() + np.abs(np.diff(g, axis=2)).mean()) / 2
    big = [i for i in range(len(d)) if d[i] > max(18, 3 * np.median(d)) and d[i] == d[max(0, i - 2):i + 3].max()]
    return {'brightness': float(L.mean()), 'colour strength': float(C.mean()), 'contrast in frame': float(L.std((1, 2)).mean()),
            'light changes between scenes': float(L.mean((1, 2)).std()), 'motion (median change)': float(np.median(d)),
            'still share': float((d < .35).mean()), 'big changes per 10 s': len(big) / (len(a) / fps) * 10, 'detail': float(edge)}


SCALE = {'brightness': .25, 'colour strength': .08, 'contrast in frame': .12, 'light changes between scenes': .15,
         'motion (median change)': 4.0, 'still share': .3, 'big changes per 10 s': 5.0, 'detail': 5.0}
HINT = {'brightness': ('darken the grounds', 'lighten the grounds'), 'colour strength': ('mute the colours', 'use stronger colour'),
        'contrast in frame': ('soften the vignette and blacks', 'add dark corners, shadows or a brighter subject'),
        'light changes between scenes': ('keep scenes closer in lightness', 'alternate light and dark grounds'),
        'motion (median change)': ('slow the drift', 'keep the camera or an object moving in every shot'),
        'still share': ('let shots hold less rigidly', 'allow a short hold after each hit'),
        'big changes per 10 s': ('cut less often', 'add cuts or fills on the beat'), 'detail': ('remove small parts', 'add texture, small print or props')}


def compare(ref, mine):
    m, n = measure(ref), measure(mine)
    rows = []
    for k, sc in SCALE.items():
        gap = (n[k] - m[k]) / sc
        h = HINT[k][0 if gap > 0 else 1]
        if k == 'still share':
            h = HINT[k][0 if gap > 0 else 1]
        rows.append((k, m[k], n[k], abs(gap), h if abs(gap) > .35 else 'close enough'))
    pg = palette_gap(palette(ref), palette(mine))
    rows.append(('palette distance', 0.0, pg, pg / .12, 'move the main colours toward the reference' if pg / .12 > .5 else 'close enough'))
    close = 100 * float(np.mean([max(0, 1 - min(r[3], 2) / 2) for r in rows]))
    return sorted(rows, key=lambda r: -r[3]), close


def sheet(ff, ref, mine, out, n=8, ra=None, ma=None):
    from PIL import Image, ImageDraw
    import io
    rows = []
    for path, at in ((ref, ra), (mine, ma)):
        w, h, d, _ = probe(ff, path)
        at = at or [d * (i + .5) / n for i in range(n)]
        cell = (int(300 * min(1, w / h * .75)) if h > w else 300)
        r = []
        for t in at:
            b = subprocess.run([ff, '-v', 'error', '-ss', f'{min(t, max(0, d - .06)):.3f}', '-i', str(path), '-frames:v', '1', '-vf', f'scale={cell}:-2', '-f', 'image2pipe', '-c:v', 'png', '-'], capture_output=True, timeout=30).stdout
            im = Image.open(io.BytesIO(b)).convert('RGB') if b else Image.new('RGB', (cell, cell * h // w))
            ImageDraw.Draw(im).text((5, 3), f'{t:.1f}s', fill=(255, 60, 60))
            r.append(im)
        rows.append(r)
    W = max(sum(i.width + 4 for i in r) for r in rows)
    H = sum(max(i.height for i in r) + 18 for r in rows)
    S, y = Image.new('RGB', (W, H), (24, 24, 24)), 0
    for name, r in zip(('REFERENCE', 'MINE'), rows):
        ImageDraw.Draw(S).text((4, y + 3), name, fill=(255, 255, 255)); y += 16; x = 0
        for i in r:
            S.paste(i, (x, y)); x += i.width + 4
        y += max(i.height for i in r) + 2
    S.save(out)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest='cmd', required=True)
    c = s.add_parser('list'); c.add_argument('--cat')
    c = s.add_parser('pick'); c.add_argument('text')
    for name in ('sheet', 'score'):
        c = s.add_parser(name); c.add_argument('ref'); c.add_argument('mine')
        if name == 'sheet':
            c.add_argument('out'); c.add_argument('--n', type=int, default=8); c.add_argument('--ref-at'); c.add_argument('--mine-at')
        else:
            c.add_argument('--log'); c.add_argument('--pass', dest='need', type=float, default=0)
        c.add_argument('--ffmpeg', default='ffmpeg')
    a = p.parse_args(argv)
    if a.cmd == 'list':
        for r in listing(a.cat):
            print(f"{r['category']:<18} /{r['name']:<24} {r['look']}")
        return 0
    if a.cmd == 'pick':
        r = pick(a.text)
        for n, st, hit in r[:3]:
            print(f"/{st['name']} ({st['category']}): {st['look']} [matched: {', '.join(hit)}]")
        if not r:
            print('No clear match. Ask the owner: a song, an explanation, or a product? Then: list --cat music|explainer|product|"behind the scenes"')
        return 0
    try:
        if a.cmd == 'sheet':
            f = lambda v: [float(x) for x in v.split(',')] if v else None
            sheet(a.ffmpeg, a.ref, a.mine, a.out, a.n, f(a.ref_at), f(a.mine_at)); print('wrote', a.out); return 0
        rows, close = compare(frames(a.ffmpeg, a.ref), frames(a.ffmpeg, a.mine))
    except (ValueError, OSError, subprocess.TimeoutExpired) as e:
        print('ERROR', e); return 2
    out = [f'{k:<30} ref {x:6.2f}  mine {y:6.2f}  gap {g:4.1f}  {h}' for k, x, y, g, h in rows]
    print('\n'.join(out)); print(f'closeness {close:.0f} of 100 (house measure of look and pace)')
    if a.log:
        with open(a.log, 'a', encoding='utf-8') as fh:
            fh.write(f"\n## {datetime.datetime.now():%Y-%m-%d %H:%M} | closeness {close:.0f}\n" + '\n'.join('- ' + x for x in out[:4]) + '\n')
    return 0 if close >= a.need else 1


if __name__ == '__main__':
    sys.exit(main())
