"""Make our picture or film as near to a reference as it can get, and prove it with numbers and pictures.

    python -m bfs.match read <video|picture> --out <projects\\...target.json> [--shots <timeline.json|shots.json>]
           [--boxes <boxes.json>] [--sheet <renders\\...png>]
    python -m bfs.match framing --target <target.json> --take <take.json> --report <build report.json>   before a render
    python -m bfs.match solve --target <target.json> --shot 3 --report <report.json> --view 20,5 --lens 50 [--time 4.2]
    python -m bfs.match compare --target <target.json> --ref <video|picture> --ours <video|picture|frames folder>
           --out <renders\\_checks\\new folder> [--take <take.json>] [--grade crisp] [--label v027] [--shot-list 1,2]
    python -m bfs.match frames --target <target.json> --take <take.json> [--per-shot 3]     what to render
    python -m bfs.match history --target <target.json>
    python -m bfs.match flashes <video> [--to 2.8]                 when the light flashes, and how strongly

read measures the reference shot by shot (light, colour, layout, detail, bright lamps, camera motion, cuts, sound) and
lays out a picture with a grid to read head and subject boxes from. framing checks a take against those boxes, cuts and
moves without rendering. solve gives camera keys that put our head exactly where the reference's head is. compare
renders nothing: it scores our pictures against the reference at the same moments, writes side-by-side sheets with an
edge overlay, names what to change (worst first) and keeps a history, so each pass says nearer or further.

It matches craft (framing, timing, light, colour, motion, sound shape). The reference's footage, characters, symbols,
text and audio never go into our work.
"""

import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path

import cv2
import numpy as np

from . import deliver, grade as grading, moodlight, paths, qa_video, saveguard, take as takes

TARGET = "bfs.match-target.v1"
BOXES = "bfs.match-boxes.v1"
WIDTH = 480                      # pictures are measured at this width, at the reference's shape
MOMENTS = (0.1, 0.5, 0.9)        # where in each shot the pictures are compared
WEIGHTS = {"subject": 0.28, "layout": 0.22, "tone": 0.2, "colour": 0.2, "detail": 0.1}
SHOW = {"near": 85.0, "close": 70.0}
HUES = ("red", "orange", "yellow", "green", "cyan", "blue", "purple", "pink")
VIDEO = (".mp4", ".mov", ".mkv", ".webm", ".avi")
PICTURE = (".png", ".jpg", ".jpeg", ".webp", ".bmp")


class MatchError(ValueError):
    pass


def clamp(v, lo=0.0, hi=1.0):
    return max(lo, min(hi, v))


def score(distance, zero_at):
    """100 for no difference, 0 at `zero_at` or beyond."""
    return round(100.0 * clamp(1.0 - distance / zero_at), 1)


# ---- pictures --------------------------------------------------------------------------------------------

def read_picture(path) -> np.ndarray:
    """RGB bytes of a picture file (paths with any letters)."""
    data = np.fromfile(str(path), dtype=np.uint8)
    picture = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    if picture is None:
        raise MatchError(f"cannot read the picture {path}")
    return cv2.cvtColor(picture, cv2.COLOR_BGR2RGB)


def write_picture(path, rgb):
    ok, data = cv2.imencode(Path(path).suffix, cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 90])
    if not ok:
        raise MatchError(f"cannot write {path}")
    data.tofile(str(path))


def fit(rgb, size) -> np.ndarray:
    """The picture cut to the wanted shape about its middle, then resized to (width, height)."""
    height, width = rgb.shape[:2]
    want = size[0] / size[1]
    if width / height > want * 1.01:
        keep = int(round(height * want))
        rgb = rgb[:, (width - keep) // 2:(width - keep) // 2 + keep]
    elif width / height < want / 1.01:
        keep = int(round(width / want))
        rgb = rgb[(height - keep) // 2:(height - keep) // 2 + keep]
    return cv2.resize(rgb, tuple(size), interpolation=cv2.INTER_AREA)


def linear(v):
    return np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)


def hue_name(rgb) -> str:
    pixel = np.uint8([[[int(c) for c in rgb]]])
    h, s, v = (int(x) for x in cv2.cvtColor(pixel, cv2.COLOR_RGB2HSV)[0, 0])
    if v < 40:
        return "black"
    if s < 45:
        return "white" if v > 190 else "grey"
    for top, name in zip((8, 20, 33, 78, 98, 128, 148, 168, 180), HUES + ("red",)):
        if h < top:
            return name
    return "red"


def palette(rgb, colours=5) -> list:
    """[{share, lab, rgb, name}] biggest first (k-means in Lab, repeatable)."""
    small = cv2.resize(rgb, (96, 54), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small.astype(np.float32) / 255.0, cv2.COLOR_RGB2Lab).reshape(-1, 3)
    cv2.setRNGSeed(7)
    k = min(colours, len(np.unique(lab.round(1), axis=0)))
    criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 40, 0.2)
    _, labels, centres = cv2.kmeans(lab, max(1, k), None, criteria, 4, cv2.KMEANS_PP_CENTERS)
    flat = small.reshape(-1, 3)
    out = []
    for i in range(len(centres)):
        mine = labels.ravel() == i
        if not mine.any():
            continue
        mean = flat[mine].mean(axis=0)
        out.append({"share": round(float(mine.mean()), 4), "lab": [round(float(c), 2) for c in centres[i]],
                    "rgb": [int(round(c)) for c in mean], "name": hue_name(mean)})
    return sorted(out, key=lambda c: -c["share"])


