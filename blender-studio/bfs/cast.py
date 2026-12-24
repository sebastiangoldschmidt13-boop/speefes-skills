"""The film's other characters, made to the same standard as the owner's: a richly painted skin, a real face with
eyes, lids, brows and a mouth, 3D hair, 3D clothing details and gear, and a check that compares each with the owner's.

    python -m bfs.cast list                                      the looks in data\\cast
    python -m bfs.cast paint <look> --out projects\\<...>.png     only the 64 x 64 skin
    python -m bfs.cast make <look> [--code CAST]                 skin, finer texture, face, hair, details, gear; a NEW
                                                                 library character and data\\avatars.json points to it
    python -m bfs.cast check <avatar or blend> [...] [--against main:minecraft] [--out projects\\<...>.json]
    python -m bfs.cast lineup <avatar or blend> [...] --out renders\\_checks\\<new>.png

A look (data\\cast\\<name>.json, bs.cast.v1) names colours and styles, never another work's character. The owner's own
characters are only ever read. "check" measures what can be counted (face parts, texture size, colour richness, local
contrast, 3D hair or hat, 3D details); whether a character looks good is for the lineup picture and the owner's eye.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import avatar, blender_run, models, naming, paths, pixelhair, projects, saveguard, skindetail

EYE_ROW = 4                          # the eyes' top pixel row from the crown (the owner's own face: 5)
OWNER_EYE_ROW = 5
SCHEMA = "bs.cast.v1"                 # not bs.look.v1: that is the whole-film look presets in data\\looks
FACTS_SCRIPT = Path(__file__).resolve().parent / "blender" / "cast_build.py"
LOOKS = Path(__file__).resolve().parents[1] / "data" / "cast"
HAIR = ("spiky", "swept", "shag", "bob", "ponytail", "curls", "short", "none")
OUTFITS = ("suit", "tracksuit", "hoodie", "sweater", "tunic", "gown")
DETAILS = ("collar", "buttons", "zip", "lapels", "belt", "cuffs", "soles", "pockets", "hood", "badge")
FACE_PARTS = ("BFS_brows", "BFS_eyes", "BFS_lids", "BFS_mouth")
# how much of the owner's character each measure must reach (house values)
PARITY = {"texture_px": 1.0, "colours": 0.5, "contrast": 0.6}
DETAIL_PIECES = 3


class CastError(ValueError):
    pass


# ---- the look ---------------------------------------------------------------------------------------------------

def check_look(look) -> dict:
    if look.get("schema") != SCHEMA:
        raise CastError(f"a look's schema is {SCHEMA}")
    for key in ("name", "skin", "hair", "eyes", "outfit"):
        if key not in look:
            raise CastError(f"a look needs {key!r}")
    if not 0.0 <= float(look["hair"].get("fluff", 0.6)) <= 1.0:
        raise CastError("hair.fluff is 0 to 1")
    if look.get("style") == "blocky":
        if look["hair"].get("style") not in pixelhair.CUTS:
            raise CastError(f"a blocky look's hair style is one of {', '.join(pixelhair.CUTS)}")
        if look.get("forehead", "medium") not in pixelhair.FOREHEADS:
            raise CastError(f"forehead is one of {', '.join(pixelhair.FOREHEADS)}")
    elif look.get("style") not in (None, "realistic"):
        raise CastError("style is realistic or blocky")
    elif look["hair"].get("style") not in HAIR:
        raise CastError(f"hair style is one of {', '.join(HAIR)}")
    if look["outfit"].get("style") not in OUTFITS:
        raise CastError(f"outfit style is one of {', '.join(OUTFITS)}")
    unknown = set(look.get("details", [])) - set(DETAILS)
    if unknown:
        raise CastError(f"unknown details: {', '.join(sorted(unknown))}")
    colours = [look["skin"], look["hair"].get("colour"), look["eyes"].get("iris"),
               look["outfit"].get("main"), look["outfit"].get("second"), look["outfit"].get("accent"),
               look["outfit"].get("trousers"), look["outfit"].get("boots")]
    for c in colours:
        if not (isinstance(c, list) and len(c) == 3 and all(0 <= v <= 255 for v in c)):
            raise CastError(f"colours are [r, g, b] from 0 to 255: {c}")
    return look


def look_of(name) -> dict:
    path = Path(name) if str(name).endswith(".json") else LOOKS / f"{name}.json"
    if not path.is_file():
        raise CastError(f"no look {name}; have {', '.join(sorted(p.stem for p in LOOKS.glob('*.json')))}")
    return check_look(json.loads(path.read_text(encoding="utf-8")))


FACE_PRESETS = {"realistic": {"eye_row": 3, "eye_height": 2}, "stylised": {"eye_row": 4, "eye_height": 2},
                "cute": {"eye_row": 4, "eye_height": 2}, "narrow": {"eye_row": 4, "eye_height": 1}, "owner": {"eye_row": 5, "eye_height": 2}}


def face_of(look) -> dict:
    """The face placing of a look: a preset, then its own values."""
    own = dict(look.get("face", {}))
    preset = own.pop("preset", None)
    if preset is not None and preset not in FACE_PRESETS:
        raise CastError(f"face.preset is one of {', '.join(FACE_PRESETS)}")
    out = {**FACE_PRESETS.get(preset, {"eye_row": EYE_ROW, "eye_height": 2}), **own}
    if out["eye_height"] not in (1, 2):
        raise CastError("face.eye_height is 1 or 2 pixels")
    return out


def eye_row(look) -> int:
    row = int(face_of(look)["eye_row"])
    if not 3 <= row <= 5:
        raise CastError("face.eye_row is 3, 4 or 5")
    return row


def mix(a, b, t):
    return [a[i] + (b[i] - a[i]) * t for i in range(3)]


def paint(look, slim=True, seed=5, eyes=True) -> np.ndarray:
    """The 64 x 64 RGBA skin of a look (bytes, rows from the top): shaded faces, hair in strands, clothes with their
    pieces. With eyes=False the face is left bare: bfs.facegeo paints eyes and nose on the finer skin, where each
    character's own face geometry puts them. Same layout as every skin of the studio."""
    check_look(look)
    rng = np.random.default_rng(seed + sum(map(ord, look["name"])))
    out = np.zeros((64, 64, 4), np.float64)
    tone = np.array(look["skin"], float)
    hair = np.array(look["hair"]["colour"], float)
    outfit = look["outfit"]
    main, second, accent = (np.array(outfit[k], float) for k in ("main", "second", "accent"))
    trousers, boots = np.array(outfit["trousers"], float), np.array(outfit["boots"], float)
    gloves = np.array(outfit["gloves"], float) if outfit.get("gloves") else None
    blocky = look.get("style") == "blocky"
    style = "none" if blocky else look["hair"]["style"]
    pixels = pixelhair.mask(look["hair"]["style"], look.get("forehead", "medium")) if blocky else {}
    shades = [hair * 0.62, hair * 0.82, hair, np.clip(hair * 1.18 + 12, 0, 255)]

    def strands(w, h, base_row=0):
        columns = rng.integers(0, 4, w)
        block = np.zeros((h, w, 3))
        for x in range(w):
            for y in range(h):
                k = columns[x]
                if rng.random() < 0.25:
                    k = int(rng.integers(0, 4))
                if y + base_row == 1 and rng.random() < 0.7:
                    k = 3                                         # a band of shine across the top
                block[y, x] = shades[k]
        return block

    for face in skindetail.faces(slim):
        part, side, layer, w, h = face["part"], face["face"], face["layer"], face["w"], face["h"]
        pix = np.zeros((h, w, 4))
        yy, xx = np.mgrid[0:h, 0:w]
        if layer == "base":
            pix[..., 3] = 255
        if part == "head":
            if layer == "base":
                pix[..., :3] = tone
                if side == "front":
                    pix[7, :, :3] = tone * 0.93
                    row, tall = eye_row(look), face_of(look)["eye_height"]
                    if eyes:
                        for col, iris in ((1, False), (2, True), (5, True), (6, False)):
                            pix[row:row + tall, col, :3] = np.array(look["eyes"]["iris"] if iris else look["eyes"].get("white", [236, 234, 232]), float)
                        pix[row, (2, 5), :3] = np.array(look["eyes"]["iris"], float) * 0.7
                        pix[row + tall - 1, 3:5, :3] = tone * 0.9        # a nose shadow
                if style != "none":            # only a soft shadow of hair on the scalp: the strands are the hair
                    depth = {"top": 8, "bottom": 0, "front": 1 if eyes else 0,     # finer faces get their hairline later
                             "back": 4, "left": 3, "right": 3}[side]
                    if side in ("back", "left", "right"):
                        depth += {"short": -1, "bob": 2, "ponytail": 1}.get(style, 0)
                    under = hair * 0.74
                    for y in range(max(0, depth)):
                        soft = 0.0 if y < depth - 1 or side in ("top", "front") else 0.45     # the last row fades into skin
                        pix[y, :, :3] = under * (1 - soft) + tone * soft
        elif part == "body":
            if layer == "base":
                pix[..., :3] = main
                kind = outfit["style"]
                if side == "front":
                    if kind == "suit":
                        for y in range(0, 7):
                            half = max(0, 2 - y // 3)
                            pix[y, 4 - half - 1:4 + half + 1, :3] = second
                        pix[1, 3:5, :3] = accent
                        pix[2:5, 3:5, :3] = mix(accent, second, 0.35)
                    elif kind == "tracksuit":
                        pix[0:2, 2:6, :3] = second
                        pix[0:11, 3, :3] = main * 0.55
                        pix[3, 5:7, :3] = accent
                    elif kind == "hoodie":
                        pix[0:2, 2:6, :3] = second
                        pix[1:5, (2, 5), :3] = accent
                        pix[7:10, 1:7, :3] = main * 0.82
                    elif kind == "sweater":
                        pix[0, 2:6, :3] = second
                        pix[3:5, :, :3] = second
                        pix[4, ::2, :3] = accent
                    elif kind == "tunic":
                        pix[0:3, 3:5, :3] = second
                        pix[:, (1, 6), :3] = accent
                    elif kind == "gown":
                        pix[1::3, 1::3, :3] = second
                        pix[0, 2:6, :3] = accent
                if side in ("front", "back", "left", "right"):
                    pix[9, :, :3] = accent * 0.75 if outfit["style"] in ("suit", "tunic") else main * 0.7
                    pix[10:12, :, :3] = trousers if outfit["style"] != "gown" else main
                if side == "back" and outfit["style"] in ("tracksuit", "hoodie"):
                    pix[3:6, 2:6, :3] = second
        elif part.startswith("arm"):
            if layer == "base":
                pix[..., :3] = main
                hand = gloves if gloves is not None else tone
                if side in ("front", "back", "left", "right"):
                    if outfit["style"] == "tracksuit":
                        pix[:, w // 2, :3] = second
                    if outfit["style"] == "gown":
                        pix[6:, :, :3] = tone
                    pix[8, :, :3] = accent if outfit["style"] != "gown" else main * 0.85
                    pix[9:, :, :3] = hand
                    pix[11, :, :3] = hand * 0.86
                if side == "bottom":
                    pix[..., :3] = hand * 0.82
        else:                                                             # legs
            if layer == "base":
                pix[..., :3] = trousers if outfit["style"] != "gown" else main
                if side in ("front", "back", "left", "right"):
                    if outfit["style"] == "gown":
                        pix[5:, :, :3] = tone
                    if outfit["style"] == "tracksuit":
                        pix[:, w // 2 if side in ("left", "right") else (0 if part.endswith("R") else w - 1), :3] = second
                    pix[9:, :, :3] = boots
                    pix[9, :, :3] = np.clip(boots * 1.25 + 8, 0, 255)
                    pix[11, :, :3] = boots * 0.6
                if side == "bottom":
                    pix[..., :3] = boots * 0.5
        if part == "head" and layer == "base" and side in pixels:         # blocky hair, pixel by pixel
            block = strands(w, h)
            for u, v in pixels[side]:
                pix[v, u, :3] = block[v, u]
        # light and wear: darker sides, undersides and edges, a little unevenness so nothing is one flat colour
        shade = {"top": 1.04, "front": 1.0, "left": 0.9, "right": 0.9, "back": 0.86, "bottom": 0.74}[side]
        edge = np.where((xx == 0) | (xx == w - 1), 0.93, 1.0) * np.where(yy == h - 1, 0.94, 1.0)
        if part == "head" and side == "front":
            shade, edge = 1.0, np.where((xx == 0) | (xx == w - 1), 0.96, 1.0)
        grain = 1.0 + rng.normal(0.0, 0.028, (h, w))
        keep_crisp = np.zeros((h, w), bool)
        if part == "head" and side == "front" and layer == "base" and eyes:
            keep_crisp[eye_row(look):eye_row(look) + face_of(look)["eye_height"], (1, 2, 5, 6)] = True
        factor = np.where(keep_crisp, 1.0, shade * edge * grain)
        pix[..., :3] = np.clip(pix[..., :3] * factor[..., None], 0, 255)
        x, y = face["x"], face["y"]
        out[y:y + h, x:x + w] = pix
    return (out + 0.5).astype(np.uint8)


def face_map(look, owner_map) -> dict:
    """The face map for a painted look: the owner's head, with the eyes where this look's face geometry puts them, in
    its own colours."""
    from . import facegeo
    made = json.loads(json.dumps(owner_map))
    to = lambda c: [round(v / 255, 4) for v in c]
    places = facegeo.boxes(facegeo.geometry(look))
    for side in ("L", "R"):
        eye = made["eyes"][side]
        eye["box"], eye["iris_box"] = ([round(v, 4) for v in places[side][key]] for key in ("box", "iris_box"))
        eye["iris_colour"], eye["sclera_colour"] = to(look["eyes"]["iris"]), to(look["eyes"].get("white", [236, 234, 232]))
    made["skin"], made["method"], made["source_blend"] = to(look["skin"]), "painted", look["name"]
    return made


# ---- the check --------------------------------------------------------------------------------------------------

def skin_measures(rgba) -> dict:
    """Colour richness and local contrast of a skin picture's painted pixels."""
    solid = rgba[..., 3] > 127
    if not solid.any():
        raise CastError("the skin picture is empty")
    rgb = rgba[..., :3].astype(np.float64)
    colours = len(np.unique((rgb[solid] // 12).astype(np.int32), axis=0))
    luma = rgb @ np.array([0.299, 0.587, 0.114])
    k = max(4, rgba.shape[0] // 32)
    spread = []
    for y in range(0, rgba.shape[0] - k + 1, k):
        for x in range(0, rgba.shape[1] - k + 1, k):
            window = solid[y:y + k, x:x + k]
            if window.mean() > 0.9:
                spread.append(float(luma[y:y + k, x:x + k][window].std()))
    return {"texture_px": int(rgba.shape[0]), "colours": colours,
            "contrast": round(float(np.median(spread)) if spread else 0.0, 3)}


def parity(measures, owner) -> list:
    """Faults: where a character falls short of the owner's."""
    faults = []
    for part in FACE_PARTS:
        if part in owner["face"] and part not in measures["face"]:
            if part in ("BFS_eyes", "BFS_lids") and measures.get("eyes_closed"):     # shut eyes are painted
                continue
            faults.append(f"no {part[4:]} (the owner's character has them)")
    for key, share in PARITY.items():
        if measures[key] < share * owner[key]:
            faults.append(f"{key.replace('_', ' ')}: {measures[key]} is under {share:.0%} of the owner's {owner[key]}")
    if measures["hair_verts"] < 40:
        faults.append("no 3D hair or hat")
    if measures["detail_pieces"] < DETAIL_PIECES:
        faults.append(f"only {measures['detail_pieces']} 3D details or gear pieces; at least {DETAIL_PIECES}")
    return faults


def blender(mode, params, timeout=900) -> dict:
    folder = paths.logs_dir()
    stamp = f"cast_{mode}_{projects.today()}_{abs(hash(json.dumps(params, sort_keys=True, default=str))) % 10**8}"
    ask, answer = folder / f"{stamp}.ask.json", folder / f"{stamp}.answer.json"
    n = 1
    while ask.exists() or answer.exists():
        n += 1
        ask, answer = folder / f"{stamp}_{n}.ask.json", folder / f"{stamp}_{n}.answer.json"
    saveguard.prepare_write(ask).write_text(json.dumps(params), encoding="utf-8")
    result = blender_run.run(FACTS_SCRIPT, ["--mode", mode, "--params", ask, "--report", answer], timeout=timeout)
    if not result.ok or not answer.is_file():
        raise CastError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return json.loads(answer.read_text(encoding="utf-8"))


def file_of(who) -> Path:
    who = str(who)
    if who.startswith(models.PREFIX):
        return Path(models.resolve(who, "acting"))
    if who.endswith(".blend"):
        path = Path(who)
        return path if path.is_absolute() else paths.repo_root() / who
    return Path(avatar.path_of(who))


def measure(who) -> dict:
    facts = blender("facts", {"blend": str(file_of(who))})
    rgba = np.load(facts["skin_pixels"])
    out = skin_measures(rgba)
    out.update(face=facts["face"], hair_verts=facts["hair_verts"] + facts["hat_verts"],
               detail_pieces=facts["detail_pieces"], eyes_closed=facts.get("eyes_closed", False))
    return out


def check(who_list, against="main:minecraft") -> dict:
    owner = measure(against)
    owner["hair_verts"] = max(owner["hair_verts"], 40)
    rows = {}
    for who in who_list:
        got = measure(who)
        rows[str(who)] = {"measures": got, "faults": parity(got, owner)}
    return {"owner": owner, "characters": rows, "passed": all(not r["faults"] for r in rows.values())}


# ---- making -----------------------------------------------------------------------------------------------------

def next_file(folder, stem, suffix) -> Path:
    n = 1
    while (folder / f"{stem}_v{n:03d}{suffix}").exists():
        n += 1
    return folder / f"{stem}_v{n:03d}{suffix}"


def make(name, code="CAST", log=print) -> dict:
    look = look_of(name)
    root = paths.repo_root()
    name = look["name"]
    skins = root / "library" / "textures" / "skins" / "cast"
    work = root / "projects" / code / "cast"
    small = paint(look, eyes=False)
    from . import facegeo, surfaces
    geometry = facegeo.geometry(look)
    fine, _ = facegeo.paint_eyes(skindetail.detail(small, 4), look, geometry)
    blocky = look.get("style") == "blocky"              # its hair is already painted, pixel by pixel
    fine = surfaces.cover_head(fine) if blocky else surfaces.paint_scalp(fine, look)
    skin_path = next_file(skins, f"{name}-hd4", ".png")
    saveguard.prepare_write(skin_path)
    skindetail.write_png(skin_path, fine)
    map_path = skin_path.with_name(skin_path.stem + "_surfaces.png")
    skindetail.write_png(saveguard.prepare_write(map_path), surfaces.material_map(look))
    classes = surfaces.class_map(look, eyes=False)          # the forehead is skin, not scalp
    scalp = np.zeros((64, 64, 4), np.uint8)
    scalp[..., 3] = 255
    scalp[classes == surfaces.CLASSES.index("hair"), 1] = 255
    scalp_path = skin_path.with_name(skin_path.stem + "_scalp.png")
    skindetail.write_png(saveguard.prepare_write(scalp_path),
                         surfaces.cover_head(np.repeat(np.repeat(scalp, 4, axis=0), 4, axis=1)))
    base = Path(models.resolve("main:minecraft", "plain"))
    first = next_file(work, f"{name}_skin", ".blend")
    saveguard.prepare_write(first)
    avatar.retexture(base, str(skin_path), first, name)
    log(f"{name}: skin painted and applied")
    entry = json.loads((root / "data" / "main-models.json").read_text(encoding="utf-8"))["models"]["minecraft"]
    owner_map = json.loads((root / entry["face_map"]).read_text(encoding="utf-8"))
    mapping = next_file(work, f"{name}_face", ".json")
    saveguard.prepare_write(mapping).write_text(json.dumps(face_map(look, owner_map), indent=1), encoding="utf-8")
    faced = next_file(work, f"{name}_faced", ".blend")
    saveguard.prepare_write(faced)
    closed = look["eyes"].get("closed", False)
    parts = "brows,mouth" if closed else "brows,lids,pupils,mouth"
    brow = ",".join(f"{v / 255 * 0.6:.3f}" for v in look["hair"]["colour"])
    result = blender_run.run(Path(__file__).resolve().parent / "blender" / "add_face_parts.py",
                             ["--blend", first, "--map", mapping, "--out", faced, "--parts", parts,
                              "--brow-colour", brow, "--highlight", "yes", *facegeo.part_options(geometry)], timeout=900)
    if not result.ok or not faced.is_file():
        raise CastError(f"the face parts failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    log(f"{name}: face parts {parts}")
    dressed = next_file(work, f"{name}_dressed", ".blend")
    saveguard.prepare_write(dressed)
    blender("dress", {"blend": str(faced), "look": look, "out": str(dressed), "closed": closed, "surfaces": str(map_path)})
    log(f"{name}: hair {look['hair']['style']} and details {', '.join(look.get('details', []))}")
    current = dressed
    if look.get("accessories"):
        from . import accessory
        geared = next_file(work, f"{name}_geared", ".blend")
        command = ["add", "--character", str(current)]
        for item in look["accessories"]:
            command += ["--item", item["item"]]
            if item.get("colour"):
                tint = item["colour"]                          # looks use 0 to 255, the accessory tool 0 to 1
                command += ["--colour", ",".join(f"{v / 255:.4f}" if max(tint) > 1 else str(v) for v in tint)]
        command += ["--out", str(geared)]
        if accessory.main(command) != 0 or not geared.is_file():
            raise CastError("the accessory tool failed")
        current = geared
    from . import nogap
    bridged = next_file(work, f"{name}_bridged", ".blend")
    if nogap.main(["bridge", "--blend", str(current), "--out", str(bridged)]) == 2 or not bridged.is_file():
        raise CastError("the joint bridges failed")
    current = bridged
    data = avatar.load()
    number, version, file_name = naming.next_character(paths.characters_dir(), name)
    final = paths.characters_dir() / file_name
    blender("copy", {"blend": str(current), "out": str(final)})
    data["avatars"][name] = {"file": final.relative_to(root).as_posix(), "skin": skin_path.name,
                             "eyes": "closed" if closed else "open", "base": "main:minecraft", "look": name,
                             "scalp_mask": scalp_path.relative_to(root).as_posix(),
                             "detail": 4, "updated": projects.today()}
    (root / "data" / "avatars.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    log(f"{name}: saved {final.name}")
    return data["avatars"][name]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.cast")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    p = sub.add_parser("paint")
    p.add_argument("look")
    p.add_argument("--out", required=True)
    m = sub.add_parser("make")
    m.add_argument("look", nargs="+")
    m.add_argument("--code", default="CAST")
    c = sub.add_parser("check")
    c.add_argument("who", nargs="+")
    c.add_argument("--against", default="main:minecraft")
    c.add_argument("--out")
    li = sub.add_parser("lineup")
    li.add_argument("who", nargs="+")
    li.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "list":
            for path in sorted(LOOKS.glob("*.json")):
                look = look_of(path.stem)
                print(f"{look['name']:<10} {look['outfit']['style']:<10} hair {look['hair']['style']}")
            return 0
        if args.command == "paint":
            out = saveguard.check_write_path(args.out)
            if Path(out).exists():
                raise CastError(f"{out} exists")
            skindetail.write_png(saveguard.prepare_write(out), paint(look_of(args.look)))
            print(out)
            return 0
        if args.command == "make":
            for name in args.look:
                make(name, args.code)
            return 0
        if args.command == "check":
            report = check(args.who, args.against)
            if args.out:
                saveguard.prepare_write(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
            print(json.dumps(report, indent=1))
            return 0 if report["passed"] else 1
        out = Path(args.out).resolve()
        if (paths.repo_root() / "renders").resolve() not in out.parents or out.exists():
            raise CastError("--out is a new picture under renders\\")
        blender("lineup", {"blends": [str(file_of(w)) for w in ["main:minecraft@detail", *args.who]], "out": str(out)}, 1800)
        print(out)
        return 0
    except (CastError, avatar.AvatarError, skindetail.SkinError, models.ModelError, saveguard.SaveGuardError, OSError,
            ValueError, KeyError, blender_run.BlenderNotFound) as exc:
        print(f"cast: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
