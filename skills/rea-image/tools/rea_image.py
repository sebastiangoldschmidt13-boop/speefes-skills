"""rea_image: take a still picture apart and say how to remake its STYLE with own content."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, base64, glob, html, json, os, re, subprocess, sys

for _v in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ.setdefault(_v, "4")  # small job: do not take every core

try:
    import numpy as np
    from PIL import Image, ImageDraw
    from scipy import ndimage as ndi
except ImportError as e:
    print("missing library:", e.name)
    sys.exit(2)
try:
    import cv2
except ImportError:
    cv2 = None
if cv2 is not None:
    cv2.setNumThreads(4)

CLASSES = ["game screenshot", "game + shader", "3D render", "photo", "painting/2D", "AI generated", "composite"]
AI_NAMES = ["midjourney", "dall-e", "dall·e", "stable diffusion", "comfyui", "automatic1111", "invokeai",
            "novelai", "firefly", "imagen", "trainedalgorithmicmedia", "negative prompt", "sampler"]


# ---------- loading, cropping, metadata ----------
def load(path):
    if not os.path.isfile(path):
        print("no such file:", path)
        sys.exit(2)
    try:
        im = Image.open(path)
        im.load()
    except Exception as e:
        print("cannot read picture:", path, type(e).__name__)
        sys.exit(2)
    return im


def metadata(path, im):
    with open(path, "rb") as fh:
        raw = fh.read()
    found = {"exif": bool(im.getexif()), "xmp": b"<x:xmpmeta" in raw,
             "c2pa": b"c2pa" in raw and b"jumb" in raw, "text_chunks": {}, "generator_names": []}
    blob = ""
    for k, v in im.info.items():
        if isinstance(v, str):
            found["text_chunks"][k] = v[:300]
            blob += k + " " + v + " "
    blob += " ".join(str(v) for v in im.getexif().values())
    a = raw.find(b"<x:xmpmeta")
    if a >= 0:
        blob += raw[a:a + 20000].decode("utf-8", "ignore")
    found["generator_names"] = sorted({n for n in AI_NAMES if n in blob.lower()})
    found["ai_mark"] = bool(found["generator_names"] or found["c2pa"])
    return found


def find_picture(a):
    """Box of the real picture inside a page screenshot: (x, y, w, h), how."""
    H, W = a.shape[:2]
    edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]]).astype(int)
    keys, counts = np.unique(edge // 4, axis=0, return_counts=True)
    page = np.median(edge[(edge // 4 == keys[counts.argmax()]).all(1)], 0)
    share = (np.abs(edge - page).max(1) <= 5).mean()
    lum = page.mean()
    if share < 0.3 or 45 < lum < 235:
        return (0, 0, W, H), "whole file"
    mask = np.abs(a.astype(int) - page).max(2) > 5
    lab, n = ndi.label(ndi.binary_opening(mask, np.ones((3, 3))))
    best, area = None, 0
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if h * w > area and ndi.binary_fill_holes(lab[sl] == i).mean() > 0.7:
            best, area = sl, h * w
    if best is None or area < 0.12 * H * W:
        return (0, 0, W, H), "uncertain"
    y0, y1, x0, x1 = best[0].start, best[0].stop, best[1].start, best[1].stop
    while y1 - y0 > 20:  # a player progress bar: a thin saturated line under the picture
        r = a[y1 - 1, x0:x1].astype(int)
        if ((r[:, 0] - r[:, 1] > 90) & (r[:, 0] - r[:, 2] > 60)).mean() > 0.5:
            y1 -= 1
        else:
            break
    # a flat dark band near an end splits the picture from a title card below (or above) it
    part = a[y0:y1, x0:x1].astype(int)
    med = np.median(part, 1)
    flat = ((np.abs(part - med[:, None]).max(2) <= 4).mean(1) > 0.92) & (med.mean(1) < 45)
    n = y1 - y0
    bands = [(sl[0].start, sl[0].stop) for sl in ndi.find_objects(ndi.label(flat)[0]) if sl[0].stop - sl[0].start >= max(6, n // 40)]
    low = [b for b in bands if b[0] > 0.6 * n]
    high = [b for b in bands if b[1] < 0.25 * n]
    y0, y1 = y0 + (high[-1][1] if high else 0), y0 + (low[0][0] if low else n)
    if (x1 - x0) * (y1 - y0) > 0.97 * W * H:
        return (0, 0, W, H), "whole file"
    return (int(x0), int(y0), int(x1 - x0), int(y1 - y0)), "cut out of page"


# ---------- things the video player draws on top ----------
def player_labels(a):
    """Boxes (x, y, w, h in pixels) of a duration or episode label in the bottom right, and of a
    round arrow button at the right edge. They are not part of the picture."""
    H, W = a.shape[:2]
    Y, chroma = luma(a), a.max(2).astype(int) - a.min(2)
    out = []
    y0, x0 = int(0.7 * H), int(0.55 * W)
    lab, _ = ndi.label((Y[y0:, x0:] > 175) & (chroma[y0:, x0:] < 60), np.ones((3, 3)))
    rows = []
    glyphs = [(sl[1].start + x0, sl[0].start + y0, sl[1].stop + x0, sl[0].stop + y0) for sl in ndi.find_objects(lab)
              if 0.024 * H <= sl[0].stop - sl[0].start <= 0.12 * H and sl[1].stop - sl[1].start <= 0.09 * W]
    for g in sorted(glyphs):
        for r in rows:
            e = r[-1]
            h = max(g[3] - g[1], e[3] - e[1])
            if abs((g[1] + g[3]) - (e[1] + e[3])) < 0.6 * h and g[0] - e[2] < 1.7 * h:
                r.append(g)
                break
        else:
            rows.append([g])
    for r in sorted(rows, key=len, reverse=True):
        bx0, by0 = min(g[0] for g in r), min(g[1] for g in r)
        bx1, by1 = max(g[2] for g in r), max(g[3] for g in r)
        if len(r) < 3 or bx1 < 0.8 * W or by1 < 0.8 * H or bx1 - bx0 < 1.5 * (by1 - by0):
            continue
        p = max(2, int(0.4 * (by1 - by0)))
        X0, Y0, X1, Y1 = max(0, bx0 - p), max(0, by0 - p), min(W, bx1 + p), min(H, by1 + p)
        part = Y[Y0:Y1, X0:X1]
        plate = part[part <= 175]  # the label sits on a dark plate
        if plate.size >= 0.3 * part.size and np.percentile(plate, 80) <= 125:
            out.append((X0, Y0, X1 - X0, Y1 - Y0))
            break
    lab, _ = ndi.label(Y < 50)
    for i, sl in enumerate(ndi.find_objects(lab), 1):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if sl[1].stop >= W - 2 and 0.14 * H < h < 0.4 * H and 0.35 < w / h < 0.8 and 0.3 * H < sl[0].start + h / 2 < 0.7 * H:
            blob = lab[sl] == i
            round_left = not blob[:h // 8, :w // 4].any() and not blob[-(h // 8):, :w // 4].any()
            if round_left and 0.65 < ndi.binary_fill_holes(blob).mean() < 0.95:
                out.append((int(sl[1].start), int(sl[0].start), int(w), int(h)))
    return out


def paint_over(a, boxes, cut):
    """Fill the player labels (and the rounded corners of a cut-out) from what is around them."""
    H, W = a.shape[:2]
    m = np.zeros((H, W), np.uint8)
    for x, y, w, h in boxes:
        m[max(0, y - 2):y + h + 2, max(0, x - 2):x + w + 2] = 255
    if cut:
        r = max(4, W // 25)
        yy, xx = np.mgrid[0:r, 0:r]
        arc = (r - xx) ** 2 + (r - yy) ** 2 > r * r
        Y = luma(a)
        for ys, xs in ((slice(0, r), slice(0, r)), (slice(0, r), slice(W - 1, W - r - 1, -1)),
                       (slice(H - 1, H - r - 1, -1), slice(0, r)), (slice(H - 1, H - r - 1, -1), slice(W - 1, W - r - 1, -1))):
            c = Y[ys, xs]
            if c[0, 0] < 45 and c[r - 1, r - 1] - c[0, 0] > 25:
                part = m[ys, xs]
                part[arc & (c < 45)] = 255
                m[ys, xs] = part
    if cv2 is None or not m.any():
        return a
    return cv2.inpaint(np.ascontiguousarray(a), m, 5, cv2.INPAINT_TELEA)


# ---------- measuring ----------
def hsv(a):
    return np.asarray(Image.fromarray(a).convert("HSV")).astype(float)


def luma(a):
    return a.astype(float) @ np.array([0.299, 0.587, 0.114])


def hexc(c):
    return "#%02x%02x%02x" % tuple(int(round(float(v))) for v in c)


def palette(a, k=6):
    p = np.asarray(Image.fromarray(a).resize((160, 90))).reshape(-1, 3).astype(float)
    cen = p[np.argsort(p.sum(1))][np.linspace(0, len(p) - 1, k).astype(int)]
    for _ in range(15):
        idx = ((p[:, None] - cen[None]) ** 2).sum(2).argmin(1)
        cen = np.array([p[idx == i].mean(0) if (idx == i).any() else cen[i] for i in range(k)])
    sh = np.bincount(idx, minlength=k) / len(p)
    return [{"hex": hexc(cen[i]), "share": round(float(sh[i]), 3)} for i in np.argsort(-sh) if sh[i] > 0]


def hue_scheme(h):
    """Name the scheme from the main hue peaks of the saturated pixels."""
    deg, s, v = h[..., 0] * 360 / 255, h[..., 1], h[..., 2]
    sel = deg[(s > 80) & (v > 60)]
    if len(sel) < 0.08 * s.size:
        return "near monochrome", []
    hist = np.histogram(sel, 36, (0, 360))[0] / len(sel)
    hist = (np.roll(hist, 1) + hist + np.roll(hist, -1))
    peaks = []
    for i in np.argsort(-hist):
        d = i * 10 + 5
        if hist[i] > 0.12 and all(min(abs(d - p), 360 - abs(d - p)) > 45 for p in peaks):
            peaks.append(int(d))
    if len(peaks) <= 1:
        return "one hue family", peaks
    gap = max(min(abs(p - peaks[0]), 360 - abs(p - peaks[0])) for p in peaks[1:3])
    if len(peaks) >= 3:
        return "three or more hues", peaks[:4]
    return ("complementary" if gap > 140 else "two hues apart" if gap > 80 else "neighbouring hues"), peaks


_OCR = []  # holds the reader after the first use; [None] when it is not installed


def read_words(a, min_conf=0.6):
    """Words on the picture, with boxes as fractions. Needs rapidocr-onnxruntime (optional, local, free)."""
    if not _OCR:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _OCR.append(RapidOCR())
        except ImportError:
            _OCR.append(None)
    if _OCR[0] is None:
        return []
    H, W = a.shape[:2]
    found, _ = _OCR[0](np.ascontiguousarray(a[..., ::-1]))
    out = []
    for pts, text, conf in found or []:
        if float(conf) < min_conf or len(text.strip()) < 2:
            continue
        p = np.array(pts)
        (x0, y0), (x1, y1) = p.min(0), p.max(0)
        out.append({"words": text.strip(), "confidence": round(float(conf), 2),
                    "box": [round(float(x0 / W), 3), round(float(y0 / H), 3),
                            round(float((x1 - x0) / W), 3), round(float((y1 - y0) / H), 3)]})
    return out


def auto_subject(a, words=()):
    """A guess: the blob whose colours are least like the colours along the top and sides, words left out."""
    s = np.asarray(Image.fromarray(a).resize((192, 108), Image.LANCZOS))
    yy, xx = np.mgrid[0:108, 0:192]
    if cv2 is None:
        s = s.astype(float)
        diff = np.sqrt(((ndi.gaussian_filter(s, (2, 2, 0)) - np.median(s.reshape(-1, 3), 0)) ** 2).sum(2))
    else:
        cv2.setRNGSeed(1)
        c = cv2.cvtColor(s, cv2.COLOR_RGB2LAB).astype(float)
        edge = np.concatenate([c[:6].reshape(-1, 3), c[:, :6].reshape(-1, 3), c[:, -6:].reshape(-1, 3)])
        centres = cv2.kmeans(edge.astype(np.float32), 5, None, (3, 20, 1.0), 3, cv2.KMEANS_PP_CENTERS)[2]
        blur = ndi.gaussian_filter(c, (2, 2, 0))
        diff = np.min([np.sqrt(((blur - k) ** 2).sum(2)) for k in centres], 0)
    sal = diff * np.exp(-(((xx - 96) / 125.0) ** 2 + ((yy - 65) / 76.0) ** 2))
    for t in words:
        x, y, w, h = t["box"]
        sal[max(0, int(y * 108) - 2):int((y + h) * 108) + 3, max(0, int(x * 192) - 2):int((x + w) * 192) + 3] *= 0.1
    lab, n = ndi.label(ndi.binary_opening(sal > np.percentile(sal, 70), np.ones((3, 3))))
    if not n:
        return [0.25, 0.25, 0.5, 0.5]
    i = 1 + int(np.argmax(ndi.sum(sal, lab, range(1, n + 1))))
    ys, xs = ndi.find_objects((lab == i).astype(int))[0]
    return [round(float(v), 3) for v in (xs.start / 192, ys.start / 108, (xs.stop - xs.start) / 192, (ys.stop - ys.start) / 108)]


def subject_mask(a, box):
    H, W = a.shape[:2]
    x, y, w, h = int(box[0] * W), int(box[1] * H), max(4, int(box[2] * W)), max(4, int(box[3] * H))
    x, y = min(max(x, 0), W - 5), min(max(y, 0), H - 5)
    w, h = min(w, W - x), min(h, H - y)
    rect = np.zeros((H, W), bool)
    rect[y:y + h, x:x + w] = True
    if cv2 is None or w * h > 0.92 * W * H or luma(a).std() < 3:  # grabCut takes minutes on a flat picture
        return rect, "box only"
    cv2.setRNGSeed(1)
    m = np.zeros((H, W), np.uint8)
    cv2.grabCut(a[..., ::-1].copy(), m, (x, y, w, h), np.zeros((1, 65)), np.zeros((1, 65)), 5, cv2.GC_INIT_WITH_RECT)
    fg = ((m == 1) | (m == 3)) & rect
    fg = ndi.binary_fill_holes(ndi.binary_opening(fg))
    return (fg, "cut-out") if fg.sum() > 0.15 * rect.sum() else (rect, "box only")


def rim_halo(a, mask):
    """rim: bright band inside the subject edge. halo: bright band just outside it."""
    Y = luma(a)
    r = max(2, a.shape[1] // 160)
    grow = lambda m, n: ndi.binary_dilation(m, iterations=n)
    shrink = lambda m, n: ndi.binary_erosion(m, iterations=n, border_value=1)
    inner, core = mask & ~shrink(mask, r), shrink(mask, 3 * r)
    outer, far = grow(mask, r) & ~mask, grow(mask, 5 * r) & ~grow(mask, 3 * r)
    if min(inner.sum(), core.sum(), outer.sum(), far.sum()) < 20:
        return {"rim": 0.0, "halo": 0.0, "rim_share": 0.0, "rim_colour": None}
    hi = inner & (Y > np.percentile(Y[core], 75) + 30) & (Y > ndi.grey_dilation(Y * outer, size=2 * r + 1) + 15)
    return {"rim": round(float(np.percentile(Y[inner], 80) - np.percentile(Y[core], 80)), 1),
            "halo": round(float(np.median(Y[outer]) - np.median(Y[far])), 1),
            "rim_share": round(float(hi.sum() / inner.sum()), 3),
            "rim_colour": hexc(np.median(a[hi], 0)) if hi.sum() > 10 else None}


def sharp_grid(Y, nx=8, ny=5):
    lap = ndi.laplace(Y)
    H, W = Y.shape
    g = np.zeros((ny, nx))
    for j in range(ny):
        for i in range(nx):
            sl = (slice(j * H // ny, (j + 1) * H // ny), slice(i * W // nx, (i + 1) * W // nx))
            g[j, i] = np.abs(lap[sl]).mean() / (Y[sl].std() + 8)
    return g


def text_boxes(a, badge_zone):
    """Rows of letter-like blobs in near-white or pure yellow. No OCR: boxes only."""
    H, W = a.shape[:2]
    h = hsv(a)
    s, v, hue = h[..., 1], h[..., 2], h[..., 0] * 360 / 255
    out = []
    for name, m in (("white", (v > 232) & (s < 35)), ("yellow", (v > 225) & (s > 170) & (hue > 40) & (hue < 65))):
        lab, n = ndi.label(m)
        blobs = []
        for i, sl in enumerate(ndi.find_objects(lab), 1):
            bh, bw = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
            fill = (lab[sl] == i).mean()
            if 0.055 * H < bh < 0.35 * H and 0.08 < bw / bh < 2.6 and 0.22 < fill:
                blobs.append((sl[1].start, sl[0].start, bw, bh, i))
        rows = []
        for b in sorted(blobs):
            for r in rows:
                e = r[-1]
                if abs((b[1] + b[3]) - (e[1] + e[3])) < 0.18 * max(b[3], e[3]) and 0.6 < b[3] / e[3] < 1.6 and b[0] - (e[0] + e[2]) < 1.1 * max(b[3], e[3]):
                    r.append(b)
                    break
            else:
                rows.append([b])
        for r in rows:
            x0, y0 = min(b[0] for b in r), min(b[1] for b in r)
            x1, y1 = max(b[0] + b[2] for b in r), max(b[1] + b[3] for b in r)
            if len(r) < 4 or x1 - x0 < 3 * (y1 - y0):
                continue
            if badge_zone and x0 > 0.6 * W and y0 > 0.75 * H:
                continue
            glyph = np.isin(lab, [b[4] for b in r])
            ring = ndi.binary_dilation(glyph, iterations=max(1, H // 150)) & ~glyph
            rl = luma(a)[ring]
            outline = "dark outline or shadow" if (rl < 70).mean() > 0.45 else "no clear outline"
            out.append({"box": [round(x0 / W, 3), round(y0 / H, 3), round((x1 - x0) / W, 3), round((y1 - y0) / H, 3)],
                        "colour": name, "outline": outline, "blobs": len(r)})
    return out


def vanishing(Y):
    if cv2 is None:
        return {"lines": None, "vanishing_point": None}
    e = cv2.Canny(Y.astype(np.uint8), 80, 180)
    L = cv2.HoughLinesP(e, 1, np.pi / 180, 45, minLineLength=Y.shape[1] // 8, maxLineGap=4)
    if L is None:
        return {"lines": 0, "vanishing_point": None}
    L = L.reshape(-1, 4).astype(float)[:80]
    d = L[:, 2:] - L[:, :2]
    ang = np.degrees(np.arctan2(d[:, 1], d[:, 0])) % 180
    keep = (np.abs(ang - 90) > 8) & (ang > 6) & (ang < 174)
    L, d = L[keep], d[keep]
    n = np.stack([-d[:, 1], d[:, 0]], 1) / (np.linalg.norm(d, axis=1)[:, None] + 1e-9)
    c = (n * L[:, :2]).sum(1)
    size = np.array([Y.shape[1], Y.shape[0]])
    best, support = None, 0
    for i in range(len(L)):
        for j in range(i + 1, len(L)):
            m = np.array([n[i], n[j]])
            if abs(np.linalg.det(m)) < 0.25:
                continue
            x = np.linalg.solve(m, [c[i], c[j]])
            if ((x / size < -0.5) | (x / size > 1.5)).any():
                continue
            hit = int((np.abs(n @ x - c) < 0.012 * size[0]).sum())
            if hit > support:
                best, support = x / size, hit
    vp = [round(float(v), 2) for v in best] if support >= 6 and support >= 0.4 * len(L) else None
    return {"lines": int(len(keep)), "slanted": int(len(L)), "support": support, "vanishing_point": vp}


def measure(a, box=None, kind="thumbnail", cut=False):
    """All numbers of one picture (already cropped). box = subject box as fractions."""
    if a.shape[1] > 960:
        a = np.asarray(Image.fromarray(a).resize((960, round(a.shape[0] * 960 / a.shape[1])), Image.LANCZOS))
    H, W = a.shape[:2]
    labels = player_labels(a) if kind == "thumbnail" else []
    a = paint_over(a, labels, cut)
    Y, h = luma(a), hsv(a)
    by = "reviewer" if box else "guess"
    words = read_words(a)
    box = box or auto_subject(a, words)
    mask, how = subject_mask(a, box)
    bg = ~mask
    deg, sat, val = h[..., 0] * 360 / 255, h[..., 1] / 255, h[..., 2] / 255
    warm = ((deg < 70) | (deg > 330)) & (sat > 0.25)
    cool = (deg >= 150) & (deg <= 290) & (sat > 0.25)
    share = lambda m, sel: round(float(m[sel].mean()), 3) if sel.any() else 0.0
    yy, xx = np.mgrid[0:H, 0:W]
    d = np.hypot((xx - W / 2) / (W / 2), (yy - H / 2) / (H / 2))
    g = sharp_grid(Y)
    cells = np.asarray(Image.fromarray((mask * 255).astype(np.uint8)).resize((8, 5), Image.BOX)) / 255
    s_in = g[cells > 0.35].mean() if (cells > 0.35).any() else g[2, 3]
    s_out = g[cells < 0.1].mean() if (cells < 0.1).any() else g.mean()
    ys, xs = np.nonzero(mask)
    cx, cy = (xs.mean() / W, ys.mean() / H) if len(xs) else (0.5, 0.5)
    thirds = min(np.hypot(cx - i / 3, cy - j / 3) for i in (1, 2) for j in (1, 2))
    edges = np.hypot(ndi.sobel(Y, 0), ndi.sobel(Y, 1))
    flat = edges <= np.percentile(edges, 40)
    noise = float(np.median(np.abs(Y - ndi.median_filter(Y, 3))[flat]))
    gx, gy = ndi.sobel(Y, 1), ndi.sobel(Y, 0)
    strong = edges > np.percentile(edges, 92)
    ang = np.degrees(np.arctan2(np.abs(gy), np.abs(gx)))[strong]
    spec = np.abs(np.fft.rfft2(Y - Y.mean())) ** 2
    fy, fx = np.meshgrid(np.fft.fftfreq(H), np.fft.rfftfreq(W), indexing="ij")
    fine = float(spec[np.hypot(fx, fy) > 0.3].sum() / (spec.sum() + 1e-9))
    bright = val > 0.93
    near = ndi.binary_dilation(bright, iterations=max(3, W // 60)) & ~ndi.binary_dilation(bright, iterations=2)
    glow = float(Y[near].mean() - Y[~ndi.binary_dilation(bright, iterations=max(3, W // 60))].mean()) if near.any() and (~near).any() and bright.mean() < 0.4 else 0.0
    over = Y - ndi.uniform_filter(Y, 5)
    fringe = ndi.binary_dilation(strong, iterations=2) & ~strong
    sharpen = float(np.percentile(np.abs(over[fringe]), 90) / (np.percentile(np.abs(over[strong]), 90) + 1e-9)) if fringe.any() and strong.any() else 0.0
    diffs = np.abs(np.diff(Y, axis=1)).mean(0)
    on8 = diffs[7::8].mean() / (diffs.mean() + 1e-9)
    # small-size readability: does the subject still stand out at 168 px wide?
    sm = np.asarray(Image.fromarray(a).resize((168, max(1, round(H * 168 / W))), Image.LANCZOS))
    smm = np.asarray(Image.fromarray(mask).resize((168, sm.shape[0]), Image.NEAREST))
    sY = luma(sm)
    ring = ndi.binary_dilation(smm, iterations=6) & ~smm
    if smm.any() and ring.any():
        lum_d = abs(float(sY[smm].mean() - sY[ring].mean()))
        col_d = float(np.linalg.norm(sm[smm].mean(0) - sm[ring].mean(0)))
        bnd = smm ^ ndi.binary_erosion(smm)
        edge_d = float(np.hypot(ndi.sobel(sY, 0), ndi.sobel(sY, 1))[bnd].mean()) / 4
    else:
        lum_d = col_d = edge_d = 0.0
    read = int(round(100 * (1 - np.exp(-(0.5 * lum_d + 0.25 * col_d + 0.8 * edge_d + 0.25 * sY.std()) / 80))))
    # free space for text: widest calm band at the top or a side
    calm = ndi.uniform_filter(edges, max(5, W // 30)) < np.percentile(edges, 55)
    calm &= ~mask
    zones = {"top third": calm[:H // 3], "bottom third": calm[-H // 3:], "left third": calm[:, :W // 3], "right third": calm[:, -W // 3:]}
    free = {k: round(float(v.mean()), 2) for k, v in zones.items()}
    bz = (slice(int(0.85 * H), H), slice(int(0.8 * W), W))
    texts = text_boxes(a, cut)
    name, peaks = hue_scheme(h)
    f = {
        "size": [W, H], "palette": palette(a), "hue_scheme": name, "hue_peaks_deg": peaks,
        "brightness": round(float(Y.mean()) / 255, 3), "contrast": round(float(Y.std()) / 255, 3),
        "saturation": round(float(sat.mean()), 3), "dark_share": share(Y < 40, np.ones_like(mask)),
        "clipped_white": share(Y > 250, np.ones_like(mask)),
        "warm_cool": {"subject_warm": share(warm, mask), "subject_cool": share(cool, mask),
                      "back_warm": share(warm, bg), "back_cool": share(cool, bg)},
        "subject": {"box": box, "box_by": by, "mask": how, "area": round(float(mask.mean()), 3),
                    "height": round(float((ys.max() - ys.min() + 1) / H), 3) if len(ys) else 0,
                    "anchor": [round(float(cx), 3), round(float(cy), 3)], "off_centre": round(abs(float(cx) - 0.5), 3),
                    "thirds_distance": round(float(thirds), 3)},
        "subject_vs_back_brightness": round(float((Y[mask].mean() - Y[bg].mean()) / 255), 3) if mask.any() and bg.any() else 0,
        "vignette": round(float(1 - Y[d > 1.1].mean() / (Y[(d > 0.45) & (d < 0.85)].mean() + 1e-9)), 3),
        "sharpness": {"grid": [[round(float(v), 2) for v in r] for r in g], "subject_over_back": round(float(s_in / (s_out + 1e-9)), 2),
                      "top_over_bottom": round(float(g[0].mean() / (g[-1].mean() + 1e-9)), 2)},
        "edge_light": rim_halo(a, mask), "glow": round(glow, 1),
        "noise": round(noise, 2), "sharpen_ratio": round(sharpen, 2), "jpeg_blockiness": round(float(on8), 2),
        "fine_detail": round(fine, 4), "axis_edge_share": round(float(((ang < 6) | (ang > 84)).mean()), 3) if ang.size else 0.0,
        "lines": vanishing(Y), "free_space": free, "text_boxes": texts,
        "text_area": round(sum(t["box"][2] * t["box"][3] for t in texts), 3), "readability_168": read,
        "words_read": words,
    }
    if kind == "thumbnail":
        f["badge_zone"] = {"subject_covered": round(float(mask[bz].mean()), 2),
                           "text_covered": any(t["box"][0] + t["box"][2] > 0.8 and t["box"][1] + t["box"][3] > 0.85 for t in texts),
                           "note": ""}
        f["player_labels"] = [[round(x / W, 3), round(y / H, 3), round(w / W, 3), round(h_ / H, 3)] for x, y, w, h_ in labels]
    return f, a, mask


def sheet(a, f, mask, path):
    im = Image.fromarray(a)
    W, H = 640, round(a.shape[0] * 640 / a.shape[1])
    im = im.resize((W, H), Image.LANCZOS)
    g = im.copy()
    d = ImageDraw.Draw(g)
    for i in (1, 2):
        d.line([(W * i // 3, 0), (W * i // 3, H)], fill=(255, 255, 255))
        d.line([(0, H * i // 3), (W, H * i // 3)], fill=(255, 255, 255))
    b = f["subject"]["box"]
    d.rectangle([b[0] * W, b[1] * H, (b[0] + b[2]) * W, (b[1] + b[3]) * H], outline=(255, 0, 255), width=3)
    for t in f["text_boxes"]:
        x, y, w, h = t["box"]
        d.rectangle([x * W, y * H, (x + w) * W, (y + h) * H], outline=(0, 255, 0), width=2)
    for x, y, w, h in f.get("player_labels", []):
        d.rectangle([x * W, y * H, (x + w) * W, (y + h) * H], outline=(255, 60, 60), width=2)
    cx, cy = f["subject"]["anchor"]
    d.ellipse([cx * W - 6, cy * H - 6, cx * W + 6, cy * H + 6], outline=(255, 255, 0), width=3)
    grey = im.convert("L").convert("RGB")
    Y = luma(np.asarray(im))
    edge = Image.fromarray(np.clip(np.hypot(ndi.sobel(Y, 0), ndi.sobel(Y, 1)) / 3, 0, 255).astype(np.uint8)).convert("RGB")
    cut = Image.fromarray((np.asarray(g) * np.where(np.asarray(Image.fromarray(mask).resize((W, H), Image.NEAREST))[..., None], 1.0, 0.25)).astype(np.uint8))
    small = 30 + max(round(H * 320 / W), 40)
    out = Image.new("RGB", (W * 2 + 30, H * 2 + 30 + 40 + small), (40, 40, 40))
    for i, p in enumerate((g, cut, grey, edge)):
        out.paste(p, (10 + (i % 2) * (W + 10), 10 + (i // 2) * (H + 10)))
    y, x = 2 * H + 30, 10
    d = ImageDraw.Draw(out)
    for c in f["palette"]:
        w = max(1, int((W * 2 + 10) * c["share"]))
        d.rectangle([x, y, x + w, y + 30], fill=c["hex"])
        x += w
    x = 10
    for w in (320, 168, 96):
        out.paste(im.resize((w, max(1, round(H * w / W))), Image.LANCZOS), (x, y + 40))
        x += w + 20
    out.save(path, quality=90)


BLANK = {
    "filled": False, "type": "", "verdict": "", "subject_box": None, "figure_box": None, "mc_type": "", "contents": "", "story": "", "hook": "",
    "layers_back_to_front": [{"name": "", "what": "", "made": {}, "basis": "seen|inferred|unknown"}],
    "how": {"probs": {c: 0 for c in CLASSES}, "claims": [{"claim": "", "basis": "", "confidence": 0}]},
    "camera": {"fov": "", "height": "", "side": "", "tilt": "", "basis": ""},
    "subject": {"view": "", "scale": "", "anchor": "", "pose": ""},
    "light": {"key": "", "rim": "", "fill": "", "colours": [], "basis": ""},
    "background": {"type": "", "depth": "", "haze": ""},
    "grade": {"look": "", "steps": []}, "composition": "",
    "text": {"words": "", "font_feel": "", "colour": "", "outline": "", "basis": ""},
    "props": [], "tools": [{"tool": "", "evidence": "", "confidence": 0}], "tricks": [], "not_copy": [], "extra_steps": [],
}


def jdump(obj, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, ensure_ascii=False)


def jload(path):
    if not os.path.isfile(path):
        print("no such file:", path)
        sys.exit(2)
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except ValueError as e:
        print("bad JSON in", path, "-", e)
        sys.exit(1)


def parse_box(s, n=4):
    if not s:
        return None
    v = [float(x) for x in s.split(",")]
    if len(v) != n or v[2] <= 0 or v[3] <= 0:
        print("box must be x,y,w,h")
        sys.exit(1)
    return v


def files_of(patterns):
    out = []
    for p in patterns:
        out += sorted(glob.glob(p)) if any(c in p for c in "*?[") else [p]
    if not out:
        print("no picture matched")
        sys.exit(2)
    return out


def cmd_look(args):
    *srcs, outdir = args.paths
    if not srcs:
        print("give at least one picture and an out folder")
        return 1
    code = 0
    for p in files_of(srcs):
        im = load(p)
        stem = os.path.splitext(os.path.basename(p))[0]
        name = stem if len(stem) <= 40 else stem[:12]
        full = np.asarray(im.convert("RGB"))
        if args.box:
            box, how = tuple(int(v) for v in parse_box(args.box)), "given by --box"
        else:
            box, how = find_picture(full)
        x, y, w, h = box
        crop = full[y:y + h, x:x + w]
        if min(crop.shape[:2]) < 60:
            print(name, "- picture too small")
            code = 1
            continue
        d = os.path.join(outdir, name)
        os.makedirs(d, exist_ok=True)
        cut = how == "cut out of page"
        f, a, mask = measure(crop, None, args.kind, cut)
        head = {"source": os.path.abspath(p), "file": os.path.basename(p), "kind": args.kind,
                "file_size": list(im.size), "format": im.format, "crop": list(box), "crop_how": how,
                "crop_pixels": [w, h], "metadata": metadata(p, im),
                "weak_evidence": ["noise", "sharpen_ratio", "jpeg_blockiness", "fine_detail", "axis_edge_share"] if cut or w < 700 else []}
        head.update(f)
        jdump(head, os.path.join(d, "facts.json"))
        sheet(a, head, mask, os.path.join(d, "sheet.jpg"))
        rv = os.path.join(d, "review.json")
        if not os.path.exists(rv):
            jdump(BLANK, rv)
        print(f"{name}: {how} {w}x{h}, subject {head['subject']['area']:.0%}, read {head['readability_168']}")
        if how == "uncertain":
            code = 1
    return code


# ---------- report ----------
def steps_for(r, f):
    cam, sub, bg, li = r["camera"], r["subject"], r["background"], r["light"]
    text = r["text"].get("words")
    st = ["Build or pick your own world/scene (Minecraft Java with a free shader pack such as Complementary or BSL, or Blender). "
          f"Background: {bg.get('type') or 'your own'}; depth: {bg.get('depth') or 'one clear distance layer'}.",
          f"Use your own skin or character. View: {sub.get('view') or 'your choice'}; pose: {sub.get('pose') or 'readable silhouette'}.",
          f"Camera: FOV {cam.get('fov') or 'medium'}, height {cam.get('height') or 'eye level'}, side {cam.get('side') or 'front'}, tilt {cam.get('tilt') or 'none'}. "
          "In game use F1 and a free camera mod or replay mod; in Blender set the camera to these.",
          f"Place the subject at about x={f['subject']['anchor'][0]:.2f}, y={f['subject']['anchor'][1]:.2f} of the frame, filling about {f['subject']['area']:.0%} of it.",
          f"Light: key {li.get('key') or 'one clear sun'}; rim {li.get('rim') or 'optional'}; fill {li.get('fill') or 'soft ambient'}.",
          "Render subject and background as separate layers (transparent background or a plain colour key), so they can be graded apart.",
          "Composite in GIMP, Krita or Blender's compositor. Grade: " + ("; ".join(r["grade"].get("steps", [])) or r["grade"].get("look") or "match saturation and contrast below") + "."]
    st += r.get("extra_steps", [])
    if text:
        st.append("Add your own words in a free heavy font (for example Montserrat ExtraBold, OFL); feel: " + (r["text"].get("font_feel") or "bold sans") + ".")
    st.append("Export 1280x720, check it at 168 px wide, keep the bottom right corner free, then run `compare`.")
    return st


def recipe(r, f):
    out = {"camera": {k: r["camera"].get(k, "") for k in ("fov", "height", "side", "tilt")},
            "subject": {"view": r["subject"].get("view", ""), "scale": f["subject"]["area"], "anchor": f["subject"]["anchor"], "pose": r["subject"].get("pose", "")},
            "light": {k: r["light"].get(k, [] if k == "colours" else "") for k in ("key", "rim", "fill", "colours")},
            "background": {k: r["background"].get(k, "") for k in ("type", "depth", "haze")},
            "palette": f["palette"],
            "grade": {"look": r["grade"].get("look", ""), "steps": r["grade"].get("steps", []), "saturation": f["saturation"],
                      "contrast": f["contrast"], "brightness": f["brightness"], "vignette": f["vignette"]},
            "text": dict(r["text"], area=f["text_area"]),
            "tricks": r.get("tricks", [])}
    if r.get("mc_type"):
        out["minecraft"] = {"type": r["mc_type"], "figure_box": r.get("figure_box")}
    return out


def said_no(text):
    return bool(re.match(r"\s*(no|none|not|unknown)\b", str(text or "").lower()))


def has_word(word, text):
    return bool(re.search(rf"\b{word}\b", text))


def words_for(r, f):
    """Plain sentences for numbers that were printed as raw data before."""
    out = {}
    vp = f["lines"]["vanishing_point"]
    out["vanish"] = f"lines meet near x={vp[0]}, y={vp[1]} of the frame (weak)" if vp else "no clear vanishing point"
    calm = [f"{k} {v:.0%}" for k, v in sorted(f["free_space"].items(), key=lambda kv: -kv[1])]
    out["calm"] = "calm space for text, most first: " + ", ".join(calm)
    bz = f.get("badge_zone")
    if not bz:
        out["badge"] = "bottom right corner: not checked"
    else:
        hit = [t for t, on in (("the subject", bz["subject_covered"] > 0.15), ("text", bz["text_covered"])) if on]
        out["badge"] = f"the duration label would cover {' and '.join(hit)}" if hit else "bottom right corner is free"
        if f.get("player_labels"):
            out["badge"] += "; a player label was on the picture, it was painted over before measuring"
    v = f["vignette"]
    out["vignette"] = f"corners darker than the middle by {v:.0%}" if v >= 0 else f"corners brighter than the middle by {-v:.0%}"
    el = f["edge_light"]
    out["edge"] = f"Measured: {el['rim_share']:.0%} of the subject edge is bright" + (f" (colour {el['rim_colour']})" if el["rim_colour"] else "")
    out["edge"] += f"; just outside the edge is {abs(el['halo'])} luma steps {'brighter' if el['halo'] >= 0 else 'darker'} than further out"
    if el["rim_share"] > 0.1 and said_no(r["light"].get("rim")):
        out["edge"] += ". The reviewer sees no rim light: here the number counts pale surfaces at the edge, not a light"
    return out


def mc_lines(r, f):
    """One line per part: what was judged and which plan field of mc_thumb.py makes it."""
    t = r.get("mc_type")
    if not t:
        return []
    box, cam, li, bg = r.get("figure_box"), r["camera"], r["light"], r["background"]
    say = lambda v: v or "not judged"
    seen = ", ".join(f"{k} {cam[k]}" for k in ("fov", "height", "side", "tilt") if cam.get(k))
    rim = str(li.get("rim") or "")
    return [f"Picture type: {t}. Start the plan: `rea_image.py mc OUT/name plan.json --words \"YOUR WORDS\"` (tool mc_thumb.py of the sister skill mc-thumbnail, which renders with Blender).",
            f"Camera: {say(seen)}. Plan field `camera` (at, look, fov).",
            f"Light: key {say(li.get('key'))}; fill {say(li.get('fill'))}. Plan field `lights`.",
            f"Glow edge on the figure: {say(rim)}. Plan field `rim` (colour, width, power, side)" + ("; keep it weak." if said_no(rim) else "; a soft halo behind the figure is `glow`, a hard line is `outline`."),
            f"Background: {say(bg.get('type'))}; depth {say(bg.get('depth'))}; haze {say(bg.get('haze'))}. Plan fields `sky` and `back` (land, floor, crowds, fog).",
            "Figure size: " + (f"own figure about {box[3]:.0%} of the frame height, its middle at x={box[0] + box[2] / 2:.2f}" if box else "not judged") + ". Set by the `camera` distance and `front.figures` (at, scale).",
            "Words: " + ("own words, " + ", ".join(str(r["text"][k]) for k in ("font_feel", "colour", "outline") if r["text"].get(k)) if r["text"].get("words") else "none on the reference") + ". Plan field `words`."]


def sections(r, f):
    """One list drives both report formats. A block is a str, a list (bullets) or a tuple table."""
    wc, el, sh, md = f["warm_cool"], f["edge_light"], f["sharpness"], f["metadata"]
    probs = sorted(r["how"]["probs"].items(), key=lambda kv: -kv[1])
    w = words_for(r, f)
    layers = [("layer (back to front)", "what", "how it was made (guess)", "basis")]
    layers += [(l["name"], l["what"], ", ".join(f"{k} {v:.0%}" for k, v in l.get("made", {}).items()), l.get("basis", "")) for l in r["layers_back_to_front"]]
    marks = ", ".join(md["generator_names"]) or ("C2PA block" if md["c2pa"] else "none found")
    return [
        ("Verdict", [r["verdict"]]),
        ("What is in it", [r["contents"], f"Story: {r['story']}", f"Hook: {r['hook']}", "Props: " + (", ".join(r.get("props", [])) or "none")]),
        ("Layers", [tuple(layers)]),
        ("Light", [[f"{k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in r["light"].items()] + [w["edge"], f"Glow round bright areas: {f['glow']} luma steps"]]),
        ("Colour", [f"{f['hue_scheme']}; saturation {f['saturation']:.0%}, brightness {f['brightness']:.0%}, contrast {f['contrast']:.0%}, {w['vignette']}.",
                    "Palette: " + ", ".join(f"{c['hex']} {c['share']:.0%}" for c in f["palette"]),
                    f"Warm/cool share: subject {wc['subject_warm']:.0%}/{wc['subject_cool']:.0%}, background {wc['back_warm']:.0%}/{wc['back_cool']:.0%}.",
                    f"Grade: {r['grade'].get('look', '')}"]),
        ("Composition", [r["composition"],
                         [f"Subject ({'judged box' if f['subject']['box_by'] == 'reviewer' else 'ROUGH GUESS box, set subject_box in review.json'}): {f['subject']['area']:.0%} of the frame, its middle at x={f['subject']['anchor'][0]:.2f}, y={f['subject']['anchor'][1]:.2f}.",
                          f"Detail subject/background {sh['subject_over_back']} (flat block faces read below 1, so this is no proof of depth of field).",
                          f"Readability at 168 px: {f['readability_168']}/100.", w["vanish"].capitalize() + ".", w["calm"].capitalize() + ".", w["badge"].capitalize() + "."]]),
        ("Text", [[f"{k}: {v}" for k, v in r["text"].items() if v] or "No text.", f"Detector boxes: {len(f['text_boxes'])}, area {f['text_area']:.1%}",
                  "Read by machine (check it): " + (", ".join(f"\"{t['words']}\" {t['confidence']:.0%}" for t in f.get("words_read", [])) or "no words")]),
        ("How it was made", [tuple([("class", "probability")] + [(k, f"{v:.0%}") for k, v in probs]),
                             [f"[{c.get('basis', 'unknown')}, {c.get('confidence', 0):.0%}] {c['claim']}" for c in r["how"]["claims"]],
                             tuple([("tool (guess)", "evidence", "confidence")] + [(t["tool"], t["evidence"], f"{t.get('confidence', 0):.0%}") for t in r["tools"]]),
                             f"Metadata marks: {marks}. A screenshot or re-encode removes such marks, so none found proves nothing.",
                             f"Source file: {f['format']} {f['file_size']}, {f['crop_how']} {f['crop_pixels']}. Weak numbers here: {', '.join(f['weak_evidence']) or 'none'}."]),
        ("Do not copy", [(r.get("not_copy") or []) + ["Characters, skins, logos, channel or product names, and the exact layout of this one picture. Take the style only."]]),
        ("Recipe", ([mc_lines(r, f), "Other route, by hand, without mc_thumb.py:"] if r.get("mc_type") else []) + [steps_for(r, f), "Machine-readable version: recipe.json"]),
    ]


def render(title, secs):
    md, ht = [f"# {title}"], [f"<!doctype html><meta charset=utf-8><title>{html.escape(title)}</title><style>body{{font:15px/1.5 sans-serif;max-width:860px;margin:auto;padding:20px}}td,th{{border:1px solid #999;padding:4px 8px;vertical-align:top}}table{{border-collapse:collapse}}</style><h1>{html.escape(title)}</h1>"]
    esc = lambda s: html.escape(str(s))
    cell = lambda s: str(s).replace("|", "\\|").replace("\n", " ").replace("<", "&lt;")
    for head, blocks in secs:
        md.append(f"\n## {head}\n")
        ht.append(f"<h2>{esc(head)}</h2>")
        for b in blocks:
            if isinstance(b, tuple):
                md.append("| " + " | ".join(map(cell, b[0])) + " |\n|" + "---|" * len(b[0]) + "\n" + "\n".join("| " + " | ".join(map(cell, row)) + " |" for row in b[1:]) + "\n")
                ht.append("<table>" + "".join("<tr>" + "".join(f"<td>{esc(c)}</td>" for c in row) + "</tr>" for row in b) + "</table>")
            elif isinstance(b, list):
                md.append("\n".join(f"- {cell(x)}" for x in b) + "\n")
                ht.append("<ul>" + "".join(f"<li>{esc(x)}</li>" for x in b) + "</ul>")
            else:
                md.append(cell(b) + "\n")
                ht.append(f"<p>{esc(b)}</p>")
    return "\n".join(md), "".join(ht)


def review_of(d):
    r = jload(os.path.join(d, "review.json"))
    for k, v in BLANK.items():
        r.setdefault(k, v)
    return r


def cmd_apply(args):
    d = args.dir
    f, r = jload(os.path.join(d, "facts.json")), review_of(d)
    if not (r.get("filled") and r["verdict"] and r["type"]):
        print("review.json is not filled: look at sheet.jpg, answer, set filled=true")
        return 1
    p = sum(r["how"]["probs"].values())
    if not 0.95 <= p <= 1.05:
        print(f"how.probs must add up to 1 (now {p:.2f})")
        return 1
    if r["subject_box"] and not os.path.isfile(f["source"]):
        print("source picture is gone: numbers stay as stored in facts.json" + ("" if r["subject_box"] == f["subject"]["box"] else " (the new subject_box is not applied)"))
    elif r["subject_box"]:
        full = np.asarray(load(f["source"]).convert("RGB"))
        x, y, w, h = f["crop"]
        new, a, mask = measure(full[y:y + h, x:x + w], r["subject_box"], f["kind"], f["crop_how"] == "cut out of page")
        f.update(new)
        jdump(f, os.path.join(d, "facts.json"))
        sheet(a, f, mask, os.path.join(d, "sheet.jpg"))
    md, ht = render(f"rea-image: {os.path.basename(os.path.normpath(d))}", sections(r, f))
    pic = os.path.join(d, "sheet.jpg")
    if os.path.isfile(pic):  # one file that can be sent on: the sheet travels inside the page
        with open(pic, "rb") as fh:
            ht += "<h2>Sheet</h2><img style=\"max-width:100%\" src=\"data:image/jpeg;base64," + base64.b64encode(fh.read()).decode() + "\">"
    for name, body in (("report.md", md), ("report.html", ht)):
        with open(os.path.join(d, name), "w", encoding="utf-8") as fh:
            fh.write(body)
    jdump(recipe(r, f), os.path.join(d, "recipe.json"))
    print("wrote report.md, report.html, recipe.json in", d)
    return 0


# ---------- style and compare ----------
KEYS = {  # name: (path in facts, smallest tolerance, is a percent, plain label)
    "brightness": ("brightness", 0.06, True, "brightness"), "contrast": ("contrast", 0.03, True, "contrast"),
    "saturation": ("saturation", 0.07, True, "colour saturation"), "subject_area": ("subject.area", 0.05, True, "subject size in the frame"),
    "off_centre": ("subject.off_centre", 0.08, True, "subject distance from the middle, left or right"), "anchor_y": ("subject.anchor.1", 0.08, True, "subject position from the top"),
    "subject_pop": ("subject_vs_back_brightness", 0.08, True, "subject brighter than background by"),
    "vignette": ("vignette", 0.08, True, "corner darkening"), "rim": ("edge_light.rim_share", 0.08, True, "lit edge around the subject"),
    "sharp_ratio": ("sharpness.subject_over_back", 0.3, False, "subject detail vs background detail"),
    "text_area": ("text_area", 0.03, True, "text area (detector)"), "readability_168": ("readability_168", 8, False, "readability at 168 px"),
}


def get(f, path):
    for k in path.split("."):
        f = f[int(k)] if isinstance(f, list) else f[k]
    return f


def stats(vals):
    return {"min": round(float(np.min(vals)), 3), "median": round(float(np.median(vals)), 3), "max": round(float(np.max(vals)), 3)}


def fmt(k, v):
    return f"{v:.0%}" if KEYS[k][2] else f"{v:g}"


def cmd_style(args):
    root = args.dir
    names = args.names or sorted(n for n in os.listdir(root) if os.path.isfile(os.path.join(root, n, "facts.json"))) if os.path.isdir(root) else None
    if names is None:
        print("no such folder:", root)
        return 2
    items, skipped = [], []
    for n in names:
        d = os.path.join(root, n)
        f, r = jload(os.path.join(d, "facts.json")), review_of(d)
        (items if r.get("filled") else skipped).append((n, f, r))
    if len(items) < 2:
        print("style needs at least 2 looked-at pictures")
        return 1
    nums = {k: stats([get(f, p[0]) for _, f, _ in items]) for k, p in KEYS.items()}
    for k, p in KEYS.items():
        v = np.array([get(f, p[0]) for _, f, _ in items], float)
        nums[k]["spread"] = round(max(float(np.median(np.abs(v - np.median(v)))) * 1.4826, p[1]), 3)
    width = int(np.median([f["size"][0] for _, f, _ in items]))
    types = {}
    for n, f, r in items:
        types.setdefault(r.get("mc_type") or r["type"], []).append(n)
    out = []
    for k, p in KEYS.items():
        if k == "text_area":
            continue
        v = np.array([get(f, p[0]) for _, f, _ in items], float)
        mad = max(float(np.median(np.abs(v - np.median(v)))) * 1.4826, p[1])
        out += [{"name": n, "measure": k, "value": float(x), "median": nums[k]["median"]} for (n, _, _), x in zip(items, v) if abs(x - np.median(v)) > 2.5 * mad]
    count = lambda test: sum(bool(test(f, r)) for _, f, r in items)
    N = len(items)
    shared = [f"{count(t)} of {N}: {label}" for label, t in (
        ("saturation at least 45%", lambda f, r: f["saturation"] >= 0.45),
        ("subject centre left of the middle", lambda f, r: f["subject"]["anchor"][0] < 0.45),
        ("subject centre right of the middle", lambda f, r: f["subject"]["anchor"][0] > 0.55),
        ("edge or rim light noted by the reviewer", lambda f, r: r["light"].get("rim") and not said_no(r["light"]["rim"])),
        ("subject seen from behind", lambda f, r: r["subject"].get("view", "").lower().startswith("back")),
        ("has large text", lambda f, r: r["text"].get("words")),
        ("judged mostly composite", lambda f, r: max(r["how"]["probs"], key=r["how"]["probs"].get) == "composite"))]
    tnum = {t: {k: stats([get(f, KEYS[k][0]) for n, f, _ in items if n in m]) for k in ("subject_area", "saturation", "brightness", "readability_168")} for t, m in types.items()}
    rng = lambda k: f"{fmt(k, nums[k]['min'])} to {fmt(k, nums[k]['max'])} (middle {fmt(k, nums[k]['median'])})"
    rules = [f"Keep {KEYS[k][3]} in {rng(k)}." for k in ("saturation", "brightness", "contrast", "subject_area", "off_centre", "readability_168")]
    rules += ["One big subject, one clear background idea, at most one short line of text.", "Keep the bottom right corner free of anything important.",
              "Use own characters, skins, world and words: copy the style, never the picture."]
    st = {"count": N, "width": width, "names": [n for n, _, _ in items], "numbers": nums, "shared": shared, "types": types, "type_numbers": tnum,
          "rules": rules, "outliers": out, "skipped_unfilled": [n for n, _, _ in skipped]}
    md, _ = render(f"Shared style of {N} pictures", [
        ("Numbers", [tuple([("measure", "min", "middle", "max")] + [(KEYS[k][3],) + tuple(fmt(k, nums[k][s]) for s in ("min", "median", "max")) for k in KEYS])]),
        ("What they share", [shared]),
        ("Types", [tuple([("type", "count", "pictures", "subject size", "saturation", "readability")] + [
            (t, len(m), ", ".join(m), *(fmt(k, tnum[t][k]["median"]) for k in ("subject_area", "saturation", "readability_168"))) for t, m in sorted(types.items(), key=lambda kv: -len(kv[1]))])]),
        ("Rules for a new one", [rules]),
        ("Outliers", [[f"{o['name']}: {KEYS[o['measure']][3]} {fmt(o['measure'], o['value'])} against middle {fmt(o['measure'], o['median'])}" for o in out] or "none"]),
        ("Limits", [f"Small sample: {N} pictures. Ranges describe these pictures, not all good thumbnails."])])
    target = args.output or os.path.join(root, "style.json")
    base = os.path.splitext(target)[0]
    jdump(st, base + ".json")
    with open(base + ".md", "w", encoding="utf-8") as fh:
        fh.write(md)
    print(f"wrote {base}.json and .md from {N} pictures" + (f"; skipped unfilled: {len(skipped)}" if skipped else ""))
    return 1 if skipped else 0


ADVICE = {  # measure: (what to do when yours is too low, when too high)
    "brightness": ("lighten the whole picture, above all the background", "darken the picture, above all the background"),
    "contrast": ("push darks darker and lights lighter", "lift the darks, soften the lights"),
    "saturation": ("make the colours stronger", "calm the colours down"),
    "subject_area": ("make the figure bigger (move the camera closer)", "make the figure smaller, show more of the world"),
    "off_centre": ("move the subject away from the middle", "move the subject towards the middle"),
    "anchor_y": ("put the subject lower", "put the subject higher"),
    "subject_pop": ("light the subject or darken what is behind it", "darken the subject or lighten what is behind it"),
    "vignette": ("darken the corners", "open up the corners"),
    "rim": ("add a light edge around the figure", "tone down the light edge"),
    "sharp_ratio": ("sharpen the subject or blur the background", "give the background more detail"),
    "text_area": ("make the words bigger", "make the words smaller or remove them"),
    "readability_168": ("separate the subject more from the background (light, colour, edge)", "no change needed"),
}
NEEDS_SUBJECT = {"subject_area", "off_centre", "anchor_y", "subject_pop", "rim", "sharp_ratio"}


def cmd_compare(args):
    ref_path = args.ref
    if ref_path == "style":
        ref_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "references", "style.json")
    nums, width, note = None, None, ""
    if os.path.isdir(ref_path):
        ref = jload(os.path.join(ref_path, "facts.json"))
        ref_values, width = {k: get(ref, p[0]) for k, p in KEYS.items()}, ref["size"][0]
    elif ref_path.lower().endswith(".json"):
        ref = jload(ref_path)
        width = ref.get("width", 640)
        nums = dict(ref["numbers"])
        if args.type:
            own = ref.get("type_numbers", {}).get(args.type)
            if not own:
                print("unknown type; known:", ", ".join(ref.get("types", {})))
                return 1
            nums.update({k: dict(nums[k], **v) for k, v in own.items()})
            note = f" (type '{args.type}': only {len(ref['types'][args.type])} picture(s) behind its numbers)"
    else:  # a reference picture file
        a = np.asarray(load(ref_path).convert("RGB"))
        (x, y, w, h), how = find_picture(a)
        rf = measure(a[y:y + h, x:x + w], parse_box(args.ref_subject), cut=how == "cut out of page")[0]
        ref_values, width = {k: get(rf, p[0]) for k, p in KEYS.items()}, rf["size"][0]
    a = np.asarray(load(args.mine).convert("RGB"))
    (x, y, w, h), how = find_picture(a)
    if how == "cut out of page":
        a = a[y:y + h, x:x + w]
        print(f"your file looks like a page screenshot: measuring the picture inside, {w}x{h}")
    if width and a.shape[1] > width:  # edge numbers depend on the size: compare at the reference's width
        a = np.asarray(Image.fromarray(a).resize((width, round(a.shape[0] * width / a.shape[1])), Image.LANCZOS))
    f = measure(a, parse_box(args.subject), cut=how == "cut out of page")[0]
    skip = set() if args.subject else NEEDS_SUBJECT
    if not args.ref_subject and nums is None and not os.path.isdir(ref_path):
        skip = NEEDS_SUBJECT
    if args.type and nums is None:
        print("--type only works with a style.json")
        return 1
    print("compared with " + (f"the shared style of {ref['count']} pictures{note}" if nums else "one reference picture"))
    if skip:
        print("not compared (give --subject x,y,w,h as fractions" + ("" if os.path.isdir(ref_path) or nums else " and --ref-subject") +
              "; the automatic guess is wrong too often): " + ", ".join(KEYS[k][3] for k in KEYS if k in skip))
    gaps, total = [], 0
    for k, p in KEYS.items():
        if k in skip:
            continue
        total += 1
        v, tol = get(f, p[0]), p[1]
        if k == "readability_168" and v >= (nums[k]["median"] if nums else ref_values[k]):
            continue  # easier to read than theirs is no gap
        if nums:
            n = nums[k]
            mid, lo, hi = n["median"], n["min"], n["max"]
            size = abs(v - mid) / max(nums[k].get("spread", tol), tol)
            outside = not lo - tol <= v <= hi + tol
            if not (outside or size > 1.5):
                continue
            where = "outside their range" if outside else "inside their range, but far from their usual"
            want = f"theirs {fmt(k, lo)} to {fmt(k, hi)}, usual {fmt(k, mid)}; {where}"
        else:
            mid = ref_values[k]
            size = abs(v - mid) / tol
            if size <= 1:
                continue
            want = f"reference {fmt(k, mid)}"
        gaps.append((size, f"{p[3]}: yours {fmt(k, v)}, {want}: {ADVICE[k][0 if v < mid else 1]}"))
    gaps.sort(key=lambda g: -g[0])
    for _, line in gaps[:args.top]:
        print("-", line)
    if len(gaps) > args.top:
        print(f"... and {len(gaps) - args.top} smaller gaps (--top {len(gaps)} shows all)")
    bz = f.get("badge_zone", {})
    fixed = [t for t, on in (("the bottom right corner holds the subject or text: the duration label covers it", bz.get("subject_covered", 0) > 0.15 or bz.get("text_covered")),
                             ("there is something like a label bottom right: the player covers that spot, and it was left out of the numbers", bool(f.get("player_labels")))) if on]
    for t in fixed:
        print("-", t)
    print(f"{total - len(gaps)} of {total} style measures match" + ("" if gaps or fixed else ": close in style"))
    return 1 if gaps or fixed else 0


# ---------- grade: a reference's colours on an own picture ----------
def grade_map(mine, ref, strength):
    """A function that moves colours of `mine` towards the mean and spread of `ref`, in Lab."""
    to_lab = lambda a: cv2.cvtColor(a.astype(np.float32) / 255, cv2.COLOR_RGB2LAB).reshape(-1, 3)
    m, r = to_lab(mine), to_lab(ref)
    gain = np.clip(r.std(0) / (m.std(0) + 1e-6), 0.6, 1.6)  # a wider change than this breaks the picture
    mm, rm = m.mean(0), r.mean(0)

    def apply(a):
        c = cv2.cvtColor(a.astype(np.float32) / 255, cv2.COLOR_RGB2LAB)
        moved = (c - mm) * gain + rm
        c = (c + (moved - c) * strength).astype(np.float32)
        return np.clip(cv2.cvtColor(c, cv2.COLOR_LAB2RGB), 0, 1)

    return apply


def write_cube(path, apply, n=33):
    g = np.linspace(0, 255, n)
    b, gg, r = np.meshgrid(g, g, g, indexing="ij")  # .cube order: red changes fastest
    grid = np.stack([r, gg, b], -1).reshape(1, -1, 3).astype(np.float32)
    out = apply(grid).reshape(-1, 3)
    with open(path, "w", encoding="ascii") as fh:
        fh.write(f"TITLE \"rea-image grade\"\nLUT_3D_SIZE {n}\n")
        fh.writelines(f"{x:.5f} {y:.5f} {z:.5f}\n" for x, y, z in out)


def cmd_grade(args):
    if cv2 is None:
        print("grade needs opencv-python")
        return 2
    if not 0 <= args.strength <= 1:
        print("--strength must be from 0 to 1")
        return 1
    mine = np.asarray(load(args.mine).convert("RGB"))
    ref = np.asarray(load(args.ref).convert("RGB"))
    (x, y, w, h), _ = find_picture(ref)
    apply = grade_map(mine, ref[y:y + h, x:x + w], args.strength)
    done = (apply(mine) * 255).round().astype(np.uint8)
    os.makedirs(args.out, exist_ok=True)
    Image.fromarray(done).save(os.path.join(args.out, "graded.png"))
    write_cube(os.path.join(args.out, "grade.cube"), apply)
    W = 640
    H = round(mine.shape[0] * W / mine.shape[1])
    pair = Image.new("RGB", (W * 2 + 8, H), (20, 20, 20))
    for i, a in enumerate((mine, done)):
        pair.paste(Image.fromarray(a).resize((W, H), Image.LANCZOS), (i * (W + 8), 0))
    pair.save(os.path.join(args.out, "before-after.jpg"), quality=90)
    print("wrote graded.png, grade.cube, before-after.jpg in", args.out)
    print("colours only: light direction, camera and shapes stay yours")
    return 0


# ---------- Minecraft starting plan ----------
def find_mc_thumb(given=None):
    here = os.path.dirname(os.path.abspath(__file__))
    home = os.path.expanduser("~")
    for c in (given, os.environ.get("MC_THUMB"),
              os.path.join(here, "..", "..", "mc-thumbnail", "tools", "mc_thumb.py"),
              os.path.join(here, "..", "mc-thumbnail", "tool", "mc_thumb.py"),
              os.path.join(home, ".claude", "skills", "mc-thumbnail", "tools", "mc_thumb.py")):
        if c and os.path.isfile(c):
            return os.path.abspath(c)
    return None


def screen_side(P):
    """1 when the first front figure of a plan stands right of the view axis, -1 left, 0 middle or unknown."""
    try:
        at, look, fig = P["camera"]["at"], P["camera"]["look"], P["front"]["figures"][0]["at"]
    except (KeyError, IndexError, TypeError):
        return 0
    fx, fy = look[0] - at[0], look[1] - at[1]
    off = ((fig[0] - at[0]) * fy - (fig[1] - at[1]) * fx) / ((fx * fx + fy * fy) ** 0.5 + 1e-9)
    return 0 if abs(off) < 0.3 else (1 if off > 0 else -1)


def cmd_mc(args):
    f, r = jload(os.path.join(args.dir, "facts.json")), review_of(args.dir)
    tool = find_mc_thumb(args.tool)
    if not tool:
        print("mc_thumb.py not found: install the skill mc-thumbnail, or give --tool PATH")
        return 2
    def call(*a):
        return subprocess.run([sys.executable, "-B", tool, *a], capture_output=True, text=True, errors="replace")
    listed = call("types")
    types = [ln.split()[0] for ln in listed.stdout.splitlines() if ln.strip()]
    if listed.returncode or not types:
        print("mc_thumb.py types failed:", listed.stderr[-300:])
        return 2
    kind = args.type or r.get("mc_type")
    if kind not in types:
        print(f"pick a picture type: set mc_type in review.json or give --type. Ready types: {', '.join(types)}")
        return 1
    plan = os.path.abspath(args.plan)
    extra = ["--skin", args.skin] if args.skin else []
    made = call("new", kind, plan, *extra)
    if not os.path.isfile(plan) or made.returncode == 2:
        print("mc_thumb.py new failed:", (made.stdout + made.stderr)[-300:])
        return 2
    P = jload(plan)
    changed, notes = [], []
    ref_words = r["text"].get("words")
    words = args.words or ("YOUR WORDS" if ref_words else "")
    if words:
        W = P.get("words") or {"at": [0.5, 0.17], "height": 0.2, "font": "heavy", "colour": "#ffffff", "shadow": 0.55, "stroke": 0}
        W["text"] = words
        if f["text_boxes"] and ref_words:
            x, y, w, h = max(f["text_boxes"], key=lambda t: t["box"][2] * t["box"][3])["box"]
            W["at"] = [round(x + w / 2, 2), round(y + h / 2, 2)]
            W["height"] = round(min(0.24, max(0.13, h / 0.92)), 2)
            changed.append("words: place and letter height taken from the reference's text box")
        colour = str(r["text"].get("colour", "")).lower()
        for name, hexv in (("white", "#ffffff"), ("yellow", "#ffd21f")):
            if colour.startswith(name):
                W["colour"] = hexv
                changed.append(f"words: colour {name}")
        P["words"] = W
        if not args.words:
            notes.append("Replace YOUR WORDS with your own words (never the reference's words).")
    elif P.get("words"):
        del P["words"]
        changed.append("words: removed, the reference has none (add your own with --words)")
    rim, seen = P.get("rim"), str(r["light"].get("rim", "")).lower()
    if rim and seen:
        if said_no(seen):
            rim["power"] = round(rim.get("power", 1) * 0.5, 2)
            changed.append("rim: half power, the reference shows no rim light")
        else:
            for side in ("left", "right", "top"):
                if has_word(side, seen):
                    rim["side"] = side
                    changed.append(f"rim: side {side}")
                    break
            # the measured edge colour is often the figure's own colour, so the reviewer's words decide
            for word, hexv in (("warm", "#ffb04a"), ("gold", "#ffe28a"), ("violet", "#c36bff"), ("purple", "#c36bff"),
                               ("pink", "#ff9bf5"), ("cool", "#63c8ff"), ("blue", "#63c8ff"), ("white", "#ffffff")):
                if has_word(word, seen):
                    rim["colour"] = hexv
                    changed.append(f"rim: {word} colour, as the reviewer saw it")
                    break
    box = r.get("figure_box")
    targets = {k: f[k] for k in ("saturation", "brightness", "contrast", "vignette", "readability_168")}
    if box:
        targets["figure_height"] = round(box[3], 2)
        targets["figure_middle_x"] = round(box[0] + box[2] / 2, 2)
        notes.append(f"After the draft, compare the figure: reference height {box[3]:.0%} of the frame, middle at x={box[0] + box[2] / 2:.2f}. Move the camera or the figure if far off.")
    side = screen_side(P)
    if box and side and abs(targets["figure_middle_x"] - 0.5) > 0.07 and side != (1 if targets["figure_middle_x"] > 0.5 else -1):
        notes.append(f"The type puts its figure on the {'right' if side > 0 else 'left'}, the reference has it on the other side: move the camera or the figure in the plan.")
    notes.append("Camera, sky, world and grade stay as the type ships them. The reference's grade numbers are targets for the finished picture, not grade values.")
    notes.append(f"Camera seen on the reference: {', '.join(str(r['camera'].get(k)) for k in ('fov', 'height', 'side', 'tilt') if r['camera'].get(k)) or 'not judged'}.")
    P["_rea_image"] = {"from": os.path.basename(os.path.normpath(args.dir)), "type": kind, "changed": changed, "targets": targets, "notes": notes}
    jdump(P, plan)
    checked = call("check", plan)
    print(f"wrote {plan} (type {kind})")
    for line in changed + notes:
        print("-", line)
    print("mc_thumb.py check:", checked.stdout.strip() or checked.stderr.strip()[-300:])
    print("check reads camera, fov, skins and words only: a pass does not prove the picture renders or looks right")
    return checked.returncode


def main(argv=None):
    ap = argparse.ArgumentParser(prog="rea_image.py", description="Take a still picture apart; remake its style with own content.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("look", help="IMG... OUT: crop, measure, sheet, empty review")
    p.add_argument("paths", nargs="+")
    p.add_argument("--kind", default="thumbnail", choices=["thumbnail", "poster", "ui", "photo", "any"])
    p.add_argument("--box", help="x,y,w,h in pixels")
    p = sub.add_parser("apply", help="OUT/name: merge review.json into the report")
    p.add_argument("dir")
    p = sub.add_parser("style", help="OUT [names]: what several pictures share")
    p.add_argument("dir")
    p.add_argument("names", nargs="*")
    p.add_argument("-o", "--output")
    p = sub.add_parser("compare", help="MINE style|style.json|ref-folder|ref-picture")
    p.add_argument("mine")
    p.add_argument("ref")
    p.add_argument("--subject", help="x,y,w,h as fractions")
    p.add_argument("--type", help="compare to one type in a style.json")
    p.add_argument("--ref-subject", help="x,y,w,h as fractions, when the reference is a picture file")
    p.add_argument("--top", type=int, default=5)
    p = sub.add_parser("grade", help="MINE REF OUT: put the reference's colours on your picture, with a .cube LUT")
    p.add_argument("mine")
    p.add_argument("ref")
    p.add_argument("out")
    p.add_argument("--strength", type=float, default=0.8)
    p = sub.add_parser("mc", help="OUT/name PLAN.json: starting plan for mc_thumb.py")
    p.add_argument("dir")
    p.add_argument("plan")
    p.add_argument("--words", help="your own words")
    p.add_argument("--skin")
    p.add_argument("--type", help="picture type of mc_thumb.py")
    p.add_argument("--tool", help="path of mc_thumb.py")
    args = ap.parse_args(argv)
    return {"look": cmd_look, "apply": cmd_apply, "style": cmd_style, "compare": cmd_compare, "grade": cmd_grade, "mc": cmd_mc}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
