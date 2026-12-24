"""The owner's Minecraft character as a high-end model (CHR-009): the plain base, its face painted from the skin.

Build (Blender, headless):
  python -m bfs blender run bfs/blender/build_hd_minecraft.py -- build
      --out <projects or library .blend, never an existing file>
      [--source library/characters/CHR-001_blocky-base_v004.blend] [--report <projects json>] [--flat-hat]
Then its face map, and the face parts, with the studio's own tools:
  python -m bfs blender run bfs/blender/face_scan.py -- --blend <that file> --out <its face map>
  python -m bfs blender run bfs/blender/add_face_parts.py -- --blend <that file> --map <face map>
      --out <projects ...> --parts brows,lids,pupils,mouth
Check pictures (Blender, headless):
  ... -- render --blend <file> --out-dir renders/_checks/hdchar_<name> [--views front,threeq,side,back,face,gripin]
      [--light studio|night] [--engine cycles|eevee] [--frame N] [--prefix x] [--size 720x900] [--transform agx|standard]
      [--bend bone:x:deg,...]
Side by side (system Python with Pillow):
  python bfs/blender/build_hd_minecraft.py sheet --out renders/_checks/hdchar_<name>/x.jpg --images a.jpg b.jpg
      --labels old new [--cols 2] [--height 900]

What is kept from the source (the studio's plain character): the armature object itself (bone names, rest pose, rolls,
walk action, custom properties), the packed 64x64 skin, the body mesh's shape keys and the properties other tools read.
No eye, lid, brow or mouth part is made here: add_face_parts.py puts those on.

What is new: every base pixel is its own piece of geometry with all its UVs at the texel centre (nothing can bleed or
blur); box edges are rounded; every opaque outer-layer pixel is a raised voxel with a chamfer (no see-through
material); in the two rows the eyes are painted on, the outer layer is one flat panel showing what the game shows from
the front, so face parts sit flat on it; elbows, knees, torso and hips blend smoothly between bones (dual quaternion);
the hands are separate pieces with four fingers and a thumb closed round the rig's own grip line, turning
on a wrist ball inside a glove cuff.

Units below are skin pixels (1 unit = 1.8 / 32 m). A "part" has its own frame: l toward the character's left, b toward
its back, t down the part from its top end (for arms, along the 45 degree A-pose arm).
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

try:
    import bpy
    from mathutils import Matrix, Vector
except ImportError:  # the geometry below is plain Python and is unit tested without Blender
    bpy = None

from bfs import saveguard  # noqa: E402  (standard library only)

UNIT = 1.8 / 32.0
ROOT2 = math.sqrt(0.5)
DEFAULT_SOURCE = "library/characters/CHR-001_blocky-base_v004.blend"
TRIANGLE_BUDGET = 80000
BONES = ["root", "hips", "spine", "chest", "neck", "head", "jaw", "shoulder.L", "upper_arm.L", "forearm.L", "hand.L",
         "shoulder.R", "upper_arm.R", "forearm.R", "hand.R", "thigh.L", "shin.L", "foot.L", "thigh.R", "shin.R",
         "foot.R"]

# part: (base origin, overlay origin, (width, rows, depth)) in the 64x64 slim skin layout
SKIN = {
    "head": ((0, 0), (32, 0), (8, 8, 8)),
    "body": ((16, 16), (16, 32), (8, 12, 4)),
    "arm.R": ((40, 16), (40, 32), (3, 12, 4)),
    "arm.L": ((32, 48), (48, 48), (3, 12, 4)),
    "leg.R": ((0, 16), (0, 32), (4, 12, 4)),
    "leg.L": ((16, 48), (0, 48), (4, 12, 4)),
}
# part: (top end centre, down direction), in units
FRAME = {
    "head": ((0.0, 0.0, 32.0), (0.0, 0.0, -1.0)),
    "body": ((0.0, 0.0, 24.0), (0.0, 0.0, -1.0)),
    "arm.L": ((6.0, 0.0, 22.0), (ROOT2, 0.0, -ROOT2)),
    "arm.R": ((-6.0, 0.0, 22.0), (-ROOT2, 0.0, -ROOT2)),
    "leg.L": ((2.0, 0.0, 12.0), (0.0, 0.0, -1.0)),
    "leg.R": ((-2.0, 0.0, 12.0), (0.0, 0.0, -1.0)),
}
SIDES = ("front", "left", "back", "right")       # a ring: the next column after a face's last one is on the next face
LEG_GAP = 0.0                                     # the legs stand this far in from their shared plane (a gap
                                                  # shows the background as a bright slit)
# at elbows and knees the outer layer lies flatter, or its first raised row ends in a point on a bent joint
FLEX_JOINT, FLEX_REACH, FLEX_LEFT = 5.0, 1.4, 0.3
INNER_FACE = {"leg.L": "right", "leg.R": "left"}  # faces between the legs: painted flat, no voxels
OVERLAY_HEIGHT = {"head": 0.5, "body": 0.25, "arm.L": 0.25, "arm.R": 0.25, "leg.L": 0.25, "leg.R": 0.25}
CHAMFER = {"head": 0.11, "body": 0.07, "arm.L": 0.07, "arm.R": 0.07, "leg.L": 0.07, "leg.R": 0.07}
EYE_ROWS, EYE_COLS = (5, 6), (1, 2, 3, 4, 5, 6)   # outer-layer pixels around the eyes: one flat painted panel
PANEL_END = 7.03                                  # the panel reaches just past the second painted eye row (it ends at
                                                  # t 7), or a strip of eye shows deeper below it and the eyes are not flat
CUFF_T = (9.45, 9.85)                             # the glove cuff sits just inside the sleeve's end

# bone chains down each part and the joints between them: (t of the joint, half width of the blend)
# The wrist does not blend: sword poses turn it by about 95 degrees, so the hand turns as one piece on a wrist ball.
CHAINS = {
    "head": (("head",), ()),
    "body": (("chest", "spine", "hips"), ((4.0, 1.4), (8.0, 1.4))),
    "arm": (("upper_arm", "forearm"), ((5.0, 1.25),)),
    "leg": (("hips", "thigh", "shin", "foot"), ((0.0, 0.9), (5.0, 1.45), (10.0, 0.55))),
}

# the grip: a straight channel through each hand, through the hand bone's middle plus 1 cm. The held handle leans
# toward the fingertips as it goes forward, as in a real hammer grip (a blade leaning back toward the elbow could not be
# held through a film's poses without a broken wrist). The rig records it (bfs_grip_axis_R / _L); animate.py and the
# take builder hold along it.
GRIP_T = 11.0 + 0.01 / UNIT
GRIP_SLOPE = 0.4325                                # outward per unit forward
GRIP_LEAN = 0.175                                  # toward the fingertips per unit forward
GRIP_RADIUS = 0.42                                # the hero sword's wrapped handle is 0.36 to 0.41
HAND_OUTER = 1.52


# ---- small maths ----------------------------------------------------------------------------------

def clamp(x, lo, hi):
    return lo if x < lo else hi if x > hi else x


def add3(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def sub3(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def mul3(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def dot3(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def newell(points):
    """Area-weighted normal of a polygon (any number of corners)."""
    n = [0.0, 0.0, 0.0]
    for i, p in enumerate(points):
        q = points[(i + 1) % len(points)]
        n[0] += (p[1] - q[1]) * (p[2] + q[2])
        n[1] += (p[2] - q[2]) * (p[0] + q[0])
        n[2] += (p[0] - q[0]) * (p[1] + q[1])
    return tuple(n)


# ---- the skin --------------------------------------------------------------------------------------

def kind_of(part):
    return part.split(".")[0]


def left_axis(down):
    return (-down[2], 0.0, down[0])


def to_units(part, l, b, t):
    origin, down = FRAME[part]
    left = left_axis(down)
    return (origin[0] + left[0] * l + down[0] * t, origin[1] + b, origin[2] + left[2] * l + down[2] * t)


def to_world(part, l, b, t):
    return mul3(to_units(part, l, b, t), UNIT)


def rects(part, layer):
    base, over, (w, h, d) = SKIN[part]
    u, v = base if layer == "base" else over
    return {"top": (u + d, v, w, d), "bottom": (u + d + w, v, w, d), "right": (u, v + d, d, h),
            "front": (u + d, v + d, w, h), "left": (u + d + w, v + d, d, h), "back": (u + d + w + d, v + d, w, h)}


def pixel_of(part, side, l, b, t):
    """(column, row) of a side's rectangle that covers the point, for the layout build_character_skin.py uses."""
    w, rows, d = SKIN[part][2]
    fl, fb = l / w + 0.5, b / d + 0.5
    rw = {"front": w, "back": w, "left": d, "right": d, "top": w, "bottom": w}[side]
    if side in ("top", "bottom"):
        col, row, rh = fl * w, (1.0 - fb) * d, d
    else:
        col = {"front": fl, "back": 1.0 - fl, "right": 1.0 - fb, "left": fb}[side] * rw
        row, rh = t, rows
    return int(clamp(math.floor(col), 0, rw - 1)), int(clamp(math.floor(row), 0, rh - 1))


def texel(part, layer, side, col, row):
    x, y, _, _ = rects(part, layer)[side]
    return x + col, y + row


def uv_of(px, py):
    return ((px + 0.5) / 64.0, 1.0 - (py + 0.5) / 64.0)


