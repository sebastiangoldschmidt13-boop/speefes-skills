"""Tests for mc_data.py with made-up data, so no game and no world is needed. Run: python tools/test_mc_data.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import gzip, os, struct, sys, zlib
import numpy as np
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import mc_data as D
n = 0


def ok(c, w):
    global n; n += 1; print('ok  ' if c else 'FAIL', w)
    if not c: sys.exit(1)


name = lambda s: struct.pack('>H', len(s)) + s.encode(); raw = b'\x0a' + name('') + b'\x03' + name('Width') + struct.pack('>i', 7) + b'\x08' + name('Name') + name('home') + b'\x09' + name('L') + b'\x01' + struct.pack('>i', 3) + b'\x01\x02\x03' + b'\x00'
v = D.nbt(raw); v = v[1] if isinstance(v, tuple) else v; ok(v['Width'] == 7 and v['Name'] == 'home' and list(v['L']) == [1, 2, 3], 'the NBT reader reads numbers, text and lists')
ok(D.unpack(gzip.compress(raw)) == raw and D.unpack(zlib.compress(raw)) == raw and D.unpack(raw) == raw, 'gzip, zlib and plain data open')
ok(D.name('oak_log[axis=y]') == 'oak_log' and D.props('lantern[hanging=false,lit=true]') == {'hanging': 'false', 'lit': 'true'} and D.props('stone') == {}, 'block names and states split')
c = {(x, y, z): 'stone' if y < 2 else 'grass_block[snowy=false]' for x in range(4) for y in range(3) for z in range(4)}; c[1, 3, 1] = 'oak_planks'; g = D.ground(c); ok(len(g) == 16 and g[0, 0] == 2 and g[1, 1] == 2, 'the ground is found under a building')
ok(np.allclose(D.turn(D.turn(np.array([[0., 0, 0], [16, 8, 4]]), 0, 90), 0, 270), [[0, 0, 0], [16, 8, 4]]), 'four quarter turns bring a block back')
try: D.world_path('surely no such world 123'); bad = False
except OSError: bad = True
ok(bad, 'an unknown world is an error, not an empty map'); ok(D.main(['find', 'surely no such world 123']) == 2, 'unknown world is exit code 2'); print(n, 'checks passed')
