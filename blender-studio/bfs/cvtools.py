"""cvtools: small computer-vision helpers for images and videos. Each subcommand prints numbers and can write one image.

A "video" is an mp4 (read at 24-fps frame numbers whatever its own rate) or a folder of frame_NNNNN.jpg renders.
Frame numbers (--f0/--f1/--frames) are always 24-fps frame numbers. Add --json to any command for machine output.
Every image written with --out is a PNG/JPG chosen by the extension. Only numpy and OpenCV are used.

Usage (run from the repo root):

  python -m bfs.cvtools palette  <img|video> [--k 6] [--f0 0 --f1 2400] [--out swatch.png]
      Dominant colours by k-means in Lab space: hex, share of pixels, Lab. Videos are sampled evenly over f0..f1.
      e.g.  python -m bfs.cvtools palette projects/WVM/ref/WVM_ref_100s.mp4 --k 6 --out cv/palette_ref.png

  python -m bfs.cvtools compare  <imgA> <imgB> [--out diff.png]
      SSIM (11x11 gaussian, sigma 1.5, on luma), HSV colour-histogram distance (Bhattacharyya, 0 same .. 1 apart),
      mean Lab colour distance (dE) and edge-map IoU (strict, and tolerant of a 2 px shift). B is resized to A.

  python -m bfs.cvtools composition <img> [--out comp.png]
      Spectral-residual saliency, saliency and brightness centroids, rule-of-thirds score (1 = on a power point),
      horizon tilt in degrees (Hough lines, length-weighted median; + = right side lower).

  python -m bfs.cvtools silhouette <img> [--method saliency|rect|threshold] [--out sil.png]
      Foreground mask (GrabCut seeded by saliency / by a centre rectangle, or a colour-distance threshold),
      bounding box, fill ratio (mask area / bbox area), area share, centroid.

  python -m bfs.cvtools motion <video> --f0 100 --f1 148 [--out flow.png]
      Farneback optical flow between consecutive 24-fps frames. Mean magnitude, dominant direction, and the camera /
      subject split: a robust similarity transform (pan, zoom, roll) fitted to each pair is the camera; the rest is the subject.
      The image shows arrows, the subject-motion heatmap and the hue-coded flow.

  python -m bfs.cvtools sharpness <img|frames dir|video> [--f0 --f1 --step 1] [--out sheet.jpg]
      Variance of the Laplacian at a fixed 960 px width. Flags frames that are blurry in absolute terms (< --abs) or
      against their neighbours (< --rel x rolling median), so a soft frame inside a sharp shot stands out.

  python -m bfs.cvtools diffvideo <A> <B> --frames 0-480 [--shift 0] [--worst 8] [--out dir]
      Per-frame SSIM / colour distance between a reference and a remake (A and B may be an mp4 or a frames folder),
      the worst frames listed, and a side-by-side sheet (A | B | diff) of those frames. Writes diffvideo.json too.

Limits: all numbers are measured on shrunken frames (see each command) so they are for ranking and trends, not
for pixel-exact claims. Saliency/GrabCut are generic, not trained on anime; look at the written image before trusting a mask.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np

# ---------------------------------------------------------------------------------------------------------------- io


def imread(path):
    """cv2.imread that also works for non-ASCII paths on Windows."""
    data = np.fromfile(str(path), dtype=np.uint8)
    im = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    if im is None:
        raise SystemExit(f"cannot read image: {path}")
    return im


def imwrite(path, im):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(p.suffix or ".png", im)
    if not ok:
        raise SystemExit(f"cannot encode {p}")
    buf.tofile(str(p))
    return str(p)


def shrink(im, max_w=None, max_h=None):
    h, w = im.shape[:2]
    s = min((max_w or w) / w, (max_h or h) / h, 1.0)
    if s >= 1.0:
        return im
    return cv2.resize(im, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)


class FrameSource:
    """An mp4 or a folder of frame_NNNNN.jpg, addressed by 24-fps frame number, returned as BGR resized to `size`
    (None = native). Sequential reads of a video skip with grab() instead of seeking, which is much faster."""

    def __init__(self, src, size=None):
        self.src, self.size = Path(src), size
        if not self.src.exists():
            raise SystemExit(f"not found: {src}")
        if self.src.is_dir():
            self.files = {}
            for p in self.src.glob("frame_*.jpg"):
                try:
                    self.files[int(p.stem.split("_")[-1])] = p
                except ValueError:
                    pass
            self.n = (max(self.files) + 1) if self.files else 0
            self.cap, self.rf = None, 24.0
        else:
            self.cap = cv2.VideoCapture(str(self.src))
            if not self.cap.isOpened():
                raise SystemExit(f"cannot open video: {src}")
            self.rf = self.cap.get(cv2.CAP_PROP_FPS) or 24.0
            self.n = int(self.cap.get(cv2.CAP_PROP_FRAME_COUNT) / self.rf * 24)
            self._next = 0

    def get(self, f):
        if self.cap is None:
            p = self.files.get(int(f))
            im = imread(p) if p else None
        else:
            k = int(round(f / 24 * self.rf))
            if k != self._next:
                if 0 < k - self._next <= 40:
                    for _ in range(k - self._next):
                        self.cap.grab()
                else:
                    self.cap.set(cv2.CAP_PROP_POS_FRAMES, k)
            ok, im = self.cap.read()
            self._next = k + 1
            im = im if ok else None
        if im is not None and self.size:
            im = cv2.resize(im, self.size, interpolation=cv2.INTER_AREA)
        return im

    def close(self):
        if self.cap is not None:
            self.cap.release()


def is_video(path):
    p = Path(path)
    return p.is_dir() or p.suffix.lower() in (".mp4", ".mov", ".mkv", ".avi", ".webm", ".m4v")


def sample_frames(path, n, f0=0, f1=None, size=(640, 360)):
    """n evenly spaced frames of a video (or the one image)."""
    if not is_video(path):
        return [shrink(imread(path), size[0], size[1])]
    fs = FrameSource(path, size)
    f1 = fs.n if f1 is None else min(f1, fs.n)
    if f1 <= f0:
        raise SystemExit(f"empty frame range {f0}..{f1} (video has {fs.n} frames at 24 fps)")
    idx = sorted({int(round(x)) for x in np.linspace(f0, f1 - 1, num=min(n, f1 - f0))})
    out = [im for im in (fs.get(i) for i in idx) if im is not None]
    fs.close()
    if not out:
        raise SystemExit("no frames could be read")
    return out


def hexof(bgr):
    b, g, r = (int(round(float(v))) for v in bgr)
    return f"#{r:02x}{g:02x}{b:02x}"


def lab(im):
    """float32 Lab with L 0..100, a/b centred (cv2 float conversion)."""
    return cv2.cvtColor(im.astype(np.float32) / 255.0, cv2.COLOR_BGR2Lab)


def label(im, text, org=(6, 18), scale=0.5):
    cv2.putText(im, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 3, cv2.LINE_AA)
    cv2.putText(im, text, org, cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 1, cv2.LINE_AA)
    return im


# -------------------------------------------------------------------------------------------------------- measures


def ssim_map(a, b):
    """Structural similarity map of two same-size gray images (Wang et al. 2004, gaussian 11x11, sigma 1.5)."""
    a, b = a.astype(np.float32), b.astype(np.float32)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2

    def g(x):
        return cv2.GaussianBlur(x, (11, 11), 1.5, borderType=cv2.BORDER_REFLECT)

    mu_a, mu_b = g(a), g(b)
    saa, sbb, sab = g(a * a) - mu_a ** 2, g(b * b) - mu_b ** 2, g(a * b) - mu_a * mu_b
    return ((2 * mu_a * mu_b + c1) * (2 * sab + c2)) / ((mu_a ** 2 + mu_b ** 2 + c1) * (saa + sbb + c2))


def ssim(a, b):
    """Mean SSIM of two BGR or gray images (computed on luma, border of 5 px cut)."""
    ga = a if a.ndim == 2 else cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
    gb = b if b.ndim == 2 else cv2.cvtColor(b, cv2.COLOR_BGR2GRAY)
    m = ssim_map(ga, gb)
    return float(m[5:-5, 5:-5].mean()) if min(m.shape) > 12 else float(m.mean())


def hist_distance(a, b):
    """Bhattacharyya distance of HSV (hue x saturation x value 12x6x4) histograms. 0 identical, 1 disjoint."""
    def h(x):
        hs = cv2.calcHist([cv2.cvtColor(x, cv2.COLOR_BGR2HSV)], [0, 1, 2], None, [12, 6, 4], [0, 180, 0, 256, 0, 256])
        return cv2.normalize(hs, hs, 1, 0, cv2.NORM_L1).astype(np.float32)
    return float(cv2.compareHist(h(a), h(b), cv2.HISTCMP_BHATTACHARYYA))


def mean_de(a, b):
    """Mean per-pixel CIE76 colour distance (Lab) between two same-size BGR images."""
    d = lab(a) - lab(b)
    return float(np.sqrt((d ** 2).sum(-1)).mean())


def edge_map(im, lo=60, hi=160):
    g = cv2.GaussianBlur(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), (3, 3), 0)
    return cv2.Canny(g, lo, hi) > 0


def edge_scores(a, b, tol=2):
    ea, eb = edge_map(a), edge_map(b)
    union = (ea | eb).sum()
    iou = float((ea & eb).sum() / union) if union else 1.0
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * tol + 1, 2 * tol + 1))
    da, db = cv2.dilate(ea.astype(np.uint8), k) > 0, cv2.dilate(eb.astype(np.uint8), k) > 0
    # an edge pixel counts as matched when the other map has an edge within tol px
    pa = float((ea & db).sum() / max(1, ea.sum()))
    pb = float((eb & da).sum() / max(1, eb.sum()))
    f1 = 2 * pa * pb / (pa + pb) if pa + pb else 0.0
    return {"edge_iou": iou, f"edge_f1_tol{tol}": f1, "edge_px_a": int(ea.sum()), "edge_px_b": int(eb.sum())}


def saliency(im):
    """Spectral-residual saliency (Hou & Zhang 2007) plus a colour-contrast term, 0..1 at the size of im.
    The plain spectral residual only marks edges on flat anime frames, so it is blended with a Lab distance to the
    median colour of the frame border, which is what usually separates a character from its background."""
    h, w = im.shape[:2]
    small = cv2.resize(im, (128, max(8, round(128 * h / w))), interpolation=cv2.INTER_AREA)
    g = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    f = np.fft.fft2(g)
    logamp, phase = np.log(np.abs(f) + 1e-8), np.angle(f)
    res = logamp - cv2.blur(logamp.astype(np.float32), (3, 3))
    sal = np.abs(np.fft.ifft2(np.exp(res + 1j * phase))) ** 2
    sal = cv2.GaussianBlur(sal.astype(np.float32), (0, 0), 2.5)
    sal = (sal - sal.min()) / max(1e-9, sal.max() - sal.min())
    lb = lab(small)
    bw = max(2, small.shape[1] // 16)
    border = np.concatenate([lb[:bw].reshape(-1, 3), lb[-bw:].reshape(-1, 3), lb[:, :bw].reshape(-1, 3), lb[:, -bw:].reshape(-1, 3)])
    dist = np.sqrt(((lb - np.median(border, axis=0)) ** 2).sum(-1))
    dist = cv2.GaussianBlur(dist.astype(np.float32), (0, 0), 1.5)
    dist = (dist - dist.min()) / max(1e-9, dist.max() - dist.min())
    out = 0.35 * sal + 0.65 * dist
    out = (out - out.min()) / max(1e-9, out.max() - out.min())
    return cv2.resize(out, (w, h), interpolation=cv2.INTER_CUBIC).clip(0, 1)


def centroid(weights):
    h, w = weights.shape
    s = float(weights.sum())
    if s <= 0:
        return 0.5, 0.5
    ys, xs = np.mgrid[0:h, 0:w]
    return float((xs * weights).sum() / s / w), float((ys * weights).sum() / s / h)


# ------------------------------------------------------------------------------------------------------- commands


def cmd_palette(a):
    frames = sample_frames(a.src, a.samples, a.f0, a.f1, size=(320, 180))
    px = np.concatenate([lab(shrink(f, 160, 90)).reshape(-1, 3) for f in frames]).astype(np.float32)
    k = max(1, min(a.k, 16))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    cv2.setRNGSeed(1)
    _, lab_lab, cen = cv2.kmeans(px, k, None, crit, 4, cv2.KMEANS_PP_CENTERS)
    counts = np.bincount(lab_lab.ravel(), minlength=k).astype(float)
    order = np.argsort(-counts)
    cols = []
    for i in order:
        bgr = cv2.cvtColor(cen[i].reshape(1, 1, 3).astype(np.float32), cv2.COLOR_Lab2BGR).reshape(3) * 255
        cols.append({"hex": hexof(bgr.clip(0, 255)), "share": round(float(counts[i] / counts.sum()), 4),
                     "lab": [round(float(v), 1) for v in cen[i]]})
    res = {"command": "palette", "src": str(a.src), "frames_sampled": len(frames), "k": k, "colours": cols}
    if a.out:
        sw = np.zeros((80, 600, 3), np.uint8)
        x = 0
        for c in cols:
            wd = max(2, int(round(600 * c["share"])))
            rgb = tuple(int(c["hex"][i:i + 2], 16) for i in (1, 3, 5))
            sw[:, x:x + wd] = rgb[::-1]
            if wd > 70:
                label(sw, f"{c['hex']} {c['share'] * 100:.0f}%", (x + 4, 72), 0.4)
            x += wd
        res["out"] = imwrite(a.out, sw[:, :600])
    return res


def cmd_compare(a):
    ia, ib = imread(a.a), imread(a.b)
    note = None
    if ia.shape[:2] != ib.shape[:2]:
        note = f"B resized {ib.shape[1]}x{ib.shape[0]} -> {ia.shape[1]}x{ia.shape[0]}"
        ib = cv2.resize(ib, (ia.shape[1], ia.shape[0]), interpolation=cv2.INTER_AREA)
    sa, sb = shrink(ia, 960, 540), shrink(ib, 960, 540)
    res = {"command": "compare", "a": str(a.a), "b": str(a.b), "ssim": round(ssim(sa, sb), 4),
           "hist_distance": round(hist_distance(sa, sb), 4), "mean_dE": round(mean_de(sa, sb), 2)}
    res.update({k: (round(v, 4) if isinstance(v, float) else v) for k, v in edge_scores(sa, sb).items()})
    if note:
        res["note"] = note
    if a.out:
        m = ssim_map(cv2.cvtColor(sa, cv2.COLOR_BGR2GRAY), cv2.cvtColor(sb, cv2.COLOR_BGR2GRAY))
        heat = cv2.applyColorMap((np.clip(1 - m, 0, 1) * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
        sheet = np.hstack([label(sa.copy(), "A"), label(sb.copy(), "B"), label(heat, "1-SSIM (bright = different)")])
        res["out"] = imwrite(a.out, sheet)
    return res


THIRDS = {"top-left": (1 / 3, 1 / 3), "top-right": (2 / 3, 1 / 3), "bottom-left": (1 / 3, 2 / 3), "bottom-right": (2 / 3, 2 / 3)}


def horizon_tilt(im):
    """Length-weighted median angle of the long near-horizontal lines. Returns (degrees or None, n_lines, lines)."""
    s = shrink(im, 640, 360)
    h, w = s.shape[:2]
    ed = cv2.Canny(cv2.GaussianBlur(cv2.cvtColor(s, cv2.COLOR_BGR2GRAY), (5, 5), 0), 50, 150)
    lines = cv2.HoughLinesP(ed, 1, np.pi / 360, threshold=60, minLineLength=int(0.4 * w), maxLineGap=int(0.02 * w))
    ang, wt, keep = [], [], []
    for l in ([] if lines is None else lines.reshape(-1, 4)):
        x1, y1, x2, y2 = (float(v) for v in l)
        t = math.degrees(math.atan2(y2 - y1, x2 - x1))
        if t > 90:
            t -= 180
        if t < -90:
            t += 180
        if abs(t) <= 20:
            ang.append(t)
            wt.append(math.hypot(x2 - x1, y2 - y1))
            keep.append((x1 / w, y1 / h, x2 / w, y2 / h))
    if not ang:
        return None, 0, []
    ang, wt = np.array(ang), np.array(wt)
    o = np.argsort(ang)
    cw = np.cumsum(wt[o])
    med = float(ang[o][np.searchsorted(cw, cw[-1] / 2)])
    return med, len(ang), keep


def cmd_composition(a):
    im = shrink(imread(a.img), 640, 360)
    h, w = im.shape[:2]
    sal = saliency(im)
    # keep the strongest part of the map so a faint background does not drag the centroid to the middle
    cx, cy = centroid(np.where(sal >= np.percentile(sal, 85), sal, 0))
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    bx, by = centroid(g)
    name, (px, py) = min(THIRDS.items(), key=lambda kv: math.hypot(cx - kv[1][0], cy - kv[1][1]))
    d = math.hypot(cx - px, cy - py)
    tilt, nl, lines = horizon_tilt(im)
    res = {"command": "composition", "img": str(a.img), "saliency_centroid": [round(cx, 3), round(cy, 3)],
           "brightness_centroid": [round(bx, 3), round(by, 3)], "nearest_power_point": name,
           "distance_to_power_point": round(d, 3), "thirds_score": round(math.exp(-(d / 0.15) ** 2), 3),
           "offset_from_centre": [round(cx - 0.5, 3), round(cy - 0.5, 3)],
           "horizon_tilt_deg": None if tilt is None else round(tilt, 2), "horizon_lines": nl}
    if a.out:
        heat = cv2.applyColorMap((sal * 255).astype(np.uint8), cv2.COLORMAP_JET)
        o = cv2.addWeighted(im, 0.55, heat, 0.45, 0)
        for t in (1 / 3, 2 / 3):
            cv2.line(o, (int(w * t), 0), (int(w * t), h), (255, 255, 255), 1)
            cv2.line(o, (0, int(h * t)), (w, int(h * t)), (255, 255, 255), 1)
        cv2.circle(o, (int(cx * w), int(cy * h)), 8, (0, 255, 255), 2)
        cv2.drawMarker(o, (int(bx * w), int(by * h)), (255, 0, 255), cv2.MARKER_CROSS, 16, 2)
        for x1, y1, x2, y2 in lines:
            cv2.line(o, (int(x1 * w), int(y1 * h)), (int(x2 * w), int(y2 * h)), (0, 255, 0), 2)
        label(o, f"yellow=saliency magenta=brightness green=horizon {res['horizon_tilt_deg']}", (6, 18), 0.4)
        res["out"] = imwrite(a.out, o)
    return res


def largest_parts(mask, min_frac=0.01):
    n, lab_, st, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    keep = np.zeros(mask.shape, np.uint8)
    thr = min_frac * mask.size
    big = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= thr]
    if not big and n > 1:
        big = [1 + int(np.argmax(st[1:, cv2.CC_STAT_AREA]))]
    for i in big:
        keep[lab_ == i] = 1
    return keep


def silhouette_mask(im, method):
    h, w = im.shape[:2]
    if method == "threshold":
        lb = lab(im)
        bw = max(2, w // 24)
        border = np.concatenate([lb[:bw].reshape(-1, 3), lb[-bw:].reshape(-1, 3), lb[:, :bw].reshape(-1, 3), lb[:, -bw:].reshape(-1, 3)])
        dist = np.sqrt(((lb - np.median(border, axis=0)) ** 2).sum(-1))
        d8 = np.clip(dist / max(1e-6, np.percentile(dist, 99)) * 255, 0, 255).astype(np.uint8)
        _, m = cv2.threshold(cv2.GaussianBlur(d8, (5, 5), 0), 0, 1, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    else:
        mask = np.full((h, w), cv2.GC_BGD, np.uint8)
        if method == "rect":
            x0, y0 = int(0.06 * w), int(0.06 * h)
            mask[:] = cv2.GC_PR_BGD
            mask[y0:h - y0, x0:w - x0] = cv2.GC_PR_FGD
            mask[:int(0.02 * h)] = mask[-int(0.02 * h):] = cv2.GC_BGD
        else:
            s = saliency(im)
            hi, lo = np.percentile(s, 88), np.percentile(s, 45)
            mask[:] = cv2.GC_PR_BGD
            mask[s >= lo] = cv2.GC_PR_BGD
            mask[s >= hi] = cv2.GC_PR_FGD
            core = s >= np.percentile(s, 97)
            mask[core] = cv2.GC_FGD
            bw = max(2, int(0.03 * w))
            mask[:bw] = mask[-bw:] = cv2.GC_BGD
            mask[:, :bw] = mask[:, -bw:] = cv2.GC_BGD
        bgd, fgd = np.zeros((1, 65), np.float64), np.zeros((1, 65), np.float64)
        cv2.grabCut(im, mask, None, bgd, fgd, 4, cv2.GC_INIT_WITH_MASK)
        m = ((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)).astype(np.uint8)
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_CLOSE, k)
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, k)
    return largest_parts(m)


def cmd_silhouette(a):
    im = shrink(imread(a.img), 480, 270)
    h, w = im.shape[:2]
    m = silhouette_mask(im, a.method)
    ys, xs = np.nonzero(m)
    res = {"command": "silhouette", "img": str(a.img), "method": a.method, "mask_px": int(m.sum())}
    if len(xs) == 0:
        res["found"] = False
    else:
        x0, x1, y0, y1 = int(xs.min()), int(xs.max()), int(ys.min()), int(ys.max())
        bb = (x1 - x0 + 1) * (y1 - y0 + 1)
        cx, cy = centroid(m.astype(np.float32))
        res.update({"found": True, "bbox_norm": [round(x0 / w, 3), round(y0 / h, 3), round((x1 + 1) / w, 3), round((y1 + 1) / h, 3)],
                    "bbox_w_h_norm": [round((x1 - x0 + 1) / w, 3), round((y1 - y0 + 1) / h, 3)],
                    "fill_ratio": round(float(m.sum() / bb), 3), "area_share": round(float(m.mean()), 3),
                    "centroid": [round(cx, 3), round(cy, 3)]})
    if a.out:
        o = im.copy()
        o[m > 0] = (0.55 * o[m > 0] + 0.45 * np.array([0, 200, 0])).astype(np.uint8)
        cnts, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(o, cnts, -1, (0, 255, 255), 1)
        if len(xs):
            cv2.rectangle(o, (x0, y0), (x1, y1), (0, 0, 255), 2)
        res["out"] = imwrite(a.out, np.hstack([im, o]))
    return res


def flow_pair(g0, g1):
    return cv2.calcOpticalFlowFarneback(g0, g1, None, 0.5, 3, 15, 3, 5, 1.2, 0)


def camera_flow(fl):
    """Camera part of a flow field: a robust (RANSAC) similarity transform fitted to a grid of flow vectors, so a pan,
    a zoom or a roll is all explained as camera; falls back to the median flow when the fit fails. The result is the
    transform's displacement at every pixel, so what is left (flow - camera) is the independent motion."""
    h, w = fl.shape[:2]
    ys, xs = np.mgrid[8:h:12, 8:w:12]
    p0 = np.stack([xs.ravel(), ys.ravel()], 1).astype(np.float32)
    p1 = p0 + fl[ys.ravel(), xs.ravel()]
    m, inl = cv2.estimateAffinePartial2D(p0, p1, method=cv2.RANSAC, ransacReprojThreshold=1.5, maxIters=400)
    if m is None or inl is None or inl.sum() < 0.15 * len(p0):
        return np.broadcast_to(np.median(fl.reshape(-1, 2), axis=0), fl.shape).astype(np.float32)
    gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    cx = m[0, 0] * gx + m[0, 1] * gy + m[0, 2] - gx
    cy = m[1, 0] * gx + m[1, 1] * gy + m[1, 2] - gy
    return np.stack([cx, cy], -1).astype(np.float32)