def rgba_at(skin, px, py):
    """skin: 64 rows (top first) of 64 (r, g, b, a) in 0..255."""
    return tuple(skin[py][px])


def opaque(skin, part, side, col, row):
    return rgba_at(skin, *texel(part, "overlay", side, col, row))[3] > 127


def saturation(rgb):
    high, low = max(rgb), min(rgb)
    return 0.0 if high <= 0 else (high - low) / high


def classify(part, row, rgb) -> str:
    """Which surface a skin pixel is (chooses roughness and bump only; the colour is always the pixel's own)."""
    r, g, b = (c / 255.0 for c in rgb[:3])
    high, low = max(r, g, b), min(r, g, b)
    kind = kind_of(part)
    skin_like = r > 0.8 and 0.55 < g < 0.85 and 0.35 < b < 0.65 and r > g > b
    colourful = saturation((r, g, b)) > 0.45 and high > 0.3
    if kind == "arm" and row >= 10:
        return "glove"
    if kind == "leg" and row >= 9:
        return "trim" if colourful else "shoe" if high > 0.6 else "fabric"
    if kind == "head":
        if r > 0.5 and g < 0.3 and b < 0.3 and saturation((r, g, b)) > 0.75:
            return "felt"
        if low > 0.8:
            return "fur"
        if skin_like or colourful and high > 0.4:
            return "skin"
        return "hair"
    if skin_like:
        return "skin"
    if kind == "body" and colourful:
        return "knit"
    if colourful:
        return "trim"
    return "fabric"


# ---- skinning --------------------------------------------------------------------------------------

def smooth(a, b, x):
    u = clamp((x - a) / (b - a), 0.0, 1.0)
    return u * u * (3.0 - 2.0 * u)


def chain_of(part):
    kind = kind_of(part)
    bones, joints = CHAINS[kind]
    if kind in ("arm", "leg"):
        side = part.split(".")[1]
        bones = tuple(b if b == "hips" else f"{b}.{side}" for b in bones)
    return bones, joints


def weights(part, t) -> dict:
    """{bone: weight} at distance t down the part; the weights add to 1."""
    bones, joints = chain_of(part)
    out = {}
    for i, bone in enumerate(bones):
        w = 1.0
        if i > 0:
            c, half = joints[i - 1]
            w *= smooth(c - half, c + half, t)
        if i < len(joints):
            c, half = joints[i]
            w *= 1.0 - smooth(c - half, c + half, t)
        if w > 1e-5:
            out[bone] = w
    total = sum(out.values())
    return {k: v / total for k, v in out.items()}


def cuts(part, step=0.25):
    """Extra edge loops (t positions) so every blend zone bends smoothly. Base geometry and voxels share them."""
    out = set()
    for c, half in chain_of(part)[1]:
        n = max(2, int(round(2 * half / step)))
        out.update(round(c - half + 2 * half * i / n, 4) for i in range(n + 1))
    return sorted(out)


# ---- geometry ---------------------------------------------------------------------------------------

class Surface:
    """Collected geometry: world vertices with bone weights, and faces with a texel and a surface kind."""

    def __init__(self):
        self.verts, self.weights, self.faces, self.texels, self.kinds, self.layers = [], [], [], [], [], []

    def add(self, points, point_weights, faces, layer):
        """points in metres; faces: (indices, outward direction, (px, py), kind). Winding is turned to face outward."""
        base = len(self.verts)
        self.verts.extend(points)
        self.weights.extend(point_weights)
        for ids, outward, tex, kind in faces:
            if outward is not None and dot3(newell([points[i] for i in ids]), outward) < 0:
                ids = list(reversed(ids))
            self.faces.append([base + i for i in ids])
            self.texels.append(tex)
            self.kinds.append(kind)
            self.layers.append(layer)

    def triangles(self):
        return sum(len(f) - 2 for f in self.faces)


def axis_lines(lo, hi, r_lo, r_hi, inner=()):
    pts = [lo, hi]
    if r_lo > 0:
        pts += [lo + r_lo * 0.3, lo + r_lo * 0.62, lo + r_lo]
    if r_hi > 0:
        pts += [hi - r_hi * 0.3, hi - r_hi * 0.62, hi - r_hi]
    pts += [x for x in inner if lo + r_lo + 1e-3 < x < hi - r_hi - 1e-3]
    out = []
    for x in sorted(pts):
        if not out or x - out[-1] > 1e-4:
            out.append(x)
    return out


def rounded_box(lo, hi, radius, inner=((), (), ())):
    """A closed box with rounded edges as a grid of quads.

    lo, hi: two corners (a, b, c); radius: (ra, rb, rc at the low end, rc at the high end); inner: extra grid lines per
    axis. Returns (vertices, faces); a face is (indices, side name, (axis, sign), middle point before rounding). Side
    names follow a part's axes: a low/high = right/left, b = front/back, c = top/bottom."""
    ra, rb, rc0, rc1 = radius
    r_lo, r_hi = (ra, rb, rc0), (ra, rb, rc1)
    lines = [axis_lines(lo[i], hi[i], r_lo[i], r_hi[i], inner[i]) for i in range(3)]
    verts, index, faces = [], {}, []

    def vert(p):
        key = tuple(round(c, 5) for c in p)
        if key not in index:
            centre = [clamp(p[i], lo[i] + r_lo[i], hi[i] - r_hi[i]) for i in range(3)]
            off = [p[i] - centre[i] for i in range(3)]
            rad = [r_lo[i] if off[i] < 0 else r_hi[i] for i in range(3)]
            scaled = [off[i] / rad[i] if rad[i] > 1e-9 else 0.0 for i in range(3)]
            length = math.sqrt(sum(s * s for s in scaled))
            if length > 1.0 + 1e-6:
                q = tuple(centre[i] + (scaled[i] / length * rad[i] if rad[i] > 1e-9 else off[i]) for i in range(3))
            else:
                q = tuple(p)
            index[key] = len(verts)
            verts.append(q)
        return index[key]

    names = (("right", "left"), ("front", "back"), ("top", "bottom"))
    for axis in range(3):
        u, v = [i for i in range(3) if i != axis]
        for end, value in enumerate((lo[axis], hi[axis])):
            for i in range(len(lines[u]) - 1):
                for j in range(len(lines[v]) - 1):
                    quad = []
                    for du, dv in ((0, 0), (1, 0), (1, 1), (0, 1)):
                        p = [0.0, 0.0, 0.0]
                        p[axis], p[u], p[v] = value, lines[u][i + du], lines[v][j + dv]
                        quad.append(p)
                    mid = tuple(sum(p[k] for p in quad) / 4.0 for k in range(3))
                    ids = [vert(p) for p in quad]
                    faces.append((ids, names[axis][end], (axis, 1 if end else -1), mid))
    return verts, faces


def part_direction(part, axis, sign):
    """World direction of a part axis (0 = left, 1 = back, 2 = down)."""
    origin = to_units(part, 0.0, 0.0, 0.0)
    step = [0.0, 0.0, 0.0]
    step[axis] = float(sign)
    return sub3(to_units(part, *step), origin)


def base_box(surface, skin, part, t0, t1, radius, composite_sides=(), t_inset=None):
    """The base layer of a part from t0 to t1, one grid cell per skin pixel."""
    w, rows, d = SKIN[part][2]
    l0, l1 = -w / 2.0, w / 2.0
    if part == "leg.L":
        l0 += LEG_GAP
    if part == "leg.R":
        l1 -= LEG_GAP
    inner = ([-w / 2.0 + i for i in range(w + 1)], [-d / 2.0 + i for i in range(d + 1)],
             sorted(set([float(i) for i in range(rows + 1)] + cuts(part))))
    verts, faces = rounded_box((l0, -d / 2.0, t0), (l1, d / 2.0, t1), radius, inner)
    if t_inset:                                    # tuck the part of a leg that stands inside the torso
        above, scale = t_inset
        verts = [(l * (1 - (1 - scale) * smooth(above, above - 0.3, t)),
                  b * (1 - (1 - scale) * smooth(above, above - 0.3, t)), t) for l, b, t in verts]
    out = []
    for ids, side, (axis, sign), mid in faces:
        col, row = pixel_of(part, side, *mid)
        tex = texel(part, "base", side, col, row)
        row_in_part = row if side not in ("top", "bottom") else (0 if side == "top" else rows - 1)
        if side in composite_sides and opaque(skin, part, side, col, row):
            tex = texel(part, "overlay", side, col, row)
        out.append((ids, part_direction(part, axis, sign), tex, classify(part, row_in_part, rgba_at(skin, *tex))))
    surface.add([to_world(part, *v) for v in verts], [weights(part, v[2]) for v in verts], out, "base")


