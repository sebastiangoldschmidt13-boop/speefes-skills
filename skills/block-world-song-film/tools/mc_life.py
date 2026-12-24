"""Life for a Minecraft scene: moving textures, cracks and flying bits of block, petals, portal dust, animals, wall pictures and the game's own sounds.

block_film.py uses this file. Commands to look things up:
  mc_life.py sounds block.stone.break     files the game plays for an event (a part of the name lists events)
  mc_life.py moving                       textures with moving frames
  mc_life.py animals                      animals this tool can draw, and their variants
Everything is read from the owner's installed game while it runs. Nothing of the game is stored in the skill.
Exit code 0: found. 1: nothing found. 2: the game files could not be read.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, math, os, random, sys
import numpy as np
PX = .9375/16; TAU = 2*math.pi
sm = lambda u: (lambda x: x*x*(3-2*x))(min(1, max(0, u)))


# ---------- moving textures
def strip(G, t):
    """(whole strip as a picture, number of frames, [(frame, ticks)]) for a texture with moving frames, else None."""
    import io
    from PIL import Image
    p = 'assets/minecraft/textures/'+t+'.png'; b = G.read(p+'.mcmeta'); b = b and json.loads(b).get('animation')
    if b is None: return None
    im = Image.open(io.BytesIO(G.read(p))).convert('RGBA'); n = im.height//im.width
    if n < 2 or im.height % im.width: return None
    d = b.get('frametime', 1); return im, n, [(f, d) if isinstance(f, int) else (f['index'], f.get('time', d)) for f in b.get('frames', range(n))]


def beats(order, seconds, loop):
    """[(second, frame)] over the film at 20 ticks a second. A looping film gets a whole number of rounds, so the seam does not jump."""
    C = sum(d for _, d in order)/20; k = C and seconds/C; r = max(1, round(k))/k if loop and k > .6 else 1; o = []; t = 0.
    while t < seconds:
        for f, d in order: o.append((t, f)); t += d/20/r
    return [q for q in o if q[0] < seconds]


# ---------- mining: one clock for the arm, the cracks, the bits and the sound
SWING = 2.2  # strokes per second of the pose "mine"


def hits(p):
    """Times at which the tool of a player meets the block."""
    o = []
    for a, b in zip(p['keys'], p['keys'][1:]):
        if a.get('pose') == 'mine': o += [round((n+.4545)/SWING, 4) for n in range(int(a['t']*SWING)-1, int(b['t']*SWING)+2) if a['t']+.1 <= (n+.4545)/SWING < b['t']]
    return o


def digs(P):
    """The plan's "mining" list with real times: start, end, the strokes and the ten crack steps."""
    o = []; who = {p.get('name'): p for p in P.get('players', [])}
    for m in P.get('mining', []):
        p = who.get(m.get('by')); H = [t for t in hits(p) if m.get('start', 0) <= t <= m.get('end', 1e9)] if p else []; H = H or [m['start']+(m['end']-m['start'])*(i+.5)/6 for i in range(6)] if 'end' in m or H else H
        if not H: raise ValueError(f"mining {m.get('block')}: give start and end, or by = a player who mines at that time")
        end = H[-1]; first = m.get('first', 0); st = [(round(H[min(len(H)-1, int(len(H)*i/10))], 4), i) for i in range(first, 10)]; o.append({**m, 'hits': H, 'start': H[0], 'end': end, 'cracks': sorted({t: i for t, i in st}.items())})
    return o


def bit_texture(G, state):
    """The texture the game throws around when this block breaks."""
    n = state.split('[')[0]
    for v in G.pick(state, 0):
        T = G.model(v['model'])['textures']; r = T.get('particle')
        if r: return G.tex(T, r)
    return 'block/'+n if G.image('block/'+n) else 'block/stone'


