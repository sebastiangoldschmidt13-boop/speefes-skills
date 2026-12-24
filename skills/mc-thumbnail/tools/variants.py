"""Variants of one plan: other camera, light side, colour set and word place, drafts of all of them and one sheet to pick from.
Used by `mc_thumb.py variants plan.json OUT --n 6`. Every draft is its own run, so a graphics lock is taken once per picture (--wrap)."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import copy, json, math, os, random, shlex, subprocess, sys
from PIL import Image, ImageDraw, ImageFont

CAMERAS = ['low', 'shoulder', 'top', 'face', 'dutch', 'wide']
COLOURS = dict(base={}, cold=dict(shadows='#0c2a7a', lights='#bfe4ff', tint=1.0), warm=dict(shadows='#4a1c04', lights='#ffd28a', tint=1.0), violet=dict(shadows='#2c0a70', lights='#ffc6f0', tint=1.0), green=dict(shadows='#033c32', lights='#d8ffc8', tint=1.0), red=dict(shadows='#4a0410', lights='#ffd0c0', tint=1.0))
PLACES = [[.5, .15], [.29, .17], [.71, .17], [.3, .84], [.5, .84]]                  # never the lower right corner: the video length sits there


def subject(P):
    """(head of the hero, the figure or None, head of the far thing or None)."""
    F = P.get('front', {}).get('figures') or []; K = (P.get('back', {}).get('creatures') or []) + (P.get('front', {}).get('creatures') or []); f = F[0] if F else None; k = K[0] if K else None
    far = [k['at'][0], k['at'][1] - .4 * k.get('scale', 1), k['at'][2] + 3.0 * k.get('scale', 1)] if k else None
    head = [f['at'][0], f['at'][1], f['at'][2] + 1.7 * f.get('scale', 1)] if f else far or list(P['camera']['look'])
    return head, f, far


def faces_to(dx, dy): return round(math.degrees(math.atan2(dx, -dy)))              # a figure at turn 0 looks towards -y


def on_screen(P, point):
    """Where a point lands in the 16:9 picture: (x, y) from 0 to 1, or None behind the camera."""
    c = P['camera']; f = [c['look'][i] - c['at'][i] for i in range(3)]; n = math.hypot(*f) or 1.; f = [v / n for v in f]; m = math.hypot(f[0], f[1]) or 1.; r = [f[1] / m, -f[0] / m, 0.]
    u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]]; v = [point[i] - c['at'][i] for i in range(3)]; z = sum(v[i] * f[i] for i in range(3)); t = math.tan(math.radians(c.get('fov', 55)) / 2)
    if z <= .05: return None
    x = sum(v[i] * r[i] for i in range(3)) / z / (2 * t) * 16; y = -sum(v[i] * u[i] for i in range(3)) / z / (2 * t * 9 / 16) * 9; a = math.radians(c.get('roll', 0))
    return .5 + (x * math.cos(a) - y * math.sin(a)) / 16, .5 + (x * math.sin(a) + y * math.cos(a)) / 9


def keep_in_frame(P):
    """Turns the camera towards the hero until the head is well inside the picture, so no variant loses its subject."""
    head = subject(P)[0]; c = P['camera']
    for _ in range(40):
        q = on_screen(P, head)
        if q and .14 <= q[0] <= .86 and .14 <= q[1] <= .62: break
        c['look'] = [round(c['look'][i] * .88 + head[i] * .12, 3) for i in range(3)]
    return P


def camera(P, kind):
    """Moves the camera of a plan in place. kind: one of CAMERAS."""
    c = P['camera']; at, look = list(map(float, c['at'])), list(map(float, c['look'])); head, f, far = subject(P); d = math.dist(at, look) or 1.; hero = P.get('front', {}).get('figures') or []; main = hero[0] if hero else None
    if kind == 'low': z = max(.3, at[2] * .35 if at[2] > 0 else at[2] - 1.2); look[2] += (at[2] - z) * .25; at = [at[0], at[1] * .94, z]; c['fov'] = c.get('fov', 55) + 3
    elif kind == 'top': at = [at[0], at[1] * .86, at[2] + 2.4]; look[2] -= .5
    elif kind == 'dutch': c['roll'] = c.get('roll', 0) + (13 if c.get('roll', 0) <= 0 else -13); c['fov'] = c.get('fov', 55) - 2
    elif kind == 'wide': at = [at[0] + .25 * (head[0] - at[0]), look[1] - (look[1] - at[1]) * 1.18, at[2] + .3]; c['fov'] = c.get('fov', 55) + 9
    elif kind == 'shoulder' and main:
        aim = far or look; dx, dy = aim[0] - head[0], aim[1] - head[1]; n = math.hypot(dx, dy) or 1.; dx, dy = dx / n, dy / n; k = main.get('scale', 1)
        at = [head[0] - dx * 2.3 * k + dy * .95 * k, head[1] - dy * 2.3 * k - dx * .95 * k, head[2] + .55 * k]; look = [aim[0] * .75 + head[0] * .25 + dy * .2, aim[1] * .75 + head[1] * .25, (aim[2] * .7 + head[2] * .3) if far else head[2] - .45 * k]; main['turn'] = faces_to(dx, dy); c['fov'] = max(c.get('fov', 55), 58)
    elif kind == 'shoulder': at = [at[0] + 1.6, at[1] * .9, at[2] + .2]                      # no figure: a step to the side
    elif kind == 'face':
        t = far if P.get('mode') == 'horror' and far else head; back = [at[i] - t[i] for i in range(3)]; n = math.hypot(*back) or 1.; k = (main or {}).get('scale', 1) if t is head else 1.; r = 3.0 * k
        at = [t[i] + back[i] / n * r for i in range(3)]; look = [t[0] + (.55 if t[0] <= c['look'][0] else -.55) * k, t[1], t[2] - .2 * k]; c['fov'] = 42
        if main and t is head: main['turn'] = faces_to(at[0] - head[0], at[1] - head[1]) + (24 if head[0] <= look[0] else -24)
    c['at'], c['look'] = [round(v, 3) for v in at], [round(v, 3) for v in look]; return P


def mirror_light(P):
    """Every lamp to the other side of the hero, the torch cone with it."""
    x0 = subject(P)[0][0]
    for part in (P, P.get('back', {}), P.get('front', {})):
        for l in part.get('lights') or []:
            if 'at' in l: l['at'] = [round(2 * x0 - l['at'][0], 3), *l['at'][1:]]
    r = P.get('rim')
    if r and r.get('side') in ('left', 'right'): r['side'] = 'left' if r['side'] == 'right' else 'right'
    if P.get('backlight') and P['backlight'].get('second'): b = P['backlight']; b['colour'], b['second'] = b['second'], b['colour']
    if P.get('beam'): b = P['beam']; b['from'] = [round(1 - b['from'][0], 3), b['from'][1]]
    return P


def place_words(q, start, label):
    """The first word place, from start, that leaves every head free; smaller letters if none does, no words as the last step."""
    import mc_thumb
    W = q['words']; W.pop('align', None); H = W.get('height', .2); text = W['text']; two = text; parts = text.split(' ')
    if '|' not in text and len(parts) > 1: k = min(range(1, len(parts)), key=lambda n: abs(len(' '.join(parts[:n])) - len(' '.join(parts[n:])))); two = ' '.join(parts[:k]) + '|' + ' '.join(parts[k:])
    for k, t in [(k, t) for k in (1., .78, .6) for t in dict.fromkeys((text, two))]:    # one line first, then broken, then smaller
        for j in range(len(PLACES)):
            at = PLACES[(start + j) % len(PLACES)]; W['at'] = at; W['height'] = round(H * k, 3); W['text'] = t
            if not mc_thumb.in_corner(q) and all(s <= .03 for _, s in mc_thumb.cover(q)): label.append(f'words {int(at[0] * 100)}/{int(at[1] * 100)}'); return
    del q['words']; label.append('no words')


def plan_variants(P, n=6, seed=1, folder='.'):
    """n different plans with a short label each. The same seed gives the same plans."""
    R = random.Random(seed); cams = (CAMERAS[:] * (n // len(CAMERAS) + 1))[:n]; cols = list(COLOURS); first = cols.pop(0); R.shuffle(cols); cols = [first] + cols; out = []
    for i in range(n):
        q = copy.deepcopy(P); kind = cams[i]; colour = cols[(i + i // len(cols)) % len(cols)]; flip = (i + i // 2) % 2 == 1; label = [kind, 'light flipped' if flip else 'light as planned', colour]
        if q.get('back', {}).get('picture'):                                        # a finished back picture cannot turn: frame another part of it
            B = q['back']; B['zoom'] = dict(low=1.12, shoulder=1.3, top=1.18, face=1.55, dutch=1.2, wide=1.0)[kind]; B['shift'] = [[.5, .3], [.2, .5], [.5, .75], [.75, .45], [.35, .4], [.5, .5]][i % 6]
            if not os.path.isabs(B['picture']): B['picture'] = os.path.abspath(os.path.join(folder, B['picture'])).replace('\\', '/')
        keep_in_frame(camera(q, kind))
        if flip: mirror_light(q)
        if COLOURS[colour]: q.setdefault('grade', {}).update(COLOURS[colour])
        if q.get('words'): place_words(q, i + seed, label)
        for part in ('back', 'front'):                                              # own skin files stay reachable from the variant folder
            for f in (q.get(part) or {}).get('figures') or []:
                if str(f.get('skin', '@'))[0] != '@' and not os.path.isabs(f['skin']): f['skin'] = os.path.abspath(os.path.join(folder, f['skin'])).replace('\\', '/')
        out.append((', '.join(label), q))
    return out


def sheet(folder, labels, out):
    """One picture to pick from: every draft at 320 and at 168 wide with its numbers."""
    font = next((ImageFont.truetype(f, 15) for f in ('C:/Windows/Fonts/segoeui.ttf', 'C:/Windows/Fonts/arial.ttf') if os.path.exists(f)), ImageFont.load_default())
    cw, rh, cols = 530, 236, 2; o = Image.new('RGB', (cw * cols + 16, rh * ((len(labels) + 1) // cols) + 8), '#141414'); d = ImageDraw.Draw(o)
    for i, (name, label) in enumerate(labels):
        x, y = 12 + (i % cols) * cw, 8 + (i // cols) * rh; f = os.path.join(folder, name); pic = next((os.path.join(f, p) for p in ('draft.jpg', 'thumbnail.png') if os.path.exists(os.path.join(f, p))), None)
        d.text((x, y), f'{name}: {label}', font=font, fill='#ffffff')
        if not pic: d.text((x, y + 40), 'not rendered', font=font, fill='#ff6a5a'); continue
        im = Image.open(pic).convert('RGB'); o.paste(im.resize((320, 180), Image.LANCZOS), (x, y + 22)); o.paste(im.resize((168, 94), Image.LANCZOS), (x + 330, y + 22))
        try: N = json.load(open(os.path.join(f, 'numbers.json'), encoding='utf-8'))
        except (OSError, ValueError): N = {}
        for j, k in enumerate(('contrast', 'saturation', 'brightness', 'detail_168', 'figure_height')):
            if k in N: d.text((x + 330, y + 122 + j * 17), f'{k} {N[k]}', font=font, fill='#c8c8c8')
        if N.get('warnings'): d.text((x, y + 208), 'WARN: ' + '; '.join(N['warnings'])[:74], font=font, fill='#ffb04a')
    o.save(out, quality=92); return out


def variants(plan, out, n=6, seed=1, wrap=None, plans_only=False, sheet_only=False, check=None):
    """Writes OUT/v1/plan.json ... , renders each as a draft (own process), writes OUT/sheet.jpg and OUT/variants.json."""
    if not 2 <= n <= 24: raise ValueError('--n from 2 to 24')
    folder = os.path.dirname(os.path.abspath(plan)); P = json.load(open(plan, encoding='utf-8')); out = os.path.abspath(out); os.makedirs(out, exist_ok=True); labels = []
    for i, (label, q) in enumerate(plan_variants(P, n, seed, folder), 1):
        name = f'v{i}'; f = os.path.join(out, name); os.makedirs(f, exist_ok=True); labels.append((name, label)); p = os.path.join(f, 'plan.json')
        if not sheet_only: json.dump(q, open(p, 'w', encoding='utf-8'), indent=1, ensure_ascii=False)
        if check and any(x[0] == 'FAIL' for x in check(q, f)): raise ValueError(f'variant {name} does not pass check')
    json.dump(dict(plan=os.path.abspath(plan), seed=seed, variants=labels), open(os.path.join(out, 'variants.json'), 'w', encoding='utf-8'), indent=1)
    if plans_only: return labels
    if not sheet_only:
        tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'mc_thumb.py')
        for name, label in labels:
            f = os.path.join(out, name); [os.remove(os.path.join(f, x)) for x in ('draft.jpg', 'numbers.json') if os.path.exists(os.path.join(f, x))]
            cmd = (shlex.split(wrap) if wrap else []) + [sys.executable.replace('\\', '/'), tool.replace('\\', '/'), 'make', os.path.join(f, 'plan.json').replace('\\', '/'), f.replace('\\', '/')]
            r = subprocess.run(cmd, capture_output=True, text=True, errors='replace'); open(os.path.join(f, 'make.log'), 'w', encoding='utf-8').write(r.stdout + r.stderr); print(name, label, 'done' if r.returncode == 0 else f'stopped (exit {r.returncode})')
    sheet(out, labels, os.path.join(out, 'sheet.jpg')); return labels