def voxel(p0, p1, q0, q1, h, ch, width, mit_lo, mit_hi, walls, extra=(), eps=0.02):
    """One raised pixel on a face, in the face's own space (p across, z out of the face, q down).

    A mitred side meets the voxel round the box edge on the 45 degree plane, so the two make one chamfered corner.
    walls: which of "lo", "hi", "q0", "q1", "bottom" need faces. Returns [(four corners, outward direction)]."""
    inside = [q for q in extra if q0 + ch + 1e-3 < q < q1 - ch - 1e-3]
    q_top = [q0 + ch] + inside + [q1 - ch]
    q_base = [q0] + inside + [q1]

    def lo(level, q):
        if level == "T":
            return (-(h - ch) if mit_lo else p0 + ch, h, q)
        z = (h - ch / 2.0 if mit_lo else h - ch) if level == "S" else -eps
        return (-z if mit_lo else p0, z, q)

    def hi(level, q):
        if level == "T":
            return (width + (h - ch) if mit_hi else p1 - ch, h, q)
        z = (h - ch / 2.0 if mit_hi else h - ch) if level == "S" else -eps
        return (width + z if mit_hi else p1, z, q)

    out = []
    for k in range(len(q_top) - 1):
        a, b, c, d = q_top[k], q_top[k + 1], q_base[k], q_base[k + 1]
        out.append(([lo("T", a), hi("T", a), hi("T", b), lo("T", b)], (0, 1, 0)))
        out.append(([lo("S", c), lo("T", a), lo("T", b), lo("S", d)], (-1, 1, 0)))
        out.append(([hi("S", c), hi("T", a), hi("T", b), hi("S", d)], (1, 1, 0)))
        if walls.get("lo") and not mit_lo:
            out.append(([lo("B", c), lo("S", c), lo("S", d), lo("B", d)], (-1, 0, 0)))
        if walls.get("hi") and not mit_hi:
            out.append(([hi("B", c), hi("S", c), hi("S", d), hi("B", d)], (1, 0, 0)))
        if walls.get("bottom"):
            out.append(([lo("B", c), hi("B", c), hi("B", d), lo("B", d)], (0, -1, 0)))
    first, last = (q_base[0], q_top[0]), (q_base[-1], q_top[-1])
    out.append(([lo("S", first[0]), hi("S", first[0]), hi("T", first[1]), lo("T", first[1])], (0, 1, -1)))
    out.append(([lo("S", last[0]), hi("S", last[0]), hi("T", last[1]), lo("T", last[1])], (0, 1, 1)))
    if walls.get("q0"):
        out.append(([lo("B", q0), hi("B", q0), hi("S", q0), lo("S", q0)], (0, 0, -1)))
    if walls.get("q1"):
        out.append(([lo("B", q1), hi("B", q1), hi("S", q1), lo("S", q1)], (0, 0, 1)))
    return out


def side_width(part, side):
    w, _, d = SKIN[part][2]
    return w if side in ("front", "back") else d


def growth(part, side):
    """(extra at the first column's edge, extra at the last column's edge) of the outer layer's pixel grid."""
    h = OVERLAY_HEIGHT[part]
    if part == "leg.L" and side == "front" or part == "leg.R" and side == "back":
        return -LEG_GAP, h
    if part == "leg.R" and side == "front" or part == "leg.L" and side == "back":
        return h, -LEG_GAP
    return h, h


def column_edges(part, side, col):
    width = side_width(part, side)
    low, high = growth(part, side)
    size = (width + low + high) / width
    return -low + col * size, -low + (col + 1) * size


def row_t(part, row):
    """t of the upper edge of an outer-layer row. The layer grows past a part's free top end, as in the game."""
    kind = kind_of(part)
    if kind == "head":
        return -0.5 + row * 8.5 / 8.0
    if kind == "body" and row <= 4:
        return -0.25 + row * 4.25 / 4.0
    if kind == "arm" and row <= 5:
        return -0.25 + row * 5.25 / 5.0
    return float(row)


def face_point(part, side, p, z, t):
    w, _, d = SKIN[part][2]
    if side == "front":
        return (-w / 2.0 + p, -d / 2.0 - z, t)
    if side == "left":
        return (w / 2.0 + z, -d / 2.0 + p, t)
    if side == "back":
        return (w / 2.0 - p, d / 2.0 + z, t)
    return (-w / 2.0 - z, d / 2.0 - p, t)


def on_panel(part, side, col, row) -> bool:
    return part == "head" and side == "front" and row in EYE_ROWS and col in EYE_COLS


def has_voxel(skin, part, side, col, row) -> bool:
    """True where something stands raised on a side (a voxel, or the face panel)."""
    if on_panel(part, side, col, row):
        return True
    if INNER_FACE.get(part) == side:
        return False
    if kind_of(part) == "arm" and row >= 10:        # the glove is the hand itself
        return False
    return opaque(skin, part, side, col, row)


def overlay_cells(skin):
    """Every raised pixel: where it is, how high, and which of its sides meet a neighbour."""
    cells = []
    for part in SKIN:
        rows = SKIN[part][2][1]
        for k, side in enumerate(SIDES):
            width = side_width(part, side)
            for row in range(rows):
                for col in range(width):
                    if on_panel(part, side, col, row) or not has_voxel(skin, part, side, col, row):
                        continue
                    h = OVERLAY_HEIGHT[part]
                    p0, p1 = column_edges(part, side, col)
                    t0, t1 = row_t(part, row), row_t(part, row + 1)
                    if kind_of(part) == "arm" and row == 9:
                        t1 = min(t1, 9.62)                    # the sleeve ends here and the glove comes out of it
                    if on_panel(part, side, col, row - 1):
                        t0 = max(t0, PANEL_END)               # the row under the eye panel starts where the panel ends
                    mitres = []
                    for end, step in ((0, -1), (width - 1, 1)):
                        other = SIDES[(k + step) % 4]
                        other_col = side_width(part, other) - 1 if step < 0 else 0
                        mitres.append(col == end and has_voxel(skin, part, other, other_col, row))

                    def joined(c, r):
                        return 0 <= c < width and 0 <= r < rows and has_voxel(skin, part, side, c, r)

                    walls = {"lo": not joined(col - 1, row), "hi": not joined(col + 1, row),
                             "q0": not joined(col, row - 1), "q1": not joined(col, row + 1),
                             "bottom": col in (0, width - 1) or row == 0}
                    ch = min(CHAMFER[part], 0.45 * h)
                    cells.append({"part": part, "side": side, "col": col, "row": row, "p": (p0, p1), "t": (t0, t1),
                                  "h": h, "ch": ch, "width": width, "mit": tuple(mitres), "walls": walls})
    return cells


def flex(part, t) -> float:
    """The share of its height the outer layer keeps at distance t down the part (arms and legs dip at the joint)."""
    if kind_of(part) not in ("arm", "leg"):
        return 1.0
    near = clamp(1.0 - abs(t - FLEX_JOINT) / FLEX_REACH, 0.0, 1.0)
    return 1.0 - (1.0 - FLEX_LEFT) * near * near * (3.0 - 2.0 * near)


def pressed(part, l, b, t):
    """A point of the outer layer with its distance from the base surface reduced by flex(). It works on the part's
    own axes, so the two voxels that share a box edge stay together."""
    keep = flex(part, t)
    if keep >= 1.0:
        return (l, b, t)
    w, _, d = SKIN[part][2]
    out = []
    for value, half in ((l, w / 2.0), (b, d / 2.0)):
        out.append(math.copysign(half + (abs(value) - half) * keep, value) if abs(value) > half else value)
    return (out[0], out[1], t)


def add_voxel(surface, part, faces, mapping, tex, kind):
    """faces from voxel(); mapping(p, z, q) -> (l, b, t) of the part."""
    points, params, index, out = [], [], {}, []
    for corners, outward in faces:
        ids = []
        for corner in corners:
            local = pressed(part, *mapping(*corner))
            key = tuple(round(c, 5) for c in local)
            if key not in index:
                index[key] = len(points)
                points.append(to_world(part, *local))
                params.append(local[2])
            if index[key] not in ids:
                ids.append(index[key])
        if len(ids) < 3:
            continue
        origin = to_units(part, *mapping(0.0, 0.0, 0.0))
        world_out = sub3(to_units(part, *mapping(*outward)), origin)
        out.append((ids, world_out, tex, kind))
    surface.add(points, [weights(part, t) for t in params], out, "outer")


def add_overlay(surface, skin):
    cells = overlay_cells(skin)
    for c in cells:
        part, side = c["part"], c["side"]
        faces = voxel(c["p"][0], c["p"][1], c["t"][0], c["t"][1], c["h"], c["ch"], c["width"], c["mit"][0],
                      c["mit"][1], c["walls"], cuts(part))
        tex = texel(part, "overlay", side, c["col"], c["row"])
        add_voxel(surface, part, faces, lambda p, z, q, part=part, side=side: face_point(part, side, p, z, q), tex,
                  classify(part, c["row"], rgba_at(skin, *tex)))
    return len(cells)


def panel_bounds():
    """(l low, l high, t low, t high) of the flat panel the eyes are painted on, in the head's own units."""
    return (-4.0 + column_edges("head", "front", EYE_COLS[0])[0], -4.0 + column_edges("head", "front", EYE_COLS[-1])[1],
            row_t("head", EYE_ROWS[0]), PANEL_END)


def panel_rows():
    """The outer-layer rows the panel reaches into: the two eye rows and the top edge of the one below."""
    return (*EYE_ROWS, EYE_ROWS[-1] + 1)


def panel_texel(skin, l, t):
    """The pixel seen from the front at (l, t) on the panel: the outer layer's own where it has one there, else the
    base pixel straight behind (what the game shows from the front). The thin strip between the second outer eye row
    (it ends at t 6.94) and the painted eyes' lower edge (t 7) carries on the row above it, so no sliver of skin shows
    under the fringe."""
    col = next(c for c in EYE_COLS if l <= -4.0 + column_edges("head", "front", c)[1] + 1e-6)
    row = next(r for r in panel_rows() if t <= row_t("head", r + 1) + 1e-6)
    if row > EYE_ROWS[-1] and t < 7.0 and not opaque(skin, "head", "front", col, row):
        row = EYE_ROWS[-1]
    if opaque(skin, "head", "front", col, row):
        return texel("head", "overlay", "front", col, row)
    return texel("head", "base", "front", *pixel_of("head", "front", l, -4.0, t))


