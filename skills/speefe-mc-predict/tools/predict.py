"""Writes the scene plans, and after the filming the cut file.

  python predict.py test                     arrow_test.plan.json: one arrow, superflat, nothing pretty
  python predict.py measure                  arrow_measure.plan.json: the four rounds, lines drawn, no numbers
  python predict.py film MEASURE_LOG         arrow_film.plan.json: the same plus landing marks and the measured misses
  python predict.py script FILM_LOG          checks the film's log against the baked numbers, writes script_filled.md and cut.json
Every plan gets a <name>.shots.json beside it: what was calculated, for read_log.py.
"""
import json
import math
import os
import random
import re
import sys

import physics
import read_log

HERE = os.getcwd()               # the folder of the film: rounds.json, script.md, and everything that is written
EXAMPLE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'examples')
GOOD = 0.10                      # blocks. Fixed before any measurement.
FOV = 60
AZ = 60                          # side camera: degrees round from square-on, towards the launcher
SAFE = (-0.82, 0.72, -0.36, 0.72)   # left, right, bottom, top in -1..1 of a 9:16 picture: captions below, buttons right
STEP = 2                         # ticks between two pieces of the drawn line


def settings(folder=None):
    """rounds.json of the film, else the example. One entry of "shots" per spoken line: round, camera, moment it counts from, ticks added."""
    for d in (folder or HERE, EXAMPLE):
        p = os.path.join(d, 'rounds.json')
        if os.path.exists(p):
            with open(p, encoding='utf-8') as f:
                return json.load(f)


C = settings()
ROUNDS, SHOTS, SKIN = C['rounds'], [tuple(x) for x in C['shots']], C.get('skin')
HOLD = C['hold']                 # ticks each round stays after its landing
TOWER = max([r.get('tower', 0) for r in ROUNDS])


def boxes_of(r):
    """The solid blocks of a round in plan coordinates (block (i, j, k) fills i-.5..i+.5, j..j+1, k-.5..k+.5)."""
    out = []
    bx, by = math.floor(r['start'][0] + 0.5) - 1, math.floor(r['start'][1])
    out.append((bx - .5, by, -.5, bx + .5, by + 1, .5))                       # the dispenser
    out.append((bx - .5, 0, -.5, bx + .5, by, .5))                            # what it stands on
    if 'wall' in r:
        x, h = r['wall']
        out.append((x - .5, 0, -2.5, x + .5, h, 2.5))
    return out


def predict(r):
    v = physics.motion(r['speed'], r['angle'])
    f = physics.fly(r['start'], v, boxes_of(r))
    assert f['hit'], r['name'] + ': never lands'
    return v, f


def wall_gap(r, f):
    """How far above the wall's top the line passes, at the lower of its two faces."""
    x, h = r['wall']
    return min(physics.height_at(f['points'], x - .5), physics.height_at(f['points'], x + .5)) - h


# ---------- cameras ----------
def project(cam, q):
    """(u, v) of a world point in a 9:16 picture, -1..1, or None behind the camera. Same maths as daily/stage.py seen()."""
    P, K = cam['pos'], cam['look']
    f = [K[i] - P[i] for i in range(3)]
    n = math.sqrt(sum(x * x for x in f))
    f = [x / n for x in f]
    h = math.hypot(f[0], f[2]) or 1e-6
    r = [-f[2] / h, 0, f[0] / h]
    u = [r[1] * f[2] - r[2] * f[1], r[2] * f[0] - r[0] * f[2], r[0] * f[1] - r[1] * f[0]]
    if u[1] < 0:
        u = [-x for x in u]
    t = math.tan(math.radians(cam['fov'] / 2))
    d = [q[i] - P[i] for i in range(3)]
    w = sum(a * b for a, b in zip(d, f))
    if w < .3:
        return None
    return (sum(a * b for a, b in zip(d, r)) / w / t / (9 / 16), sum(a * b for a, b in zip(d, u)) / w / t)


