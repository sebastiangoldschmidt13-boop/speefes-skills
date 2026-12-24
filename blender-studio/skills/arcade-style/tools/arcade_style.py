"""Arcade style pack: check the token file and print a style tile.

  python arcade_style.py check <tokens.json>            errors and warnings for one token file (exit 1 on error)
  python arcade_style.py contrast <tokens.json>         every declared text-on-surface pair with its ratio
  python arcade_style.py tile <tokens.json> <out.svg>   a one-page style tile, 960 x 690 (swatches, type, buttons,
                                                        badges, banner, rarity ramp); <out.html> wraps it in a page
  python arcade_style.py backdrop <tokens.json> <out.svg>  the menu background tile (two-colour checker)
  python arcade_style.py roles <tokens.json>            one line per role: name -> colour hex

The token file is the only place colours, type sizes, radii, strokes, shadows and motion timings are written.
Every other part of the arcade pack (icons, Luau module, Blender clips) reads it, so a change here reaches them all.

Rules the checker enforces (see SKILL.md for the reasons):
  - every colour is #RRGGBB and every role points at a colour that exists
  - every required role exists (surface, text, accent, state colours, outline)
  - each declared text pair meets its WCAG contrast minimum (4.5 body, 3.0 large or title text); a pair on a
    translucent strip ("transparency": 0..1) is tested against the strip blended with a white and with a black
    world behind it, and the lower ratio counts
  - no two palette colours are nearly the same (distance below 40 in RGB is a warning)
  - motion timings sit in the range a person can read (60 to 600 ms), squash is 0.80 to 1.00, hold_beats 1 to 6
  - overlay transparencies are 0 to 1 and the letterbox bar height is 0.04 to 0.15 of the screen
  - stroke and shadow widths are whole pixels on the 96 grid used by the icons
"""

from __future__ import annotations

import json
import math
import pathlib
import re
import sys

sys.dont_write_bytecode = True

SCHEMA = "arcade.tokens.v1"
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

REQUIRED_ROLES = (
    "surface-hud", "surface-panel", "surface-card", "surface-header",
    "text", "text-muted", "text-on-accent", "text-on-header",
    "accent", "accent-alt", "success", "danger", "gold", "outline",
    "button-primary", "button-secondary", "button-danger", "button-success",
)

# pairs the checker always tests when the file declares them under "text_pairs"
MIN_BODY = 4.5
MIN_LARGE = 3.0


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))


def luminance(rgb: tuple[int, int, int]) -> float:
    def lin(c: int) -> float:
        s = c / 255
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    la, lb = luminance(hex_to_rgb(a)), luminance(hex_to_rgb(b))
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def blend(surface: str, behind: str, transparency: float) -> str:
    """The colour seen when `surface` is drawn with BackgroundTransparency `transparency` over `behind`."""
    s, b = hex_to_rgb(surface), hex_to_rgb(behind)
    mixed = (round(sc * (1 - transparency) + bc * transparency) for sc, bc in zip(s, b))
    return "#" + "".join(f"{c:02X}" for c in mixed)


def pair_ratio(fg: str, bg: str, transparency: float = 0.0) -> float:
    """Contrast of a text pair; on a translucent surface, the worse of a white and a black world behind."""
    if not transparency:
        return contrast(fg, bg)
    return min(contrast(fg, blend(bg, "#FFFFFF", transparency)), contrast(fg, blend(bg, "#000000", transparency)))


def rgb_distance(a: str, b: str) -> float:
    return math.dist(hex_to_rgb(a), hex_to_rgb(b))


