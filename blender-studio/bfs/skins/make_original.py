"""Make original Minecraft-layout skins from a design file. Standard library only (zlib and struct write the PNG).

Licence of every skin written here: "Blender Studio original, own work, free for any use".
No colour or pixel is read from any other skin; every pixel comes from the design file and the rules below.

    python bfs\\skins\\make_original.py [--designs data\\skins\\original-designs.json]
                                       [--out library\\textures\\skins\\original]
                                       [--only ember-hoodie,tide-coat] [--catalogue library\\textures\\catalog.json]

It never overwrites: an existing file with identical bytes is reported as "unchanged", a different one stops the run.
With --catalogue it appends one entry per skin that is not yet listed (ids continue after the last TEX-NNNN) and
leaves every existing entry as it is.

Layout (standard 64x64 skin, slim 3 pixel arms by default). Each body part is a box of width w, height h, depth d
whose faces unfold from an origin (ox, oy):
    top (ox+d, oy, w, d)      bottom (ox+d+w, oy, w, d)
    right (ox, oy+d, d, h)    front (ox+d, oy+d, w, h)    left (ox+d+w, oy+d, d, h)    back (ox+2d+w, oy+d, w, h)
Base layer origins: head (0,0) 8x8x8, body (16,16) 8x12x4, right arm (40,16), left arm (32,48), right leg (0,16),
left leg (16,48) (arms 3x12x4 slim, 4x12x4 classic; legs 4x12x4). Overlay layer origins: hat (32,0), jacket (16,32),
right sleeve (40,32), left sleeve (48,48), right pants (0,32), left pants (0,48).
Everything outside the face rectangles stays transparent (alpha 0), as in the standard layout. Base faces are opaque.
Overlay faces are opaque where the design paints them and transparent elsewhere (alpha is 0 or 255 only).
"""

import argparse
import hashlib
import json
import re
import struct
import sys
import zlib
from pathlib import Path

SCHEMA = "bs.skin-design.v1"
LICENCE = "Blender Studio original, own work, free for any use"
SIZE = 64
HEX = re.compile(r"^#[0-9a-fA-F]{6}$")
PATTERNS = ("plain", "stripes", "checks", "hoops", "gradient")
OVERLAY_LAYERS = ("hat", "jacket", "sleeves", "pants")
HAT_STYLES = ("hood", "cap", "beanie")
HAIR_STYLES = ("short", "long", "bald")
SIDES = ("right", "front", "left", "back")
FACE_NAMES = ("top", "bottom", "right", "front", "left", "back")
FACE_SELECTORS = FACE_NAMES + ("sides", "all")
ARM_MODELS = ("slim", "classic")
EYE_WHITE = (244, 244, 244)
CREATED = "2026-11-29"

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DESIGNS = REPO_ROOT / "data" / "skins" / "original-designs.json"
DEFAULT_OUT = REPO_ROOT / "library" / "textures" / "skins" / "original"


class DesignError(ValueError):
    pass


# --------------------------------------------------------------------------- geometry

def part_table(arms):
    """part -> (w, h, d, base origin, overlay origin)."""
    aw = 3 if arms == "slim" else 4
    return {
        "head": (8, 8, 8, (0, 0), (32, 0)),
        "body": (8, 12, 4, (16, 16), (16, 32)),
        "arm_r": (aw, 12, 4, (40, 16), (40, 32)),
        "arm_l": (aw, 12, 4, (32, 48), (48, 48)),
        "leg_r": (4, 12, 4, (0, 16), (0, 32)),
        "leg_l": (4, 12, 4, (16, 48), (0, 48)),
    }


def faces(w, h, d, ox, oy):
    return {
        "top": (ox + d, oy, w, d),
        "bottom": (ox + d + w, oy, w, d),
        "right": (ox, oy + d, d, h),
        "front": (ox + d, oy + d, w, h),
        "left": (ox + d + w, oy + d, d, h),
        "back": (ox + 2 * d + w, oy + d, w, h),
    }


# --------------------------------------------------------------------------- colour and pattern

def hex_rgb(text):
    if not HEX.match(text):
        raise DesignError(f"not a #rrggbb colour: {text!r}")
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def shade(rgb, factor):
    return tuple(max(0, min(255, int(round(c * factor)))) for c in rgb)