def throw(R, at, n, t, power=1., floor=None, life=(.45, .9), spread=.32):
    """n small pieces from a point: [(start, [(x, y, z)...] per 1/30 s, size)] under gravity, bouncing once on the floor."""
    o = []
    for _ in range(n):
        a = R.uniform(0, TAU); v = np.array([math.cos(a)*R.uniform(.4, 1.9), R.uniform(1., 3.4), math.sin(a)*R.uniform(.4, 1.9)])*power; p = np.array(at, float)+[R.uniform(-spread, spread) for _ in range(3)]; L = R.uniform(*life); q = []
        for _ in range(int(L*30)):
            q.append(p.round(3).tolist()); p = p+v/30; v = v*.985+np.array([0, -13/30, 0])
            if floor is not None and p[1] < floor+.05 and v[1] < 0: p[1] = floor+.05; v = v*[.5, -.28, .5]
        o.append((t, q, R.uniform(.07, .14)))
    return o


# ---------- things that float in the air of a place
def air(cells, G, P, s, seed=5):
    """Petals under cherry leaves, dust at portals, flames on torches, letters around enchanting tables: made from the blocks that are there."""
    R = random.Random(seed); L = P['seconds']; o = []; W = s.get('life', {}); by = {}; loop = P.get('loop', True)
    for p, k in cells.items(): by.setdefault(k.split('[')[0], []).append((p, k))
    free = lambda p: p not in cells
    def flow(tex, n, life, path, size, tint=(1, 1, 1), glow=0.):
        for i in range(n):
            t = R.uniform(0, L) if loop else R.uniform(-life, L); T = life*R.uniform(.8, 1.2); f = path(); N = int(T*30); q = [f(j/N) for j in range(N+1)]; z = size*R.uniform(.75, 1.25)
            fade = [min(1, j/N/.12, (1-j/N)/.2) for j in range(N+1)]; o.append(dict(tex=R.choice(tex), t=t, path=[np.round(v, 3).tolist() for v in q], size=[round(z*f, 4) for f in fade], tint=tint, glow=glow, face=1, wrap=loop))
    lv = [p for p, _ in by.get('cherry_leaves', []) if free((p[0], p[1]-1, p[2]))]
    if lv:
        def petal():
            p = R.choice(lv); a, b, d = R.uniform(0, TAU), R.uniform(.25, .7), R.uniform(3.5, 6); x, z = p[0]+R.random(), p[2]+R.random(); return lambda u: (x+b*math.sin(a+u*9)+u*1.6, p[1]-.1-d*u, z+b*math.cos(a*2+u*7))
        flow([f'particle/cherry_{i}' for i in range(12)], W.get('petals', min(46, 8+len(lv)//2)), 3.4, petal, .24)
    po = [(p, 'axis=z' in k) for p, k in by.get('nether_portal', [])]
    if po:
        for c in ((.72, .22, 1.), (.50, .12, .92), (.90, .45, 1.)):
            def mote():
                (x, y, z), ax = R.choice(po); a, b = R.random(), R.random(); e = R.choice((-1, 1))*R.uniform(.7, 2.2); w = [R.uniform(-.5, .5) for _ in range(2)]
                def f(u): d = e*(1-u)**1.5; return (x+.5+(d if ax else a-.5+w[0]*(1-u)), y+b+w[1]*(1-u), z+.5+(a-.5+w[0]*(1-u) if ax else d))
                return f
            flow(['particle/generic_'+str(i) for i in (3, 4, 5, 6)], W.get('portal', 60)//3, 1.4, mote, .20, c, 2.4)
    fi = [(p, k) for n in ('torch', 'wall_torch', 'soul_torch', 'soul_wall_torch') for p, k in by.get(n, [])]
    if fi:
        def flame():
            p, k = R.choice(fi); d = {'east': (-.27, 0), 'west': (.27, 0), 'south': (0, -.27), 'north': (0, .27)}.get(k.split('facing=')[-1][:5].strip(']').split(',')[0], (0, 0)); y = .92 if 'wall' in k else .7; return lambda u: (p[0]+.5+d[0], p[1]+y+.10*u, p[2]+.5+d[1])
        flow(['particle/flame'], W.get('flames', min(40, 6*len(fi))), .8, flame, .20, (1, 1, 1), 2.2)
    te = [p for p, _ in by.get('enchanting_table', [])]; bk = [p for p, _ in by.get('bookshelf', []) if any(math.dist(p, q) < 5 for q in te)]
    if te and bk:
        def rune():
            q = R.choice(te); p = R.choice([b for b in bk if math.dist(b, q) < 5]); a = [R.uniform(-.4, .4) for _ in range(3)]; return lambda u: tuple((p[i]+.5+a[i])*(1-u)+(q[i]+(.5, 1.15, .5)[i])*u+(.5*math.sin(math.pi*u) if i == 1 else 0) for i in range(3))
        flow(['particle/sga_'+c for c in 'abcdefghijklmnopqrstuvwxyz'], W.get('letters', 34), 1.5, rune, .26, (.86, .80, 1.), 1.6)
    la = [p for p, _ in by.get('lava', []) if free((p[0], p[1]+1, p[2]))]
    if la:
        def spit(): p = R.choice(la); a, b, h = R.uniform(-1, 1), R.uniform(-1, 1), R.uniform(.5, 1.5); return lambda u: (p[0]+.5+a*u, p[1]+.9+4*h*u*(1-u), p[2]+.5+b*u)
        flow(['particle/lava'], W.get('sparks', min(24, 4+len(la)//2)), .9, spit, .20, (1, 1, 1), 2.6)
    return o


PLANTS = ('grass', 'fern', 'poppy', 'dandelion', 'tulip', 'orchid', 'allium', 'bluet', 'daisy', 'cornflower', 'lily_of', 'sunflower', 'lilac', 'peony', 'rose_bush', 'pink_petals', 'wheat', 'carrots', 'sapling', 'bush', 'vine', 'sugar_cane', 'wildflowers', 'eyeblossom', 'torchflower', 'roots', 'sprouts')


def sways(n): return 1. if any(q in n for q in PLANTS) and 'block' not in n and 'potted' not in n else .22 if n.endswith('_leaves') else 0.


# ---------- animals. Sizes are the ones the game draws: (u, v, x, y, z, width, height, depth, grow, turn) in its own axes (y down, face to minus z)
LEG = lambda u, v, w, h, d, *P: {n: (p, [(u, v, -w/2, 0, -d/2, w, h, d, 0, 0)]) for n, p in zip(('leg_a', 'leg_b', 'leg_c', 'leg_d'), P)}
ANIMALS = {
 'pig': dict(tex='entity/pig/pig_{}', kinds=('temperate',), size=(64, 64), leg=6, parts={'head': ((0, 12, -6), [(0, 0, -4, -4, -8, 8, 8, 8, 0, 0), (16, 16, -2, 0, -9, 4, 3, 1, 0, 0)]), 'body': ((0, 11, 2), [(28, 8, -5, -10, -7, 10, 16, 8, 0, 90)]), **LEG(0, 16, 4, 6, 4, (-3, 18, 7), (3, 18, 7), (3, 18, -5), (-3, 18, -5))}),
 'cow': dict(tex='entity/cow/cow_{}', kinds=('temperate',), size=(64, 64), leg=12, parts={'head': ((0, 4, -8), [(0, 0, -4, -4, -6, 8, 8, 6, 0, 0), (1, 33, -3, 1, -7, 6, 3, 1, 0, 0), (22, 0, -5, -5, -5, 1, 3, 1, 0, 0), (22, 0, 4, -5, -5, 1, 3, 1, 0, 0)]), 'body': ((0, 5, 2), [(18, 4, -6, -10, -7, 12, 18, 10, 0, 90), (52, 0, -2, 2, -8, 4, 6, 1, 0, 90)]), **LEG(0, 16, 4, 12, 4, (-4, 12, 7), (4, 12, 7), (4, 12, -5), (-4, 12, -5))}),
 'sheep': dict(tex='entity/sheep/sheep', kinds=('white', 'pink', 'black', 'gray', 'brown', 'light_blue', 'purple', 'yellow'), size=(64, 32), leg=12, parts={'head': ((0, 6, -8), [(0, 0, -3, -4, -6, 6, 6, 8, 0, 0)]), 'body': ((0, 5, 2), [(28, 8, -4, -10, -7, 8, 16, 6, 0, 90)]), **LEG(0, 16, 4, 12, 4, (-3, 12, 7), (3, 12, 7), (3, 12, -5), (-3, 12, -5))},
   wool={'head': [(0, 0, -3, -4, -4, 6, 6, 6, .6, 0)], 'body': [(28, 8, -4, -10, -7, 8, 16, 6, 1.75, 90)], **{q: [(0, 16, -2, 0, -2, 4, 6, 4, .5, 0)] for q in ('leg_a', 'leg_b', 'leg_c', 'leg_d')}}),
 'chicken': dict(tex='entity/chicken/chicken_{}', kinds=('temperate',), size=(64, 32), leg=5, parts={'head': ((0, 15, -4), [(0, 0, -2, -6, -2, 4, 6, 3, 0, 0), (14, 0, -2, -4, -4, 4, 2, 2, 0, 0), (14, 4, -1, -2, -3, 2, 2, 2, 0, 0)]), 'body': ((0, 16, 0), [(0, 9, -3, -4, -3, 6, 8, 6, 0, 90)]), 'leg_a': ((-2, 19, 1), [(26, 0, -1, 0, -3, 3, 5, 3, 0, 0)]), 'leg_b': ((1, 19, 1), [(26, 0, -1, 0, -3, 3, 5, 3, 0, 0)]), 'wing_a': ((-4, 13, 0), [(24, 13, 0, 0, -3, 1, 4, 6, 0, 0)]), 'wing_b': ((4, 13, 0), [(24, 13, -1, 0, -3, 1, 4, 6, 0, 0)])}),
 'creeper': dict(tex='entity/creeper/creeper', kinds=('green',), size=(64, 32), leg=6, parts={'head': ((0, 6, 0), [(0, 0, -4, -8, -4, 8, 8, 8, 0, 0)]), 'body': ((0, 6, 0), [(16, 16, -4, 0, -2, 8, 12, 4, 0, 0)]), **LEG(0, 16, 4, 6, 4, (-2, 18, 4), (2, 18, 4), (2, 18, -4), (-2, 18, -4))})}
ACTS = ('idle', 'walk', 'eat', 'look', 'fuse')
WOOL = {'white': '#ffffff', 'pink': '#f38baa', 'black': '#26262b', 'gray': '#5a636a', 'brown': '#835432', 'light_blue': '#3ab3da', 'purple': '#8932b8', 'yellow': '#fed83d'}


def animal_parts(G, m):
    """name -> (pivot in pixels, [(corners, uv, texture, colour)]) in the film's axes: y up, face to +z."""
    A = ANIMALS[m['kind']]; k = m.get('variant', A['kinds'][0]); tw, th = A['size']; o = {}
    def boxes(B, tex, col):
        F = []
        for u, v, x, y, z, w, h, d, g, turn in B:
            r = math.radians(turn); lo, hi = (x-g, -(y+h)-g, -(z+d)-g), (x+w+g, -y+g, -z+g)
            for c, uv, *_ in G.box(lo, hi, tex, u, v, w, h, d, tw, th): F.append((np.stack([c[:, 0], c[:, 1]*math.cos(r)-c[:, 2]*math.sin(r), c[:, 1]*math.sin(r)+c[:, 2]*math.cos(r)], 1), uv, tex, col))
        return F
    for n, ((px, py, pz), B) in A['parts'].items():
        F = boxes(B, A['tex'].format(k), (1, 1, 1))
        if A.get('wool') and n in A['wool']: h = WOOL.get(k, '#ffffff'); F += boxes(A['wool'][n], 'entity/sheep/sheep_wool', tuple(int(h[j:j+2], 16)/255 for j in (1, 3, 5)))
        o[n] = ((px, 24-py, -pz), F)
    return o


def animal_at(m, t):
    """Place, turn, size and joint angles at time t. The ground covered sets the steps, so the standing foot stays where it is."""
    K = m['keys']; A = ANIMALS[m['kind']]; z = m.get('scale', 1); a, b, u = K[0], K[0], 0
    for q, w in zip(K, K[1:]):
        if t >= q['t']: a, b, u = q, w, min(1, (t-q['t'])/max(w['t']-q['t'], 1e-6))
    if t >= K[-1]['t']: a, b, u = K[-1], K[-1], 0
    walk = a.get('pose') == 'walk'; k = u if walk else sm(u); at = np.array(a['at'], float)*(1-k)+np.array(b['at'], float)*k; y0, y1 = a.get('yaw', 0), b.get('yaw', 0); yaw = y0+((y1-y0+180) % 360-180)*(sm(u*1.6) if walk else k); step = 2*A['leg']*math.sin(math.radians(28))*PX*z; n = 0.
    for q, w in zip(K, K[1:]):
        if t > q['t'] and q.get('pose') == 'walk': n += math.dist(q['at'][::2], w['at'][::2])*min(1, (t-q['t'])/max(w['t']-q['t'], 1e-6))/step
    s = m.get('seed', len(m['kind'])); w = sm((t-a['t'])/.22)*sm((b['t']-t)/.22) if walk else 0.
    def leg(p):
        p %= 1; return -math.degrees(math.asin((1-4*p)*math.sin(math.radians(28)))) if p < .5 else 28*math.cos(math.pi*(p-.5)*2)
    J = {'leg_a': (leg(n/2)*w, 0, 0), 'leg_b': (leg(n/2+.5)*w, 0, 0), 'leg_c': (leg(n/2)*w, 0, 0), 'leg_d': (leg(n/2+.5)*w, 0, 0)}; look = 16*math.sin(t*.9+s)*(1-w)+5*math.sin(t*2.3+s*2)*(1-w); J['head'] = (3*math.sin(t*1.7+s)+(6*math.sin(math.pi*n*2)*w if m['kind'] == 'chicken' else 2*math.sin(math.pi*n)*w), look, 0); drop = 0.; size = z
    p = a.get('pose')
    if p == 'eat': e = sm((t-a['t'])/.4)*sm((b['t']-t)/.4) if b is not a else sm((t-a['t'])/.4); J['head'] = (e*(48+7*math.sin(t*13)), 0, 0); drop = -e*A['leg']*.42
    if p == 'look': J['head'] = (-14, a.get('turn', 0)+6*math.sin(t), 0)
    if p == 'fuse': e = min(1, (t-a['t'])/1.5); size = z*(1+.16*e*e+.03*e*math.sin(t*50)); J['head'] = (0, 0, 0)
    if 'wing_a' in A['parts']: f = max(0, math.sin(t*1.1+s))**8*(1-w); g = 38*f*(.5+.5*math.sin(t*38)); J['wing_a'] = (0, 0, -g); J['wing_b'] = (0, 0, g)
    return at, yaw, size, J, drop


def cries(m, L):
    """When an animal makes a sound: at its start, then every few seconds."""
    R = random.Random(m.get('seed', 7)+len(m['kind'])); t = max(m['keys'][0]['t'], m.get('show', [0])[0])+.35; o = []
    if m['kind'] == 'creeper': return [(a['t'], 'entity.creeper.primed') for a in m['keys'] if a.get('pose') == 'fuse']
    while t < min(L-.6, m.get('show', [0, L])[1]): o.append((round(t, 2), f"entity.{m['kind']}.ambient")); t += R.uniform(2.6, 4.8)
    return o


# ---------- the game's own sounds
SOUND = [('deepslate_brick', 'deepslate_bricks'), ('deepslate', 'deepslate'), ('cherry_leaves', 'cherry_leaves'), ('cherry_', 'cherry_wood'), ('amethyst', 'amethyst_block'), ('lantern', 'lantern'), ('bookshelf', 'wood'), ('glass', 'glass'), ('ice', 'glass'), ('wool', 'wool'), ('carpet', 'wool'), ('bed', 'wood'), ('snow', 'snow'), ('gravel', 'gravel'), ('dirt', 'gravel'), ('sandstone', 'stone'), ('sand', 'sand'), ('netherrack', 'netherrack'), ('copper', 'copper'), ('grass', 'grass'), ('leaves', 'grass'), ('moss', 'moss'), ('concrete', 'stone')]


def sound_of(state):
    """Sound family of a block: stone, wood, grass ..."""
    n = state.split('[')[0]
    for k, v in SOUND:
        if k in n: return v
    return 'wood' if any(q in n for q in ('planks', 'log', 'wood', 'fence', 'door', 'chest', 'crafting', 'barrel', 'oak', 'spruce', 'birch')) and 'nether' not in n else 'stone'


class Sounds:
    """Finds the sound files of an event in the installed game."""
    def __init__(s, folders=()):
        H = os.path.expanduser('~'); s.dir = None; I = []
        for r in list(folders)+[os.path.join(os.environ.get('APPDATA', H), '.minecraft', 'assets'), os.path.join(H, '.minecraft', 'assets'), os.path.join(H, 'Library', 'Application Support', 'minecraft', 'assets'), os.path.join(H, '.gradle', 'caches', 'fabric-loom', 'assets')]: I += [(os.path.getmtime(f), f, r) for f in glob.glob(os.path.join(r, 'indexes', '*.json'))]
        s.E = {}; s.O = {}
        for _, f, r in sorted(I, reverse=True):
            s.O = json.load(open(f, encoding='utf-8')).get('objects', {}); s.dir = r; p = s.path('minecraft/sounds.json')
            if p: s.E = json.load(open(p, encoding='utf-8')); return
        if not s.E: raise OSError('no installed game sounds found (assets/indexes)')
    def path(s, k):
        h = s.O.get(k, {}).get('hash'); p = h and os.path.join(s.dir, 'objects', h[:2], h); return p if p and os.path.exists(p) else None
    def files(s, event, deep=0):
        """[(file, volume, pitch)]"""
        o = []
        for q in s.E.get(event, {}).get('sounds', []):
            q = {'name': q} if isinstance(q, str) else q; n = q['name'].replace('minecraft:', '')
            if q.get('type') == 'event': o += s.files(n, deep+1) if deep < 4 else []; continue
            p = s.path('minecraft/sounds/'+n+'.ogg')
            if p: o.append((p, q.get('volume', 1.), q.get('pitch', 1.)))
        return o


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); a.add_argument('what', choices=['sounds', 'moving', 'animals']); a.add_argument('name', nargs='?', default=''); a = a.parse_args(argv)
    try:
        if a.what == 'animals': [print(k, '|', ', '.join(v['kinds'])) for k, v in ANIMALS.items()]; return 0
        if a.what == 'moving':
            sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import mc_data; G = mc_data.Game(); N = sorted(n[26:-11] for n in G.names[-1] if n.startswith('assets/minecraft/textures/block/') and n.endswith('.png.mcmeta')); L = [n for n in N if strip(G, n)]; print(' '.join(n[6:] for n in L)); return 0 if L else 1
        S = Sounds(); F = S.files(a.name)
        if F: [print(f'{p} | volume {v} pitch {q}') for p, v, q in F]; return 0
        L = [e for e in S.E if a.name in e]; print('\n'.join(L[:60])); return 0 if L else 1
    except (OSError, ValueError, KeyError) as e: print('ERROR', e); return 2


if __name__ == '__main__': sys.exit(main())
