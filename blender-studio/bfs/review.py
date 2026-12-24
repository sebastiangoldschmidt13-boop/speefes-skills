"""Review a rendered video for anything that makes it look broken or cheap: render bugs, glitches, camera bugs, encode
and sound faults, and how it measures against a reference.

    python -m bfs.review film --video <mp4> [--take <take.json>] [--frames <rendered frames folder>]
           [--reference <video>] [--out renders\\_checks\\<new folder>] [--no-scene]

With the take it knows what is meant: cuts, lightning and camera moves from the take are not called glitches, the
camera path is judged, and Blender (bfs\\blender\\review_camera.py) checks focus, near blockers, a hidden face and
missing textures in the built scene. With the rendered frames, render bugs are looked for before the encode hides
them. Severity: "bug" is broken, "quality" looks less high-end, "note" wants a human look. The numbers are starting
limits; the tool does not judge taste, acting or story.
"""

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

from . import deliver, paths, qa_video, saveguard, take as takes

SEVERITY = ("bug", "quality", "note")
SMALL = (480, 270)                       # the size used for everything that compares frames with each other
SCRIPT = Path(__file__).resolve().parent / "blender" / "review_camera.py"
LIMITS = {
    "black_mean": 4.0, "black_p99": 14.0,
    "blown_share": 0.02, "blown_in_flash": 0.20, "crushed_share": 0.35, "magenta_share": 0.0005,
    "firefly_step": 60.0, "firefly_level": 140.0, "firefly_pixels": 6, "fireflies_bug": 3,
    "noise_sigma": 3.2, "banding_share": 0.45, "banding_area": 0.08,
    "pop_step": 3.0, "pop_ratio": 3.0, "block_step": 14.0, "flicker_step": 2.0,
    "same_frame": 0.12, "moving": 0.6, "soft_drop": 0.6, "blocky_ratio": 1.18,
    "jitter_m": 0.002, "lens_step_mm": 2.0, "fstop_step": 0.5,
    "focus_blur_px": 4.0, "head_small": 0.05, "blocked_share": 0.12, "hidden_face": 0.30, "near_m": 0.12,
    "jump_angle_deg": 30.0, "short_shot_s": 0.5, "flat_contrast": 70.0, "bit_per_pixel": 0.07,
}


class ReviewError(ValueError):
    pass


def finding(area, severity, what, frames=(), value=None, spot=None) -> dict:
    return {"area": area, "severity": severity, "what": what, "frames": [int(f) for f in frames], "value": value,
            "spot": spot}


def spans(frames) -> str:
    """1,2,3,7 -> "1-3, 7"."""
    out, run = [], []
    for f in sorted(set(frames)):
        if run and f == run[-1] + 1:
            run.append(f)
            continue
        if run:
            out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
        run = [f]
    if run:
        out.append(f"{run[0]}-{run[-1]}" if len(run) > 1 else str(run[0]))
    return ", ".join(out)


# ---- one picture ----------------------------------------------------------------------------------

def luma(picture) -> np.ndarray:
    p = picture.astype(np.float32)
    return 0.299 * p[..., 0] + 0.587 * p[..., 1] + 0.114 * p[..., 2]


def black(picture) -> bool:
    g = luma(picture)
    return float(g.mean()) < LIMITS["black_mean"] and float(np.percentile(g, 99)) < LIMITS["black_p99"]


def blown_share(picture) -> float:
    return float((picture.min(axis=2) >= 250).mean())


def crushed_share(picture) -> float:
    return float((luma(picture) <= 2.0).mean())


def magenta_share(picture) -> float:
    """The colour Blender shows for a texture it cannot find."""
    r, g, b = (picture[..., i].astype(np.int16) for i in range(3))
    return float(((r > 180) & (b > 180) & (g < 60) & (np.abs(r - b) < 50)).mean())


def firefly_spots(picture) -> list:
    """[(x, y)] of tiny bright dots far above their surroundings."""
    import cv2
    g = np.clip(luma(picture), 0, 255).astype(np.uint8)
    around = cv2.medianBlur(g, 5)
    mask = (((g.astype(np.int16) - around.astype(np.int16)) > LIMITS["firefly_step"])
            & (g > LIMITS["firefly_level"])).astype(np.uint8)
    if not mask.any():
        return []
    count, _, stats, centres = cv2.connectedComponentsWithStats(mask, connectivity=8)
    return [(int(round(centres[i][0])), int(round(centres[i][1]))) for i in range(1, count)
            if stats[i][cv2.CC_STAT_AREA] <= LIMITS["firefly_pixels"]]


def lone_spots(before, here, after, spots, rise=35.0, reach=5) -> list:
    """The dots far brighter than anything nearby in the neighbour frames: a real highlight or a sharp corner stays
    bright there, noise does not. `before`, `here`, `after` are brightness pictures; a missing neighbour is None."""
    out = []
    for x, y in spots:
        peak = float(here[max(0, y - 1): y + 2, max(0, x - 1): x + 2].max())
        around = [float(other[max(0, y - reach): y + reach + 1, max(0, x - reach): x + reach + 1].max())
                  for other in (before, after) if other is not None]
        if around and all(peak - value > rise for value in around):
            out.append((x, y))
    return out


def noise_sigma(picture) -> float:
    """Grain in the calm parts of the picture (Immerkaer's estimate over the 30 % with the least slope)."""
    import cv2
    g = luma(picture).astype(np.float32)
    kernel = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)
    response = np.abs(cv2.filter2D(g, -1, kernel))[1:-1, 1:-1]
    soft = cv2.GaussianBlur(g, (0, 0), 3.0)
    slope = np.hypot(cv2.Sobel(soft, cv2.CV_32F, 1, 0), cv2.Sobel(soft, cv2.CV_32F, 0, 1))[1:-1, 1:-1]
    calm = response[slope <= np.percentile(slope, 30)]
    calm = calm[calm <= np.percentile(calm, 95)]                    # edges inside the calm part are not grain
    return float(math.sqrt(math.pi / 2) / 6.0 * calm.mean()) if calm.size else 0.0


