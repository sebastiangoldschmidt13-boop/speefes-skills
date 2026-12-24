"""Cartoon and anime feeling marks (sweat drop, anger mark, blush ...): shapes, places and timing. Pure Python.

Places are in head units on the character's front: x to the character's left, z up, both measured from the middle of
the head (1 = the head's width for x, its height for z). Shapes are flat polygons in the same units.
"""

import math

MARKS = ("sweat", "anger", "blush", "tear", "sparkle", "question", "exclaim", "zzz", "heart", "gloom")
FOR_MOOD = {"angry": "anger", "nervous": "sweat", "scared": "sweat", "shy": "blush", "sad": "tear",
            "confused": "question", "surprised": "exclaim", "tired": "zzz", "excited": "sparkle", "bored": "gloom"}
COLOURS = {"water": (0.45, 0.75, 1.0), "red": (0.9, 0.04, 0.03), "pink": (1.0, 0.28, 0.36), "yellow": (1.0, 0.82, 0.12),
           "white": (1.0, 1.0, 1.0), "blue": (0.06, 0.08, 0.3), "orange": (1.0, 0.45, 0.02)}


class EmoteError(ValueError):
    pass


def _drop(cx, cz, r):
    """A drop with its point up."""
    ring = [(cx + r * math.sin(a), cz - r * math.cos(a)) for a in [i * math.pi / 9 for i in range(-6, 7)]]
    return ring + [(cx, cz + 2.3 * r)]


def _ellipse(cx, cz, rx, rz, n=24):
    return [(cx + rx * math.cos(2 * math.pi * i / n), cz + rz * math.sin(2 * math.pi * i / n)) for i in range(n)]


def _stroke(points, width):
    """A thick line through the points, as one quad per segment."""
    quads = []
    for (x0, z0), (x1, z1) in zip(points, points[1:]):
        dx, dz = x1 - x0, z1 - z0
        far = math.hypot(dx, dz) or 1e-9
        nx, nz = -dz / far * width / 2, dx / far * width / 2
        ex, ez = dx / far * width * 0.3, dz / far * width * 0.3
        quads.append([(x0 - ex + nx, z0 - ez + nz), (x1 + ex + nx, z1 + ez + nz),
                      (x1 + ex - nx, z1 + ez - nz), (x0 - ex - nx, z0 - ez - nz)])
    return quads


def _star(cx, cz, r, waist=0.22):
    out = []
    for i in range(8):
        a = math.pi / 4 * i
        far = r if i % 2 == 0 else r * waist
        out.append((cx + far * math.sin(a), cz + far * math.cos(a)))
    return out


def shapes(mark) -> list:
    """[{"at": (x, z), "polys": [[(x, z), ...]], "colour": name, "alpha": a, "motion": kind, "delay_s": d}]."""
    if mark not in MARKS:
        raise EmoteError(f"no mark {mark!r}; have {', '.join(MARKS)}")
    piece = lambda at, polys, colour, motion="bob", alpha=1.0, delay=0.0: {
        "at": at, "polys": polys, "colour": colour, "motion": motion, "alpha": alpha, "delay_s": delay}
    if mark == "sweat":
        return [piece((0.62, 0.22), [_drop(0, 0, 0.09)], "water", "slide"),
                piece((0.585, 0.25), [_ellipse(0, 0, 0.018, 0.035)], "white", "slide")]
    if mark == "anger":
        arm = [(0.05, 0.16), (0.05, 0.05), (0.16, 0.05)]
        polys = []
        for sx, sz in ((1, 1), (-1, 1), (1, -1), (-1, -1)):
            polys += _stroke([(x * sx, z * sz) for x, z in arm], 0.045)
        return [piece((0.4, 0.46), polys, "red", "throb")]
    if mark == "blush":
        return [piece((s * 0.3, -0.17), [_ellipse(0, 0, 0.13, 0.055)], "pink", "none", 0.55) for s in (1, -1)]
    if mark == "tear":
        return [piece((s * 0.25, -0.1), [_drop(0, 0, 0.045)], "water", "fall", 0.9, d) for s, d in ((1, 0.0), (-1, 0.45))]
    if mark == "sparkle":
        return [piece((x, z), [_star(0, 0, r)], "yellow", "twinkle", 1.0, d)
                for x, z, r, d in ((0.68, 0.34, 0.15, 0.0), (-0.66, 0.12, 0.11, 0.2), (0.6, -0.06, 0.07, 0.4))]
    if mark == "question":
        curve = [(-0.09, 0.1), (-0.05, 0.17), (0.04, 0.18), (0.1, 0.12), (0.08, 0.04), (0.0, -0.02), (0.0, -0.08)]
        return [piece((0.5, 0.74), _stroke(curve, 0.055) + [_ellipse(0, -0.17, 0.034, 0.034)], "yellow", "bob")]
    if mark == "exclaim":
        return [piece((0.0, 0.84), [[(-0.05, 0.2), (0.05, 0.2), (0.022, -0.05), (-0.022, -0.05)],
                                    _ellipse(0, -0.14, 0.04, 0.04)], "orange", "throb")]
    if mark == "zzz":
        z = lambda s: _stroke([(-s, s), (s, s), (-s, -s), (s, -s)], s * 0.4)
        return [piece((x, h), z(s), "white", "rise", 1.0, d)
                for x, h, s, d in ((0.45, 0.45, 0.06, 0.0), (0.62, 0.62, 0.085, 0.5), (0.82, 0.82, 0.11, 1.0))]
    if mark == "heart":
        t = [2 * math.pi * i / 36 for i in range(36)]
        poly = [(0.16 * math.sin(a) ** 3, 0.011 * (13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a)
                                                  - math.cos(4 * a))) for a in t]
        return [piece((0.56, 0.52), [poly], "pink", "throb")]
    lines = []
    for i, x in enumerate((-0.27, -0.16, -0.05, 0.06, 0.17, 0.28)):
        lines += _stroke([(x, 0.12), (x, -0.06 - 0.05 * (i % 3))], 0.022)
    return [piece((0.0, 0.3), lines, "blue", "none", 0.85)]


