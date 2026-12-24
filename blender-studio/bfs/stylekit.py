"""Make a character in another style from a cast look: forehead size, blocky pixel hair or real hair, accessories.

    python -m bfs.stylekit options
    python -m bfs.stylekit look <base look> --name <new name> [--style blocky|realistic] [--cut fringe]
           [--forehead small|medium|large] [--hair-colour r,g,b] [--accessory item[:r,g,b]] ... [--make] [--code CAST]

"look" writes a NEW look (data\\cast\\<new name>.json); --make builds the character from it (bfs.cast make). The base
look and the owner's characters are never changed. "blocky" is the studio main character's way of building a head:
pixel hair painted on the skin with raised textured pixels, a small forehead by default, accessories on top.
"""

import argparse
import json
import sys

from . import accessory, cast, naming, pixelhair, saveguard

STYLES = ("realistic", "blocky")


class StyleKitError(ValueError):
    pass


def colour(text) -> list:
    values = [int(v) for v in text.split(",")]
    if len(values) != 3 or not all(0 <= v <= 255 for v in values):
        raise StyleKitError(f"a colour is r,g,b from 0 to 255, not {text!r}")
    return values


def derive(base, name, style="blocky", cut=None, forehead=None, hair_colour=None, accessories=()) -> dict:
    """The new look as data: a copy of `base` with the style, forehead, hair and accessories asked."""
    look = json.loads(json.dumps(cast.look_of(base)))
    if not naming.is_slug(name):
        raise StyleKitError("a name is small letters and digits, with single - between words")
    if style not in STYLES:
        raise StyleKitError(f"style is {' or '.join(STYLES)}")
    look["name"] = name
    if hair_colour:
        look["hair"]["colour"] = hair_colour
    face = look.setdefault("face", {})
    if style == "blocky":
        size = forehead or "small"
        look["style"] = "blocky"
        look["forehead"] = size
        look["hair"] = {"style": cut or "fringe", "colour": look["hair"]["colour"]}
        face["eye_top"] = pixelhair.forehead(size)["eye_top"]
        face["eye_h"] = min(face.get("eye_h", 7), 7 if size == "small" else 8)
        face["brow_lift"] = min(face.get("brow_lift", 0.02), 0.022)
        face["mouth_row"] = min(face.get("mouth_row", 0.14), 0.135) if size == "small" else face.get("mouth_row", 0.16)
    else:
        look.pop("style", None)
        if cut:
            look["hair"]["style"] = cut
        if forehead:
            look["forehead"] = forehead
            look["hair"]["hairline"] = {"small": "low", "medium": "medium", "large": "high"}[forehead]
            face["eye_top"] = {"small": 17, "medium": 16, "large": 14}[forehead]
    items = []
    for text in accessories:
        item, _, tint = text.partition(":")
        if item not in accessory.ITEMS:
            raise StyleKitError(f"no accessory {item!r}; have {', '.join(accessory.ITEMS)}")
        items.append({"item": item, **({"colour": colour(tint)} if tint else {})})
    if items:
        look["accessories"] = items
    cast.check_look(look)
    return look


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.stylekit")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("options")
    m = sub.add_parser("look")
    m.add_argument("base")
    m.add_argument("--name", required=True)
    m.add_argument("--style", default="blocky", choices=STYLES)
    m.add_argument("--cut")
    m.add_argument("--forehead", choices=tuple(pixelhair.FOREHEADS))
    m.add_argument("--hair-colour")
    m.add_argument("--accessory", action="append", default=[])
    m.add_argument("--make", action="store_true")
    m.add_argument("--code", default="CAST")
    args = ap.parse_args(argv)
    try:
        if args.command == "options":
            print("style      " + " ".join(STYLES))
            print("blocky cut " + " ".join(pixelhair.CUTS))
            for size in pixelhair.FOREHEADS:
                print(f"forehead   {size:<7} bare skin above the eyes (fringe cut): {pixelhair.visible_forehead('fringe', size)} cm")
            print("accessory  " + " ".join(accessory.ITEMS) + "   as item or item:r,g,b")
            return 0
        look = derive(args.base, args.name, args.style, args.cut, args.forehead,
                      colour(args.hair_colour) if args.hair_colour else None, args.accessory)
        path = cast.LOOKS / f"{args.name}.json"
        if path.exists():
            raise StyleKitError(f"{path.name} exists: choose another name")
        path.write_text(json.dumps(look, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {path}")
        if args.make:
            cast.make(args.name, args.code)
        return 0
    except (StyleKitError, pixelhair.PixelHairError, cast.CastError, saveguard.SaveGuardError, OSError, ValueError,
            KeyError) as exc:
        print(f"stylekit: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
