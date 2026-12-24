"""Face and hair proportions of a cast look, measured against the researched rules (data\\cast_rules\\facerules.json).

    python -m bfs.facecheck rules                                 every rule, its range and how sure it is
    python -m bfs.facecheck check <look> [...] [--out projects\\<...>.json]

Measured from the look and the voxel hair plan, in shares of the head's height or width: eye height, row, width and
spacing, forehead, mouth, fringe bottom and how much of the forehead it covers, hair volume on top, sides and back,
spike length and left-right difference. A rule marked "your judgement" is a studio guess, not a fact: it is listed as
a note and never fails the check; the picture and the owner decide.
"""

import argparse
import json
import sys
from pathlib import Path

from . import cast, groom, saveguard

RULES = Path(__file__).resolve().parents[1] / "data" / "cast_rules" / "facerules.json"


class FaceError(ValueError):
    pass


def rules(path=RULES) -> list:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "bs.facerules.v1" or not data.get("rules"):
        raise FaceError("face rules: schema must be bs.facerules.v1 with rules")
    return data["rules"]


def hair_measures(made) -> dict:
    """Shares of the head (height from chin to crown, width) the strand hair takes, from groom.hairs."""
    if not made:
        return {}
    height, width = groom.TOP - groom.LOW, 2 * groom.HALF
    points = [p for h in made for p in h["points"]]
    front = [p for p in points if p[1] < -groom.HALF and abs(p[0]) < 0.2]
    low = min((p[2] for p in front), default=groom.TOP)
    band_low = groom.TOP - height * 3 / 8
    cells = {(int((p[0] + groom.HALF) / (width / 16)), int((p[2] - band_low) / (height * 3 / 8 / 6)))
             for p in front if p[2] >= band_low and p[2] < groom.TOP}
    ordered = sorted(p[2] for p in points)
    robust_top = ordered[int(len(ordered) * 0.995)]
    left = sorted(-p[0] for p in points)[int(len(points) * 0.995)] - groom.HALF
    right = sorted(p[0] for p in points)[int(len(points) * 0.995)] - groom.HALF
    tail = [p[1] for h in made if h["lock"] < 0 or h["points"][-1][2] > 1.4 for p in h["points"]]
    back = sorted(tail)[int(len(tail) * 0.98)] - groom.HALF
    return {"fringe_bottom_above_eyes": (low - groom.LOW) / height,
            "fringe_forehead_coverage": min(1.0, len([c for c in cells if 0 <= c[0] < 16]) / (16 * 6)),
            "hair_top_volume": (robust_top - groom.TOP) / height,
            "hair_spike_length": (ordered[-1] - groom.TOP) / height,
            "side_volume": max(left, right) / width, "back_volume": back / width,
            "hair_side_asymmetry": abs(left - right) / width}


def voxel_measures(cells) -> dict:
    """The same for voxel hair."""
    if not cells:
        return {}
    height, width = groom.TOP - groom.LOW, 2 * groom.HALF
    spots = {c: groom.centre_of(c) for c in cells}
    half = groom.CELL / 2
    front = [c for c in cells if c[1] < 0 and 0 <= c[0] < 16]
    low = min((spots[c][2] - half for c in front), default=groom.TOP)
    top_rows = range(int(round(15 * 5 / 8)), 15)                        # the voxel rows of the top three face rows
    covered = {(c[0], c[2]) for c in front if c[2] in top_rows}
    crown = [spots[c][2] + half for c, v in cells.items() if v[0] is None or v[0][0] != "t"]
    tallest = max(spots[c][2] + half for c in cells)
    left = max(-spots[c][0] + half for c in cells) - groom.HALF
    right = max(spots[c][0] + half for c in cells) - groom.HALF
    back = max(spots[c][1] + half for c, v in cells.items() if v[0] is None or v[0][0] not in ("p", "t")) - groom.HALF
    return {"fringe_bottom_above_eyes": (low - groom.LOW) / height,
            "fringe_forehead_coverage": len(covered) / (16 * len(top_rows)),
            "hair_top_volume": (max(crown) - groom.TOP) / height,
            "hair_spike_length": (tallest - groom.TOP) / height,
            "side_volume": max(left, right) / width, "back_volume": back / width,
            "hair_side_asymmetry": abs(left - right) / width}


