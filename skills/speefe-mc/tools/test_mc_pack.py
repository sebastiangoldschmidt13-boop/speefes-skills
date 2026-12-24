"""python test_mc_pack.py     builds the example into a mod file and checks that broken packs are found."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, shutil, sys, tempfile, zipfile
sys.dont_write_bytecode = True; H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H); import mc_pack as M
E = os.path.join(H, '..', 'examples', 'hold-it-in')
def test_example_is_clean(): assert M.check(E) == []
def test_build():
    with tempfile.TemporaryDirectory() as d:
        o = os.path.join(d, 'x.jar'); M.build(E, o)
        with zipfile.ZipFile(o) as z: n = z.namelist(); j = json.loads(z.read('fabric.mod.json'))
        assert j['id'] == 'hold_it_in' and 'data/hold_it_in/function/tick.mcfunction' in n and not any(x.endswith('.class') for x in n)
def test_faults():
    with tempfile.TemporaryDirectory() as d:
        c = os.path.join(d, 'p'); shutil.copytree(E, c); f = os.path.join(c, 'data', 'hold_it_in', 'function', 'one.mcfunction')
        with open(f, 'a', encoding='utf-8') as q: q.write('\n/say hi\nfunction hold_it_in:nothing\nsay $(x)\n')
        b = ' '.join(M.check(c)); assert 'no slash' in b and 'nothing is missing' in b and 'starts with $' in b
if __name__ == '__main__':
    T = [(k, f) for k, f in list(globals().items()) if k.startswith('test_')]
    for k, f in T: f(); print('ok  ', k)
    print(len(T), 'pack tests passed')
