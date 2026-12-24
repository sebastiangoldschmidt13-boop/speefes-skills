"""One accuracy check for everything: how near our work is to the reference, and whether it is physically right.

    python -m bfs.accuracy check --take <take.json> --target <match target> --compare <compare folder>
           --real <realcheck report.json> [--layout <layout.json>] [--ref <reference video>] [--body <body report>]
           [--video <our film>] [--out renders\\_checks\\<new>] [--label v28]
    python -m bfs.accuracy history

It gathers every measured area into one 0 to 100 score each: picture (from bfs.match compare), framing, cuts, pose
(body-part positions), facing, position (nothing inside, nothing floating), making (textured, thick objects), objects
(each thing's place, size, light and colour against the reference, with close-up pairs), quality (size, sharpness,
noise), film (black, frozen, silent stretches). An area not measured says so and does not count. Every run is kept, so
the next says nearer or further per area.
"""

import argparse
import json
import math
import sys
import time
from pathlib import Path

from . import fit, match, paths, realcheck, saveguard, take as takes

WEIGHTS = {"picture": 3.0, "objects": 2.0, "pose": 1.5, "framing": 1.5, "position": 2.0, "facing": 0.5, "making": 1.0,
           "cuts": 0.5, "quality": 1.0, "film": 1.0}


class AccuracyError(ValueError):
    pass


def pose_score(report) -> float:
    offs = [row["off"] for row in report["parts"] if row.get("off") is not None]
    if not offs:
        raise AccuracyError("the body report has no picture points")
    return round(sum(match.score(v, 0.15) for v in offs) / len(offs) - 15.0 * len(report.get("inside", [])), 1)


def element_boxes(layout) -> dict:
    """The reference's boxes for the pieces that were annotated with one."""
    return {p["id"]: p["box"] for p in layout.get("pieces", []) if p.get("box") and p["kind"] != "chair"}


def clip_box(box):
    return [max(0.0, box[0]), max(0.0, box[1]), min(1.0, box[2]), min(1.0, box[3])]


def element_check(wanted, seen, ref=None, our=None, geometry=True) -> dict:
    """One object: place and size from the boxes; light, colour and light direction from the same patch of both pictures.
    geometry=False when the annotated box is only part of the object (a person's head)."""
    a = clip_box(wanted)
    row = {"place": None, "size": None, "light": None, "colour": None, "words": []}
    if not geometry:
        pass
    elif seen is None:
        row.update(place=0.0, size=0.0)
        row["words"].append("not in our picture")
    else:
        b = clip_box(seen)
        (ax, ay), (bx, by) = match.centre_of(a), match.centre_of(b)
        away = math.hypot(ax - bx, (ay - by) * 9 / 16)
        wide = max(1e-3, b[2] - b[0]) / max(1e-3, a[2] - a[0])
        tall = max(1e-3, b[3] - b[1]) / max(1e-3, a[3] - a[1])
        row["place"] = match.score(away, 0.2)
        row["size"] = match.score((abs(math.log2(wide)) + abs(math.log2(tall))) / 2, 1.0)
        if away > 0.03:
            row["words"].append(f"move {abs(ax - bx):.2f} {'right' if ax > bx else 'left'}, "
                                f"{abs(ay - by):.2f} {'down' if ay > by else 'up'}")
        if abs(wide - 1) > 0.15 or abs(tall - 1) > 0.15:
            row["words"].append(f"size {wide:.2f}x wide, {tall:.2f}x tall of the reference")
    if ref is not None and our is not None:
        h, w = ref.shape[:2]
        x0, y0, x1, y1 = int(a[0] * w), int(a[1] * h), max(int(a[0] * w) + 4, int(a[2] * w)), max(int(a[1] * h) + 4, int(a[3] * h))
        one, two = match.measure_picture(ref[y0:y1, x0:x1]), match.measure_picture(our[y0:y1, x0:x1])
        row["light"] = match.score(abs(one["mean"] - two["mean"]), 0.25)
        row["colour"] = match.score(math.hypot(one["a"] - two["a"], one["b"] - two["b"]), 30.0)
        stops = math.log2(max(1e-4, one["linear"]) / max(1e-4, two["linear"]))
        if abs(stops) > 0.4:
            row["words"].append(f"{'brighter' if stops > 0 else 'darker'} by {abs(stops):.1f} stops")
        if abs(one["b"] - two["b"]) > 7:
            row["words"].append("warmer" if one["b"] > two["b"] else "cooler")
        side = lambda m: sum(m["light_grid"][i] for i in (2, 3, 6, 7, 10, 11)) - sum(m["light_grid"][i] for i in (0, 1, 4, 5, 8, 9))
        if abs(side(one) - side(two)) > 0.35:
            row["words"].append(f"light should come more from the {'right' if side(one) > side(two) else 'left'}")
    values = [v for v in (row["place"], row["size"], row["light"], row["colour"]) if v is not None]
    row["score"] = round(sum(values) / len(values), 1) if values else None
    return row