def bright_sources(luma, rgb, most=4) -> list:
    """The lamps, windows and glows: small bright patches, biggest first, as shares of the picture (y down)."""
    level = max(0.7, float(np.percentile(luma, 98)))
    mask = (luma >= level).astype(np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    count, labels, stats, centres = cv2.connectedComponentsWithStats(mask, 8)
    height, width = luma.shape
    found = []
    for i in range(1, count):
        area = stats[i, cv2.CC_STAT_AREA] / (width * height)
        if area < 0.0008 or area > 0.3:
            continue
        colour = rgb[labels == i].mean(axis=0)
        found.append({"at": [round(float(centres[i][0] / width), 3), round(float(centres[i][1] / height), 3)],
                      "area": round(float(area), 4), "rgb": [int(round(c)) for c in colour], "name": hue_name(colour)})
    return sorted(found, key=lambda s: -s["area"])[:most]


def grid_means(plane, columns, rows) -> list:
    return [round(float(v), 4) for v in cv2.resize(plane, (columns, rows), interpolation=cv2.INTER_AREA).ravel()]


def measure_picture(rgb) -> dict:
    """Every number of one picture (already fitted to the measuring size)."""
    value = rgb.astype(np.float32) / 255.0
    luma = value @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    lab = cv2.cvtColor(value, cv2.COLOR_RGB2Lab)
    gx, gy = cv2.Sobel(luma, cv2.CV_32F, 1, 0), cv2.Sobel(luma, cv2.CV_32F, 0, 1)
    edges = np.sqrt(gx * gx + gy * gy)
    laplace = cv2.Laplacian(luma, cv2.CV_32F)
    height, width = luma.shape
    middle = np.zeros_like(luma, bool)
    middle[height // 4: 3 * height // 4, width // 4: 3 * width // 4] = True
    inner, outer = float(laplace[middle].var()), float(laplace[~middle].var())
    return {"mean": round(float(luma.mean()), 4), "contrast": round(float(luma.std()), 4),
            "p5": round(float(np.percentile(luma, 5)), 4), "p50": round(float(np.percentile(luma, 50)), 4),
            "p95": round(float(np.percentile(luma, 95)), 4), "linear": round(float(linear(luma).mean()), 5),
            "crushed": round(float((luma < 0.04).mean()), 4), "clipped": round(float((luma > 0.96).mean()), 4),
            "a": round(float(lab[..., 1].mean()), 2), "b": round(float(lab[..., 2].mean()), 2),
            "chroma": round(float(np.hypot(lab[..., 1], lab[..., 2]).mean()), 2),
            "palette": palette(rgb), "light_grid": grid_means(luma, 4, 3), "structure": grid_means(luma, 16, 9),
            "edge_grid": grid_means(edges, 8, 5),
            "sharp_ratio": round((inner + 1e-6) / (outer + 1e-6), 3), "sources": bright_sources(luma, rgb)}


# ---- how near two pictures are ---------------------------------------------------------------------------

def palette_distance(a, b) -> float:
    """How far one picture's colours are from the other's (earth mover's distance in Lab, delta E)."""
    sig = lambda p: np.array([[c["share"], *c["lab"]] for c in p], np.float32)
    first, second = sig(a), sig(b)
    first[:, 0] /= first[:, 0].sum()
    second[:, 0] /= second[:, 0].sum()
    return float(cv2.EMD(first, second, cv2.DIST_L2)[0])


def tone_score(ref, our) -> float:
    return round(0.4 * score(abs(ref["mean"] - our["mean"]), 0.22) + 0.2 * score(abs(ref["contrast"] - our["contrast"]), 0.15)
                 + 0.2 * score((abs(ref["p5"] - our["p5"]) + abs(ref["p95"] - our["p95"])) / 2, 0.3)
                 + 0.2 * score(abs(ref["crushed"] - our["crushed"]), 0.5), 1)


def colour_score(ref, our) -> float:
    return round(0.65 * score(palette_distance(ref["palette"], our["palette"]), 45.0)
                 + 0.35 * score(math.hypot(ref["a"] - our["a"], ref["b"] - our["b"]), 25.0), 1)


def layout_score(ref, our) -> float:
    """Where light and dark sit: the pattern (correlation) and the amounts per twelfth of the picture."""
    a, b = np.array(ref["structure"]), np.array(our["structure"])
    flat = a.std() < 0.01 or b.std() < 0.01
    pattern = 0.0 if flat else clamp(float(np.corrcoef(a, b)[0, 1]))
    amounts = score(float(np.abs(np.array(ref["light_grid"]) - np.array(our["light_grid"])).mean()), 0.22)
    return round(amounts if flat else 0.6 * 100.0 * pattern + 0.4 * amounts, 1)


def detail_score(ref, our) -> float:
    a, b = np.array(ref["edge_grid"]), np.array(our["edge_grid"])
    shape = float(np.abs(a - b).sum() / max(1e-6, a.sum() + b.sum()))
    depth = abs(math.log(ref["sharp_ratio"] / our["sharp_ratio"]))
    return round(0.65 * score(shape, 0.6) + 0.35 * score(depth, math.log(5.0)), 1)


def centre_of(box):
    return ((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0)


def subject_score(ref_box, our_box) -> float:
    """Boxes [x0, y0, x1, y1] as shares of the picture, y down: place and size of the head or subject."""
    if our_box is None:
        return 0.0
    (rx, ry), (ox, oy) = centre_of(ref_box), centre_of(our_box)
    away = math.hypot(rx - ox, (ry - oy) * 9 / 16)
    size = abs(math.log2(max(1e-3, our_box[3] - our_box[1]) / max(1e-3, ref_box[3] - ref_box[1])))
    return round(0.55 * score(away, 0.25) + 0.45 * score(size, 1.0), 1)


def near_copy(ref, our) -> bool:
    """So alike in light and edges that it is likely the reference picture itself."""
    a, b = np.array(ref["structure"]), np.array(our["structure"])
    e, f = np.array(ref["edge_grid"]), np.array(our["edge_grid"])
    if a.std() < 0.02 or b.std() < 0.02:
        return False
    return (float(np.corrcoef(a, b)[0, 1]) > 0.99 and float(np.abs(a - b).mean()) < 0.015
            and float(np.abs(e - f).sum() / max(1e-6, e.sum() + f.sum())) < 0.06)


def combine(parts, weights=WEIGHTS) -> float:
    used = {k: v for k, v in parts.items() if k in weights and v is not None}
    total = sum(weights[k] for k in used)
    return round(sum(weights[k] * v for k, v in used.items()) / total, 1) if total else 0.0


def advise(ref, our, ref_box=None, our_box=None) -> list:
    """[(weight, words)] heaviest first: what to change in our picture to come nearer."""
    out = []
    if ref_box is not None and our_box is None:
        out.append((3.0, "the subject's head is not in our picture; the reference has it at "
                         f"{centre_of(ref_box)[0]:.2f} across, {centre_of(ref_box)[1]:.2f} down"))
    elif ref_box is not None:
        (rx, ry), (ox, oy) = centre_of(ref_box), centre_of(our_box)
        ratio = (our_box[3] - our_box[1]) / max(1e-3, ref_box[3] - ref_box[1])
        if abs(ratio - 1) > 0.1:
            out.append((abs(math.log2(ratio)) * 3, f"head is {ratio:.2f}x the reference's size: camera distance x {ratio:.2f} "
                                                   f"(or lens x {1 / ratio:.2f})"))
        if math.hypot(rx - ox, ry - oy) > 0.035:
            where = []
            if abs(rx - ox) > 0.025:
                where.append(f"{abs(rx - ox):.2f} {'right' if rx > ox else 'left'}")
            if abs(ry - oy) > 0.025:
                where.append(f"{abs(ry - oy):.2f} {'down' if ry > oy else 'up'}")
            out.append((math.hypot(rx - ox, ry - oy) * 10, "move the head " + " and ".join(where) + " in our picture"))
    stops = math.log2(max(1e-4, ref["linear"]) / max(1e-4, our["linear"]))
    if abs(stops) > 0.25:
        out.append((abs(stops), f"{'brighten' if stops > 0 else 'darken'} by {abs(stops):.1f} stops "
                                f"(light and exposure x {2 ** stops:.2f})"))
    if abs(ref["contrast"] - our["contrast"]) > 0.035:
        out.append((abs(ref["contrast"] - our["contrast"]) * 10,
                    f"{'more' if ref['contrast'] > our['contrast'] else 'less'} contrast "
                    f"({our['contrast']:.2f} against {ref['contrast']:.2f})"))
    if abs(ref["crushed"] - our["crushed"]) > 0.12:
        out.append((abs(ref["crushed"] - our["crushed"]) * 3, f"{'deeper blacks, less fill' if ref['crushed'] > our['crushed'] else 'lift the shadows'} "
                                                              f"(black share {our['crushed']:.0%} against {ref['crushed']:.0%})"))
    warm, green = ref["b"] - our["b"], our["a"] - ref["a"]
    if abs(warm) > 4:
        out.append((abs(warm) / 8, f"{'warmer' if warm > 0 else 'cooler, bluer'} (b {our['b']:.0f} against {ref['b']:.0f})"))
    if abs(green) > 4:
        out.append((abs(green) / 8, f"{'greener' if ref['a'] < our['a'] else 'more red/magenta'} (a {our['a']:.0f} against {ref['a']:.0f})"))
    if abs(ref["chroma"] - our["chroma"]) > 5:
        out.append((abs(ref["chroma"] - our["chroma"]) / 10,
                    f"{'more' if ref['chroma'] > our['chroma'] else 'less'} saturated ({our['chroma']:.0f} against {ref['chroma']:.0f})"))
    for colour in ref["palette"]:
        if colour["share"] >= 0.12 and colour["name"] not in ("black", "grey"):
            if not any(c["name"] == colour["name"] and c["share"] >= colour["share"] * 0.3 for c in our["palette"]):
                out.append((colour["share"] * 4, f"the reference is {colour['share']:.0%} {colour['name']} "
                                                 f"(rgb {colour['rgb']}); ours has almost none"))
    diff = np.array(ref["light_grid"]) - np.array(our["light_grid"])
    worst = int(np.argmax(np.abs(diff)))
    if abs(diff[worst]) > 0.1:
        names = ("far left", "left", "right", "far right"), ("top", "middle", "bottom")
        out.append((abs(float(diff[worst])) * 6, f"{names[1][worst // 4]} {names[0][worst % 4]} is "
                                                 f"{'darker' if diff[worst] > 0 else 'brighter'} than the reference by {abs(diff[worst]):.2f}"))
    for lamp in ref["sources"][:2]:
        if lamp["area"] >= 0.002 and not any(math.dist(lamp["at"], o["at"]) < 0.22 for o in our["sources"]):
            out.append((1.0 + lamp["area"] * 20, f"add a {lamp['name']} light source near {lamp['at'][0]:.2f} across, "
                                                 f"{lamp['at'][1]:.2f} down"))
    depth = ref["sharp_ratio"] / our["sharp_ratio"]
    if depth > 1.8 or depth < 0.55:
        out.append((abs(math.log(depth)) / 2, "blur the surroundings more (open the aperture: lower f-stop)" if depth > 1
                    else "keep more of the surroundings sharp (higher f-stop, more set detail at the edges)"))
    return sorted(out, key=lambda item: -item[0])


# ---- films -----------------------------------------------------------------------------------------------

def film_facts(path) -> dict:
    video = cv2.VideoCapture(str(path))
    fps, count = video.get(cv2.CAP_PROP_FPS), int(video.get(cv2.CAP_PROP_FRAME_COUNT))
    width, height = int(video.get(cv2.CAP_PROP_FRAME_WIDTH)), int(video.get(cv2.CAP_PROP_FRAME_HEIGHT))
    video.release()
    if not fps or count < 1:
        raise MatchError(f"cannot read the film {path}")
    return {"fps": fps, "frames": count, "seconds": count / fps, "size": [width, height]}


def decode(path, size):
    """(fps, every frame as RGB at `size`)."""
    video = cv2.VideoCapture(str(path))
    fps = video.get(cv2.CAP_PROP_FPS) or 30.0
    frames = []
    while True:
        ok, frame = video.read()
        if not ok:
            break
        frames.append(fit(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), size))
    video.release()
    if not frames:
        raise MatchError(f"no frames in {path}")
    return fps, frames


def motion(frames, fps) -> dict:
    """The camera's drift and zoom through one shot, per second, and how much the picture moves."""
    if len(frames) < 3:
        return {"pan": 0.0, "tilt": 0.0, "zoom": 0.0, "energy": 0.0}
    greys = [cv2.cvtColor(cv2.resize(f, (160, 90), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY) for f in frames]
    step = max(1, int(round(fps / 10)))
    ys, xs = np.mgrid[0:90, 0:160].astype(np.float32)
    rx, ry = xs - 79.5, ys - 44.5
    radius = np.maximum(np.hypot(rx, ry), 1.0)
    pans, tilts, zooms, energy, span = [], [], [], [], 0.0
    for i in range(0, len(greys) - step, step):
        a, b = greys[i], greys[i + step]
        flow = cv2.calcOpticalFlowFarneback(a, b, None, 0.5, 3, 15, 3, 5, 1.2, 0)
        grain = np.abs(cv2.Sobel(a, cv2.CV_32F, 1, 0)) + np.abs(cv2.Sobel(a, cv2.CV_32F, 0, 1))
        seen = grain > max(24.0, float(np.percentile(grain, 70)))     # flat parts tell nothing about movement
        if seen.sum() < 200:
            seen = np.ones_like(seen)
        dx, dy = float(np.median(flow[..., 0][seen])), float(np.median(flow[..., 1][seen]))
        radial = ((flow[..., 0] - dx) * rx + (flow[..., 1] - dy) * ry) / radius / radius
        pans.append(dx / 160)
        tilts.append(dy / 90)
        zooms.append(float(np.median(radial[seen & (radius > 12)])) if (seen & (radius > 12)).any() else 0.0)
        energy.append(float(np.abs(b.astype(np.float32) - a.astype(np.float32)).mean()) / 255)
        span += step / fps
    span = max(span, 1e-3)
    return {"pan": round(sum(pans) / span, 4), "tilt": round(sum(tilts) / span, 4), "zoom": round(sum(zooms) / span, 4),
            "energy": round(float(np.mean(energy)) * fps / step, 4)}


def motion_score(ref, our) -> float:
    camera = math.hypot(math.hypot(ref["pan"] - our["pan"], ref["tilt"] - our["tilt"]), (ref["zoom"] - our["zoom"]) * 1.5)
    amount = abs(math.log((ref["energy"] + 0.03) / (our["energy"] + 0.03)))
    return round(0.6 * score(camera, 0.3) + 0.4 * score(amount, math.log(4.0)), 1)


def motion_advice(ref, our) -> list:
    out = []
    for key, forward, back in (("zoom", "push in", "pull out"), ("pan", "picture drifts right", "picture drifts left"),
                               ("tilt", "picture drifts down", "picture drifts up")):
        d = ref[key] - our[key]
        if abs(d) > 0.04:
            out.append((abs(d) * 8, f"camera: {forward if d > 0 else back} {abs(d) * 100:.0f}% of the picture per second more"))
    if abs(math.log((ref["energy"] + 0.03) / (our["energy"] + 0.03))) > 0.6:
        out.append((1.0, f"{'more' if ref['energy'] > our['energy'] else 'less'} movement in the shot "
                         f"({our['energy']:.2f} against {ref['energy']:.2f})"))
    return out


def find_cuts(frames) -> list:
    """Frame numbers (from 0) where a new picture starts."""
    from . import qa_video
    greys = np.stack([cv2.cvtColor(cv2.resize(f, (96, 54)), cv2.COLOR_RGB2GRAY) for f in frames])
    return [int(i) for i in qa_video.find_cuts(greys)]


def cut_score(wanted, ours, slack=0.25) -> dict:
    """Cut times against cut times, in seconds."""
    if not wanted:
        return {"score": 100.0 if not ours else 0.0, "off": [], "extra": len(ours), "missing": 0}
    off = []
    for t in wanted:
        nearest = min(ours, key=lambda o: abs(o - t)) if ours else None
        off.append({"at_s": round(t, 3), "ours_s": None if nearest is None else round(nearest, 3),
                    "late_s": None if nearest is None else round(nearest - t, 3)})
    missing = sum(1 for o in off if o["late_s"] is None or abs(o["late_s"]) > slack)
    extra = sum(1 for o in ours if all(abs(o - t) > slack for t in wanted))
    per = [score(abs(o["late_s"]), slack) if o["late_s"] is not None else 0.0 for o in off]
    value = sum(per) / len(per) * (len(wanted) / (len(wanted) + extra))
    return {"score": round(value, 1), "off": off, "extra": extra, "missing": missing}


def flashes(brightness, fps, rise=0.03) -> list:
    """Lightning and other flashes in a film's per-frame brightness: [{from_s, to_s, peak_s, strength}] where the picture
    is at least `rise` brighter than the dim level around it. strength is the peak over that level (1 = unchanged)."""
    values = np.asarray(brightness, float)
    reach = int(round(fps * 0.8))
    dim = np.array([np.percentile(values[max(0, i - reach):i + reach + 1], 15) for i in range(len(values))])
    lit = values > dim + rise
    found, i = [], 0
    while i < len(lit):
        if not lit[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(lit) and lit[j + 1]:
            j += 1
        peak = i + int(np.argmax(values[i:j + 1]))
        found.append({"from_s": round(i / fps, 3), "to_s": round((j + 1) / fps, 3), "peak_s": round(peak / fps, 3),
                      "strength": round(float(values[peak] / max(1e-3, dim[peak])), 2)})
        i = j + 1
    return found


def flash_curve(frames, fps, step=2) -> list:
    """[[time, strength 0 to 1]] of a lightning-lit film: how far each frame's brightness and blue excess rise above the
    calm level, the strongest flash being 1. Key a flash lamp with it and it follows the reference frame by frame."""
    bright = np.array([float(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY).mean()) / 255 for f in frames])
    blue = np.array([float(f[..., 2].mean() - f[..., 0].mean()) / 255 for f in frames])
    rise = []
    for series in (bright, blue):
        calm = float(np.percentile(series, 30))
        above = np.clip(series - calm, 0, None)
        rise.append(above / above.max() if above.max() > 0.02 else np.zeros_like(above))
    both = np.maximum(rise[0] * 0.6 + rise[1] * 0.4, 0)
    both = np.where(both < 0.06, 0.0, both)
    return [[round(i / fps, 3), round(float(both[i]), 3)] for i in range(0, len(both), step)]


# ---- sound -----------------------------------------------------------------------------------------------

def loudness_line(path, window=0.25) -> list:
    """The film's loudness every `window` seconds, in dB below full scale."""
    done = subprocess.run([str(deliver.FFMPEG), "-v", "error", "-nostdin", "-i", str(path), "-vn", "-ac", "1", "-ar",
                           "22050", "-f", "f32le", "-"], capture_output=True, timeout=600)
    wave = np.frombuffer(done.stdout, np.float32)
    n = int(22050 * window)
    return [round(float(10 * np.log10(np.mean(np.square(wave[i:i + n], dtype=np.float64)) + 1e-10)), 2)
            for i in range(0, len(wave) - n + 1, n)]


def sound_facts(path) -> dict:
    line = loudness_line(path)
    if not line:
        return {"line": [], "lufs": None, "peak": None}
    lufs, peak = deliver.measure_loudness(path)
    return {"line": line, "lufs": lufs, "peak": peak}


def sound_score(ref, our) -> dict:
    if not ref.get("line") or not our.get("line"):
        return {"score": None if not ref.get("line") else 0.0, "advice": ["our film has no sound"] if ref.get("line") else []}
    n = min(len(ref["line"]), len(our["line"]))
    a, b = np.maximum(np.array(ref["line"][:n]), -50), np.maximum(np.array(our["line"][:n]), -50)
    shape = clamp(float(np.corrcoef(a, b)[0, 1])) if a.std() > 0.1 and b.std() > 0.1 else 0.0
    wanted, got = (-70.0 if v.get("lufs") is None else v["lufs"] for v in (ref, our))
    level = abs(wanted - got)
    advice = []
    if level > 2:
        advice.append(f"{'louder' if wanted > got else 'quieter'} by {level:.1f} LU ({got} against {wanted} LUFS)")
    relative = (a - np.median(a)) - (b - np.median(b))
    for i in sorted(np.argsort(-np.abs(relative))[:5]):
        if abs(relative[i]) > 7:
            advice.append(f"at {i * 0.25:.2f} s the reference is {'louder' if relative[i] > 0 else 'quieter'} "
                          f"against its own level by {abs(relative[i]):.0f} dB")
    length = abs(len(ref["line"]) - len(our["line"])) * 0.25
    if length > 0.5:
        advice.append(f"sound length differs by {length:.1f} s")
    return {"score": round(0.6 * 100 * shape + 0.4 * score(level, 10.0), 1), "advice": advice}


# ---- the reference's target ------------------------------------------------------------------------------

def shot_spans(source, seconds, shots_file=None, frames=None, fps=None) -> list:
    """[(start_s, end_s)] from a deep-watch timeline or shot list, else from the cuts found in the film."""
    if shots_file:
        data = json.loads(Path(shots_file).read_text(encoding="utf-8"))
        listed = data.get("shots") or []
        if not listed:
            raise MatchError(f"no shots in {shots_file}")
        starts = [s.get("start_s", s.get("start")) for s in listed]
    else:
        starts = [0.0] + [i / fps for i in find_cuts(frames)]
    starts = sorted({round(float(s), 3) for s in starts})
    ends = starts[1:] + [round(seconds, 3)]
    return [(a, b) for a, b in zip(starts, ends) if b - a > 1e-3]


def camera_cuts(shots) -> list:
    """The starts of the shots the camera really cuts into (a boundary that is only light has camera_cut false)."""
    return [s["start_s"] for s in shots[1:] if s.get("camera_cut", True)]


def mark_camera_cuts(shots, frames, fps) -> list:
    """Set camera_cut on every shot after the first: false when the view is the same across the boundary."""
    for shot in shots[1:]:
        first = int(round(shot["start_s"] * fps))
        if 0 < first < len(frames):
            shot["camera_cut"] = not qa_video.same_view(frames[first - 1], frames[first])
    return shots


def moments(start, end) -> list:
    return [round(start + (end - start) * m, 3) for m in MOMENTS]


def box_of(text) -> list:
    values = [round(float(v), 4) for v in (text if isinstance(text, (list, tuple)) else text.split(","))]
    if len(values) != 4 or values[2] <= values[0] or values[3] <= values[1] or min(values) < -0.5 or max(values) > 1.5:
        raise MatchError(f"a box is x0,y0,x1,y1 as shares of the picture, y down, not {text}")
    return values


def merge_boxes(target, boxes) -> dict:
    """The annotations: per shot "start" / "end" head (and subject) boxes, what the shot shows and what ours shows."""
    if boxes.get("schema") != BOXES:
        raise MatchError(f"boxes: schema must be {BOXES}")
    by_number = {s["no"]: s for s in target["shots"]}
    for entry in boxes.get("shots", []):
        shot = by_number.get(entry.get("no"))
        if shot is None:
            raise MatchError(f"boxes name shot {entry.get('no')}, the target has {len(by_number)} shots")
        for moment in ("start", "end"):
            if moment in entry:
                shot.setdefault("boxes", {})[moment] = {k: box_of(v) for k, v in entry[moment].items()}
        for key in ("shows", "ours", "size", "place", "turn", "looks", "moves"):
            if key in entry:
                shot[key] = entry[key]
    return target


def box_at(shot, t, kind="head"):
    """The reference's box at time t of a shot, blended between its start and end annotations, or None."""
    boxes = shot.get("boxes") or {}
    first, last = boxes.get("start", {}).get(kind), boxes.get("end", {}).get(kind)
    if first is None and last is None:
        return None
    first, last = first or last, last or first
    lo, hi = moments(shot["start_s"], shot["end_s"])[0], moments(shot["start_s"], shot["end_s"])[-1]
    share = clamp((t - lo) / max(1e-6, hi - lo))
    return [round(a + (b - a) * share, 4) for a, b in zip(first, last)]


def read_reference(path, shots_file=None, boxes_file=None) -> tuple:
    """(target, {time: picture}) of a reference film or picture."""
    path = Path(path)
    if path.suffix.lower() in PICTURE:
        raw = read_picture(path)
        size = (WIDTH, int(round(WIDTH * raw.shape[0] / raw.shape[1] / 2) * 2))
        picture = fit(raw, size)
        shot = {"no": 1, "start_s": 0.0, "end_s": 0.0, "frames": [dict(measure_picture(picture), t=0.0)]}
        target = {"schema": TARGET, "source": path.name, "kind": "image", "seconds": 0.0, "size": list(size), "shots": [shot]}
        pictures = {0.0: picture}
    else:
        facts = film_facts(path)
        size = (WIDTH, int(round(WIDTH * facts["size"][1] / facts["size"][0] / 2) * 2))
        fps, frames = decode(path, size)
        seconds = len(frames) / fps
        shots, pictures = [], {}
        for number, (a, b) in enumerate(shot_spans(path, seconds, shots_file, frames, fps), 1):
            measured = []
            for t in moments(a, b):
                picture = frames[min(len(frames) - 1, int(t * fps))]
                pictures[t] = picture
                measured.append(dict(measure_picture(picture), t=t))
            inside = frames[int(round(a * fps)):max(int(round(a * fps)) + 1, int(round(b * fps)))]
            shots.append({"no": number, "start_s": a, "end_s": b, "frames": measured, "motion": motion(inside, fps)})
        wide = qa_video.grey_frames(path, 960, int(round(960 * size[1] / size[0] / 2) * 2))
        mark_camera_cuts(shots, wide, fps)
        target = {"schema": TARGET, "source": path.name, "kind": "video", "seconds": round(seconds, 3),
                  "fps": round(fps, 3), "size": list(size), "shots": shots, "sound": sound_facts(path)}
    if boxes_file:
        merge_boxes(target, json.loads(Path(boxes_file).read_text(encoding="utf-8")))
    return target, pictures


def load_target(path) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != TARGET or not data.get("shots"):
        raise MatchError(f"{path} is not a match target ({TARGET})")
    return data


# ---- sheets ----------------------------------------------------------------------------------------------

def label(rgb, text, colour=(255, 255, 255), at=(6, 18), scale=0.45):
    cv2.putText(rgb, text, at, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(rgb, text, at, cv2.FONT_HERSHEY_SIMPLEX, scale, colour, 1, cv2.LINE_AA)
    return rgb


def draw_box(rgb, box, colour):
    if box is None:
        return rgb
    h, w = rgb.shape[:2]
    cv2.rectangle(rgb, (int(box[0] * w), int(box[1] * h)), (int(box[2] * w), int(box[3] * h)), colour, 1)
    return rgb


def gridded(rgb, text) -> np.ndarray:
    """The picture with a tenth grid, to read boxes from."""
    out = rgb.copy()
    h, w = out.shape[:2]
    for i in range(1, 10):
        x, y = int(w * i / 10), int(h * i / 10)
        colour = (255, 220, 0) if i == 5 else (130, 130, 130)
        cv2.line(out, (x, 0), (x, h), colour, 1)
        cv2.line(out, (0, y), (w, y), colour, 1)
        label(out, f".{i}", (255, 220, 0), (x + 1, h - 3), 0.3)
        label(out, f".{i}", (255, 220, 0), (1, y - 1), 0.3)
    return label(out, text)


def overlay(ref, our) -> np.ndarray:
    """Both pictures' edges on one dark picture: reference red, ours green, together yellow."""
    edges = [cv2.Canny(cv2.cvtColor(p, cv2.COLOR_RGB2GRAY), 40, 110) for p in (ref, our)]
    base = (cv2.cvtColor(ref, cv2.COLOR_RGB2GRAY) * 0.18).astype(np.uint8)
    out = cv2.cvtColor(base, cv2.COLOR_GRAY2RGB)
    kernel = np.ones((2, 2), np.uint8)
    red, green = (cv2.dilate(e, kernel) > 0 for e in edges)
    out[red] = (255, 60, 60)
    out[green] = (60, 255, 90)
    out[red & green] = (255, 235, 60)
    return out


def sheet(rows, path, columns_width=WIDTH):
    """rows: lists of pictures of one height; one picture file."""
    width = max(sum(p.shape[1] for p in r) for r in rows)
    lines = [np.pad(np.concatenate(r, axis=1), ((2, 2), (0, width - sum(p.shape[1] for p in r)), (0, 0))) for r in rows]
    picture = np.concatenate(lines, axis=0)
    if picture.shape[0] > 8000:
        scale = 8000 / picture.shape[0]
        picture = cv2.resize(picture, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    write_picture(path, picture)
    return path


def output_folder(path) -> Path:
    out = Path(path).resolve()
    if (paths.repo_root() / "renders").resolve() not in out.parents:
        raise MatchError("--out is a new folder under renders\\")
    if out.exists() and any(out.iterdir()):
        raise MatchError(f"{out} already has files; use a new folder")
    out.mkdir(parents=True, exist_ok=True)
    return out


# ---- our side --------------------------------------------------------------------------------------------

def our_time(shot, t, our_spans, count_matches, offset=0.0):
    """The moment in our film that answers moment t of a reference shot. offset: our film is a part of the
    reference that starts this many seconds in."""
    if offset:
        return t - offset
    if not our_spans or not count_matches:
        return t
    a, b = our_spans[shot["no"] - 1]
    share = (t - shot["start_s"]) / max(1e-6, shot["end_s"] - shot["start_s"])
    return a + (b - a) * share


def offset_of(spec) -> float:
    """Where in the reference a take starts (seconds), from its film_first frame."""
    return (spec.get("film_first", 1) - 1) / spec["fps"] if spec else 0.0


def take_spans(spec) -> list:
    fps = spec["fps"]
    return [((s["first"] - 1) / fps, s["last"] / fps) for s in takes.shots(spec)]


class Ours:
    """Our work as pictures at times: a film, one picture, or a folder of rendered frames (frame_0001.jpg ...)."""

    def __init__(self, path, size, fps=30.0, grade=None, graded_into=None):
        self.path, self.size, self.grade, self.graded_into = Path(path), size, grade, graded_into
        self.film, self.files, self.single = None, {}, None
        if self.path.is_dir():
            self.fps = fps
            for file in self.path.glob("frame_*"):
                if file.suffix.lower() in PICTURE:
                    self.files[int(file.stem.split("_")[1])] = file
            if not self.files:
                raise MatchError(f"no frame_0001 pictures in {self.path}")
        elif self.path.suffix.lower() in VIDEO:
            self.fps, self.film = decode(self.path, size)
        elif self.path.suffix.lower() in PICTURE:
            self.fps, self.single = fps, self.path
        else:
            raise MatchError(f"--ours is a film, a picture or a folder of frames, not {self.path}")

    def graded(self, file, name):
        if not self.grade:
            return file
        out = Path(self.graded_into) / f"{name}.jpg"
        if not out.exists():
            out.parent.mkdir(parents=True, exist_ok=True)
            grading.still(file, out, self.grade)
        return out

    def at(self, t, reach=0.05):
        """The picture at time t, or None when that moment was not rendered. A still of another moment is not it: light
        changes inside a shot (a flash), so only a frame within `reach` seconds counts."""
        if self.single is not None:
            return fit(read_picture(self.graded(self.single, "single")), self.size)
        if self.film is not None:
            i = int(t * self.fps)
            return self.film[i] if i < len(self.film) else None
        wanted = int(round(t * self.fps)) + 1
        number = min(self.files, key=lambda n: abs(n - wanted))
        if abs(number - wanted) > reach * self.fps:
            return None
        return fit(read_picture(self.graded(self.files[number], f"frame_{number:04d}")), self.size)

    def span(self, a, b):
        if self.film is None:
            return None
        return self.film[int(round(a * self.fps)):max(int(round(a * self.fps)) + 1, int(round(b * self.fps)))]


def head_box(view, points):
    """Our head's box in the picture (y down) from the build report's face points, or None."""
    box = moodlight.face_box(view, points)
    return None if box is None else [round(box[0], 4), round(1 - box[3], 4), round(box[2], 4), round(1 - box[1], 4)]


def frames_to_render(target, spec, per_shot=1, shot_list=None) -> list:
    """The take's frame numbers that answer the reference's moments: what to render before comparing."""
    spans = take_spans(spec)
    offset = offset_of(spec)
    same = len(spans) == len(target["shots"]) and not offset
    count = takes.frame_count(spec)
    wanted = set()
    for shot in target["shots"]:
        if shot_list and shot["no"] not in shot_list:
            continue
        listed = [f["t"] for f in shot["frames"]] if "frames" in shot else moments(shot["start_s"], shot["end_s"])
        if per_shot == 1:
            listed = [listed[len(listed) // 2]]
        for t in listed:
            frame = int(round(our_time(shot, t, spans, same, offset) * spec["fps"])) + 1
            if 1 <= frame <= count:
                wanted.add(frame)
    return sorted(wanted)


# ---- before a render: framing, cuts and moves ------------------------------------------------------------

def framing(target, spec, report) -> dict:
    """The take against the reference's boxes, cuts and camera size changes, from numbers alone."""
    path = takes.camera_path(spec)
    points = report["face_points"]
    if len(points) < len(path):
        raise MatchError("the build report is of another take (fewer face points than frames)")
    spans = take_spans(spec)
    offset = offset_of(spec)
    same = len(spans) == len(target["shots"]) and not offset
    covered = [s for s in target["shots"] if s["start_s"] < offset + spec["seconds"] - 1e-3 and s["end_s"] > offset + 1e-3]
    shots, fixes = [], []
    for shot in covered:
        scores, rows = [], []
        for t in (moments(shot["start_s"], shot["end_s"])[0], moments(shot["start_s"], shot["end_s"])[-1]):
            wanted = box_at(shot, t)
            if wanted is None:
                continue
            frame = int(clamp(round(our_time(shot, t, spans, same, offset) * spec["fps"]), 0, len(path) - 1))
            ours = head_box(path[frame], points[frame])
            value = subject_score(wanted, ours)
            scores.append(value)
            rows.append({"t": t, "frame": frame + 1, "wanted": wanted, "ours": ours, "score": value})
            if value < SHOW["near"]:
                for weight, words in advise_box(wanted, ours):
                    fixes.append((weight, f"shot {shot['no']} at {t:.2f} s: {words}"))
        shots.append({"no": shot["no"], "score": round(sum(scores) / len(scores), 1) if scores else None, "at": rows})
    cuts = cut_score([t_ - offset for t_ in camera_cuts(covered)], [a for a, _ in spans[1:]])
    meant = 1 + len(camera_cuts(covered))
    judged = [s["score"] for s in shots if s["score"] is not None]
    result = {"shots": shots, "covered": f"{len(covered)} of {len(target['shots'])} reference shots",
              "shot_count": {"reference": len(target["shots"]), "ours": len(spans)},
              "seconds": {"reference": target["seconds"], "ours": spec["seconds"]}, "cuts": cuts,
              "framing": round(sum(judged) / len(judged), 1) if judged else None}
    if len(spans) != meant:
        fixes.append((9.0, f"our take has {len(spans)} shots where the reference's camera has {meant}"))
    if abs(spec["seconds"] - target["seconds"]) > 0.25:
        fixes.append((8.0, f"our take is {spec['seconds']:.2f} s, the reference {target['seconds']:.2f} s"))
    for off in cuts["off"]:
        if off["late_s"] is None or abs(off["late_s"]) > 0.07:
            fixes.append((2.0, f"cut at {off['at_s']:.2f} s: ours is at {off['ours_s']}"))
    result["fixes"] = [words for _, words in sorted(fixes, key=lambda f: -f[0])]
    return result


def advise_box(wanted, ours) -> list:
    blank = {"linear": 1, "contrast": 0, "crushed": 0, "a": 0, "b": 0, "chroma": 0, "palette": [], "light_grid": [0] * 12,
             "sources": [], "sharp_ratio": 1}
    return advise(blank, blank, wanted, ours)


# ---- the camera that frames our head like the reference's head -------------------------------------------

def solve(points, box, view=(0.0, 0.0), lens=50.0, aspect=16 / 9, sensor=36.0) -> dict:
    """A camera (pos, look) that draws the head (face points: four corners first) inside `box`. view is
    (yaw, pitch) in degrees: yaw 0 looks at the face from the front (-Y), positive from its +X side; positive pitch
    looks down on it."""
    corners = [tuple(p) for p in points[:4]]
    centre = tuple(sum(c[i] for c in corners) / 4 for i in range(3))
    yaw, pitch = math.radians(view[0]), math.radians(view[1])
    forward = takes.unit((-math.sin(yaw) * math.cos(pitch), math.cos(yaw) * math.cos(pitch), -math.sin(pitch)))
    right = takes.unit(takes.cross(forward, (0.0, 0.0, 1.0)))
    up = takes.cross(right, forward)
    s = lens / sensor
    want_h = box[3] - box[1]
    u, v = (box[0] + box[2]) / 2, 1 - (box[1] + box[3]) / 2
    height = max(c[2] for c in corners) - min(c[2] for c in corners)
    depth = height * s * aspect / want_h
    for _ in range(12):
        rel = tuple(depth * (forward[i] + right[i] * (u - 0.5) / s + up[i] * (v - 0.5) / (s * aspect)) for i in range(3))
        pos = takes.sub(centre, rel)
        cam = {"pos": pos, "look": takes.add(pos, takes.mul(forward, depth)), "lens": lens}
        got = head_box(cam, points)
        if got is None:
            raise MatchError("the head cannot be framed from that side: try another --view or a longer lens")
        u += (box[0] + box[2]) / 2 - (got[0] + got[2]) / 2
        v += (got[1] + got[3]) / 2 - (box[1] + box[3]) / 2
        depth *= (got[3] - got[1]) / want_h
    return {"pos": [round(c, 4) for c in cam["pos"]], "look": [round(c, 4) for c in cam["look"]], "lens": lens,
            "distance_m": round(depth, 3), "box": got, "wanted": list(box)}


# ---- the reference's camera move, carried over -----------------------------------------------------------

def camera_track(path, start_s, end_s, base_s, width=960) -> list:
    """[(t, scale, x, y)]: how the reference's picture at each moment is its picture at base_s moved (x, y as shares of
    the width). Moments whose corners do not agree are left out."""
    facts = qa_video.info(path)
    height = int(round(width * facts["height"] / facts["width"] / 2) * 2)
    frames = qa_video.grey_frames(path, width, height)
    fps = facts["fps"]
    base = frames[min(len(frames) - 1, int(round(base_s * fps)))]
    out = []
    for i in range(int(round(start_s * fps)), min(len(frames), int(round(end_s * fps)))):
        moved = qa_video.picture_motion(base, frames[i])
        if moved:
            out.append((i / fps, moved["scale"], *moved["shift"]))
    if len(out) < 8:
        raise MatchError("too few moments of the reference hold the same view: is there a cut inside the range?")
    return out


def smooth_track(track, degree=2):
    """A calm curve through the measured move: t -> (scale, x, y). Wild measurements are dropped and the fit redone."""
    t = np.array([row[0] for row in track])
    fits = []
    for column in (1, 2, 3):
        values = np.array([row[column] for row in track])
        keep = np.ones(len(t), bool)
        for _ in range(3):
            line = np.polyfit(t[keep], values[keep], min(degree, int(keep.sum()) - 1))
            off = np.abs(values - np.polyval(line, t))
            keep = off <= max(3.0 * float(np.median(off[keep])), 1e-4)
        fits.append(line)
    return lambda at: tuple(float(np.polyval(line, at)) for line in fits)


def follow(move, shots, face_points, fps, start_s, end_s, lens, view, count=5, fstop=1.8) -> tuple:
    """(keys, checks): one camera move that does what `move` (t -> scale, x, y) says and frames our head like the
    reference's head boxes of `shots`. Every box gives one estimate of the camera at the move's base; their middle wins,
    so the unsteadiness of single boxes cannot make the camera jump."""
    estimates = []
    for shot in shots:
        for t in (moments(shot["start_s"], shot["end_s"])[0], moments(shot["start_s"], shot["end_s"])[-1]):
            box = box_at(shot, t)
            if box is None or not start_s <= t <= end_s:
                continue
            points = face_points[min(len(face_points) - 1, int(round(t * fps)))]
            got = solve(points, box, view=view, lens=lens)
            forward = takes.unit(takes.sub(got["look"], got["pos"]))
            right = takes.unit(takes.cross(forward, (0.0, 0.0, 1.0)))
            up = takes.cross(right, forward)
            far = takes.length(takes.sub(got["look"], got["pos"]))
            scale, x, y = move(t)
            wide = far * 36.0 / lens
            offset = takes.add(takes.mul(right, -x * wide), takes.mul(up, y * wide))
            estimates.append({"t": t, "box": box, "distance": far * scale, "look": takes.sub(got["look"], offset),
                              "forward": forward, "right": right, "up": up, "points": points})
    if not estimates:
        raise MatchError("no head box of these shots falls inside the range")
    distance = float(np.median([e["distance"] for e in estimates]))
    look = tuple(float(np.median([e["look"][i] for e in estimates])) for i in range(3))
    forward, right, up = (estimates[0][k] for k in ("forward", "right", "up"))

    def camera(t):
        scale, x, y = move(t)
        far = distance / scale
        wide = far * 36.0 / lens
        aim = takes.add(look, takes.add(takes.mul(right, -x * wide), takes.mul(up, y * wide)))
        return {"pos": takes.sub(aim, takes.mul(forward, far)), "look": aim, "lens": lens}

    keys = []
    for i in range(count):
        t = start_s + (end_s - start_s) * i / (count - 1)
        now = camera(t)
        keys.append({"t": round(t, 3), "pos": [round(v, 4) for v in now["pos"]],
                     "look": [round(v, 4) for v in now["look"]], "lens": lens, "fstop": fstop, "focus": "eyes"})
    checks = [{"t": e["t"], "score": subject_score(e["box"], head_box(camera(e["t"]), e["points"]))} for e in estimates]
    return keys, checks


def follow_take(target, ref_path, spec, report, numbers) -> tuple:
    """(new take, checks): the take's camera over these reference shots replaced by one move copied from the reference."""
    shots = [s for s in target["shots"] if s["no"] in numbers]
    if not numbers or len(shots) != len(numbers) or numbers != list(range(numbers[0], numbers[-1] + 1)):
        raise MatchError("give consecutive shot numbers of the target")
    if any(s.get("camera_cut", True) for s in shots[1:]):
        raise MatchError("the reference's camera cuts inside this range (camera_cut): follow one camera shot at a time")
    start, end = shots[0]["start_s"], min(shots[-1]["end_s"], spec["seconds"])
    old = [s for s in spec["camera"]["shots"] if start - 1e-3 <= s["from_s"] < end - 1e-3]
    if not old:
        raise MatchError("the take has no camera shot starting inside this range")
    first = old[0]["keys"][0]
    forward = takes.unit(takes.sub(first["look"], first["pos"]))
    view = (math.degrees(math.atan2(-forward[0], forward[1])), math.degrees(math.asin(-forward[2])))
    move = smooth_track(camera_track(ref_path, start, end, round((start + end) / 2, 3)))
    keys, checks = follow(move, shots, report["face_points"], spec["fps"], start, end, first.get("lens", 35.0), view,
                          fstop=first.get("fstop", 4.0))
    changed = json.loads(json.dumps({k: v for k, v in spec.items() if k != "_sword"}))
    others = [s for s in changed["camera"]["shots"] if not start - 1e-3 <= s["from_s"] < end - 1e-3]
    one = {"from_s": start, "in": old[0].get("in", {"type": "cut"}), "keys": keys}
    changed["camera"] = dict(changed["camera"], smooth_s=0.0, shots=sorted(others + [one], key=lambda s: s["from_s"]))
    return changed, checks


# ---- compare ---------------------------------------------------------------------------------------------

def compare_pictures(ref, our, ref_box=None, our_box=None) -> dict:
    """One picture pair (measured dicts)."""
    parts = {"tone": tone_score(ref, our), "colour": colour_score(ref, our), "layout": layout_score(ref, our),
             "detail": detail_score(ref, our),
             "subject": None if ref_box is None else subject_score(ref_box, our_box)}
    return {"parts": parts, "score": combine(parts), "advice": advise(ref, our, ref_box, our_box),
            "near_copy": near_copy(ref, our)}


def mean_of(values):
    values = [v for v in values if v is not None]
    return round(sum(values) / len(values), 1) if values else None


def verdict(value) -> str:
    if value is None:
        return "not judged"
    return "near" if value >= SHOW["near"] else "close" if value >= SHOW["close"] else "not yet"


def compare(target, ref_path, ours, out, spec=None, report=None, shot_list=None, tag="") -> dict:
    """Score our pictures against the reference at the same moments; sheets and a report in `out`."""
    size = tuple(target["size"])
    if target["kind"] == "image":
        ref_frames = {0.0: fit(read_picture(ref_path), size)}
    else:
        fps, film = decode(ref_path, size)
        ref_frames = {f["t"]: film[min(len(film) - 1, int(f["t"] * fps))] for s in target["shots"] for f in s["frames"]}
    spans = take_spans(spec) if spec else None
    if spans is None and ours.film is not None and target["kind"] == "video":
        found = [0.0] + [i / ours.fps for i in find_cuts(ours.film)] + [len(ours.film) / ours.fps]
        spans = list(zip(found, found[1:]))
    offset = offset_of(spec)
    same = bool(spans) and len(spans) == len(target["shots"]) and not offset
    path = takes.camera_path(spec) if spec and report else None
    shots, rows, fixes, copies = [], [], [], []
    for shot in target["shots"]:
        if shot_list and shot["no"] not in shot_list:
            continue
        results, lines = [], []
        for measured in shot["frames"]:
            t = measured["t"]
            ot = our_time(shot, t, spans, same, offset)
            if offset and not -1e-6 <= ot < spec["seconds"]:
                continue
            picture = ours.at(ot)
            if picture is None:
                continue
            ref_box = box_at(shot, t)
            our_box = None
            if ref_box is not None and path is not None:
                frame = int(clamp(round(ot * spec["fps"]), 0, len(path) - 1))
                our_box = head_box(path[frame], report["face_points"][frame])
            elif ref_box is not None and path is None:
                ref_box = None                                  # our head's place is unknown without a take
            result = compare_pictures(measured, measure_picture(picture), ref_box, our_box)
            results.append(dict(result, t=t, our_t=round(ot, 3)))
            if result["near_copy"]:
                copies.append(f"shot {shot['no']} at {t:.2f} s")
            left = draw_box(ref_frames[t].copy(), box_at(shot, t), (255, 220, 0))
            middle = draw_box(picture.copy(), our_box, (0, 220, 255))
            label(left, f"reference  shot {shot['no']}  {t:.2f} s")
            label(middle, f"ours  {ot:.2f} s   {result['score']:.0f}")
            right = label(overlay(ref_frames[t], picture), "  ".join(f"{k} {v:.0f}" for k, v in result["parts"].items()
                                                                      if v is not None), scale=0.38)
            lines.append([left, middle, right])
        if not results:
            shots.append({"no": shot["no"], "score": None, "rendered": False})
            continue
        parts = {k: mean_of([r["parts"][k] for r in results]) for k in WEIGHTS}
        moved = None
        if "motion" in shot and ours.film is not None and spans:
            a, b = spans[shot["no"] - 1] if same else (shot["start_s"], shot["end_s"])
            inside = ours.span(a, b)
            if inside:
                moved = motion(inside, ours.fps)
                parts["motion"] = motion_score(shot["motion"], moved)
        tallied = {}
        for r in results:
            for weight, words in r["advice"]:
                key = words.split("(")[0].split(" by ")[0]
                if key not in tallied or weight > tallied[key][0]:
                    tallied[key] = (weight, words)
        advice = sorted(tallied.values(), key=lambda a: -a[0])
        if parts.get("motion") is not None:
            advice += motion_advice(shot["motion"], moved)
            advice.sort(key=lambda a: -a[0])
        value = combine(parts, dict(WEIGHTS, motion=0.15))
        shots.append({"no": shot["no"], "score": value, "parts": parts, "rendered": True,
                      "advice": [words for _, words in advice[:6]], "at": [{k: r[k] for k in ("t", "our_t", "score", "parts")}
                                                                           for r in results]})
        sheet(lines, out / f"shot_{shot['no']:02d}.jpg")
        rows.append(lines[len(lines) // 2])
        fixes += [(weight * (1.5 - value / 100), f"shot {shot['no']}: {words}") for weight, words in advice[:3]]
    done = [s for s in shots if s.get("rendered")]
    if not done:
        raise MatchError("no moment of our work answers the reference: render frames at the shot times first")
    sheet(rows, out / "sheet.jpg")
    parts = {k: mean_of([s["parts"].get(k) for s in done]) for k in (*WEIGHTS, "motion")}
    result = {"schema": "bfs.match-report.v1", "label": tag, "reference": target["source"], "ours": str(ours.path),
              "shots_judged": len(done), "shots_total": len(target["shots"]), "parts": parts,
              "pictures": mean_of([s["score"] for s in done]), "shots": shots}
    film = {}
    if target["kind"] == "video" and ours.film is not None:
        ours_cuts = [a for a, _ in take_spans(spec)[1:]] if spec else [i / ours.fps for i in find_cuts(ours.film)]
        seconds = len(ours.film) / ours.fps
        part = seconds < target["seconds"] - 0.25                      # a film of only the first shots
        wanted = [t for t in camera_cuts(target["shots"]) if not part or t < seconds - 0.05]
        timing = cut_score(wanted, ours_cuts)
        film["timing"] = timing["score"]
        result["covers_s"] = round(min(seconds, target["seconds"]), 3)
        if abs(seconds - target["seconds"]) > 0.25:
            fixes.append((6.0, f"film is {seconds:.2f} s, the reference {target['seconds']:.2f} s"))
        if timing["missing"] or timing["extra"]:
            fixes.append((5.0, f"cuts: {timing['missing']} of the reference's are missing, {timing['extra']} are extra"))
        theirs = dict(target.get("sound", {}))
        if part and theirs.get("line"):
            theirs["line"] = theirs["line"][:max(1, int(seconds / 0.25))]
        heard = sound_score(theirs, sound_facts(ours.path))
        film["sound"] = heard["score"]
        fixes += [(2.0, f"sound: {words}") for words in heard["advice"]]
        result["cuts"] = timing
    result["film"] = film
    complete = len(done) == len(target["shots"])
    pictures = result["pictures"] * len(done) / len(target["shots"])       # a missing shot is not a near shot
    values = [pictures] + [v for v in film.values() if v is not None]
    result["overall"] = round(pictures * 0.7 + mean_of(values[1:]) * 0.3, 1) if len(values) > 1 else round(pictures, 1)
    result["verdict"] = verdict(result["overall"]) if complete else "not complete"
    result["fixes"] = [words for _, words in sorted(fixes, key=lambda f: -f[0])][:40]
    if copies:
        result["check"] = ("nearly the reference picture at " + ", ".join(copies) + ": make sure no reference footage or "
                           "protected design is in our frame")
    (out / "report.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    return result


# ---- history ---------------------------------------------------------------------------------------------

def history_file(target_path) -> Path:
    return paths.repo_root() / "projects" / "_match" / f"{Path(target_path).stem}_history.jsonl"


def past(path) -> list:
    if not Path(path).is_file():
        return []
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def entry_of(result, when) -> dict:
    return {"when": when, "label": result["label"], "ours": result["ours"], "overall": result["overall"],
            "shots": [result["shots_judged"], result["shots_total"]],
            "parts": {**result["parts"], **result.get("film", {})},
            "per_shot": {str(s["no"]): s["score"] for s in result["shots"] if s.get("rendered")}}


def progress(before, now) -> list:
    """Words on what came nearer or went further since the last comparison, on the same shots."""
    lines = []
    shared = sorted(set(before["per_shot"]) & set(now["per_shot"]), key=int)
    if shared:
        a = sum(before["per_shot"][k] for k in shared) / len(shared)
        b = sum(now["per_shot"][k] for k in shared) / len(shared)
        lines.append(f"same {len(shared)} shots: {a:.1f} -> {b:.1f} ({'nearer' if b > a + 0.5 else 'further' if b < a - 0.5 else 'no change'})")
        worse = [k for k in shared if now["per_shot"][k] < before["per_shot"][k] - 3]
        if worse:
            lines.append("went further: " + ", ".join(f"shot {k} {before['per_shot'][k]:.0f} -> {now['per_shot'][k]:.0f}" for k in worse))
    for key, value in now["parts"].items():
        old = before["parts"].get(key)
        if value is not None and old is not None and abs(value - old) >= 1:
            lines.append(f"{key}: {old:.0f} -> {value:.0f}")
    return lines


def remember(path, entry):
    target = saveguard.check_write_path(path, allow_overwrite=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a", encoding="utf-8", newline="\n") as ledger:
        ledger.write(json.dumps(entry) + "\n")


# ---- command line ----------------------------------------------------------------------------------------

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.match")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("read")
    r.add_argument("reference")
    r.add_argument("--out", required=True)
    r.add_argument("--shots")
    r.add_argument("--boxes")
    r.add_argument("--sheet", help="a new picture under renders\\: start and end of every shot with a grid")
    f = sub.add_parser("framing")
    f.add_argument("--target", required=True)
    f.add_argument("--take", required=True)
    f.add_argument("--report", required=True)
    s = sub.add_parser("solve")
    s.add_argument("--target", required=True)
    s.add_argument("--shot", type=int, required=True)
    s.add_argument("--report", required=True)
    s.add_argument("--view", default="0,0")
    s.add_argument("--lens", type=float, default=50.0)
    s.add_argument("--time", type=float, help="the film time whose head pose is framed (default the shot's own)")
    fw = sub.add_parser("follow", help="carry the reference's camera move into a take as one smooth shot")
    fw.add_argument("--target", required=True)
    fw.add_argument("--ref", required=True)
    fw.add_argument("--take", required=True)
    fw.add_argument("--report", required=True)
    fw.add_argument("--shots", required=True, help="consecutive reference shots without a camera cut, such as 1,2,3,4")
    fw.add_argument("--out", required=True, help="the new take")
    c = sub.add_parser("compare")
    c.add_argument("--target", required=True)
    c.add_argument("--ref", required=True)
    c.add_argument("--ours", required=True)
    c.add_argument("--out", required=True)
    c.add_argument("--take")
    c.add_argument("--report")
    c.add_argument("--grade", help="grade our still frames before comparing (a name of bfs.grade)")
    c.add_argument("--label", default="")
    c.add_argument("--shot-list", help="only these reference shots, such as 1,2,5")
    c.add_argument("--no-history", action="store_true")
    w = sub.add_parser("frames", help="the take frames to render before comparing")
    w.add_argument("--target", required=True)
    w.add_argument("--take", required=True)
    w.add_argument("--per-shot", type=int, default=1, choices=(1, 3))
    w.add_argument("--shot-list")
    fl = sub.add_parser("flashes", help="when the light flashes in a reference film")
    fl.add_argument("reference")
    fl.add_argument("--to", type=float, default=0.0, help="only up to this second")
    h = sub.add_parser("history")
    h.add_argument("--target", required=True)
    args = ap.parse_args(argv)
    try:
        read_json = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
        if args.command == "read":
            out = saveguard.prepare_write(args.out)
            target, pictures = read_reference(args.reference, args.shots, args.boxes)
            out.write_text(json.dumps(target, indent=1), encoding="utf-8")
            if args.sheet:
                path = Path(args.sheet).resolve()
                if (paths.repo_root() / "renders").resolve() not in path.parents or path.exists():
                    raise MatchError("--sheet is a new picture under renders\\")
                path.parent.mkdir(parents=True, exist_ok=True)
                rows = []
                for shot in target["shots"]:
                    row = []
                    for frame in (shot["frames"][0], shot["frames"][-1]):
                        picture = gridded(pictures[frame["t"]], f"shot {shot['no']}  {frame['t']:.2f} s")
                        row.append(draw_box(picture, box_at(shot, frame["t"]), (0, 255, 255)))
                    rows.append(row)
                sheet(rows, path)
            print(json.dumps({"target": str(out), "shots": len(target["shots"]), "seconds": target["seconds"],
                              "boxed": sum(1 for s in target["shots"] if s.get("boxes"))}))
            return 0
        if args.command == "history":
            entries = past(history_file(args.target))
            for e in entries:
                print(f"{e['when']}  {e['label'] or Path(e['ours']).name:<28} overall {e['overall']:>5}  "
                      f"shots {e['shots'][0]}/{e['shots'][1]}  " + " ".join(f"{k} {v}" for k, v in e["parts"].items() if v is not None))
            print(f"{len(entries)} comparisons")
            return 0
        if args.command == "flashes":
            fps, frames = decode(args.reference, (160, 90))
            if args.to:
                frames = frames[:int(round(args.to * fps))]
            bright = [float(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY).mean()) / 255 for f in frames]
            print(json.dumps({"flashes": flashes(bright, fps), "curve": flash_curve(frames, fps)}))
            return 0
        target = load_target(args.target)
        numbers = lambda text: {int(v) for v in text.split(",")} if text else None
        if args.command == "frames":
            print(",".join(str(f) for f in frames_to_render(target, takes.load(args.take), args.per_shot,
                                                             numbers(args.shot_list))))
            return 0
        if args.command == "framing":
            result = framing(target, takes.load(args.take), read_json(args.report))
            print(json.dumps({k: v for k, v in result.items() if k != "shots"}, indent=1))
            for shot in result["shots"]:
                if shot["score"] is not None:
                    print(f"shot {shot['no']:>2}  {shot['score']:>5}  {verdict(shot['score'])}")
            near = (result["framing"] is not None and result["framing"] >= SHOW["near"] and not result["cuts"]["missing"]
                    and result["covered"].split()[0] == result["covered"].split()[2])
            return 0 if near else 1
        if args.command == "solve":
            shot = next((x for x in target["shots"] if x["no"] == args.shot), None)
            if shot is None or not shot.get("boxes"):
                raise MatchError(f"shot {args.shot} has no boxes in the target")
            report = read_json(args.report)
            keys = []
            for t in (moments(shot["start_s"], shot["end_s"])[0], moments(shot["start_s"], shot["end_s"])[-1]):
                frame = int(clamp(round((args.time if args.time is not None else t) * report["fps"]), 0,
                                  len(report["face_points"]) - 1))
                got = solve(report["face_points"][frame], box_at(shot, t), tuple(float(v) for v in args.view.split(",")), args.lens)
                keys.append(dict(got, t=round(t, 3)))
            print(json.dumps({"shot": args.shot, "keys": keys}, indent=1))
            return 0
        if args.command == "follow":
            out = saveguard.check_write_path(args.out)
            changed, checks = follow_take(target, args.ref, takes.load(args.take), read_json(args.report),
                                          sorted(numbers(args.shots)))
            digits = out.stem.rsplit("_v", 1)
            if len(digits) == 2 and digits[1].isdigit():
                changed["version"] = int(digits[1])
            saveguard.prepare_write(out).write_text(json.dumps(changed, indent=1), encoding="utf-8")
            print(json.dumps({"take": str(out), "head_scores": checks,
                              "mean": mean_of([c["score"] for c in checks])}))
            return 0
        spec = takes.load(args.take) if args.take else None
        report = read_json(args.report) if args.report else None
        out = output_folder(args.out)
        ours = Ours(args.ours, tuple(target["size"]), spec["fps"] if spec else target.get("fps", 30.0), args.grade, out / "graded")
        result = compare(target, args.ref, ours, out, spec, report, numbers(args.shot_list), args.label)
        ledger = history_file(args.target)
        before = past(ledger)
        entry = entry_of(result, time.strftime("%Y-%m-%d %H:%M"))
        print(json.dumps({k: result[k] for k in ("overall", "verdict", "shots_judged", "shots_total", "parts", "film")}))
        for words in result["fixes"][:15]:
            print("  fix:", words)
        if "check" in result:
            print("  CHECK:", result["check"])
        if before:
            for words in progress(before[-1], entry):
                print("  since last:", words)
        if not args.no_history:
            remember(ledger, entry)
        print(f"look at {out / 'sheet.jpg'} and the shot_NN.jpg pictures")
        return 0 if result["verdict"] == "near" else 1
    except (MatchError, takes.TakeError, saveguard.SaveGuardError, grading.GradeError, OSError, ValueError, KeyError) as exc:
        print(f"match: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
