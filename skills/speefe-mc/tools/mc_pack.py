"""Packs a folder with data (and assets) into a small Fabric mod, no Java needed: functions, tags, recipes, loot, sounds, textures. For story shorts about one own addition to the game.

  mc_pack.py check FOLDER                      names, broken JSON, functions that are called but missing
  mc_pack.py build FOLDER OUT.jar              the mod file. FOLDER/pack.json: {"id", "name", "version", "about", "author"}
  mc_pack.py install OUT.jar ENGINE            puts it into the engine's mods folder   mc_pack.py remove OUT.jar ENGINE   takes only this file out again
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import glob, json, os, re, shutil, sys, zipfile
def info(d):
    P = json.load(open(os.path.join(d, 'pack.json'), encoding='utf-8'))
    if not re.fullmatch('[a-z][a-z0-9_]{1,63}', P.get('id', '')): raise ValueError('pack.json: id needs small letters, digits and _')
    return P
def files(d): return [(f, os.path.relpath(f, d).replace('\\', '/')) for k in ('data', 'assets') for f in sorted(glob.glob(os.path.join(d, k, '**', '*'), recursive=True)) if os.path.isfile(f)]
def check(d):
    bad = []; info(d); F = files(d); have = {re.sub(r'^data/([^/]+)/function/(.+)\.mcfunction$', r'\1:\2', n) for _, n in F if n.endswith('.mcfunction')}
    if not F: bad.append('no data or assets folder')
    for f, n in F:
        if n != n.lower() or ' ' in n: bad.append(f'{n}: only small letters, no spaces')
        if n.endswith(('.json', '.mcmeta')):
            try: J = json.load(open(f, encoding='utf-8'))
            except ValueError as e: bad.append(f'{n}: {e}'); continue
            if '/tags/function/' in n: bad += [f'{n}: function {v} is missing' for v in J.get('values', []) if isinstance(v, str) and not v.startswith('#') and v not in have]
        if n.endswith('.mcfunction'):
            for i, l in enumerate(open(f, encoding='utf-8'), 1):
                l = l.strip()
                if l.startswith('/'): bad.append(f'{n}:{i}: no slash in front')
                if '$(' in l and not l.startswith('$'): bad.append(f'{n}:{i}: a line with $( ) starts with $')
                if not l.startswith('#'): bad += [f'{n}:{i}: function {v} is missing' for v in re.findall(r'(?:^|run |schedule )function ([a-z0-9_.-]+:[a-z0-9_./-]+)', l) if v not in have]
    return bad
def build(d, out):
    bad = check(d)
    if bad: raise ValueError('\n'.join(bad))
    P = info(d); M = dict(schemaVersion=1, id=P['id'], version=P.get('version', '1.0.0'), name=P.get('name', P['id']), description=P.get('about', ''), authors=[P.get('author', 'Speefe')], license='All rights reserved', environment='*', depends=dict(fabricloader='>=0.16', **{'fabric-resource-loader-v0': '*'}))
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z: z.writestr('fabric.mod.json', json.dumps(M, indent=1)); [z.write(f, n) for f, n in files(d)]
    print(f"{out}: {P['id']} {M['version']}, {len(files(d))} files, {os.path.getsize(out)} bytes")
def main(a):
    try:
        if a[:1] == ['check'] and len(a) == 2: b = check(a[1]); print('\n'.join('FAIL ' + x for x in b) or 'ok'); return int(bool(b))
        if a[:1] == ['build'] and len(a) == 3: build(a[1], a[2]); return 0
        if a[:1] in (['install'], ['remove']) and len(a) == 3:
            t = os.path.join(a[2], 'run', 'mods', os.path.basename(a[1]))
            if not os.path.isdir(os.path.dirname(t)): raise OSError('no mods folder in ' + a[2])
            if a[0] == 'install': shutil.copy(a[1], t); print('in', t)
            elif os.path.exists(t): os.remove(t); print('out', t)
            return 0
    except (OSError, ValueError, KeyError) as e: print('stopped:', e, file=sys.stderr); return 2
    print(__doc__); return 2
if __name__ == '__main__': sys.exit(main(sys.argv[1:]))