def add_face_panel(surface, skin):
    """The two rows the eyes are painted on, as one flat surface level with the rest of the outer layer: no groove and
    no raised hair piece crosses the eyes, so face parts sit flat on it."""
    l0, l1, t0, t1 = panel_bounds()
    columns = [-4.0 + column_edges("head", "front", c)[0] for c in EYE_COLS] + [l1]
    rows = [row_t("head", r) for r in panel_rows()] + [t1]
    lines = (sorted(columns + [-4.0 + i for i in range(9)]), (), sorted(rows + [float(i) for i in range(9)]))
    lo, hi = (l0, -4.0 - OVERLAY_HEIGHT["head"], t0), (l1, -3.98, t1)
    verts, faces = rounded_box(lo, hi, (0.09, 0.09, 0.09, 0.02), lines)       # a tight lower edge: flat down to t 7
    out = []
    for ids, _, (axis, sign), mid in faces:
        l, t = clamp(mid[0], l0 + 0.01, l1 - 0.01), clamp(mid[2], t0 + 0.01, t1 - 0.01)
        tex = panel_texel(skin, l, t)
        out.append((ids, part_direction("head", axis, sign), tex,
                    classify("head", int(clamp(t, 0, 7)), rgba_at(skin, *tex))))
    surface.add([to_world("head", *v) for v in verts], [{"head": 1.0} for _ in verts], out, "panel")
    return 1


def crown_height(col, row) -> float:
    return 0.5 if 1 <= col <= 6 and 1 <= row <= 6 else 0.22


def add_hat_crown(surface, skin):
    """The top of the Santa hat as raised pixels (the skin's own top-face pixels), two steps high. It brings the model
    to the same total height as CHR-005, whose outer box ended half a pixel above the head."""
    for row in range(8):
        for col in range(8):
            h = crown_height(col, row)
            lower = {name: not (0 <= c < 8 and 0 <= r < 8 and abs(crown_height(c, r) - h) < 1e-6)
                     for name, c, r in (("lo", col - 1, row), ("hi", col + 1, row), ("q0", col, row - 1),
                                        ("q1", col, row + 1))}
            lower["bottom"] = h < 0.3
            faces = voxel(col, col + 1, row, row + 1, h, 0.1, 8, False, False, lower)
            tex = texel("head", "base", "top", col, row)
            add_voxel(surface, "head", faces, lambda p, z, q: (-4.0 + p, 4.0 - q, -z), tex,
                      classify("head", 0, rgba_at(skin, *tex)))
    return 64


# ---- hands ------------------------------------------------------------------------------------------

def grip_centre(b):
    """(outward, t) of the grip channel's middle at depth b (b below 0 is the front)."""
    return (-GRIP_SLOPE * b, GRIP_T - GRIP_LEAN * b)


def hold_dir(side) -> tuple:
    """The direction of a held handle (toward the blade) in the resting character's space, for the hand "R" or "L"."""
    outward = -1.0 if side == "R" else 1.0
    across = outward * (GRIP_SLOPE + GRIP_LEAN) * ROOT2     # "outward" and "toward the fingertips" in the A-pose
    up = (GRIP_SLOPE - GRIP_LEAN) * ROOT2
    size = math.sqrt(across * across + 1.0 + up * up)
    return (across / size, -1.0 / size, up / size)


def chamfer_corners(poly, cut):
    """Each corner of a polygon replaced by two points `cut` away along its edges."""
    out = []
    n = len(poly)
    for i, p in enumerate(poly):
        k = cut[i] if isinstance(cut, (list, tuple)) else cut
        for other in (poly[i - 1], poly[(i + 1) % n]):
            dx, dy = other[0] - p[0], other[1] - p[1]
            length = math.hypot(dx, dy) or 1.0
            step = min(k, 0.42 * length)
            out.append((p[0] + dx / length * step, p[1] + dy / length * step))
    return out


def signed_area(poly):
    return 0.5 * sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(poly, poly[1:] + poly[:1]))


def inset_polygon(poly, c):
    """The polygon moved inward by c (each corner along the bisector of its two edges)."""
    n = len(poly)
    turn = 1.0 if signed_area(poly) > 0 else -1.0
    normals = []
    for i in range(n):
        p, q = poly[i], poly[(i + 1) % n]
        dx, dy = q[0] - p[0], q[1] - p[1]
        length = math.hypot(dx, dy) or 1.0
        normals.append((-dy / length * turn, dx / length * turn))
    out = []
    for i, p in enumerate(poly):
        a, b = normals[i - 1], normals[i]
        k = c / max(0.35, 1.0 + a[0] * b[0] + a[1] * b[1])
        out.append((p[0] + (a[0] + b[0]) * k, p[1] + (a[1] + b[1]) * k))
    return out


def subdivide(poly, counts):
    out = []
    for i, p in enumerate(poly):
        q = poly[(i + 1) % len(poly)]
        for k in range(counts[i]):
            out.append((p[0] + (q[0] - p[0]) * k / counts[i], p[1] + (q[1] - p[1]) * k / counts[i]))
    return out


def extrude(shape, b0, b1, ch=0.11, cut=0.16, step=0.5):
    """A solid with the outline shape(b) = [(outward, t)] swept from b0 to b1, with rounded edges.

    Returns (vertices (o, b, t), faces (indices, outward direction in (o, b, t)))."""
    lines = [b0, b0 + ch * 0.35, b0 + ch]
    lines += [x for x in (-1.0, -0.5, 0.0, 0.5, 1.0) if b0 + ch + 0.06 < x < b1 - ch - 0.06]
    lines += [b1 - ch, b1 - ch * 0.35, b1]
    middle = chamfer_corners(shape((b0 + b1) / 2.0), cut)
    counts = [max(1, int(math.ceil(math.dist(p, middle[(i + 1) % len(middle)]) / step)))
              for i, p in enumerate(middle)]
    rings = []
    for k, b in enumerate(lines):
        poly = subdivide(chamfer_corners(shape(b), cut), counts)
        shrink = ch if k in (0, len(lines) - 1) else ch * 0.32 if k in (1, len(lines) - 2) else 0.0
        if shrink:
            poly = inset_polygon(poly, shrink)
        rings.append([(o, b, t) for o, t in poly])
    n = len(rings[0])
    verts = [v for ring in rings for v in ring]
    turn = 1.0 if signed_area([(v[0], v[2]) for v in rings[2]]) > 0 else -1.0
    faces = []
    for k in range(len(rings) - 1):
        lean = -1.0 if k < 2 else 1.0 if k >= len(rings) - 3 else 0.0
        for i in range(n):
            j = (i + 1) % n
            p, q = rings[2][i], rings[2][j]
            dx, dt = q[0] - p[0], q[2] - p[2]
            length = math.hypot(dx, dt) or 1.0
            outward = (dt / length * turn, lean, -dx / length * turn)
            faces.append(([k * n + i, k * n + j, (k + 1) * n + j, (k + 1) * n + i], outward))
    faces.append((list(range(n)), (0.0, -1.0, 0.0)))
    faces.append((list(range((len(rings) - 1) * n, len(rings) * n)), (0.0, 1.0, 0.0)))
    return verts, faces


def beam(a, b, half_out, half_wide, radius, over=0.16):
    """A rounded bar from point a to point b of (outward, back, t), half_out thick toward the body and half_wide wide.
    Returns (vertices, faces (indices, outward direction)) like extrude()."""
    along = sub3(b, a)
    length = math.sqrt(dot3(along, along))
    u = mul3(along, 1.0 / length)
    v = sub3((1.0, 0.0, 0.0), mul3(u, u[0]))
    v = mul3(v, 1.0 / math.sqrt(dot3(v, v)))
    w = (u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0])
    local, faces = rounded_box((-half_out, -half_wide, -over), (half_out, half_wide, length + over),
                               (radius, radius, radius, radius), ((), (), (length * 0.5,)))
    axes = (v, w, u)
    verts = [add3(a, add3(add3(mul3(v, x), mul3(w, y)), mul3(u, z))) for x, y, z in local]
    return verts, [(ids, mul3(axes[axis], float(sign))) for ids, _, (axis, sign), _mid in faces]