def banding(picture) -> tuple:
    """(share of gentle gradients that sit in flat steps, share of the picture that is gentle gradient)."""
    import cv2
    g = np.clip(luma(picture), 0, 255).astype(np.uint8)
    wide = np.ones((41, 41), np.uint8)
    spread = cv2.dilate(g, wide).astype(np.int16) - cv2.erode(g, wide).astype(np.int16)
    small = np.ones((7, 7), np.uint8)
    local = cv2.dilate(g, small).astype(np.int16) - cv2.erode(g, small).astype(np.int16)
    gentle = (spread >= 4) & (spread <= 28) & (local <= 6)
    area = float(gentle.mean())
    if not gentle.any():
        return 0.0, area
    return float((local[gentle] == 0).mean()), area


def blockiness(grey) -> float:
    """How much bigger the steps are on the 8-pixel block borders than elsewhere (1.0: no blocks)."""
    g = grey.astype(np.float32)
    out = []
    for axis in (0, 1):
        step = np.abs(np.diff(g, axis=axis))
        mean = step.mean(axis=1 - axis)
        border = (np.arange(mean.size) % 8) == 7
        if border.any() and (~border).any():
            out.append(float((mean[border].mean() + 0.05) / (mean[~border].mean() + 0.05)))
    return float(np.mean(out)) if out else 1.0


# ---- frames against each other ----------------------------------------------------------------------

def segments(count, cuts) -> list:
    """[(first, last)] frame numbers (from 1) between the planned cuts."""
    starts = [1] + sorted(c for c in set(cuts) if 1 < c <= count)
    return [(a, (starts[i + 1] - 1) if i + 1 < len(starts) else count) for i, a in enumerate(starts)]


def near_any(frame, listed, reach=1) -> bool:
    return any(abs(frame - f) <= reach for f in listed)


def temporal(small, cuts=(), light=()) -> list:
    """Glitches between frames. `small` is (n, h, w) grey; frames are numbered from 1. Planned cuts and planned light
    changes are not faults."""
    out = []
    frames = small.astype(np.float32)
    count = len(frames)
    if count < 3:
        return out
    step = np.concatenate([[0.0], np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))])     # step[i]: i-1 -> i
    level = frames.mean(axis=(1, 2))
    pops, dups, flicks, parts = [], [], [], []
    for number, (first, last) in enumerate(segments(count, cuts), 1):
        inner = step[first: last]                      # steps inside this shot
        if inner.size and float(np.median(inner)) < LIMITS["same_frame"] and float(inner.max()) < LIMITS["moving"]:
            out.append(finding("time", "quality", f"nothing moves in shot {number}: it reads as a still picture",
                               range(first, last + 1), round(float(np.median(inner)), 3)))
        moving = inner.size and float(np.median(inner)) >= LIMITS["moving"]
        for f in range(first, last + 1):
            i = f - 1
            if moving and f > first and step[i] < LIMITS["same_frame"] and not near_any(f, light, 0):
                dups.append(f)
        for f in range(first + 1, last):
            i = f - 1
            if near_any(f, light):
                continue
            across = float(np.abs(frames[i + 1] - frames[i - 1]).mean())
            both = min(step[i], step[i + 1])
            if both > max(LIMITS["pop_step"], LIMITS["pop_ratio"] * across + 1.0):
                pops.append(f)
                continue
            bump = level[i] - (level[i - 1] + level[i + 1]) / 2
            if abs(bump) > LIMITS["flicker_step"]:
                flicks.append((f, float(bump)))
            h, w = frames.shape[1:]
            bh, bw = h // 9, w // 16
            cut_to = lambda a: a[: bh * 9, : bw * 16].reshape(9, bh, 16, bw).mean(axis=(1, 3))
            a, b, c = (cut_to(frames[j]) for j in (i - 1, i, i + 1))
            jump = np.minimum(np.abs(b - a), np.abs(b - c))
            bad = (jump > LIMITS["block_step"]) & (jump > LIMITS["pop_ratio"] * np.abs(c - a) + 4.0)
            if bad.any():
                y, x = np.unravel_index(int(np.argmax(jump * bad)), bad.shape)
                parts.append((f, [float((x + 0.5) / 16), float((y + 0.5) / 9)]))
    if pops:
        out.append(finding("time", "bug", f"one-frame pops (a frame unlike both neighbours) at {spans(pops)}", pops))
    if parts:
        out.append(finding("time", "bug", f"a part of the picture flashes for one frame at {spans([p[0] for p in parts])}",
                           [p[0] for p in parts], spot=parts[0][1]))
    if dups:
        out.append(finding("time", "bug", f"repeated frames inside a moving shot at {spans(dups)}: motion stutters", dups))
    turning = [f for (f, a), (g, b) in zip(flicks, flicks[1:]) if g - f == 1 and a * b < 0]
    if turning:
        listed = [f for f, _ in flicks]
        out.append(finding("time", "bug", f"brightness flickers up and down at {spans(listed)} (not in the take's lightning)",
                           listed))
    stray = [c for c in qa_video.find_cuts(small) if not near_any(c, cuts, 1) and not near_any(c, light, 2)]
    if stray:
        out.append(finding("time", "bug", f"jumps where no cut is planned, at {spans(stray)}", stray))
    flat = [c for c in cuts if 1 < c <= count and step[c - 1] < LIMITS["moving"] and not near_any(c, light, 0)]
    if flat:
        out.append(finding("time", "quality", f"planned cuts that change almost nothing, at {spans(flat)}", flat))
    return out


