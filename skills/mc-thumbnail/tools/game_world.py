"""An own built world in real Minecraft with shaders, for thumbnail backgrounds. Writes a plan for the Scene Engine
(installed apart, driven by the skill speefe-mc). Nothing of the engine or the game is in here.

  game_world.py plan OUT.json             write the scene plan (a valley with a castle, a village, a lake, far peaks)
  game_world.py still SCENES/NAME OUT     after the export: one sharp picture per camera, OUT/<camera>.png

Film it (one game at a time, shared graphics card):
  mc_scene.py run OUT.json SCENES --export
Then in a thumbnail plan: "back": {"picture": "path/to/vista.png"}
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, math, os, random, shutil, subprocess, sys
sys.dont_write_bytecode = True


def fill(x1, y1, z1, x2, y2, z2, block, mode=''):
    return f'fill ~{x1} ~{y1} ~{z1} ~{x2} ~{y2} ~{z2} {block}' + (f' {mode}' if mode else '')


def hill(C, cx, cz, rx, rz, high, seed, cap=True):
    """A stepped mountain from columns. Stone below, grass or snow on top."""
    R = random.Random(seed); step = 4
    for x in range(cx - rx, cx + rx, step):
        for z in range(cz - rz, cz + rz, step):
            d = math.hypot((x + 2 - cx) / rx, (z + 2 - cz) / rz)
            if d >= 1: continue
            h = int(high * (1 - d) ** 1.25 + R.uniform(-2.5, 3.5))
            if h < 1: continue
            top = 'snow_block' if cap and h > high * .55 else 'grass_block' if h < high * .3 else 'stone'
            C.append(fill(x, 0, z, x + step - 1, h - 1, z + step - 1, 'stone' if h > 6 else 'dirt'))
            C.append(fill(x, h, z, x + step - 1, h, z + step - 1, top))


def tower(C, x, z, r, h, roof='dark_prismarine'):
    C.append(fill(x - r, 0, z - r, x + r, h, z + r, 'stone_bricks', 'hollow'))
    for y in range(4, h - 2, 5): C.append(fill(x, y, z - r, x, y + 1, z - r, 'glowstone'))
    C.append(fill(x - r - 1, h + 1, z - r - 1, x + r + 1, h + 1, z + r + 1, 'polished_andesite'))
    for i in range(r + 2): k = r + 1 - i; C.append(fill(x - k, h + 2 + i * 2, z - k, x + k, h + 3 + i * 2, z + k, roof))
    C.append(f'setblock ~{x} ~{h + 2 * r + 6} ~{z} lantern')


def house(C, x, z, w, d, roof):
    C.append(fill(x, 0, z, x + w, 3, z + d, 'oak_planks', 'hollow'))
    for a, b in ((x, z), (x + w, z), (x, z + d), (x + w, z + d)): C.append(fill(a, 0, b, a, 3, b, 'spruce_log'))
    C.append(fill(x + 2, 1, z, x + 3, 2, z, 'glowstone'))
    for i in range(d // 2 + 2):
        if z - 1 + i > z + d + 1 - i: break
        C.append(fill(x - 1, 4 + i, z - 1 + i, x + w + 1, 4 + i, z + d + 1 - i, roof))


def world(seed=5):
    R = random.Random(seed); C = ['gamerule advance_time false', 'gamerule advance_weather false', 'gamerule mob_griefing false', 'weather clear']
    C += [fill(-90, -1, 4, 90, -1, 60, 'grass_block'), fill(-90, -1, 61, 90, -1, 130, 'grass_block')]
    C += [fill(-52, -3, 22, -14, -2, 70, 'sand'), fill(-50, -2, 24, -16, -1, 68, 'water'), fill(-24, -1, 44, -12, -1, 48, 'water'), fill(-52, 0, 45, -12, 0, 47, 'spruce_planks')]
    for x1, z1, x2, z2 in ((-10, 6, -8, 40), (-8, 38, 14, 40), (12, 40, 14, 66), (14, 20, 40, 22)): C.append(fill(x1, -1, z1, x2, -1, z2, 'dirt_path'))
    for x, z, w, d, roof in ((-6, 14, 8, 6, 'bricks'), (6, 26, 9, 7, 'dark_prismarine'), (22, 10, 7, 6, 'bricks'), (26, 28, 10, 7, 'spruce_planks'), (-6, 27, 7, 5, 'red_nether_bricks'), (20, 45, 8, 6, 'bricks'), (-4, 48, 8, 6, 'dark_prismarine'), (40, 14, 8, 6, 'red_nether_bricks'), (38, 40, 9, 7, 'bricks')): house(C, x, z, w, d, roof)
    C += [fill(-2, 0, 62, 38, 9, 82, 'stone_bricks', 'hollow'), fill(6, 10, 68, 30, 24, 80, 'stone_bricks', 'hollow'), fill(14, 0, 62, 22, 6, 62, 'air'), fill(14, 7, 62, 22, 7, 62, 'gold_block')]
    for x in range(8, 30, 5): C.append(fill(x, 16, 68, x + 1, 19, 68, 'glowstone'))
    for x, z, r, h in ((-4, 62, 4, 20), (40, 62, 4, 20), (-4, 82, 3, 24), (40, 82, 3, 24), (18, 74, 4, 36)): tower(C, x, z, r, h)
    for i in range(6): C.append(fill(-70, 0, 14 + i * 9, -62, 0, 18 + i * 9, 'farmland')); C.append(fill(-70, 1, 14 + i * 9, -62, 1, 18 + i * 9, 'wheat[age=7]'))
    for cx, cz, rx, rz, high, s in ((-80, 118, 52, 34, 46, 1), (-20, 140, 46, 24, 30, 2), (78, 120, 56, 36, 52, 3), (30, 146, 50, 20, 34, 4), (98, 50, 26, 46, 24, 5), (-104, 44, 24, 50, 22, 6)): hill(C, cx, cz, rx, rz, high, s)
    n = 0
    while n < 170:
        x, z = R.randint(-84, 84), R.randint(2, 90)
        if -54 < x < -10 and 20 < z < 72 or -14 < x < 52 and 6 < z < 90 and R.random() < .86 or -72 < x < -60 or abs(x) < 6 and z < 14: continue
        C.append(f'place feature minecraft:{R.choice(["oak", "oak", "birch", "fancy_oak", "cherry", "spruce"])} ~{x} ~ ~{z}'); n += 1
    for _ in range(240):
        x, z = R.randint(-30, 40), R.randint(2, 50); C.append(f'setblock ~{x} ~ ~{z} {R.choice(["poppy", "dandelion", "cornflower", "short_grass", "short_grass", "allium", "oxeye_daisy"])} keep')
    return C


def plan():
    return dict(name='thumb_vista', length=40, warmup=300, slow=[{'from': 0, 'to': 40, 'rate': 2}], stage=dict(type='natural', seed='thumbnail-vista', level=[-48, -16, 48, 48]),
                player=dict(pos=[0, 0, -34], face=[0, 0, 0], gamemode='creative'), setup=world(),
                cameras=[dict(name='vista', pos=[2, 26, -18], look=[4, 13, 60], fov=50), dict(name='lake', pos=[-12, 15, 2], look=[12, 12, 70], fov=52)],
                export=dict(width=2560, height=1440, fps=20, shaders=True, timeOfDay=1800))


def still(scene, out):
    """The middle picture of each camera's clip."""
    ff = next((f for f in [os.environ.get('FFMPEG'), shutil.which('ffmpeg')] if f and os.path.exists(f)), None)
    if not ff: raise OSError('ffmpeg is missing')
    os.makedirs(out, exist_ok=True); n = 0
    for f in glob.glob(os.path.join(scene, '*.mp4')):
        p = os.path.join(out, os.path.basename(f)[:-4] + '.png'); subprocess.run([ff, '-y', '-v', 'error', '-ss', '1.0', '-i', f, '-frames:v', '1', p], check=True); print('wrote', p); n += 1
    if not n: raise OSError(f'no clips in {scene}')


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); q = s.add_parser('plan'); q.add_argument('out'); q = s.add_parser('still'); q.add_argument('scene'); q.add_argument('out'); a = p.parse_args(argv)
    try:
        if a.c == 'plan': json.dump(plan(), open(a.out, 'w', encoding='utf-8'), indent=1); print('wrote', a.out); return 0
        still(a.scene, a.out); return 0
    except (OSError, subprocess.SubprocessError) as e: print('stopped:', e, file=sys.stderr); return 2


if __name__ == '__main__': sys.exit(main())
