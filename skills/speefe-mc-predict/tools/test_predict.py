"""python test_predict.py  (no game, no graphics card; writes only into a temporary folder)"""
import json
import math
import os
import re
import shutil
import tempfile

import predict as build
import physics
import read_log

HERE = os.path.dirname(os.path.abspath(__file__))


def closed_form(p0, v0, n):
    """The wiki's formulas for "Position, Drag, Acceleration"."""
    d, g = physics.DRAG, physics.GRAVITY
    s = (1 - d ** n) / (1 - d)
    return p0[0] + v0[0] * s, p0[1] + (v0[1] + g / (1 - d)) * s - n * g / (1 - d), p0[2]


def test_flight_matches_closed_form():
    v = physics.motion(1.3, 40)
    f = physics.fly((0, 5, 0), v)
    for n in range(f['ticks']):
        assert math.dist(f['points'][n], closed_form((0, 5, 0), v, n)) < 1e-9


def test_first_steps_by_hand():
    f = physics.fly((0, 10, 0), (1.0, 0.0, 0.0), ground=False, max_ticks=2)
    assert f['points'][1] == (1.0, 10.0, 0.0)                               # moves before drag and gravity
    assert math.dist(f['points'][2], (1 + physics.DRAG, 9.95, 0)) < 1e-12


def test_drag_is_the_float_and_terminal_speed_is_5():
    assert physics.DRAG == 0.9900000095367431640625
    f = physics.fly((0, 1e5, 0), (0, 0, 0), ground=False, max_ticks=3000)
    assert abs((f['points'][-2][1] - f['points'][-1][1]) - 5.0) < 0.001


def test_ground_hit_is_pulled_back():
    f = physics.fly((0, 0.5, 0), (1.0, -1.0, 0.0))
    assert math.dist(f['hit'], (0.5, 0, 0)) < 1e-12 and f['ticks'] == 1
    assert math.dist(f['rest'], (0.45, 0.05, 0)) < 1e-6


def test_wall_hit():
    f = physics.fly((0, 1, 0), (2.0, 0, 0), [(3, 0, -1, 4, 5, 1)])
    assert abs(f['hit'][0] - 3) < 1e-9 and abs(f['rest'][0] - 2.95) < 1e-6


def fake_log(shots, origin=(0.5, -60, 0.5), bend=0.0, shift=0, drop=None):
    """A log as the game writes it, made from the calculation. bend: extra blocks on x that grow with the flight."""
    ents = {}
    for i, s in enumerate(shots['rounds']):
        pts = s['points'][shift:]
        rows = []
        for k in range(len(pts) + 30):
            p = pts[min(k, len(pts) - 1)]
            f = min(k, len(pts) - 1) / (len(pts) - 1)
            rows.append([s['t_launch'] + k, 0, round(p[0] + origin[0] + bend * f, 3), round(p[1] + origin[1], 3), round(p[2] + origin[2], 3), 1.0])
        if drop:
            del rows[drop]
        ents[f'arrow#{i + 1}'] = {'type': 'minecraft:arrow', 'columns': ['t', 'rec', 'x', 'y', 'z', 'dist'], 'rows': rows}
    return {'origin': list(origin), 'entities': ents, 'events': [], 'player': {'columns': [], 'rows': []}}


def test_read_log():
    _, S = build.test_plan()
    res, bad = read_log.compare(fake_log(S), S)
    assert not bad and res[0]['miss'] < 0.002 and res[0]['offset'] == 0
    res, bad = read_log.compare(fake_log(S, shift=1), S)
    assert res[0]['offset'] == 1 and res[0]['tick_error'] < 0.002
    res, _ = read_log.compare(fake_log(S, bend=0.8), S)
    assert abs(res[0]['land'] - 0.8) < 0.002
    assert read_log.compare(fake_log(S, drop=3), S)[1]
    assert read_log.compare({'origin': [0, 0, 0], 'entities': {}}, S)[1]


