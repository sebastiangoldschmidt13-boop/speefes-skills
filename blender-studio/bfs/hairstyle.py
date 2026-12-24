"""Hair length, amount, type, parting and place: the settings a look may give, measured and checked on the real hairs.

    python -m bfs.hairstyle options                                  every style, type, amount, width and parting
    python -m bfs.hairstyle check <look> [...] [--out projects\\<...>.json]

A look's "hair" block (data\\cast\\<name>.json):
    style      shag swept spiky bob ponytail curls short          fluff 0 sleek to 1 very fluffy
    type       1a to 4c: straight, wavy, curly, coily             density thin | medium | thick
    thickness  fine | medium | coarse                              parting none | left | middle | right
    hairline   low | medium | high | receding                      line_shape straight | round | peak | temples
    product    none | gel | wax | spray | wet
    length     {"fringe": 0.4..1.6, "top": .., "sides": .., "back": .., "tail": ..}  times the style's own length
    sweep      -1..1, the fringe pushed toward the character's right (-) or left (+)
    volume     -0.5..1, extra lift

"check" grows the hairs and measures them: length per region in cm, how many hairs, how much of the scalp is covered,
whether the eyes stay clear, whether hair runs into the body, whether asked lengths and the parting really happened.
Real heads carry far more hairs than a render needs, so amounts compare with the style's own, not with a real head.
Not measured: how it looks (look at the lineup), hair against hair, hats.
"""

import argparse
import json
import math
import sys

from . import cast, groom, saveguard

UNITS = 100.0                          # metres to centimetres, on a head 50.6 cm wide
COVER_NEAR = 0.032                     # a scalp spot counts as covered when a hair passes this close (m)
EYES_CLEAR = 0.12                      # at most this share of the eye area may have hair in front of it
INSIDE_BODY = 0.01                     # at most this share of hair points inside the shoulders or neck


class HairError(ValueError):
    pass


def region_of(hair, guides) -> str:
    return "scalp" if hair["lock"] < 0 else guides[hair["lock"]].get("region", "top")


def lengths(made, guides) -> dict:
    """{region: {"hairs", "mean_cm", "long_cm"}}: long_cm is the 95th of a hundred."""
    by = {}
    for h in made:
        by.setdefault(region_of(h, guides), []).append(groom.arc_length(h["points"]) * UNITS)
    out = {}
    for region, values in sorted(by.items()):
        values.sort()
        out[region] = {"hairs": len(values), "mean_cm": round(sum(values) / len(values), 1),
                       "long_cm": round(values[int(0.95 * (len(values) - 1))], 1)}
    return out


def scalp_spots(step=0.045) -> list:
    """Spots on the crown, the back and the upper sides that hair has to cover."""
    h, spots = groom.HALF, []
    n = int(2 * h / step)
    xs = [-h + (i + 0.5) * 2 * h / n for i in range(n)]
    spots += [("top", (x, y, groom.TOP)) for x in xs for y in xs]
    zs = [groom.TOP - (i + 0.5) * 0.045 for i in range(4)]               # the upper 18 cm
    spots += [("back", (x, h, z)) for x in xs for z in zs]
    spots += [("sides", (s * h, y, z)) for s in (-1, 1) for y in xs if y > 0.0 for z in zs]
    return spots


def coverage(made, near=COVER_NEAR) -> dict:
    """Share of scalp spots with a hair close by, per side of the head."""
    cell = near
    grid = {}
    for h in made:
        pts = h["points"]
        for a, b in zip(pts, pts[1:]):
            for k in (0.0, 0.5, 1.0):
                p = [a[q] + (b[q] - a[q]) * k for q in range(3)]
                grid.setdefault(tuple(int(math.floor(v / cell)) for v in p), []).append(p)
    got = {}
    for part, spot in scalp_spots():
        key = [int(math.floor(v / cell)) for v in spot]
        hit = False
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    for p in grid.get((key[0] + dx, key[1] + dy, key[2] + dz), ()):
                        if (p[0] - spot[0]) ** 2 + (p[1] - spot[1]) ** 2 + (p[2] - spot[2]) ** 2 <= near * near:
                            hit = True
                            break
                    if hit:
                        break
                if hit:
                    break
            if hit:
                break
        total = got.setdefault(part, [0, 0])
        total[0] += hit
        total[1] += 1
    return {part: round(a / b, 3) for part, (a, b) in got.items()}


def eye_cover(made, eyes) -> float:
    """Share of small squares over the eyes (boxes [x0, z0, x1, z1] in metres) with hair in front of them."""
    step = 0.012
    spots, hit = set(), set()
    for n, (x0, z0, x1, z1) in enumerate(eyes):
        for i in range(int((x1 - x0) / step)):
            for j in range(int((z1 - z0) / step)):
                spots.add((n, i, j))
    for h in made:
        for p in h["points"]:
            if p[1] >= -groom.HALF:
                continue
            for n, (x0, z0, x1, z1) in enumerate(eyes):
                if x0 <= p[0] < x1 and z0 <= p[2] < z1:
                    hit.add((n, int((p[0] - x0) / step), int((p[2] - z0) / step)))
    return round(len(hit & spots) / len(spots), 3) if spots else 0.0


