"""Tests for mc_life.py. Parts that need the game are skipped when it is not installed. Run: python tools/test_mc_life.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, random, sys
import numpy as np
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); sys.dont_write_bytecode = True
import mc_life as L, mc_data as D, block_film as B
n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


E = json.load(open(os.path.join(H, '..', 'examples', 'plan.good.json'), encoding='utf-8')); bad = lambda **k: [x for x in B.check({**E, **k}, files=False) if x[0] == 'FAIL']
ok(not bad(), 'the example passes')
ok(E.get('mining') and E.get('animals') and E.get('decals'), 'the example shows mining, animals and paintings'); M = E['mining'][0]
ok(bad(mining=[{**M, 'by': 'nobody'}]), 'mining by an unknown player is a FAIL'); ok(bad(mining=[{**M, 'set': 'nowhere'}]), 'mining in an unknown place is a FAIL')
ok(bad(animals=[{**E['animals'][0], 'kind': 'dragon'}]), 'an unknown animal is a FAIL'); ok(bad(decals=[{'on': 'cube'}]), 'a decal without picture is a FAIL')
G_ = L.digs(E)[0]; ok(G_['hits'] and all(M['start'] <= h <= M['end'] + 1e-6 for h in G_['hits']), 'strokes fall inside the mining time'); ok(len(G_['hits']) == len(set(G_['hits'])), 'no stroke twice')
P = L.throw(random.Random(1), (0, 2, 0), 12, 1., floor=0); ok(len(P) == 12 and all(q[1] >= 0 for _, w, _ in P for q in w), 'bits stay above the floor'); ok(any(w[-1][1] < 2 for _, w, _ in P), 'bits fall')
b = L.beats([(0, 2), (1, 2), (2, 2)], 2., True); ok(len(b) > 3, 'a moving texture gets its steps')
ok(L.sways('short_grass') == 1 and 0 < L.sways('oak_leaves') < 1 and L.sways('stone') == 0 and L.sways('grass_block') == 0, 'grass moves, leaves a little, stone not')
A = {'kind': 'pig', 'keys': [{'t': 0, 'at': [0, 1, 0], 'yaw': 0, 'pose': 'walk'}, {'t': 2, 'at': [0, 1, 2], 'yaw': 0}]}; a, c = L.animal_at(A, .5), L.animal_at(A, .8); ok(json.dumps(a, default=str) != json.dumps(c, default=str), 'an animal walks')
try: G = D.Game()
except Exception as e: G = None; print('skip the game is not installed:', str(e)[:60])
if G:
    for k in L.ANIMALS: q = L.animal_parts(G, {'kind': k}); ok(len(q) >= 6 and all(G.image(f[2]) is not None for _, F in q.values() for f in F), k + ' has all its parts and textures')
    ok(L.strip(G, 'block/water_still') and not L.strip(G, 'block/stone'), 'water moves, stone does not'); ok(L.bit_texture(G, 'deepslate_diamond_ore').startswith('block/'), 'the bits use the texture of the block')
    f = L.air({(0, 5, 0): 'cherry_leaves', (0, 1, 0): 'nether_portal[axis=x]', (3, 1, 0): 'torch'}, G, {'seconds': 4}, {}); ok({'petal' if 'cherry' in x['tex'] else x['tex'].split('/')[-1][:7] for x in f} >= {'petal', 'generic', 'flame'}, 'petals, portal dust and flames come from the blocks')
S = L.Sounds()
try: F = S.files('block.stone.break') or []
except Exception: F = []
print('ok   the game sounds can be read' if F else 'skip no game sounds on this computer')
print(n, 'checks passed')
