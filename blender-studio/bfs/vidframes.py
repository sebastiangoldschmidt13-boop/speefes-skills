"""Shared frame reader for the timing tools: an mp4 (any rate) or a folder of frame_NNNNN.jpg renders, decoded ONCE
and kept as small per-frame features, in a cache that lives in the system temp folder (never the repo or a synced folder).

Time base (one rule for every tool): the 24 fps frame f of a clip is the native frame nearest to f/24 s,
    native(f) = floor(f * fps / 24 + 0.5)        f24(n) = floor(n * 24 / fps + 0.5)   (round half up, integer maths)
This is the rule the WVM bake used to turn the reference's 60 fps cuts into shot starts (bake f0 == f24(refbreak cut)).
A frames dir is 24 fps already (frame_00000 is frame 0).

  Track(src)            decode once, cache; .fps .n .n24 .luma .contrast .sat .hue .hist .g .col .d .hd
  Track.idx(f24)        native index of 24 fps frame f24          Track.f24(i)  the reverse
  read_rgb(src, f24s, size)   full-quality frames for contact sheets (cv2 seek on an mp4; checked against the cache)

Everything is BGR (OpenCV order). A frames dir skips its newest two files (a render may still be writing them) and stops
at the first gap.
"""
import hashlib
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import cv2
import numpy as np

FFDIR = os.environ.get("BFS_FFMPEG_DIR", r"C:\ai_engine\tools")
GW, GH = 96, 54          # grey analysis size (motion, diffs, flow)
CW, CH = 192, 108        # decode size for stats/histograms
VERSION = 3


def _ff(name):
    p = Path(FFDIR) / (name + ".exe")
    return str(p) if p.exists() else name


def _low_priority():
    return {"creationflags": 0x00004000} if sys.platform == "win32" else {}   # BELOW_NORMAL_PRIORITY_CLASS