def inside_body(made) -> float:
    """Share of hair points inside the neck and shoulders (the block under the head)."""
    total = inside = 0
    for h in made:
        for p in h["points"]:
            total += 1
            inside += abs(p[0]) < 0.25 and abs(p[1]) < 0.12 and p[2] < groom.LOW - 0.012
    return round(inside / total, 4) if total else 0.0


def parted(guides, settings) -> float:
    """Of the locks that show at the front (the fringe; the top where there is none), the share whose tip moved away
    from the parting."""
    part = groom.PARTINGS[settings["parting"]]
    if part is None:
        return 1.0
    locks = ([g for g in guides if g.get("region") == "fringe"] or [g for g in guides if g.get("region") == "top"])
    away = sum((g["points"][-1][0] - g["points"][0][0]) * (1 if g["points"][0][0] >= part else -1) > 0 for g in locks)
    return round(away / len(locks), 3) if locks else 1.0


def volume(made) -> dict:
    """How far the hair stands off the head, in cm (the 99th point of a hundred, so a single stray does not count)."""
    ups = sorted(p[2] - groom.TOP for h in made for p in h["points"])
    sides = sorted(abs(p[0]) - groom.HALF for h in made for p in h["points"])
    backs = sorted(p[1] - groom.HALF for h in made for p in h["points"])
    at = lambda values: round(max(0.0, values[int(0.99 * (len(values) - 1))]) * UNITS, 1)
    return {"above_cm": at(ups), "beside_cm": at(sides), "behind_cm": at(backs)}


def hairline(look) -> dict:
    """Where the hair begins, read from the painted skin: rows of the 32-row face covered in each column, as cm below
    the top of the head, and the clear forehead above the eyes."""
    import numpy as np

    from . import facegeo, skindetail, surfaces
    fine, _ = facegeo.paint_eyes(skindetail.detail(cast.paint(look, eyes=False), 4), look)
    done = surfaces.paint_scalp(fine, look)
    changed = np.abs(done[32:64, 32:64, :3].astype(int) - fine[32:64, 32:64, :3].astype(int)).sum(axis=2) > 12
    deep = [int(np.argmin(col)) if not col.all() else 32 for col in changed.T]       # rows of hair from the top
    row = (groom.TOP - groom.LOW) / 32 * UNITS
    eye_top = facegeo.geometry(look)["eye_top"]
    middle = sorted(deep[10:22])[6]
    temples = sorted(deep[2:7] + deep[25:30])[5]
    return {"rows": deep, "middle_cm": round(middle * row, 1), "temples_cm": round(temples * row, 1),
            "clear_forehead_cm": round(max(0, eye_top - max(deep[6:26])) * row, 1)}


def eye_boxes(look) -> list:
    """The eyes of a look as boxes in metres on the head's front."""
    from . import facegeo
    head_w, head_h = 2 * groom.HALF, groom.TOP - groom.LOW
    out = []
    for side in ("L", "R"):
        left, top, right, bottom = facegeo.boxes(facegeo.geometry(look))[side]["box"]
        out.append([-groom.HALF + left * head_w, groom.TOP - bottom * head_h,
                    -groom.HALF + right * head_w, groom.TOP - top * head_h])
    return out


