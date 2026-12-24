"""Read the owner's own Minecraft: worlds, structures, block models, textures, skins and the game font. Read-only.

Commands: worlds [--root DIR ...]                      list worlds found on this computer
          find WORLD [--top 12]                        where players built the most in a world
          top WORLD X Z [--radius 24]                  ground height and main blocks around a spot
          blocks WORLD X0 Y0 Z0 X1 Y1 Z1               count the blocks in a box and name any that cannot be drawn
Nothing is written to a world. Game files are read from the installed game and never copied into a skill.
Exit code 0: done. 2: world, game files or arguments could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, collections, glob, gzip, io, json, math, os, re, struct, sys, zipfile, zlib
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import numpy as np
from PIL import Image
AIR = {'air', 'cave_air', 'void_air', 'light', 'barrier', 'structure_void', 'moving_piston'}
GROUND = re.compile(r'^(grass_block|dirt|coarse_dirt|rooted_dirt|podzol|mycelium|mud|stone|deepslate|granite|diorite|andesite|tuff|calcite|gravel|sand|red_sand|sandstone|red_sandstone|snow_block|powder_snow|clay|moss_block|pale_moss_block|terracotta|\w+_terracotta|ice|packed_ice|netherrack|end_stone|basalt|blackstone|soul_s\w+|\w+_ore|bedrock|dirt_path|farmland|water)$')
GLOW = {'glowstone': 1, 'sea_lantern': 1, 'shroomlight': 1, 'lantern': .95, 'soul_lantern': .6, 'copper_lantern': .9, 'torch': .9, 'wall_torch': .9, 'soul_torch': .6, 'soul_wall_torch': .6, 'jack_o_lantern': 1, 'lava': 1, 'magma_block': .3, 'end_rod': .9, 'beacon': 1, 'ochre_froglight': 1, 'verdant_froglight': 1, 'pearlescent_froglight': 1, 'campfire': .9, 'glow_lichen': .3, 'fire': 1, 'crying_obsidian': .5, 'nether_portal': .7, 'amethyst_cluster': .3}
LIT = ('redstone_lamp', 'furnace', 'smoker', 'blast_furnace', 'copper_bulb', 'candle')
TINT = {'grass': '#91bd59', 'foliage': '#77ab2f', 'birch': '#80a755', 'spruce': '#619961', 'water': '#3f76e4', 'lily': '#208030', 'stem': '#9ab03c', 'redstone': '#c00000'}
# ---------- NBT ----------
def nbt(b):
    """Decode Java NBT bytes into dicts, lists and numpy arrays."""
    p = 0
    def num(f, n): nonlocal p; v = struct.unpack_from('>'+f, b, p)[0]; p += n; return v
    def text(): nonlocal p; n = num('H', 2); s = b[p:p+n].decode('utf-8', 'replace'); p += n; return s
    def val(t):
        nonlocal p
        if t == 10:
            o = {}
            while True:
                k = num('b', 1)
                if k == 0: return o
                n = text(); o[n] = val(k)
        if t == 9: k = num('b', 1); n = num('i', 4); return [val(k) for _ in range(n)]
        if t == 8: return text()
        if t in (7, 11, 12): n = num('i', 4); d, z = {7: ('>i1', 1), 11: ('>i4', 4), 12: ('>i8', 8)}[t]; a = np.frombuffer(b, d, n, p); p += n*z; return a
        return num(*{1: ('b', 1), 2: ('h', 2), 3: ('i', 4), 4: ('q', 8), 5: ('f', 4), 6: ('d', 8)}[t])
    t = num('b', 1); text(); return val(t)
def unpack(b): return gzip.decompress(b) if b[:2] == b'\x1f\x8b' else zlib.decompress(b) if b[:1] == b'\x78' else b
# ---------- worlds ----------
def roots():
    h = os.path.expanduser('~'); a = os.environ.get('APPDATA', h); return [a+'/.minecraft/saves', h+'/curseforge/minecraft/Instances/*/saves', a+'/ModrinthApp/profiles/*/saves', a+'/PrismLauncher/instances/*/*/saves', h+'/Library/Application Support/minecraft/saves', h+'/.minecraft/saves']
def worlds(extra=()):
    out = []
    for r in list(extra)+roots():
        for p in sorted(glob.glob(os.path.join(r, '*', 'level.dat'))): out.append(os.path.dirname(p).replace('\\', '/'))
    return out
def world_path(w):
    if os.path.exists(os.path.join(w, 'level.dat')): return w
    m = [p for p in worlds() if os.path.basename(p).lower() == w.lower() or p.lower().endswith('/'+w.lower())]
    if not m: raise OSError('world not found: '+w)
    return m[0]
def regions(w, dim='overworld'):
    for p in (f'dimensions/minecraft/{dim}/region', {'overworld': 'region', 'the_nether': 'DIM-1/region', 'the_end': 'DIM1/region'}.get(dim, f'dimensions/{dim}/region')):
        if glob.glob(os.path.join(w, p, '*.mca')): return os.path.join(w, p)
    raise OSError('no region files for '+dim)
def chunk(f, i):
    f.seek(i*4); o = int.from_bytes(f.read(3), 'big')
    if not o: return None
    f.seek(o*4096); n, c = struct.unpack('>IB', f.read(5))
    if c & 128 or c == 4: return None               # stored outside, or LZ4: rare
    d = f.read(n-1); return nbt(d if c == 3 else unpack(d))
def section(s):
    """Palette and a 16x16x16 index array (y, z, x) for one section."""
    b = s.get('block_states')
    if not b: return None, None
    P = b['palette']; d = b.get('data')
    if d is None or len(P) == 1: return P, np.zeros((16, 16, 16), int)
    n = max(4, math.ceil(math.log2(len(P)))); k = 64//n; a = d.astype('>u8').astype(np.uint64); v = (a[:, None] >> (np.arange(k, dtype=np.uint64)*np.uint64(n))) & np.uint64((1 << n)-1); return P, v.reshape(-1)[:4096].reshape(16, 16, 16).astype(int)
def key(p):
    """Palette entry -> 'name[a=b,c=d]' without the minecraft: prefix."""
    q = p.get('Properties') or p.get('properties'); return p['Name'].replace('minecraft:', '')+('['+','.join(f'{k}={v}' for k, v in sorted(q.items()))+']' if q else '')
def name(s): return s.split('[')[0]
def props(s): return dict(x.split('=') for x in s[:-1].split('[')[1].split(',')) if '[' in s else {}
def read_box(w, box, dim='overworld'):
    """{(x, y, z): 'block[state]'} for a box in a world, air left out. Coordinates are relative to the box corner."""
    x0, y0, z0, x1, y1, z1 = [f(box[i], box[i+3]) for f in (min, max) for i in range(3)]; R = regions(world_path(w), dim); out = {}; fs = {}
    for cx in range(x0 >> 4, (x1 >> 4)+1):
        for cz in range(z0 >> 4, (z1 >> 4)+1):
            p = os.path.join(R, f'r.{cx >> 5}.{cz >> 5}.mca')
            if p not in fs: fs[p] = open(p, 'rb') if os.path.exists(p) else None
            c = fs[p] and chunk(fs[p], (cx & 31)+(cz & 31)*32)
            if not c: continue
            for s in c.get('sections', []):
                Y = s['Y']*16
                if Y+15 < y0 or Y > y1: continue
                P, v = section(s)
                if P is None: continue
                K = [key(p) for p in P]; keep = np.array([name(k) not in AIR for k in K])
                for y, z, x in np.argwhere(keep[v]):
                    X, Y_, Z = cx*16+int(x), Y+int(y), cz*16+int(z)
                    if x0 <= X <= x1 and y0 <= Y_ <= y1 and z0 <= Z <= z1: out[X-x0, Y_-y0, Z-z0] = K[v[y, z, x]]
    [f.close() for f in fs.values() if f]; return out
def read_structure(path):
    """.nbt structure block file or Sponge .schem -> the same dictionary."""
    d = nbt(unpack(open(path, 'rb').read()))
    if 'palette' in d and 'blocks' in d: K = [key(p) for p in d['palette']]; return {tuple(b['pos']): K[b['state']] for b in d['blocks'] if name(K[b['state']]) not in AIR}
    d = d.get('Schematic', d); W, L = int(d['Width']), int(d['Length']); B = d.get('Blocks', d); B = B if isinstance(B, dict) else d; pal = {int(v): k.replace('minecraft:', '') for k, v in (B.get('Palette') or d['Palette']).items()}; raw = (B['Data'] if 'Data' in B else d['BlockData']).tobytes(); out = {}; i = n = 0
    while n < len(raw):
        v = s = 0
        while True:
            c = raw[n]; n += 1; v |= (c & 127) << s; s += 7
            if c < 128: break
        if name(pal[v]) not in AIR: out[i % W, i//(W*L), i//W % L] = pal[v]
        i += 1
    return out
MADE = re.compile(r'(planks|_stairs|_slab|_door|_trapdoor|_fence|glass|wool|concrete|_bricks|quartz|lantern|torch|_bed$|bookshelf|crafting_table|furnace|chest|barrel|carpet|_wall$|_sign|polished_|smooth_|flower_pot|ladder|rail$)'); WILD = re.compile(r'(mossy_|infested|mineshaft|cobweb|deepslate_|oxidized|tuff_|sculk)')
def _scan(p):
    m = re.search(r'r\.(-?\d+)\.(-?\d+)\.mca', p); out = []
    with open(p, 'rb') as f:
        for i in range(1024):
            try: c = chunk(f, i)
            except (ValueError, KeyError, struct.error, zlib.error, IndexError): continue
            if not c or not c.get('InhabitedTime'): continue
            n = 0; kinds = collections.Counter(); ys = []
            for s in c.get('sections', []):
                P, v = section(s)
                if not P or len(P) < 2: continue
                b = np.bincount(v.reshape(-1), minlength=len(P))
                for j, q in enumerate(P):
                    k = q['Name'].replace('minecraft:', '')
                    if MADE.search(k) and not WILD.search(k): kinds[k] += int(b[j]); n += int(b[j]); ys += [s['Y']*16+8]*int(b[j] > 0)
            if n > 40: out.append((n*min(len(kinds), 14), n, (int(m[1])*32+i % 32)*16+8, int(np.median(ys)), (int(m[2])*32+i//32)*16+8, c['InhabitedTime']//1200, [k for k, _ in kinds.most_common(6)]))
    return out
def find(w, top=12, dim='overworld'):
    with ProcessPoolExecutor(min(12, (os.cpu_count() or 2))) as ex: r = sorted((x for y in ex.map(_scan, glob.glob(regions(world_path(w), dim)+'/*.mca')) for x in y), reverse=True)
    out = []
    for x in r:
        if all(abs(x[2]-y[2])+abs(x[4]-y[4]) > 48 for y in out): out.append(x)
        if len(out) >= top: break
    return out
def ground(cells):
    g = {}
    for (x, y, z), k in cells.items():
        if GROUND.match(name(k)) and y > g.get((x, z), -999): g[x, z] = y
    return g
# ---------- game files ----------
def find_jar():
    h = os.path.expanduser('~'); a = os.environ.get('APPDATA', h); c = [os.environ.get('MC_JAR', '')]
    for p in (a+'/.minecraft/versions/*/*.jar', h+'/curseforge/minecraft/Install/versions/*/*.jar', h+'/.gradle/caches/fabric-loom/*/minecraft-client.jar', a+'/ModrinthApp/meta/versions/*/*.jar', a+'/PrismLauncher/libraries/com/mojang/minecraft/*/*client.jar', h+'/.minecraft/versions/*/*.jar', h+'/Library/Application Support/minecraft/versions/*/*.jar'): c += sorted(glob.glob(p), key=os.path.getmtime, reverse=True)
    best = (0, '')
    for p in c:
        if p and os.path.exists(p) and os.path.getsize(p) > 5e6:
            with zipfile.ZipFile(p) as z: n = sum(x.startswith('assets/minecraft/blockstates/') for x in z.namelist())
            if n and p == c[0]: return p.replace('\\', '/')
            best = max(best, (n, p))
    if best[0]: return best[1].replace('\\', '/')          # the jar that knows the most blocks is the newest
    raise OSError('no Minecraft client jar found. Start the game once, or set MC_JAR to its path')
DIRS = {'down': (0, -1, 0), 'up': (0, 1, 0), 'north': (0, 0, -1), 'south': (0, 0, 1), 'west': (-1, 0, 0), 'east': (1, 0, 0)}
def corners(f, a, b):
    """Face corners in the order of uv (u0,v0) (u1,v0) (u1,v1) (u0,v1), seen from outside."""
    x, y, z = a; X, Y, Z = b
    return {'north': [(X, Y, z), (x, Y, z), (x, y, z), (X, y, z)], 'south': [(x, Y, Z), (X, Y, Z), (X, y, Z), (x, y, Z)], 'west': [(x, Y, z), (x, Y, Z), (x, y, Z), (x, y, z)], 'east': [(X, Y, Z), (X, Y, z), (X, y, z), (X, y, Z)], 'up': [(x, Y, z), (X, Y, z), (X, Y, Z), (x, Y, Z)], 'down': [(x, y, Z), (X, y, Z), (X, y, z), (x, y, z)]}[f]
def auto_uv(f, a, b):
    x, y, z = a; X, Y, Z = b; return {'north': (16-X, 16-Y, 16-x, 16-y), 'south': (x, 16-Y, X, 16-y), 'west': (z, 16-Y, Z, 16-y), 'east': (16-Z, 16-Y, 16-z, 16-y), 'up': (x, z, X, Z), 'down': (x, 16-Z, X, 16-z)}[f]
def turn(v, x, y, c=8.):
    v = np.array(v, float)-c
    for _ in range(int(x)//90 % 4): v = np.stack([v[..., 0], v[..., 2], -v[..., 1]], -1)
    for _ in range(int(y)//90 % 4): v = np.stack([-v[..., 2], v[..., 1], v[..., 0]], -1)
    return v+c
@lru_cache(None)
def faced(g, x, y): return next(h for h, z in DIRS.items() if np.allclose(turn(np.array(DIRS[g], float), x, y, 0), z))
DYE = {'white': '#f9fffe', 'orange': '#f9801d', 'magenta': '#c74ebd', 'light_blue': '#3ab3da', 'yellow': '#fed83d', 'lime': '#80c71f', 'pink': '#f38baa', 'gray': '#474f52', 'light_gray': '#9d9d97', 'cyan': '#169c9c', 'purple': '#8932b8', 'blue': '#3c44aa', 'brown': '#835432', 'green': '#5e7c16', 'red': '#b02e26', 'black': '#1d1d21'}
class Game:
    """Block states, models and textures from a client jar, with optional resource packs laid over it."""
    def __init__(s, jar=None, packs=()): s.jar = jar or find_jar(); s.zs = [zipfile.ZipFile(p) for p in list(packs)+[s.jar]]; s.names = [set(z.namelist()) for z in s.zs]; s._m = {}; s._t = {}; s._b = {}; s.missing = collections.Counter()
    def read(s, p):
        for z, n in zip(s.zs, s.names):
            if p in n: return z.read(p)
        return None
    def js(s, p): b = s.read('assets/minecraft/'+p+'.json'); return json.loads(b) if b else None
    def image(s, t):
        """First frame of a texture as RGBA."""
        if t not in s._t:
            b = s.read('assets/minecraft/textures/'+t+'.png'); im = Image.open(io.BytesIO(b)).convert('RGBA') if b else None
            if im and im.height > im.width and im.height % im.width == 0 and s.read('assets/minecraft/textures/'+t+'.png.mcmeta'): im = im.crop((0, 0, im.width, im.width))
            s._t[t] = im
        return s._t[t]
    def alpha(s, t):
        """0 solid, 1 cut out, 2 see-through."""
        im = s.image(t); a = np.asarray(im)[..., 3] if im else np.array([255]); return 0 if a.min() > 250 else 2 if ((a > 10) & (a < 245)).mean() > .1 else 1
    def model(s, m):
        m = m.replace('minecraft:', '')
        if m not in s._m:
            d = s.js('models/'+m) or {}; p = s.model(d['parent']) if d.get('parent') and not d['parent'].startswith('builtin') else {}; s._m[m] = {'textures': {**p.get('textures', {}), **d.get('textures', {})}, 'elements': d.get('elements', p.get('elements'))}
        return s._m[m]
    def tex(s, T, r):
        for _ in range(12):
            if isinstance(r, dict): r = r.get('sprite', '')
            if not r.startswith('#') and r not in T: return r.replace('minecraft:', '')
            r = T.get(r.lstrip('#'), 'missing') if r.lstrip('#') in T else r.replace('minecraft:', '')
            if not isinstance(r, dict) and '/' in r and not r.startswith('#'): return r.replace('minecraft:', '')
        return 'missing'
    def pick(s, st, rnd):
        d = s.js('blockstates/'+name(st)); P = props(st)
        if not d: return []
        ok = lambda w: any(ok(q) for q in w['OR']) if 'OR' in w else all(ok(q) for q in w['AND']) if 'AND' in w else all(str(P.get(k, 'false')) in str(v).lower().split('|') for k, v in w.items())
        one = lambda v: v[rnd % len(v)] if isinstance(v, list) else v
        if 'variants' in d:
            for k, v in d['variants'].items():
                if all(P.get(q.split('=')[0]) == q.split('=')[1] for q in k.split(',') if '=' in q): return [one(v)]
            return [one(next(iter(d['variants'].values())))]
        return [one(c['apply']) for c in d.get('multipart', []) if 'when' not in c or ok({k: (str(v).lower() if not isinstance(v, list) else v) for k, v in c['when'].items()})]
    def tint(s, n, i):
        if i is None or i < 0 or n.startswith(('cherry_l', 'azalea_l', 'flowering_a', 'pale_oak_l')): return (1, 1, 1)
        k = 'birch' if n == 'birch_leaves' else 'spruce' if n == 'spruce_leaves' else 'lily' if n == 'lily_pad' else 'redstone' if n == 'redstone_wire' else 'stem' if 'stem' in n else 'water' if 'cauldron' in n else 'foliage' if 'leaves' in n or n == 'vine' else 'grass'; h = TINT[k]; return tuple(int(h[j:j+2], 16)/255 for j in (1, 3, 5))
    def box(s, a, b, t, u, v, w, h, d, tw=64, th=64):
        """A box with skin-style unwrapping: used for chests and players."""
        R = {'west': (u, v+d, u+d, v+d+h), 'south': (u+d, v+d, u+d+w, v+d+h), 'east': (u+d+w, v+d, u+2*d+w, v+d+h), 'north': (u+2*d+w, v+d, u+2*d+2*w, v+d+h), 'up': (u+d, v, u+d+w, v+d), 'down': (u+d+w, v, u+d+2*w, v+d)}
        return [(np.array(corners(f, a, b), float), np.array([(q[0]/tw, q[1]/th), (q[2]/tw, q[1]/th), (q[2]/tw, q[3]/th), (q[0]/tw, q[3]/th)]), t, None, (1, 1, 1), f) for f, q in R.items()]
    def bake(s, st, rnd=0):
        """Faces of one block state: (4 corners in 0..16, 4 uvs, texture, cull direction, tint, side), and whether it is a full solid cube."""
        k = (st, rnd % 4)
        if k in s._b: return s._b[k]
        n = name(st); F = []; solid = False
        if n in ('water', 'lava'): s._b[k] = ([], False); return s._b[k]
        for v in s.pick(st, rnd):
            M = s.model(v['model']); X, Y = v.get('x', 0), v.get('y', 0); E = M['elements']
            if E is None and 'chest' in n:
                P = props(st); t = 'entity/chest/'+('ender' if 'ender' in n else 'trapped' if 'trapped' in n else 'normal'); Y = {'south': 0, 'west': 90, 'north': 180, 'east': 270}[P.get('facing', 'north')]
                fl = lambda q: [(c, np.stack([u[:, 0], u[:, 1]], 1), *r) for c, u, *r in q]; Q = s.box((1, 0, 1), (15, 10, 15), t, 0, 19, 14, 10, 14)+s.box((1, 9, 1), (15, 14, 15), t, 0, 0, 14, 5, 14)+s.box((7, 7, 15), (9, 11, 16), t, 0, 0, 2, 4, 1); F += [(turn(c, 0, Y), u, *r) for c, u, *r in fl(Q)]; continue
            if E is None and n.endswith(('banner', 'head', 'skull', 'shulker_box', 'decorated_pot')):      # drawn by game code, not by a model file
                P = props(st); wall = '_wall_' in n; Y = {'south': 0, 'west': 90, 'north': 180, 'east': 270}.get(P.get('facing'), int(P.get('rotation', 0))*22.5)
                if n.endswith('banner'):
                    h = DYE.get(re.sub('_(wall_)?banner', '', n), '#ffffff'); q = 2/3; z0, y0 = (.5, -12.6) if wall else (8, 3.2); Q = [(np.stack([8+(c[:, 0]-10)*q, y0+c[:, 1]*q, z0+c[:, 2]*q], 1), *r[:3], tuple(int(h[j:j+2], 16)/255 for j in (1, 3, 5)), r[4]) for c, *r in s.box((0, 0, 0), (20, 40, 1), 'entity/banner/banner_base', 0, 0, 20, 40, 1)]
                elif n.endswith('shulker_box'): t = 'entity/shulker/'+n.replace('_box', '').replace('shulker', 'shulker') if n == 'shulker_box' else 'entity/shulker/shulker_'+n[:-12]; Q = s.box((0, 0, 0), (16, 8, 16), t, 0, 28, 16, 8, 16)+s.box((0, 4, 0), (16, 16, 16), t, 0, 0, 16, 12, 16)
                elif n.endswith('pot'): Q = [(np.array(corners(f, (1, 0, 1), (15, 16, 15)), float), np.array([(0, 0), (1, 0), (1, 1), (0, 1)], float), 'entity/decorated_pot/decorated_pot_side', None, (1, 1, 1), f) for f in DIRS]
                else: t = {'zombie': 'entity/zombie/zombie', 'creeper': 'entity/creeper/creeper', 'skeleton': 'entity/skeleton/skeleton'}.get(n.split('_')[0], 'entity/player/wide/steve'); a, b = ((4, 4, 0), (12, 12, 8)) if wall else ((4, 0, 4), (12, 8, 12)); Q = s.box(a, b, t, 0, 0, 8, 8, 8, 64, s.image(t).height if s.image(t) else 64)
                r = math.radians(Y); rot = lambda c: np.stack([8+(c[:, 0]-8)*math.cos(r)-(c[:, 2]-8)*math.sin(r), c[:, 1], 8+(c[:, 0]-8)*math.sin(r)+(c[:, 2]-8)*math.cos(r)], 1); F += [(rot(c), *z) for c, *z in Q]; continue
            for e in E or []:
                a, b = e['from'], e['to']; ro = e.get('rotation')
                for f, q in e.get('faces', {}).items():
                    c = np.array(corners(f, a, b), float); u = q.get('uv') or auto_uv(f, a, b); U = np.array([(u[0], u[1]), (u[2], u[1]), (u[2], u[3]), (u[0], u[3])], float)/16; U = np.roll(U, q.get('rotation', 0)//90, 0)
                    if ro:
                        o = np.array(ro.get('origin', (8, 8, 8)), float)
                        for ax, an in ([(ro['axis'], ro['angle'])] if 'axis' in ro else [(k2, ro[k2]) for k2 in 'xyz' if ro.get(k2)]):
                            i = 'xyz'.index(ax); j, l = [(1, 2), (2, 0), (0, 1)][i]; r = math.radians(an); w = c-o; w2 = w.copy(); w2[:, j] = w[:, j]*math.cos(r)-w[:, l]*math.sin(r); w2[:, l] = w[:, j]*math.sin(r)+w[:, l]*math.cos(r)
                            if ro.get('rescale'): w2[:, [j, l]] /= math.cos(r) if abs(an) <= 45 else 1
                            c = w2+o
                    c = turn(c, X, Y); d = lambda g: faced(g, X, Y); g = d(f); cu = q.get('cullface'); cu = d({'bottom': 'down', 'top': 'up'}.get(cu, cu)) if cu else None
                    if v.get('uvlock') and (X or Y) and not ro:
                        lo, hi = c.min(0), c.max(0); w = auto_uv(g, lo, hi); C2 = np.array(corners(g, lo, hi)); W = np.array([(w[0], w[1]), (w[2], w[1]), (w[2], w[3]), (w[0], w[3])])/16; U = np.array([W[np.abs(C2-p).sum(1).argmin()] for p in c])
                    F.append((c, U, s.tex(M['textures'], q['texture']), cu, s.tint(n, q.get('tintindex')), g))
                if not ro and tuple(a) == (0, 0, 0) and tuple(b) == (16, 16, 16) and len(e['faces']) == 6 and all(s.alpha(s.tex(M['textures'], q['texture'])) == 0 for q in e['faces'].values()): solid = True
        F = [f for f in F if s.image(f[2])]
        if not F: s.missing[n] += 1
        s._b[k] = (F, solid); return s._b[k]
    def skin_parts(s, slim=False):
        """Player parts in pixels: name -> (pivot, parent, faces). Arms and legs bend at the elbow and knee."""
        w = 3 if slim else 4; out = {}
        def limb(n, pv, par, lo, hi, u, v, dims, ou, ov, cut=0, g=.25):
            W, H, D = dims; F = []
            for (U, V), q in (((u, v), 0), ((ou, ov), g)):
                fs = s.box([lo[i]-q for i in range(3)], [hi[i]+q for i in range(3)], 'skin', U, V, W, H, D)
                if cut:
                    r = []
                    for c, uv, t, _, ti, f in fs:
                        uv = uv.copy()
                        if f not in ('up', 'down'): h = 6/64; uv[:2, 1] = (V+D+(6 if cut == 2 else 0))/64; uv[2:, 1] = uv[0, 1]+h
                        elif (f == 'down') == (cut == 1): uv[:, 1] = (V+D+5.5)/64; uv[:, 0] = np.linspace(U+D+.5, U+D+W-.5, 4)/64
                        r.append((c, uv, t, _, ti, f))
                    fs = r
                F += [(c-np.array(pv, float), *z) for c, *z in fs]
            out[n] = (pv, par, F)
        limb('body', (0, 12, 0), None, (-4, 12, -2), (4, 24, 2), 16, 16, (8, 12, 4), 16, 32); limb('head', (0, 24, 0), 'body', (-4, 24, -4), (4, 32, 4), 0, 0, (8, 8, 8), 32, 0, 0, .5)
        for side, sx, (u, v), (ou, ov), (lu, lv), (lou, lov) in (('right', -1, (40, 16), (40, 32), (0, 16), (0, 32)), ('left', 1, (32, 48), (48, 48), (16, 48), (0, 48))):
            x0, x1 = sorted((sx*4, sx*(4+w))); m = sx*(4+w/2); limb(side+'_arm', (m, 22, 0), 'body', (x0, 18, -2), (x1, 24, 2), u, v, (w, 12, 4), ou, ov, 1); limb(side+'_fore', (m, 18, 0), side+'_arm', (x0, 12, -2), (x1, 18, 2), u, v, (w, 12, 4), ou, ov, 2)
            x0, x1 = sorted((0, sx*4)); limb(side+'_leg', (sx*2, 12, 0), None, (x0, 6, -2), (x1, 12, 2), lu, lv, (4, 12, 4), lou, lov, 1); limb(side+'_shin', (sx*2, 6, 0), side+'_leg', (x0, 0, -2), (x1, 6, 2), lu, lv, (4, 12, 4), lou, lov, 2)
        return out
    def glyphs(s, txt):
        """Pixels of each letter in the game's own font: list of sets of (x, y up), and the total width."""
        im = s.image('font/ascii'); a = np.asarray(im)[..., 3] > 100; g = im.width//16; out = []; x = 0
        for ch in txt:
            o = ord(ch); m = a[o//16*g:o//16*g+g, o % 16*g:o % 16*g+g] if o < 128 else np.zeros((g, g), bool)
            if ch == ' ' or not m.any(): x += 4; continue
            c = np.where(m.any(0))[0].max()+1; out.append({(x+int(i), g-1-int(j)) for j, i in np.argwhere(m)}); x += c+1
        return out, max(0, x-1)
def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='c', required=True)
    q.add_parser('worlds').add_argument('--root', action='append', default=[]); f = q.add_parser('find'); f.add_argument('world'); f.add_argument('--top', type=int, default=12)
    t = q.add_parser('top'); t.add_argument('world'); t.add_argument('x', type=int); t.add_argument('z', type=int); t.add_argument('--radius', type=int, default=24); b = q.add_parser('blocks'); b.add_argument('world'); b.add_argument('box', type=int, nargs=6); a = p.parse_args(argv)
    try:
        if a.c == 'worlds': [print(w) for w in worlds(a.root)]
        if a.c == 'find': [print(f'x {x} y {y} z {z}: {n} placed blocks, {mi} min played, {", ".join(k)}') for _, n, x, y, z, mi, k in find(a.world, a.top)]
        if a.c == 'top': r = a.radius; c = read_box(a.world, (a.x-r, -64, a.z-r, a.x+r, 319, a.z+r)); g = ground(c); v = sorted(g.values()); print('ground y', v[len(v)//10]-64, 'to', v[-len(v)//10]-64, 'highest block', max(y for _, y, _ in c)-64); print(collections.Counter(name(k) for (x, y, z), k in c.items() if y >= g.get((x, z), 0)).most_common(14))
        if a.c == 'blocks':
            c = read_box(a.world, a.box); G = Game(); [G.bake(k) for k in set(c.values()) if name(k) not in ('water', 'lava')]; print(collections.Counter(map(name, c.values())).most_common(20)); print('cannot be drawn:', sorted(G.missing) or 'none')
        return 0
    except (OSError, ValueError, KeyError, IndexError, struct.error, zipfile.BadZipFile) as e: print('cannot read:', repr(e), file=sys.stderr); return 2
if __name__ == '__main__': sys.exit(main())