# ---- the planned film and its camera ------------------------------------------------------------------

def planned(spec) -> dict:
    """What the take means to happen: cuts, and the frames where light changes on purpose (lightning, flashes, whips)."""
    count = takes.frame_count(spec)
    times = [takes.time_of(spec, f) for f in range(1, count + 1)]
    light = set()
    curves = []
    for group, field in (("set_lights", "scale"), ("materials", "strength")):
        for keys in spec.get(group, {}).values():
            curves.append(takes.curve_of(keys, field, 1.0))
    if spec.get("world"):
        curves.append(takes.curve_of(spec["world"], "strength", 1.0))
    for item in spec.get("lights", []):
        curves.append(takes.curve_of(item["keys"], "power", 0.0))
    for curve in curves:
        values = np.array([float(curve(t)) for t in times])
        span = float(values.max() - values.min())
        if span <= 1e-6:
            continue
        for f in range(1, count):
            if abs(values[f] - values[f - 1]) > max(0.06 * span, 0.01):
                light.add(f + 1)
    path = takes.camera_path(spec)
    light |= {f for f, view in enumerate(path, 1) if view.get("flash", 0.0) > 0.05 or abs(view.get("whip", 0.0)) > 0.5}
    return {"cuts": takes.cuts(spec), "light": sorted(light)}


def camera_findings(spec, path=None) -> list:
    """Camera bugs the numbers of the path show: jerks, shake, lens jumps, locked-off shots, jump cuts, short shots."""
    out = []
    path = path or takes.camera_path(spec)
    fps = spec["fps"]
    listed = takes.shots(spec)
    smooth = takes.smoothness(path, fps)
    for name, entry in smooth.items():
        if isinstance(entry, dict) and not entry.get("ok", True):
            out.append(finding("camera", "bug", f"the camera's {name.replace('_', ' ')} is {entry['worst']} at frame "
                                                f"{entry['frame']} (limit {entry['limit']}): a jerk",
                               [entry["frame"]], entry["worst"]))
    for number, shot in enumerate(listed, 1):
        part = path[shot["first"] - 1: shot["last"]]
        if len(part) < 2:
            continue
        moves = [np.subtract(b["pos"], a["pos"]) for a, b in zip(part, part[1:])]
        shake = [shot["first"] + i + 1 for i, (a, b) in enumerate(zip(moves, moves[1:]))
                 if np.dot(a, b) < 0 and np.linalg.norm(a) > LIMITS["jitter_m"] and np.linalg.norm(b) > LIMITS["jitter_m"]]
        if len(shake) >= 2:
            out.append(finding("camera", "bug", f"the camera shakes back and forth in shot {number} at {spans(shake)}",
                               shake))
        for key, limit, words in (("lens", LIMITS["lens_step_mm"], "lens"), ("fstop", LIMITS["fstop_step"], "aperture")):
            jumps = [shot["first"] + i + 1 for i, (a, b) in enumerate(zip(part, part[1:])) if abs(b[key] - a[key]) > limit]
            if jumps:
                out.append(finding("camera", "bug", f"the {words} jumps inside shot {number} at {spans(jumps)}", jumps))
        travel = max(float(np.linalg.norm(np.subtract(v["pos"], part[0]["pos"]))) for v in part)
        turn = max(angle_between(view_of(v), view_of(part[0])) for v in part)
        if travel < 0.005 and turn < 0.2 and abs(part[-1]["lens"] - part[0]["lens"]) < 0.2:
            out.append(finding("camera", "note", f"the camera is locked off in shot {number}",
                               range(shot["first"], shot["last"] + 1)))
        seconds = (shot["last"] - shot["first"] + 1) / fps
        if seconds < LIMITS["short_shot_s"]:
            out.append(finding("camera", "note", f"shot {number} lasts only {seconds:.2f} s", [shot["first"]],
                               round(seconds, 2)))
    for number, shot in enumerate(listed[1:], 2):
        f = shot["first"]
        if shot["in"].get("type", "cut") != "cut" or f < 2:
            continue
        a, b = path[f - 2], path[f - 1]
        turn = angle_between(view_of(a), view_of(b))
        size = (b["lens"] / max(0.05, distance(b))) / (a["lens"] / max(0.05, distance(a)))
        if turn < LIMITS["jump_angle_deg"] and 0.75 < size < 1.33:
            out.append(finding("camera", "quality", f"the cut into shot {number} keeps nearly the same view (turned "
                                                    f"{turn:.0f} degrees, size x{size:.2f}): reads as a jump cut", [f],
                               round(turn, 1)))
    return out


def view_of(view) -> tuple:
    return takes.unit(takes.sub(view["look"], view["pos"]))


def distance(view) -> float:
    return takes.length(takes.sub(view["look"], view["pos"]))


def angle_between(a, b) -> float:
    return math.degrees(math.acos(max(-1.0, min(1.0, takes.dot(a, b)))))