def lerp(c0, c1, t):
    return tuple(int(round(a + (b - a) * t)) for a, b in zip(c0, c1))


def pattern_colour(spec, u, v, h):
    """Colour of a pattern at column u (unwrapped around the part) and row v (0 = top of the part, h rows)."""
    cols = [hex_rgb(c) for c in spec["colours"]]
    kind = spec.get("pattern", "plain")
    p = spec.get("params", {})
    if kind == "plain":
        return cols[0]
    if kind == "stripes":
        n = max(1, int(p.get("width", 1)))
        return cols[(u // n) % len(cols)]
    if kind == "hoops":
        n = max(1, int(p.get("width", 1)))
        return cols[(v // n) % len(cols)]
    if kind == "checks":
        n = max(1, int(p.get("size", 1)))
        return cols[((u // n) + (v // n)) % len(cols)]
    if kind == "gradient":
        t = v / (h - 1) if h > 1 else 0.0
        steps = int(p.get("steps", 0))
        if steps > 1:
            t = min(steps - 1, int(t * steps)) / (steps - 1)
        return lerp(cols[0], cols[-1], t)
    raise DesignError(f"unknown pattern {kind!r}")


def patch_hit(patch, face, u, v):
    sel = patch["face"]
    if not (sel == "all" or sel == face or (sel == "sides" and face in SIDES)):
        return False
    x, y, w, h = patch["rect"]
    return x <= u < x + w and y <= v < y + h


# --------------------------------------------------------------------------- canvas

class Canvas:
    def __init__(self):
        self.px = bytearray(SIZE * SIZE * 4)

    def set(self, x, y, rgb):
        i = (y * SIZE + x) * 4
        self.px[i:i + 4] = bytes((rgb[0], rgb[1], rgb[2], 255))

    def get(self, x, y):
        i = (y * SIZE + x) * 4
        return tuple(self.px[i:i + 4])

    def transparent_count(self):
        return sum(1 for i in range(3, len(self.px), 4) if self.px[i] == 0)


def _unwrapped_offset(face, fx, ox):
    return fx - ox if face in SIDES else 0


def _vrow(face, v, h):
    """Row used for the pattern: top faces take the first row of the part, bottom faces the last."""
    if face == "top":
        return 0
    if face == "bottom":
        return h - 1
    return v


def paint_box(canvas, geom, origin, spec, mask=None, base_fill=None):
    """Paint every face of one box with a pattern spec. mask(face, u, v) -> bool limits the painted pixels."""
    w, h, d = geom
    ox, oy = origin
    for face, (fx, fy, fw, fh) in faces(w, h, d, ox, oy).items():
        off = _unwrapped_offset(face, fx, ox)
        for v in range(fh):
            for u in range(fw):
                if mask is not None and not mask(face, u, v):
                    continue
                vr = _vrow(face, v, h)
                colour = pattern_colour(spec, off + u, vr, h)
                for patch in spec.get("patches", ()):
                    if patch_hit(patch, face, u, v):
                        colour = hex_rgb(patch["colour"])
                canvas.set(fx + u, fy + v, colour)


# --------------------------------------------------------------------------- head

def hair_mask(style):
    if style == "bald":
        return lambda face, u, v: False

    def mask(face, u, v):
        if face == "top":
            return True
        if face == "bottom":
            return False
        if face == "front":
            return v <= 1 or (v in (2, 3) and u in (0, 7))
        if face == "back":
            return v <= 5 or style == "long"
        # side faces: right face runs from the back (u 0) to the front (u 7); left face the other way
        back_cols = (0, 1, 2) if face == "right" else (5, 6, 7)
        front_col = 7 if face == "right" else 0
        if v <= 1:
            return True
        if u in back_cols and (v <= 5 or style == "long"):
            return True
        return v in (2, 3) and u == front_col

    return mask


def paint_head_base(canvas, head, hair_spec_style):
    geom = (8, 8, 8)
    origin = (0, 0)
    skin = hex_rgb(head["skin"])
    hair = head["hair"]
    fr = faces(8, 8, 8, 0, 0)
    for face, (fx, fy, fw, fh) in fr.items():
        for v in range(fh):
            for u in range(fw):
                canvas.set(fx + u, fy + v, skin)
    mask = hair_mask(hair["style"])
    paint_box(canvas, geom, origin, hair, mask=mask)
    fx, fy, _, _ = fr["front"]
    eye = hex_rgb(head["eye"])
    brow = hex_rgb(hair["colours"][0]) if hair["style"] != "bald" else shade(skin, 0.72)
    mouth = hex_rgb(head["mouth"]) if "mouth" in head else shade(skin, 0.7)
    for u in (1, 2, 5, 6):
        canvas.set(fx + u, fy + 3, brow)
    canvas.set(fx + 1, fy + 4, EYE_WHITE)
    canvas.set(fx + 6, fy + 4, EYE_WHITE)
    for u in (2, 5):
        canvas.set(fx + u, fy + 4, eye)
        canvas.set(fx + u, fy + 5, shade(eye, 0.6))
    for u in (3, 4):
        canvas.set(fx + u, fy + 5, shade(skin, 0.9))
        canvas.set(fx + u, fy + 6, mouth)


def hat_mask(style):
    def mask(face, u, v):
        if face == "bottom":
            return False
        if face == "top":
            return True
        if style == "hood":
            if face == "front":
                return v <= 1 or u in (0, 7)
            return True
        if style == "cap":
            if face == "front":
                return v <= 1
            return v <= 2
        if style == "beanie":
            if face == "front":
                return v <= 2
            return v <= 3
        return False

    return mask


# --------------------------------------------------------------------------- whole design

def row_mask(rows, h):
    r0, r1 = rows

    def mask(face, u, v):
        if face == "top":
            return r0 == 0
        if face == "bottom":
            return r1 >= h
        return r0 <= v < r1

    return mask


def render_design(design):
    """Return a Canvas with the finished 64x64 skin."""
    validate_design(design)
    canvas = Canvas()
    parts = part_table(design.get("arms", "slim"))
    reg = design["regions"]
    skin = hex_rgb(reg["head"]["skin"])

    w, h, d, base, over = parts["head"]
    paint_head_base(canvas, reg["head"], None)

    for part, key in (("body", "body"), ("arm_r", "arms"), ("arm_l", "arms"), ("leg_r", "legs"), ("leg_l", "legs")):
        w, h, d, base, over = parts[part]
        spec = reg[key]
        paint_box(canvas, (w, h, d), base, spec)
        if key == "arms" and spec.get("hands", 0) > 0:
            n = int(spec["hands"])
            for face, (fx, fy, fw, fh) in faces(w, h, d, *base).items():
                if face == "top":
                    continue
                for v in range(fh):
                    if face == "bottom" or v >= h - n:
                        for u in range(fw):
                            canvas.set(fx + u, fy + v, skin)

    overlay = design.get("overlay", {})
    if "hat" in design["layers"]:
        spec = overlay["hat"]
        w, h, d, base, over = parts["head"]
        paint_box(canvas, (w, h, d), over, spec, mask=hat_mask(spec["style"]))
    for layer, names in (("jacket", ("body",)), ("sleeves", ("arm_r", "arm_l")), ("pants", ("leg_r", "leg_l"))):
        if layer not in design["layers"]:
            continue
        spec = overlay[layer]
        for part in names:
            w, h, d, base, over = parts[part]
            rows = spec.get("rows", [0, h])
            paint_box(canvas, (w, h, d), over, spec, mask=row_mask(rows, h))
    return canvas


# --------------------------------------------------------------------------- validation

def _check_spec(spec, where, need_style=None):
    if not isinstance(spec, dict):
        raise DesignError(f"{where}: must be an object")
    kind = spec.get("pattern", "plain")
    if kind not in PATTERNS:
        raise DesignError(f"{where}: pattern {kind!r} not in {PATTERNS}")
    cols = spec.get("colours")
    if not isinstance(cols, list) or not cols:
        raise DesignError(f"{where}: colours must be a non-empty list")
    for c in cols:
        if not isinstance(c, str) or not HEX.match(c):
            raise DesignError(f"{where}: bad colour {c!r}")
    if kind == "gradient" and len(cols) != 2:
        raise DesignError(f"{where}: gradient needs exactly 2 colours")
    if kind in ("stripes", "hoops", "checks") and len(cols) < 2:
        raise DesignError(f"{where}: {kind} needs at least 2 colours")
    for patch in spec.get("patches", ()):
        if patch.get("face") not in FACE_SELECTORS:
            raise DesignError(f"{where}: patch face {patch.get('face')!r}")
        if not HEX.match(patch.get("colour", "")):
            raise DesignError(f"{where}: patch colour")
        r = patch.get("rect")
        if not (isinstance(r, list) and len(r) == 4 and all(isinstance(n, int) for n in r)):
            raise DesignError(f"{where}: patch rect must be [u, v, w, h] integers")
    if "rows" in spec:
        r = spec["rows"]
        if not (isinstance(r, list) and len(r) == 2 and all(isinstance(n, int) for n in r) and 0 <= r[0] < r[1] <= 12):
            raise DesignError(f"{where}: rows must be [start, end) inside 0..12")
    if need_style:
        if spec.get("style") not in need_style:
            raise DesignError(f"{where}: style {spec.get('style')!r} not in {need_style}")


def validate_design(design):
    name = design.get("name", "")
    if not re.match(r"^[a-z0-9][a-z0-9-]*$", name):
        raise DesignError(f"design name {name!r} must match ^[a-z0-9][a-z0-9-]*$")
    where = f"design {name}"
    if design.get("arms", "slim") not in ARM_MODELS:
        raise DesignError(f"{where}: arms must be one of {ARM_MODELS}")
    reg = design.get("regions")
    if not isinstance(reg, dict) or set(reg) != {"head", "body", "arms", "legs"}:
        raise DesignError(f"{where}: regions must be exactly head, body, arms, legs")
    head = reg["head"]
    for key in ("skin", "eye"):
        if not HEX.match(head.get(key, "")):
            raise DesignError(f"{where}: head.{key} must be a #rrggbb colour")
    if "mouth" in head and not HEX.match(head["mouth"]):
        raise DesignError(f"{where}: head.mouth must be a #rrggbb colour")
    _check_spec(head.get("hair", {}), f"{where} head.hair", HAIR_STYLES)
    _check_spec(reg["body"], f"{where} body")
    _check_spec(reg["arms"], f"{where} arms")
    _check_spec(reg["legs"], f"{where} legs")
    hands = reg["arms"].get("hands", 0)
    if not isinstance(hands, int) or not 0 <= hands <= 6:
        raise DesignError(f"{where}: arms.hands must be an integer 0..6")
    layers = design.get("layers")
    if not isinstance(layers, list) or any(x not in OVERLAY_LAYERS for x in layers) or len(set(layers)) != len(layers):
        raise DesignError(f"{where}: layers must be a list of distinct names from {OVERLAY_LAYERS}")
    overlay = design.get("overlay", {})
    if set(overlay) != set(layers):
        raise DesignError(f"{where}: overlay keys {sorted(overlay)} must equal layers {sorted(layers)}")
    for layer in layers:
        _check_spec(overlay[layer], f"{where} overlay.{layer}", HAT_STYLES if layer == "hat" else None)
    return True


def load_designs(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise DesignError(f"{path}: schema must be {SCHEMA}")
    if data.get("licence") != LICENCE:
        raise DesignError(f"{path}: licence must be exactly: {LICENCE}")
    designs = data.get("designs")
    if not isinstance(designs, list) or not designs:
        raise DesignError(f"{path}: designs must be a non-empty list")
    names = [d.get("name") for d in designs]
    if len(set(names)) != len(names):
        raise DesignError(f"{path}: design names must be unique")
    for d in designs:
        validate_design(d)
    return designs


# --------------------------------------------------------------------------- PNG writer

def _chunk(tag, data):
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def encode_png(canvas):
    """8-bit RGBA, filter 0 on every row, one IDAT, fixed zlib level: the same design always gives the same bytes."""
    rows = b"".join(b"\x00" + bytes(canvas.px[y * SIZE * 4:(y + 1) * SIZE * 4]) for y in range(SIZE))
    return (b"\x89PNG\r\n\x1a\n"
            + _chunk(b"IHDR", struct.pack(">IIBBBBB", SIZE, SIZE, 8, 6, 0, 0, 0))
            + _chunk(b"IDAT", zlib.compress(rows, 9))
            + _chunk(b"IEND", b""))


def write_skins(designs, out_dir, only=None):
    """Write <out_dir>\\<name>.png for each design. Never overwrites a file whose bytes differ."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for design in designs:
        if only and design["name"] not in only:
            continue
        canvas = render_design(design)
        png = encode_png(canvas)
        path = out_dir / f"{design['name']}.png"
        if path.exists():
            if path.read_bytes() != png:
                raise FileExistsError(f"{path} exists with different bytes; never overwritten")
            status = "unchanged"
        else:
            with open(path, "xb") as fh:
                fh.write(png)
            status = "created"
        results.append({
            "name": design["name"],
            "path": str(path),
            "bytes": len(png),
            "sha256": hashlib.sha256(png).hexdigest(),
            "transparent_texels": canvas.transparent_count(),
            "status": status,
        })
    return results


# --------------------------------------------------------------------------- catalogue

def next_id(entries):
    nums = [int(e["id"].split("-")[1]) for e in entries if re.match(r"^TEX-\d{4}$", e.get("id", ""))]
    return max(nums) + 1 if nums else 1


def catalogue_entry(design, result, tex_id, designs_path):
    layers = ["base"] + list(design["layers"])
    arms = design.get("arms", "slim")
    arm_px = 3 if arms == "slim" else 4
    return {
        "id": tex_id,
        "name": f"Original skin {design['name']} (Minecraft 64x64, {arms} {arm_px} pixel arms) - Blender Studio original",
        "path": result["path"],
        "format": "png",
        "kind": "minecraft-skin",
        "size_px": [SIZE, SIZE],
        "bytes": result["bytes"],
        "sha256": result["sha256"],
        "channels": "RGBA 8 bit, alpha values [0, 255]",
        "layout": (f"standard Minecraft 64x64 with second layer; {arms} ({arm_px} pixel wide) arms; "
                   "only the face rectangles are painted, every other texel is transparent"),
        "transparent_texels": result["transparent_texels"],
        "design": design["name"],
        "layers": layers,
        "generated_by": str(Path(__file__).resolve()),
        "designs_file": str(Path(designs_path).resolve()),
        "created": CREATED,
        "licence": LICENCE,
        "commercial_ok": True,
        "status": "free-original",
        "role": "original",
        "main_skin": False,
        "notes": ("Made from the design file by code; no pixel or colour was read from any other skin. "
                  "The look is the owner's call."),
    }


def append_catalogue(catalogue_path, designs, results, designs_path):
    """Append entries for skins whose path is not yet listed. Existing entries are left exactly as they are."""
    cat_path = Path(catalogue_path)
    data = json.loads(cat_path.read_bytes().decode("utf-8"))
    before = json.dumps(data["entries"], sort_keys=True)
    listed = {e.get("path") for e in data["entries"]}
    by_name = {d["name"]: d for d in designs}
    added = []
    for res in results:
        if res["path"] in listed:
            continue
        entry = catalogue_entry(by_name[res["name"]], res, f"TEX-{next_id(data['entries']):04d}", designs_path)
        data["entries"].append(entry)
        added.append(entry["id"])
    if added:
        kept = json.dumps(data["entries"][:len(data["entries"]) - len(added)], sort_keys=True)
        if kept != before:
            raise RuntimeError("existing catalogue entries changed; refusing to write")
        cat_path.write_bytes((json.dumps(data, indent=4, ensure_ascii=False) + "\n").encode("utf-8"))
    return added


# --------------------------------------------------------------------------- CLI

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--designs", default=str(DEFAULT_DESIGNS))
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--only", default="", help="comma separated design names")
    ap.add_argument("--catalogue", default="", help="catalog.json to append entries to")
    args = ap.parse_args(argv)
    designs = load_designs(args.designs)
    only = {n for n in args.only.split(",") if n} or None
    if only:
        unknown = only - {d["name"] for d in designs}
        if unknown:
            print("unknown design(s): " + ", ".join(sorted(unknown)), file=sys.stderr)
            return 2
    try:
        results = write_skins(designs, args.out, only)
    except FileExistsError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 1
    for r in results:
        print(f"{r['status']:9s} {r['name']:16s} {r['bytes']:5d} bytes  sha256 {r['sha256'][:16]}  {r['path']}")
    if args.catalogue:
        added = append_catalogue(args.catalogue, designs, results, args.designs)
        print("catalogue entries added: " + (", ".join(added) if added else "none (already listed)"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
