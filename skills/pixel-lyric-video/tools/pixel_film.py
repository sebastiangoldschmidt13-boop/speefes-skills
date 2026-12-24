"""Preview, render, mux and check a pixel lyric film made with pixelkit.

A film is a Python file with frame(i) -> 384x216x3 floats, plus FPS and DUR. See examples/five_chains.py.
Commands: check cards.json                                    word cards: width, reading time, beat grid, colours
          sheet film.py out.png --at 0,1.5,3 [--cols 8] [--zoom 1]
          render film.py out.mp4 --ffmpeg PATH                silent 1080x1920 picture
          mux picture.mp4 audio out.mp4 --ffmpeg PATH [--start S] [--lead L] [--sfx stem.wav --sfx-gain 0.35]
Exit code 0: no FAIL. 1: a FAIL. 2: input could not be read. Limits marked house are starting values.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, importlib.util, json, os, re, subprocess, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pixelkit as K
_film = {}
def film(path):
    if path not in _film:
        s = importlib.util.spec_from_file_location('film', path); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); _film[path] = m
    return _film[path]
def shot(a): p, i = a; return (np.clip(film(p).frame(i), 0, 1)*255+.5).astype(np.uint8)

def check(d):
    out = []; add = lambda lv, w, m: out.append((lv, w, m)); ck = K.Clock(d['bpm'], d.get('pickup', 0))
    if len(d.get('palette', [])) > 16: add('WARN', 'palette', f"{len(d['palette'])} colours, house maximum 16 per scene")
    cards = d['cards']
    for c in cards:
        w = c['words']; s = c['at']; e = c['until']; at = lambda q: ck.at(q[0], q[1]) if isinstance(q, list) else q
        t0, t1 = at(s), at(e); n = len(w.split())
        if t1-t0+.01 < n/3: add('FAIL', w, f'on screen {t1-t0:.2f} s, needs {n/3:.2f} s (3 words a second, house)')
        px = K.word_mask(w, c.get('size', 36), 1, c.get('tilt', -4)).shape[1]
        if px > 146: add('WARN', w, f'{px} px wide at this size. It will be shrunk to 146 px, the safe width for all three platforms')
        if n > 3: add('WARN', w, f'{n} words on one line. This style pops 1 to 3 at a time')
        b = (t0-ck.at(1, 1))/ck.b
        if t0 > 0 and abs(b*2-round(b*2)) > .08: add('FAIL', w, f'lands off the half-beat grid at {t0:.2f} s')
    if not any((c['at'] if not isinstance(c['at'], list) else 1) == 0 for c in cards): add('WARN', 'hook', 'no card on frame 1')
    keys = [c for c in cards if c.get('key')]
    if cards and not keys: add('WARN', 'key word', 'no key word is marked. One per phrase takes the accent colour and the larger size')
    if len(keys) > len(cards)*.6: add('WARN', 'key word', 'most cards are key words, so none of them stands out')
    return out

def pad(fr, cols, zoom=1):
    r = -(-len(fr)//cols); h, w = fr[0].shape[:2]; o = np.zeros((r*(h+4), cols*(w+4), 3), np.uint8)
    for i, a in enumerate(fr): y, x = i//cols*(h+4), i % cols*(w+4); o[y:y+h, x:x+w] = a
    return Image.fromarray(o.repeat(zoom, 0).repeat(zoom, 1))
def ff(cmd, **k):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=110, **k)
    if r.returncode: raise OSError(r.stderr[-400:])
    return r.stderr
def mux(ffm, pic, aud, out, start=0, lead=0, sfx=None, gain=.35):
    """Two-pass loudness to -14 LUFS, -1.5 dBTP (house). lead: seconds of picture before the song's bar 1."""
    ins = ['-ss', f'{max(0, start-lead):.3f}', '-i', aud]; g = '[0:a]aresample=48000,'
    if sfx: ins += ['-i', sfx]; g = f'[0:a]aresample=48000[x];[1:a]aresample=48000,volume={gain}[y];[x][y]amix=inputs=2:normalize=0:duration=shortest,'
    dur = float(re.search(r'Duration: (\d+):(\d+):([\d.]+)', subprocess.run([ffm, '-hide_banner', '-i', pic], capture_output=True, text=True).stderr).group(3)); lim = ['-t', str(dur)]
    base = 'loudnorm=I=-14:TP=-1.5:LRA=11'
    m = json.loads(re.search(r'\{[^{}]*input_i[^{}]*\}', ff([ffm, '-hide_banner', *ins, '-filter_complex', g+base+':print_format=json[o]', '-map', '[o]', *lim, '-f', 'null', '-']), re.S).group())
    g += base+f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:offset={m['target_offset']},aresample=48000[o]"
    tmp = out+'.wav'; ff([ffm, '-v', 'error', '-y', *ins, '-filter_complex', g, '-map', '[o]', *lim, '-c:a', 'pcm_s16le', tmp])
    ff([ffm, '-v', 'error', '-y', '-i', pic, '-i', tmp, '-c:v', 'copy', '-c:a', 'aac', '-b:a', '256k', *lim, '-movflags', '+faststart', out]); os.remove(tmp)

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='c', required=True)
    q.add_parser('check').add_argument('file')
    s = q.add_parser('sheet'); s.add_argument('film'); s.add_argument('out'); s.add_argument('--at', required=True); s.add_argument('--cols', type=int, default=8); s.add_argument('--zoom', type=int, default=1)
    s = q.add_parser('render'); s.add_argument('film'); s.add_argument('out'); s.add_argument('--ffmpeg', default='ffmpeg'); s.add_argument('--workers', type=int, default=max(1, min(14, (os.cpu_count() or 2)-4)))
    s = q.add_parser('mux'); s.add_argument('picture'); s.add_argument('audio'); s.add_argument('out'); s.add_argument('--ffmpeg', default='ffmpeg'); s.add_argument('--start', type=float, default=0); s.add_argument('--lead', type=float, default=0); s.add_argument('--sfx'); s.add_argument('--sfx-gain', type=float, default=.35)
    a = p.parse_args(argv)
    try:
        if a.c == 'check':
            r = check(json.load(open(a.file, encoding='utf-8'))); [print(*x, sep=' | ') for x in r]; f = sum(x[0] == 'FAIL' for x in r); print(f'{f} FAIL, {len(r)-f} WARN'); return int(f > 0)
        if a.c == 'mux': mux(a.ffmpeg, a.picture, a.audio, a.out, a.start, a.lead, a.sfx, a.sfx_gain); print('wrote', a.out); return 0
        F = film(a.film)
        if a.c == 'sheet':
            ts = [(a.film, int(round(float(t)*F.FPS))) for t in a.at.split(',')]
            with ProcessPoolExecutor(min(12, len(ts))) as ex: pad(list(ex.map(shot, ts)), a.cols, a.zoom).save(a.out)
        if a.c == 'render':
            P = subprocess.Popen([a.ffmpeg, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{K.W}x{K.H}', '-r', str(F.FPS), '-i', '-', '-an', '-vf', 'scale=1080:1920:flags=neighbor:out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'medium', '-crf', '15', '-maxrate', '18M', '-bufsize', '24M', '-g', str(F.FPS*2), '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', a.out], stdin=subprocess.PIPE)
            with ProcessPoolExecutor(a.workers) as ex:
                for f in ex.map(shot, ((a.film, i) for i in range(int(F.DUR*F.FPS))), chunksize=6): P.stdin.write(f.tobytes())
            P.stdin.close()
            if P.wait(timeout=60): raise OSError('ffmpeg failed')
        print('wrote', a.out); return 0
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as e: print('cannot read or write:', repr(e), file=sys.stderr); return 2
if __name__ == '__main__': sys.exit(main())