def hand_pieces():
    """[(name, vertices, faces)] of one hand in (outward, back, t): a heel, four fingers with knuckles and a thumb
    closed round the grip, and a plug in each end of the grip that a held handle goes through (so a held prop meets
    the glove all round, and an empty hand is a closed fist)."""
    R = GRIP_RADIUS
    pieces = []

    def heel(b):
        oc, tc = grip_centre(b)
        inner = max(oc - R - 0.4, -1.36)
        return [(HAND_OUTER - 0.06, 9.7), (HAND_OUTER - 0.06, tc - R + 0.04), (inner, tc - R + 0.04), (inner, 9.7)]

    pieces.append(("heel", *extrude(heel, -0.74, 1.56, ch=0.14, cut=0.2)))
    width, gap = 0.74, 0.047
    for i in range(4):
        b0 = -1.55 + i * (width + gap)
        b1 = b0 + width
        mid = (b0 + b1) / 2.0
        reach = (0.56, 0.6, 0.56, 0.46)[i]
        end = grip_centre(mid)[1] + R + reach
        inner_th = (0.5, 0.52, 0.5, 0.44)[i]

        def finger(b, end=end, inner_th=inner_th):
            oc, tc = grip_centre(b)
            inner = oc - R - inner_th
            return [(HAND_OUTER, tc - R - 0.04), (HAND_OUTER, end - 0.72), (HAND_OUTER + 0.16, end - 0.54),
                    (HAND_OUTER + 0.14, end - 0.16), (HAND_OUTER - 0.12, end), (inner, end), (inner, tc - 0.36),
                    (oc - R, tc - 0.36), (oc - R, tc + R), (oc + R, tc + R), (oc + R, tc - R - 0.04)]

        pieces.append((f"finger{i + 1}", *extrude(finger, b0, b1, ch=0.1, cut=0.17)))

    def thumb(b):
        oc, tc = grip_centre(b)
        top = min(9.9, tc - R - 0.6)
        inner = oc - R - 0.72
        return [(HAND_OUTER - 0.14, top), (HAND_OUTER - 0.14, tc - R), (oc - R, tc - R), (oc - R, tc + 0.34),
                (inner + 0.22, tc + 0.48), (inner, tc + 0.2), (inner, top)]

    # a wider bevel than this makes the stepped end outline cross itself (dark shards on the fist), and an end flush
    # with the cuff's side (-1.74) flickers black
    pieces.append(("thumb", *extrude(thumb, -1.69, -0.86, ch=0.1, cut=0.18)))

    def over(b, dt):
        oc, tc = grip_centre(b)
        return (oc - R - 0.76, b, tc + dt)

    # the end of the thumb lies slantwise over the first two fingers, standing proud of them
    pieces.append(("thumbtip", *beam(over(-1.42, -0.18), over(-0.34, 0.62), 0.25, 0.34, 0.21)))

    def plug(b):
        oc, tc = grip_centre(b)
        half = R + 0.06
        return [(oc - half, tc - half), (oc + half, tc - half), (oc + half, tc + half), (oc - half, tc + half)]

    for name, b0, b1 in (("plug_front", -1.36, -1.16), ("plug_back", 1.22, 1.42)):
        pieces.append((name, *extrude(plug, b0, b1, ch=0.06, cut=0.2)))
    return pieces


def glove_texel(skin, part, normal, centre):
    """The glove pixel of the skin for a hand face, from its direction and place in the arm's frame."""
    l, b, t = centre
    axis = max(range(3), key=lambda i: abs(normal[i]))
    side = (("right", "left"), ("front", "back"), ("top", "bottom"))[axis][1 if normal[axis] > 0 else 0]
    if side in ("top", "bottom"):
        side = "bottom"
        col, row = pixel_of(part, side, l, b, t)
        candidates = [(col, row)]
    else:
        col, row = pixel_of(part, side, l, b, clamp(t, 10.0, 11.99))
        candidates = [(col, row), (col, 21 - row)]
    for c, r in candidates:
        tex = texel(part, "overlay", side, c, r)
        if rgba_at(skin, *tex)[3] > 127:
            return tex
    return texel(part, "overlay", "right" if part == "arm.R" else "left", 1, 10)


def add_hands(surface, skin):
    count = 0
    for part, sign in (("arm.L", 1.0), ("arm.R", -1.0)):
        bone = "hand." + part.split(".")[1]
        for _, verts, faces in hand_pieces():
            local = [(sign * o, b, t) for o, b, t in verts]
            points = [to_world(part, *v) for v in local]
            origin = to_units(part, 0.0, 0.0, 0.0)
            out = []
            for ids, direction in faces:
                normal = (sign * direction[0], direction[1], direction[2])
                centre = tuple(sum(local[i][k] for i in ids) / len(ids) for k in range(3))
                world_out = sub3(to_units(part, *normal), origin)
                tex = glove_texel(skin, part, normal, centre)
                out.append((ids, world_out, tex, "glove"))
            surface.add(points, [{bone: 1.0} for _ in points], out, "hand")
            count += 1
        # the glove cuff at the end of the forearm, and the wrist ball the hand turns on
        forearm = "forearm." + part.split(".")[1]
        for name, lo, hi, radius, owner in (
                ("cuff", (-1.42, -1.74, CUFF_T[0]), (1.42, 1.74, CUFF_T[1]), (0.24, 0.24, 0.16, 0.16), forearm),
                ("wrist", (-0.9, -1.1, 9.35), (0.9, 1.1, 10.25), (0.6, 0.6, 0.4, 0.4), bone)):
            inner = ((-0.5, 0.5), (-1.0, 0.0, 1.0), (10.0,))
            verts, faces = rounded_box(lo, hi, radius, inner)
            out = []
            for ids, _, (axis, sgn), mid in faces:
                normal = [0.0, 0.0, 0.0]
                normal[axis] = float(sgn)
                if axis == 2:
                    tex = glove_texel(skin, part, (sign, 0.0, 0.0), (mid[0], mid[1], 10.2))
                else:
                    tex = glove_texel(skin, part, tuple(normal), mid)
                out.append((ids, part_direction(part, axis, sgn), tex, "glove"))
            surface.add([to_world(part, *v) for v in verts], [{owner: 1.0} for _ in verts], out, "hand")
            count += 1
    return count


def add_plain_box(surface, lo, hi, radius, tex, kind, weigh, inner=((), (), ())):
    """A rounded box given in units in world axes, one texel, weights from weigh((x, y, z))."""
    verts, faces = rounded_box(lo, hi, radius, inner)
    out = []
    for ids, _, (axis, sign), _mid in faces:
        direction = [0.0, 0.0, 0.0]
        direction[axis] = float(sign)
        out.append((ids, tuple(direction), tex, kind))
    surface.add([mul3(v, UNIT) for v in verts], [weigh(v) for v in verts], out, "joint")


def add_joints(surface, skin):
    """What shows when a neck or shoulder opens: a neck and two shoulder pieces."""
    neck_tex = texel("head", "base", "bottom", 3, 5)

    def neck(v):
        k = smooth(23.4, 24.7, v[2])
        return {name: w for name, w in (("chest", 1.0 - k), ("head", k)) if w > 1e-5}

    add_plain_box(surface, (-2.1, -1.55, 22.7), (2.1, 1.55, 24.85), (0.7, 0.7, 0.4, 0.4), neck_tex,
                  classify("head", 7, rgba_at(skin, *neck_tex)), neck,
                  ((), (), [22.7 + 0.25 * i for i in range(9)]))
    for side, sign, part in (("L", 1.0, "arm.L"), ("R", -1.0, "arm.R")):
        tex = texel("body", "base", "left" if sign > 0 else "right", 1, 3)
        xs = sorted((sign * 3.7, sign * 5.5))

        def sleeve(v, side=side):
            # the end at the torso stays with the shoulder, the far end goes with the arm, so no pose leaves a stub
            k = smooth(4.15, 5.15, abs(v[0]))
            both = ((f"shoulder.{side}", 1.0 - k), (f"upper_arm.{side}", k))
            return {name: w for name, w in both if w > 1e-5}

        add_plain_box(surface, (xs[0], -1.88, 20.3), (xs[1], 1.88, 22.05), (0.6, 0.6, 0.6, 0.6), tex, "fabric", sleeve,
                      ([sign * (4.15 + 0.2 * i) for i in range(6)], (), ()))


# ---- the whole body ---------------------------------------------------------------------------------

def build_surface(skin, flat_hat=False):
    """All geometry of the body mesh and a count of what went into it."""
    s = Surface()
    counts = {}
    # the head's top edge stays sharp under the hat crown (a round one would leave a dark slit below it)
    base_box(s, skin, "head", 0.0, 8.0, (0.2, 0.2, 0.2 if flat_hat else 0.05, 0.2))
    base_box(s, skin, "body", 0.0, 12.0, (0.28, 0.28, 0.28, 0.22))
    for part in ("arm.L", "arm.R"):
        base_box(s, skin, part, -0.12, 9.62, (0.34, 0.34, 0.75, 0.2))
    for part in ("leg.L", "leg.R"):
        base_box(s, skin, part, -1.1, 12.0, (0.2, 0.2, 0.4, 0.12), (INNER_FACE[part], "bottom"), (-0.05, 0.9))
    counts["base_triangles"] = s.triangles()
    counts["outer_voxels"] = add_overlay(s, skin)
    counts["face_panels"] = add_face_panel(s, skin)
    counts["hat_crown_voxels"] = 0 if flat_hat else add_hat_crown(s, skin)
    counts["hand_pieces"] = add_hands(s, skin)
    add_joints(s, skin)
    return s, counts


# ---- Blender: materials and meshes -------------------------------------------------------------------

