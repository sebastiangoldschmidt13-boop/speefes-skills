"""Search a small camera nudge per shot that brings the remake's 3x3 tone layout closer to the reference (bfs.refbreak
grid maths), rendering every candidate at the shot's middle frame at a tiny size. A nudge is kept only when it beats
the shot's own camera by `--min-gain` and every actor that was in frame stays in frame.

blender -b <scene.blend> --python bfs/blender/cam_match.py -- --bake <bake dir> --ref-break <breakdown.json>
        --out <nudges.json> [--shots 3,7,12] [--min-gain 0.06]
"""
import json
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from bfs import camnudge as CN  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(name, default=None):
    return argv[argv.index(name) + 1] if name in argv else default


BAKE = Path(arg("--bake"))
REF = json.loads(Path(arg("--ref-break")).read_text(encoding="utf-8"))
OUT = Path(arg("--out"))
MIN_GAIN = float(arg("--min-gain", 0.06))
ONLY = {int(x) for x in arg("--shots").split(",")} if arg("--shots") else None
YAWS, PITCHES, SCALES = (-20, -10, 0, 10, 20), (-6, 0, 6), (0.85, 1.0, 1.2)
CW, CH = 160, 90

meta = json.loads((BAKE / "bake.json").read_text(encoding="utf-8"))
Z = np.load(BAKE / "bake.npz")
scn = bpy.context.scene
cam = scn.camera
scn.render.resolution_x, scn.render.resolution_y, scn.render.resolution_percentage = CW, CH, 100
scn.render.use_motion_blur = False
try:
    scn.eevee.taa_render_samples = 4
except Exception:
    pass
scn.render.image_settings.file_format = "PNG"
tmp = Path(tempfile.mkdtemp())


def grid_of_render():
    p = tmp / "c.png"
    scn.render.filepath = str(p)
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(str(p), check_existing=False)
    px = np.array(img.pixels[:], np.float32).reshape(img.size[1], img.size[0], 4)[::-1, :, :3] * 255.0
    bpy.data.images.remove(img)
    return np.array([[px[r * CH // 3:(r + 1) * CH // 3, c * CW // 3:(c + 1) * CW // 3].mean() for c in range(3)]
                     for r in range(3)])


def tone_sim(ga, gb):
    ga = (ga - ga.mean()) / (ga.std() + 1e-6)
    gb = (gb - gb.mean()) / (gb.std() + 1e-6)
    return max(0.0, 1 - float(np.abs(ga - gb).mean()) / 2)


def ref_shot_at(t):
    for s in REF["shots"]:
        if s["t0"] <= t < s["t1"]:
            return s
    return REF["shots"][-1]


actors = list(meta["actors"])
fps = meta["fps"]
result = []
act = cam.animation_data.action if cam.animation_data else None
for s in meta["shots"]:
    if ONLY and s["n"] not in ONLY:
        continue
    f = (s["f0"] + s["f1"] - 1) // 2
    r = ref_shot_at((f + 0.5) / fps)
    scn.frame_set(f + 1)
    pos, quat, lens = Z["cam_pos"][f].astype(float), Z["cam_quat"][f].astype(float), float(Z["cam_lens"][f])
    pts = [Z[f"pos__{a}__r15"][f] + np.array([0, 0, dz]) for a in actors if Z[f"vis__{a}"][f] for dz in (0.0, 1.6)]
    seen = CN.in_frame(pos, quat, lens, pts)
    d = CN.subject_distance(pos, quat, pts)
    if cam.animation_data:
        cam.animation_data.action = None
    cam.rotation_mode = "QUATERNION"
    best = None
    for yaw in YAWS:
        for pitch in PITCHES:
            for sc in SCALES:
                p2, q2 = CN.nudge(pos, quat, d, yaw, pitch, sc)
                if any(a and not b for a, b in zip(seen, CN.in_frame(p2, q2, lens, pts))):
                    continue
                cam.location, cam.rotation_quaternion = p2.tolist(), q2.tolist()
                sim = tone_sim(np.array(r["tone_grid"]), grid_of_render())
                row = {"yaw": yaw, "pitch": pitch, "scale": sc, "sim": round(sim, 3)}
                if yaw == 0 and pitch == 0 and sc == 1.0:
                    base = sim
                if best is None or sim > best["sim"]:
                    best = row
    if cam.animation_data:
        cam.animation_data.action = act
    gain = best["sim"] - base
    keep = gain >= MIN_GAIN and (best["yaw"], best["pitch"], best["scale"]) != (0, 0, 1.0)
    result.append({"n": s["n"], "ref_n": r["n"], "frame": f, "d": round(d, 3), "base": round(base, 3),
                   "best": best, "gain": round(gain, 3), "keep": keep})
    print(f"[cam_match] shot {s['n']}: base {base:.2f} best {best['sim']:.2f} {best} keep={keep}", flush=True)

nudges = {"schema": CN.SCHEMA, "min_gain": MIN_GAIN, "search": {"yaw": YAWS, "pitch": PITCHES, "scale": SCALES},
          "shots": [{"n": x["n"], "yaw": x["best"]["yaw"], "pitch": x["best"]["pitch"], "scale": x["best"]["scale"],
                     "d": x["d"], "gain": x["gain"]} for x in result if x["keep"]],
          "report": result}
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(nudges, indent=1), encoding="utf-8")
print(f"[cam_match] {len(nudges['shots'])} of {len(result)} shots nudged -> {OUT}", flush=True)