def measure(look, seed=3, density=1.0) -> dict:
    style = look["hair"]["style"]
    if look.get("style") == "blocky":
        from . import facegeo, pixelhair
        size = look.get("forehead", "medium")
        covered = pixelhair.mask(style, size)
        low = max(v for u, v in covered["front"]) + 1 if covered["front"] else 0
        eyes = facegeo.geometry(look)["eye_top"]
        faults = [] if low * 4 <= eyes else [f"the fringe covers the eyes: it ends at row {low * 4}, the eyes start at {eyes}"]
        return {"look": look["name"], "style": f"blocky {style}", "forehead": size, "pixels": sum(map(len, covered.values())),
                "clear_forehead_cm": pixelhair.visible_forehead(style, size), "faults": faults}
    if style == "none":
        return {"look": look["name"], "style": style, "faults": []}
    hair = look["hair"]
    settings = groom.shaping(style, hair)
    fluff = float(hair.get("fluff", 0.6))
    made, guides = groom.hairs(style, seed, density, fluff, settings)
    got = {"look": look["name"], "style": style, "settings": settings, "regions": lengths(made, guides),
           "hairs": len(made), "coverage": coverage(made), "eyes_covered": eye_cover(made, eye_boxes(look)),
           "inside_body": inside_body(made), "parted": parted(guides, settings), "volume": volume(made),
           "hairline": hairline(look)}
    faults = []
    line = got["hairline"]
    want = groom.hairline_rows(settings)
    middle_row = line["middle_cm"] / ((groom.TOP - groom.LOW) / 32 * UNITS)
    if abs(middle_row - max(0.0, want[16])) > 2.0:
        faults.append(f"hairline: asked row {want[16]:.1f} in the middle, painted {middle_row:.1f}")
    if line["clear_forehead_cm"] < 5.0:
        faults.append(f"the hairline leaves only {line['clear_forehead_cm']} cm of forehead above the eyes")
    if abs(settings["volume"]) >= 0.2:
        flat = volume(groom.hairs(style, seed, min(density, 0.3), fluff, dict(settings, volume=0.0))[0])
        now = volume(groom.hairs(style, seed, min(density, 0.3), fluff, settings)[0])
        total = lambda v: v["above_cm"] + v["beside_cm"] + v["behind_cm"]
        if (total(now) - total(flat)) * settings["volume"] <= 0:
            faults.append(f"volume {settings['volume']} does not show: {total(flat):.1f} cm without, {total(now):.1f} cm with")
    for part, share in got["coverage"].items():
        floor = 0.97 if part == "top" else 0.8
        if share < floor and style != "short":
            faults.append(f"bald patches on the {part}: {share:.0%} covered, want {floor:.0%}")
    if got["eyes_covered"] > EYES_CLEAR:
        faults.append(f"hair over the eyes: {got['eyes_covered']:.0%}, at most {EYES_CLEAR:.0%}")
    if got["inside_body"] > INSIDE_BODY:
        faults.append(f"hair inside the body: {got['inside_body']:.1%}")
    if got["parted"] < 0.7:
        faults.append(f"the {settings['parting']} parting does not show: {got['parted']:.0%} of the locks part")
    asked = {r: float(f) for r, f in settings["length"].items() if abs(float(f) - 1.0) >= 0.1}
    if asked:
        plain = lengths(*groom.hairs(style, seed, min(density, 0.3), fluff, dict(settings, length={})))
        now = lengths(*groom.hairs(style, seed, min(density, 0.3), fluff, settings))
        got["length_change"] = {}
        for region, factor in asked.items():
            if region not in plain:
                faults.append(f"the {style} style has no {region} locks to cut")
                continue
            real = round(now[region]["mean_cm"] / plain[region]["mean_cm"], 2)
            got["length_change"][region] = {"asked": factor, "measured": real}
            if (real - 1.0) * (factor - 1.0) <= 0 or abs(real - factor) > 0.25 * factor:
                faults.append(f"{region} length: asked {factor}x, measured {real}x")
    got["faults"] = faults
    return got


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.hairstyle")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("options")
    c = sub.add_parser("check")
    c.add_argument("look", nargs="+")
    c.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        if args.command == "options":
            print("styles     " + " ".join(groom.STYLES))
            for name, spec in groom.TYPES.items():
                print(f"type {name}    {spec['what']}")
            for name, spec in groom.PRODUCTS.items():
                print(f"product {name:<6} {spec['what']}")
            print("hairline   " + "  ".join(f"{k} (row {v:g})" for k, v in groom.HAIRLINES.items())
                  + "   line_shape " + " ".join(groom.LINE_SHAPES))
            print("density    " + "  ".join(f"{k} ({v}x hairs)" for k, v in groom.DENSITY.items()))
            print("thickness  " + "  ".join(f"{k} ({v}x width)" for k, v in groom.THICKNESS.items()))
            print("parting    " + " ".join(groom.PARTINGS))
            print("length     " + " ".join(groom.REGIONS) + "   each 0.4 to 1.6;  sweep -1 to 1;  volume -0.5 to 1")
            return 0
        reports = [measure(cast.look_of(name)) for name in args.look]
        if args.out:
            saveguard.prepare_write(args.out).write_text(json.dumps(reports, indent=1), encoding="utf-8")
        for r in reports:
            if r["style"] == "none":
                print(f"{r['look']}: no hair")
                continue
            if r["style"].startswith("blocky"):
                print(f"{r['look']:<9} {r['style']}, forehead {r['forehead']} ({r['clear_forehead_cm']} cm clear), {r['pixels']} hair pixels")
                for fault in r["faults"]:
                    print("          FAULT " + fault)
                continue
            s = r["settings"]
            print(f"{r['look']:<9} {r['style']:<8} {s['type']} {s['density']:<6} {s['thickness']:<6} parting {s['parting']:<6} "
                  f"{r['hairs']} hairs, eyes covered {r['eyes_covered']:.0%}, top {r['coverage'].get('top', 0):.0%}")
            print("          " + "  ".join(f"{k} {v['mean_cm']} cm" for k, v in r["regions"].items()))
            v, line = r["volume"], r["hairline"]
            print(f"          product {s['product']}, stands {v['above_cm']} cm above, {v['beside_cm']} beside, {v['behind_cm']} behind; "
                  f"hairline {line['middle_cm']} cm down ({s['hairline']}, {s['line_shape']}), forehead {line['clear_forehead_cm']} cm")
            for fault in r["faults"]:
                print("          FAULT " + fault)
        return 1 if any(r["faults"] for r in reports) else 0
    except (HairError, groom.GroomError, cast.CastError, saveguard.SaveGuardError, OSError, ValueError, KeyError) as exc:
        print(f"hairstyle: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