def test_plans_and_cameras():
    P, S = build.plan('arrow_measure')
    assert P['watch'] == ['arrow']
    assert not any('text' in p for p in P['props'])                          # no number before a measurement
    ids = [p['id'] for p in P['props']]
    assert len(ids) == len(set(ids))
    assert all(p['in']['t'] < p['out']['t'] <= P['length'] for p in P['props'])
    for r, s in zip(build.ROUNDS, S['rounds']):
        cams = {c['name'][2:]: c for c in P['cameras'] if c['name'].startswith(s['n'])}
        assert all(abs(c['pos'][0]) < 30 and abs(c['pos'][2]) < 30 for c in cams.values())     # inside the levelled box
        for q in s['points']:
            u, v = build.project(cams['side'], q)
            assert -0.83 < u < 0.73 and -0.37 < v < 0.73, (r['name'], u, v)
        for nm in ('land', 'top'):
            for q in (s['rest'], (s['rest'][0], 1.7, s['rest'][2])):                            # mark and number
                u, v = build.project(cams[nm], q)
                assert abs(u) < 0.6 and -0.4 < v < 0.75, (r['name'], nm, u, v)
        if 'wall' in r:
            assert s['wall_gap'] > 0.5


def test_film_and_cut(bend, ending):
    tmp = tempfile.mkdtemp()
    try:
        for f in ('script.md',):
            shutil.copy(os.path.join(HERE, '..', 'examples', f), tmp)
        build.HERE = tmp
        _, S = build.plan('arrow_measure')
        build.write(*build.plan('arrow_measure'))
        log = os.path.join(tmp, 'm.json')
        json.dump(fake_log(S, bend=bend), open(log, 'w'))
        P, S2 = build.plan('arrow_film', build.measure_from(log, os.path.join(tmp, 'arrow_measure.shots.json')))
        build.write(P, S2)
        assert sum('text' in p for p in P['props']) == 4
        json.dump(fake_log(S2, bend=bend), open(log, 'w'))
        build.cut_file(log)
        cut = json.load(open(os.path.join(tmp, 'cut.json')))
        said = ' '.join(x['say'] for x in cut['lines'])
        assert '{' not in said and ending in said
        cams = {c['name']: c for c in P['cameras']}
        for line, shot in zip(cut['lines'], cut['shots']):                   # the clip has to last as long as the words
            c = cams[shot['clip'].split('/')[1]]
            start, need = int(shot['from'].split()[1]), 20 * (len(line['say']) / 18.5 + 0.35) * 1.15
            assert c['from'] <= start and start + need <= c['to'], (shot['clip'], start, need, c['from'], c['to'])
        json.dump(fake_log(S2, bend=bend + 0.3), open(log, 'w'))             # the film disagrees with its own numbers
        try:
            build.cut_file(log)
        except SystemExit:
            pass
        else:
            raise AssertionError('a wrong number in the picture was let through')
        return said
    finally:
        build.HERE = HERE
        shutil.rmtree(tmp)


def test_script():
    text = open(os.path.join(HERE, '..', 'examples', 'script.md'), encoding='utf-8').read()
    for line in re.findall(r'^- \d \| (.+)$', text, re.M):
        assert not re.search(r'\d', re.sub(r'\{\w+\}', '', line)), line
    assert len(text.split('## YouTube title (at most 60 letters)\n')[1].split('\n')[0]) <= 60


if __name__ == '__main__':
    test_flight_matches_closed_form()
    test_first_steps_by_hand()
    test_drag_is_the_float_and_terminal_speed_is_5()
    test_ground_hit_is_pulled_back()
    test_wall_hit()
    test_read_log()
    test_plans_and_cameras()
    test_script()
    for bend, ending in ((0.0, 'My worst shot'), (0.6, 'my drawing was wrong')):
        said = test_film_and_cut(bend, ending)
        print(f'\n[{ending}] {len(said)} letters, about {len(said) / 18.5:.0f} s of voice without pauses')
    print('ALL TESTS PASSED')