def load(path: pathlib.Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def check(tokens: dict) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    if tokens.get("schema") != SCHEMA:
        errors.append(f"schema must be {SCHEMA!r}, found {tokens.get('schema')!r}")

    colors = tokens.get("colors", {})
    if not colors:
        errors.append("colors is empty")
    for name, value in colors.items():
        if not HEX.match(str(value)):
            errors.append(f"colors.{name} is not #RRGGBB: {value!r}")

    roles = tokens.get("roles", {})
    for role in REQUIRED_ROLES:
        if role not in roles:
            errors.append(f"required role missing: {role}")
    for role, target in roles.items():
        if target not in colors:
            errors.append(f"roles.{role} points at an unknown colour: {target!r}")

    names = [n for n, v in colors.items() if HEX.match(str(v))]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            d = rgb_distance(colors[a], colors[b])
            if d < 40:
                warnings.append(f"colours {a} and {b} are close (distance {d:.0f}); pick one or make them clearly apart")

    for pair in tokens.get("text_pairs", []):
        text_role, surface_role = pair.get("text"), pair.get("surface")
        large = bool(pair.get("large", False))
        minimum = MIN_LARGE if large else MIN_BODY
        if text_role not in roles or surface_role not in roles:
            errors.append(f"text pair uses an unknown role: {text_role} on {surface_role}")
            continue
        fg, bg = colors.get(roles[text_role], ""), colors.get(roles[surface_role], "")
        if not (HEX.match(str(fg)) and HEX.match(str(bg))):
            errors.append(f"cannot test {text_role} on {surface_role}: a colour is missing or not #RRGGBB")
            continue
        alpha = float(pair.get("transparency", 0) or 0)
        if not (0 <= alpha < 1):
            errors.append(f"text pair {text_role} on {surface_role}: transparency must be 0 to below 1")
            continue
        if alpha and not large:
            errors.append(f"text pair {text_role} on {surface_role}: a translucent surface carries large text only")
        if alpha:
            # white and black are the worst worlds only when the text is lighter (or darker) than BOTH blends;
            # if its luminance sits between them, some world behind the strip matches the text exactly
            lo, hi = sorted(luminance(hex_to_rgb(blend(bg, w, alpha))) for w in ("#000000", "#FFFFFF"))
            if lo <= luminance(hex_to_rgb(fg)) <= hi:
                errors.append(f"{text_role} on {surface_role}: at transparency {alpha} some world behind the strip "
                              "matches the text; lower the transparency")
                continue
        ratio = pair_ratio(fg, bg, alpha)
        if ratio < minimum:
            where = f" (at transparency {alpha} over a white or black world)" if alpha else ""
            errors.append(f"{text_role} on {surface_role} is {ratio:.2f}:1{where}, needs {minimum}:1")

    motion = tokens.get("motion", {})
    for key, value in motion.items():
        if key.endswith("_ms") and not (60 <= value <= 600):
            errors.append(f"motion.{key} = {value} ms, keep between 60 and 600")
        if key == "squash" and not (0.80 <= value <= 1.00):
            errors.append(f"motion.squash = {value}, keep between 0.80 and 1.00")
        if key == "hold_beats" and not (1 <= value <= 6):
            errors.append(f"motion.hold_beats = {value}, keep between 1 and 6")

    overlay = tokens.get("overlay", {})
    for key, value in overlay.items():
        if key.endswith("_transparency") and not (0 <= float(value) <= 1):
            errors.append(f"overlay.{key} = {value}, must be between 0 and 1")
    if "letterbox_fraction" in overlay and not (0.04 <= float(overlay["letterbox_fraction"]) <= 0.15):
        errors.append("overlay.letterbox_fraction must be between 0.04 and 0.15 of the screen height")

    backdrop = tokens.get("backdrop", {})
    if not backdrop:
        warnings.append("backdrop is not set (scrim and menu pattern)")
    else:
        alpha = backdrop.get("scrim_transparency")
        if alpha is None or not (0 <= float(alpha) <= 1):
            errors.append("backdrop.scrim_transparency must be between 0 and 1")
        pat = backdrop.get("pattern", {})
        for key in ("a", "b"):
            if pat.get(key) not in roles and pat.get(key) not in colors:
                errors.append(f"backdrop.pattern.{key} points at an unknown colour or role: {pat.get(key)!r}")
        if not (16 <= int(pat.get("cell", 0)) <= 96):
            errors.append("backdrop.pattern.cell must be a whole number between 16 and 96")

    grid = tokens.get("grid", {})
    for key in ("stroke_thick", "stroke_thin", "shadow_dx", "shadow_dy"):
        value = grid.get(key)
        if value is None:
            warnings.append(f"grid.{key} is not set")
        elif float(value) != int(value):
            errors.append(f"grid.{key} must be a whole pixel, found {value}")

    return errors, warnings


def contrast_rows(tokens: dict) -> list[tuple[str, str, float, float, bool]]:
    colors, roles = tokens.get("colors", {}), tokens.get("roles", {})
    rows = []
    for pair in tokens.get("text_pairs", []):
        t, s = pair.get("text"), pair.get("surface")
        fg, bg = colors.get(roles.get(t, ""), ""), colors.get(roles.get(s, ""), "")
        if HEX.match(str(fg)) and HEX.match(str(bg)):
            ratio = pair_ratio(fg, bg, float(pair.get("transparency", 0) or 0))
            minimum = MIN_LARGE if pair.get("large") else MIN_BODY
            rows.append((t, s, ratio, minimum, ratio >= minimum))
    return rows


def style_tile(tokens: dict) -> str:
    """A one-page SVG: every swatch (two rows), a header, the four buttons, a card, two badges, the banner strip
    over a light and a dark world, and the rarity ramp. Panels carry the hard shadow from grid.shadow_dx/dy, and
    text uses the type weights from the file, so the tile shows the construction, not just the colours."""
    c, r = tokens["colors"], tokens["roles"]
    tp = tokens.get("type", {})
    font = tp.get("display", {}).get("family", "sans-serif")
    body = tp.get("body", {}).get("family", "sans-serif")
    fw = tp.get("display", {}).get("weight", "700")
    bw = tp.get("body", {}).get("weight", "700")
    grid = tokens.get("grid", {})
    dx, dy = grid.get("shadow_dx", 5), grid.get("shadow_dy", 6)
    ink = c[r["outline"]]
    w, h = 960, 690

    def plate(x, y, pw, ph, rx, fill, sw=6):
        return (f'<rect x="{x + dx}" y="{y + dy}" width="{pw}" height="{ph}" rx="{rx}" fill="{ink}"/>'
                f'<rect x="{x}" y="{y}" width="{pw}" height="{ph}" rx="{rx}" fill="{fill}" stroke="{ink}" stroke-width="{sw}"/>')

    def label(x, y, size, fill, words, family=font, weight=fw, anchor="start"):
        return (f'<text x="{x}" y="{y}" font-family="{family}" font-weight="{weight}" font-size="{size}" '
                f'text-anchor="{anchor}" fill="{fill}">{words}</text>')

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}">',
           f'<rect width="{w}" height="{h}" fill="{c[r["surface-hud"]]}"/>']
    per_row = 11
    for i, (name, value) in enumerate(c.items()):
        x, y = 32 + (i % per_row) * 82, 14 + (i // per_row) * 90
        # the swatch border is white so the ink and indigo swatches stay visible on the dark page
        out.append(f'<rect x="{x}" y="{y}" width="64" height="64" rx="12" fill="{value}" stroke="{c[r["text-on-header"]]}" stroke-width="2"/>')
        if len(name) > 12 and "-" in name:  # long names wrap at the first hyphen so labels do not overlap
            head, tail = name.split("-", 1)
            out.append(label(x + 32, y + 78, 11, c[r["text-on-header"]], head + "-", body, bw, "middle"))
            out.append(label(x + 32, y + 90, 11, c[r["text-on-header"]], tail, body, bw, "middle"))
        else:
            out.append(label(x + 32, y + 80, 11, c[r["text-on-header"]], name, body, bw, "middle"))
    out.append(plate(32, 210, 890, 110, 18, c[r["surface-header"]]))
    out.append(label(64, 278, 56, c[r["text-on-header"]], "Arcade title"))
    out.append(label(64, 306, 18, c[r["text-on-header"]], "Body text on the header colour", body, bw))
    buttons = [("button-primary", "Play"), ("button-secondary", "Index"), ("button-danger", "Sell"), ("button-success", "Claim")]
    for i, (role, words) in enumerate(buttons):
        bx = 32 + i * 224
        out.append(plate(bx, 346, 200, 64, 16, c[r[role]]))
        out.append(label(bx + 100, 388, 26, c[r["text-on-accent"]], words, anchor="middle"))
    out.append(plate(32, 440, 400, 116, 18, c[r["surface-card"]]))
    out.append(label(56, 492, 30, c[r["text"]], "Card title"))
    out.append(label(56, 526, 18, c[r["text-muted"]], "Muted detail line", body, bw))
    out.append(plate(460, 440, 210, 52, 26, c[r["gold"]], 5))
    out.append(label(565, 474, 22, c[r["text-on-accent"]], "2X MONEY", anchor="middle"))
    out.append(plate(460, 504, 210, 52, 26, c[r["accent-alt"]], 5))
    out.append(label(565, 538, 22, c[r["text-on-accent"]], "RANGE +10", anchor="middle"))
    # banner strip at its own transparency over a light and a dark stand-in world (white and ink)
    alpha = 1 - float(tokens.get("overlay", {}).get("banner_transparency", 0))
    out.append(f'<rect x="700" y="440" width="111" height="116" fill="{c[r["white"]]}"/>')
    out.append(f'<rect x="811" y="440" width="111" height="116" fill="{ink}"/>')
    out.append(f'<rect x="712" y="472" width="198" height="52" rx="14" fill="{c[r["surface-banner"]]}" fill-opacity="{alpha:g}"/>'
               if "surface-banner" in r else "")
    if "text-on-banner" in r:
        out.append(label(811, 506, 24, c[r["text-on-banner"]], "ZONE NAME", anchor="middle"))
    ramp = [k for k in ("common", "rare", "epic", "legendary") if f"rarity-{k}" in r]
    for i, k in enumerate(ramp):
        x = 32 + i * 224
        out.append(plate(x, 594, 200, 52, 26, c[r[f"rarity-{k}"]], 5))
        out.append(label(x + 100, 628, 22, c[r["text-on-accent"]], k.upper(), anchor="middle"))
    out.append("</svg>")
    return "\n".join(o for o in out if o) + "\n"


def backdrop_svg(tokens: dict) -> str:
    """A square menu background tile: two colours in a checker, seamless when repeated."""
    colors, roles = tokens["colors"], tokens["roles"]
    pat = tokens["backdrop"]["pattern"]
    cell = int(pat["cell"])
    a = colors.get(pat["a"]) or colors[roles[pat["a"]]]
    b = colors.get(pat["b"]) or colors[roles[pat["b"]]]
    size = 2 * cell
    out = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {size} {size}" width="{size}" height="{size}">',
        f'<rect width="{size}" height="{size}" fill="{a}"/>',
        f'<rect width="{cell}" height="{cell}" fill="{b}"/>',
        f'<rect x="{cell}" y="{cell}" width="{cell}" height="{cell}" fill="{b}"/>',
        "</svg>",
    ]
    return "\n".join(out) + "\n"


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, path = argv[1], pathlib.Path(argv[2])
    tokens = load(path)
    if cmd == "check":
        errors, warnings = check(tokens)
        for e in errors:
            print(f"ERROR   {e}")
        for w in warnings:
            print(f"WARNING {w}")
        print(f"{len(errors)} errors, {len(warnings)} warnings")
        return 1 if errors else 0
    if cmd == "contrast":
        for t, s, ratio, minimum, ok in contrast_rows(tokens):
            print(f"{'PASS' if ok else 'FAIL'}  {t:<16} on {s:<18} {ratio:6.2f}:1  (needs {minimum}:1)")
        return 0
    if cmd == "tile":
        if len(argv) < 4:
            print("usage: arcade_style.py tile <tokens.json> <out.svg>")
            return 2
        tile = style_tile(tokens)
        if argv[3].lower().endswith(".html"):  # a page at the tile's own size, for render_svg.py --width/--height
            tile = "<!doctype html><meta charset=utf-8><style>html,body{margin:0}svg{display:block}</style>" + tile
        pathlib.Path(argv[3]).write_text(tile, encoding="utf-8")
        print(f"wrote {argv[3]}")
        return 0
    if cmd == "backdrop":
        if len(argv) < 4:
            print("usage: arcade_style.py backdrop <tokens.json> <out.svg>")
            return 2
        pathlib.Path(argv[3]).write_text(backdrop_svg(tokens), encoding="utf-8")
        print(f"wrote {argv[3]}")
        return 0
    if cmd == "roles":
        for role, target in tokens.get("roles", {}).items():
            print(f"{role:<18} {target:<14} {tokens['colors'].get(target, '?')}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
