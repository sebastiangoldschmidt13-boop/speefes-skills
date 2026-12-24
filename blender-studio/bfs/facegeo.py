"""Face geometry: where each character's eyes, brows, nose and mouth sit and how big they are, and the check that
every face is a little different from the others and from its own mirror image.

    python -m bfs.facegeo check <character> [...] --out renders\\_checks\\<new>     measure built faces, compare them
    python -m bfs.facegeo suggest <name>                                          a face unlike the ones the cast has
    python -m bfs.facegeo keys                                                    what a look's "face" block may say

A look's "face" block (data\\cast\\<name>.json) uses the 32 x 32 grid of the finer skin's front face ("texels"):
eye_top, eye_h, eye_w, eye_gap, iris (share of the eye), eye_off (right eye lower, texels), nose_w, freckles;
and for the 3D parts: brow_lift, brow_thick, brow_len, brow_tilt (degrees, outer end up), brow_uneven, mouth_row,
mouth_width, mouth_tilt, mouth_shape, pupil. Missing values keep the studio's face. Old keys eye_row and eye_height
(whole skin pixels) still work.

"check" measures the built .blend, not the intent: eyes from its skin picture, brows and mouth from their meshes. It
fails a pair of faces that differ in fewer than 3 measures by a visible step, a face mirrored so exactly that it reads
as machine-made, one so uneven that it reads as broken, and anything outside data\\cast_rules\\facerules.json.
The owner's own character is only a reference row: it counts for difference and is never faulted.
"""

import argparse
import json
import random
import sys
from pathlib import Path

import numpy as np

from . import cast, paths

GRID = 32                    # texels across the face of the finer skin
# key: (default, lowest, highest)
KEYS = {"eye_top": (16, 12, 20), "eye_h": (8, 4, 8), "eye_w": (8, 5, 8), "eye_gap": (8, 5, 8), "iris": (0.5, 0.35, 0.65),
        "eye_off": (0, -1, 1), "nose_w": (8, 0, 8), "freckles": (0, 0, 1),
        "brow_lift": (0.03, 0.008, 0.08), "brow_thick": (0.045, 0.025, 0.075), "brow_len": (1.15, 0.9, 1.4),
        "brow_tilt": (0.0, -10.0, 10.0), "brow_uneven": (0.0, -0.015, 0.015), "mouth_row": (0.16, 0.13, 0.21),
        "mouth_width": (0.28, 0.18, 0.42), "mouth_tilt": (0.0, -4.0, 4.0), "pupil": (0.36, 0.26, 0.5)}
SHAPES = ("soft", "square")
# the smallest difference an eye notices, per measure (shares of head height or width; degrees)
STEP = {"eye_row": 0.025, "eye_height": 0.025, "eye_width": 0.025, "eye_spacing": 0.025, "brow_gap": 0.012,
        "brow_tilt": 3.0, "brow_thick": 0.009, "brow_length": 0.025, "mouth_row": 0.015, "mouth_width": 0.04,
        "mouth_tilt": 1.5}
DIFFERENT = 3                # two faces differ in at least this many measures
# unevenness between the two sides: at least one of these reaches its floor, none passes its ceiling
UNEVEN = {"eye_uneven": (0.02, 0.045), "brow_uneven": (0.004, 0.03), "brow_tilt_uneven": (1.0, 6.0),
          "mouth_tilt": (0.6, 4.5)}


class FaceGeoError(ValueError):
    pass


def geometry(look) -> dict:
    """The full face geometry of a look: studio defaults, its preset, its own values."""
    own = dict(look.get("face", {}))
    old = cast.face_of(look) if ("preset" in own or "eye_row" in own or "eye_height" in own) else None
    own.pop("preset", None)
    row, tall = own.pop("eye_row", None), own.pop("eye_height", None)
    shape = own.pop("mouth_shape", "soft")
    unknown = set(own) - set(KEYS)
    if unknown:
        raise FaceGeoError(f"unknown face keys: {', '.join(sorted(unknown))}; see python -m bfs.facegeo keys")
    out = {key: spec[0] for key, spec in KEYS.items()}
    if old:
        out["eye_top"], out["eye_h"] = old["eye_row"] * 4, old["eye_height"] * 4
    out.update(own)
    for key, (_, low, high) in KEYS.items():
        if not low <= out[key] <= high:
            raise FaceGeoError(f"face.{key} is {low} to {high}, not {out[key]}")
    if shape not in SHAPES:
        raise FaceGeoError(f"face.mouth_shape is {' or '.join(SHAPES)}")
    out["mouth_shape"] = shape
    return out


