"""Real Minecraft blocks, items, mobs and small structures, read at run time from the game file on this computer.

  python mc_assets.py list block|item|mob [part of a name]
  python mc_assets.py block NAME [key=value ...]        what the model is made of (faces, textures)
  python mc_assets.py item NAME
  python mc_assets.py mob NAME
  python mc_assets.py structure plan.json               check a structure plan
  python mc_assets.py preview plan.json NAME [NAME ...]  write a picture plan that shows them; render it with mc_thumb.py make

Nothing is copied: textures and models stay in the game file. In a picture plan use "models": [{"block": "lantern", "at": [x, y, z]},
{"item": "diamond_sword", "at": [...]}, {"mob": "zombie", "at": [...], "turn": 20}, {"structure": {"parts": [...]}, "at": [...]}].
Block and item shapes come from the game's model files. Mob shapes are not in model files (they are program code), so a few are
laid out here by hand and only their textures come from the game.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, json, math, sys, zipfile

A = 'assets/minecraft/'
GREEN, SPRUCE, BIRCH, WATER = '#79c05a', '#619961', '#80a755', '#3f76e4'
GLOW = dict(glowstone=3., sea_lantern=3., shroomlight=3., lantern=4., soul_lantern=3.5, torch=6., wall_torch=6., soul_torch=5., redstone_torch=2., lava=3., magma_block=1.2, jack_o_lantern=2., ochre_froglight=3., verdant_froglight=3., pearlescent_froglight=3., end_rod=4., beacon=2.5, crying_obsidian=1., sculk_sensor=.6, amethyst_cluster=1., fire=4., soul_fire=4., campfire=3., redstone_lamp=0.)
DEFAULTS = dict(axis='y', facing='south', half='bottom', shape='straight', lit='false', waterlogged='false', hanging='false', type='bottom', open='false', powered='false', face='floor', snowy='false', age='0', north='false', south='false', east='false', west='false', up='true', attached='false', extended='false', part='foot', hinge='left', mode='compare', delay='1', layers='1', level='0', thickness='tip', vertical_direction='up')
DIRS = dict(down=(0, -1, 0), up=(0, 1, 0), north=(0, 0, -1), south=(0, 0, 1), west=(-1, 0, 0), east=(1, 0, 0))
# mobs: (part, texture u, v, width, height, depth, x, y of the top, z, extra). Units are texture pixels, y up, front is -z... (game pixels)
HUMAN = [('head', 0, 0, 8, 8, 8, 0, 32, 0), ('body', 16, 16, 8, 12, 4, 0, 24, 0), ('arm', 40, 16, 4, 12, 4, -6, 24, 0), ('arm', 40, 16, 4, 12, 4, 6, 24, 0), ('leg', 0, 16, 4, 12, 4, -2, 12, 0), ('leg', 0, 16, 4, 12, 4, 2, 12, 0)]
MOBS = dict(
    zombie=dict(texture='entity/zombie/zombie.png', boxes=HUMAN, pose=dict(arm=-86)),
    skeleton=dict(texture='entity/skeleton/skeleton.png', boxes=HUMAN[:2] + [('arm', 40, 16, 2, 12, 2, -5, 24, 0), ('arm', 40, 16, 2, 12, 2, 5, 24, 0), ('leg', 0, 16, 2, 12, 2, -2, 12, 0), ('leg', 0, 16, 2, 12, 2, 2, 12, 0)], pose=dict(arm=-40)),
    creeper=dict(texture='entity/creeper/creeper.png', boxes=[('head', 0, 0, 8, 8, 8, 0, 26, 0), ('body', 16, 16, 8, 12, 4, 0, 18, 0)] + [('foot', 0, 16, 4, 6, 4, x, 6, z) for x in (-2, 2) for z in (-4, 4)], pose={}),
    enderman=dict(texture='entity/enderman/enderman.png', eyes='entity/enderman/enderman_eyes.png', boxes=[('head', 0, 0, 8, 8, 8, 0, 50, 0), ('body', 32, 16, 8, 12, 4, 0, 42, 0), ('arm', 56, 0, 2, 30, 2, -5, 42, 0), ('arm', 56, 0, 2, 30, 2, 5, 42, 0), ('leg', 56, 0, 2, 30, 2, -2, 30, 0), ('leg', 56, 0, 2, 30, 2, 2, 30, 0)], pose={}))


class Game:
    def __init__(self, jar):
        self.z = zipfile.ZipFile(jar); self.names = set(self.z.namelist()); self.jar = jar; self._m = {}

    def data(self, path):
        if path not in self.names: raise KeyError(f'NOTFOUND {path}')
        return json.loads(self.z.read(path))

    def has(self, texture): return f'{A}textures/{texture}.png' in self.names

    def model(self, ref):
        """A model with its parents folded in: (textures, elements, root parent, gui light)."""
        ref = ref.split(':')[-1]
        if ref in self._m: return self._m[ref]
        if ref.startswith('builtin/'): return {}, None, ref
        d = self.data(f'{A}models/{ref}.json'); T, E, root = self.model(d['parent']) if d.get('parent') else ({}, None, ref)
        T = {**T, **{k: (v.get('sprite') if isinstance(v, dict) else v) for k, v in d.get('textures', {}).items()}}
        self._m[ref] = (T, d.get('elements', E), root); return self._m[ref]

    def texture(self, T, name):
        for _ in range(8):
            if not name or not name.startswith('#'): break
            name = T.get(name[1:])
        return name.split(':')[-1] if name and not name.startswith('#') else None

    def variants(self, name, state=None):
        """The models of a block state: [(model, x turn, y turn)]."""
        d = self.data(f'{A}blockstates/{name}.json'); state = {k: str(v).lower() for k, v in (state or {}).items()}; full = {**DEFAULTS, **state}
        def pick(v): v = v[0] if isinstance(v, list) else v; return v['model'], v.get('x', 0), v.get('y', 0)
        if 'variants' in d:
            def score(key):
                s = 0
                for kv in filter(None, key.split(',')):
                    k, v = kv.split('=')
                    if k in state: s += 100 if state[k] == v else -1000
                    elif k in DEFAULTS: s += 1 if DEFAULTS[k] == v else -1
                return s
            return [pick(d['variants'][max(d['variants'], key=score)])]
        def true(w):
            if 'OR' in w: return any(true(x) for x in w['OR'])
            if 'AND' in w: return all(true(x) for x in w['AND'])
            return all(full.get(k, 'none') in str(v).split('|') for k, v in w.items())
        return [pick(p['apply']) for p in d['multipart'] if 'when' not in p or true(p['when'])]

    def block(self, name, state=None):
        """Faces of one block in block units 0..1 (x east, y up, z south): list of dict(p 4 corners, t 4 texture places, texture, tint, cull, glow)."""
        name = name.split(':')[-1]; tint = tint_of(name)
        if name in ('water', 'lava'): return cube_faces({k: f'block/{name}_still' for k in DIRS}, tint, GLOW.get(name, 0.))
        if f'{A}blockstates/{name}.json' not in self.names:                  # a texture name used as a block, such as quartz_block_side
            if self.has('block/' + name): return cube_faces({k: 'block/' + name for k in DIRS}, tint, GLOW.get(name, 0.))
            raise KeyError(f'NOTFOUND block {name}')
        out = []
        for model, rx, ry in self.variants(name, state):
            T, E, _ = self.model(model); seen = set()
            for e in E or []:
                (x1, y1, z1), (x2, y2, z2) = e['from'], e['to']
                for d, f in e.get('faces', {}).items():
                    tex = self.texture(T, f['texture'])
                    if not tex or not self.has(tex): continue
                    p = corners(d, x1, y1, z1, x2, y2, z2); u = f.get('uv') or default_uv(d, x1, y1, z1, x2, y2, z2); t = [(u[0], u[1]), (u[2], u[1]), (u[2], u[3]), (u[0], u[3])]; r = f.get('rotation', 0) // 90; t = [t[(i - r) % 4] for i in range(4)]
                    if e.get('rotation'): p = [tilt(q, e['rotation']) for q in p]
                    key = tuple(sorted(tuple(round(c, 3) for c in q) for q in p))
                    if key in seen: n = DIRS[d]; p = [tuple(c + n[i] * .03 for i, c in enumerate(q)) for q in p]      # an overlay on the same place
                    seen.add(key); cull = f.get('cullface'); cull = turn_dir(cull, rx, ry) if cull else None
                    out.append(dict(p=[tuple(c / 16 for c in turn(q, rx, ry)) for q in p], t=[(a / 16, b / 16) for a, b in t], texture=tex, tint=tint if 'tintindex' in f else None, cull=cull, glow=GLOW.get(name, 0.)))
        if not out: raise KeyError(f'NOTFOUND block model {name} has no faces (it is drawn by the program, for example a chest or a sign)')
        return out

    def full(self, name, state=None):
        """True for a whole cube with no holes: it hides the faces of its neighbours."""
        n = name.split(':')[-1]
        if any(k in n for k in ('leaves', 'glass', 'ice', 'water', 'slime', 'honey', 'spawner', 'grate')): return False
        try: F = self.block(n, state)
        except KeyError: return False
        return len({f['cull'] for f in F if f['cull']}) == 6 and all(c in (0., 1.) for f in F if f['cull'] for q in f['p'] for c in q)

    def item(self, name):
        """dict(layers=[textures]) for a flat item, or dict(block=name) for one that is a block in the hand."""
        name = name.split(':')[-1]; d = self.data(f'{A}items/{name}.json')['model']
        def find(x):
            if isinstance(x, dict):
                if isinstance(x.get('model'), str): return x['model']
                for k in ('on_false', 'fallback', 'model', 'cases', 'entries', 'models', 'base'):
                    r = find(x.get(k)) if k in x else None
                    if r: return r
            if isinstance(x, list):
                for y in x:
                    r = find(y)
                    if r: return r
        ref = find(d)
        if not ref: raise KeyError(f'NOTFOUND item {name} is drawn by the program')
        T, E, root = self.model(ref)
        if 'layer0' in T: return dict(layers=[self.texture(T, T[f'layer{i}']) for i in range(5) if f'layer{i}' in T])
        if E and f'{A}blockstates/{name}.json' in self.names: return dict(block=name)
        raise KeyError(f'NOTFOUND item {name} has no flat picture')

    def mob(self, name):
        if name not in MOBS: raise KeyError(f'NOTFOUND mob {name}: known are {", ".join(MOBS)}')
        m = MOBS[name]
        if f'{A}textures/{m["texture"]}' not in self.names: raise KeyError(f'NOTFOUND texture {m["texture"]}')
        return m

    def list(self, kind, part=''):
        if kind == 'mob': return [k for k in MOBS if part in k]
        d = f'{A}{"blockstates" if kind == "block" else "items"}/'
        return sorted(n[len(d):-5] for n in self.names if n.startswith(d) and n.endswith('.json') and part in n[len(d):])


def tint_of(name):
    if name in ('spruce_leaves',): return SPRUCE
    if name == 'birch_leaves': return BIRCH
    if name == 'water': return WATER
    if name in ('grass_block', 'short_grass', 'tall_grass', 'fern', 'large_fern', 'vine', 'sugar_cane') or name.endswith('_leaves') and name not in ('cherry_leaves', 'azalea_leaves', 'flowering_azalea_leaves', 'pale_oak_leaves'): return GREEN
    return None
def corners(d, x1, y1, z1, x2, y2, z2):
    """Top left, top right, bottom right, bottom left as seen from outside."""
    return dict(north=[(x2, y2, z1), (x1, y2, z1), (x1, y1, z1), (x2, y1, z1)], south=[(x1, y2, z2), (x2, y2, z2), (x2, y1, z2), (x1, y1, z2)], west=[(x1, y2, z1), (x1, y2, z2), (x1, y1, z2), (x1, y1, z1)], east=[(x2, y2, z2), (x2, y2, z1), (x2, y1, z1), (x2, y1, z2)], up=[(x1, y2, z1), (x2, y2, z1), (x2, y2, z2), (x1, y2, z2)], down=[(x1, y1, z2), (x2, y1, z2), (x2, y1, z1), (x1, y1, z1)])[d]
def default_uv(d, x1, y1, z1, x2, y2, z2):
    return dict(down=[x1, 16 - z2, x2, 16 - z1], up=[x1, z1, x2, z2], north=[16 - x2, 16 - y2, 16 - x1, 16 - y1], south=[x1, 16 - y2, x2, 16 - y1], west=[z1, 16 - y2, z2, 16 - y1], east=[16 - z2, 16 - y2, 16 - z1, 16 - y1])[d]
def tilt(p, r):
    """The turn of one element (cross shaped plants, torches on walls)."""
    o = r.get('origin', [8, 8, 8]); x, y, z = (p[i] - o[i] for i in range(3))
    for axis, ang in ([(r['axis'], r['angle'])] if 'axis' in r else [(k, r[k]) for k in ('x', 'y', 'z') if r.get(k)]):
        g = math.radians(ang); c, s = math.cos(g), math.sin(g); k = 1 / c if r.get('rescale') else 1
        if axis == 'x': y, z = (y * c - z * s) * k, (y * s + z * c) * k
        elif axis == 'y': x, z = (x * c + z * s) * k, (-x * s + z * c) * k
        else: x, y = (x * c - y * s) * k, (x * s + y * c) * k
    return x + o[0], y + o[1], z + o[2]
def turn(p, rx, ry):
    """The turn of a whole model, as a block state asks: first round x (up goes north), then round y (north goes east)."""
    x, y, z = p
    for _ in range(rx // 90 % 4): y, z = z, 16 - y
    for _ in range(ry // 90 % 4): x, z = 16 - z, x
    return x, y, z
def turn_dir(d, rx, ry):
    n = DIRS[d]; p = turn(tuple(8 + 8 * c for c in n), rx, ry); q = tuple(int(round((c - 8) / 8)) for c in p); return next(k for k, v in DIRS.items() if v == q)
def cube_faces(tex, tint=None, glow=0.):
    return [dict(p=[tuple(c / 16 for c in q) for q in corners(d, 0, 0, 0, 16, 16, 16)], t=[(0, 0), (1, 0), (1, 1), (0, 1)], texture=tex[d], tint=tint, cull=d, glow=glow) for d in DIRS]


def structure(plan):
    """A small build from a plan: parts is a list of {block, at [x, y, z], size [w, d, h], hollow, state}. z is up. Returns {(x, y, z): (block, state)}."""
    C = {}
    for i, q in enumerate(plan.get('parts', [])):
        if 'block' not in q or 'at' not in q: raise ValueError(f'structure part {i + 1} needs "block" and "at"')
        x, y, z = q['at']; w, d, h = q.get('size', [1, 1, 1])
        if any(not isinstance(v, int) for v in (x, y, z, w, d, h)): raise ValueError(f'structure part {i + 1}: at and size need whole numbers')
        if w * d * h > 40000 or min(w, d, h) < 1: raise ValueError(f'structure part {i + 1}: size from 1, at most 40000 blocks')
        for a in range(w):
            for b in range(d):
                for c in range(h):
                    if q.get('hollow') and 0 < a < w - 1 and 0 < b < d - 1 and 0 < c < h - 1: continue
                    if q['block'] == 'air': C.pop((x + a, y + b, z + c), None)
                    else: C[(x + a, y + b, z + c)] = (q['block'], tuple(sorted(q.get('state', {}).items())))
    return C


def check_models(M, game):
    """Problems in the "models" list of a picture plan, as texts."""
    bad = []
    for i, m in enumerate(M):
        try:
            if 'block' in m: game.block(m['block'], m.get('state'))
            elif 'item' in m: game.item(m['item'])
            elif 'mob' in m: game.mob(m['mob'])
            elif 'structure' in m:
                for b, s in set(structure(m['structure']).values()): game.block(b, dict(s))
            else: bad.append(f'model {i + 1} needs "block", "item", "mob" or "structure"')
        except (KeyError, ValueError) as e: bad.append(f'model {i + 1}: {e.args[0]}')
    return bad


def preview(names, game):
    """A picture plan with the named blocks, items and mobs in a row on a floor."""
    M = []; n = len(names)
    for i, name in enumerate(names):
        x = (i - (n - 1) / 2) * 1.8
        if name in MOBS: M.append(dict(mob=name, at=[x, 0, 0]))
        elif name in game.list('block'): M.append(dict(block=name, at=[x - .5, -.5, 0]))
        else: game.item(name); M.append(dict(item=name, at=[x, 0, .7]))
    d = max(5.5, (n * .9 + .8) / .5)
    return dict(mode='thumbnail', size=[1280, 720], seed=3, camera=dict(at=[0, -d, 2.6], look=[0, 0, .9], fov=55), sky=dict(colours=['#dff1ff', '#7cc7ff', '#2f86f0']), lights=[], back=dict(floor=dict(block='smooth_stone', z=0), lights=[dict(kind='SUN', at=[-5, -6, 9], to=[0, 0, 0], power=3.2, colour='#fff1d6', size=2)]), front=dict(figures=[], models=M, lights=[dict(kind='SUN', at=[-5, -6, 9], to=[0, 0, 0], power=3.2, colour='#fff1d6', size=2)]), grade=dict(saturation=1.1, contrast=1.05), samples=64)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True)
    q = s.add_parser('list'); q.add_argument('kind', choices=['block', 'item', 'mob']); q.add_argument('part', nargs='?', default='')
    q = s.add_parser('block'); q.add_argument('name'); q.add_argument('state', nargs='*')
    for k in ('item', 'mob'): s.add_parser(k).add_argument('name')
    s.add_parser('structure').add_argument('plan')
    q = s.add_parser('preview'); q.add_argument('plan'); q.add_argument('names', nargs='+')
    a = p.parse_args(argv)
    try:
        if __package__ in (None, ''): import os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import mc_thumb; G = Game(mc_thumb.jar()); print('game file:', G.jar, file=sys.stderr)
        if a.c == 'list': L = G.list(a.kind, a.part); print('\n'.join(L)); print(len(L), 'found', file=sys.stderr)
        elif a.c == 'block': F = G.block(a.name, dict(x.split('=', 1) for x in a.state)); print(json.dumps(dict(faces=len(F), textures=sorted({f['texture'] for f in F}), whole_cube=G.full(a.name), glow=F[0]['glow'])))
        elif a.c == 'item': print(json.dumps(G.item(a.name)))
        elif a.c == 'mob': m = G.mob(a.name); print(json.dumps(dict(texture=m['texture'], parts=len(m['boxes']), shape='laid out in this skill')))
        elif a.c == 'structure':
            C = structure(json.load(open(a.plan, encoding='utf-8')))
            for b, st in set(C.values()): G.block(b, dict(st))
            print(f'{len(C)} blocks, {len({b for b, _ in C.values()})} kinds')
        else: json.dump(preview(a.names, G), open(a.plan, 'w', encoding='utf-8'), indent=1); print('wrote', a.plan)
        return 0
    except (OSError, KeyError, ValueError) as e: print('stopped:', e.args[0] if e.args else e, file=sys.stderr); return 2


if __name__ == '__main__': sys.exit(main())
