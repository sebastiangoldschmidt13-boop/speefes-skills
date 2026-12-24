"""Write the stud world: one Roblox place file with ten classic kinds of map and a working game back end.

Commands:
  build OUT.rbxlx [--maps a,b] [--stud ID]   write the place file
  list                                        names, sizes and the marks you can film at
  check                                       overlaps, floating parts, parts without a map, marks inside walls

Every map is our own layout of a kind of map all Roblox players know. No map of another creator is copied.
Units are studs, y is up, y = 0 is the ground a player stands on. A map stands at its own spot (`AT`), all
coordinates inside a map count from there. Exit code 0: fine. 1: check found a FAIL. 2: a file cannot be written.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, base64, math, os, random, sys
from xml.sax.saxutils import escape
import numpy as np

STUD = 'rbxassetid://73956219029721'
MAT = dict(Plastic=256, SmoothPlastic=272, Neon=288, Wood=512, WoodPlanks=528, Slate=800, Concrete=816, Brick=848, Cobblestone=880, Grass=1280, Sand=1296, Fabric=1312, Metal=1088, Glass=1568, Ice=1536)
C = dict(green=(75, 151, 75), lime=(110, 200, 80), grass=(98, 170, 74), blue=(13, 105, 172), sky=(110, 170, 230), red=(196, 40, 28), yellow=(245, 205, 48), orange=(218, 133, 65), purple=(120, 80, 190), pink=(240, 130, 180),
         white=(242, 243, 243), light=(200, 203, 208), grey=(163, 162, 165), dark=(99, 95, 98), black=(27, 42, 53), brown=(124, 92, 70), wood=(165, 116, 72), sand=(226, 205, 160), tan=(215, 197, 154), stone=(150, 152, 158), cyan=(70, 200, 220), lava=(255, 90, 30), teal=(18, 150, 140), cream=(250, 236, 200))


def rot(yaw=0, pitch=0, roll=0):
    """Rotation matrix, degrees. yaw turns around y, then pitch around x, then roll around z."""
    a, b, c = (math.radians(v) for v in (yaw, pitch, roll)); s, k = math.sin, math.cos
    Y = np.array([[k(a), 0, s(a)], [0, 1, 0], [-s(a), 0, k(a)]]); X = np.array([[1, 0, 0], [0, k(b), -s(b)], [0, s(b), k(b)]]); Z = np.array([[k(c), -s(c), 0], [s(c), k(c), 0], [0, 0, 1]]); return Y @ X @ Z


class Map:
    """Collects the parts of one map. `box` takes the middle of the bottom face, so nothing sinks by mistake."""
    def __init__(s, name, about, at): s.name, s.about, s.at, s.parts, s.marks, s.rng = name, about, np.array(at, float), [], {}, random.Random(name)
    def box(s, name, at, size, col, mat='Plastic', studs=True, shape='Block', turn=(0, 0, 0), tag=None, val=None, alpha=0, solid=True, text=None, over=False):
        size = np.array(size, float); p = dict(name=name, pos=s.at + np.array(at, float) + [0, size[1] / 2, 0], size=size, col=C.get(col, col), mat=mat, studs=studs and mat == 'Plastic' and shape == 'Block', shape=shape, R=rot(*turn), tag=tag, val=val or {}, alpha=alpha, solid=solid, text=text, over=over); s.parts.append(p); return p
    def mark(s, name, at, yaw=0): s.marks[name] = (np.array(at, float), yaw)
    def sign(s, at, text, col='white', ink='#1b2a35', size=(10, 5), yaw=0, post=4):
        if post: s.box('SignPost', at, (1, post, 1), 'wood')
        s.box('Sign', (at[0], at[1] + post, at[2]), (size[0], size[1], 1), col, studs=False, mat='SmoothPlastic', turn=(yaw, 0, 0), text=(text, ink))
    def tree(s, x, z, k=1., y=0):
        s.box('Trunk', (x, y, z), (2 * k, 7 * k, 2 * k), 'brown'); g = s.rng.choice([(75, 151, 75), (88, 165, 70), (62, 135, 66)])
        for j, (w, h) in enumerate(((9, 4), (7, 3.5), (4, 3))): s.box('Leaves', (x, y + (7 + (0, 4, 7.5)[j]) * k, z), (w * k, h * k, w * k), g)
    def fence(s, a, b, col='white', y=0):
        a, b = np.array(a, float), np.array(b, float); L = np.linalg.norm(b - a); yaw = 0 if abs(b[0] - a[0]) > abs(b[1] - a[1]) else 90; m = (a + b) / 2
        for h in (1, 2.4): s.box('Rail', (m[0], y + h, m[1]), (L, .6, .4), col, turn=(yaw, 0, 0), studs=False)
        n = max(1, int(L // 6))
        for i in range(n + 1): q = a + (b - a) * i / n; s.box('Post', (q[0], y, q[1]), (.9, 3.6, .9), col, studs=False, over=True)


def plate(m, w, d, col='green', name='Baseplate', y=0, h=4): return m.box(name, (0, y - h, 0), (w, h, d), col)


def baseplate(m):
    plate(m, 256, 256); m.box('Spawn', (0, 0, 0), (12, 1, 12), 'light', tag='Spawn', val={'Stage': 0}); m.mark('spawn', (0, 1, 0)); m.mark('open', (40, 0, 40)); m.mark('row', (-40, 0, 0))


def arena(m):
    """Four towers around a middle cross: the oldest kind of Roblox fight map."""
    plate(m, 220, 220, 'grass')
    for yaw in (0, 90): m.box('Road', (0, 0, 0), (200 if not yaw else 20, .4 if not yaw else .5, 20 if not yaw else 200), 'tan')
    m.box('Middle', (0, .5, 0), (36, 2, 36), 'stone'); m.box('MiddleTop', (0, 2.5, 0), (26, 2, 26), 'light')
    for i, (sx, sz, col) in enumerate(((1, 1, 'red'), (-1, 1, 'blue'), (-1, -1, 'yellow'), (1, -1, 'teal'))):
        x, z = 70 * sx, 70 * sz; m.box('TowerFoot', (x, 0, z), (34, 3, 34), 'stone')
        for dx in (-13, 13):
            for dz in (-13, 13): m.box('TowerLeg', (x + dx, 3, z + dz), (5, 22, 5), 'light')
        m.box('TowerDeck', (x, 25, z), (34, 2, 34), col)
        for k in range(-2, 3):
            for e in (-15.5, 15.5): m.box('Battlement', (x + k * 7, 27, z + e), (4, 4, 3), col); k and abs(k) < 2 and m.box('Battlement', (x + e, 27, z + k * 7), (3, 4, 4), col)
        for k in range(14): m.box('Step', (x - sx * 17 - sx * (2 + 2 * (12.5 - k)), .4 if k == 0 else 1.8 * k, z), (2, 1.8 if k else 1.4, 8), 'wood')
        m.mark(('red', 'blue', 'yellow', 'teal')[i], (x, 27, z), 180 if sz > 0 else 0)
    m.mark('middle', (0, 4.5, 0)); m.mark('road', (0, .5, 60)); m.box('Spawn', (0, 4.5, 8), (8, .6, 8), 'white', tag='Spawn', val={'Stage': 0})


def obby(m):
    """Fourteen coloured stages over lava, with check points and kill bricks that work."""
    m.box('Lava', (0, -30, 130), (150, 2, 330), 'lava', mat='Neon', tag='Kill'); cols = ['red', 'orange', 'yellow', 'lime', 'cyan', 'blue', 'purple', 'pink']; z = 0
    for st in range(14):
        col = cols[st % 8]; m.box(f'Checkpoint{st}', (0, -2, z), (16, 2, 10), 'white', tag='Checkpoint', val={'Stage': st}); m.box('Pad', (0, 0, z), (8, .4, 6), col, mat='Neon', tag='Glow', solid=False); m.mark(f'stage{st}', (0, .4, z), 180); k = st % 7; q = z + 5
        if k == 0: [m.box('Jump', (0, -2, q + 3.5 + i * 5), (5, 2, 3), col) for i in range(2)]
        if k == 1: [m.box('Jump', ((-4, 4)[i], -2 + i, q + 3.5 + i * 5), (4, 2, 4), col) for i in range(2)]
        if k == 2: m.box('Beam', (0, -2, q), (2, 2, 0.01 + 12), col)['pos'][2] += 6
        if k == 3:
            m.box('Path', (0, -2, q + 6), (12, 2, 12), col); [m.box('KillBrick', (x, 0, q + 2 + 4 * i), (6, 1.6, 1.4), 'red', mat='Neon', tag='Kill') for i, x in enumerate((-3, 3, -3))]
        if k == 4: [m.box('Stairs', (0, -2 + i * 1.6, q + 1.5 + i * 3), (7, 2, 3), col) for i in range(3)]; m.box('Drop', (0, -2, q + 10.5), (7, 2, 3), col)
        if k == 5: [m.box('Truss', (x, -2, q + 6), (2, 2, 12), col) for x in (-3, 3)]
        if k == 6: m.box('Bounce', (0, -3, q + 6), (10, 1, 6), 'lime', mat='Neon', tag='Bounce', val={'Power': 90}); m.box('Hurdle', (0, 0, q + 11), (10, 5, 1), col)
        z += 22
    m.box('WinPad', (0, -2, z + 4), (24, 2, 18), 'yellow', tag='Win'); m.box('WinArch', (-9, 0, z + 9), (3, 14, 3), 'purple'); m.box('WinArch', (9, 0, z + 9), (3, 14, 3), 'purple'); m.box('WinTop', (0, 14, z + 9), (21, 4, 3), 'yellow', text=('YOU WIN', '#1b2a35')); m.mark('win', (0, 0, z + 4), 180); m.mark('side', (40, 10, 60))


def tycoon(m):
    """One plot: dropper, belt, collector, five buttons that really cost money."""
    plate(m, 160, 160, 'grass'); m.box('Plot', (0, 0, 0), (90, 1, 90), 'light')
    for x, z, w, d in ((0, -44, 90, 2), (-44, 0, 2, 86), (44, 0, 2, 86)): m.box('Wall', (x, 1, z), (w, 12, d), 'blue')
    for x in (-28, 28): m.box('FrontWall', (x, 1, 44), (34, 12, 2), 'blue')
    m.box('Gate', (0, 13, 44), (90, 5, 2), 'yellow', text=('TYCOON', '#1b2a35')); m.box('Belt', (-20, 1, 0), (6, 1.2, 60), 'dark', tag='Belt', val={'Speed': 10})
    for i, z in enumerate((-24, -12, 0)): m.box('DropperPost', (-28, 1, z), (4, 9, 4), 'grey'); m.box('Dropper', (-23, 10, z), (14, 3, 4), 'red' if i == 0 else 'orange' if i == 1 else 'purple', tag='Dropper', val={'Value': (5, 15, 50)[i], 'Every': 1.5, 'On': int(i == 0)})
    m.box('Collector', (-20, 1, 33), (10, 6, 5), 'lime', mat='Neon', tag='Collector'); m.box('Register', (-6, 1, 33), (6, 3, 6), 'dark'); m.box('CashPad', (-6, 4, 33), (5, .4, 5), 'lime', mat='Neon', tag='CashPad')
    for i, (n, p) in enumerate((('Dropper 2', 100), ('Dropper 3', 500), ('Walls', 1000), ('Second floor', 2500), ('Rebirth', 10000))): m.box('Button', (18, 1, -28 + i * 14), (6, .6, 6), 'lime' if i < 4 else 'pink', mat='Neon', tag='Button', val={'Price': p}); m.box('ButtonSign', (26, 3, -28 + i * 14), (8, 4, .6), 'white', studs=False, mat='SmoothPlastic', turn=(-90, 0, 0), text=(f'{n}\n${p:,}', '#1b2a35')); m.box('SignFoot', (26, 1, -28 + i * 14), (1, 2, 1), 'dark')
    m.box('Spawn', (0, 1, 24), (8, .6, 8), 'white', tag='Spawn', val={'Stage': 0}); m.mark('belt', (-10, 1, 0), 90); m.mark('buttons', (10, 1, 0), -90); m.mark('collector', (-13, 1, 24), 0); m.mark('gate', (0, 0, 58), 0); m.mark('front', (0, 0, 72))


def hub(m):
    """The island of a pet or clicker game: egg stands, area gates, a board with the best players."""
    m.box('Sea', (0, -9, 0), (420, 2, 420), 'sky', mat='SmoothPlastic', alpha=.15, solid=False); m.box('Island', (0, -7, 0), (150, 5, 150), 'sand'); m.box('Grass', (0, -2, 0), (138, 2, 138), 'lime'); m.box('Plaza', (0, 0, 0), (56, .5, 56), 'light'); m.box('Ring', (0, .5, 0), (30, .5, 30), 'yellow')
    for i, (n, p, col) in enumerate((('Starter', 100, 'white'), ('Rare', 2500, 'cyan'), ('Lucky', 50000, 'yellow'))):
        x = -58 + i * 14; m.box('Stand', (x, 0, -44), (10, 3, 10), 'purple'); m.box('StandTop', (x, 3, -44), (8, 1, 8), 'white'); m.box('Egg', (x, 4, -44), (5, 6.5, 5), col, mat='SmoothPlastic', shape='Ball', studs=False, tag='Egg', val={'Price': p}); m.box('Price', (x, 0, -37), (8, 3, .8), 'white', studs=False, mat='SmoothPlastic', text=(f'{n}\n{p:,}', '#5b2aa8')); m.mark(('egg1', 'egg2', 'egg3')[i], (x, 0, -31), 0)
    for i, (n, col) in enumerate((('Beach', 'cyan'), ('Lava', 'lava'), ('Space', 'purple'))):
        z = -40 + i * 34; m.box('GateL', (58, 0, z - 9), (4, 16, 4), col); m.box('GateR', (58, 0, z + 9), (4, 16, 4), col); m.box('GateTop', (58, 16, z), (4, 5, 22), col); m.box('GateSign', (55.6, 16.5, z), (14, 4, .6), 'white', studs=False, mat='SmoothPlastic', turn=(90, 0, 0), text=(n, '#1b2a35')); m.box('Barrier', (58, 0, z), (1, 16, 14), col, mat='Neon', alpha=.45, tag='Gate', val={'Price': 10 ** (4 + i)}); m.mark(f'gate{i + 1}', (44, 0, z), -90)
    m.box('Board', (0, 0, -56), (30, 20, 2), 'purple'); m.box('BoardFace', (0, 2, -54.7), (27, 16, .6), 'white', studs=False, mat='SmoothPlastic', turn=(180, 0, 0), text=('TOP PLAYERS\n1  Noob      9.9M\n2  Guest     4.2M\n3  Bacon     1.1M', '#1b2a35')); m.mark('board', (0, 0, -36), 0)
    m.box('Sell', (-46, 0, 30), (14, .6, 14), 'lime', mat='Neon', tag='Sell'); m.sign((-46, 0, 42), 'SELL', 'lime', yaw=180); m.mark('sell', (-46, .6, 30), 180)
    for x, z in ((-60, -60), (60, 62), (-62, 58), (-62, 4), (24, 60), (-14, 62)): m.tree(x, z, .9)
    m.box('Spawn', (0, 1, 0), (10, .5, 10), 'white', tag='Spawn', val={'Stage': 0}); m.mark('plaza', (0, 1.5, 10)); m.mark('coins', (8, 0, 38), -90)
    for i in range(12): m.box('Coin', (16 + (i % 4) * 5, .6, 32 + i // 4 * 5), (.6, 2.4, 2.4), 'yellow', mat='SmoothPlastic', shape='Cylinder', studs=False, tag='Coin', val={'Value': 10})


def house(m, x, z, wall, roof, yaw=0):
    """A stud house with a real door hole and windows. yaw 0: the door looks to +z, 180: to -z."""
    f = 1 if yaw == 0 else -1; W, D, H = 26, 22, 12; m.box('Floor', (x, 0, z), (W, 1, D), 'wood'); y = 1
    m.box('WallBack', (x, y, z - f * (D / 2 - .5)), (W, H, 1), wall)
    for sx in (-1, 1): m.box('WallSide', (x + sx * (W / 2 - .5), y, z), (1, H, D - 2), wall); m.box('WallFront', (x + sx * 8.25, y, z + f * (D / 2 - .5)), (9.5, H, 1), wall); m.box('Window', (x + sx * 8.25, y + 4, z + f * (D / 2 + .1)), (5, 5, .4), 'sky', mat='SmoothPlastic', studs=False, over=True); m.box('Frame', (x + sx * 8.25, y + 3.4, z + f * (D / 2 + .3)), (6, .6, .6), 'white', studs=False)
    m.box('Lintel', (x, y + 8, z + f * (D / 2 - .5)), (7, H - 8, 1), wall); m.box('Door', (x - 3.4, y, z + f * (D / 2 + 2.85)), (.5, 8, 5.6), 'red', studs=False)
    for i in range(6): m.box('Roof', (x, y + H + i * 2, z), (W + 4, 2, D + 4 - i * 4.4), roof)
    m.box('Chimney', (x + 8, y + H + 4, z - f * 7), (3, 11, 3), 'brown', over=True); m.box('Path', (x, 0, z + f * (D / 2 + 6)), (6, .3, 12), 'light')


def town(m):
    """A small role play town: six houses, a road, a shop and a park."""
    plate(m, 260, 200, 'grass'); m.box('Road', (0, 0, 0), (260, .3, 24), 'dark')
    for sz in (-1, 1): m.box('Pavement', (0, 0, sz * 15), (260, .7, 6), 'light')
    for i in range(16): m.box('Line', (-120 + i * 16, .3, 0), (7, .06, 1), 'yellow', studs=False)
    for i, (x, w, r) in enumerate(((-96, 'cream', 'red'), (-52, 'sky', 'blue'), (-8, 'pink', 'purple'))): house(m, x, -42, w, r, 0); m.mark(f'house{i + 1}', (x, 0, -21), 0)
    for i, (x, w, r) in enumerate(((-96, 'yellow', 'brown'), (-52, 'lime', 'green'))): house(m, x, 42, w, r, 180); m.mark(f'house{i + 4}', (x, 0, 21), 180)
    x, z = 52, -46; m.box('ShopFloor', (x, 0, z), (50, 1, 34), 'light')
    m.box('ShopBack', (x, 1, z - 16.5), (50, 18, 1), 'teal')
    for sx in (-1, 1): m.box('ShopSide', (x + sx * 24.5, 1, z), (1, 18, 32), 'teal'); m.box('ShopGlass', (x + sx * 15, 1, z + 16.5), (18, 12, 1), 'sky', mat='Glass', alpha=.45)
    m.box('ShopBand', (x, 13, z + 16.5), (50, 6, 1), 'teal'); m.box('ShopSign', (x, 13.5, z + 17.4), (26, 5, .8), 'white', studs=False, mat='SmoothPlastic', turn=(180, 0, 0), text=('STUD SHOP', '#0a7a70')); m.box('ShopRoof', (x, 19, z), (52, 2, 36), 'white'); m.box('Counter', (x, 1, z - 8), (24, 4, 4), 'wood'); m.mark('shop', (x, 0, -21), 0); m.mark('counter', (x, 1, z), 0)
    m.box('Park', (50, 0, 52), (80, .4, 60), 'lime'); m.box('PondRim', (62, .4, 58), (28, .8, 22), 'stone'); m.box('Pond', (62, 1.2, 58), (24, .1, 18), 'sky', mat='SmoothPlastic', studs=False)
    for sx in (30, 40): m.box('BenchSeat', (sx, 2, 32), (8, .6, 2.4), 'wood', studs=False); [m.box('BenchLeg', (sx + d, .4, 32), (.8, 1.6, 2), 'dark', studs=False) for d in (-3, 3)]
    for x, z in ((20, 68), (34, 74), (84, 34), (84, 76), (-120, 60), (-74, 62), (-30, 44), (-120, -60), (-30, -66), (100, -30)): m.tree(x, z, y=.4 if x > 10 and z > 22 else 0)
    m.fence((12, 25), (88, 25)); m.box('Spawn', (0, .3, 7), (8, .4, 8), 'white', tag='Spawn', val={'Stage': 0}); m.mark('road', (12, .3, -5), 90); m.mark('park', (44, .4, 44), 180); m.mark('street', (-60, .3, 0), -90)


def defence(m):
    """Tower defence: a path with six bends, pads for towers and a base at its end."""
    plate(m, 180, 180, 'lime'); P = [(-90, -60), (-20, -60), (-20, 10), (-65, 10), (-65, 60), (40, 60), (40, -30), (73.4, -30)]; W = 12
    for (x0, z0), (x1, z1) in zip(P, P[1:]):
        h = z0 == z1; a, b = (sorted((x0, x1)) if h else sorted((z0, z1))); a, b = a + (W / 2 if a != -90 else 0), b - W / 2 if (h and b != 73.4) or not h else b; m.box('Path', ((a + b) / 2, 0, z0) if h else (x0, 0, (a + b) / 2), (b - a, .5, W) if h else (W, .5, b - a), 'tan')
    for i, (x, z) in enumerate(P[1:-1]): m.box('Bend', (x, 0, z), (W, .5, W), 'sand')
    for i, (x, z) in enumerate(P): m.box('Waypoint', (x, .5, z), (1, .1, 1), 'white', alpha=1, solid=False, studs=False, tag='Waypoint', val={'Order': i})
    m.box('Base', (81, 0, -30), (14, 14, 24), 'red'); m.box('BaseRoof', (81, 14, -30), (18, 3, 28), 'white'); m.box('BaseDoor', (73.6, 0, -30), (.8, 8, 7), 'dark', studs=False); m.box('Cave', (-86, 0, -76), (8, 16, 14), 'stone'); m.box('Cave', (-86, 0, -45), (8, 16, 14), 'stone'); m.box('CaveTop', (-86, 16, -60), (8, 5, 45), 'stone')
    for i, (x, z) in enumerate(((-45, -38), (-45, -10), (5, -35), (5, 30), (-10, 40), (18, 20), (62, 10), (20, -52))): m.box('TowerPad', (x, 0, z), (12, 1, 12), 'light', tag='TowerPad', val={'Price': 200}); m.mark(f'pad{i + 1}', (x, 1, z))
    for x, z in ((-75, 78), (70, 70), (78, 40), (-78, -16), (10, 82), (-40, 82)): m.tree(x, z, .8)
    m.mark('cave', (-72, .5, -60), -90); m.mark('base', (62, .5, -30), -90); m.mark('bend', (-20, .5, -60))


def disaster(m):
    """An island with a tall house, to break: survive the disaster."""
    m.box('Sea', (0, -13, 0), (420, 2, 420), 'blue', mat='SmoothPlastic', alpha=.1, solid=False, tag='Kill'); m.box('Rock', (0, -11, 0), (112, 7, 112), 'stone'); m.box('Island', (0, -4, 0), (120, 4, 120), 'grass')
    for f in range(4):
        y = f * 13; m.box('Slab', (0, y, 0), (48, 1, 40), 'light', tag='Break')
        for x in (-22, 22):
            for z in (-18, 18): m.box('Column', (x, y + 1, z), (3, 12, 3), 'grey', tag='Break')
        m.box('BackWall', (0, y + 1, -19), (41, 12, 1), ('cream', 'orange', 'cyan', 'pink')[f], tag='Break'); m.box('SideWall', (-23, y + 1, 0), (1, 12, 33), ('cream', 'orange', 'cyan', 'pink')[f], tag='Break')
        m.box('Table', (8, y + 1, -6), (8, 3, 5), 'wood', tag='Break')
    m.box('Roof', (0, 52, 0), (52, 2, 44), 'red', tag='Break')
    for x, z in ((-48, 44), (46, -46), (48, 40), (-46, -44)): m.tree(x, z)
    m.box('LobbyLeg', (0, -4 + .001, -100), (12, 90, 12), 'stone'); m.box('Lobby', (0, 86, -100), (60, 2, 40), 'purple'); m.fence((-29, -81), (29, -81), y=88); m.mark('lobby', (0, 88, -100), 180); m.mark('yard', (0, 0, 40), 0); m.mark('roof', (0, 54, 0), 180); m.mark('floor1', (0, 1, 5), 180); m.box('Spawn', (0, 88, -108), (8, .4, 8), 'white', tag='Spawn', val={'Stage': 0})


def swords(m):
    """Floating sword fight arena: a ring in the sky and four little islands."""
    m.box('Ring', (0, -4, 0), (80, 4, 80), 'light'); m.box('Inner', (0, 0, 0), (60, .5, 60), 'red'); m.box('Heart', (0, .5, 0), (20, .5, 20), 'white')
    for sx in (-1, 1):
        for sz in (-1, 1): m.box('Pillar', (sx * 34, 0, sz * 34), (6, 18, 6), 'stone'); m.box('Fire', (sx * 34, 18, sz * 34), (4, 3, 4), 'lava', mat='Neon')
    for i, (x, z) in enumerate(((0, 66), (0, -66), (66, 0), (-66, 0))): m.box('Isle', (x, -4, z), (24, 4, 24), 'grass'); m.box('Bridge', (x and math.copysign(47, x), -2, z and math.copysign(47, z)), (6, 1, 14) if x == 0 else (14, 1, 6), 'wood'); m.mark(f'isle{i + 1}', (x, 0, z), (0, 180, 90, -90)[i])
    m.mark('ring', (0, 1, 0)); m.mark('left', (-12, 1, 0), -90); m.mark('right', (12, 1, 0), 90); m.box('Spawn', (7, 0, 71), (8, .4, 8), 'white', tag='Spawn', val={'Stage': 0})


def prison(m):
    """A prison block with cells, a yard, a wall and a police car's worth of road outside."""
    plate(m, 220, 200, 'grass'); m.box('Yard', (0, 0, 0), (130, .5, 120), 'light')
    for x, z, w, d in ((0, -59, 130, 2), (-64, 0, 2, 116), (64, 0, 2, 116)): m.box('PrisonWall', (x, .5, z), (w, 18, d), 'stone')
    for x in (-38, 38): m.box('PrisonWall', (x, .5, 59), (54, 18, 2), 'stone')
    m.box('GateBar', (0, 14.5, 59), (22, 4, 2), 'yellow', text=('PRISON', '#1b2a35'))
    for i in range(8): m.box('GateRod', (-9.6 + i * 2.75, .5, 59), (.6, 14, .6), 'dark', studs=False)
    m.box('CellFloor', (0, .5, -46), (112, .5, 22), 'grey'); m.box('CellRoof', (0, 13, -46), (112, 1.5, 24), 'dark')
    for i in range(6): m.box('CellWall', (-55 + i * 22, 1, -46.5), (1.5, 12, 21), 'orange'); i < 5 and [m.box('CellBar', (-55 + i * 22 + 2.6 + j * 2.4, 1, -36), (.5, 12, .5), 'black', studs=False) for j in range(8) if j not in (3, 4)]; i < 5 and m.box('Bed', (-55 + i * 22 + 5, 1, -53), (5, 2, 9), 'white'); i < 5 and m.mark(f'cell{i + 1}', (-55 + i * 22 + 12, 1, -46), 180)
    for sx in (-1, 1): m.box('Guard', (sx * 52, .5, 46), (12, 24, 12), 'blue'); m.box('GuardTop', (sx * 52, 24.5, 46), (16, 6, 16), 'white'); m.box('Lamp', (sx * 52, 30.5, 46), (4, 3, 4), 'yellow', mat='Neon')
    m.box('Road', (0, 0, 84), (220, .3, 22), 'dark'); m.box('Spawn', (0, .5, 0), (8, .4, 8), 'orange', tag='Spawn', val={'Stage': 0}); m.mark('yard', (0, .5, 14)); m.mark('gate', (0, .5, 48)); m.mark('outside', (0, 0, 70), 0); m.mark('wall', (-56, .5, 10), 90)


