"""Check a skin PNG without using the generator: its own PNG reader, then probes taken straight from the design file.

    python bfs\\skins\\verify_skin.py <skin.png> [--design <name> [--designs data\\skins\\original-designs.json]]

The reader checks the signature, the chunk order, every chunk CRC-32 (zlib.crc32) and the IDAT stream (zlib), then
unfilters the rows. It reads 8-bit RGB, RGBA and palette images. Nothing here imports make_original.py.

verify_design() probes pixels with literal coordinates of the standard 64x64 layout (slim arms) and compares them with
the colours written in the design file: eyes, skin, hair, the colours of each base region, hands, and for every overlay
layer either "fully transparent" (layer not used) or "opaque and only the colours the design lists" (layer used).
"""

import argparse
import json
import struct
import sys
import zlib
from pathlib import Path

SIGNATURE = b"\x89PNG\r\n\x1a\n"


class PngError(ValueError):
    pass


def read_png(path_or_bytes):
    """Decode a PNG. Returns dict(width, height, bit_depth, colour_type, chunks, rgba) where rgba is width*height*4 bytes.
    Raises PngError on a bad signature, chunk order, CRC, zlib stream or row length."""
    data = path_or_bytes if isinstance(path_or_bytes, (bytes, bytearray)) else Path(path_or_bytes).read_bytes()
    if data[:8] != SIGNATURE:
        raise PngError("bad PNG signature")
    pos = 8
    chunks = []
    ihdr = None
    plte = None
    trns = None
    idat = bytearray()
    seen_iend = False
    while pos < len(data):
        if pos + 12 > len(data):
            raise PngError("truncated chunk header")
        length, = struct.unpack(">I", data[pos:pos + 4])
        tag = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + length]
        crc_stored, = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])
        if len(body) != length:
            raise PngError(f"chunk {tag!r} is truncated")
        crc_calc = zlib.crc32(tag + body) & 0xFFFFFFFF
        if crc_calc != crc_stored:
            raise PngError(f"CRC mismatch in {tag!r}: stored {crc_stored:08x}, computed {crc_calc:08x}")
        chunks.append((tag.decode("ascii"), length))
        if not chunks[1:] and tag != b"IHDR":
            raise PngError("first chunk is not IHDR")
        if tag == b"IHDR":
            ihdr = struct.unpack(">IIBBBBB", body)
        elif tag == b"PLTE":
            plte = body
        elif tag == b"tRNS":
            trns = body
        elif tag == b"IDAT":
            idat += body
        elif tag == b"IEND":
            seen_iend = True
            pos += 12 + length
            break
        pos += 12 + length
    if not seen_iend:
        raise PngError("no IEND chunk")
    if pos != len(data):
        raise PngError("bytes after IEND")
    if ihdr is None:
        raise PngError("no IHDR")
    width, height, depth, ctype, comp, filt, interlace = ihdr
    if (depth, comp, filt, interlace) != (8, 0, 0, 0) or ctype not in (2, 3, 6):
        raise PngError(f"unsupported PNG variant depth={depth} colour_type={ctype} interlace={interlace}")
    try:
        raw = zlib.decompress(bytes(idat))
    except zlib.error as exc:
        raise PngError(f"IDAT zlib stream is invalid: {exc}")
    bpp = {2: 3, 3: 1, 6: 4}[ctype]
    stride = width * bpp
    if len(raw) != height * (stride + 1):
        raise PngError(f"IDAT length {len(raw)} != {height * (stride + 1)} expected")
    rows = []
    prev = bytearray(stride)
    for y in range(height):
        base = y * (stride + 1)
        ft = raw[base]
        line = bytearray(raw[base + 1:base + 1 + stride])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if ft == 0:
                add = 0
            elif ft == 1:
                add = a
            elif ft == 2:
                add = b
            elif ft == 3:
                add = (a + b) // 2
            elif ft == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                add = a if (pa <= pb and pa <= pc) else (b if pb <= pc else c)
            else:
                raise PngError(f"bad filter type {ft} on row {y}")
            line[i] = (line[i] + add) & 0xFF
        rows.append(line)
        prev = line
    out = bytearray()
    for line in rows:
        if ctype == 6:
            out += line
        elif ctype == 2:
            for i in range(0, stride, 3):
                out += line[i:i + 3] + b"\xff"
        else:
            if plte is None:
                raise PngError("palette image without PLTE")
            for idx in line:
                out += plte[idx * 3:idx * 3 + 3] + bytes((trns[idx] if trns and idx < len(trns) else 255,))
    return {"width": width, "height": height, "bit_depth": depth, "colour_type": ctype, "chunks": chunks, "rgba": bytes(out)}


def px(img, x, y):
    i = (y * img["width"] + x) * 4
    return tuple(img["rgba"][i:i + 4])


def hex_rgb(text):
    return int(text[1:3], 16), int(text[3:5], 16), int(text[5:7], 16)


def opaque(img, x, y):
    return px(img, x, y)[3] == 255


def visible(img, x, y, ox, oy):
    """Colour a viewer sees at a base texel (x, y) with an overlay texel at (ox, oy): an opaque overlay texel wins."""
    over = px(img, ox, oy)
    base = px(img, x, y)
    return over[:3] if over[3] == 255 else base[:3]


