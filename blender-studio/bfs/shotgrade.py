"""Post for fight remakes: per-shot colour grade toward the reference palette, bloom, encode, optional audio.

    python -m bfs.shotgrade grade <render_dir> --bake <bake_dir> --ref-break <breakdown.json> --out <video.mp4>
           [--audio <ref.mp4> --audio-from 0 --audio-to 99.0] [--strength 0.85] [--bloom 0.35] [--res 1920x1080]

What the grade does, per shot of the bake:
  * measures the remake's mean RGB over each light segment of the shot (a light_at change splits a shot; flash and
    black frames are left out of the sample) and the reference's mean RGB over the reference shot under the same
    moment (refbreak breakdown), and applies a per-channel gain (clamped 0.5..2.2) blended by --strength;
  * adds a soft bloom from pixels above 0.75 luma (drawn anime has glowing highlights; EEVEE output does not);
  * writes H.264 (crf 17) at the bake fps and, with --audio, muxes the reference sound for the same span.

  * with --levels k and --ref-video, a per-shot tone curve that maps the shot's luma quantiles onto the reference
    shot's (blended by k; impact flashes and black frames are left alone), so contrast and range change at the cuts
    the way the reference's do;

This is colour grading: it moves the palette and brightness, not layout. The refbreak `colour` part is fed by it,
so report that part as grade-calibrated; tone layout, motion and action placement are not touched by it.
The reference audio is a local practice file: the output is for private review, never for upload.
"""

import argparse
import glob
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

FF = os.environ.get("BFS_FFMPEG", r"C:\ai_engine\tools\ffmpeg.exe")


def _frames(render_dir):
    fr = {}
    for p in glob.glob(os.path.join(render_dir, "frame_*.jpg")):
        fr[int(os.path.basename(p)[6:11])] = p
    return fr


def _ref_shot(ref, t):
    for s in ref["shots"]:
        if s["t0"] <= t < s["t1"]:
            return s
    return ref["shots"][-1]


