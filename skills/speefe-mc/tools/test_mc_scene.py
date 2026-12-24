"""Tests for mc_scene.py without the game: python test_mc_scene.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import copy, json, os, sys
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import mc_scene as m
P = json.load(open(os.path.join(H, '..', 'examples', 'real.scene.json'), encoding='utf-8')); fails = lambda P: [x for x in m.check(P) if x[0] == 'FAIL']
assert not fails(P), fails(P)
def broken(f): Q = copy.deepcopy(P); f(Q); return bool(fails(Q))
assert broken(lambda q: q['events'].append({'after': 'creeper#1.appear', 'cmd': 'say hi'}))           # a mob nobody watches
assert broken(lambda q: q['events'].append({'t': 999, 'cmd': 'say hi'})) and broken(lambda q: q['setup'].append('/fill'))
assert broken(lambda q: q['cameras'].append(dict(q['cameras'][0]))) and broken(lambda q: q['cameras'][0].update(to=5000)) and broken(lambda q: q['cameras'].append({'name': 'x', 'from': 0, 'to': 40}))
assert broken(lambda q: q['cameras'].append({'name': 'x', 'from': 0, 'to': 40, 'frame': {'subjects': ['creeper']}})) and broken(lambda q: q.pop('length')) and broken(lambda q: q.update(name='My Scene'))
Q = copy.deepcopy(P); Q['watch'] = ['creeper']; Q['events'].append({'after': 'creeper#1.appear', 'cmd': 'say hi'}); assert not fails(Q)
G = {'events': [{'t': 10, 'name': 'land'}], 'player': {'columns': ['t', 'rec', 'health'], 'rows': [[8, 28, 20.], [12, 32, 11.], [30, 50, 11.]]}}
assert m.value(G, 'health@land-2') == (8, 20.) and m.value(G, 'health@30') == (30, 11.)
for q in ('mana@land', 'health@never', 'health'):
    try: m.value(G, q); assert False, q
    except ValueError: pass
print('mc_scene: all tests passed')