def fit(points, az, el, fov):
    """The nearest camera from the +z side that keeps all points inside SAFE (east is on the right of the picture)."""
    mid = [(min(p[i] for p in points) + max(p[i] for p in points)) / 2 for i in range(3)]
    a, e = math.radians(az), math.radians(el)
    D = 4.0
    while D < 60:
        look = list(mid)
        for _ in range(12):
            cam = dict(fov=fov, look=look, pos=[look[0] - D * math.sin(a) * math.cos(e), look[1] + D * math.sin(e),
                                                look[2] + D * math.cos(a) * math.cos(e)])
            uv = [project(cam, p) for p in points]
            if None in uv:
                break
            cu = (max(q[0] for q in uv) + min(q[0] for q in uv)) / 2 - (SAFE[0] + SAFE[1]) / 2
            cv = (max(q[1] for q in uv) + min(q[1] for q in uv)) / 2 - (SAFE[2] + SAFE[3]) / 2
            t = math.tan(math.radians(fov / 2))
            look = [look[0] + cu * D * t * 9 / 16 * .9 * math.cos(a), look[1] + cv * D * t * .9,
                    look[2] + cu * D * t * 9 / 16 * .9 * math.sin(a)]
        if None not in uv and all(SAFE[0] <= q[0] <= SAFE[1] and SAFE[2] <= q[1] <= SAFE[3] for q in uv) and cam['pos'][1] > .2 or D > 59:
            return cam
        D += .5
    raise ValueError('no camera fits')


def rounded(cam):
    return dict(cam, pos=[round(x, 2) for x in cam['pos']], look=[round(x, 2) for x in cam['look']])


# ---------- props ----------
def bar(id_, a, b, t, out, item, thick):
    d = [b[i] - a[i] for i in range(3)]
    n = math.sqrt(sum(x * x for x in d))
    yaw, pitch = math.degrees(math.atan2(d[0], d[2])), -math.degrees(math.atan2(d[1], math.hypot(d[0], d[2])))
    return {'id': id_, 'item': item, 'bright': True, 'at': [round(x, 3) for x in a], 'rot': [round(pitch, 3), round(yaw, 3), 0],
            'in': {'t': t, 'anim': 'none'}, 'out': {'t': out, 'anim': 'none'},
            'keys': [{'t': 0, 'scale': [thick, thick, .001], 'offset': [0, -thick / 2, 0]},
                     {'t': 1, 'scale': [thick, thick, round(n, 3)], 'offset': [round(d[0] / 2, 3), round(d[1] / 2 - thick / 2, 3), round(d[2] / 2, 3)]}]}


def cube(id_, p, size, item, t, out, scale=(1, 1, 1)):
    """A small block centred on p."""
    return {'id': id_, 'item': item, 'bright': True, 'size': size, 'scale': list(scale),
            'at': [round(p[0], 3), round(p[1] - size * scale[1] / 2, 3), round(p[2], 3)],
            'in': {'t': t, 'anim': 'pop'}, 'out': {'t': out, 'anim': 'none'}}


def label(id_, text, p, size, color, t, out):
    """A floating number that goes away with its round."""
    return {'id': id_, 'text': text, 'color': color, 'bold': True, 'size': size, 'at': [round(x, 3) for x in p],
            'in': {'t': t, 'anim': 'pop'}, 'out': {'t': out, 'anim': 'none'}}


def shoot(tag, start, v):
    yaw, pitch = physics.rotation(v)
    return (f'summon arrow ~{start[0]} ~{start[1]} ~{start[2]} {{Motion:[{v[0]}d,{v[1]}d,{v[2]}d],'
            f'Rotation:[{yaw}f,{pitch}f],Tags:["{tag}"],Glowing:1b,pickup:0b}}')


def land_setup(seed):
    """Flat meadow, trees only far behind the flight (the cameras stand on the +z side)."""
    rnd = random.Random(seed)
    c = ['fill ~-30 ~-1 ~-30 ~30 ~-1 ~30 grass_block', 'fill ~-30 ~0 ~-30 ~30 ~6 ~30 air']
    for x in range(-28, 29, 5):
        px, pz = x + rnd.randint(-1, 1), rnd.randint(-28, -19)
        c += [f'setblock ~{px} ~-1 ~{pz} dirt', f'place feature minecraft:{rnd.choice(["oak", "birch", "oak"])} ~{px} ~ ~{pz}']
    for _ in range(90):
        x, z = rnd.randint(-24, 24), rnd.randint(-16, -5)
        c.append(f'setblock ~{x} ~ ~{z} {rnd.choice(["short_grass", "short_grass", "dandelion", "poppy"])}')
    return c + ['kill @e[type=item]']