def face_measures(look) -> dict:
    """The same measures from the look's intended geometry (check); "measure" reads them from the built file."""
    from . import facegeo
    g = facegeo.geometry(look)
    top, tall = g["eye_top"] / 32, g["eye_h"] / 32
    out = {"hairline": 1.0 - 0.5 / 8, "forehead_height": top - g["brow_lift"] - g["brow_thick"] - 0.0625,
           "eye_row": 1.0 - (top + tall / 2), "eye_height": tall, "eye_width": g["eye_w"] / 32,
           "eye_spacing": g["eye_gap"] / 32, "brow_gap": g["brow_lift"], "mouth_row": g["mouth_row"]}
    if look["eyes"].get("closed"):
        del out["eye_row"], out["eye_height"]
    return out


def judge(measures, listed) -> list:
    rows = []
    for r in listed:
        if r["id"] not in measures:
            continue
        value = round(measures[r["id"]], 3)
        ok = r["min"] - 1e-6 <= value <= r["max"] + 1e-6
        rows.append({"rule": r["id"], "value": value, "min": r["min"], "max": r["max"], "ok": ok, "sure": r["confidence"]})
    return rows


def split(rows) -> tuple:
    """(faults, notes): a rule the studio only guessed ("your judgement") is a note for the eye, never a failure."""
    out = [r for r in rows if not r["ok"]]
    return [r for r in out if r["sure"] != "your judgement"], [r for r in out if r["sure"] == "your judgement"]


def check(name, listed=None) -> dict:
    look = cast.look_of(name)
    style = look["hair"]["style"]
    measures = face_measures(look)
    blocky = look.get("style") == "blocky"
    if style != "none" and not blocky:
        measures.update(hair_measures(groom.hairs(style, density=0.25, hair=look["hair"])[0]))
    rows = judge(measures, listed or rules())
    faults, notes = split(rows)
    if blocky:                              # the blocky proportions are meant: every rule is a note there
        faults, notes = [], faults + notes
    return {"look": look["name"], "hair": style, "rows": rows, "faults": faults, "notes": notes}


def built_measures(parts, low=groom.LOW, top=groom.TOP, half=groom.HALF) -> dict:
    """Shares of the head measured on a built character: parts holds boxes [x0, z0, x1, z1] in metres for eyeL, eyeR,
    brows, mouth and the lowest fringe point over the face (fringe_z)."""
    height, width = top - low, 2 * half
    share = lambda z: (z - low) / height
    eyes = [parts[k] for k in ("eyeL", "eyeR") if k in parts]
    out = {}
    if eyes:
        out["eye_row"] = sum(share((e[1] + e[3]) / 2) for e in eyes) / len(eyes)
        out["eye_height"] = sum((e[3] - e[1]) / height for e in eyes) / len(eyes)
        out["eye_width"] = sum((e[2] - e[0]) / width for e in eyes) / len(eyes)
    if len(eyes) == 2:
        left, right = sorted(eyes, key=lambda e: e[0])
        out["eye_spacing"] = (right[0] - left[2]) / width
        out["eye_symmetry"] = abs((left[0] + left[2]) / 2 + (right[0] + right[2]) / 2) / width
    if "brows" in parts and eyes:
        out["brow_gap"] = share(parts["brows"][1]) - share(max(e[3] for e in eyes))
        out["forehead_height"] = out["hairline"] - share(parts["brows"][3]) if "hairline" in out else 0.9375 - share(parts["brows"][3])
    if "mouth" in parts:
        out["mouth_row"] = share((parts["mouth"][1] + parts["mouth"][3]) / 2)
    if parts.get("fringe_z") is not None:
        out["fringe_bottom_above_eyes"] = share(parts["fringe_z"])
        if "brows" in parts:
            out["visible_forehead"] = max(0.0, share(parts["fringe_z"]) - share(parts["brows"][3]))
    return out