# kind: roughness, roughness spread, bump strength, bump distance (m), pattern scale, sheen, pattern
LOOKS = {
    "skin": (0.58, 0.08, 0.18, 0.0016, 95.0, 0.0, "noise"),
    "hair": (0.44, 0.16, 0.55, 0.0030, 60.0, 0.08, "strands"),
    "felt": (0.82, 0.08, 0.45, 0.0022, 130.0, 0.30, "noise"),
    "fur": (0.93, 0.05, 0.85, 0.0042, 85.0, 0.40, "noise"),
    "fabric": (0.74, 0.12, 0.22, 0.0016, 55.0, 0.14, "weave"),
    "knit": (0.82, 0.08, 0.60, 0.0030, 48.0, 0.20, "knit"),
    "trim": (0.42, 0.08, 0.20, 0.0014, 110.0, 0.05, "noise"),
    "shoe": (0.34, 0.10, 0.15, 0.0012, 90.0, 0.0, "noise"),
    "glove": (0.52, 0.12, 0.35, 0.0016, 120.0, 0.05, "noise"),
}


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def socket(node, *names):
    for name in names:
        if name in node.inputs:
            return node.inputs[name]
    return None


def put(node, name, value):
    s = socket(node, name)
    if s is not None:
        s.default_value = value


def new_material(name):
    mat = bpy.data.materials.new(name)
    if mat.node_tree is None:
        mat.use_nodes = True
    mat.node_tree.nodes.clear()
    return mat


