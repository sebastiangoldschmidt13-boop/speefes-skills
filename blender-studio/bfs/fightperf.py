"""Fight performance -> per-frame bake (actors, camera, effects, screen, light) for Blender and Roblox.

    python -m bfs.fightperf bake <perf.json> --out <bake_dir>        writes bake.json (meta) + bake.npz (arrays)
    python -m bfs.fightperf check <perf.json>                          spec errors, shot cover, unknown poses

Performance schema bs.fightperf.v1 (times inside a shot are fractions u of the shot, 0..1):
  shots[]: {n, t0, t1, light, steps, cam: [keys], pan: [px_x, px_y] | null, actors: {id: [keys]}, fx: [..], screen: [..]}
  actor key: {u, at:[x,y], z, yaw, pose, tilt:[pitch, roll], ground, e, hide}   (missing fields carry from the key before,
             except hide: an actor is off stage from a key with hide=true to the next key without it; tilt: missing
             means upright [0, 0]; ground: missing means grounded when z <= 0.6, airborne above)
  shot: light_at [[u, preset], ...] switches the light preset inside a shot
  camera key: {u, tgt, d, yaw, pitch, lens, roll, sx, sy, shake, e}       tgt "W.head" | "mid.chest" | [x,y,z]
              shot language instead of tgt/d/yaw: {face: "W", side: deg, size: ECU|CU|MCU|MS|MWS|WS|LS|EWS} (see SIZES)
One performance drives both rigs: R15 local rotations and R6 local rotations (bfs.fightrig.solve_r6) are both baked.
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np

from bfs import fightrig as FR

SCHEMA = "bs.fightperf.v1"
BAKE_SCHEMA = "bs.fightbake.v1"
SENSOR = 36.0
ANCHORS = {"head": "Head", "chest": "UpperTorso", "hip": "LowerTorso", "rhand": "RightHand", "lhand": "LeftHand",
           "rfoot": "RightFoot", "lfoot": "LeftFoot", "rarm": "RightLowerArm", "larm": "LeftLowerArm",
           "rknee": "RightLowerLeg", "lknee": "LeftLowerLeg", "root": "HumanoidRootPart"}
LIGHTS = ["warm", "warm_bright", "dark_purple", "dark_green", "red_dark", "sunset_back", "white_void", "black", "dust_haze", "dim_warm"]


IMPACT_FX = ("burst", "shards", "ring", "debris")   # effects that mean a hit landed: they kick the camera (impact_shake)

def ease(u, mode):
    u = min(1.0, max(0.0, u))
    if mode == "lin":
        return u
    if mode == "hold":
        return 0.0
    if mode == "out":
        return 1 - (1 - u) ** 3
    if mode == "in":
        return u ** 3
    if mode == "snap":
        return 1 - (1 - u) ** 6
    return u * u * (3 - 2 * u)


def _carry(keys, fields):
    out, last = [], {}
    for k in sorted(keys, key=lambda k: k["u"]):
        full = dict(last)
        full.update(k)
        for f, dv in fields.items():
            full.setdefault(f, dv)
        if fields is ACTOR_FIELDS:
            # tilt never carries; ground defaults from the height: a key that does not say is grounded unless its
            # (carried) z is above 0.6 studs. A carried tumble tilt or airborne flag made later landings float.
            if "tilt" not in k:
                full["tilt"] = [0.0, 0.0]
            if "ground" not in k:
                full["ground"] = full["z"] <= 0.6
        out.append(full)
        last = {f: full[f] for f in fields}
    return out


ACTOR_FIELDS = {"at": [0.0, 0.0], "z": 0.0, "yaw": 0.0, "pose": "stand", "tilt": [0.0, 0.0], "ground": True, "e": "io"}
CAM_FIELDS = {"tgt": [0.0, 0.0, 3.0], "d": 12.0, "yaw": 0.0, "pitch": 5.0, "lens": 35.0, "roll": 0.0, "sx": 0.0, "sy": 0.0,
              "shake": 0.0, "e": "io"}


def _interp_keys(keys, u):
    if u <= keys[0]["u"]:
        return keys[0], keys[0], 0.0
    for a, b in zip(keys, keys[1:]):
        if a["u"] <= u <= b["u"]:
            span = max(1e-6, b["u"] - a["u"])
            return a, b, ease((u - a["u"]) / span, b.get("e", "io"))
    return keys[-1], keys[-1], 0.0


def _lerp(a, b, w):
    if isinstance(a, (list, tuple)):
        return [x + (y - x) * w for x, y in zip(a, b)]
    return a + (b - a) * w


def _angle_lerp(a, b, w):
    d = ((b - a + 180) % 360) - 180
    return a + d * w


def actor_state(keys, u):
    a, b, w = _interp_keys(keys, u)
    pose = FR.blend(FR.resolve(a["pose"]), FR.resolve(b["pose"]), w)
    return {"at": _lerp(a["at"], b["at"], w), "z": _lerp(a["z"], b["z"], w), "yaw": _angle_lerp(a["yaw"], b["yaw"], w),
            "tilt": _lerp(a["tilt"], b["tilt"], w), "ground": a["ground"] if w < 0.5 else b["ground"], "pose": pose,
            "hide": bool(a.get("hide", False) if w < 1.0 else b.get("hide", False))}


def root_rotation(yaw, tilt):
    return FR.rz(math.radians(yaw)) @ FR.rx(math.radians(tilt[0])) @ FR.ry(math.radians(tilt[1]))


def pose_actor(st, rig="r15"):
    """-> (root_pos, root_rot, local, world) for one rig, grounded."""
    local15 = FR.local_rotations(st["pose"])
    Rr = root_rotation(st["yaw"], st["tilt"])
    _, _, hz = FR.RIGS[rig]
    local = local15 if rig == "r15" else FR.solve_r6(local15, Rr)
    pos = np.array([st["at"][0], st["at"][1], hz + st["z"]], float)
    world = FR.fk(rig, local, pos, Rr)
    if st["ground"]:
        mz = FR.corners(rig, world)[:, 2].min()
        pos[2] += (st["z"] - mz) if True else 0.0
        world = FR.fk(rig, local, pos, Rr)
    return pos, Rr, local, world


def anchor_point(spec, worlds, rig="r15"):
    if isinstance(spec, (list, tuple)):
        return np.array(spec, float)
    who, part = (spec.split(".") + ["chest"])[:2]
    pn = ANCHORS.get(part, part)
    if rig == "r6":
        pn = {"UpperTorso": "Torso", "LowerTorso": "Torso", "RightHand": "Right Arm", "LeftHand": "Left Arm",
              "RightFoot": "Right Leg", "LeftFoot": "Left Leg", "RightLowerArm": "Right Arm", "LeftLowerArm": "Left Arm",
              "RightLowerLeg": "Right Leg", "LeftLowerLeg": "Left Leg"}.get(pn, pn)
    if who == "mid":
        pts = [anchor_point(f"{a}.{part}", worlds, rig) for a in worlds]
        return np.mean(pts, axis=0) if pts else np.zeros(3)
    w = worlds.get(who)
    if w is None:
        return np.zeros(3)
    if pn in ("RightHand", "LeftHand", "Right Arm", "Left Arm") and rig == "r6":
        R, piv, c = w[pn]
        return c + R @ np.array([0, 0, -0.9])
    return w[pn][2]


# shot sizes: frame height in studs (R15 is about 5 studs tall) and the anchor the size frames
SIZES = {"ECU": (0.9, "head"), "CU": (1.9, "head"), "MCU": (2.7, "head"), "MS": (3.6, "chest"), "MWS": (5.0, "chest"),
         "WS": (7.0, "hip"), "LS": (11.0, "hip"), "EWS": (16.0, "hip")}


def resolve_shot_language(keys, worlds_at, f0, f1):
    """Camera keys may say {face: "W", side: deg, size: "MS"} instead of tgt/d/yaw. Resolved at the key's own frame:
    yaw = the yaw that looks at that head's face, plus side (+ moves the camera round toward the actor's right); d from the
    size and the lens; tgt = that actor's anchor for the size unless the key gives tgt. With a "mid" tgt (two-shot) the
    yaw is measured from the profile across the line between the fighters with `face` on screen left, and the distance
    grows until both fit with a margin."""
    out = []
    for k in keys:
        k = dict(k)
        who = k.get("face")
        if who:
            fk = int(round(f0 + k["u"] * max(0, f1 - 1 - f0)))
            wd = worlds_at(fk)
            w = wd.get(who)
            two = isinstance(k.get("tgt"), str) and k["tgt"].startswith("mid") and w is not None and len(wd) > 1
            if two:
                # two-shot: side 0 is the clean profile across the line between the fighters, `face` on screen left
                other = [a for a in wd if a != who][0]
                v = (anchor_point(f"{other}.hip", wd) - anchor_point(f"{who}.hip", wd))[:2]
                k["yaw"] = (math.degrees(math.atan2(v[1], -v[0])) + k.get("side", 0.0)) % 360
            elif w is not None:
                fwd = w["Head"][0] @ np.array([0.0, 1.0, 0.0])
                if np.hypot(fwd[0], fwd[1]) < 0.6:   # head thrown back or down: its yaw is noise, use the chest
                    fwd = w["UpperTorso"][0] @ np.array([0.0, 1.0, 0.0])
                k["yaw"] = (math.degrees(math.atan2(fwd[0], fwd[1])) + k.get("side", 0.0)) % 360
            size = k.get("size")
            if size:
                h, anc = SIZES[size]
                lens = k.get("lens", CAM_FIELDS["lens"])
                vf = 2 * math.atan(math.tan(hfov(lens) / 2) * 9 / 16)
                d = h / (2 * math.tan(vf / 2))
                k.setdefault("tgt", f"{who}.{anc}")
                if isinstance(k["tgt"], str) and k["tgt"].startswith("mid") and len(wd) > 1:
                    hips = [anchor_point(f"{a}.hip", wd) for a in wd]
                    sep = max(np.linalg.norm((p1 - p2)[:2]) for p1 in hips for p2 in hips)
                    d = max(d, (sep / 2 + 1.6) / math.tan(hfov(lens) / 2))
                k["d"] = round(d, 3)
        out.append(k)
    return out


def look_rot(cam, tgt, roll=0.0):
    """Blender camera rotation: camera looks down its -Z, +Y up."""
    f = tgt - cam
    f /= np.linalg.norm(f) + 1e-9
    up = np.array([0, 0, 1.0])
    if abs(f @ up) > 0.999:
        up = np.array([0, 1.0, 0])
    r = np.cross(f, up)
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    M = np.stack([r, u, -f], axis=1)
    return M @ FR.rz(math.radians(roll))


def hfov(lens, aspect=16 / 9):
    return 2 * math.atan(SENSOR / (2 * lens))


# --- effects -------------------------------------------------------------------------------------------------------
class FxPrim:
    def __init__(self, shape, color, emit, n, alpha_mode="blend", name="fx"):
        self.shape, self.color, self.emit, self.alpha_mode, self.name = shape, color, emit, alpha_mode, name
        self.pos = np.zeros((n, 3))
        self.quat = np.tile([1.0, 0, 0, 0], (n, 1))
        self.scale = np.zeros((n, 3))
        self.alpha = np.zeros(n)

    def set(self, f, pos, rot=None, scale=(1, 1, 1), alpha=1.0):
        self.pos[f] = pos
        if rot is not None:
            self.quat[f] = FR.mat_to_quat(rot)
        self.scale[f] = scale
        self.alpha[f] = alpha

    def meta(self):
        return {"shape": self.shape, "color": self.color, "emit": self.emit, "alpha_mode": self.alpha_mode, "name": self.name}


def _rng(seed):
    return np.random.default_rng(seed)


def _dir_rot(d):
    """Rotation taking +Z to direction d."""
    return FR.align(np.array([0, 0, 1.0]), np.asarray(d, float))


def fx_prims(fx, frames, fps, t0, t1, worlds_at, seed, cam_at):
    """Build primitives for one fx event. frames: global frame indices of the shot. worlds_at(f) -> actor worlds."""
    typ = fx["type"]
    u0, u1 = fx.get("u0", 0.0), fx.get("u1", 1.0)
    fa, fb = int(round((t0 + u0 * (t1 - t0)) * fps)), int(round((t0 + u1 * (t1 - t0)) * fps))
    fa, fb = max(fa, frames[0]), min(fb, frames[-1] + 1)
    if fb <= fa:
        return []
    col = fx.get("color", [1.0, 0.4, 1.0])
    emit = fx.get("emit", 3.0)
    size = fx.get("size", 1.0)
    rng = _rng(seed)
    out = []
    total = fx["_n"]

    def anchor(f):
        return anchor_point(fx.get("at", "W.rhand"), worlds_at(f))

    a0 = anchor(fa)
    dur = max(1, fb - fa)
    if typ in ("burst", "impact"):
        nsp = fx.get("n", 12)
        core = FxPrim("sphere", col, emit * 1.5, total, name="burst_core")
        dirs = rng.normal(size=(nsp, 3))
        if fx.get("flat", True):
            # spikes in the camera plane read best
            cp = cam_at(fa)
            v = cp - a0
            v /= np.linalg.norm(v) + 1e-9
            dirs -= np.outer(dirs @ v, v)
        dirs /= np.linalg.norm(dirs, axis=1, keepdims=True) + 1e-9
        spikes = [FxPrim("cone", col, emit, total, name="burst_spike") for _ in range(nsp)]
        lens = rng.uniform(0.6, 1.4, nsp) * size * 2.2
        for f in range(fa, fb):
            k = (f - fa) / dur
            grow = ease(min(1, k / 0.25), "out")
            fade = 1 - ease(max(0, (k - 0.35) / 0.65), "in")
            p = anchor(f) if fx.get("follow") else a0
            core.set(f, p, None, [size * 0.7 * grow] * 3, 0.9 * fade)
            for d, sp, L in zip(dirs, spikes, lens):
                sp.set(f, p + d * L * grow * 0.5, _dir_rot(d), [0.18 * size, 0.18 * size, L * grow], fade)
        out += [core] + spikes
    elif typ == "aura":
        nsp = fx.get("n", 7)
        core = FxPrim("sphere", col, emit, total, name="aura_core")
        spikes = [FxPrim("cone", col, emit * 1.3, total, name="aura_spike") for _ in range(nsp)]
        base = rng.normal(size=(nsp, 3))
        base /= np.linalg.norm(base, axis=1, keepdims=True)
        for f in range(fa, fb):
            k = (f - fa) / dur
            env = min(1, k / 0.15) * min(1, (1 - k) / 0.1 + 0.001)
            p = anchor(f)
            core.set(f, p, None, [size * (0.55 + 0.08 * math.sin(f * 1.7))] * 3, 0.55 * env)
            for i, (d, sp) in enumerate(zip(base, spikes)):
                L = size * (0.6 + 0.6 * abs(math.sin(f * 0.9 + i * 2.1)))
                dd = d + 0.25 * np.array([math.sin(f * 0.3 + i), math.cos(f * 0.4 + i), 0.6])
                dd /= np.linalg.norm(dd)
                sp.set(f, p + dd * L * 0.5, _dir_rot(dd), [0.16 * size, 0.16 * size, L], env)
        out += [core] + spikes
    elif typ == "beam":
        bm = FxPrim("cylinder", col, emit * 1.5, total, name="beam")
        glow = FxPrim("cylinder", col, emit * 0.6, total, name="beam_glow")
        tgt = fx.get("to")
        for f in range(fa, fb):
            k = (f - fa) / dur
            p = anchor(f) if fx.get("follow") else a0
            q = anchor_point(tgt, worlds_at(f)) if isinstance(tgt, str) else (p + np.asarray(tgt, float) if tgt is not None else p + np.array([0, 20.0, 0]))
            d = q - p
            L = np.linalg.norm(d) * ease(min(1, k / 0.3), "out")
            fade = 1 - ease(max(0, (k - 0.6) / 0.4), "in")
            dn = d / (np.linalg.norm(d) + 1e-9)
            w = fx.get("width", 0.5) * size
            bm.set(f, p + dn * L * 0.5, _dir_rot(dn), [w, w, L], fade)
            glow.set(f, p + dn * L * 0.5, _dir_rot(dn), [w * 2.6, w * 2.6, L], 0.35 * fade)
        out += [bm, glow]
    elif typ == "ribbon":
        segs = fx.get("segs", 40)
        prims = [FxPrim("cylinder", col, emit, total, name="ribbon") for _ in range(segs)]   # round: no twisting flat faces (read as beads)
        p_to = fx.get("to", [20.0, 0, 0])
        amp, waves = fx.get("amp", 1.0), fx.get("waves", 2.0)
        for f in range(fa, fb):
            k = (f - fa) / dur
            p = anchor(f) if fx.get("follow") else a0
            q = anchor_point(p_to, worlds_at(f)) if isinstance(p_to, str) else p + np.asarray(p_to, float)
            d = q - p
            L = np.linalg.norm(d)
            dn = d / (L + 1e-9)
            side = np.cross(dn, [0, 0, 1.0])
            if np.linalg.norm(side) < 1e-6:
                side = np.array([1.0, 0, 0])
            side /= np.linalg.norm(side)
            reveal = ease(min(1, k / fx.get("travel", 0.5)), "out")
            fade = 1 - ease(max(0, (k - 0.75) / 0.25), "in")
            pts = []
            jag = fx.get("jag", 0.0)   # lightning: random kinks re-rolled every 2 frames, from their own generator (the shared rng stays untouched)
            jr = np.random.RandomState((int(fx.get("seed", 7)) * 9973 + f // 2) % (2 ** 31)) if jag else None
            for i in range(segs + 1):
                s = i / segs
                ph = s * waves * 2 * math.pi + f * 0.35
                q_ = p + dn * L * s + (side * math.sin(ph) + np.array([0, 0, 0.5]) * math.cos(ph * 0.7)) * amp * math.sin(math.pi * s)
                if jag:
                    q_ = q_ + (side * jr.normal() + np.array([0, 0, 0.35]) * jr.normal()) * jag * math.sin(math.pi * s) ** 0.5
                pts.append(q_)
            for i, pr in enumerate(prims):
                s = (i + 0.5) / segs
                a, b = pts[i], pts[i + 1]
                seg = b - a
                ln = np.linalg.norm(seg)
                vis = 1.0 if s <= reveal else 0.0
                pr.set(f, (a + b) / 2, _dir_rot(seg), [fx.get("width", 0.12), fx.get("width", 0.12), ln * 1.0], fade * vis)   # no end overlap: doubled alpha read as beads
        out += prims
    elif typ in ("debris", "shards", "dust"):
        n = fx.get("n", 14)
        shape = {"debris": "box", "shards": "shard", "dust": "sphere"}[typ]
        prims = [FxPrim(shape, col, fx.get("emit", 0.0 if typ != "shards" else 1.5), total,
                        alpha_mode="blend", name=typ) for _ in range(n)]
        cone = np.asarray(fx.get("dir", [0, 0, 1.0]), float)
        cone /= np.linalg.norm(cone) + 1e-9
        spread = fx.get("spread", 0.8)
        speed = fx.get("speed", 18.0)
        g = fx.get("gravity", 60.0 if typ != "dust" else 0.0)
        vels = []
        for _ in range(n):
            v = cone + rng.normal(size=3) * spread
            v /= np.linalg.norm(v)
            vels.append(v * speed * rng.uniform(0.4, 1.2))
        sizes = rng.uniform(0.5, 1.3, n) * size * (0.6 if typ == "debris" else (0.25 if typ == "shards" else 1.6))
        spins = rng.normal(size=(n, 3)) * 8
        for f in range(fa, fb):
            tt = (f - fa) / fps
            k = (f - fa) / dur
            for i, pr in enumerate(prims):
                p = a0 + vels[i] * tt * (0.25 if typ == "dust" else 1.0) + np.array([0, 0, -0.5 * g * tt * tt])
                if typ != "dust" and p[2] < sizes[i] * 0.4:
                    p[2] = sizes[i] * 0.4
                rot = FR.rz(spins[i, 2] * tt) @ FR.ry(spins[i, 1] * tt) @ FR.rx(spins[i, 0] * tt)
                if typ == "dust":
                    s = sizes[i] * (0.4 + 1.2 * ease(k, "out"))
                    pr.set(f, p, rot, [s, s, s * 0.8], fx.get("alpha", 0.3) * (1 - ease(k, "in")))
                else:
                    s = sizes[i]
                    sc = [s, s * 0.7, s * 0.5] if typ == "debris" else [s, s * 0.15, s * 1.6]
                    pr.set(f, p, rot, sc, 1.0 if k < 0.85 else (1 - k) / 0.15)
        out += prims
    elif typ == "bottle":
        body = FxPrim("bottle", col, fx.get("emit", 0.0), total, name="bottle")
        p_to = fx.get("to")
        arc = fx.get("arc", 2.0)
        for f in range(fa, fb):
            k = (f - fa) / dur
            q = anchor_point(p_to, worlds_at(f)) if isinstance(p_to, str) else (a0 + np.asarray(p_to, float) if p_to is not None else a0)
            p = a0 + (q - a0) * k + np.array([0, 0, arc * 4 * k * (1 - k)])
            rot = FR.rx(f * fx.get("spin", 0.6)) @ FR.rz(0.3)
            if fx.get("held"):
                p = anchor(f)
                rot = worlds_at(f)[fx["at"].split(".")[0]][ANCHORS.get(fx["at"].split(".")[1], "RightHand")][0] @ FR.rx(math.pi)
                # grip: slide the bottle along its own length so the neck sits in the fist and the body shows
                # (a block hand is about 1 stud, as long as a real bottle; centred, the bottle hides inside it)
                p = p + rot @ np.array([0.0, 0.0, -fx.get("grip", 0.0) * size])
            body.set(f, p, rot, [size] * 3, 1.0)
        out.append(body)
    elif typ == "ring":
        rg = FxPrim("ring", col, emit, total, name="ring")
        nrm = np.asarray(fx.get("normal", [0, 0, 1.0]), float)
        for f in range(fa, fb):
            k = (f - fa) / dur
            r = fx.get("r", 6.0) * ease(k, "out") + 0.2
            rg.set(f, a0, _dir_rot(nrm), [r, r, r], 1 - ease(k, "in"))
        out.append(rg)
    elif typ == "orbs":
        n = fx.get("n", 30)
        prims = [FxPrim("sphere", col, emit, total, name="orb") for _ in range(n)]
        box = np.asarray(fx.get("box", [30, 30, 10]), float)
        base = a0 + (rng.uniform(-0.5, 0.5, (n, 3)) * box)
        drift = rng.normal(size=(n, 3)) * fx.get("drift", 2.0)
        sz = rng.uniform(0.1, 0.35, n) * size
        for f in range(fa, fb):
            tt = (f - fa) / fps
            k = (f - fa) / dur
            env = min(1, k / 0.1) * min(1, (1 - k) / 0.1 + 0.001)
            for i, pr in enumerate(prims):
                pr.set(f, base[i] + drift[i] * tt, None, [sz[i]] * 3, env * (0.6 + 0.4 * math.sin(f * 0.5 + i)))
        out += prims
    elif typ == "smear":
        # a motion smear behind a limb: stretched translucent box from the limb's old position to new
        sm = FxPrim("box", col, fx.get("emit", 0.3), total, name="smear")
        lag = fx.get("lag", 3)
        for f in range(fa, fb):
            p = anchor(f)
            q = anchor(max(fa, f - lag))
            d = p - q
            L = np.linalg.norm(d)
            if L < 1e-3:
                continue
            sm.set(f, (p + q) / 2, _dir_rot(d), [0.9 * size, 0.5 * size, L], fx.get("alpha", 0.45))
        out.append(sm)
    return out


def screen_track(sc, N, fps, t0, t1):
    a = np.zeros(N)
    u0, u1 = sc.get("u0", 0.0), sc.get("u1", 1.0)
    fa, fb = int(round((t0 + u0 * (t1 - t0)) * fps)), int(round((t0 + u1 * (t1 - t0)) * fps))
    fb = max(fb, fa + 1)
    peak = sc.get("alpha", 1.0)
    shape = sc.get("shape", "decay")
    for f in range(max(0, fa), min(N, fb)):
        k = (f - fa) / max(1, fb - fa)
        if shape == "decay":
            a[f] = peak * (1 - ease(k, "out"))
        elif shape == "hold":
            a[f] = peak
        elif shape == "rise":
            a[f] = peak * ease(k, "in")
        elif shape == "pulse":
            a[f] = peak * math.sin(math.pi * k)
    return a


def bake(perf, out_dir=None):
    fps = perf.get("fps", 24)
    dur = perf["duration"]
    N = int(round(dur * fps))
    shots = sorted(perf["shots"], key=lambda s: s["t0"])
    actors = list(perf["actors"])
    rigs = ("r15", "r6")
    A = {a: {r: {"pos": np.zeros((N, 3)), "quat": np.tile([1.0, 0, 0, 0], (N, 1)),
                 "local": {p: np.tile([1.0, 0, 0, 0], (N, 1)) for p in FR.RIGS[r][1]}} for r in rigs} for a in actors}
    vis = {a: np.zeros(N, bool) for a in actors}
    cam_pos, cam_quat, cam_lens = np.zeros((N, 3)), np.tile([1.0, 0, 0, 0], (N, 1)), np.full(N, 35.0)
    shot_of = np.zeros(N, int)
    light = np.zeros(N, int)
    fx_all, scr_all = [], []
    worlds_cache = {}

    def shot_for_frame(f):
        t = f / fps
        for s in shots:
            if s["t0"] - 1e-6 <= t < s["t1"] - 1e-6:
                return s
        return shots[-1]

    # pass 1: actors
    for f in range(N):
        s = shot_for_frame(f)
        shot_of[f] = s["n"]
        lname = s.get("light", "warm")
        for lu, ln in s.get("light_at", []):   # [[u, preset], ...]: light change inside a shot (under a dip)
            if f / fps >= s["t0"] + lu * (s["t1"] - s["t0"]):
                lname = ln
        light[f] = LIGHTS.index(lname)
        steps = s.get("steps", 1)
        tq = math.floor(f / steps) * steps / fps
        u = (tq - s["t0"]) / max(1e-6, s["t1"] - s["t0"])
        worlds_cache[f] = {}
        for a in actors:
            keys = s.get("actors", {}).get(a)
            if not keys:
                A[a]["r15"]["pos"][f] = [0, 0, -500]
                A[a]["r6"]["pos"][f] = [0, 0, -500]
                continue
            st = actor_state(_carry(keys, ACTOR_FIELDS), u)
            if st["hide"]:   # off stage for this part of the shot ("hide" never carries to the next key)
                A[a]["r15"]["pos"][f] = [0, 0, -500]
                A[a]["r6"]["pos"][f] = [0, 0, -500]
                continue
            vis[a][f] = True
            for r in rigs:
                pos, Rr, local, world = pose_actor(st, r)
                A[a][r]["pos"][f] = pos
                A[a][r]["quat"][f] = FR.mat_to_quat(Rr)
                for p in FR.RIGS[r][1]:
                    A[a][r]["local"][p][f] = FR.mat_to_quat(local[p])
                if r == "r15":
                    worlds_cache[f][a] = world

    if perf.get("polish"):   # follow-through, drag and breath on the upper body (bfs.animpolish); contacts stay put
        from bfs import animpolish
        for k, a in enumerate(actors):
            for r in rigs:
                A[a][r]["local"] = animpolish.polish_tracks(A[a][r]["local"], shot_of, vis[a], r, fps, seed=k)
        for f in range(N):   # the camera and effects follow the polished bodies
            for a in actors:
                if vis[a][f]:
                    local = {p: FR.quat_to_mat(A[a]["r15"]["local"][p][f]) for p in FR.RIGS["r15"][1]}
                    worlds_cache[f][a] = FR.fk("r15", local, A[a]["r15"]["pos"][f], FR.quat_to_mat(A[a]["r15"]["quat"][f]))

    def worlds_at(f):
        return worlds_cache.get(min(max(f, 0), N - 1), {})

    # pass 2: camera
    for s in shots:
        f0, f1 = int(round(s["t0"] * fps)), int(round(s["t1"] * fps))
        keys = _carry(resolve_shot_language(s["cam"], worlds_at, f0, min(f1, N)), CAM_FIELDS)
        pan = s.get("pan")
        yaw_off = pitch_off = 0.0
        # impact shake: a camera kick at each hit effect of the shot, decaying over ~0.2 s (perf "impact_shake", degrees)
        ish = perf.get("impact_shake", 0.0) * s.get("impact_shake", 1.0)
        hits = [f0 + fx_["u0"] * (f1 - f0) for fx_ in s.get("fx", []) if fx_.get("type") in IMPACT_FX] if ish else []
        for f in range(f0, min(f1, N)):
            u = (f / fps - s["t0"]) / max(1e-6, s["t1"] - s["t0"])
            a, b, w = _interp_keys(keys, u)
            tgt_a, tgt_b = anchor_point(a["tgt"], worlds_at(f)), anchor_point(b["tgt"], worlds_at(f))
            tgt = tgt_a + (tgt_b - tgt_a) * w
            d, yaw, pitch = _lerp(a["d"], b["d"], w), _angle_lerp(a["yaw"], b["yaw"], w), _lerp(a["pitch"], b["pitch"], w)
            lens, roll = _lerp(a["lens"], b["lens"], w), _lerp(a["roll"], b["roll"], w)
            sx, sy, shake = _lerp(a["sx"], b["sx"], w), _lerp(a["sy"], b["sy"], w), _lerp(a["shake"], b["shake"], w)
            yr, pr = math.radians(yaw), math.radians(pitch)
            cp = tgt + d * np.array([math.sin(yr) * math.cos(pr), math.cos(yr) * math.cos(pr), math.sin(pr)])
            if cp[2] < 0.3:
                cp[2] = 0.3
            M = look_rot(cp, tgt, roll)
            hf = hfov(lens)
            vf = 2 * math.atan(math.tan(hf / 2) * 9 / 16)
            # put the target at screen (sx, sy): rotate the view the other way
            M = M @ FR.ry(math.atan(2 * sx * math.tan(hf / 2))) @ FR.rx(-math.atan(2 * sy * math.tan(vf / 2)))
            if pan is not None:
                M = M @ FR.ry(-yaw_off) @ FR.rx(pitch_off)
                yaw_off += -pan[0] / 192.0 * hf * (60.0 / fps) * s.get("pan_gain", 1.0)
                pitch_off += pan[1] / 108.0 * vf * (60.0 / fps) * s.get("pan_gain", 1.0)
                # measured flow includes the fighters' own motion: cap the drift so the subject stays in frame
                lim_y, lim_p = 0.3 * hf, 0.2 * vf
                yaw_off, pitch_off = max(-lim_y, min(lim_y, yaw_off)), max(-lim_p, min(lim_p, pitch_off))
            if shake:
                M = M @ FR.rx(math.radians(shake * math.sin(f * 2.3))) @ FR.ry(math.radians(shake * math.cos(f * 3.1)))
            hh = perf.get("handheld", 0.0)   # degrees: a held camera breathes; two slow sines, zero mean, own phase per shot
            if hh and s.get("handheld", True):
                tt, ph = f / fps, s["n"] * 1.37
                M = M @ FR.ry(math.radians(hh * (0.65 * math.sin(2 * math.pi * 0.55 * tt + ph) + 0.35 * math.sin(2 * math.pi * 1.7 * tt + 2 * ph))))                       @ FR.rx(math.radians(0.7 * hh * (0.6 * math.sin(2 * math.pi * 0.8 * tt + 3 * ph) + 0.4 * math.sin(2 * math.pi * 2.1 * tt + ph))))
            if hits:
                amp = min(1.5, sum(math.exp(-(f - h) / (0.2 * fps)) for h in hits if f >= h)) * ish
                if amp > 1e-3:
                    M = M @ FR.rx(math.radians(amp * math.sin(f * 2.9 + 0.7))) @ FR.ry(math.radians(amp * math.cos(f * 3.7)))
            cam_pos[f], cam_quat[f], cam_lens[f] = cp, FR.mat_to_quat(M), lens

    def cam_at(f):
        return cam_pos[min(max(f, 0), N - 1)]

    # pass 3: fx and screen
    seed = 1
    for s in shots:
        f0, f1 = int(round(s["t0"] * fps)), min(int(round(s["t1"] * fps)), N)
        frames = list(range(f0, f1)) or [f0]
        for fx in s.get("fx", []):
            fx = dict(fx, _n=N)
            seed += 1
            for p in fx_prims(fx, frames, fps, s["t0"], s["t1"], worlds_at, seed, cam_at):
                fx_all.append(p)
        for sc in s.get("screen", []):
            scr_all.append({"kind": sc["kind"], "color": sc.get("color", [1, 1, 1]), "params": {k: v for k, v in sc.items()
                            if k not in ("kind", "color", "u0", "u1", "alpha", "shape")},
                            "alpha": screen_track(sc, N, fps, s["t0"], s["t1"])})
    meta = {"schema": BAKE_SCHEMA, "fps": fps, "frames": N, "duration": dur, "actors": {a: perf["actors"][a] for a in actors},
            "shots": [{"n": s["n"], "t0": s["t0"], "t1": s["t1"], "f0": int(round(s["t0"] * fps)), "f1": int(round(s["t1"] * fps)),
                       "light": s.get("light", "warm"), "grade": s.get("grade")} for s in shots],
            "lights": LIGHTS, "fx": [p.meta() for p in fx_all],
            "screen": [{"kind": s["kind"], "color": s["color"], "params": s["params"]} for s in scr_all],
            "rig_parts": {r: FR.RIGS[r][1] for r in rigs}, "props": perf.get("props", []), "set": perf.get("set", "warehouse")}
    arrays = {"cam_pos": cam_pos, "cam_quat": cam_quat, "cam_lens": cam_lens, "shot_of": shot_of, "light": light}
    for a in actors:
        arrays[f"vis__{a}"] = vis[a]
        for r in rigs:
            arrays[f"pos__{a}__{r}"] = A[a][r]["pos"]
            arrays[f"quat__{a}__{r}"] = A[a][r]["quat"]
            for p in FR.RIGS[r][1]:
                arrays[f"loc__{a}__{r}__{p}"] = A[a][r]["local"][p]
    for i, p in enumerate(fx_all):
        arrays[f"fx{i}__pos"], arrays[f"fx{i}__quat"], arrays[f"fx{i}__scale"], arrays[f"fx{i}__alpha"] = p.pos, p.quat, p.scale, p.alpha
    for i, s in enumerate(scr_all):
        arrays[f"scr{i}__alpha"] = s["alpha"]
    if out_dir:
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "bake.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        np.savez_compressed(out / "bake.npz", **{k: np.asarray(v, np.float32 if np.asarray(v).dtype.kind == "f" else np.asarray(v).dtype) for k, v in arrays.items()})
        print(f"[fightperf] {N} frames, {len(shots)} shots, {len(fx_all)} fx prims, {len(scr_all)} screen tracks -> {out}")
    return meta, arrays


def check(perf):
    errs = []
    shots = sorted(perf["shots"], key=lambda s: s["t0"])
    if abs(shots[0]["t0"]) > 1e-6:
        errs.append("first shot does not start at 0")
    for a, b in zip(shots, shots[1:]):
        if abs(a["t1"] - b["t0"]) > 1e-4:
            errs.append(f"gap/overlap between shot {a['n']} and {b['n']}: {a['t1']} vs {b['t0']}")
    if abs(shots[-1]["t1"] - perf["duration"]) > 1e-3:
        errs.append("last shot does not end at duration")
    for s in shots:
        if not s.get("cam"):
            errs.append(f"shot {s['n']} has no camera")
        for a, keys in s.get("actors", {}).items():
            if a not in perf["actors"]:
                errs.append(f"shot {s['n']}: unknown actor {a}")
            for k in keys:
                try:
                    FR.resolve(k.get("pose", "stand"))
                except KeyError as e:
                    errs.append(f"shot {s['n']}: unknown pose {e}")
        for fx in s.get("fx", []):
            if fx.get("type") not in ("burst", "impact", "aura", "beam", "ribbon", "debris", "shards", "dust", "bottle", "ring", "orbs", "smear"):
                errs.append(f"shot {s['n']}: unknown fx {fx.get('type')}")
        for _, ln in s.get("light_at", []):
            if ln not in LIGHTS:
                errs.append(f"shot {s['n']}: unknown light_at preset {ln}")
        if s.get("light", "warm") not in LIGHTS:
            errs.append(f"shot {s['n']}: unknown light {s.get('light')}")
    return errs


def main(argv=None):
    ap = argparse.ArgumentParser(prog="bfs.fightperf")
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bake")
    b.add_argument("perf")
    b.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("perf")
    ns = ap.parse_args(argv)
    perf = json.loads(Path(ns.perf).read_text(encoding="utf-8"))
    errs = check(perf)
    for e in errs:
        print("ERROR", e)
    if ns.cmd == "check":
        print("ok" if not errs else f"{len(errs)} errors")
        return 1 if errs else 0
    if errs:
        return 1
    bake(perf, ns.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