def plan(name, measured=None):
    """The four rounds. With `measured` (read_log results by round name) the marks and numbers are added."""
    ev, props, cams, acts, shots = [], [], [], [], []
    T = 4
    for i, r in enumerate(ROUNDS):
        n = f'r{i + 1}'
        v, f = predict(r)
        pts, N = f['points'], f['ticks']
        draw, launch = T + 10, T + 10 + STEP * N + 12
        landed = launch + N
        end = landed + HOLD[i]
        ev.append({'t': T, 'id': f'{n}clear', 'cmd': ['kill @e[type=arrow]', 'fill ~-14 ~0 ~-3 ~14 ~22 ~3 air']})
        build = []
        bx, by = math.floor(r['start'][0] + 0.5) - 1, math.floor(r['start'][1])
        if by > 0:
            build.append(f"fill ~{bx} ~0 ~0 ~{bx} ~{by - 1} ~0 {'stone_bricks' if 'tower' in r else 'oak_fence'}")
        if 'tower' in r:
            build.append(f'fill ~{bx - 2} ~0 ~-1 ~{bx - 1} ~{by - 1} ~1 stone_bricks')
        if 'wall' in r:
            x, h = r['wall']
            build.append(f'fill ~{x} ~0 ~-2 ~{x} ~{h - 1} ~2 red_concrete')
        build.append(f'setblock ~{bx} ~{by} ~0 dispenser[facing=east]')
        ev.append({'t': T + 1, 'id': f'{n}build', 'cmd': build})
        for k in range(N):                                   # the rule drawn first: one piece and one dot per tick
            props.append(bar(f'{n}l{k}', pts[k], pts[k + 1], draw + STEP * k, end, 'yellow_concrete', .2))
            if k:
                props.append(cube(f'{n}d{k}', pts[k], .34, 'white_concrete', draw + STEP * k, end))
        assert f['hit'][1] <= .01, r['name'] + ': the calculated shot does not land on the ground'
        props.append(cube(f'{n}aim', (f['hit'][0], .03, f['hit'][2]), 1.0, 'red_concrete', draw + STEP * N, end, (.9, .06, .9)))
        ev.append({'t': launch, 'id': f'{n}shoot', 'cmd': [shoot(n, r['start'], v), f"playsound minecraft:entity.arrow.shoot master @a ~{r['start'][0]} ~{r['start'][1]} ~0 3"]})
        rest = pts[-1]
        if measured:
            m = measured[r['name']]
            real = m['rest']
            props.append(cube(f'{n}real', real, .26, 'lime_concrete', landed + 8, end))
            col = 'green' if m['miss'] < GOOD else 'red'
            props.append(label(f'{n}miss', f"{m['miss']:.3f}", (real[0] + 1.0, 1.5, real[2]), .45, col, landed + 14, end))
            if m['land'] >= GOOD:                             # a tape from the calculated mark to the real one
                props.append(bar(f'{n}tape', (rest[0], .15, rest[2]), (real[0], .15, real[2]), landed + 16, end, 'red_concrete', .08))
        # cameras
        xs = [p[0] for p in pts]
        frame = [tuple(p) for p in pts] + [(min(xs) - 1, 0, 0), (max(xs), 0, 0)]
        if 'wall' in r:
            frame += [(r['wall'][0], r['wall'][1], 2.5), (r['wall'][0], 0, 2.5)]
        for el in range(-24, 12, 2):                          # as low as the camera can stand: sky behind the line, not grass
            side = fit(frame, 60, el, FOV)
            if side['pos'][1] >= 1.3:
                break
        side = rounded(side)
        cams.append(dict(name=f'{n}side', **{'from': T + 6, 'to': landed + 76}, **side))
        lx, lz = rest[0], rest[2]
        cams.append(dict(name=f'{n}land', **{'from': launch, 'to': end - 2},
                         pos=[round(lx - 2.6, 2), 2.0, round(lz + 4.2, 2)], look=[round(lx, 2), 1.0, round(lz, 2)], fov=55))
        cams.append(dict(name=f'{n}top', **{'from': landed + 4, 'to': end - 2},
                         pos=[round(lx, 2), 7.5, round(lz + 2.0, 2)], look=[round(lx, 2), 0.4, round(lz, 2)], fov=50))
        acts.append({'t': T + 2, 'do': 'look', 'at': [round(rest[0], 2), 1, 0], 'speed': 8})
        s = dict(name=r['name'], n=n, t_launch=launch, t_draw=draw, t_land=landed, t_end=end, launch=list(r['start']), motion=list(v),
                 points=[list(p) for p in pts], rest=list(rest))
        if 'wall' in r:
            s['wall_gap'] = wall_gap(r, f)
        if measured:
            s['baked_miss'] = measured[r['name']]['miss']
        shots.append(s)
        T = end + 2
    P = dict(name=name, length=T + 2, warmup=160, stage=dict(type='natural', seed='showcase', level=[-30, -30, 30, 30]),
             player=dict(pos=[-10, 0, -5], face=[0, 1, 0], protect=True), **({'looks': dict(skin=SKIN, model=C.get('model', 'wide'))} if SKIN else {}),
             setup=['gamerule random_tick_speed 0', 'time set 5000', 'weather clear'] + land_setup(7),
             events=ev, actions=acts, props=props, cameras=cams, watch=['arrow'],
             export=dict(width=1080, height=1920, fps=30, shaders=True))
    return P, {'rounds': shots}


