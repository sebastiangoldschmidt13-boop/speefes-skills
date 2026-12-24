"""Last step in real image software: opens the layered PSD of a finished picture in EffectCraft (no window) and adds
editable layers for dodge and burn, levels, colour balance, glow and sharpening.

  python finish_app.py RESULT_FOLDER [--look clean|cold|warm|horror] [--app PATH]

RESULT_FOLDER holds thumbnail.psd from mc_thumb.py make --go. Written next to it: thumbnail-app.png (2560x1440),
thumbnail-app.jpg (1280x720), thumbnail-app.psd (layers, saved by the app), app/finish.ecproj and app/report.json
(the layer names the app found in the PSD: the proof that it opened it). Exit: 0 done, 2 problem, 3 no app found.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, os, shutil, subprocess, sys
import numpy as np
from PIL import Image

# gamma, black, white | shadows rgb, lights rgb (-100..100) | glow threshold %, radius px, strength | sharpen % | dodge, burn
LOOKS = dict(
    clean=dict(levels=(1.0, .008, 1.0), shadows=(-2, 0, 4), lights=(3, 1, -2), glow=(92, 14, .06), sharpen=28, dodge=.05, burn=.12),
    cold=dict(levels=(.99, .012, 1.0), shadows=(-6, 0, 8), lights=(-2, 1, 3), glow=(90, 18, .08), sharpen=28, dodge=.06, burn=.15),
    warm=dict(levels=(.99, .01, 1.0), shadows=(-2, -1, 3), lights=(5, 2, -4), glow=(92, 16, .07), sharpen=28, dodge=.05, burn=.12),
    horror=dict(levels=(1.03, .01, .95), shadows=(-6, 1, 9), lights=(6, -1, -2), glow=(74, 28, .22), sharpen=40, dodge=.14, burn=.18))


def find_app(path=None):
    L = [path, os.environ.get('EFFECTCRAFT_CLI'), shutil.which('effectcraft-cli'), r'C:\Program Files\EffectCraft\effectcraft-cli.exe']
    return next((x for x in L if x and os.path.exists(x)), None)


def dodge_burn(w, h, subject, dodge, burn, out):
    """A grey picture for a soft light layer: lighter round the subject (dodge), darker towards the corners (burn). 50 % grey changes nothing."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32); sx, sy, rx, ry = subject; d = np.hypot((x / w - sx) / rx, (y / h - sy) / ry); e = np.hypot((x / w - .5) * 1.15, (y / h - .5) * 1.1) / .72
    v = .5 + dodge * np.exp(-d ** 2) - burn * np.clip(e - .35, 0, 1) ** 1.4; Image.fromarray((np.clip(v, 0, 1) * 255 + .5).astype(np.uint8)).convert('RGB').save(out); return out


def recipe(look, psd, shade):
    """The commands the app runs. Layer ids are not known ahead, so every step works on the newest or a named layer."""
    q = LOOKS[look]; fwd = lambda p: os.path.abspath(p).replace('\\', '/')
    C = [dict(command='file.import', params=dict(paths=[fwd(psd)], importAs='compositionLayerSizes'))]
    add = [dict(command='file.import', params=dict(paths=[fwd(shade)], addToComp=True)), dict(command='layer.setBlendMode', params=dict(mode='Soft Light'))]
    def layer(name, effect, values):
        L = [dict(command='layer.newAdjustment', params=dict(name=name)), dict(command='effect.apply', params=dict(effect=effect))]
        return L + [dict(command='prop.set', params=dict(path=f'effects/#1/{k}', value=v)) for k, v in values.items()]
    g, b, w = q['levels']; S, H = q['shadows'], q['lights']
    add += layer('Levels', 'ec.color.levels', dict(gamma=g, inBlack=b, inWhite=w))
    add += layer('Colour balance', 'ec.color.colorbalance', dict(shadowRed=S[0], shadowGreen=S[1], shadowBlue=S[2], hiRed=H[0], hiGreen=H[1], hiBlue=H[2], preserveLuminosity=True))
    add += layer('Glow', 'ec.stylize.glow', dict(threshold=q['glow'][0], radius=q['glow'][1], intensity=q['glow'][2]))
    add += layer('Sharpen', 'ec.blur.unsharp', dict(amount=q['sharpen'], radius=2.0))
    return C, add


