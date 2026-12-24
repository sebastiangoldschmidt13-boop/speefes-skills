"""Fur for any model: real strands that follow its parts and take their colour from the surface under them.

    python -m bfs.fur list
    python -m bfs.fur add --blend <any.blend> --preset short-plush --out <projects\\...blend> [--objects a,b]
           [--scale 1.0] [--strands 60000] [--seed 1] [--comb 0,0,-1] [--picture <renders\\...png>] [--report <json>]
    python -m bfs.fur textures --blend <any.blend> [--report <json>]      sharpness and stretch of every textured surface

Presets: data\\fur\\presets.json (bs.fur.v1). The strand maths lives here (pure Python, tested); bfs\\blender\\add_fur.py
reads the surface and builds the curves. The source file is only read; a new file is saved. Textures to put on a
surface come from bfs.texgen and bfs\\blender\\apply_texture.py.
"""

import argparse
import json
import math
import random
import re
import sys
from pathlib import Path

from . import blender_run, saveguard

SCHEMA = "bs.fur.v1"
KEYS = {"length_m": (0.001, 0.6), "length_jitter": (0.0, 0.8), "per_m2": (500, 200000), "root_m": (0.0001, 0.01),
        "tip_m": (0.0, 0.01), "lift": (0.0, 1.0), "scatter": (0.0, 1.0), "curl_m": (0.0, 0.03), "curl_turns": (0.0, 8.0),
        "clump": (0.0, 1.0), "clump_m": (0.0, 0.3), "tip_light": (0.0, 1.0), "roughness": (0.05, 1.0)}
POINTS = 5                      # points along one strand
MOST_STRANDS = 200000
DATA = Path(__file__).resolve().parents[1] / "data" / "fur" / "presets.json"
SCRIPT = Path(__file__).resolve().parent / "blender" / "add_fur.py"
# texture limits: texels per metre below this look soft in a close shot; a stretch above this reads as smeared
SOFT_TEXELS_PER_M = 250.0
STRETCH_LIMIT = 2.0
# materials left bare unless --bare says otherwise: fur never grows over eyes, mouths and hard tips
BARE_WORDS = ("eye", "pupil", "iris", "lid", "nose", "mouth", "lip", "tongue", "tooth", "teeth", "claw", "hoof", "horn")


class FurError(ValueError):
    pass


def load(path=None) -> dict:
    data = json.loads(Path(path or DATA).read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA or not data.get("presets"):
        raise FurError(f"fur presets: schema must be {SCHEMA}")
    for name, preset in data["presets"].items():
        for key, (low, high) in KEYS.items():
            if key not in preset or not low <= preset[key] <= high:
                raise FurError(f"fur preset {name}: {key} is {low} to {high}")
        extra = set(preset) - set(KEYS) - {"title"}
        if extra:
            raise FurError(f"fur preset {name}: unknown {', '.join(sorted(extra))}")
    return data["presets"]


def scaled(preset, scale) -> dict:
    """The preset for a model `scale` times the usual size: longer, wider, further apart, fewer per square metre."""
    if not 0.05 <= scale <= 20:
        raise FurError("--scale is 0.05 to 20")
    out = dict(preset)
    for key in ("length_m", "root_m", "tip_m", "curl_m", "clump_m"):
        out[key] = preset[key] * scale
    out["per_m2"] = preset["per_m2"] / (scale * scale)
    return out


def bare(material_name, words=BARE_WORDS) -> bool:
    """Is this a surface fur does not grow on? Matched on the words of the material's name."""
    parts = re.split(r"[^a-z]+", str(material_name).lower())
    return any(p == w or p == w + "s" for p in parts for w in words)


def share_out(areas, per_m2, most=MOST_STRANDS) -> tuple:
    """(strands per part, thinned share) by surface area; thinned evenly when there would be more than `most`."""
    wanted = [max(0.0, a) * per_m2 for a in areas]
    total = sum(wanted)
    keep = min(1.0, most / total) if total else 1.0
    counts, carry = [], 0.0
    for w in wanted:
        carry += w * keep
        whole = int(carry + 1e-9)
        counts.append(whole)
        carry -= whole
    return counts, round(keep, 4)


def add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def unit(a):
    n = math.sqrt(dot(a, a))
    return mul(a, 1.0 / n) if n > 1e-9 else (0.0, 0.0, 1.0)


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def strand(root, normal, preset, comb, rng, points=POINTS) -> list:
    """The points of one strand from `root`: it leaves along the surface normal as much as `lift` says, bends toward
    the comb direction along its length, curls, and never goes under the surface."""
    n = unit(normal)
    along = add(comb, mul(n, -dot(comb, n)))                       # the comb direction laid on the surface
    if dot(along, along) < 1e-8:                                   # combing straight into or out of the surface
        along = cross(n, (1.0, 0.0, 0.0) if abs(n[0]) < 0.9 else (0.0, 1.0, 0.0))
    along = unit(along)
    jitter = (rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1))
    lift = preset["lift"]
    start = unit(add(add(mul(n, lift), mul(along, 1.0 - lift)), mul(jitter, preset["scatter"])))
    end = unit(add(add(mul(n, lift * 0.35), mul(unit(comb), 1.0 - lift * 0.35)), mul(jitter, preset["scatter"])))
    if dot(start, n) < 0.05:
        start = unit(add(start, mul(n, 0.05 - dot(start, n))))
    length = preset["length_m"] * (1.0 + preset["length_jitter"] * rng.uniform(-1, 1))
    side = unit(cross(start, n if abs(dot(start, n)) < 0.95 else along))
    other = unit(cross(start, side))
    phase = rng.uniform(0, 2 * math.pi)
    out, here, step = [root], root, length / (points - 1)
    for i in range(1, points):
        share = i / (points - 1)
        direction = unit(add(mul(start, 1.0 - share), mul(end, share)))
        here = add(here, mul(direction, step))
        turn = phase + share * preset["curl_turns"] * 2 * math.pi
        wave = add(mul(side, math.cos(turn)), mul(other, math.sin(turn)))
        point = add(here, mul(wave, preset["curl_m"] * share))
        under = dot(add(point, mul(root, -1.0)), n)
        if under < 0.0005 * share:
            point = add(point, mul(n, 0.0005 * share - under))
        out.append(point)
    return out