def _ref_grey(path, w=192, h=108):
    import cv2
    cap, out = cv2.VideoCapture(str(path)), []
    while True:
        ok, im = cap.read()
        if not ok:
            break
        out.append(cv2.cvtColor(cv2.resize(im, (w, h), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY))
    return np.stack(out)


def _luma(x):
    """BT.601 luma of a BGR float image."""
    return 0.114 * x[..., 0] + 0.587 * x[..., 1] + 0.299 * x[..., 2]


def grade(render_dir, bake_dir, ref_break, out, audio=None, a_from=0.0, a_to=None, strength=0.85, bloom=0.35,
          res=None, ref_video=None, levels=0.0):
    import cv2
    meta = json.loads((Path(bake_dir) / "bake.json").read_text(encoding="utf-8"))
    ref = json.loads(Path(ref_break).read_text(encoding="utf-8"))
    fps, N = meta["fps"], meta["frames"]
    frames = _frames(render_dir)
    missing = [f for f in range(N) if f not in frames]
    if missing:
        raise SystemExit(f"{len(missing)} frames missing in {render_dir} (first {missing[:5]})")
    h0, w0 = cv2.imread(frames[0]).shape[:2]
    W, H = (int(x) for x in res.split("x")) if res else (w0, h0)
    # per-shot gains (cv2 BGR order; breakdown mean_rgb is RGB 0..255)
    gains = np.ones((N, 3), np.float32)
    QS = np.linspace(0, 1, 33)
    luts = np.tile(np.arange(256, dtype=np.float32), (N, 1))
    refg = _ref_grey(ref_video) if (levels > 0 and ref_video) else None
    report = []
    light = None
    npz = Path(bake_dir) / "bake.npz"
    if npz.exists():
        with np.load(npz) as z:
            light = z["light"].astype(int) if "light" in z.files else None
    for s in meta["shots"]:
        f0, f1 = int(round(s["t0"] * fps)), min(int(round(s["t1"] * fps)), N)
        if f1 <= f0:
            continue
        # one grade per light segment: a light change inside a shot (light_at) gets its own gain
        cuts = [f0] + [f for f in range(f0 + 1, f1) if light is not None and light[f] != light[f - 1]] + [f1]
        for a, b in zip(cuts[:-1], cuts[1:]):
            samp = list(range(a, b, max(1, (b - a) // 10)))
            means = [cv2.resize(cv2.imread(frames[f]), (48, 27), interpolation=cv2.INTER_AREA).reshape(-1, 3).mean(0) for f in samp]
            keep = [m for m in means if 10.0 < m.mean() < 225.0]   # flash and black frames would skew the gain
            rs = _ref_shot(ref, 0.5 * (a + b) / fps)
            target = np.array(rs["mean_rgb"][::-1], np.float32)
            if keep:
                rem = np.mean(keep, axis=0)
                raw = target / np.maximum(rem, 4.0)
                pinned = bool(np.any(raw <= 0.5) or np.any(raw >= 2.2))
                g = 1.0 + (np.clip(raw, 0.5, 2.2) - 1.0) * strength
            else:
                rem, g, pinned = np.mean(means, axis=0), np.ones(3, np.float32), False
            gains[a:b] = g
            if levels > 0 and refg is not None:
                # levels: map the shot's luma quantiles (after the gain) onto the reference shot's, as a 1-D tone curve
                rq = np.quantile(refg[rs["f0"]:max(rs["f0"] + 1, rs["f1"]):max(1, (rs["f1"] - rs["f0"]) // 12)], QS)
                ys = [_luma(cv2.resize(cv2.imread(frames[f]), (192, 108), interpolation=cv2.INTER_AREA).astype(np.float32) * g)
                      for f in samp]
                ys = [y for y in ys if 10.0 < y.mean() < 225.0]
                if ys:
                    mq = np.maximum.accumulate(np.quantile(np.stack(ys), QS) + np.arange(len(QS)) * 1e-3)
                    lut = np.interp(np.arange(256), mq, rq)
                    luts[a:b] = (1 - levels) * np.arange(256) + levels * lut
            report.append({"shot": s["n"], "frames": [a, b], "ref_shot": rs["n"], "remake_bgr": [round(float(x), 1) for x in rem],
                           "ref_bgr": [round(float(x), 1) for x in target], "gain_bgr": [round(float(x), 3) for x in g],
                           "pinned": pinned})
    # smooth nothing across cuts: a grade change sits exactly on the cut
    tmp = str(out) + (".noaudio.mp4" if audio else "")
    cmd = [FF, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", str(fps),
           "-i", "-", "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", tmp]
    pr = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for f in range(N):
        im = cv2.imread(frames[f])
        if (im.shape[1], im.shape[0]) != (W, H):
            im = cv2.resize(im, (W, H), interpolation=cv2.INTER_LANCZOS4 if W > im.shape[1] else cv2.INTER_AREA)
        x = im.astype(np.float32) / 255.0 * gains[f]
        if levels > 0:
            y = _luma(x) * 255.0
            if 10.0 < y.mean() < 225.0:   # impact flashes and black frames keep their own level
                yn = np.interp(np.clip(y, 0, 255), np.arange(256), luts[f])
                x = x * np.clip(yn / np.maximum(y, 1.0), 0.3, 3.0)[..., None]
        if bloom > 0:
            lum = x.mean(axis=2, keepdims=True)
            hi = x * np.clip((lum - 0.75) / 0.25, 0, 1)
            k = max(3, int(W / 60) | 1)
            x = x + bloom * cv2.GaussianBlur(hi, (0, 0), k / 2)
        pr.stdin.write((np.clip(x, 0, 1) * 255).astype(np.uint8).tobytes())
    pr.stdin.close()
    if pr.wait() != 0:
        raise SystemExit("ffmpeg encode failed")
    if audio:
        dur = (a_to - a_from) if a_to else N / fps
        subprocess.run([FF, "-y", "-loglevel", "error", "-i", tmp, "-ss", str(a_from), "-t", f"{dur:.3f}", "-i", str(audio),
                        "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
                        str(out)], check=True)
        os.remove(tmp)
    Path(str(out) + ".grade.json").write_text(json.dumps({"strength": strength, "bloom": bloom, "levels": levels, "shots": report}, indent=1),
                                              encoding="utf-8")
    print(f"[shotgrade] {N} frames, {len(report)} shot grades -> {out}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfs.shotgrade")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grade")
    g.add_argument("render_dir")
    g.add_argument("--bake", required=True)
    g.add_argument("--ref-break", required=True)
    g.add_argument("--out", required=True)
    g.add_argument("--audio")
    g.add_argument("--audio-from", type=float, default=0.0)
    g.add_argument("--audio-to", type=float)
    g.add_argument("--strength", type=float, default=0.85)
    g.add_argument("--bloom", type=float, default=0.35)
    g.add_argument("--res")
    g.add_argument("--ref-video", help="the reference clip, for --levels")
    g.add_argument("--levels", type=float, default=0.0, help="0..1: match each shot's luma distribution to its reference shot")
    a = ap.parse_args(argv)
    grade(a.render_dir, a.bake, a.ref_break, a.out, a.audio, a.audio_from, a.audio_to, a.strength, a.bloom, a.res,
          a.ref_video, a.levels)
    return 0


if __name__ == "__main__":
    sys.exit(main())