def eye_texels(g) -> dict:
    """{side: (u0, v0, u1, v1)} in texels; L is the character's left (the picture's right)."""
    half = g["eye_gap"] / 2
    top = int(g["eye_top"])
    left = (int(round(16 + half)), top, int(round(16 + half)) + int(g["eye_w"]), top + int(g["eye_h"]))
    off = int(g["eye_off"])
    right_end = int(round(16 - half))
    right = (right_end - int(g["eye_w"]), top + off, right_end, top + off + int(g["eye_h"]))
    return {"L": left, "R": right}


def boxes(g) -> dict:
    """The eyes as the face map wants them: shares [left, top, right, bottom]; the iris sits on the inner side."""
    out = {}
    for side, (u0, v0, u1, v1) in eye_texels(g).items():
        iris = max(2, int(round((u1 - u0) * g["iris"])))
        a, b = (u0, u0 + iris) if side == "L" else (u1 - iris, u1)
        out[side] = {"box": [u0 / GRID, v0 / GRID, u1 / GRID, v1 / GRID],
                     "iris_box": [a / GRID, v0 / GRID, b / GRID, v1 / GRID]}
    return out


def paint_eyes(fine, look, g=None):
    """The finer skin with this look's eyes and nose painted on the face, and the mask of the eye texels. `fine` is
    the finer skin painted without eyes (cast.paint(look, eyes=False) made finer)."""
    g = g or geometry(look)
    k = fine.shape[0] // 64
    if k != 4:
        raise FaceGeoError("faces are painted on the 4x skin (256 x 256)")
    out = fine.copy()
    mask = np.zeros(fine.shape[:2], bool)
    ox, oy = 8 * k, 8 * k
    tone = np.array(look["skin"], float)
    iris = np.array(look["eyes"]["iris"], float)
    white = np.array(look["eyes"].get("white", [236, 234, 232]), float)

    def put(u0, v0, u1, v1, colour, eye=False):
        out[oy + v0:oy + v1, ox + u0:ox + u1, :3] = np.clip(colour, 0, 255)
        if eye:
            mask[oy + v0:oy + v1, ox + u0:ox + u1] = True

    places, shares = eye_texels(g), boxes(g)
    closed = look["eyes"].get("closed", False)
    for side, (u0, v0, u1, v1) in places.items():
        if closed:                                             # a lid in a little shadow and the line of the lashes
            put(u0, v0, u1, v1, tone * 0.96)
            line = v0 + int(round((v1 - v0) * 0.62))
            put(u0, line, u1, line + 1, tone * 0.38, True)
            put(u0 + 1, line + 1, u1 - 1, line + 2, tone * 0.8)
            continue
        a, b = (round(shares[side]["iris_box"][0] * GRID), round(shares[side]["iris_box"][2] * GRID))
        put(u0, v0, u1, v1, white, True)
        put(u0, v0, u1, v0 + 1, white * 0.86, True)                   # the lid's shadow on the white
        put(a, v0, b, v1, iris, True)
        put(a, v0, b, v0 + max(1, (v1 - v0) // 3), iris * 0.7, True)
    low = max(v1 for _, _, _, v1 in places.values())
    if g["nose_w"]:
        half = g["nose_w"] / 2
        put(int(round(16 - half)), low - 3, int(round(16 + half)), low, tone * 0.9)
    if g["freckles"]:
        rng = random.Random(sum(map(ord, look["name"])))
        for side in (-1, 1):
            for _ in range(7):
                u = int(16 + side * rng.uniform(4, 11))
                v = rng.randrange(low, min(GRID - 6, low + 4))
                put(u, v, u + 1, v + 1, tone * np.array([0.82, 0.72, 0.66]))
    return out, mask


def part_options(g) -> list:
    """The arguments the face-parts builder takes for this geometry."""
    return ["--lift", f"{g['brow_lift']:.4f}", "--brow-thick", f"{g['brow_thick']:.4f}", "--brow-len", f"{g['brow_len']:.3f}",
            "--brow-tilt", f"{g['brow_tilt']:.2f}", "--brow-uneven", f"{g['brow_uneven']:.4f}",
            "--mouth-height", f"{g['mouth_row']:.4f}", "--mouth-width", f"{g['mouth_width']:.4f}",
            "--mouth-tilt", f"{g['mouth_tilt']:.2f}", "--mouth-shape", g["mouth_shape"], "--pupil-size", f"{g['pupil']:.3f}"]


# ------------------------------------------------------------------ measured faces

def features(parts, low, top, half) -> dict:
    """The measures of a built face from the boxes bfs\\blender\\groom_mesh.py (mode face) reports, in metres."""
    height, width = top - low, 2 * half
    eyes = [parts.get("eyeL"), parts.get("eyeR")]
    brows = [parts.get("browL"), parts.get("browR")]
    out = {}
    if all(eyes):
        left, right = eyes
        mid = lambda e: (e[1] + e[3]) / 2
        tall = lambda e: e[3] - e[1]
        wide = lambda e: e[2] - e[0]
        out["eye_row"] = (mid(left) + mid(right) - 2 * low) / 2 / height
        out["eye_height"] = (tall(left) + tall(right)) / 2 / height
        out["eye_width"] = (wide(left) + wide(right)) / 2 / width
        out["eye_spacing"] = (left[0] - right[2]) / width
        out["eye_uneven"] = max(abs(mid(left) - mid(right)), abs(tall(left) - tall(right))) / height
    if all(brows):
        left, right = brows
        out["brow_tilt"] = (left["tilt"] + right["tilt"]) / 2
        out["brow_thick"] = (left["thick"] + right["thick"]) / 2 / height
        out["brow_length"] = (left["length"] + right["length"]) / 2 / width
        out["brow_uneven"] = abs(left["z"] - right["z"]) / height
        out["brow_tilt_uneven"] = abs(left["tilt"] - right["tilt"])
        if all(eyes):
            out["brow_gap"] = sum(b["z"] - b["thick"] / 2 - e[3] for b, e in zip(brows, eyes)) / 2 / height
    if parts.get("mouth"):
        box = parts["mouth"]
        out["mouth_row"] = ((box[1] + box[3]) / 2 - low) / height
        out["mouth_width"] = (box[2] - box[0]) / width
        out["mouth_tilt"] = parts.get("mouth_tilt", 0.0)
    return {k: round(v, 4) for k, v in out.items()}


def difference(a, b) -> list:
    """The measures in which two faces differ by a step the eye sees."""
    return [k for k, step in STEP.items() if k in a and k in b and abs(a[k] - b[k]) >= step - 1e-6]


def evenness(face) -> list:
    """Faults of a face against its own mirror image."""
    found = [(k, abs(face[k])) for k in UNEVEN if k in face]
    if not found:
        return []
    faults = [f"lopsided: {k} {v} is over {UNEVEN[k][1]}" for k, v in found if v > UNEVEN[k][1] + 1e-6]
    if not any(v >= UNEVEN[k][0] - 1e-6 for k, v in found):
        faults.append("mirrored exactly: give one brow, eye or the mouth a small difference between the sides")
    return faults


def compare(faces, reference=()) -> dict:
    """faces: {name: features}. Pairs that look too alike, and faults against the mirror image. Names in `reference`
    take part in the pairs and are never faulted on their own."""
    names = list(faces)
    pairs, faults = [], {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if a in reference and b in reference:
                continue
            differs = difference(faces[a], faces[b])
            pairs.append({"a": a, "b": b, "differs": differs, "ok": len(differs) >= DIFFERENT})
    for name in names:
        if name not in reference:
            faults[name] = evenness(faces[name])
    for p in pairs:
        if not p["ok"]:
            who = p["b"] if p["b"] not in reference else p["a"]
            other = p["a"] if who == p["b"] else p["b"]
            faults[who].append(f"too like {other}: only {len(p['differs'])} measure(s) differ ({', '.join(p['differs']) or 'none'})")
    return {"pairs": pairs, "faults": faults, "passed": not any(faults.values())}


def suggest(name, others, seed=None, tries=400) -> dict:
    """A face block as unlike the given geometries as the limits allow: the best of many random ones."""
    rng = random.Random(seed if seed is not None else sum(map(ord, name)))
    ranges = {"eye_top": (13, 16), "eye_h": (5, 8), "eye_w": (6, 8), "eye_gap": (6, 8), "brow_lift": (0.015, 0.06),
              "brow_thick": (0.03, 0.062), "brow_len": (1.0, 1.32), "brow_tilt": (-7.0, 7.0), "mouth_row": (0.14, 0.19),
              "mouth_width": (0.21, 0.37)}
    size = {"eye_top": 1, "eye_h": 1, "eye_w": 1, "eye_gap": 1, "brow_lift": 0.012, "brow_thick": 0.009, "brow_len": 0.07,
            "brow_tilt": 3.0, "mouth_row": 0.015, "mouth_width": 0.04}
    best, score = None, -1.0
    for _ in range(tries):
        made = {}
        for key, (a, b) in ranges.items():
            made[key] = rng.randrange(a, b + 1) if isinstance(a, int) else round(rng.uniform(a, b), 3)
        if not 0.36 <= 1 - (made["eye_top"] + made["eye_h"] / 2) / GRID <= 0.58:
            continue
        closest = min((sum(abs(made[k] - o[k]) >= size[k] for k in ranges) for o in others), default=len(ranges))
        spread = min((sum(min(2.0, abs(made[k] - o[k]) / size[k]) for k in ranges) for o in others), default=0.0)
        if closest * 100 + spread > score:
            best, score = made, closest * 100 + spread
    best["brow_uneven"] = round(rng.choice((-1, 1)) * rng.uniform(0.005, 0.012), 4)
    best["mouth_tilt"] = round(rng.choice((-1, 1)) * rng.uniform(0.8, 2.5), 1)
    return best


def blocky_look(who) -> bool:
    try:
        return cast.look_of(who).get("style") == "blocky"
    except cast.CastError:
        return False


def sheet(pictures, report, out):
    """The measured faces side by side, each with its name and faults."""
    from PIL import Image, ImageDraw
    size = 420
    cols = min(4, len(pictures))
    rows = (len(pictures) + cols - 1) // cols
    canvas = Image.new("RGB", (cols * size, rows * (size + 54)), (18, 20, 24))
    draw = ImageDraw.Draw(canvas)
    for n, (name, picture) in enumerate(pictures.items()):
        x, y = (n % cols) * size, (n // cols) * (size + 54)
        canvas.paste(Image.open(picture).convert("RGB").resize((size, size)), (x, y))
        bad = report["faults"].get(name, [])
        draw.text((x + 8, y + size + 6), name + ("  ok" if not bad else ""), fill=(120, 240, 160) if not bad else (255, 110, 90))
        for i, fault in enumerate(bad[:2]):
            draw.text((x + 8, y + size + 22 + 14 * i), fault[:66], fill=(255, 110, 90))
    canvas.save(out)


def check(who_list, out, reference=("main:minecraft",)) -> dict:
    from . import blender_run, facecheck, groom
    folder = Path(out).resolve()
    if (paths.repo_root() / "renders").resolve() not in folder.parents or folder.exists():
        raise FaceGeoError("--out is a new folder under renders\\")
    script = Path(__file__).resolve().parent / "blender" / "groom_mesh.py"
    everyone = [*reference, *[w for w in who_list if w not in reference]]
    faces, pictures, rules = {}, {}, {}
    listed = facecheck.rules()
    for who in everyone:
        place = folder / who.replace(":", "-").replace("@", "-")
        result = blender_run.run(script, ["--blend", cast.file_of(who), "--out", place, "--mode", "face"], timeout=900)
        if not result.ok or not (place / "face.json").is_file():
            raise FaceGeoError(f"{who}: Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
        parts = json.loads((place / "face.json").read_text(encoding="utf-8"))
        faces[who] = features(parts, groom.LOW, groom.TOP, groom.HALF)
        pictures[who] = place / "front.png"
        if who not in reference:
            measured = facecheck.built_measures(parts)
            if parts.get("eyes_closed"):
                for key in ("eye_row", "eye_height"):
                    measured.pop(key, None)
            rows = facecheck.judge(measured, listed)
            if blocky_look(who):                 # the studio's blocky proportions are meant: rules are notes there
                rules[who] = ([], [r for r in rows if not r["ok"]])
            else:
                rules[who] = facecheck.split(rows)
    report = compare(faces, reference)
    say = lambda r: f"{r['rule']} {r['value']} is outside {r['min']} to {r['max']}"
    report["notes"] = {}
    for who, (bad, notes) in rules.items():
        report["faults"][who] += [say(r) for r in bad]
        report["notes"][who] = [say(r) for r in notes]
    report["passed"] = not any(report["faults"].values())
    report["faces"] = faces
    sheet(pictures, report, folder / "faces.png")
    (folder / "facegeo.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.facegeo")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("keys")
    s = sub.add_parser("suggest")
    s.add_argument("name")
    c = sub.add_parser("check")
    c.add_argument("who", nargs="+")
    c.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "keys":
            for key, (default, low, high) in KEYS.items():
                print(f"{key:<12} default {default:<6} from {low} to {high}")
            print(f"mouth_shape  {' or '.join(SHAPES)}")
            return 0
        if args.command == "suggest":
            others = [geometry(cast.look_of(p.stem)) for p in cast.LOOKS.glob("*.json") if p.stem != args.name]
            print(json.dumps({"face": suggest(args.name, others)}, indent=1))
            return 0
        report = check(args.who, args.out)
        for name, bad in report["faults"].items():
            print(f"{name:<10} " + ("; ".join(bad) if bad else "different enough and naturally even"))
        weakest = min(report["pairs"], key=lambda p: len(p["differs"]))
        print(f"closest pair: {weakest['a']} and {weakest['b']}, {len(weakest['differs'])} measures apart. Sheet: {args.out}\\faces.png")
        return 0 if report["passed"] else 1
    except (FaceGeoError, cast.CastError, OSError, ValueError, KeyError) as exc:
        print(f"facegeo: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