def region_mean(img, rect, overlay_dy=None, overlay_dx=0):
    """Mean RGB over a rectangle of base texels, with the overlay (offset by overlay_dx, overlay_dy) composited over it."""
    x0, y0, w, h = rect
    tot = [0, 0, 0]
    for y in range(y0, y0 + h):
        for x in range(x0, x0 + w):
            if overlay_dy is None:
                c = px(img, x, y)[:3]
            else:
                c = visible(img, x, y, x + overlay_dx, y + overlay_dy)
            for k in range(3):
                tot[k] += c[k]
    n = w * h
    return tuple(t / n for t in tot)


# literal front-face rectangles (slim arms): (x, y, w, h)
FRONT = {
    "head": (8, 8, 8, 8),
    "body": (20, 20, 8, 12),
    "arm_r": (44, 20, 3, 12),
    "arm_l": (36, 52, 3, 12),
    "leg_r": (4, 20, 4, 12),
    "leg_l": (20, 52, 4, 12),
}
# overlay front faces: hat is 32 pixels right of the head, the others sit 16 rows below (arm_l and leg_l use their own spots)
OVERLAY_FRONT = {
    "hat": (40, 8, 8, 8),
    "jacket": (20, 36, 8, 12),
    "sleeve_r": (44, 36, 3, 12),
    "sleeve_l": (52, 52, 3, 12),
    "pants_r": (4, 36, 4, 12),
    "pants_l": (4, 52, 4, 12),
}
# whole overlay regions (every texel that belongs to the layer): (x, y, w, h)
OVERLAY_REGIONS = {
    "hat": [(32, 0, 32, 16)],
    "jacket": [(16, 32, 24, 16)],
    "sleeves": [(40, 32, 16, 16), (48, 48, 16, 16)],
    "pants": [(0, 32, 16, 16), (0, 48, 16, 16)],
}
OVERLAY_FRONTS_BY_LAYER = {
    "hat": ["hat"], "jacket": ["jacket"], "sleeves": ["sleeve_r", "sleeve_l"], "pants": ["pants_r", "pants_l"],
}
# the six base-layer front/hat comparison regions used by the differs-from-another-skin test: name -> base rect
BASE_REGIONS = {
    "head": (0, 0, 32, 16),
    "body": (16, 16, 24, 16),
    "right_arm": (40, 16, 16, 16),
    "left_arm": (32, 48, 16, 16),
    "right_leg": (0, 16, 16, 16),
    "left_leg": (16, 48, 16, 16),
}


def _spec_palette(spec):
    """Colours a spec may show: its own colours, its patch colours and, for a stepped gradient, the steps between."""
    pal = {hex_rgb(c) for c in spec["colours"]}
    for p in spec.get("patches", ()):
        pal.add(hex_rgb(p["colour"]))
    if spec.get("pattern") == "gradient":
        steps = int(spec.get("params", {}).get("steps", 0))
        if steps < 2:
            raise ValueError("verify_design needs a stepped gradient (params.steps >= 2) to know the exact colours")
        c0, c1 = hex_rgb(spec["colours"][0]), hex_rgb(spec["colours"][-1])
        for k in range(steps):
            t = k / (steps - 1)
            pal.add(tuple(int(round(a + (b - a) * t)) for a, b in zip(c0, c1)))
    return pal


def _face_pixels(img, rect):
    x0, y0, w, h = rect
    return [px(img, x, y) for y in range(y0, y0 + h) for x in range(x0, x0 + w)]