def timing(mark, from_s, for_s, fps=24) -> dict:
    """Frames of the pop in and out."""
    if for_s <= 0:
        raise EmoteError("a mark lasts longer than 0 s")
    first = 1 + int(round(from_s * fps))
    last = first + max(4, int(round(for_s * fps)))
    return {"first": first, "peak": first + 3, "settle": first + 6, "fade": max(first + 6, last - 3), "last": last}


def motion(kind, t_s, delay_s=0.0):
    """(dx, dz, scale) at t seconds after the mark appears, in head units."""
    t = max(0.0, t_s - delay_s)
    if t_s < delay_s:
        return 0.0, 0.0, 0.0
    if kind == "bob":
        return 0.0, 0.03 * math.sin(2 * math.pi * 1.4 * t), 1.0
    if kind == "slide":
        return 0.0, -0.22 * min(1.0, t / 1.4), 1.0
    if kind == "fall":
        phase = (t % 0.9) / 0.9
        return 0.0, -0.42 * phase * phase, 1.0 - 0.5 * max(0.0, phase - 0.7) / 0.3
    if kind == "throb":
        return 0.0, 0.0, 1.0 + 0.18 * max(0.0, math.sin(2 * math.pi * 2.2 * t))
    if kind == "twinkle":
        return 0.0, 0.0, 0.55 + 0.45 * abs(math.sin(math.pi * 1.8 * t))
    if kind == "rise":
        phase = (t % 1.6) / 1.6
        return 0.1 * phase, 0.2 * phase, 0.5 + 0.5 * math.sin(math.pi * phase)
    return 0.0, 0.0, 1.0


def from_plan(plan) -> list:
    """[(mark, from_s, for_s)] for a mood plan: each ranged mood that has a mark shows it as the feeling starts."""
    out = []
    for r in plan.get("ranges", []):
        mark = FOR_MOOD.get(r.get("mood"))
        if mark:
            length = r["to_s"] - r["from_s"]
            out.append((mark, r["from_s"], min(length, 2.5)))
    return out


def parse_add(text) -> tuple:
    """'sweat:0.5:2' -> ('sweat', 0.5, 2.0)."""
    parts = str(text).split(":")
    if len(parts) != 3 or parts[0] not in MARKS:
        raise EmoteError(f"a mark is written name:from_s:for_s with a name of {', '.join(MARKS)}, not {text!r}")
    try:
        start, length = float(parts[1]), float(parts[2])
    except ValueError:
        raise EmoteError(f"{text!r}: the times are numbers of seconds") from None
    if start < 0 or not 0 < length <= 600:
        raise EmoteError(f"{text!r}: from_s is 0 or more, for_s above 0")
    return parts[0], start, length