def annotate(picture, parts, measures, rows, out, scale=0.8, middle=1.58):
    """The front view with lines at the measured heights, red where a rule fails."""
    from PIL import Image, ImageDraw
    image = Image.open(picture).convert("RGB")
    draw = ImageDraw.Draw(image)
    size = image.width
    y = lambda z: size / 2 - (z - middle) / scale * size
    x = lambda v: size / 2 + v / scale * size
    bad = {r["rule"] for r in rows if not r["ok"]}
    lines = [("crown", groom.TOP, None), ("chin", groom.LOW, None)]
    if "brows" in parts:
        lines.append(("brow", parts["brows"][3], "forehead_height"))
    if "eyeL" in parts:
        lines.append(("eye line", (parts["eyeL"][1] + parts["eyeL"][3]) / 2, "eye_row"))
    if "mouth" in parts:
        lines.append(("mouth", (parts["mouth"][1] + parts["mouth"][3]) / 2, "mouth_row"))
    if parts.get("fringe_z") is not None:
        lines.append(("fringe", parts["fringe_z"], "fringe_bottom_above_eyes"))
    for label, z, rule in lines:
        colour = (255, 80, 70) if rule in bad else (90, 240, 150) if rule else (230, 230, 120)
        draw.line((x(-0.3), y(z), x(0.3), y(z)), fill=colour, width=2)
        value = f" {measures[rule]:.2f}" if rule in measures else ""
        draw.text((x(0.31), y(z) - 6), label + value, fill=colour)
    for key in ("eyeL", "eyeR", "brows", "mouth"):
        if key in parts:
            b = parts[key]
            draw.rectangle((x(b[0]), y(b[3]), x(b[2]), y(b[1])), outline=(120, 200, 255), width=2)
    image.save(out)
    return out


def measure(who, out) -> dict:
    """Measure a built character's face and draw it. `out` is a new folder under renders."""
    from . import blender_run, paths
    folder = Path(out).resolve()
    if (paths.repo_root() / "renders").resolve() not in folder.parents or folder.exists():
        raise FaceError("--out is a new folder under renders\\")
    script = Path(__file__).resolve().parent / "blender" / "groom_mesh.py"
    result = blender_run.run(script, ["--blend", cast.file_of(who), "--out", folder, "--mode", "face"], timeout=900)
    if not result.ok or not (folder / "face.json").is_file():
        raise FaceError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    parts = json.loads((folder / "face.json").read_text(encoding="utf-8"))
    got = built_measures(parts)
    rows = judge(got, rules())
    if got.get("eye_symmetry", 0.0) > 0.02:
        rows.append({"rule": "eye_symmetry", "value": round(got["eye_symmetry"], 3), "min": 0.0, "max": 0.02, "ok": False, "sure": "studio"})
    annotate(folder / "front.png", parts, got, rows, folder / "face_measured.png")
    faults, notes = split(rows)
    report = {"character": str(who), "measures": {k: round(v, 3) for k, v in got.items()}, "rows": rows,
              "faults": faults, "notes": notes, "picture": str(folder / "face_measured.png")}
    (folder / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.facecheck")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("rules")
    c = sub.add_parser("check")
    c.add_argument("look", nargs="+")
    c.add_argument("--out")
    m = sub.add_parser("measure")
    m.add_argument("character")
    m.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        listed = rules()
        if args.command == "rules":
            for r in listed:
                print(f"{r['id']:<28} {r['min']:<6} to {r['max']:<6} {r['confidence']:<18} {r['what']}")
            return 0
        if args.command == "measure":
            report = measure(args.character, args.out)
            print(json.dumps(report, indent=1))
            return 1 if report["faults"] else 0
        reports = [check(name, listed) for name in args.look]
        if args.out:
            saveguard.prepare_write(args.out).write_text(json.dumps(reports, indent=1), encoding="utf-8")
        for report in reports:
            say = lambda rows: ", ".join(f"{r['rule']} {r['value']} (want {r['min']}-{r['max']})" for r in rows)
            print(f"{report['look']:<10} {report['hair']:<9} {say(report['faults']) or 'sourced rules in range'}")
            if report["notes"]:
                print(f"{'':<10} note (not a failure): {say(report['notes'])}")
        return 1 if any(r["faults"] for r in reports) else 0
    except (FaceError, cast.CastError, groom.GroomError, saveguard.SaveGuardError, OSError, ValueError, KeyError) as exc:
        print(f"facecheck: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