def verify_design(img, design):
    """Return a list of problems (empty = every probe matched the design file)."""
    problems = []
    if (img["width"], img["height"]) != (64, 64):
        return [f"size is {img['width']}x{img['height']}, not 64x64"]
    reg = design["regions"]
    head = reg["head"]
    skin = hex_rgb(head["skin"])
    eye = hex_rgb(head["eye"])
    hx, hy = FRONT["head"][:2]

    def expect(label, x, y, want):
        got = px(img, x, y)
        if got != (want[0], want[1], want[2], 255):
            problems.append(f"{label} at ({x},{y}) is {got}, design says {want + (255,)}")

    expect("eye (iris left)", hx + 2, hy + 4, eye)
    expect("eye (iris right)", hx + 5, hy + 4, eye)
    expect("eye white left", hx + 1, hy + 4, (244, 244, 244))
    expect("eye white right", hx + 6, hy + 4, (244, 244, 244))
    expect("skin (cheek)", hx + 0, hy + 5, skin)
    expect("skin (chin)", hx + 3, hy + 7, skin)
    expect("skin (head bottom face)", 16 + 3, 3, skin)
    hair = head["hair"]
    if hair["style"] != "bald":
        expect("hair (top face)", 8 + 3, 3, hex_rgb(hair["colours"][0]))
        if hair.get("pattern", "plain") == "plain":
            expect("hair (back face)", 24 + 3, 8 + 2, hex_rgb(hair["colours"][0]))
    else:
        expect("bald (top face is skin)", 8 + 3, 3, skin)

    # every base front-face texel is opaque
    for name, rect in FRONT.items():
        if any(p[3] != 255 for p in _face_pixels(img, rect)):
            problems.append(f"base front face {name} has a non-opaque texel")

    # base regions: only colours the design names; every pattern colour shows; plain = one colour (patches aside)
    for part, key in (("body", "body"), ("arm_r", "arms"), ("arm_l", "arms"), ("leg_r", "legs"), ("leg_l", "legs")):
        spec = reg[key]
        pal = _spec_palette(spec)
        if key == "arms" and spec.get("hands", 0):
            pal.add(skin)
        seen = {p[:3] for p in _face_pixels(img, FRONT[part])}
        extra = seen - pal
        if extra:
            problems.append(f"{part} front shows colours not in the design: {sorted(extra)}")
        kind = spec.get("pattern", "plain")
        if kind == "plain":
            x0, y0, w, h = FRONT[part]
            top_left = px(img, x0, y0)
            covered = any(p["face"] in ("front", "sides", "all") and p["rect"][0] <= 0 < p["rect"][0] + p["rect"][2]
                          and p["rect"][1] <= 0 < p["rect"][1] + p["rect"][3] for p in spec.get("patches", ()))
            if not covered and top_left[:3] != hex_rgb(spec["colours"][0]):
                problems.append(f"{part} top-left pixel {top_left} is not the plain colour {spec['colours'][0]}")
        elif kind == "gradient":
            steps = int(spec.get("params", {}).get("steps", 0))
            x0, y0, w, h = FRONT[part]
            col = [px(img, x0, y0 + v)[:3] for v in range(h)]
            if col[0] != hex_rgb(spec["colours"][0]) and not any(p["rect"][1] == 0 for p in spec.get("patches", ())):
                problems.append(f"{part} gradient does not start at {spec['colours'][0]}")
        else:
            for c in spec["colours"]:
                if hex_rgb(c) not in seen:
                    problems.append(f"{part} front never shows pattern colour {c}")
        if key == "arms" and spec.get("hands", 0):
            n = spec["hands"]
            x0, y0, w, h = FRONT[part]
            for v in range(h - n, h):
                for u in range(w):
                    if px(img, x0 + u, y0 + v)[:3] != skin:
                        problems.append(f"{part} hands row {v} is not skin")
                        break

    # overlay layers
    used = set(design["layers"])
    for layer, rects in OVERLAY_REGIONS.items():
        texels = [p for r in rects for p in _face_pixels(img, r)]
        alphas = {p[3] for p in texels}
        if not alphas <= {0, 255}:
            problems.append(f"overlay {layer} has partial alpha {sorted(alphas)}")
        if layer not in used:
            if any(p[3] != 0 for p in texels):
                problems.append(f"overlay {layer} is not in the design's layers but has painted texels")
        else:
            spec = design["overlay"][layer]
            pal = _spec_palette(spec)
            painted = [p for p in texels if p[3] == 255]
            if not painted:
                problems.append(f"overlay {layer} is in layers but nothing is painted")
            stray = {p[:3] for p in painted} - pal
            if stray:
                problems.append(f"overlay {layer} has colours not in the design: {sorted(stray)}")
            # the front face (or the hat top) carries the layer
            fronts = OVERLAY_FRONTS_BY_LAYER[layer]
            if layer == "hat":
                if not any(p[3] == 255 for p in _face_pixels(img, (40, 0, 8, 8))):
                    problems.append("hat top face is not painted")
            else:
                for f in fronts:
                    if not any(p[3] == 255 for p in _face_pixels(img, OVERLAY_FRONT[f])):
                        problems.append(f"overlay {layer}: face {f} is not painted")
    return problems


def check_file(path):
    """Header, CRC and zlib check of one file. Returns (info dict, problems list)."""
    try:
        img = read_png(path)
    except PngError as exc:
        return None, [str(exc)]
    problems = []
    if (img["width"], img["height"]) != (64, 64):
        problems.append(f"size {img['width']}x{img['height']}")
    if img["colour_type"] != 6 or img["bit_depth"] != 8:
        problems.append(f"colour type {img['colour_type']} depth {img['bit_depth']}, expected RGBA 8")
    return img, problems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("png")
    ap.add_argument("--design", default="")
    ap.add_argument("--designs", default=str(Path(__file__).resolve().parents[2] / "data" / "skins" / "original-designs.json"))
    args = ap.parse_args(argv)
    img, problems = check_file(args.png)
    if img is not None and args.design:
        design = next((d for d in json.loads(Path(args.designs).read_text(encoding="utf-8"))["designs"] if d["name"] == args.design), None)
        if design is None:
            problems.append(f"no design named {args.design}")
        else:
            problems += verify_design(img, design)
    size = Path(args.png).stat().st_size
    if problems:
        print(f"FAIL {args.png} ({size} bytes)")
        for p in problems:
            print("  - " + p)
        return 1
    print(f"OK   {args.png} ({size} bytes) 64x64 RGBA, chunks {[c[0] for c in img['chunks']]}, CRC and zlib valid"
          + (f", matches design {args.design}" if args.design else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