def test_plan():
    start, v = (-6.0, 1.5, 0.0), physics.motion(1.2, 20)
    f = physics.fly(start, v)
    launch = 10
    P = dict(name='arrow_test', length=launch + f['ticks'] + 30, player=dict(pos=[-8, 0, -5], face=[0, 1, 0]),
             setup=['time set 5000'], events=[{'t': launch, 'id': 'shoot', 'cmd': shoot('t1', start, v)}],
             watch=['arrow'], cameras=[dict(name='side', pos=[0, 4, 22], look=[0, 3, 0], fov=60)],
             export=dict(width=1080, height=1920, fps=30, shaders=False))
    return P, {'rounds': [dict(name='test', n='r1', t_launch=launch, launch=list(start), motion=list(v),
                              points=[list(p) for p in f['points']], rest=list(f['rest']))]}


def write(P, S):
    for suffix, data in (('plan', P), ('shots', S)):
        with open(os.path.join(HERE, f"{P['name']}.{suffix}.json"), 'w', encoding='utf-8') as out:
            json.dump(data, out, indent=1)
    print(f"{P['name']}.plan.json: {P['length']} ticks ({P['length'] / 20:.1f} s), {len(P['cameras'])} cameras, {len(P.get('props', []))} props")
    for s in S['rounds']:
        print(f"  {s['name']}: lands x={s['rest'][0]:.2f} after {len(s['points']) - 1} ticks, top y={max(p[1] for p in s['points']):.2f}"
              + (f", clears the wall by {s['wall_gap']:.2f}" if 'wall_gap' in s else ''))


def measure_from(log_path, shots_path):
    res, problems = read_log.compare(read_log.load(log_path), read_log.load(shots_path))
    if problems:
        sys.exit('STOP, the log is not usable:\n' + '\n'.join(problems))
    return {r['name']: r for r in res}


# ---------- script and cut ----------
def shown(miss):
    return 'under 0.01' if miss < 0.01 else f'{miss:.2f}'


def spoken(text):
    """Decimals in words, for a made voice."""
    names = 'zero one two three four five six seven eight nine'.split()
    return re.sub(r'(\d+)\.(\d+)', lambda m: ' '.join([names[int(m[1])] if len(m[1]) == 1 else m[1], 'point'] + [names[int(c)] for c in m[2]]), text)


def script_lines(values, good):
    with open(next(p for p in (os.path.join(HERE, 'script.md'), os.path.join(EXAMPLE, 'script.md')) if os.path.exists(p)), encoding='utf-8') as f:
        text = f.read()

    def section(head):
        part = text.split('\n## ' + head, 1)[1].split('\n## ', 1)[0]
        return [(int(a), b.strip()) for a, b in re.findall(r'^- (\d) \| (.+)$', part, re.M)]
    lines = section('Lines') + section('Ending good' if good else 'Ending bad')
    return [(n, q.format(**values)) for n, q in lines]