def objects_check(layout, real, compare_dir=None, ref_video=None, target=None, out=None) -> dict:
    """Every annotated object against the reference at the compared frame nearest the layout's reading moment."""
    wanted = element_boxes(layout)
    frames = sorted(int(f) for f in real["boxes"])
    if not wanted or not frames:
        raise AccuracyError("no annotated objects or no checked frames")
    frame = frames[len(frames) // 2]
    ref = our = None
    if ref_video and compare_dir:
        fps, film = match.decode(ref_video, tuple(target["size"]))
        stills = sorted(Path(compare_dir, "graded").glob("frame_*.jpg"))
        if stills:
            nearest = min(stills, key=lambda p: abs(int(p.stem.split("_")[1]) - frame))
            frame_number = int(nearest.stem.split("_")[1])
            our = match.fit(match.read_picture(nearest), tuple(target["size"]))
            ref = film[min(len(film) - 1, int(round((frame_number - 1) / 30.0 * fps)))]
            frame = min(frames, key=lambda f: abs(f - frame_number))
    seen = real["boxes"][str(frame)]
    heads = {p["id"] for p in layout.get("pieces", []) if p["kind"] == "avatar"}
    rows = {name: element_check(box, seen.get(name), ref, our, name not in heads) for name, box in wanted.items()}
    if out is not None and ref is not None:
        lines = []
        for name, row in sorted(rows.items(), key=lambda kv: kv[1]["score"] or 0):
            a = clip_box(wanted[name])
            h, w = ref.shape[:2]
            cut = lambda p: match.fit(p[int(a[1] * h):max(int(a[1] * h) + 8, int(a[3] * h)),
                                        int(a[0] * w):max(int(a[0] * w) + 8, int(a[2] * w))], (240, 150))
            left = match.label(cut(ref).copy(), f"{name}  reference", scale=0.4)
            right = match.label(cut(our).copy(), f"ours {row['score']:.0f}", scale=0.4)
            lines.append([left, right])
        match.sheet(lines, Path(out) / "objects.jpg")
    scores = [r["score"] for r in rows.values() if r["score"] is not None]
    return {"score": round(sum(scores) / len(scores), 1), "frame": frame, "rows": rows}


def quality_check(compare_dir, ref_video=None, video=None, size=None) -> dict:
    """Sharpness and noise of our stills against the reference's, and the film's own size."""
    import cv2
    import numpy as np
    stills = sorted(p for p in Path(compare_dir, "graded").glob("frame_*.jpg"))
    if not stills:
        raise AccuracyError("no graded stills in the compare folder")
    ours = [match.read_picture(p) for p in stills]
    full = ours[0].shape[1], ours[0].shape[0]

    def facts(picture):
        grey = cv2.cvtColor(cv2.resize(picture, (960, 540), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY).astype(np.float32)
        sharp = float(cv2.Laplacian(grey, cv2.CV_32F).var())
        high = grey - cv2.medianBlur(grey, 3)
        flat = cv2.Sobel(cv2.GaussianBlur(grey, (5, 5), 0), cv2.CV_32F, 1, 1)
        quiet = np.abs(flat) < np.percentile(np.abs(flat), 40)
        return sharp, float(np.median(np.abs(high[quiet])))

    mine = [facts(p) for p in ours]
    sharp, noise = (float(np.median([m[i] for m in mine])) for i in (0, 1))
    notes, parts = [], [100.0 if full[0] >= 1920 and full[1] >= 1080 else match.score(1 - full[0] / 1920, 0.7)]
    if full[0] < 1920:
        notes.append(f"stills are {full[0]}x{full[1]}, a film should be 1920x1080")
    if ref_video:
        fps, film = match.decode(ref_video, (960, 540))
        theirs = [facts(film[min(len(film) - 1, int(i))]) for i in np.linspace(0, min(len(film) - 1, fps * 3), 8)]
        ref_sharp, ref_noise = (float(np.median([m[i] for m in theirs])) for i in (0, 1))
        parts.append(match.score(max(0.0, math.log2(max(1e-3, ref_sharp) / max(1e-3, sharp))), 2.0))
        parts.append(match.score(max(0.0, noise - max(ref_noise, 0.6)), 3.0))
        if sharp < ref_sharp * 0.7:
            notes.append(f"softer than the reference (sharpness {sharp:.0f} against {ref_sharp:.0f})")
        if noise > max(ref_noise, 0.6) * 1.8:
            notes.append(f"noisier than the reference ({noise:.1f} against {ref_noise:.1f}): more samples or denoise")
    return {"score": round(sum(parts) / len(parts), 1), "size": list(full), "sharpness": round(sharp, 1),
            "noise": round(noise, 2), "notes": notes}


def overall(areas) -> float:
    used = {k: v for k, v in areas.items() if v is not None}
    total = sum(WEIGHTS[k] for k in used)
    return round(sum(WEIGHTS[k] * used[k] for k in used) / total, 1) if total else 0.0


def ledger() -> Path:
    return paths.repo_root() / "projects" / "_match" / "accuracy_history.jsonl"


def since(before, now) -> list:
    out = []
    for key, value in now["areas"].items():
        old = before["areas"].get(key)
        if value is not None and old is not None and abs(value - old) >= 1:
            out.append(f"{key}: {old:.0f} -> {value:.0f} ({'nearer' if value > old else 'further'})")
    if abs(now["overall"] - before["overall"]) >= 0.5:
        out.insert(0, f"overall: {before['overall']} -> {now['overall']} ({'nearer' if now['overall'] > before['overall'] else 'further'})")
    return out


def check(args) -> dict:
    read = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
    spec = takes.load(args.take)
    target = match.load_target(args.target)
    areas = {k: None for k in WEIGHTS}
    notes = {}
    report_file = takes.names(spec)["report"]
    build = read(report_file) if report_file.is_file() else None
    if args.compare:
        compared = read(Path(args.compare) / "report.json")
        areas["picture"] = compared["pictures"]
        notes["picture"] = compared["fixes"][:8]
    if build:
        framed = match.framing(target, spec, build)
        areas["framing"], areas["cuts"] = framed["framing"], framed["cuts"]["score"]
        notes["framing"] = [w for w in framed["fixes"] if "take is" not in w][:6]
        faced = fit.facing_report(spec, build, target)
        noted = [s for s in target["shots"] if any(k in s for k in ("turn", "looks", "moves"))]
        areas["facing"] = max(0.0, 100.0 - 25.0 * len(faced["faults"])) if noted else None      # nothing noted, no score
        notes["facing"] = faced["faults"] or [f"shot {s['shot']}: faces {s['turn_deg']} ({s['side']}), looks {s['looks']}, moves {s['moves']}"
                                              for s in faced["shots"][:4]]
    if args.real:
        real = read(args.real)
        marks = realcheck.scores(real)
        areas["position"], areas["making"] = marks["position"], marks["making"]
        notes["position"], notes["making"] = realcheck.physics(real), realcheck.making(real)
        if args.layout:
            seen = objects_check(read(args.layout), real, args.compare, args.ref, target, args.folder)
            areas["objects"] = seen["score"]
            notes["objects"] = [f"{name} ({'not seen' if row['score'] is None else round(row['score'])}): "
                                f"{'; '.join(row['words'])}" for name, row in
                                sorted(seen["rows"].items(),                   # a piece out of view has no score: last
                                       key=lambda kv: 101.0 if kv[1]["score"] is None else kv[1]["score"])
                                if row["words"]][:10]
    if args.body:
        body = read(args.body)
        areas["pose"] = pose_score(body)
        notes["pose"] = [f"{r['part']} off {r['off'] * 100:.0f}% of the picture" for r in
                         sorted((r for r in body["parts"] if r.get("off") is not None), key=lambda r: -r["off"])[:4]]
    if args.compare:
        graded = quality_check(args.compare, args.ref)
        areas["quality"] = graded["score"]
        notes["quality"] = graded["notes"]
    if args.video:
        from . import nogap
        facts = nogap.film_facts(args.video)
        allowed = nogap.allowed_from(target)
        allowed.pop("seconds", None)
        faults = nogap.judge_film(facts, allowed)
        areas["film"] = max(0.0, 100.0 - 20.0 * len(faults))
        notes["film"] = faults
    return {"label": args.label, "take": str(args.take), "areas": areas, "overall": overall(areas), "notes": notes,
            "not_measured": [k for k, v in areas.items() if v is None]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.accuracy")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--take", required=True)
    c.add_argument("--target", required=True)
    for flag in ("--compare", "--real", "--layout", "--ref", "--body", "--video", "--out"):
        c.add_argument(flag)
    c.add_argument("--label", default="")
    sub.add_parser("history")
    args = ap.parse_args(argv)
    try:
        if args.command == "history":
            entries = match.past(ledger())
            for e in entries:
                print(f"{e['when']}  {e['label']:<12} overall {e['overall']:>5}  "
                      + "  ".join(f"{k} {v:.0f}" for k, v in e["areas"].items() if v is not None))
            print(f"{len(entries)} checks")
            return 0
        args.folder = match.output_folder(args.out) if args.out else None
        result = check(args)
        before = match.past(ledger())
        print(f"OVERALL {result['overall']} of 100")
        for key, value in sorted(result["areas"].items(), key=lambda kv: (kv[1] is None, kv[1] or 0)):
            print(f"  {key:<9} {'not measured' if value is None else f'{value:5.1f}'}")
            for words in result["notes"].get(key, [])[:6]:
                print(f"      - {words}")
        if before:
            for words in since(before[-1], result):
                print("  since last:", words)
        if args.folder:
            (args.folder / "accuracy.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
        match.remember(ledger(), {"when": time.strftime("%Y-%m-%d %H:%M"), "label": result["label"], "take": result["take"],
                                  "areas": result["areas"], "overall": result["overall"]})
        return 0 if result["overall"] >= match.SHOW["near"] and not result["notes"].get("position") else 1
    except (AccuracyError, match.MatchError, takes.TakeError, realcheck.RealError, saveguard.SaveGuardError, OSError,
            ValueError, KeyError) as exc:
        print(f"accuracy: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
