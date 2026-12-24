"""Verification packs: side-by-side close-ups of every object and character with a checklist, for a second pair of
eyes (a verifier agent or a person), and one report from their answers.

    python -m bfs.verify pack --ours <video|picture> --reference <video|picture> --job <things job.json> --out renders\\_checks\\<new>
           [--times 1.0,1.5,2.0] [--our-offset s] [--spoil]
    python -m bfs.verify gather --pack <pack folder>

The things job is an angles job (bs.angles-job.v1: each thing's front quad or head box, picture shares) or
{"things": {name: {"box": [x0,y0,x1,y1]}}}. For each thing the pack holds <name>.png: one row per time, reference left,
ours right (our video's own time is the reference time minus --our-offset). Give the shot's start, middle and end so
sliding and popping can be seen. The verifier answers every question in the thing's verdict file: "pass", "fail" or
"not sure", each with what was seen. "gather" lists every fail, doubt, unanswered question and missing verdict:
nothing missing counts as passed, and a pass without saying what was seen is not an answer.

--spoil makes a known-bad pack (ours darkened, shifted and blurred) to test a verifier before trusting it: "gather"
then says whether the faults were caught. A verifier never judges work it built.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import paths, review, saveguard, style

QUESTIONS = {
    "shape": "Same kind of object, same shape and proportions?",
    "angle": "Turned and tilted the same way (which faces show, which edges lean)?",
    "place": "Same place and size in the picture?",
    "surface": "Texture, material and small details present (and a screen shows content like the reference's)?",
    "light": "Lit alike: bright side, dark side, colour of the light, glow, shadows?",
    "blur_fog": "Focus, blur and haze alike?",
    "clean": "No gaps, seams, flat stand-ins, floating, clipping or stretched parts?",
    "steady": "Down the rows (start, middle, end): does it stay put and move only as the reference moves (no sliding, "
              "popping or drifting)? With one row only, answer 'not sure'.",
    "handmade": "Looks deliberately made and consistent, not like a generic or AI-made picture?",
    "our_own": "Our own design: no copied characters, symbols, numbers or written text from the reference?",
}
SPOILED = ("light", "place", "blur_fog")      # what --spoil damages, so what a good verifier must fail


class VerifyError(ValueError):
    pass


def box_of(thing) -> list:
    """The picture box of a thing from a box, a head box or a front quad."""
    if "box" in thing:
        return list(thing["box"])
    points = list(thing.get("front", [])) + list(thing.get("side", []))
    if points:
        return [min(p[0] for p in points), min(p[1] for p in points), max(p[0] for p in points), max(p[1] for p in points)]
    if "head" in thing:
        return list(thing["head"])
    raise VerifyError("a thing needs box, front or head")


def padded(box, pad=0.35) -> list:
    w, h = box[2] - box[0], box[3] - box[1]
    return [max(0.0, box[0] - w * pad), max(0.0, box[1] - h * pad), min(1.0, box[2] + w * pad), min(1.0, box[3] + h * pad)]


def numbers(ref_crop, our_crop) -> dict:
    a, b = style.features(ref_crop), style.features(our_crop)
    return {key: [round(a[key], 3), round(b[key], 3)] for key in ("brightness", "contrast", "colour", "warmth", "focus", "haze")}


def crop(picture, box):
    h, w = picture.shape[:2]
    return picture[int(box[1] * h): max(int(box[1] * h) + 8, int(box[3] * h)), int(box[0] * w): max(int(box[0] * w) + 8, int(box[2] * w))]


def frames_at(path, times) -> list:
    """The pictures of a film at the given seconds; a still picture is itself, once."""
    path = Path(path)
    if path.suffix.lower() in style.PICTURE:
        return [review.read_picture(path)]
    from . import qa_video
    fps = qa_video.info(path)["fps"]
    wanted = [int(round(t * fps)) for t in times]
    if min(wanted) < 0:
        raise VerifyError(f"{path}: a time before the film starts ({min(times):.2f} s)")
    got = {}
    for i, picture in enumerate(review.decode(path, (1920, 1080))):
        if i in wanted:
            got[i] = picture.copy()
        if i >= max(wanted):
            break
    lost = [t for t, i in zip(times, wanted) if i not in got]
    if lost:
        raise VerifyError(f"{path} has no frame at {lost[0]:.2f} s")
    return [got[i] for i in wanted]


def spoil(picture):
    """A deliberately bad picture: darker, moved sideways and blurred."""
    import cv2
    out = (picture.astype(np.float32) * 0.45).astype(np.uint8)
    out = np.roll(out, picture.shape[1] // 8, axis=1)
    return cv2.GaussianBlur(out, (0, 0), 6)


def sheet(pairs, labels, width, height):
    """Rows of reference | ours."""
    from PIL import Image, ImageDraw
    page = Image.new("RGB", (width * 2 + 16, (height + 24) * len(pairs)), (38, 38, 44))
    draw = ImageDraw.Draw(page)
    for row, (pair, label) in enumerate(zip(pairs, labels)):
        top = row * (height + 24)
        for k, part in enumerate(pair):
            page.paste(Image.fromarray(np.ascontiguousarray(part)).resize((width, height), Image.LANCZOS), (k * (width + 16), top + 24))
        draw.text((6, top + 6), label, fill=(255, 255, 255))
    return page


def pack(ours, reference, job, out, times=None, our_offset=0.0, spoiled=False) -> dict:
    folder = Path(out).resolve()
    if (paths.repo_root() / "renders").resolve() not in folder.parents or folder.exists():
        raise VerifyError("--out is a new folder under renders\\")
    things = job.get("things")
    if not things:
        raise VerifyError("the job names no things")
    times = list(times or [job.get("time", 0.0)])
    ref = frames_at(reference, times)
    our_times = [t - our_offset for t in times]
    mine = frames_at(ours, our_times)
    rows = min(len(ref), len(mine))
    ref, mine, times = ref[:rows], mine[:rows], times[:rows]
    if spoiled:
        mine = [spoil(p) for p in mine]
    folder.mkdir(parents=True)
    labels = [f"reference {t:.2f} s (left)   ours (right)" for t in times]
    listed = {}
    for name, thing in things.items():
        box = padded(box_of(thing))
        pairs = [(crop(a, box), crop(b, box)) for a, b in zip(ref, mine)]
        zoom = min(900 / pairs[0][0].shape[1], (700 if rows == 1 else 420) / pairs[0][0].shape[0])
        width, height = max(64, int(pairs[0][0].shape[1] * zoom)), max(64, int(pairs[0][0].shape[0] * zoom))
        sheet(pairs, [f"{name}: {label}" for label in labels], width, height).save(folder / f"{name}.png")
        middle = rows // 2
        listed[name] = {"sheet": f"{name}.png", "box": [round(v, 4) for v in box],
                        "numbers": numbers(*pairs[middle]), "answer_file": f"verdict_{name}.json"}
    sheet(list(zip(ref, mine)), labels, 960, 540).save(folder / "whole.png")
    manifest = {"schema": "bs.verify-pack.v1", "ours": str(ours), "reference": str(reference), "times": times,
                "our_offset": our_offset, "things": listed, "questions": QUESTIONS,
                "answer_format": {key: {"answer": "pass|fail|not sure", "what": "what you saw, with where"} for key in QUESTIONS}}
    if spoiled:
        manifest["expected_fails"] = list(SPOILED)
    (folder / "pack.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def gather(folder) -> dict:
    folder = Path(folder)
    manifest = json.loads((folder / "pack.json").read_text(encoding="utf-8"))
    fails, unsure, missing, failed_keys = [], [], [], {}
    for name, entry in manifest["things"].items():
        path = folder / entry["answer_file"]
        failed_keys[name] = set()
        if not path.is_file():
            missing.append(f"{name}: no verdict")
            continue
        try:
            answers = json.loads(path.read_text(encoding="utf-8-sig"))
        except ValueError as exc:
            missing.append(f"{name}: no verdict (the file is not readable: {exc})")
            continue
        for key in manifest["questions"]:
            got = answers.get(key) if isinstance(answers.get(key), dict) else {}
            answer = str(got.get("answer", "")).strip().lower()
            what = str(got.get("what", "")).strip()
            line = f"{name} / {key}: {what}".rstrip(": ")
            if answer == "fail":
                fails.append(line)
                failed_keys[name].add(key)
            elif answer == "not sure":
                unsure.append(line)
            elif answer != "pass":
                missing.append(f"{name} / {key}: not answered")
            elif not what:
                missing.append(f"{name} / {key}: passed without saying what was seen")
    out = {"things": len(manifest["things"]), "times": manifest.get("times", []), "fails": fails, "not_sure": unsure,
           "missing": missing, "passed": not fails and not missing and not unsure}
    if manifest.get("expected_fails"):
        expected = set(manifest["expected_fails"])
        caught = {name: sorted(keys & expected) for name, keys in failed_keys.items()}
        out["calibration"] = {"expected": sorted(expected), "caught": caught,
                              "trusted": all(len(c) >= 2 for c in caught.values())}
        out["passed"] = False
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.verify")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pack")
    p.add_argument("--ours", required=True)
    p.add_argument("--reference", required=True)
    p.add_argument("--job", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--times", help="reference seconds, such as 1.0,1.5,2.0 (the shot's start, middle and end)")
    p.add_argument("--our-offset", type=float, default=0.0, help="our video starts this many reference seconds in")
    p.add_argument("--spoil", action="store_true", help="a known-bad pack, to test a verifier")
    g = sub.add_parser("gather")
    g.add_argument("--pack", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "pack":
            times = [float(v) for v in args.times.split(",")] if args.times else None
            made = pack(args.ours, args.reference, json.loads(Path(args.job).read_text(encoding="utf-8")), args.out,
                        times, args.our_offset, args.spoil)
            print(json.dumps({"pack": args.out, "things": list(made["things"]), "times": made["times"]}))
            return 0
        got = gather(args.pack)
        print(json.dumps(got, indent=1))
        if "calibration" in got:
            return 0 if got["calibration"]["trusted"] else 1
        return 0 if got["passed"] else 1
    except (VerifyError, review.ReviewError, saveguard.SaveGuardError, OSError, ValueError, KeyError) as exc:
        print(f"verify: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