def cut_file(log_path):
    S = read_log.load(os.path.join(HERE, 'arrow_film.shots.json'))
    G = measure_from(log_path, os.path.join(HERE, 'arrow_film.shots.json'))
    for s in S['rounds']:
        if abs(G[s['name']]['miss'] - s['baked_miss']) > 0.005:
            sys.exit(f"STOP: {s['name']} shows {s['baked_miss']:.3f} in the picture but this log says {G[s['name']]['miss']:.3f}. Run predict.py film on this log and film again.")
    wall = next(s for s in S['rounds'] if 'wall_gap' in s)
    worst = max(r['miss'] for r in G.values())
    values = {f'miss_{i + 1}': shown(G[s['name']]['miss']) for i, s in enumerate(S['rounds'])}
    values.update(miss_max=shown(worst), wall_gap=f"{wall['wall_gap']:.2f}", tower=str(TOWER),
                  drag=str(round(physics.DRAG * 100)), gravity=f'{physics.GRAVITY:.2f}')
    lines = script_lines(values, worst < GOOD)
    facts = {'rule': {'claim': 'per tick: move, keep 99 percent of the speed, pull down 0.05', 'source': 'minecraft.wiki/w/Arrow Behavior; AbstractArrow in the 26.3 jar', 'proof': 'game files'},
             'shots': {'claim': 'misses ' + ', '.join(f"{k} {r['miss']:.3f}" for k, r in G.items()), 'source': 'scenes/arrow_film/log.json via read_log.py', 'proof': 'game'},
             'set': {'claim': f"tower {TOWER} blocks; calculated wall clearance {wall['wall_gap']:.2f}", 'source': 'arrow_film.shots.json', 'proof': 'game'}}
    by = {s['n']: s for s in S['rounds']}
    assert len(lines) == len(SHOTS), 'script.md and SHOTS must have the same number of lines'
    cut_lines, shots = [], []
    for i, ((n, say), (rn, cam, anchor, add)) in enumerate(zip(lines, SHOTS)):
        assert n == rn, f'line {i + 1}: script.md says round {n}, SHOTS says {rn}'
        fact = 'rule' if 'every tick' in say else 'set' if 'wall by' in say else 'shots' if re.search(r'\d', say) else None
        cut_lines.append({'say': say, **({'read': spoken(say)} if spoken(say) != say else {}), **({'fact': fact} if fact else {'opinion': True})})
        shots.append({'at': 0 if i == 0 else f'line {i + 1}', 'clip': f'arrow_film/r{rn}{cam}', 'from': f"tick {by[f'r{rn}'][anchor] + add}"})
    cut = {'game': 'minecraft', 'fps': 30, 'scenes': 'scenes', 'voice': 'voice', 'facts': facts, 'lines': cut_lines, 'shots': shots,
           'captions': {'keys': {'missed': 'r', 'miss': 'r', 'line': 'y', 'arrow': 'y', 'wall': 'r', 'tower': 'g'}}}
    with open(os.path.join(HERE, 'cut.json'), 'w', encoding='utf-8') as out:
        json.dump(cut, out, indent=1)
    with open(os.path.join(HERE, 'script_filled.md'), 'w', encoding='utf-8') as out:
        out.write(''.join(f'{i + 1:02d}  {say}\n' for i, (_, say) in enumerate(lines)))
    print(f"ending: {'good' if worst < GOOD else 'bad'} (worst {worst:.3f})\ncut.json and script_filled.md written")


def main(a):
    if a[0] == 'test':
        write(*test_plan())
    elif a[0] == 'measure':
        write(*plan('arrow_measure'))
    elif a[0] == 'film':
        write(*plan('arrow_film', measure_from(a[1], os.path.join(HERE, 'arrow_measure.shots.json'))))
    elif a[0] == 'script':
        cut_file(a[1])
    else:
        sys.exit(__doc__)


if __name__ == '__main__':
    main(sys.argv[1:])
