"""POV walk: a person's-eye camera walking a set, with head bob, sway, breathing, handheld drift and look-arounds,
plus the events the sound and the scene need (footsteps with their surface, breaths, lights, moving objects).

    python -m bfs.povwalk plan  --plan <plan.json> --out <new walk.json>
    python -m bfs.povwalk check --walk <walk.json>
    python -m bfs blender run bfs/blender/povwalk_apply.py -- --blend <scene.blend> --walk <walk.json> --out <new.blend>
           [--frames-dir <new folder>] [--samples 64] [--res 1080x1920] [--every 1]

The plan (bs.povwalk.v1) says WHAT happens; this module works out every frame. Pure Python, no Blender.
  path      [[x, y], ...] ground points the walker follows (metres, Blender world, z up)
  eye       eye height in metres (1.6 is an adult)
  speed     [[t, m/s], ...] keys, eased between keys (0 = standing)
  stride    metres per step (0.62 is a calm adult walk); a footstep fires every stride
  looks     [{"t0", "t1", "target": [x, y, z]} or {"t0", "t1", "yaw": deg, "pitch": deg}, "in": s, "out": s]
            yaw/pitch are offsets from walking straight ahead (yaw + = left). Later looks win where they overlap.
  surfaces  [{"surface": "water", "ellipse": [cx, cy, rx, ry]}, ...]   default surface: "default_surface" (carpet)
  breath    [[t, period_s, intensity 0..1], ...] keys; "gasps": [t, ...] sharp inhales
  lights    [{"objects": [names], "emission": [names], "keys": [[t, factor], ...]}]  factor x the light's own energy
            {"flicker": {"t0", "t1", "rate": Hz, "depth": 0..1, "seed"}} expands into keys here, so sound and picture
            use the same flicker
  rotations [{"object": name, "axis": "z", "keys": [[t, degrees], ...]}]
  looks may carry "snap": true (a startled head snap): check() then allows any turn speed inside it
  water     {"material": name, "z": metres} footsteps on the "water" surface start ripple rings in that material
  sounds    passed through for bfs.walksound (positions of clocks, phones, drones ...)
House values (ours): bob 2.2 cm at 1.0 m/s, sway 1.2 cm, roll 0.5 deg, handheld 0.35 deg, head-turn speed limit in
check() 260 deg/s. Tests: bfs\\tests\\test_povwalk.py.
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

SCHEMA = "bs.povwalk.v1"
WALK_SCHEMA = "bs.povwalk.walk.v1"
BOB_M = 0.022           # vertical head bob at 1 m/s (house value)
SWAY_M = 0.012          # side to side, one cycle every two steps
ROLL_DEG = 0.5
HANDHELD_DEG = 0.35
V_NOMINAL = 1.0
MAX_TURN_DEG_S = 260.0  # check(): faster than this reads as a whip pan, not a head turn
FOOT_SIDE_M = 0.11
TURN_LIMIT_DEG_S = 130.0   # the head never turns faster than this, except inside a "snap" look (house value)
SNAP_LIMIT_DEG_S = 420.0


class WalkError(ValueError):
    pass


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def keyed(keys, t, eased=True):
    """Value of [[t, v], ...] at t: held before the first and after the last key, eased between."""
    if not keys:
        raise WalkError("empty key list")
    if t <= keys[0][0]:
        return keys[0][1]
    for (t0, v0), (t1, v1) in zip(keys, keys[1:]):
        if t <= t1:
            u = (t - t0) / max(t1 - t0, 1e-9)
            return v0 + (v1 - v0) * (smooth(u) if eased else u)
    return keys[-1][1]


class Path2:
    def __init__(self, pts):
        if len(pts) < 2:
            raise WalkError("path needs at least two points")
        self.pts = [(float(a), float(b)) for a, b in pts]
        self.cum = [0.0]
        for (x0, y0), (x1, y1) in zip(self.pts, self.pts[1:]):
            self.cum.append(self.cum[-1] + math.hypot(x1 - x0, y1 - y0))
        self.length = self.cum[-1]

    def at(self, s):
        """(x, y, heading_yaw_deg) at distance s (clamped). Yaw 0 = +y, + = toward -x (left)."""
        s = min(max(s, 0.0), self.length)
        for i in range(len(self.pts) - 1):
            if s <= self.cum[i + 1] or i == len(self.pts) - 2:
                (x0, y0), (x1, y1) = self.pts[i], self.pts[i + 1]
                seg = max(self.cum[i + 1] - self.cum[i], 1e-9)
                u = (s - self.cum[i]) / seg
                return x0 + (x1 - x0) * u, y0 + (y1 - y0) * u, math.degrees(math.atan2(-(x1 - x0), y1 - y0))
        raise WalkError("path lookup failed")


def _noise(seed, t, rate):
    """Smooth 1-D value noise in -1..1 (cosine-interpolated random knots, `rate` knots per second)."""
    x = t * rate
    i = math.floor(x)
    f = x - i
    a = random.Random(seed * 100003 + i).uniform(-1, 1)
    b = random.Random(seed * 100003 + i + 1).uniform(-1, 1)
    w = (1 - math.cos(math.pi * f)) / 2
    return a + (b - a) * w


def wrap180(a):
    return (a + 180.0) % 360.0 - 180.0


def look_angles(pos, target):
    dx, dy, dz = target[0] - pos[0], target[1] - pos[1], target[2] - pos[2]
    return math.degrees(math.atan2(-dx, dy)), math.degrees(math.atan2(dz, math.hypot(dx, dy)))


def surface_at(plan, x, y):
    for s in plan.get("surfaces", []):
        if "ellipse" in s:
            cx, cy, rx, ry = s["ellipse"]
            if ((x - cx) / rx) ** 2 + ((y - cy) / ry) ** 2 <= 1.0:
                return s["surface"]
    return plan.get("default_surface", "carpet")


def expand_lights(lights):
    out = []
    for L in lights:
        keys = [list(k) for k in L.get("keys", [])]
        fl = L.get("flicker")
        if fl:
            rng = random.Random(fl.get("seed", 1))
            t, t1 = float(fl["t0"]), float(fl["t1"])
            base = keyed(keys, t, eased=False) if keys else 1.0
            fkeys = [[round(t - 0.01, 4), base]]
            while t < t1:
                dip = 1.0 - float(fl.get("depth", 0.8)) * rng.random() ** 0.7
                fkeys.append([round(t, 4), round(max(0.0, dip), 3)])
                t += rng.uniform(0.4, 1.6) / float(fl.get("rate", 8.0))
            fkeys.append([round(t1, 4), base])
            keys = sorted([k for k in keys if k[0] < fkeys[0][0] or k[0] > t1] + fkeys)
        out.append({"objects": L.get("objects", []), "emission": L.get("emission", []), "keys": keys,
                    "hard": bool(L.get("hard", True)), "label": L.get("label", "")})
    return out


def load_plan(path) -> dict:
    plan = json.loads(Path(path).read_text(encoding="utf-8"))
    if plan.get("schema") != SCHEMA:
        raise WalkError(f"plan schema must be {SCHEMA}")
    for key in ("path", "speed", "fps", "seconds"):
        if key not in plan:
            raise WalkError(f"plan needs '{key}'")
    return plan


def compile_walk(plan: dict) -> dict:
    fps = int(plan["fps"])
    n = int(round(float(plan["seconds"]) * fps))
    path = Path2(plan["path"])
    eye = float(plan.get("eye", 1.6))
    stride = float(plan.get("stride", 0.62))
    seed = int(plan.get("seed", 7))
    looks = plan.get("looks", [])
    breath_keys = plan.get("breath", [[0, 4.0, 0.4]])
    sub = 8
    dt = 1.0 / (fps * sub)
    s = 0.0
    frames, steps = [], []
    next_step = stride * 0.5
    foot = 0
    last_yaw = None
    last_pitch = None
    breath_phase = 0.0
    stopped_stepped = True
    for k in range(n * sub + 1):
        t = k * dt
        v = max(0.0, float(keyed(plan["speed"], t)))
        s_prev = s
        s = min(path.length, s + v * dt)
        if v > 0.02:
            stopped_stepped = False
        if s >= next_step and s > s_prev:
            x, y, hd = path.at(s)
            side = FOOT_SIDE_M * (1 if foot == 0 else -1)
            fx = x + side * math.cos(math.radians(hd)) - 0.25 * math.sin(math.radians(-hd))
            fy = y + side * math.sin(math.radians(hd)) + 0.25 * math.cos(math.radians(-hd))
            steps.append({"t": round(t, 4), "frame": round(t * fps) + 1, "foot": "LR"[foot], "pos": [round(fx, 3), round(fy, 3)],
                          "surface": surface_at(plan, fx, fy), "speed": round(v, 3)})
            foot ^= 1
            next_step += stride
        if v <= 0.02 and not stopped_stepped and steps:
            # the trailing foot comes alongside when the walker stops: one soft settle step
            x, y, hd = path.at(s)
            steps.append({"t": round(t + 0.12, 4), "frame": round((t + 0.12) * fps) + 1, "foot": "LR"[foot],
                          "pos": [round(x, 3), round(y, 3)], "surface": surface_at(plan, x, y), "speed": 0.0, "settle": True})
            stopped_stepped = True
            next_step = s + stride * 0.5
        period, _intensity = keyed([[b[0], b[1]] for b in breath_keys], t), keyed([[b[0], b[2]] for b in breath_keys], t)
        breath_phase += dt / max(period, 0.5)
        if k % sub:
            continue
        x, y, heading = path.at(s)
        amp = min(1.0, v / V_NOMINAL)
        cyc = s / stride
        bob = -BOB_M * amp * (1 + math.cos(2 * math.pi * cyc)) / 2
        sway = SWAY_M * amp * math.sin(math.pi * cyc)
        breath_z = 0.004 * math.sin(2 * math.pi * breath_phase) * (1 - 0.6 * amp)
        hx = x + sway * math.cos(math.radians(heading))
        hy = y + sway * math.sin(math.radians(heading))
        z = eye + bob + breath_z
        yaw, pitch = heading, -2.0
        for lk in looks:
            t0, t1 = float(lk["t0"]), float(lk["t1"])
            ti, to = float(lk.get("in", 0.6)), float(lk.get("out", 0.6))
            if t < t0 or t > t1 + to:
                continue
            w = smooth((t - t0) / max(ti, 1e-3)) if t < t0 + ti else (1.0 if t <= t1 else 1 - smooth((t - t1) / max(to, 1e-3)))
            if "target" in lk:
                ty, tp = look_angles((hx, hy, z), lk["target"])
            else:
                ty, tp = heading + float(lk.get("yaw", 0)), float(lk.get("pitch", 0))
            yaw = yaw + wrap180(ty - yaw) * w if "target" in lk else yaw + (ty - heading) * w
            pitch = pitch + (tp - pitch) * w
        hand = HANDHELD_DEG * (0.6 + 0.4 * amp)
        yaw += hand * _noise(seed, t, 0.6) + 0.12 * _noise(seed + 1, t, 2.2)
        pitch += hand * _noise(seed + 2, t, 0.5) + 0.25 * math.sin(2 * math.pi * breath_phase) * (1 - 0.5 * amp)
        roll = ROLL_DEG * amp * math.sin(math.pi * cyc) + 0.25 * _noise(seed + 3, t, 0.4)
        in_snap = any(lk.get("snap") and float(lk["t0"]) <= t <= float(lk["t1"]) + float(lk.get("out", 0.6)) for lk in looks)
        lim = (SNAP_LIMIT_DEG_S if in_snap else float(plan.get("turn_limit", TURN_LIMIT_DEG_S))) / fps
        if last_yaw is not None:
            yaw = last_yaw + max(-lim, min(lim, wrap180(yaw - last_yaw)))      # continuous and rate-limited
            pitch = last_pitch + max(-lim, min(lim, pitch - last_pitch))
        last_yaw, last_pitch = yaw, pitch
        frames.append([round(hx, 4), round(hy, 4), round(z, 4), round(yaw, 3), round(pitch, 3), round(roll, 3)])
    breaths = []
    t, phase = 0.0, 0.0
    total = float(plan["seconds"])
    while t < total:
        period = keyed([[b[0], b[1]] for b in breath_keys], t)
        inten = keyed([[b[0], b[2]] for b in breath_keys], t)
        breaths.append({"t": round(t, 3), "kind": "in", "dur": round(period * 0.4, 3), "intensity": round(inten, 3)})
        breaths.append({"t": round(t + period * 0.42, 3), "kind": "out", "dur": round(period * 0.5, 3), "intensity": round(inten, 3)})
        t += period
    for g in plan.get("gasps", []):
        breaths.append({"t": float(g), "kind": "gasp", "dur": 0.35, "intensity": 1.0})
    breaths.sort(key=lambda b: b["t"])
    return {"schema": WALK_SCHEMA, "fps": fps, "frames": n, "seconds": total, "camera": plan.get("camera", {}),
            "frame_data": frames[:n], "fields": ["x", "y", "z", "yaw_deg", "pitch_deg", "roll_deg"],
            "steps": [st for st in steps if st["t"] < total], "breaths": breaths,
            "lights": expand_lights(plan.get("lights", [])), "rotations": plan.get("rotations", []),
            "water": plan.get("water"), "sounds": plan.get("sounds", {}), "plan_title": plan.get("title", ""),
            "looks": looks}


def check(walk: dict) -> dict:
    fps = walk["fps"]
    fd = walk["frame_data"]
    faults, notes = [], []
    if len(fd) != walk["frames"]:
        faults.append(f"frame count {len(fd)} != {walk['frames']}")
    snaps = [(float(lk["t0"]), float(lk["t1"]) + float(lk.get("out", 0.6))) for lk in walk.get("looks", []) if lk.get("snap")]
    def in_snap(i):
        t = i / fps
        return any(a <= t <= b for a, b in snaps)
    turn = max((abs(fd[i + 1][3] - fd[i][3]) * fps for i in range(len(fd) - 1) if not in_snap(i)), default=0.0)
    if turn > MAX_TURN_DEG_S:
        faults.append(f"head turn {turn:.0f} deg/s exceeds {MAX_TURN_DEG_S:.0f}: reads as a whip pan")
    gaps = [b["t"] - a["t"] for a, b in zip(walk["steps"], walk["steps"][1:]) if not b.get("settle")]
    if gaps and min(gaps) < 0.3:
        faults.append(f"steps {min(gaps):.2f} s apart: faster than a run")
    zs = [f[2] for f in fd]
    if zs and max(zs) - min(zs) > 0.08:
        faults.append(f"eye height varies {max(zs) - min(zs):.3f} m: bob too big")
    surf = sorted({s["surface"] for s in walk["steps"]})
    notes.append(f"{len(walk['steps'])} steps on {', '.join(surf) or 'nothing'}; fastest head turn {turn:.0f} deg/s")
    return {"faults": faults, "notes": notes, "exit": 1 if faults else 0}


def fresh(out) -> Path:
    p = Path(out)
    if p.exists():
        raise WalkError(f"{p} exists: never overwritten, pick a new name")
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.povwalk")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--plan", required=True)
    p.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("--walk", required=True)
    a = ap.parse_args(argv)
    try:
        if a.cmd == "plan":
            walk = compile_walk(load_plan(a.plan))
            rep = check(walk)
            fresh(a.out).write_text(json.dumps(walk), encoding="utf-8")
            print(json.dumps({"out": a.out, **rep}, indent=2))
            return rep["exit"]
        rep = check(json.loads(Path(a.walk).read_text(encoding="utf-8")))
        print(json.dumps(rep, indent=2))
        return rep["exit"]
    except (WalkError, OSError, json.JSONDecodeError) as e:
        print(f"povwalk: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