def clump(strands, normals, preset, rng) -> list:
    """Pull the tips of neighbouring strands toward a shared leader, in cells of `clump_m`."""
    size, pull = preset["clump_m"], preset["clump"]
    if size <= 0 or pull <= 0:
        return strands
    leaders, out = {}, []
    for points, n in zip(strands, normals):
        cell = tuple(int(math.floor(c / size)) for c in points[0]) + tuple(int(round(c)) for c in n)
        lead = leaders.setdefault(cell, points)
        moved = [points[0]]
        for i in range(1, len(points)):
            share = (i / (len(points) - 1)) ** 2 * pull * rng.uniform(0.7, 1.0)
            moved.append(add(mul(points[i], 1.0 - share), mul(lead[i], share)))
        out.append(moved)
    return out


def radii(preset, points=POINTS) -> list:
    return [preset["root_m"] + (preset["tip_m"] - preset["root_m"]) * (i / (points - 1)) for i in range(points)]


def grow(roots, normals, preset, comb=(0.0, 0.0, -1.0), seed=1) -> list:
    """Every strand for a list of roots (repeatable)."""
    rng = random.Random(seed)
    made = [strand(r, n, preset, comb, rng) for r, n in zip(roots, normals)]
    return clump(made, normals, preset, rng)


def judge_textures(surfaces) -> list:
    """surfaces: [{object, material, texels_per_m, stretch, image}] -> words on what will look wrong."""
    faults = []
    for s in surfaces:
        where = f"{s['object']} / {s['material']}"
        if s.get("image") is None:
            continue
        if s.get("missing"):
            faults.append(f"{where}: the picture {s['image']} is missing (it will render pink)")
        elif s.get("texels_per_m") is not None and s["texels_per_m"] < SOFT_TEXELS_PER_M and not s.get("pixel_art"):
            faults.append(f"{where}: {s['texels_per_m']:.0f} texels a metre looks soft up close "
                          f"(want {SOFT_TEXELS_PER_M:.0f}); use a larger picture or more tiles")
        if s.get("stretch") is not None and s["stretch"] > STRETCH_LIMIT:
            faults.append(f"{where}: stretched {s['stretch']:.1f} times in one direction; unwrap again (box or smart UVs)")
    return faults


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.fur")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    a = sub.add_parser("add")
    for flag in ("--blend", "--preset", "--out"):
        a.add_argument(flag, required=True)
    a.add_argument("--objects")
    a.add_argument("--scale", type=float, default=1.0)
    a.add_argument("--strands", type=int, default=60000)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--comb", default="0,0,-1")
    a.add_argument("--picture")
    a.add_argument("--bare", help="words of material names to leave without fur (instead of the usual list)")
    a.add_argument("--report")
    t = sub.add_parser("textures")
    t.add_argument("--blend", required=True)
    t.add_argument("--report")
    args = ap.parse_args(argv)
    try:
        if args.command == "list":
            for name, preset in load().items():
                print(f"{name:<12} {preset['title']:<22} {preset['length_m'] * 1000:>4.0f} mm  {preset['per_m2']:>6} per m2")
            return 0
        blend = Path(args.blend).resolve()
        if not blend.is_file():
            raise FurError(f"no file {blend}")
        report = Path(args.report).resolve() if args.report else None
        if args.command == "add":
            presets = load()
            if args.preset not in presets:
                raise FurError(f"no fur preset {args.preset!r}; have {', '.join(presets)}")
            if not 100 <= args.strands <= MOST_STRANDS:
                raise FurError(f"--strands is 100 to {MOST_STRANDS}")
            saveguard.check_write_path(args.out)
            passed = ["--blend", blend, "--out", Path(args.out).resolve(), "--preset", args.preset, "--scale", args.scale,
                      "--strands", args.strands, "--seed", args.seed, "--comb", args.comb]
            for flag, value in (("--objects", args.objects), ("--picture", args.picture and Path(args.picture).resolve()),
                                ("--bare", args.bare), ("--report", report)):
                if value:
                    passed += [flag, value]
        else:
            passed = ["--blend", blend, "--textures", "yes"] + (["--report", report] if report else [])
        result = blender_run.run(SCRIPT, passed, timeout=900)
        lines = [line for line in blender_run.log_tail(result.log_path, 200).splitlines() if line.startswith("BFS_FUR")]
        if not result.ok or not lines:
            raise FurError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
        data = json.loads(lines[-1].split(" ", 1)[1])
        print(json.dumps(data, indent=1))
        return 1 if data.get("faults") else 0
    except (FurError, saveguard.SaveGuardError, OSError, ValueError, blender_run.BlenderNotFound) as exc:
        print(f"fur: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