def probe(path):
    """fps, frame count, width, height, duration and the start times of the video and audio streams."""
    out = subprocess.run([_ff("ffprobe"), "-v", "error", "-show_entries",
                          "stream=codec_type,width,height,r_frame_rate,nb_frames,start_time,duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    import json
    d = json.loads(out)
    res = {"audio": False, "v_start": 0.0, "a_start": None}
    for s in d["streams"]:
        if s["codec_type"] == "video":
            num, den = s["r_frame_rate"].split("/")
            res.update(fps=float(num) / float(den), width=s["width"], height=s["height"],
                       nb_frames=int(s["nb_frames"]) if s.get("nb_frames", "N/A") != "N/A" else None,
                       duration=float(s["duration"]) if s.get("duration", "N/A") != "N/A" else None,
                       v_start=float(s.get("start_time", 0) or 0))
        elif s["codec_type"] == "audio":
            res["audio"] = True
            res["a_start"] = float(s.get("start_time", 0) or 0)
    return res


def native(f24, fps):
    return int((2 * f24 * fps + 24) // 48) if float(fps).is_integer() else int(np.floor(f24 * fps / 24 + 0.5))


def f24_of(n, fps):
    return int((2 * n * 24 + fps) // (2 * fps)) if float(fps).is_integer() else int(np.floor(n * 24 / fps + 0.5))


def cache_dir():
    d = Path(os.environ.get("BFS_VIDCACHE") or Path(tempfile.gettempdir()) / "bfs_vidcache")
    d.mkdir(parents=True, exist_ok=True)
    return d


def frame_dir_files(src):
    """Contiguous frame_NNNNN.jpg files from 0, minus the newest two (maybe mid-write)."""
    nums = {}
    for p in Path(src).glob("frame_*.jpg"):
        try:
            nums[int(p.stem.split("_")[-1])] = p
        except ValueError:
            pass
    n = 0
    while n in nums:
        n += 1
    n = max(0, n - 2)
    return [nums[i] for i in range(n)]


def features(im):
    """One decoded BGR frame (CW x CH) -> luma, contrast, saturation, hue vector, 8x8x8 histogram, grey, small colour."""
    g = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    hsv = cv2.cvtColor(im, cv2.COLOR_BGR2HSV)
    ang = hsv[..., 0].astype(np.float32) / 180 * 2 * np.pi
    w = hsv[..., 1].astype(np.float32) / 255
    h = cv2.calcHist([im], [0, 1, 2], None, [8, 8, 8], [0, 256] * 3).ravel().astype(np.float32)
    return (float(g.mean()), float(g.std()), float(hsv[..., 1].mean()), (np.cos(ang) * w).mean(), (np.sin(ang) * w).mean(),
            h / (h.sum() + 1e-9), cv2.resize(g, (GW, GH), interpolation=cv2.INTER_AREA),
            cv2.resize(im, (32, 18), interpolation=cv2.INTER_AREA))


class Track:
    """Per-native-frame features of one clip. d[i] = mean abs grey diff to frame i-1 (0 for a held drawing),
    hd[i] = half-L1 histogram distance to frame i-1."""

    def __init__(self, src, cache=True, limit=None):
        self.src = Path(src)
        self.is_dir = self.src.is_dir()
        if self.is_dir:
            self.files = frame_dir_files(self.src)
            self.fps = 24.0
            n_expected = len(self.files)
            key = f"{self.src.resolve()}|{n_expected}|{self.files[-1].stat().st_mtime_ns if self.files else 0}"
        else:
            self.fps = probe(self.src)["fps"]
            st = self.src.stat()
            key = f"{self.src.resolve()}|{st.st_size}|{st.st_mtime_ns}"
            n_expected = None
        key += f"|v{VERSION}|{limit}"
        self.cache_file = cache_dir() / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".npz") if cache else None
        if self.cache_file is not None and self.cache_file.exists():
            z = np.load(self.cache_file)
            self._set(z["luma"], z["contrast"], z["sat"], z["hue"], z["hist"], z["g"], z["col"])
            return
        cols = ([], [], [], [], [], [], [], [])
        for im in (self._decode_dir() if self.is_dir else self._decode_video(limit)):
            for c, v in zip(cols, features(im)):
                c.append(v)
            if limit and len(cols[0]) >= limit:
                break
        if not cols[0]:
            raise RuntimeError(f"no frames decoded from {src}")
        luma, contrast, sat, hx, hy, hist, g, col = cols
        self._set(np.array(luma), np.array(contrast), np.array(sat), np.stack([hx, hy], 1), np.stack(hist), np.stack(g), np.stack(col))
        if self.cache_file is not None:
            np.savez(self.cache_file, luma=self.luma, contrast=self.contrast, sat=self.sat, hue=self.hue, hist=self.hist, g=self.g, col=self.col)

    def _set(self, luma, contrast, sat, hue, hist, g, col):
        self.luma, self.contrast, self.hist, self.g, self.col = luma, contrast, hist, g, col
        self.n = len(luma)
        # saturation and hue from the small colour frames, weighted by value: HSV saturation of a near-black pixel is meaningless
        # (any chroma noise reads as 255) and would turn a black frame into a "tint"
        n = len(col)
        hsv = cv2.cvtColor(col.reshape(n * 18, 32, 3), cv2.COLOR_BGR2HSV).reshape(n, 18, 32, 3).astype(np.float32)
        w = hsv[..., 1] * np.minimum(1.0, hsv[..., 2] / 48.0)
        self.sat = w.mean(axis=(1, 2))
        ang = hsv[..., 0] / 180 * 2 * np.pi
        self.hue = np.stack([(np.cos(ang) * w / 255).mean(axis=(1, 2)), (np.sin(ang) * w / 255).mean(axis=(1, 2))], 1)
        self.n24 = f24_of(self.n, self.fps)
        gf = g.astype(np.float32)
        self.d = np.zeros(self.n, np.float32)
        self.d[1:] = np.abs(gf[1:] - gf[:-1]).mean(axis=(1, 2))
        self.hd = np.zeros(self.n, np.float32)
        self.hd[1:] = 0.5 * np.abs(hist[1:] - hist[:-1]).sum(axis=1)

    def _decode_video(self, limit):
        cmd = [_ff("ffmpeg"), "-v", "error", "-threads", "2", "-i", str(self.src), "-vf", f"scale={CW}:{CH}:flags=area",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-"]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **_low_priority())
        size = CW * CH * 3
        try:
            while True:
                buf = proc.stdout.read(size)
                if len(buf) < size:
                    break
                yield np.frombuffer(buf, np.uint8).reshape(CH, CW, 3)
        finally:
            proc.stdout.close()
            proc.kill()
            proc.wait()

    def _decode_dir(self):
        for p in self.files:
            im = cv2.imread(str(p))
            if im is None:
                break
            yield cv2.resize(im, (CW, CH), interpolation=cv2.INTER_AREA)

    def idx(self, f24):
        return min(self.n - 1, max(0, native(f24, self.fps)))

    def f24(self, i):
        return f24_of(i, self.fps)

    def sec(self, i):
        return i / self.fps


def read_rgb(src, f24s, size=None):
    """Full-quality BGR frames at the given 24 fps frame numbers (None if unreadable). Sorted order reads fastest."""
    src = Path(src)
    out = {}
    if src.is_dir():
        for f in f24s:
            im = cv2.imread(str(src / f"frame_{f:05d}.jpg"))
            out[f] = None if im is None else (cv2.resize(im, size, interpolation=cv2.INTER_AREA) if size else im)
        return out
    cap = cv2.VideoCapture(str(src))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24.0
    for f in sorted(f24s):
        cap.set(cv2.CAP_PROP_POS_FRAMES, native(f, fps))
        ok, im = cap.read()
        out[f] = None if not ok else (cv2.resize(im, size, interpolation=cv2.INTER_AREA) if size else im)
    cap.release()
    return out


def read_native(src, ns, size=None):
    """Like read_rgb but by native frame number (an mp4's own frames; for a frames dir the file number)."""
    src = Path(src)
    if src.is_dir():
        return read_rgb(src, ns, size)
    out = {}
    cap = cv2.VideoCapture(str(src))
    for n in sorted(ns):
        cap.set(cv2.CAP_PROP_POS_FRAMES, n)
        ok, im = cap.read()
        out[n] = None if not ok else (cv2.resize(im, size, interpolation=cv2.INTER_AREA) if size else im)
    cap.release()
    return out


class Frames:
    """Compatibility reader (small BGR frames by 24 fps number), kept for older callers."""

    def __init__(self, src, size=(192, 108)):
        self.src, self.size = Path(src), size
        self.t = Track(src)
        self.n = self.t.n24

    def get(self, f):
        return read_rgb(self.src, [f], self.size)[f]

    def iter(self, f0=0, f1=None):
        f1 = self.n if f1 is None else min(f1, self.n)
        for f in range(f0, f1):
            yield f, self.get(f)