def head_findings(path, face_points) -> list:
    """Is the head in the picture, whole, and big enough? `face_points` per frame: four corners and the middle."""
    out_of, cut, tight, small = [], [], [], []
    for f, (view, points) in enumerate(zip(path, face_points), 1):
        seen = [takes.project(view, p) for p in points]
        if any(s is None for s in seen):
            out_of.append(f)
            continue
        middle, corners = seen[-1], seen[:-1]
        if not (0 <= middle[0] <= 1 and 0 <= middle[1] <= 1):
            out_of.append(f)
        elif any(not (0 <= c[0] <= 1 and 0 <= c[1] <= 1) for c in corners):
            cut.append(f)
        elif max(c[1] for c in corners) > 0.98:
            tight.append(f)
        if max(c[1] for c in corners) - min(c[1] for c in corners) < LIMITS["head_small"]:
            small.append(f)
    out = []
    for listed, severity, words in ((out_of, "bug", "the head is out of the picture"),
                                    (cut, "quality", "the picture's edge cuts the head"),
                                    (tight, "note", "no room above the head"),
                                    (small, "note", "the head is very small in the picture")):
        if listed:
            out.append(finding("camera", severity, f"{words} at {spans(listed)}", listed))
    return out


def blur_pixels(lens_mm, fstop, focus_m, subject_m, width_px, sensor_mm=36.0) -> float:
    """The width of the blur spot on something at `subject_m` when focus is at `focus_m` (thin lens)."""
    f = lens_mm / 1000.0
    if subject_m <= f or focus_m <= f or fstop <= 0:
        return float(width_px)
    spot = (f * f) * abs(subject_m - focus_m) / (fstop * subject_m * (focus_m - f))
    return spot / (sensor_mm / 1000.0) * width_px


def scene_findings(facts) -> list:
    """From the Blender side: per frame focus blur on the face, near blockers, a hidden face, a close camera, missing
    textures."""
    out = []
    rows = facts.get("frames", [])
    soft = [r for r in rows if r.get("focus_blur_px", 0.0) > LIMITS["focus_blur_px"]]
    if soft:
        worst = max(soft, key=lambda r: r["focus_blur_px"])
        out.append(finding("camera", "bug", f"the face is out of focus at {spans([r['frame'] for r in soft])} (blur "
                                            f"{worst['focus_blur_px']:.1f} px, focus at {worst['focus_m']:.2f} m, face at "
                                            f"{worst['face_m']:.2f} m)", [r["frame"] for r in soft],
                           round(worst["focus_blur_px"], 1)))
    for key, limit, severity, words in (("hidden_face", LIMITS["hidden_face"], "quality", "something covers the face"),
                                        ("blocker_share", LIMITS["blocked_share"], "quality",
                                         "something close to the camera fills part of the picture")):
        bad = [r for r in rows if r.get(key, 0.0) > limit]
        if bad:
            worst = max(bad, key=lambda r: r[key])
            what = f" ({', '.join(worst.get(key.split('_')[0] + '_by', []))[:80]})"
            out.append(finding("camera", severity, f"{words} at {spans([r['frame'] for r in bad])}: up to "
                                                   f"{worst[key] * 100:.0f}%{what if len(what) > 3 else ''}",
                               [r["frame"] for r in bad], round(worst[key], 3)))
    close = [r for r in rows if r.get("near_m", 9.0) < LIMITS["near_m"]]
    if close:
        worst = min(close, key=lambda r: r["near_m"])
        out.append(finding("camera", "bug", f"the camera is {worst['near_m'] * 100:.0f} cm from {worst.get('near_of')} at "
                                            f"{spans([r['frame'] for r in close])}: it can clip into it",
                           [r["frame"] for r in close], worst["near_m"]))
    if facts.get("missing_images"):
        out.append(finding("render", "bug", "missing texture files: " + ", ".join(facts["missing_images"][:6])))
    return out


# ---- reading files --------------------------------------------------------------------------------