def run(app, args, timeout=900):
    r = subprocess.run([app, *args], capture_output=True, timeout=timeout); out = r.stdout.decode('utf-8', 'replace')
    if r.returncode: raise ValueError('the app stopped: ' + (r.stderr.decode('utf-8', 'replace') or out)[-500:])
    return out


def finish(folder, look='clean', app=None, subject=(.45, .55, .3, .4)):
    app = find_app(app)
    if not app: return None
    psd = os.path.join(folder, 'thumbnail.psd')
    if not os.path.exists(psd): raise ValueError(f'{psd} is not there: run mc_thumb.py make with --go first')
    work = os.path.join(folder, 'app'); os.makedirs(work, exist_ok=True); W, H = Image.open(psd).size; shade = dodge_burn(W, H, subject, LOOKS[look]['dodge'], LOOKS[look]['burn'], os.path.join(work, 'dodge-burn.png'))
    proj = os.path.join(work, 'finish.ecproj'); first, more = recipe(look, psd, shade)
    def steps(name, L):
        f = os.path.join(work, name); json.dump(L, open(f, 'w', encoding='utf-8')); return f
    run(app, ['--empty', 'run', '--commands', steps('open.json', first), '--save-as', proj, '--json'])
    opened = json.loads(run(app, ['--project', proj, 'info', '--json']))['activeComp']
    run(app, ['--project', proj, 'run', '--commands', steps('edit.json', more), '--save', '--json'])
    after = json.loads(run(app, ['--project', proj, 'info', '--json']))['activeComp']
    png = os.path.abspath(os.path.join(folder, 'thumbnail-app.png')); run(app, ['--project', proj, 'render-frame', '--scale', '1', '--out', png])
    out = os.path.abspath(os.path.join(folder, 'thumbnail-app.psd')).replace('\\', '/')                  # adjustment layers do not travel in a PSD, so the finished look goes on top as one more layer
    run(app, ['--project', proj, 'run', '--commands', steps('psd.json', [dict(command='file.import', params=dict(paths=[png.replace('\\', '/')], addToComp=True)), dict(command='comp.saveFrameAsPsd', params=dict(path=out))]), '--json'])
    im = Image.open(png).convert('RGB'); im.resize((1280, 720), Image.LANCZOS).save(os.path.join(folder, 'thumbnail-app.jpg'), quality=92, subsampling=0)
    base = Image.open(os.path.join(folder, 'thumbnail.png')).convert('RGB') if os.path.exists(os.path.join(folder, 'thumbnail.png')) else None
    diff = round(float(np.abs(np.asarray(im, np.float32) - np.asarray(base, np.float32)).mean()), 2) if base is not None and base.size == im.size else None
    R = dict(app=app, look=look, size=[opened['width'], opened['height']], psd_layers=[x['name'] for x in opened['layers']], layers_after=[x['name'] for x in after['layers']], mean_change_0_255=diff)
    json.dump(R, open(os.path.join(work, 'report.json'), 'w', encoding='utf-8'), indent=1); return R


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('folder'); p.add_argument('--look', choices=list(LOOKS), default='clean'); p.add_argument('--app'); p.add_argument('--subject', nargs=4, type=float, default=[.45, .55, .3, .4], help='centre x y and half size x y of what should be lifted, 0..1'); a = p.parse_args(argv)
    try:
        R = finish(a.folder, a.look, a.app, a.subject)
        if R is None: print('no EffectCraft on this computer. The Pillow finish of mc_thumb.py stays. See references/apps-and-mods.md for Krita.', file=sys.stderr); return 3
        print(json.dumps(R)); return 0
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e: print('stopped:', type(e).__name__, e, file=sys.stderr); return 2


if __name__ == '__main__': sys.exit(main())
