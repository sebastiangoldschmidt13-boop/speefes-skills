"""Swiss red, black and grey collage reel from a JSON plan: greyscale cut-out, flat red shape, micro print, giant word.

Commands: check plan.json | sheet plan.json out.png --at 0,1,2 | render plan.json out.mp4 --ffmpeg PATH
Shot keys: start end bg(grey|black|red) shape(circle|square|none) subject(pawn|king|column|vase|sphere|path.png)
small big giant label details[barcode grid orbit frame lines] move(in|left|right) transition(cut|fill|slide)
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read. Style limits come from one measured reel or are house values.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, json, math, os, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter
W, H = 1080, 1920; RED = (196, 0, 15); SUBJ = ('pawn', 'king', 'column', 'vase', 'sphere')
BG = ('grey', 'black', 'red'); TR = ('cut', 'fill', 'slide'); DET = ('barcode', 'grid', 'orbit', 'frame', 'lines')
FONTS = {'bold': ['C:/Windows/Fonts/segoeuib.ttf', 'C:/Windows/Fonts/arialbd.ttf'], 'light': ['C:/Windows/Fonts/segoeuil.ttf', 'C:/Windows/Fonts/arial.ttf'], 'black': ['C:/Windows/Fonts/seguibl.ttf', 'C:/Windows/Fonts/ariblk.ttf']}
@lru_cache(64)
def font(k, s): p = next((f for f in FONTS[k] if os.path.exists(f)), None); return ImageFont.truetype(p, s) if p else ImageFont.load_default(s)
def ease(x): x = min(1, max(0, x)); return 1-(1-x)**4
@lru_cache(4)
def ground(kind):
    y, x = np.mgrid[0:H, 0:W].astype(np.float32); d = np.hypot((x-W/2)/W, (y-H*.45)/H)*1.25
    g = {'grey': 226-150*np.clip(d, 0, 1)**1.7, 'black': 13-9*np.clip(d, 0, 1), 'red': None}[kind]
    n = np.random.default_rng(3).normal(0, 3.2 if kind != 'black' else 1.6, (H, W))
    a = np.stack([g+n]*3, -1) if g is not None else np.array(RED)*(1-.35*np.clip(d, 0, 1)[..., None]**2)+n[..., None]
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
def prof(k, u):
    """Radius of a turned object at height u (0 top, 1 bottom)."""
    s = lambda a, b, c, w=.02: b+(c-b)/(1+np.exp(-(u-a)/w)); ball = lambda c, r: np.sqrt(np.clip(r*r-((u-c)*1.0)**2, 0, None))
    if k == 'sphere': return ball(.5, .5)
    if k == 'pawn': return np.maximum.reduce([ball(.17, .17), np.where((u > .3) & (u < .345), .19, 0), np.where(u > .3, .085+.13*np.clip((u-.32)/.5, 0, 1)**2.2, 0), np.where(u > .82, s(.86, .2, .3, .012), 0)])
    if k == 'king': return np.maximum.reduce([np.where(u < .11, np.where((u > .035) & (u < .068), .055, .017), 0), np.where((u > .1) & (u < .27), .085+.075*(1-(u-.1)/.17), 0), np.where((u > .27) & (u < .3), .15, 0), np.where(u > .28, .075+.12*np.clip((u-.35)/.5, 0, 1)**2.2, 0), np.where(u > .85, s(.89, .19, .25, .01), 0)])
    if k == 'vase': return np.where(u < .06, .15, .07+.24*np.exp(-((u-.45)/.2)**2)+.05*np.exp(-((u-.05)/.06)**2)+np.where(u > .93, .06, 0))
    return np.where((u < .06) | (u > .93), .25, np.where((u < .1) | (u > .89), .215, .165))
@lru_cache(8)
def subject(k):
    if k not in SUBJ:
        im = Image.open(k).convert('RGBA'); al = im.getchannel('A'); im = im.crop(al.getbbox()); al = im.getchannel('A'); g = np.asarray(im.convert('L')).astype(float); lo, hi = np.percentile(g[np.asarray(al) > 20], (2, 98))
        g = np.clip((g-lo)/max(hi-lo, 1), 0, 1); g = Image.fromarray((255*g*g*(3-2*g)).astype(np.uint8)); return Image.merge('RGBA', (g, g, g, al))
    h = 1300; w = int(h*(1.02 if k == 'sphere' else .66)); u = np.linspace(0, 1, h); r = prof(k, u); R = r[:, None]*h; x = (np.arange(w)-w/2)[None]
    nx = np.where(R > 0, x/np.maximum(R, 1), 9); inside = np.abs(nx) <= 1; nz = np.sqrt(np.clip(1-nx**2, 0, 1)); sl = np.gradient(np.convolve(np.pad(r, 4, 'edge'), np.ones(9)/9, 'valid'), u)[:, None]; k0 = 1/np.sqrt(1+sl**2)
    if k == 'column': f = np.arcsin(np.clip(nx, -1, 1))*9; nx = np.where((u[:, None] > .1) & (u[:, None] < .89), nx+.32*np.sin(f*2), nx)
    L = np.clip(-nx*k0*.62-sl*k0*-.38*-1+nz*k0*.42, 0, 1); spec = np.clip(-nx*k0*.5-sl*k0*.45+nz*k0*.74, 0, 1)**26; rim = np.clip(nx, 0, 1)**7*.35
    n = np.random.default_rng(5).normal(0, .022, (h, w)); g = np.clip(.05+.8*L**.95+.55*spec+rim+n, 0, 1); al = Image.fromarray((inside*255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(.8)); g = Image.fromarray((g*255).astype(np.uint8))
    return Image.merge('RGBA', (g, g, g, al))
def tracked(d, x, y, s, f, fill, tr=-.045, anchor='l'):
    adv = [f.getlength(c)+f.size*tr for c in s]; x = x-(sum(adv)/2 if anchor == 'm' else 0)
    for c, a in zip(s, adv): d.text((x, y), c, font=f, fill=fill); x += a
def fit(s, k, size, maxw, tr=-.045):
    while size > 20 and font(k, size).getlength(s)+size*tr*len(s) > maxw: size -= 4
    return font(k, size)
def details(im, s, t, ink):
    d = ImageDraw.Draw(im); D = s.get('details', []); a = min(1, t/.25)
    if 'frame' in D:
        for x, y, sx, sy in ((150, 300, 1, 1), (930, 300, -1, 1), (150, 1230, 1, -1), (930, 1230, -1, -1)): q = int(54*ease(t/.3)); d.line((x, y, x+sx*q, y), fill=ink, width=3); d.line((x, y, x, y+sy*q), fill=ink, width=3)
    if 'orbit' in D:
        for i in range(72):
            q = i/72*math.tau+t*.25; x, y = 540+455*math.cos(q), 800+455*math.sin(q); r = 3.2 if i % 6 else 7
            if i/72 < a: d.ellipse((x-r, y-r, x+r, y+r), fill=ink)
    if 'grid' in D:
        for i in range(7): d.line((180+i*120, 330, 180+i*120, 1200), fill=tuple((np.array(ink)*.25+np.array(im.getpixel((20, 700)))*.75).astype(int)), width=1)
    if 'lines' in D: x = int(720*ease(t/.4)); d.line((150, 1262, 150+x, 1262), fill=ink, width=2)
    if 'barcode' in D:
        g = np.random.default_rng(11); x = 150
        while x < 330: w = int(g.integers(2, 8)); d.rectangle((x, 318, x+w-1, 372), fill=ink); x += w+int(g.integers(3, 8))
    if s.get('label'): tracked(d, 150, 382, s['label'].upper(), font('bold', 21), ink, .12)
def draw(s, t):
    """One shot at local time t. Fast settle, then slow push."""
    dur = s['end']-s['start']; k = ease(t/.35); drift = t/dur; mv = s.get('move', 'in'); im = ground(s.get('bg', 'grey')).copy(); dark = s.get('bg', 'grey') != 'grey'; ink = (238, 236, 232) if dark else (18, 18, 20)
    z = (1.14-.14*k)*(1+.045*drift); ox = {'in': 0, 'left': 170, 'right': -170}[mv]*(1-k)+{'in': 0, 'left': 26, 'right': -26}[mv]*(.5-drift)
    if s.get('giant'):
        f = font('black', 560); w = int(f.getlength(s['giant'])); L = Image.new('L', (w+80, 720), 0); ImageDraw.Draw(L).text((40, 0), s['giant'], font=f, fill=255); L = L.filter(ImageFilter.GaussianBlur(9)); col = (60, 60, 62) if dark else (120, 118, 118)
        im.paste(Image.new('RGB', L.size, col), (int(-60-(w-W+200)*(.15+.3*drift)), 1130), L.point(lambda v: int(v*.8)))
    d = ImageDraw.Draw(im); r = 330*z*(.7+.3*k); cx, cy = 540+ox*.5, 790
    red = RED if s.get('bg') != 'red' else (14, 14, 15)
    if s.get('shape', 'circle') == 'circle': d.ellipse((cx-r, cy-r, cx+r, cy+r), fill=red)
    elif s.get('shape') == 'square': d.rectangle((cx-r*.88, cy-r*.88, cx+r*.88, cy+r*.88), fill=red)
    details(im, s, t, ink)
    if s.get('subject'):
        o = subject(s['subject']); h = int(s.get('size', 860)*z); w = int(o.width*h/o.height); o = o.resize((w, h), Image.LANCZOS); x, y = int(540+ox-w/2), int(s.get('y', 830)-h/2)
        sh = Image.new('L', (w+160, h+160), 0); sh.paste(o.getchannel('A'), (80, 80)); sh = sh.resize((sh.width//4, sh.height//4)).filter(ImageFilter.GaussianBlur(8)).resize(sh.size); im.paste((0, 0, 0), (x-80+34, y-80+40), sh.point(lambda v: int(v*.5))); im.paste(o.convert('RGB'), (x, y), o.getchannel('A'))
    d = ImageDraw.Draw(im); base = np.array(im.getpixel((540, 1240)), float); y = s.get('text_y', 1010); n = 0
    for key, kind, size in (('small', 'light', 74), ('big', 'bold', 168)):
        if not s.get(key): continue
        f = fit(s[key], kind, size, 700); x = 150
        if not dark:                                              # light ground: a black print strip keeps the words at full contrast
            q = ease((t-.04-n*.09)/.16); wd = sum(f.getlength(c)-f.size*.045 for c in s[key].replace(' ', ''))+s[key].count(' ')*f.size*.24
            if q > 0: ImageDraw.Draw(im).rectangle((130, y+f.size*.2, 130+(wd+44)*q, y+f.size*(1.36 if key == 'big' else 1.3)), fill=(14, 14, 15))
        for w in s[key].split(' '):
            q = min(1, max(0, (t-.1-n*.09)/.14)); n += 1
            if q > 0:
                L = Image.new('L', (int(f.getlength(w))+40, int(f.size*1.5)), 0); tracked(ImageDraw.Draw(L), 10, 0, w, f, 255); sd = L.filter(ImageFilter.GaussianBlur(10)); im.paste((0, 0, 0), (int(x-10), int(y)), sd.point(lambda v: int(v*.55*q)))
                c = (244, 242, 238); im.paste(tuple(int(130*(1-q)+v*q) for v in c), (int(x-10), int(y)), L.point(lambda v: int(v*q)))
            x += f.getlength(w)+len(w)*f.size*-.045+f.size*.24
        y += f.size*1.16
    return im
def frame(P, i):
    t = i/P.get('fps', 30)+1e-6; S = P['shots']; k = next((j for j, s in enumerate(S) if s['start'] <= t < s['end']), len(S)-1); s = S[k]; im = draw(s, t-s['start']); left = s['end']-t; nx = S[k+1] if k+1 < len(S) else None
    if nx and nx.get('transition') == 'fill' and left < .2:                 # the red shape grows until it is the next scene's ground
        r = 330+1150*(1-left/.2)**2; c = {'red': RED, 'black': (13, 13, 13), 'grey': RED}[nx.get('bg', 'grey')]; ImageDraw.Draw(im).ellipse((540-r, 790-r, 540+r, 790+r), fill=c)
    if s.get('transition') == 'slide' and t-s['start'] < .13 and k:
        q = ease((t-s['start'])/.13); pv = draw(S[k-1], S[k-1]['end']-S[k-1]['start']); o = Image.new('RGB', (W, H)); y = int(H*(1-q)); o.paste(pv, (0, y-H)); o.paste(im, (0, y)); im = o.filter(ImageFilter.BoxBlur((0, int(40*(1-q))))) if q < .98 else im
    return im
def check(P):
    out = []; add = lambda lv, w, m: out.append((lv, w, m)); t = 0; reds = 0
    if not P.get('shots'): return [('FAIL', 'plan', 'no shots')]
    for i, s in enumerate(P['shots']):
        w = f'shot {i+1}'; L = s['end']-s['start']; n = len((s.get('small', '')+' '+s.get('big', '')).split())
        if abs(s['start']-t) > .02: add('FAIL', w, f"starts at {s['start']}, the shot before ends at {t}")
        t = s['end']
        for k, v in (('bg', BG), ('shape', ('circle', 'square', 'none')), ('move', ('in', 'left', 'right')), ('transition', TR)):
            if k in s and s[k] not in v: add('FAIL', w, f'{k} must be one of {", ".join(v)}')
        if set(s.get('details', []))-set(DET): add('FAIL', w, 'unknown detail, use '+', '.join(DET))
        if s.get('subject') and s['subject'] not in SUBJ and not os.path.exists(s['subject']): add('FAIL', w, 'subject image not found: '+s['subject'])
        if n and L < n/3+.1: add('FAIL', w, f'{n} words need {n/3+.1:.1f} s, the shot is {L:.1f} s')
        if not 1 <= L <= 3.4: add('WARN', w, f'{L:.1f} s long. The measured reel held shots 1.3 to 3 s')
        if len(s.get('big', '')) > 14: add('WARN', w, 'big line is over 14 letters and will shrink')
        if len(s.get('details', [])) > 3: add('WARN', w, 'more than 3 print details fight the subject')
        if i and s.get('bg', 'grey') == P['shots'][i-1].get('bg', 'grey'): add('WARN', w, 'same ground as the shot before. Alternate grey and black')
        reds += s.get('bg') == 'red'
        if s.get('bg') == 'red' and i+1 < len(P['shots']) and P['shots'][i+1].get('bg') == 'red': add('FAIL', w, 'two red grounds in a row')
    if reds > 1: add('WARN', 'colour', 'a full red ground is the payoff colour: use it once')
    if P['shots'][-1].get('bg') != 'black': add('WARN', 'ending', 'the style ends on a wordmark over black')
    return out
_P = {}
def job(a): p, i = a; _P.setdefault(p, json.load(open(p, encoding='utf-8'))); return frame(_P[p], i)
def raw(a): return job(a).tobytes()
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='c', required=True); q.add_parser('check').add_argument('plan')
    s = q.add_parser('sheet'); s.add_argument('plan'); s.add_argument('out'); s.add_argument('--at', required=True); s.add_argument('--cols', type=int, default=6)
    s = q.add_parser('render'); s.add_argument('plan'); s.add_argument('out'); s.add_argument('--ffmpeg', default='ffmpeg'); s.add_argument('--workers', type=int, default=max(1, min(12, (os.cpu_count() or 2)-4)))
    a = p.parse_args(argv)
    try:
        P = json.load(open(a.plan, encoding='utf-8')); r = check(P); f = sum(x[0] == 'FAIL' for x in r)
        if a.c == 'check' or f: [print(*x, sep=' | ') for x in r]; print(f'{f} FAIL, {len(r)-f} WARN'); return int(f > 0)
        fps = P.get('fps', 30)
        if a.c == 'sheet':
            ts = [(a.plan, int(float(t)*fps)) for t in a.at.split(',')]
            with ProcessPoolExecutor(min(10, len(ts))) as ex: fr = [x.resize((270, 480), Image.LANCZOS) for x in ex.map(job, ts)]
            o = Image.new('RGB', (a.cols*274, -(-len(fr)//a.cols)*484)); [o.paste(x, (i % a.cols*274, i//a.cols*484)) for i, x in enumerate(fr)]; o.save(a.out)
        else:
            n = round(P['shots'][-1]['end']*fps); X = subprocess.Popen([a.ffmpeg, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(fps), '-i', '-', '-an', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'medium', '-crf', '17', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', a.out], stdin=subprocess.PIPE)
            with ProcessPoolExecutor(a.workers) as ex:
                for b in ex.map(raw, ((a.plan, i) for i in range(n)), chunksize=4): X.stdin.write(b)
            X.stdin.close()
            if X.wait(timeout=60): raise OSError('ffmpeg failed')
        print('wrote', a.out); return 0
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e: print('cannot read or write:', repr(e), file=sys.stderr); return 2
if __name__ == '__main__': sys.exit(main())