def decode(path, size=None):
    """Frames of a video as (h, w, 3) arrays, one at a time."""
    width, height = size or (qa_video.info(path)["width"], qa_video.info(path)["height"])
    process = subprocess.Popen([deliver.FFMPEG, "-v", "error", "-i", str(path), "-vf", f"scale={width}:{height}",
                                "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    wanted = width * height * 3
    try:
        while True:
            data = process.stdout.read(wanted)
            if len(data) < wanted:
                break
            yield np.frombuffer(data, np.uint8).reshape(height, width, 3)
    finally:
        process.stdout.close()
        process.stderr.close()
        process.wait(timeout=60)


def read_picture(path) -> np.ndarray:
    import cv2
    got = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    if got is None:
        raise ReviewError(f"cannot read {path}")
    return got[..., ::-1]


def frame_files(folder) -> list:
    """The rendered frames in order, and the numbers missing between the first and the last."""
    found = {}
    for path in Path(folder).iterdir():
        match = re.fullmatch(r"frame_(\d+)\.(jpg|jpeg|png)", path.name, re.I)
        if match:
            found[int(match.group(1))] = path
    if not found:
        raise ReviewError(f"no frame_NNNN pictures in {folder}")
    return [found[n] for n in sorted(found)], [n for n in range(1, max(found) + 1) if n not in found]


def small_of(picture) -> np.ndarray:
    import cv2
    return cv2.resize(luma(picture), SMALL, interpolation=cv2.INTER_AREA)


# ---- the pictures of a film -------------------------------------------------------------------------

def picture_findings(pictures, cuts=(), light=()) -> tuple:
    """(findings, small grey frames, per-frame measures) from an iterable of full-size frames."""
    import cv2
    rows, small, lone = [], [], []
    held = []                                       # (brightness, spots) of the last two frames

    def judge(number, after):
        """Frame `number` against its neighbours in the same shot."""
        before = held[0][0] if len(held) > 1 else None
        here, spots = held[-1]
        if any(c == number for c in cuts):
            before = None
        if any(c == number + 1 for c in cuts):
            after = None
        found = lone_spots(before, here, after, spots)
        if found and not near_any(number, light, 1):
            lone.append((number, found))

    for picture in pictures:
        bright = luma(picture)
        if held:
            judge(len(rows), bright)
        held.append((bright, firefly_spots(picture)))
        del held[:-2]
        wide = cv2.resize(bright, (1280, 720), interpolation=cv2.INTER_AREA)
        share, area = banding(picture)
        rows.append({"black": black(picture), "blown": blown_share(picture), "crushed": crushed_share(picture),
                     "magenta": magenta_share(picture), "noise": noise_sigma(picture), "banding": share,
                     "banding_area": area, "sharp": qa_video.laplacian_variance(wide)})
        small.append(small_of(picture))
    if held:
        judge(len(rows), None)
    if not rows:
        raise ReviewError("no frames to review")
    small = np.stack(small)
    out = []

    def frames_where(test):
        return [i + 1 for i, row in enumerate(rows) if test(i + 1, row)]

    listed = frames_where(lambda f, r: r["black"])
    if listed:
        out.append(finding("render", "bug", f"black frames at {spans(listed)}", listed))
    listed = frames_where(lambda f, r: r["magenta"] > LIMITS["magenta_share"])
    if listed:
        out.append(finding("render", "bug", f"missing-texture magenta at {spans(listed)}", listed))
    listed = frames_where(lambda f, r: r["blown"] > (LIMITS["blown_in_flash"] if near_any(f, light, 2)
                                                    else LIMITS["blown_share"]))
    if listed:
        worst = max(rows[f - 1]["blown"] for f in listed)
        out.append(finding("render", "quality", f"burnt-out white at {spans(listed)}: up to {worst * 100:.1f}% of the "
                                                f"picture has no detail", listed, round(worst, 4)))
    listed = frames_where(lambda f, r: r["crushed"] > LIMITS["crushed_share"] and not r["black"])
    if listed:
        worst = max(rows[f - 1]["crushed"] for f in listed)
        out.append(finding("render", "quality", f"crushed blacks at {spans(listed)}: up to {worst * 100:.0f}% of the "
                                                f"picture is pure black", listed, round(worst, 3)))
    total = sum(len(s) for _, s in lone)
    if total:
        worst = max(lone, key=lambda item: len(item[1]))
        out.append(finding("render", "bug" if total >= LIMITS["fireflies_bug"] else "note",
                           f"{total} fireflies (single bright dots that vanish) at {spans([f for f, _ in lone])}",
                           [worst[0]] + [f for f, _ in lone if f != worst[0]], total, spot=list(worst[1][0])))
    noisy = float(np.median([r["noise"] for r in rows]))
    if noisy > LIMITS["noise_sigma"]:
        worst = max(range(len(rows)), key=lambda i: rows[i]["noise"])
        out.append(finding("render", "quality", f"grain in the calm parts of the picture (sigma {noisy:.1f}, limit "
                                                f"{LIMITS['noise_sigma']}): raise samples or denoise", [worst + 1],
                           round(noisy, 2)))
    listed = frames_where(lambda f, r: r["banding"] > LIMITS["banding_share"] and r["banding_area"] > LIMITS["banding_area"])
    if listed:
        worst = max(rows[f - 1]["banding"] for f in listed)
        out.append(finding("render", "quality", f"banding (steps in smooth gradients) at {spans(listed)}", listed,
                           round(worst, 2)))
    soft = []
    for first, last in segments(len(rows), cuts):
        part = [rows[f - 1]["sharp"] for f in range(first, last + 1)]
        middle = float(np.median(part))
        soft += [f for f in range(first, last + 1)
                 if rows[f - 1]["sharp"] < LIMITS["soft_drop"] * middle and not near_any(f, light, 1)]
    if soft:
        out.append(finding("render", "bug", f"frames suddenly softer than their shot at {spans(soft)}", soft))
    return out, small, rows


def measures(pictures) -> dict:
    """The look of a film in a few numbers, the same way for ours and a reference."""
    import cv2
    rows, previous = [], None
    for picture in pictures:
        g = luma(picture)
        wide = cv2.resize(g, (1280, 720), interpolation=cv2.INTER_AREA)
        tiny = cv2.resize(g, SMALL, interpolation=cv2.INTER_AREA)
        p = picture.astype(np.float32)
        high, low = p.max(axis=2), p.min(axis=2)
        rows.append({"sharpness": qa_video.laplacian_variance(wide), "grain": noise_sigma(picture),
                     "contrast": float(np.percentile(g, 99) - np.percentile(g, 1)), "pure_black": crushed_share(picture),
                     "burnt_white": blown_share(picture),
                     "colour": float(np.mean((high - low) / np.maximum(high, 1.0))),
                     "motion": float(np.abs(tiny - previous).mean()) if previous is not None else None})
        previous = tiny
    if not rows:
        raise ReviewError("no frames to measure")
    return {key: round(float(np.median([r[key] for r in rows if r[key] is not None] or [0.0])), 4) for key in rows[0]}


def look_findings(ours, reference=None) -> list:
    out = []
    if ours["contrast"] < LIMITS["flat_contrast"]:
        out.append(finding("look", "quality", f"flat picture: brightness spans only {ours['contrast']:.0f} of 255",
                           value=ours["contrast"]))
    if not reference:
        return out
    for key, bad, words in (
            ("sharpness", lambda a, b: a < 0.5 * b, "softer than the reference"),
            ("grain", lambda a, b: a > 2.0 * b + 1.0, "grainier than the reference"),
            ("contrast", lambda a, b: a < 0.75 * b, "less contrast than the reference"),
            ("colour", lambda a, b: abs(a - b) > 0.3 * max(b, 0.05), "colour strength differs from the reference"),
            ("pure_black", lambda a, b: a > b + 0.05, "more pure black (lost detail) than the reference"),
            ("burnt_white", lambda a, b: a > b + 0.02, "more burnt white than the reference"),
            ("motion", lambda a, b: a < 0.4 * b, "much less movement than the reference")):
        if bad(ours[key], reference[key]):
            out.append(finding("look", "quality", f"{words}: ours {ours[key]}, reference {reference[key]}",
                               value=ours[key]))
    return out


# ---- the video file ---------------------------------------------------------------------------------

def encode_findings(facts, spec=None, sound=None, silences=()) -> list:
    """`facts` from probe(); the take says what the file should be."""
    out = []
    picture, audio = facts.get("video") or {}, facts.get("audio")
    if not picture:
        return [finding("encode", "bug", "the file has no picture")]
    if picture.get("pix_fmt") not in ("yuv420p", "yuvj420p"):
        out.append(finding("encode", "note", f"pixel format {picture.get('pix_fmt')}: some players and apps cannot "
                                             f"show it", value=picture.get("pix_fmt")))
    width, height, fps = picture["width"], picture["height"], picture["fps"]
    if width < qa_video.MIN_WIDTH or height < qa_video.MIN_HEIGHT:
        if height < qa_video.MIN_WIDTH or width < qa_video.MIN_HEIGHT:          # a 9:16 film is the same size turned
            out.append(finding("encode", "quality", f"{width}x{height} is below 1080p"))
    rate = picture.get("bit_rate") or 0
    if rate and rate / (width * height * fps) < LIMITS["bit_per_pixel"]:
        out.append(finding("encode", "quality", f"low bit rate ({rate / 1e6:.1f} Mbit/s): fine detail and dark areas "
                                                f"break into blocks", value=rate))
    if spec:
        want_w, want_h = spec.get("resolution", [width, height])
        if (width, height) != (want_w, want_h):
            out.append(finding("encode", "bug", f"the video is {width}x{height}, the take says {want_w}x{want_h}"))
        if abs(fps - spec["fps"]) > 0.01:
            out.append(finding("encode", "bug", f"the video runs at {fps} fps, the take says {spec['fps']}"))
        frames = picture.get("frames")
        if frames and frames != takes.frame_count(spec):
            out.append(finding("encode", "bug", f"the video has {frames} frames, the take has {takes.frame_count(spec)}"))
    if not audio:
        out.append(finding("sound", "bug", "no sound"))
        return out
    if audio.get("channels", 0) < 2:
        out.append(finding("sound", "quality", "the sound is mono"))
    if audio.get("duration") and picture.get("duration") and abs(audio["duration"] - picture["duration"]) > 0.15:
        out.append(finding("sound", "bug", f"sound lasts {audio['duration']:.2f} s, picture {picture['duration']:.2f} s"))
    if sound:
        if sound.get("lufs") is not None and not -19.0 <= sound["lufs"] <= -10.0:
            out.append(finding("sound", "quality", f"loudness {sound['lufs']} LUFS is outside -19 to -10",
                               value=sound["lufs"]))
        if sound.get("true_peak_db") is not None and sound["true_peak_db"] > -0.5:
            out.append(finding("sound", "bug", f"the sound peaks at {sound['true_peak_db']} dB: it can clip",
                               value=sound["true_peak_db"]))
    if silences:
        listed = ", ".join(f"{a:.2f}-{b:.2f} s" for a, b in silences[:5])
        out.append(finding("sound", "quality", f"silent gaps: {listed}"))
    return out


def probe(path) -> dict:
    done = subprocess.run([deliver.FFPROBE, "-v", "error", "-show_streams", "-show_format", "-count_packets", "-of",
                           "json", str(path)], capture_output=True, text=True, timeout=300)
    if done.returncode:
        raise ReviewError(f"ffprobe could not read {path}: {done.stderr[-300:]}")
    data = json.loads(done.stdout)
    out = {"video": None, "audio": None}
    for s in data.get("streams", []):
        length = float(s.get("duration") or data.get("format", {}).get("duration") or 0.0)
        if s["codec_type"] == "video" and not out["video"]:
            num, den = (float(v) for v in (s.get("avg_frame_rate") or s.get("r_frame_rate")).split("/"))
            out["video"] = {"codec": s.get("codec_name"), "pix_fmt": s.get("pix_fmt"), "width": s["width"],
                            "height": s["height"], "fps": round(num / den, 3) if den else 0.0, "duration": length,
                            "frames": int(s.get("nb_read_packets") or s.get("nb_frames") or 0),
                            "bit_rate": int(s.get("bit_rate") or 0)}
        elif s["codec_type"] == "audio" and not out["audio"]:
            out["audio"] = {"codec": s.get("codec_name"), "channels": s.get("channels"), "duration": length,
                            "rate": int(s.get("sample_rate") or 0)}
    return out


def silent_gaps(path, floor_db=-50, least=0.4) -> list:
    text = subprocess.run([deliver.FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                           f"silencedetect=noise={floor_db}dB:d={least}", "-f", "null", "-"], capture_output=True,
                          text=True, timeout=600).stderr
    starts = [float(v) for v in re.findall(r"silence_start: (-?[\d.]+)", text)]
    ends = [float(v) for v in re.findall(r"silence_end: (-?[\d.]+)", text)]
    return [(round(max(0.0, a), 3), round(b, 3)) for a, b in zip(starts, ends)]


def jump_findings(ours, reference, cuts, fps, reference_fps) -> list:
    """Planned cuts where our camera jumps although the reference's camera runs on at that moment (its "cut" was only
    light): the same moment in both films, one frame before against the first frame of the shot."""
    bad = []
    for cut in cuts:
        t = (cut - 1) / fps
        theirs = int(round(t * reference_fps))
        if not (1 <= cut - 1 < len(ours) and 1 <= theirs < len(reference)):
            continue
        if qa_video.same_view(reference[theirs - 1], reference[theirs]) and not qa_video.same_view(ours[cut - 2], ours[cut - 1]):
            bad.append(cut)
    if bad:
        return [finding("camera", "bug", f"the camera jumps at {spans(bad)} where the reference's camera does not cut: "
                                         f"carry one camera move through there", bad)]
    return []


def encode_against_frames(video_small, rendered_small) -> list:
    """Each frame of the video should look most like the rendered frame with its own number."""
    def shape(g):
        g = g - g.mean()
        return g / (np.linalg.norm(g) + 1e-6)
    ours = [shape(g.astype(np.float32)) for g in video_small]
    made = [shape(g.astype(np.float32)) for g in rendered_small]
    wrong = []
    for i, frame in enumerate(ours[: len(made)]):
        scores = {j: float((frame * made[j]).sum()) for j in range(max(0, i - 2), min(len(made), i + 3))}
        best = max(scores, key=scores.get)
        if best != i and scores[best] - scores.get(i, -1.0) > 0.003:
            wrong.append(i + 1)
    if wrong:
        return [finding("encode", "bug", f"the video's frames do not line up with the rendered frames at {spans(wrong)}",
                        wrong)]
    return []


# ---- the whole review ---------------------------------------------------------------------------------

def out_folder(given, video) -> Path:
    base = paths.repo_root() / "renders" / "_checks"
    if given:
        folder = Path(given).resolve()
        if (paths.repo_root() / "renders").resolve() not in folder.parents:
            raise ReviewError("--out is a new folder under renders\\")
        if folder.exists():
            raise ReviewError(f"{folder} exists: give a new folder")
    else:
        n = 1
        while (base / f"review_{Path(video).stem}_{n:02d}").exists():
            n += 1
        folder = base / f"review_{Path(video).stem}_{n:02d}"
    folder.mkdir(parents=True)
    return folder


def contact_sheet(pictures, findings, out, columns=2) -> str:
    """For every finding with a frame: the frame with the words, and a full-size crop when there is a spot."""
    from PIL import Image, ImageDraw
    listed = [f for f in findings if f["frames"]]
    if not listed:
        return ""
    cell = (640, 392)
    sheet = Image.new("RGB", (cell[0] * columns, cell[1] * math.ceil(len(listed) / columns)), (18, 18, 20))
    draw = ImageDraw.Draw(sheet)
    for n, item in enumerate(listed):
        x, y = (n % columns) * cell[0], (n // columns) * cell[1]
        number = min(item["frames"][0], len(pictures))
        full = Image.fromarray(np.asarray(pictures[number - 1]))
        sheet.paste(full.resize((640, 360)), (x, y + 32))
        if item["spot"]:
            sx, sy = item["spot"]
            if sx <= 1.0 and sy <= 1.0:
                sx, sy = sx * full.width, sy * full.height
            box = (int(sx) - 40, int(sy) - 40, int(sx) + 40, int(sy) + 40)
            sheet.paste(full.crop(box).resize((200, 200), Image.NEAREST), (x + 436, y + 36))
            draw.rectangle((x + 436, y + 36, x + 636, y + 236), outline=(255, 210, 0), width=2)
        draw.text((x + 6, y + 3), f"[{item['severity']}] frame {number}", fill=(255, 210, 0))
        draw.text((x + 6, y + 17), item["what"][:104], fill=(235, 235, 235))
    sheet.save(out, quality=90)
    return str(out)


def strip(pictures, out, every=None, columns=6) -> str:
    """Every nth frame in a grid, for a look through the whole film."""
    from PIL import Image, ImageDraw
    every = every or max(1, len(pictures) // 24)
    picked = list(range(0, len(pictures), every))
    sheet = Image.new("RGB", (320 * columns, 180 * math.ceil(len(picked) / columns)), (0, 0, 0))
    draw = ImageDraw.Draw(sheet)
    for n, i in enumerate(picked):
        x, y = (n % columns) * 320, (n // columns) * 180
        sheet.paste(Image.fromarray(np.asarray(pictures[i])).resize((320, 180)), (x, y))
        draw.text((x + 4, y + 3), str(i + 1), fill=(255, 210, 0))
    sheet.save(out, quality=88)
    return str(out)


class Frames:
    """Frames of a folder, read when asked, so a long film does not fill the memory."""

    def __init__(self, files):
        self.files = files

    def __len__(self):
        return len(self.files)

    def __getitem__(self, i):
        return read_picture(self.files[i])

    def __iter__(self):
        return (read_picture(p) for p in self.files)


def new_report(spec) -> Path:
    base = paths.repo_root() / "projects" / spec["code"] / "check"
    n = 1
    while (base / f"review_camera_v{spec['version']:03d}_{n:02d}.json").exists():
        n += 1
    return base / f"review_camera_v{spec['version']:03d}_{n:02d}.json"


def scene_facts(spec) -> dict:
    from . import blender_run
    names = takes.names(spec)
    for key in ("scene", "report"):
        if not names[key].is_file():
            raise ReviewError(f"no {key} for this take: build it, or use --no-scene")
    target = saveguard.check_write_path(new_report(spec))
    result = blender_run.run(SCRIPT, ["--scene", names["scene"], "--build", names["report"], "--report", target],
                             timeout=1800)
    if not result.ok or not target.is_file():
        raise ReviewError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return json.loads(target.read_text(encoding="utf-8"))


def verdict(findings) -> dict:
    counts = {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITY}
    words = "bugs found" if counts["bug"] else "no bugs found" + (", quality notes" if counts["quality"] else "")
    return {"verdict": words, **counts}


def review(video, spec=None, frames=None, reference=None, out=None, scene=True) -> dict:
    video = Path(video)
    if not video.is_file():
        raise ReviewError(f"no video {video}")
    folder = out_folder(out, video)
    facts = probe(video)
    plan = planned(spec) if spec else {"cuts": [], "light": []}
    if not spec:
        tiny = qa_video.grey_frames(video, *SMALL)
        plan["cuts"] = qa_video.find_cuts(tiny)            # without the take every clean jump is taken as a cut
    findings, checked = [], ["the video file", "the sound"]
    sound = qa_video.loudness(video) if facts.get("audio") else None
    findings += encode_findings(facts, spec, sound, silent_gaps(video) if facts.get("audio") else ())
    decoded_small, decoded_grey = [], []

    def stream():
        for n, picture in enumerate(decode(video)):
            decoded_small.append(small_of(picture))
            if n % 7 == 0:
                decoded_grey.append(blockiness(luma(picture)))
            yield picture

    if frames:
        files, missing = frame_files(frames)
        if missing:
            findings.append(finding("render", "bug", f"rendered frames are missing: {spans(missing)}", missing))
        if spec and len(files) + len(missing) < takes.frame_count(spec):
            findings.append(finding("render", "bug", f"only {len(files)} of {takes.frame_count(spec)} frames are rendered"))
        source = Frames(files)
        found, small, rows = picture_findings(source, plan["cuts"], plan["light"])
        ours = measures(stream())
        findings += encode_against_frames(decoded_small, small)
        checked += ["the rendered frames", "video frames against rendered frames"]
    else:
        found, small, rows = picture_findings(stream(), plan["cuts"], plan["light"])
        ours = measures(decode(video))
        source = list(decode(video, (960, 540)))
        checked += ["the decoded frames"]
    findings += found
    findings += temporal(small, plan["cuts"], plan["light"])
    blocks = float(np.median(decoded_grey)) if decoded_grey else 1.0
    if blocks > LIMITS["blocky_ratio"]:
        findings.append(finding("encode", "quality", f"blocky compression (block borders x{blocks:.2f})", value=blocks))
    other = None
    if reference:
        seconds = facts["video"]["duration"]
        rate = qa_video.info(reference)["fps"]
        limit = int(round(seconds * rate))
        other = measures(p for i, p in enumerate(decode(reference)) if i < limit)
        checked.append("the look against the reference's first %.1f s" % seconds)
    findings += look_findings(ours, other)
    if reference and plan["cuts"]:
        ours_wide = list(decode(video, (960, 540)))
        theirs = [p for i, p in enumerate(decode(reference, (960, 540))) if i < int(round(seconds * rate)) + 1]
        findings += jump_findings(ours_wide, theirs, plan["cuts"], facts["video"]["fps"], rate)
        checked.append("camera jumps at the cuts against the reference")
    if spec:
        path = takes.camera_path(spec)
        findings += camera_findings(spec, path)
        checked.append("the camera path")
        report = takes.names(spec)["report"]
        if report.is_file():
            built = json.loads(report.read_text(encoding="utf-8"))
            findings += head_findings(path, built.get("face_points", []))
            if built.get("blocked_views"):
                findings.append(finding("camera", "quality", "the set stands between the camera and its target",
                                        [b if isinstance(b, int) else b.get("frame", 1) for b in built["blocked_views"]]))
            checked.append("the head's place in the picture")
        if scene:
            findings += scene_findings(scene_facts(spec))
            checked.append("focus, blockers, hidden face and textures in the built scene")
    findings.sort(key=lambda f: (SEVERITY.index(f["severity"]), f["area"], f["frames"][:1]))
    result = {"video": str(video), **verdict(findings), "findings": findings, "look": {"ours": ours, "reference": other},
              "planned": plan, "checked": checked,
              "not_checked": ["whether it is good: taste, acting, story", "aliasing and edge shimmer",
                              "motion blur strength", "what the sound is like, only its level and gaps"]
              + ([] if spec else ["the camera (no take given)", "planned cuts (every clean jump counted as a cut)"])
              + ([] if frames else ["the frames before the encode"]) + ([] if reference else ["a reference comparison"])}
    result["sheet"] = contact_sheet(source, findings, folder / "findings.jpg")
    result["strip"] = strip(source, folder / "strip.jpg")
    (folder / "report.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    result["folder"] = str(folder)
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.review")
    sub = ap.add_subparsers(dest="command", required=True)
    f = sub.add_parser("film")
    f.add_argument("--video", required=True)
    f.add_argument("--take")
    f.add_argument("--frames", help="the rendered frames folder")
    f.add_argument("--reference")
    f.add_argument("--out", help="a new folder under renders\\")
    f.add_argument("--no-scene", action="store_true", help="skip the Blender checks")
    args = ap.parse_args(argv)
    try:
        spec = takes.load(args.take) if args.take else None
        result = review(args.video, spec, args.frames, args.reference, args.out, not args.no_scene)
        for item in result["findings"]:
            print(f"{item['severity']:<8}{item['area']:<8}{item['what']}")
        print(json.dumps({k: result[k] for k in ("verdict", "bug", "quality", "note", "checked", "not_checked",
                                                 "sheet", "strip", "folder")}, indent=1))
        return 1 if result["bug"] else 0
    except (ReviewError, qa_video.QaError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, KeyError,
            subprocess.TimeoutExpired) as exc:
        print(f"review: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