KINDS = dict(baseplate=(baseplate, 'the empty stud plate'), arena=(arena, 'four towers, one middle'), obby=(obby, 'fourteen stages over lava'), tycoon=(tycoon, 'dropper, belt, buttons'), hub=(hub, 'egg stands and area gates'), town=(town, 'houses, shop, park'), defence=(defence, 'a path for tower defence'), disaster=(disaster, 'an island with a house to break'), swords=(swords, 'sword fights in the sky'), prison=(prison, 'cells, yard, gate'))


def world(names=None):
    o = {}
    for i, (k, (f, about)) in enumerate(KINDS.items()):
        if names and k not in names: continue
        m = Map(k, about, ((i % 5) * 600 - 1200, 0, (i // 5) * 700 - 350)); f(m); o[k] = m
    return o


# ---------- the place file
BACKEND = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backend.luau'), encoding='utf-8').read() if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backend.luau')) else ''
CLIENT = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backend_client.luau'), encoding='utf-8').read()


class Xml:
    def __init__(s): s.o, s.n = ['<roblox version="4">'], 0
    def open(s, cls, name, props=''): s.n += 1; s.o.append(f'<Item class="{cls}" referent="R{s.n}"><Properties><string name="Name">{escape(name)}</string>{props}</Properties>')
    def close(s): s.o.append('</Item>')
    def leaf(s, *a): s.open(*a); s.close()


def cf(p, R): return '<CoordinateFrame name="CFrame">' + ''.join(f'<{k}>{v:.5g}</{k}>' for k, v in zip(('X', 'Y', 'Z'), p)) + ''.join(f'<R{i}{j}>{R[i][j]:.6g}</R{i}{j}>' for i in range(3) for j in range(3)) + '</CoordinateFrame>'
def rgb(c): return 0xFF000000 | c[0] << 16 | c[1] << 8 | c[2]
def tok(k, v): return f'<token name="{k}">{v}</token>'
def bol(k, v): return f'<bool name="{k}">{"true" if v else "false"}</bool>'
def tags(*t): return '<BinaryString name="Tags">' + base64.b64encode('\0'.join(t).encode()).decode() + '</BinaryString>'


def part(x, p, stud):
    cls = 'WedgePart' if p['shape'] == 'Wedge' else 'SpawnLocation' if p['tag'] == 'Spawn' else 'Part'; v = p['size']; q = cf(p['pos'], p['R']) + f'<Vector3 name="size"><X>{v[0]:.5g}</X><Y>{v[1]:.5g}</Y><Z>{v[2]:.5g}</Z></Vector3>' + bol('Anchored', 1) + bol('CanCollide', p['solid']) + f'<Color3uint8 name="Color3uint8">{rgb(p["col"])}</Color3uint8>' + tok('Material', MAT[p['mat']]) + tok('TopSurface', 0) + tok('BottomSurface', 0) + f'<float name="Transparency">{p["alpha"]}</float>'
    if cls == 'Part': q += tok('shape', dict(Ball=0, Block=1, Cylinder=2)[p['shape']])
    if cls == 'SpawnLocation': q += bol('Neutral', 1) + '<int name="Duration">0</int>'
    x.open(cls, p['name'], q + (tags(p['tag']) if p['tag'] else ''))
    for k, n in p['val'].items(): x.leaf('NumberValue', k, f'<double name="Value">{n}</double>')
    if p['studs'] and min(v[0], v[2]) >= 1: x.leaf('Texture', 'Studs', f'<Content name="Texture"><url>{stud}</url></Content>' + tok('Face', 1) + '<float name="StudsPerTileU">1</float><float name="StudsPerTileV">1</float>')
    if p['text']:
        for face in (2, 5):
            x.open('SurfaceGui', 'Text', tok('Face', face) + tok('SizingMode', 1) + '<float name="PixelsPerStud">40</float><float name="LightInfluence">0.4</float>'); c = [int(p['text'][1][i:i + 2], 16) / 255 for i in (1, 3, 5)]
            x.leaf('TextLabel', 'Label', '<UDim2 name="Size"><XS>0.94</XS><XO>0</XO><YS>0.9</YS><YO>0</YO></UDim2><UDim2 name="Position"><XS>0.03</XS><XO>0</XO><YS>0.05</YS><YO>0</YO></UDim2><float name="BackgroundTransparency">1</float>' + bol('TextScaled', 1) + f'<string name="Text">{escape(p["text"][0])}</string><Color3 name="TextColor3"><R>{c[0]:.3f}</R><G>{c[1]:.3f}</G><B>{c[2]:.3f}</B></Color3><Font name="FontFace"><Family><url>rbxasset://fonts/families/FredokaOne.json</url></Family><Weight>400</Weight><Style>Normal</Style></Font>'); x.close()
    x.close()


def write(out, W, stud=STUD):
    x = Xml(); x.open('Workspace', 'Workspace', '<float name="Gravity">196.2</float>' + bol('StreamingEnabled', 0)); x.leaf('BoolValue', 'SpeefeStudWorld', bol('Value', 1)); x.open('Folder', 'Maps')
    for k, m in W.items():
        x.open('Model', k); [part(x, p, stud) for p in m.parts]; x.open('Folder', 'Marks')
        for n, (a, yaw) in m.marks.items(): x.leaf('CFrameValue', n, cf(m.at + a, rot(yaw)).replace('"CFrame"', '"Value"'))
        x.close(); x.close()
    x.close(); x.close(); x.open('Lighting', 'Lighting', '<float name="Brightness">2.4</float><string name="TimeOfDay">13:30:00</string>' + bol('GlobalShadows', 1) + tok('Technology', 4) + '<float name="EnvironmentDiffuseScale">0.6</float><float name="EnvironmentSpecularScale">0.4</float><Color3 name="OutdoorAmbient"><R>0.5</R><G>0.52</G><B>0.58</B></Color3>'); x.leaf('Sky', 'Sky'); x.leaf('Atmosphere', 'Atmosphere', '<float name="Density">0.22</float><float name="Haze">0.6</float>'); x.close()
    x.open('ServerScriptService', 'ServerScriptService'); x.leaf('Script', 'StudWorldBackend', '<ProtectedString name="Source"><![CDATA[' + BACKEND + ']]></ProtectedString>'); x.close()
    x.open('StarterPlayer', 'StarterPlayer', '<float name="CharacterWalkSpeed">16</float>'); x.open('StarterPlayerScripts', 'StarterPlayerScripts'); x.leaf('LocalScript', 'StudWorldClient', '<ProtectedString name="Source"><![CDATA[' + CLIENT + ']]></ProtectedString>'); x.close(); x.close(); x.o.append('</roblox>'); open(out, 'w', encoding='utf-8').write('\n'.join(x.o)); return sum(len(m.parts) for m in W.values())


# ---------- check
def extents(p): h = np.abs(p['R']) @ (p['size'] / 2); return p['pos'] - h, p['pos'] + h


def check(W):
    o = []
    for k, m in W.items():
        E = [extents(p) for p in m.parts]; lo, hi = np.array([e[0] for e in E]), np.array([e[1] for e in E])
        for i, p in enumerate(m.parts):
            d = np.minimum(hi[i], hi[i + 1:]) - np.maximum(lo[i], lo[i + 1:]) if i + 1 < len(E) else np.zeros((0, 3))
            for j in np.where((d > .06).all(1))[0]:
                q = m.parts[i + 1 + j]
                if p['over'] or q['over'] or p['alpha'] == 1 or q['alpha'] == 1 or p['name'] == q['name'] in ('Leaves',) or {p['name'], q['name']} == {'Trunk', 'Leaves'}: continue
                o.append(('WARN' if d[j].min() < .5 else 'FAIL', f'{k}: {p["name"]} and {q["name"]}', f'overlap by {d[j].min():.2f} studs at {np.round(p["pos"] - m.at, 1).tolist()}'))
            top = np.abs(hi[:, 1] - hi[i, 1]) < .02; top[:i + 1] = False; flat = (np.minimum(hi[i, [0, 2]], hi[:, [0, 2]]) - np.maximum(lo[i, [0, 2]], lo[:, [0, 2]]) > .3).all(1)
            for j in np.where(top & flat)[0]:
                if not (p['over'] or m.parts[j]['over'] or p['alpha'] == 1 or m.parts[j]['alpha'] == 1): o.append(('FAIL', f'{k}: {p["name"]} and {m.parts[j]["name"]}', f'two tops at the same height flicker at {np.round(p["pos"] - m.at, 1).tolist()}'))
            if min(p['size']) < .05: o.append(('FAIL', f'{k}: {p["name"]}', 'is thinner than Roblox allows (0.05)'))
        for n, (a, _) in m.marks.items():
            c = m.at + a + [0, 2.6, 0]; box = np.array([1, 2.3, 1]); hit = [m.parts[i]['name'] for i in np.where(((np.minimum(hi, c + box) - np.maximum(lo, c - box)) > .05).all(1))[0] if m.parts[i]['alpha'] < 1 and m.parts[i]['solid']]
            if hit: o.append(('FAIL', f'{k}: mark {n}', f'a player there stands inside {hit[0]}'))
            foot = [hi[i, 1] for i in range(len(E)) if lo[i, 0] <= m.at[0] + a[0] <= hi[i, 0] and lo[i, 2] <= m.at[2] + a[2] <= hi[i, 2] and hi[i, 1] <= a[1] + m.at[1] + .6]
            if not foot or a[1] + m.at[1] - max(foot) > .55: n != 'side' and o.append(('FAIL', f'{k}: mark {n}', 'has no ground under it'))
    return o


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); q = s.add_parser('build'); q.add_argument('out'); q.add_argument('--maps'); q.add_argument('--stud', default=STUD); s.add_parser('list'); s.add_parser('check'); a = p.parse_args(argv)
    try:
        W = world(a.maps.split(',') if getattr(a, 'maps', None) else None)
        if a.c == 'list': [print(f'{k:10} {m.about:32} {len(m.parts):4} parts  marks: {", ".join(m.marks)}') for k, m in W.items()]; return 0
        r = check(W); bad = sum(x[0] == 'FAIL' for x in r)
        if a.c == 'check' or bad: [print(*x, sep=' | ') for x in r]; print(f'{bad} FAIL, {len(r) - bad} WARN'); return int(bad > 0)
        if not W: raise ValueError('no such map. Names: ' + ', '.join(KINDS))
        print(f'wrote {a.out}: {len(W)} maps, {write(a.out, W, a.stud)} parts'); return 0
    except (OSError, ValueError, KeyError) as e: print('ERROR', e); return 2


if __name__ == '__main__': sys.exit(main())
