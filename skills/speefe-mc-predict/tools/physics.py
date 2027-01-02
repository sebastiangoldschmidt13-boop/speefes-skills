"""Flight of an arrow in Java Edition, tick by tick. Plan coordinates: blocks, y = 0 is the top of the ground, 20 ticks = 1 s.

Source 1: https://minecraft.wiki/w/Arrow, section "Behavior" (ticking order "Position, Drag, Acceleration", gravity 0.05,
drag 0.99 as a float; subsection "Movement" gives the closed formulas).
Source 2: https://minecraft.wiki/w/Entity, section "Motion" (table row "Fired arrows": -0.05, 0.99, terminal 5.00 blocks/tick).
Checked against the installed game (javap of minecraft-merged-deobf-26.3.jar, class AbstractArrow):
  tick():          ray from pos to pos+velocity -> move (stepMoveAndHit) -> velocity *= 0.99f -> velocity.y -= 0.05
  onHitBlock():    pos = hit point - 0.05 * sign(velocity) on each axis, velocity = 0, in ground.  (the wiki pages do not say this)
Unsure until the game has run: which log row is the spawn position (read_log.py fits it); what the block shapes of the
real ground and wall give at an edge; the log keeps only 3 decimals.
"""
import math
import struct

DRAG = struct.unpack('f', struct.pack('f', 0.99))[0]   # 0.99f widened to double, as the game does
GRAVITY = 0.05
PULL_BACK = 0.05000000074505806                        # 0.05f widened, onHitBlock
MAX_MOTION = 10.0                                      # the game zeroes a loaded Motion component above this


def motion(speed, angle):
    """Start velocity (x, y, z) in blocks per tick for a shot towards +x, `angle` degrees above level."""
    a = math.radians(angle)
    v = (round(speed * math.cos(a), 6), round(speed * math.sin(a), 6), 0.0)
    assert all(abs(c) <= MAX_MOTION for c in v), 'Motion above 10 is dropped by the game'
    return v


def rotation(v):
    """(yaw, pitch) the game itself gives a flying arrow with this velocity, so it does not point wrong in frame one."""
    return (round(math.degrees(math.atan2(v[0], v[2])), 3), round(math.degrees(math.atan2(v[1], math.hypot(v[0], v[2]))), 3))


def _enter(p, d, box):
    """Share of the step p -> p+d at which the ray enters the box (x0, y0, z0, x1, y1, z1), or None."""
    lo, hi = 0.0, 1.0
    for i in range(3):
        if abs(d[i]) < 1e-12:
            if not box[i] <= p[i] <= box[i + 3]:
                return None
            continue
        a, b = sorted(((box[i] - p[i]) / d[i], (box[i + 3] - p[i]) / d[i]))
        lo, hi = max(lo, a), min(hi, b)
        if lo > hi:
            return None
    return lo


GROUND = (-1000.0, -1.0, -1000.0, 1000.0, 0.0, 1000.0)


def fly(start, vel, boxes=(), ground=True, max_ticks=600):
    """points[k] = position after k ticks (points[0] = start, the last one = where it rests in the block it hit)."""
    p, v, points = list(start), list(vel), [tuple(start)]
    solid = list(boxes) + ([GROUND] if ground else [])
    for tick in range(1, max_ticks + 1):
        hits = [s for s in (_enter(p, v, b) for b in solid) if s is not None]
        if hits:
            s = min(hits)
            hit = tuple(p[i] + v[i] * s for i in range(3))
            rest = tuple(hit[i] - PULL_BACK * ((v[i] > 0) - (v[i] < 0)) for i in range(3))
            points.append(rest)
            return {'points': points, 'hit': hit, 'rest': rest, 'ticks': tick}
        p = [p[i] + v[i] for i in range(3)]
        v = [v[0] * DRAG, v[1] * DRAG - GRAVITY, v[2] * DRAG]
        points.append(tuple(p))
    return {'points': points, 'hit': None, 'rest': None, 'ticks': None}


def height_at(points, x):
    """Height of the line where it passes x (on the straight step between two ticks)."""
    for a, b in zip(points, points[1:]):
        if a[0] <= x <= b[0] and b[0] > a[0]:
            return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
    return None


def distance_to_line(q, points):
    """Shortest distance from the point q to the drawn line."""
    best = float('inf')
    for a, b in zip(points, points[1:]):
        d = [b[i] - a[i] for i in range(3)]
        n = sum(c * c for c in d)
        s = max(0.0, min(1.0, sum((q[i] - a[i]) * d[i] for i in range(3)) / n)) if n else 0.0
        best = min(best, math.dist(q, [a[i] + d[i] * s for i in range(3)]))
    return best