def skin_material(name, image, kind):
    """The skin pixel as it is (Closest filtering), with a surface that suits what the pixel shows."""
    rough, spread, strength, distance, scale, sheen, pattern = LOOKS[kind]
    mat = new_material(name)
    nt = mat.node_tree
    N, link = nt.nodes.new, nt.links.new
    out, bsdf, tex = N("ShaderNodeOutputMaterial"), N("ShaderNodeBsdfPrincipled"), N("ShaderNodeTexImage")
    tex.image, tex.interpolation, tex.extension = image, "Closest", "EXTEND"
    tex.location, bsdf.location, out.location = (-420, 260), (40, 200), (360, 200)
    link(tex.outputs["Color"], bsdf.inputs["Base Color"])
    attr = N("ShaderNodeAttribute")
    attr.attribute_name = "hd_rest"
    attr.location = (-1100, -120)
    stretch = N("ShaderNodeMapping")
    stretch.location = (-900, -120)
    link(attr.outputs["Vector"], stretch.inputs["Vector"])
    if pattern == "strands":
        stretch.inputs["Scale"].default_value = (2.2, 2.2, 0.22)
    noise = N("ShaderNodeTexNoise")
    noise.location = (-700, -80)
    put(noise, "Scale", scale)
    put(noise, "Detail", 2.0)
    link(stretch.outputs["Vector"], noise.inputs["Vector"])
    height = noise.outputs["Fac"]
    if pattern in ("weave", "knit"):
        waves = []
        for k, axis in enumerate(("Z", "X") if pattern == "weave" else ("Z",)):
            wave = N("ShaderNodeTexWave")
            wave.wave_type, wave.bands_direction = "BANDS", axis
            wave.location = (-700, -330 - 220 * k)
            put(wave, "Scale", scale * (1.0 if pattern == "weave" else 0.6))
            put(wave, "Distortion", 0.6 if pattern == "weave" else 3.0)
            put(wave, "Detail Scale", 1.5)
            link(stretch.outputs["Vector"], wave.inputs["Vector"])
            waves.append(wave.outputs["Fac"])
        for k, other in enumerate(waves):
            mix = N("ShaderNodeMath")
            mix.operation = "ADD"
            mix.location = (-460 + 120 * k, -240)
            link(height, mix.inputs[0])
            link(other, mix.inputs[1])
            height = mix.outputs["Value"]
    vary = N("ShaderNodeMapRange")
    vary.location = (-420, 40)
    put(vary, "From Min", 0.3)
    put(vary, "From Max", 0.7)
    put(vary, "To Min", rough - spread)
    put(vary, "To Max", min(1.0, rough + spread))
    link(noise.outputs["Fac"], vary.inputs["Value"])
    link(vary.outputs["Result"], bsdf.inputs["Roughness"])
    bump = N("ShaderNodeBump")
    bump.location = (-180, -200)
    put(bump, "Strength", strength)
    put(bump, "Distance", distance)
    link(height, bump.inputs["Height"])
    link(bump.outputs["Normal"], bsdf.inputs["Normal"])
    put(bsdf, "Specular IOR Level", 0.34)
    if sheen:
        put(bsdf, "Sheen Weight", sheen)
        put(bsdf, "Sheen Roughness", 0.45)
        if kind in ("fabric", "hair"):
            put(bsdf, "Sheen Tint", (0.10, 0.11, 0.14, 1.0))
        else:
            link(tex.outputs["Color"], bsdf.inputs["Sheen Tint"])
    link(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mat.diffuse_color = (1.0, 1.0, 1.0, 1.0)
    return mat


def flat_material(name, rgb, rough=0.9, specular=0.2):
    """A plain colour (sRGB 0..1)."""
    mat = new_material(name)
    nt = mat.node_tree
    out, bsdf = nt.nodes.new("ShaderNodeOutputMaterial"), nt.nodes.new("ShaderNodeBsdfPrincipled")
    linear = (*(srgb_to_linear(c) for c in rgb), 1.0)
    bsdf.inputs["Base Color"].default_value = linear
    put(bsdf, "Roughness", rough)
    put(bsdf, "Specular IOR Level", specular)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mat.diffuse_color = linear
    return mat


def bind(ob, arm, preserve_volume=False):
    ob.parent = arm
    ob.matrix_parent_inverse = arm.matrix_world.inverted()
    mod = ob.modifiers.new("Armature", "ARMATURE")
    mod.object = arm
    mod.use_deform_preserve_volume = preserve_volume


def body_object(name, surface, image, arm, character):
    proxy_start = len(surface.verts)
    # Two tiny hidden boxes inside the top of the head carry the shape keys CHR-005's mesh had (they never showed).
    for z0, z1 in ((29.4, 29.9), (30.2, 30.7)):
        add_plain_box(surface, (-0.4, -2.0, z0), (0.4, -1.6, z1), (0.0, 0.0, 0.0, 0.0), texel("head", "base", "front", 3, 3),
                      "hair", lambda v: {"head": 1.0})
    faces_before = len(surface.faces)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(surface.verts, [], surface.faces)
    mesh.update()
    if len(mesh.polygons) != faces_before:
        raise SystemExit("faces were lost while making the mesh")
    uv = mesh.uv_layers.new(name="UVMap")
    kinds = [k for k in LOOKS if k in set(surface.kinds)]
    for kind in kinds:
        main = "tex" if kind == "fabric" else kind
        mesh.materials.append(skin_material(f"{character}_skin-{main}", image, kind))
    for poly, tex, kind in zip(mesh.polygons, surface.texels, surface.kinds):
        poly.material_index = kinds.index(kind)
        poly.use_smooth = True
        value = uv_of(*tex)
        for li in poly.loop_indices:
            uv.uv[li].vector = value
    rest = mesh.attributes.new("hd_rest", "FLOAT_VECTOR", "POINT")
    for i, v in enumerate(surface.verts):
        rest.data[i].vector = v
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    groups = {n: ob.vertex_groups.new(name=n) for n in BONES}
    batches = {}
    for i, w in enumerate(surface.weights):
        for bone, value in w.items():
            batches.setdefault((bone, round(value, 4)), []).append(i)
    for (bone, value), ids in batches.items():
        groups[bone].add(ids, value, "REPLACE")
    ob.shape_key_add(name="Basis", from_mix=False)
    half = (len(surface.verts) - proxy_start) // 2
    for key_name, start in (("blink", proxy_start), ("mouth_open", proxy_start + half)):
        key = ob.shape_key_add(name=key_name, from_mix=False)
        key.value, key.slider_min, key.slider_max = 0.0, 0.0, 1.0
        ids = list(range(start, start + half))
        zs = [mesh.vertices[i].co.z for i in ids]
        mid = (min(zs) + max(zs)) / 2.0
        for i in ids:
            co = mesh.vertices[i].co
            if key_name == "blink":
                key.data[i].co = Vector((co.x, co.y, mid + (co.z - mid) * 0.08))
            elif co.z < mid:
                key.data[i].co = Vector((co.x, co.y, co.z - 0.01))
    ob["bfs_mouth_strip_verts"] = list(range(proxy_start + half, len(surface.verts)))
    bind(ob, arm, preserve_volume=True)
    normals = ob.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    normals.keep_sharp = True
    normals.weight = 60
    return ob


def read_skin():
    import numpy as np

    image = next((i for i in bpy.data.images if tuple(i.size) == (64, 64)), None)
    if image is None:
        raise SystemExit("the source file holds no 64x64 skin image")
    data = np.empty(64 * 64 * 4, dtype=np.float32)
    image.pixels.foreach_get(data)
    rows = (np.clip(data.reshape(64, 64, 4)[::-1], 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)
    return image, rows.tolist()


def repo_file(path) -> Path:
    path = Path(path)
    return path if path.is_absolute() else REPO / path


def grip_facts(arm) -> dict:
    """Where each hand holds things, in the hand bone's own space: the grip point, the direction of the held handle
    (toward the blade) and the handle radius the fist is closed to."""
    out = {}
    for side in ("L", "R"):
        bone = arm.data.bones[f"hand.{side}"]
        to_bone = (arm.matrix_world @ bone.matrix_local).inverted()
        point = to_bone @ Vector(to_world(f"arm.{side}", 0.0, 0.0, GRIP_T))
        axis = (to_bone.to_3x3() @ Vector(hold_dir(side))).normalized()
        out[f"bfs_grip_point_{side}"] = [float(v) for v in point]
        out[f"bfs_grip_axis_{side}"] = [float(v) for v in axis]
    out["bfs_grip_radius_m"] = float(GRIP_RADIUS * UNIT)
    return out


def build(opts):
    import charlib as cl
    from bfs import naming

    out = repo_file(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    saveguard.check_write_path(out)
    report_path = repo_file(opts["report"]) if opts.get("report") else None
    if report_path:
        saveguard.check_write_path(report_path)
    source = repo_file(opts.get("source") or DEFAULT_SOURCE)
    named = naming.classify(out.name, "character-file")
    character = naming.character_id(int(named["fields"]["number"])) if named and named["ok"] else "CHR-009"

    bpy.ops.wm.open_mainfile(filepath=str(source))
    scene = bpy.context.scene
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm is None or any(n not in arm.data.bones for n in BONES):
        raise SystemExit("the source must be a character with the standard bones")
    if any(o.name.startswith("BFS_") for o in bpy.data.objects):
        raise SystemExit("the source already has face parts: give the plain character (face parts go on afterwards)")
    bones_before = {b.name: (tuple(b.head_local), tuple(b.tail_local)) for b in arm.data.bones}
    cl.reset_pose(arm)
    image, skin = read_skin()
    skin_facts = {key: ob[key] for ob in bpy.data.objects if ob.type == "MESH"
                  for key in ("bfs_skin_source", "bfs_skin_sha256") if key in ob}
    for ob in [o for o in bpy.data.objects if o.type == "MESH"]:
        mesh = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    for mat in list(bpy.data.materials):
        bpy.data.materials.remove(mat)
    image.use_fake_user = False
    image.filepath = f"//packed/{image.name}.png"

    arm.data.pose_position = "REST"
    surface, counts = build_surface(skin, bool(opts.get("flat_hat")))
    body = body_object(f"{character}_mesh", surface, image, arm, character)
    for key, value in skin_facts.items():
        body[key] = value
    body["bfs_skin_layout"] = "Minecraft 64x64, slim (3 px) arms; outer layer as raised voxel geometry"

    arm["bfs_character"] = character
    arm["bfs_slug"] = "minecraft-hd"
    arm["bfs_height_m"] = round(max(v[2] for v in surface.verts), 4)
    arm["bfs_hd_source"] = source.name
    arm["bfs_licence"] = "self-made, procedural, no third-party assets"
    grip = grip_facts(arm)
    for key, value in grip.items():
        arm[key] = value
    arm.data.pose_position = "POSE"
    cl.reset_pose(arm)
    scene.frame_set(1)
    bpy.context.view_layer.update()

    if {b.name: (tuple(b.head_local), tuple(b.tail_local)) for b in arm.data.bones} != bones_before:
        raise SystemExit("the rest pose changed while building")
    meshes = sorted((o for o in bpy.data.objects if o.type == "MESH"), key=lambda o: o.name)
    tris = {}
    for ob in meshes:
        ob.data.calc_loop_triangles()
        tris[ob.name] = len(ob.data.loop_triangles)
    zs = [v.co.z for ob in meshes for v in ob.data.vertices]
    total = sum(tris.values())
    if total > TRIANGLE_BUDGET:
        raise SystemExit(f"{total} triangles is over the {TRIANGLE_BUDGET} budget")
    report = {"schema": "bfs.hd-minecraft.v1", "source": source.name, "character": character, "triangles": total,
              "triangles_by_object": tris, "min_z_m": round(min(zs), 5), "max_z_m": round(max(zs), 5),
              "vertices_body": len(body.data.vertices), **counts, "bones": len(arm.data.bones),
              "materials": sorted(m.name for m in bpy.data.materials if m.users), "skin_image": image.name,
              "grip": grip}
    report["saved"] = str(saveguard.safe_save_as(out))
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_HD_MINECRAFT_OK", json.dumps({k: report[k] for k in ("saved", "triangles", "max_z_m", "outer_voxels")}))


# ---- check pictures -----------------------------------------------------------------------------------

VIEWS = {"front": (0.0, 4.0), "threeq": (-35.0, 10.0), "left": (35.0, 10.0), "side": (-90.0, 4.0),
         "back": (180.0, 10.0), "backq": (-145.0, 14.0), "face": (-20.0, 2.0), "faceside": (-52.0, 2.0),
         "facefront": (0.0, 0.0), "hand": (-62.0, 12.0), "handin": (30.0, 8.0), "elbow": (-75.0, 8.0),
         "elbowflat": (0.0, 0.0), "knee": (-90.0, 0.0), "top": (-25.0, 55.0)}
CLOSE_ON = {"hand": ("hand.R", 0.5, 0.24), "handin": ("hand.R", 0.5, 0.24), "elbow": ("forearm.R", 0.0, 0.42),
            "elbowflat": ("forearm.R", 0.0, 0.34), "knee": ("shin.R", 0.0, 0.34)}
# close-ups of the right hand from the hand's own directions: (out from the body, along the held blade, past the
# fingertips). The camera stays on the fingers' side of the wrist, so the forearm is never in front.
GRIP_VIEWS = {"gripin": (-1.0, 0.3, 0.5), "griptip": (-0.45, 0.2, 1.0), "gripfront": (-0.4, 1.0, 0.55),
              "gripback": (1.0, 0.35, 0.2)}
LIGHTS = {
    # (direction toward the light from the subject, colour, strength, angle)
    "studio": {"world": (0.22, 0.24, 0.28), "floor": (0.20, 0.21, 0.23),
               "suns": [((-0.55, -0.75, 0.65), (1.0, 0.96, 0.9), 3.1, 12.0), ((0.8, -0.55, 0.15), (0.75, 0.83, 1.0), 0.8, 30.0),
                        ((0.45, 0.85, 0.55), (0.85, 0.9, 1.0), 3.2, 4.0)]},
    "night": {"world": (0.004, 0.008, 0.022), "floor": (0.012, 0.016, 0.03),
              "suns": [((-0.6, -0.7, 0.4), (0.22, 0.38, 1.0), 0.55, 25.0), ((0.78, 0.55, 0.32), (0.45, 0.7, 1.0), 4.5, 3.0),
                       ((-0.85, 0.5, 0.45), (0.5, 0.3, 1.0), 1.3, 6.0)]},
}


def look_at(ob, target):
    ob.rotation_euler = (Vector(target) - ob.location).to_track_quat("-Z", "Y").to_euler()


def setup_engine(scene, engine, samples):
    items = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    if engine == "cycles":
        scene.render.engine = "CYCLES"
        scene.cycles.samples = samples or 64
        scene.cycles.use_denoising = True
        scene.cycles.filter_width = 1.2
        prefs = bpy.context.preferences.addons["cycles"].preferences
        for kind in ("OPTIX", "CUDA"):
            try:
                prefs.compute_device_type = kind
            except TypeError:
                continue
            prefs.get_devices()
            found = False
            for device in prefs.devices:
                device.use = device.type == kind
                found = found or device.use
            if found:
                scene.cycles.device = "GPU"
                return f"CYCLES {kind}"
        return "CYCLES CPU"
    name = next(i for i in items if "EEVEE" in i)
    scene.render.engine = name
    scene.eevee.taa_render_samples = samples or 32
    for attr, value in (("use_raytracing", True), ("use_shadows", True)):
        if hasattr(scene.eevee, attr):
            setattr(scene.eevee, attr, value)
    scene.render.filter_size = 1.2
    return name


def render(opts):
    import charlib as cl

    blend = repo_file(opts["blend"])
    out_dir = repo_file(opts["out_dir"]).resolve()
    if (REPO / "renders").resolve() not in out_dir.parents:
        raise SystemExit("--out-dir must be under renders\\")
    views = [v.strip() for v in (opts.get("views") or "front,threeq,side,face").split(",") if v.strip()]
    if any(v not in VIEWS and v not in GRIP_VIEWS for v in views):
        raise SystemExit("--views takes " + ", ".join(list(VIEWS) + list(GRIP_VIEWS)))
    prefix = opts.get("prefix") or blend.stem
    targets = {v: out_dir / f"{prefix}_{v}.jpg" for v in views}
    taken = [str(p) for p in targets.values() if p.exists()]
    if taken:
        raise SystemExit(f"already there (use a new prefix): {', '.join(taken)}")
    preset = LIGHTS[opts.get("light") or "studio"]

    bpy.ops.wm.open_mainfile(filepath=str(blend))
    scene = bpy.context.scene
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    frame = int(opts.get("frame") or 1)
    scene.frame_set(frame)
    if opts.get("bend"):
        cl.reset_pose(arm)
        for item in opts["bend"].split(","):
            bone, axis, degrees = item.split(":")
            pb = arm.pose.bones[bone]
            m3 = cl.rest3(pb)
            vector = {"x": cl.AXIS_X, "y": cl.AXIS_Y, "z": cl.AXIS_Z}[axis]
            turn = Matrix.Rotation(math.radians(float(degrees)), 3, vector)
            now = pb.rotation_quaternion.to_matrix() if pb.rotation_mode == "QUATERNION" else Matrix.Identity(3)
            before = m3 @ now @ m3.inverted()
            pb.rotation_mode = "QUATERNION"
            pb.rotation_quaternion = (m3.inverted() @ turn @ before @ m3).to_quaternion()
    bpy.context.view_layer.update()

    dg = bpy.context.evaluated_depsgraph_get()
    cloud = []
    for ob in [o for o in scene.objects if o.type == "MESH" and not o.hide_render]:
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        cloud += [ev.matrix_world @ v.co for v in me.vertices]
        ev.to_mesh_clear()
    posed = arm.evaluated_get(dg)

    def bone_world(name, k=0.5):
        pb = posed.pose.bones[name]
        return arm.matrix_world @ pb.head.lerp(pb.tail, k)

    for ob in [o for o in scene.objects if o.type in ("CAMERA", "LIGHT")]:
        bpy.data.objects.remove(ob, do_unlink=True)
    width, height = (int(v) for v in (opts.get("size") or "720x900").lower().split("x"))
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = width, height, 100
    if hasattr(scene.render.image_settings, "media_type"):
        scene.render.image_settings.media_type = "IMAGE"
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.quality = 91
    scene.render.use_motion_blur = False
    scene.view_settings.view_transform = "Standard" if opts.get("transform") == "standard" else "AgX"
    engine = setup_engine(scene, opts.get("engine") or "cycles", int(opts.get("samples") or 0))

    world = bpy.data.worlds.new("hd_world")
    if world.node_tree is None:
        world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (*preset["world"], 1.0)
    scene.world = world
    floor_mesh = bpy.data.meshes.new("hd_floor")
    floor_mesh.from_pydata([(-14, -14, -0.001), (14, -14, -0.001), (14, 14, -0.001), (-14, 14, -0.001)], [],
                           [(0, 1, 2, 3)])
    floor = bpy.data.objects.new("hd_floor", floor_mesh)
    scene.collection.objects.link(floor)
    floor_mesh.materials.append(flat_material("hd_floor_mat", (0.5, 0.5, 0.5), rough=0.8))
    next(n for n in floor_mesh.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs[
        "Base Color"].default_value = (*preset["floor"], 1.0)
    suns = []
    for k, (direction, colour, strength, angle) in enumerate(preset["suns"]):
        data = bpy.data.lights.new(f"hd_sun{k}", "SUN")
        data.energy, data.color, data.angle = strength, colour, math.radians(angle)
        sun = bpy.data.objects.new(f"hd_sun{k}", data)
        scene.collection.objects.link(sun)
        suns.append((sun, Vector(direction).normalized()))
    cam_data = bpy.data.cameras.new("hd_cam")
    cam = bpy.data.objects.new("hd_cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam

    head_pose = posed.pose.bones["head"]
    head_turn = (head_pose.matrix @ head_pose.bone.matrix_local.inverted()).to_3x3()
    out_dir.mkdir(parents=True, exist_ok=True)
    for view in views:
        azimuth, elevation = VIEWS.get(view, (0.0, 0.0))
        close = view.startswith("face")
        a, e = math.radians(azimuth), math.radians(elevation)
        direction = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
        up_hint = Vector((0.0, 0.0, 1.0))
        cam_data.lens = 85.0 if close or view in CLOSE_ON else 70.0
        cam_data.sensor_fit, cam_data.sensor_height = "VERTICAL", 36.0
        tan_v = 18.0 / cam_data.lens
        tan_h = tan_v * width / height
        if close:
            forward = head_turn @ Vector((0.0, -1.0, 0.0))
            yaw = math.atan2(forward.x, -forward.y)
            a += yaw
            direction = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
            target = bone_world("head", 0.0) + head_turn @ Vector((0.0, -0.1, 0.075))
            distance = 0.39 / min(tan_v, tan_h * 1.05)
        elif view in GRIP_VIEWS:
            hand = posed.pose.bones["hand.R"]
            carry = hand.matrix @ hand.bone.matrix_local.inverted()
            turn3 = carry.to_3x3()
            down = Vector(FRAME["arm.R"][1])
            outward = -Vector(left_axis(down))
            blade = Vector(hold_dir("R"))
            o, along, tip = GRIP_VIEWS[view]
            direction = (turn3 @ (outward * o + blade * along + down * tip)).normalized()
            up_hint = (turn3 @ blade).normalized()
            target = arm.matrix_world @ (carry @ Vector(to_world("arm.R", 0.0, 0.0, GRIP_T)))
            cam_data.lens = 85.0
            tan_v = 18.0 / cam_data.lens
            tan_h = tan_v * width / height
            distance = 0.22 / min(tan_v, tan_h)
            a = math.atan2(direction.x, -direction.y)
        elif view in CLOSE_ON:
            bone, along, half = CLOSE_ON[view]
            target = bone_world(bone, along)
            distance = half / min(tan_v, tan_h)
        else:
            lo = Vector([min(p[i] for p in cloud) for i in range(3)])
            hi = Vector([max(p[i] for p in cloud) for i in range(3)])
            target = (lo + hi) / 2.0
            right = Vector((0.0, 0.0, 1.0)).cross(direction).normalized()
            up = direction.cross(right).normalized()
            distance = max(max((p - target).dot(direction) + abs((p - target).dot(right)) / tan_h,
                               (p - target).dot(direction) + abs((p - target).dot(up)) / tan_v) for p in cloud) * 1.07
        cam.location = target + direction * distance
        side = (-direction).cross(up_hint)
        if side.length < 1e-3:
            side = Vector((1.0, 0.0, 0.0))
        side.normalize()
        up = side.cross(-direction).normalized()
        cam.rotation_euler = Matrix((side, up, direction)).transposed().to_euler()
        turn = Matrix.Rotation(a if view not in ("back", "backq", "side") else a * 0.5, 3, "Z")
        for sun, light_dir in suns:
            d = turn @ light_dir
            sun.location = target + d * 4.0
            look_at(sun, target)
        scene.render.filepath = str(targets[view])
        bpy.ops.render.render(write_still=True)
        print("BFS_HD_PICTURE", targets[view])
    print("BFS_HD_RENDER_OK", json.dumps({"engine": engine, "views": views, "frame": frame}))


# ---- side by side ---------------------------------------------------------------------------------------

def sheet(opts):
    from PIL import Image, ImageDraw, ImageFont

    out = repo_file(opts["out"]).resolve()
    if (REPO / "renders").resolve() not in out.parents or out.exists():
        raise SystemExit("--out is a new picture under renders\\")
    images = [Image.open(repo_file(p)).convert("RGB") for p in opts["images"]]
    labels = opts.get("labels") or []
    cols = int(opts.get("cols") or len(images))
    tall = int(opts.get("height") or images[0].height)
    images = [im.resize((round(im.width * tall / im.height), tall), Image.LANCZOS) for im in images]
    cell = max(im.width for im in images)
    rows = (len(images) + cols - 1) // cols
    page = Image.new("RGB", (cols * cell + (cols - 1) * 6, rows * tall + (rows - 1) * 6), (12, 12, 14))
    draw = ImageDraw.Draw(page)
    try:
        font = ImageFont.truetype("arial.ttf", max(16, tall // 32))
    except OSError:
        font = ImageFont.load_default()
    for i, im in enumerate(images):
        x, y = (i % cols) * (cell + 6), (i // cols) * (tall + 6)
        page.paste(im, (x + (cell - im.width) // 2, y))
        if i < len(labels):
            box = draw.textbbox((x + 14, y + 12), labels[i], font=font)
            draw.rectangle((box[0] - 8, box[1] - 6, box[2] + 8, box[3] + 6), fill=(0, 0, 0))
            draw.text((x + 14, y + 12), labels[i], fill=(255, 255, 255), font=font)
    out.parent.mkdir(parents=True, exist_ok=True)
    page.save(out, quality=90)
    print("BFS_HD_SHEET_OK", out)


# ---- command line -----------------------------------------------------------------------------------------

OPTIONS = {"build": ("out", "source", "report"),
           "render": ("blend", "out_dir", "views", "light", "engine", "frame", "prefix", "size", "transform", "bend",
                      "samples"),
           "sheet": ("out", "images", "labels", "cols", "height")}
REQUIRED = {"build": ("out",), "render": ("blend", "out_dir"), "sheet": ("out", "images")}


def parse(argv):
    if not argv or argv[0] not in OPTIONS:
        raise SystemExit("give a mode: build, render or sheet")
    mode, rest, opts = argv[0], argv[1:], {}
    i = 0
    while i < len(rest):
        flag = rest[i]
        key = flag[2:].replace("-", "_") if flag.startswith("--") else None
        if mode == "build" and key == "flat_hat":
            opts[key] = True
            i += 1
            continue
        if key not in OPTIONS[mode] or i + 1 >= len(rest):
            raise SystemExit(f"bad argument {flag}")
        if key in ("images", "labels"):
            values = []
            i += 1
            while i < len(rest) and not rest[i].startswith("--"):
                values.append(rest[i])
                i += 1
            opts[key] = values
        else:
            opts[key] = rest[i + 1]
            i += 2
    missing = [k for k in REQUIRED[mode] if not opts.get(k)]
    if missing:
        raise SystemExit("missing --" + ", --".join(m.replace("_", "-") for m in missing))
    return mode, opts


def main(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if bpy is not None and "--" in sys.argv else sys.argv[1:]
    mode, opts = parse(argv)
    if mode != "sheet" and bpy is None:
        raise SystemExit("build and render run inside Blender: python -m bfs blender run <this file> -- ...")
    {"build": build, "render": render, "sheet": sheet}[mode](opts)


if __name__ == "__main__":
    main()