def compass(dx, dy):
    if math.hypot(dx, dy) < 1e-6:
        return "none"
    ang = math.degrees(math.atan2(dy, dx))  # image coords: +y is down
    names = ["right", "down-right", "down", "down-left", "left", "up-left", "up", "up-right"]
    return names[int(((ang + 22.5) % 360) // 45)]


def cmd_motion(a):
    fs = FrameSource(a.video, size=(480, 270))
    f1 = min(a.f1 if a.f1 is not None else a.f0 + 24, fs.n)
    if f1 - a.f0 < 2:
        raise SystemExit("motion needs at least 2 frames: --f0 N --f1 M with M >= N+2")
    frames = []
    for f in range(a.f0, f1):
        im = fs.get(f)
        if im is None:
            break
        frames.append(im)
    fs.close()
    grays = [cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for f in frames]
    w = grays[0].shape[1]
    mags, cams, subj_m, vec_sum, mag_map, res_map = [], [], [], np.zeros((*grays[0].shape, 2), np.float32), 0, 0
    sub_vec = np.zeros(2)
    pairs = len(grays) - 1
    skipped = 0
    used = 0
    for i in range(pairs):
        # a pair that straddles a cut has no meaningful flow: skip it
        if hist_distance(frames[i], frames[i + 1]) > 0.5:
            skipped += 1
            continue
        used += 1
        fl = flow_pair(grays[i], grays[i + 1])
        cam_fl = camera_flow(fl)
        med = cam_fl.reshape(-1, 2).mean(0)
        res_fl = fl - cam_fl
        m = np.hypot(fl[..., 0], fl[..., 1])
        rm = np.hypot(res_fl[..., 0], res_fl[..., 1])
        mags.append(float(m.mean()))
        cams.append(med)
        subj_m.append(float(rm.mean()))
        vec_sum += fl
        mag_map = mag_map + m
        res_map = res_map + rm
        # dominant subject direction: weight each pixel's residual by its magnitude so that the moving part counts
        sub_vec += (res_fl * rm[..., None]).reshape(-1, 2).sum(0) / max(1e-6, rm.sum())
    if not used:
        raise SystemExit("every frame pair in the range is a cut; pick a range inside one shot")
    pairs = used
    cams = np.array(cams)
    cam_mag = float(np.hypot(cams[:, 0], cams[:, 1]).mean())
    mean_cam = cams.mean(0)
    sub_dir = sub_vec / pairs
    mean_all = vec_sum.reshape(-1, 2).mean(0) / pairs
    mean_mag, sub_mag = float(np.mean(mags)), float(np.mean(subj_m))
    kind = "static" if mean_mag < 0.15 else ("camera" if cam_mag > 1.5 * sub_mag else ("subject" if sub_mag > 1.5 * cam_mag else "mixed"))
    res = {"command": "motion", "video": str(a.video), "frames": [a.f0, a.f0 + len(frames)], "pairs": pairs, "cut_pairs_skipped": skipped,
           "unit": f"px per 24-fps frame step at {w} px wide", "mean_magnitude": round(mean_mag, 3),
           "max_pair_magnitude": round(float(np.max(mags)), 3), "camera_magnitude": round(cam_mag, 3),
           "camera_mean_vector": [round(float(v), 3) for v in mean_cam], "camera_direction": compass(*mean_cam),
           "subject_magnitude": round(sub_mag, 3), "subject_direction": compass(*sub_dir),
           "subject_vector": [round(float(v), 3) for v in sub_dir],
           "subject_share": round(sub_mag / max(1e-9, sub_mag + cam_mag), 3), "dominant": kind,
           "overall_direction": compass(*mean_all)}
    if a.out:
        base = frames[0].copy()
        arrows = base.copy()
        mf = vec_sum / pairs
        for y in range(12, base.shape[0], 24):
            for x in range(12, base.shape[1], 24):
                dx, dy = mf[y, x]
                if math.hypot(dx, dy) > 0.2:
                    cv2.arrowedLine(arrows, (x, y), (int(x + dx * 4), int(y + dy * 4)), (0, 255, 255), 1, tipLength=0.4)
        rmn = res_map / pairs
        heat = cv2.applyColorMap(np.clip(rmn / max(1.0, np.percentile(rmn, 99.5)) * 255, 0, 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
        hsv = np.zeros((*base.shape[:2], 3), np.uint8)
        hsv[..., 0] = ((np.arctan2(mf[..., 1], mf[..., 0]) + np.pi) / (2 * np.pi) * 179).astype(np.uint8)
        hsv[..., 1] = 255
        hsv[..., 2] = np.clip(np.hypot(mf[..., 0], mf[..., 1]) / max(1.0, np.percentile(np.hypot(mf[..., 0], mf[..., 1]), 99.5)) * 255, 0, 255).astype(np.uint8)
        hue = cv2.cvtColor(hsv, cv2.COLOR_HSV2BGR)
        label(arrows, f"mean flow ({kind})")
        label(heat, f"subject motion (cam {compass(*mean_cam)} {cam_mag:.2f}px)")
        label(hue, "flow: hue = direction")
        res["out"] = imwrite(a.out, np.hstack([arrows, heat, hue]))
    return res


def lap_var(im, width=960):
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY) if im.ndim == 3 else im
    if g.shape[1] != width:
        g = cv2.resize(g, (width, max(1, round(g.shape[0] * width / g.shape[1]))), interpolation=cv2.INTER_AREA if g.shape[1] > width else cv2.INTER_CUBIC)
    return float(cv2.Laplacian(g, cv2.CV_64F, ksize=3).var())


def cmd_sharpness(a):
    p = Path(a.src)
    items = []  # (label, image)
    if p.is_dir() and not list(p.glob("frame_*.jpg")):
        files = sorted(x for x in p.iterdir() if x.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"))
        items = [(x.name, x) for x in files]
        kind = "images"
    elif is_video(p):
        fs = FrameSource(p)
        f1 = fs.n if a.f1 is None else min(a.f1, fs.n)
        items = [(f, f) for f in range(a.f0, f1, max(1, a.step))]
        kind = "frames"
    else:
        items, kind = [(p.name, p)], "image"
    vals, thumbs = [], {}
    for lab_, ref in items:
        im = imread(ref) if isinstance(ref, Path) else fs.get(ref)
        if im is None:
            continue
        vals.append((lab_, lap_var(im)))
        if a.out:
            thumbs[lab_] = shrink(im, 320, 180)
    if kind == "frames":
        fs.close()
    if not vals:
        raise SystemExit("no frames read")
    v = np.array([x[1] for x in vals])
    med = float(np.median(v))
    roll = np.array([np.median(v[max(0, i - 4):i + 5]) for i in range(len(v))])
    flags = []
    for i, (lab_, x) in enumerate(vals):
        why = []
        if x < a.abs:
            why.append("abs")
        if len(v) > 2 and x < a.rel * roll[i]:
            why.append("rel")
        if why:
            flags.append({"item": lab_, "lap_var": round(x, 2), "vs_neighbours": round(x / max(1e-9, roll[i]), 3), "why": "+".join(why)})
    res = {"command": "sharpness", "src": str(a.src), "kind": kind, "n": len(vals), "width_px": 960,
           "lap_var_median": round(med, 2), "lap_var_min": round(float(v.min()), 2), "lap_var_max": round(float(v.max()), 2),
           "abs_threshold": a.abs, "rel_threshold": a.rel, "n_flagged": len(flags), "flagged": flags[:40]}
    if len(vals) == 1:
        res["blurry"] = bool(v[0] < a.abs)
    if a.out and thumbs:
        worst = [x[0] for x in sorted(vals, key=lambda t: t[1])[:12]]
        tiles = [label(thumbs[k].copy(), f"{k}  {dict(vals)[k]:.1f}") for k in worst]
        while len(tiles) % 4:
            tiles.append(np.zeros_like(tiles[0]))
        rows = [np.hstack(tiles[i:i + 4]) for i in range(0, len(tiles), 4)]
        res["out"] = imwrite(a.out, np.vstack(rows))
    return res


def parse_range(s):
    try:
        a, b = s.split("-")
        return int(a), int(b)
    except ValueError:
        raise SystemExit(f"--frames must look like 0-480, got {s!r}")


def cmd_diffvideo(a):
    f0, f1 = parse_range(a.frames)
    size = (480, 270)
    A, B = FrameSource(a.a, size), FrameSource(a.b, size)
    rows = []
    for f in range(f0, f1, max(1, a.step)):
        ia, ib = A.get(f), B.get(f + a.shift)
        if ia is None or ib is None:
            continue
        rows.append({"frame": f, "ssim": ssim(ia, ib), "dE": mean_de(ia, ib), "hist": hist_distance(ia, ib)})
    keep = {r["frame"]: (A, B) for r in rows}
    if not rows:
        raise SystemExit(f"no common frames in {f0}-{f1} (A has {A.n}, B has {B.n} frames; shift {a.shift})")
    s = np.array([r["ssim"] for r in rows])
    de = np.array([r["dE"] for r in rows])
    hd = np.array([r["hist"] for r in rows])
    worst = sorted(rows, key=lambda r: r["ssim"])[:a.worst]
    res = {"command": "diffvideo", "a": str(a.a), "b": str(a.b), "frames": [f0, f1], "shift_b": a.shift, "n": len(rows),
           "ssim_mean": round(float(s.mean()), 4), "ssim_min": round(float(s.min()), 4), "ssim_p10": round(float(np.percentile(s, 10)), 4),
           "dE_mean": round(float(de.mean()), 2), "dE_max": round(float(de.max()), 2), "hist_mean": round(float(hd.mean()), 4),
           "worst_by_ssim": [{"frame": r["frame"], "ssim": round(r["ssim"], 4), "dE": round(r["dE"], 2), "hist": round(r["hist"], 3)} for r in worst],
           "worst_by_colour": [{"frame": r["frame"], "dE": round(r["dE"], 2), "ssim": round(r["ssim"], 4)} for r in sorted(rows, key=lambda r: -r["dE"])[:a.worst]]}
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        tiles = []
        for r in sorted(worst, key=lambda r: r["frame"]):
            ia, ib = A.get(r["frame"]), B.get(r["frame"] + a.shift)
            m = ssim_map(cv2.cvtColor(ia, cv2.COLOR_BGR2GRAY), cv2.cvtColor(ib, cv2.COLOR_BGR2GRAY))
            heat = cv2.applyColorMap((np.clip(1 - m, 0, 1) * 255).astype(np.uint8), cv2.COLORMAP_INFERNO)
            tiles.append(np.hstack([label(ia.copy(), f"A f{r['frame']}"), label(ib.copy(), f"B f{r['frame'] + a.shift}"),
                                    label(heat, f"ssim {r['ssim']:.3f} dE {r['dE']:.1f}")]))
        if tiles:
            res["out"] = imwrite(out / "diffvideo_sheet.jpg", np.vstack(tiles))
        (out / "diffvideo.json").write_text(json.dumps({**res, "per_frame": [{k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in rows]}), encoding="utf-8")
        res["json"] = str(out / "diffvideo.json")
    A.close()
    B.close()
    return res


# ----------------------------------------------------------------------------------------------------------- main

COMMANDS = {"palette": cmd_palette, "compare": cmd_compare, "composition": cmd_composition, "silhouette": cmd_silhouette,
            "motion": cmd_motion, "sharpness": cmd_sharpness, "diffvideo": cmd_diffvideo}


def build_parser():
    p = argparse.ArgumentParser(prog="bfs.cvtools", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, *args, **kw):
        sp = sub.add_parser(name, **kw)
        sp.add_argument("--json", action="store_true", help="print JSON")
        return sp

    s = add("palette")
    s.add_argument("src")
    s.add_argument("--k", type=int, default=6)
    s.add_argument("--f0", type=int, default=0)
    s.add_argument("--f1", type=int, default=None)
    s.add_argument("--samples", type=int, default=24, help="frames sampled from a video")
    s.add_argument("--out")
    s = add("compare")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("--out")
    s = add("composition")
    s.add_argument("img")
    s.add_argument("--out")
    s = add("silhouette")
    s.add_argument("img")
    s.add_argument("--method", choices=["saliency", "rect", "threshold"], default="saliency")
    s.add_argument("--out")
    s = add("motion")
    s.add_argument("video")
    s.add_argument("--f0", type=int, default=0)
    s.add_argument("--f1", type=int, default=None)
    s.add_argument("--out")
    s = add("sharpness")
    s.add_argument("src")
    s.add_argument("--f0", type=int, default=0)
    s.add_argument("--f1", type=int, default=None)
    s.add_argument("--step", type=int, default=1)
    s.add_argument("--abs", type=float, default=60.0, help="absolute Laplacian-variance floor at 960 px width")
    s.add_argument("--rel", type=float, default=0.5, help="flag when below this fraction of the rolling median")
    s.add_argument("--out")
    s = add("diffvideo")
    s.add_argument("a")
    s.add_argument("b")
    s.add_argument("--frames", required=True, help="24-fps range, e.g. 0-480")
    s.add_argument("--step", type=int, default=1)
    s.add_argument("--shift", type=int, default=0, help="read B at frame+shift")
    s.add_argument("--worst", type=int, default=8)
    s.add_argument("--out", help="folder for the diff sheet and json")
    return p


def main(argv=None):
    a = build_parser().parse_args(argv)
    res = COMMANDS[a.cmd](a)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        for k, v in res.items():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                print(f"{k}:")
                for it in v:
                    print("  " + "  ".join(f"{kk}={vv}" for kk, vv in it.items()))
            else:
                print(f"{k}: {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
