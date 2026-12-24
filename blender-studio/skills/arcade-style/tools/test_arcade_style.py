"""Repeatable checks for arcade_style.py. Run: python test_arcade_style.py"""
import sys

sys.dont_write_bytecode = True

import copy
import pathlib
import re
import xml.etree.ElementTree as ET

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arcade_style as tool  # noqa: E402

TOKENS = HERE.parent / "tokens.json"


def main():
    base = tool.load(TOKENS)
    checks = {}

    errors, _ = tool.check(base)
    checks["the shipped token file has 0 errors"] = errors == []

    checks["white on black is 21:1 (contrast maths)"] = abs(tool.contrast("#FFFFFF", "#000000") - 21.0) < 0.01

    missing = copy.deepcopy(base)
    del missing["roles"]["accent"]
    e, _ = tool.check(missing)
    checks["a missing required role is an error"] = any("accent" in x for x in e)

    dim = copy.deepcopy(base)
    dim["colors"]["muted"] = "#B8B2C8"  # too light on white for body text
    e, _ = tool.check(dim)
    checks["body text below 4.5:1 is an error"] = any("text-muted" in x for x in e)

    badhex = copy.deepcopy(base)
    badhex["colors"]["gold"] = "gold"
    e, _ = tool.check(badhex)
    checks["a colour that is not #RRGGBB is an error"] = any("colors.gold" in x for x in e)

    fast = copy.deepcopy(base)
    fast["motion"]["pop_ms"] = 20
    e, _ = tool.check(fast)
    checks["a motion timing under 60 ms is an error"] = any("pop_ms" in x for x in e)

    thin = copy.deepcopy(base)
    thin["grid"]["stroke_thick"] = 5.5
    e, _ = tool.check(thin)
    checks["a fractional stroke width is an error"] = any("stroke_thick" in x for x in e)

    dangling = copy.deepcopy(base)
    dangling["roles"]["accent"] = "nope"
    e, _ = tool.check(dangling)
    checks["a role that points at no colour is an error"] = any("unknown colour" in x for x in e)

    svg = tool.style_tile(base)
    try:
        ET.fromstring(svg)
        parsed = True
    except ET.ParseError:
        parsed = False
    checks["the style tile is well-formed SVG"] = parsed
    checks["the style tile uses only colours from the token file"] = all(
        h.upper() in {v.upper() for v in base["colors"].values()}
        for h in set(re.findall(r"#[0-9A-Fa-f]{6}", svg))
    )

    names_shown = set(re.findall(r'font-size="11"[^>]*>([^<]+)</text>', svg))
    joined = " ".join(sorted(names_shown))
    checks["the style tile shows a swatch label for every colour (none cut off)"] = all(
        name in names_shown or name.split("-", 1)[1] in names_shown for name in base["colors"]) and bool(joined)

    opaque = tool.pair_ratio("#FFC53D", "#2B1F4D")
    see_through = tool.pair_ratio("#FFC53D", "#2B1F4D", 0.5)
    checks["a translucent surface is tested against a white and a black world (lower ratio counts)"] = (
        see_through < opaque and abs(see_through - min(
            tool.contrast("#FFC53D", tool.blend("#2B1F4D", "#FFFFFF", 0.5)),
            tool.contrast("#FFC53D", tool.blend("#2B1F4D", "#000000", 0.5)))) < 1e-9)

    small = copy.deepcopy(base)
    small["text_pairs"].append({"text": "text-on-banner", "surface": "surface-banner", "transparency": 0.2})
    e, _ = tool.check(small)
    checks["body (not large) text on a translucent strip is an error"] = any("large text only" in x for x in e)

    clear = copy.deepcopy(base)
    clear["text_pairs"].append({"text": "text-on-banner", "surface": "surface-banner", "large": True, "transparency": 0.9})
    e, _ = tool.check(clear)
    checks["a strip so clear that some world could match the text is an error"] = any("matches the text" in x for x in e)

    tall = copy.deepcopy(base)
    tall["overlay"]["letterbox_fraction"] = 0.3
    e, _ = tool.check(tall)
    checks["a letterbox bar taller than 0.15 of the screen is an error"] = any("letterbox_fraction" in x for x in e)

    failed = [name for name, ok in checks.items() if not ok]
    for name, ok in checks.items():
        print(("PASS " if ok else "FAIL ") + name)
    print(f"{len(checks) - len(failed)}/{len(checks)} checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
