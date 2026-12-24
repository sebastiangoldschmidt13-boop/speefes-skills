"""Colour for moving pictures: OKLab/OKLCH ramps and mixes, text contrast, palette and transition checks, flash safety.

Commands: ramp, mix, contrast, check <colour-script.json>, flash <video> --ffmpeg PATH
Exit code 0: no FAIL. 1: a FAIL. 2: the input could not be read.
Sources: OKLab by B. Ottosson (2020); shortest hue arc from CSS Color 4; contrast and flash limits from WCAG 2.2
(1.4.3 and 2.3.1). Every other limit is a house value and says so.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, json, math, os, shutil, subprocess, sys

def rgb(h):
    h = h.strip().lstrip('#')
    if len(h) != 6: raise ValueError('colour must be #rrggbb, got '+h)
    return [int(h[i:i+2], 16)/255 for i in (0, 2, 4)]
def hexa(c): return '#'+''.join('%02x' % round(255*min(1, max(0, v))) for v in c)
def lin(v): return v/12.92 if v <= .04045 else ((v+.055)/1.055)**2.4
def gam(v): v = min(1, max(0, v)); return v*12.92 if v <= .0031308 else 1.055*v**(1/2.4)-.055
def cbrt(v): return math.copysign(abs(v)**(1/3), v)
def lab(h):
    r, g, b = map(lin, rgb(h))
    l, m, s = (cbrt(x) for x in (.4122214708*r+.5363325363*g+.0514459929*b, .2119034982*r+.6806995451*g+.1073969566*b, .0883024619*r+.2817188376*g+.6299787005*b))
    return [.2104542553*l+.7936177850*m-.0040720468*s, 1.9779984951*l-2.4285922050*m+.4505937099*s, .0259040371*l+.7827717662*m-.8086757660*s]
def raw(L):
    l, m, s = ((L[0]+a*L[1]+b*L[2])**3 for a, b in ((.3963377774, .2158037573), (-.1055613458, -.0638541728), (-.0894841775, -1.2914855480)))
    return [4.0767416621*l-3.3077115913*m+.2309699292*s, -1.2684380046*l+2.6097574011*m-.3413193965*s, -.0041960863*l-.7034186147*m+1.7076147010*s]
def lch(h): L, a, b = lab(h); return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360
def from_lch(L, C, h):
    """Chroma is reduced until the colour fits sRGB, so hue and lightness stay true."""
    for i in range(60):
        k = C*(1-i/60); r = raw([L, k*math.cos(math.radians(h)), k*math.sin(math.radians(h))])
        if all(-1e-4 <= v <= 1.0001 for v in r): break
    return hexa([gam(v) for v in r])
def hue_gap(a, b): return (b-a+180) % 360-180           # shortest arc
def mix(a, b, t, space='oklab'):
    """oklab: even fade, passes near grey for opposites. oklch: keeps the colour alive by turning the hue."""
    if space == 'oklab': A, B = lab(a), lab(b); return hexa([gam(v) for v in raw([x*(1-t)+y*t for x, y in zip(A, B)])])
    A, B = lch(a), lch(b)
    if A[1] < .02: A = (A[0], A[1], B[2])
    if B[1] < .02: B = (B[0], B[1], A[2])
    return from_lch(A[0]*(1-t)+B[0]*t, A[1]*(1-t)+B[1]*t, A[2]+hue_gap(A[2], B[2])*t)
def ramp(base, n=6, shift=28, lo=.16, hi=.96):
    """Cel-shading ramp: darks turn toward blue (264), lights toward yellow (95), by up to `shift` degrees."""
    L, C, h = lch(base); out = []
    for i in range(n):
        u = i/(n-1); d = u*2-1; to = 95 if d > 0 else 264
        g = hue_gap(h, to); out.append(from_lch(lo+(hi-lo)*u, C*(1-.45*abs(d)**1.6), h+max(-shift, min(shift, g))*abs(d)))
    return out
def lum(h): r, g, b = map(lin, rgb(h)); return .2126*r+.7152*g+.0722*b
def contrast(a, b): x, y = sorted((lum(a), lum(b)), reverse=True); return (x+.05)/(y+.05)
def deutan(h):
    """Rough red-green deficiency view (Vienot 1999 deuteranope matrix on linear RGB)."""
    r, g, b = map(lin, rgb(h)); return hexa([gam(.29275*r+.70725*g-.02298*b*0), gam(.29275*r+.70725*g), gam(-.02234*r+.02234*g+b)])
def dist(a, b): return math.dist(lab(a), lab(b))

def check(d):
    out = []; add = lambda lv, w, m: out.append((lv, w, m))
    sc = d.get('scenes', []); names = {s['name']: s for s in sc}
    if len(sc) < 2: add('FAIL', 'scenes', 'a colour script needs at least 2 scenes'); return out
    for s in sc:
        w = s['name']; bg = s['background']; bg = bg if isinstance(bg, list) else [bg]
        for t in s.get('text', []):
            need = 3 if t.get('large') else 4.5; edge = t.get('outline')
            v = min(contrast(edge, b) if edge and contrast(t['fill'], edge) >= need and contrast(t['fill'], b) < need else contrast(t['fill'], b) for b in bg)
            v = max(v, contrast(t['fill'], edge)) if edge and contrast(t['fill'], edge) >= need else v
            if v < need: add('FAIL', w, f"text {t['fill']} has {v:.1f}:1 on its worst background, needs {need}:1 (WCAG 1.4.3). Add a dark outline or change the fill")
        if s.get('subject'):
            g = min(dist(s['subject'], b) for b in bg); q = min(dist(deutan(s['subject']), deutan(b)) for b in bg)
            if g < .16: add('WARN', w, f'subject is close to the background (distance {g:.2f}, house minimum 0.16)')
            elif q < .10: add('WARN', w, 'subject and background look alike with red-green colour blindness: add a lightness difference')
    pay = next((i for i, s in enumerate(sc) if s.get('payoff')), None)
    if pay is None: add('WARN', 'scenes', 'no scene is marked payoff: true, so nothing says where the strongest colour belongs')
    else:
        C = [max(lch(b)[1] for b in (s['background'] if isinstance(s['background'], list) else [s['background']])) for s in sc]
        if any(c > C[pay]*1.05 for c in C[:pay]): add('WARN', sc[pay]['name'], 'an earlier scene is more saturated than the payoff: hold colour back (house rule)')
    hues = []
    for s in sc:
        for c in (s['background'] if isinstance(s['background'], list) else [s['background']])+([s['subject']] if s.get('subject') else []):
            L, Cc, h = lch(c)
            if Cc > .06 and not any(abs(hue_gap(h, x)) < 35 for x in hues): hues.append(h)
    if len(hues) > 4: add('WARN', 'palette', f'{len(hues)} hue families. People prefer 2 to 3 (O\'Donovan 2011): reuse a family')
    for t in d.get('transitions', []):
        a, b = names.get(t['from']), names.get(t['to']); w = f"{t['from']} > {t['to']}"
        if not a or not b: add('FAIL', w, 'transition names a scene that does not exist'); continue
        f = lambda s: s['background'][0] if isinstance(s['background'], list) else s['background']
        dl = abs(lch(f(a))[0]-lch(f(b))[0])
        if dl > .35 and t.get('intent') != 'hit': add('WARN', w, f'lightness jumps {dl:.2f}. Keep that for a hit (intent: "hit") or pass through a middle colour {mix(f(a), f(b), .5, "oklch")}')
        if t.get('bridge') and min(dist(t['bridge'], x) for x in (f(a), f(b), a.get('subject') or f(a), b.get('subject') or f(b))) > .22: add('WARN', w, 'the bridge colour belongs to neither scene, so the eye has nothing to follow')
    if d.get('flashes_per_second', 0) > 3: add('FAIL', 'flash', 'more than 3 flashes in one second (WCAG 2.3.1)')
    return out

def swings(frames, fps):
    """frames: list of flat luminance lists. Counts swings of 0.10 or more with the darker side under 0.80, over a quarter of the frame."""
    n = len(frames[0]); ext = list(frames[0]); d = [0]*n; ev = []
    for i, Y in enumerate(frames[1:], 1):
        up = dn = 0
        for k in range(n):
            y, e = Y[k], ext[k]
            if y-e >= .1 and e < .8: up += d[k] != 1; d[k] = 1; ext[k] = y
            elif e-y >= .1 and y < .8: dn += d[k] != -1; d[k] = -1; ext[k] = y
            elif d[k] == 1: ext[k] = max(e, y)
            elif d[k] == -1: ext[k] = min(e, y)
        ev += [i/fps]*((up >= n/4)+(dn >= n/4))
    worst = max((sum(1 for t in ev if a <= t < a+1) for a in ev), default=0); return ev, worst/2
def flash(path, ff):
    r = subprocess.run([ff, '-v', 'error', '-i', path, '-vf', 'fps=30,scale=18:32:flags=area', '-pix_fmt', 'rgb24', '-f', 'rawvideo', '-'], capture_output=True, timeout=120).stdout
    T = [lin(i/255) for i in range(256)]; z = 18*32*3
    if len(r) < 2*z: raise ValueError('no frames read from '+path)
    return swings([[.2126*T[r[j]]+.7152*T[r[j+1]]+.0722*T[r[j+2]] for j in range(o, o+z, 3)] for o in range(0, len(r)-z+1, z)], 30)

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True)
    q = s.add_parser('ramp'); q.add_argument('base'); q.add_argument('-n', type=int, default=6)
    q = s.add_parser('mix'); q.add_argument('a'); q.add_argument('b'); q.add_argument('-n', type=int, default=5); q.add_argument('--space', choices=['oklab', 'oklch'], default='oklch')
    q = s.add_parser('contrast'); q.add_argument('a'); q.add_argument('b')
    q = s.add_parser('check'); q.add_argument('file')
    q = s.add_parser('flash'); q.add_argument('file'); q.add_argument('--ffmpeg', default=os.environ.get('FFMPEG') or shutil.which('ffmpeg') or 'ffmpeg')
    a = p.parse_args(argv)
    try:
        if a.c == 'ramp': print(' '.join(ramp(a.base, a.n)))
        if a.c == 'mix': print(' '.join(mix(a.a, a.b, i/(a.n-1), a.space) for i in range(a.n)))
        if a.c == 'contrast': v = contrast(a.a, a.b); print(f'{v:.2f}:1', 'normal text ok' if v >= 4.5 else 'large text only' if v >= 3 else 'too low')
        if a.c == 'check':
            r = check(json.load(open(a.file, encoding='utf-8'))); [print(*x, sep=' | ') for x in r]
            f = sum(x[0] == 'FAIL' for x in r); print(f'{f} FAIL, {len(r)-f} WARN'); return int(f > 0)
        if a.c == 'flash':
            ev, w = flash(a.file, a.ffmpeg); print(f'large swings at {[round(t, 2) for t in ev]}; worst second: {w:g} flashes (limit 3)'); return int(w > 3)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e: print('cannot read input:', repr(e), file=sys.stderr); return 2
    return 0
if __name__ == '__main__': sys.exit(main())
