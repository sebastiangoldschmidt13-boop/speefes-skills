"""Real-life material rules: how heavy, hard, stiff and runny things are, and the guardrail that scenes and tools obey.

    python -m bfs.matter list | show <name>
    python -m bfs.matter float <solid> <liquid>          floats or sinks, and how deep
    python -m bfs.matter layers water:1 olive_oil:0.5    which liquids stack or mix in one glass (litres)
    python -m bfs.matter scratch <a> <b>                 which one marks the other
    python -m bfs.matter mass <solid> --box x y z        weight of a block (metres)
    python -m bfs.matter spread <liquid> --radius 0.35 --litres 0.5      how long a pool really takes
    python -m bfs.matter check [--blend <b>] [--out projects\\<...>.json]

The table is data\\matter\\matter.json; every value says whether a page stated it or it is from memory. "check" is the
guardrail: it holds the studio's own tools (bending, liquids) against the table, and with --blend also the objects of
a scene that carry a material tag (set them in a set script: ob["bfs_matter"] = "wood", and when they apply
ob["bfs_in_liquid"] = "water:0.80" (surface height), ob["bfs_held"] = 1 or 2 (hands), a bent object's own record).
Objects without a tag are not checked, and a scene without any tag is "not run", never a pass.
Rough by nature: single typical values, no temperature, no alloys or wood grain, bounce and carry limits are house
values.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import paths, saveguard

TABLE = Path(__file__).resolve().parents[1] / "data" / "matter" / "matter.json"
GRAVITY = 9.81
CARRY = {1: 25.0, 2: 60.0}          # kg a grown person plausibly holds in one or two hands (house judgement)
# the names the studio's tools use
ALIAS = {"granite": "stone", "oak": "wood", "abs": "plastic", "oil": "olive_oil"}


class MatterError(ValueError):
    pass


def table(path=TABLE) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "bs.matter.v1":
        raise MatterError("matter table: schema must be bs.matter.v1")
    return data


def row(name, kind=None) -> tuple:
    """(kind, row) of a material; kind "solids" or "liquids"."""
    name = ALIAS.get(name, name)
    data = table()
    for k in ((kind,) if kind else ("solids", "liquids")):
        if name in data[k]:
            return k, data[k][name]
    raise MatterError(f"no material {name!r}; see python -m bfs.matter list")


def value(name, field, kind=None) -> float:
    got = row(name, kind)[1].get(field)
    if got is None:
        raise MatterError(f"{name} has no {field}")
    return got["value"] if isinstance(got, dict) else got


def floats(solid, liquid) -> dict:
    ratio = value(solid, "density", "solids") / value(liquid, "density", "liquids")
    return {"floats": ratio < 1.0, "under": round(min(1.0, ratio), 3), "ratio": round(ratio, 3)}


def mass(solid, volume_m3) -> float:
    if volume_m3 < 0:
        raise MatterError("a volume is not negative")
    return value(solid, "density", "solids") * volume_m3


def scratches(a, b) -> str:
    """Which of two solids marks the other (Mohs), or "neither" when they are alike."""
    ha, hb = value(a, "mohs", "solids"), value(b, "mohs", "solids")
    return "neither" if abs(ha - hb) < 0.25 else (a if ha > hb else b)


def fall(height) -> dict:
    """Free fall without air: seconds and speed at the bottom."""
    if height < 0:
        raise MatterError("a height is not negative")
    t = math.sqrt(2 * height / GRAVITY)
    return {"seconds": round(t, 3), "speed": round(GRAVITY * t, 3)}


def layers(parts) -> list:
    """What stands in one glass: [(name, litres)] poured together. Liquids that mix become one layer; layers are
    returned bottom first by density. A mixed layer's thickness of flow is a rough logarithmic average."""
    watery, apart = [], []
    for name, litres in parts:
        if litres <= 0:
            raise MatterError("litres are above 0")
        (watery if value(name, "mixes_with_water", "liquids") >= 0.5 else apart).append((name, litres))
    groups = ([watery] if watery else [])
    oils = [p for p in apart if p[0] in ("olive_oil", "vegetable_oil", "petrol", "engine_oil")]
    if oils:
        groups.append(oils)                                  # oils mix with each other
    groups += [[p] for p in apart if p not in oils]
    out = []
    for group in groups:
        total = sum(v for _, v in group)
        dense = sum(value(n, "density", "liquids") * v for n, v in group) / total
        runny = math.exp(sum(math.log(value(n, "viscosity_mpas", "liquids")) * v for n, v in group) / total)
        out.append({"liquids": [n for n, _ in group], "litres": round(total, 3), "density": round(dense, 1),
                    "viscosity_mpas": round(runny, 2)})
    return sorted(out, key=lambda g: -g["density"])


def spread_seconds(liquid, radius, litres) -> float:
    """How long a poured puddle takes to reach `radius` (Huppert's slow viscous spreading; very runny liquids are
    faster than this says is slow, so it never goes under the time a splash needs to cross the radius)."""
    if radius <= 0 or litres <= 0:
        raise MatterError("radius and litres are above 0")
    volume = litres / 1000.0
    rho, mu = value(liquid, "density", "liquids"), value(liquid, "viscosity_mpas", "liquids") / 1000.0
    slow = (radius / 0.894) ** 8 * 3 * mu / (rho * GRAVITY * volume ** 3)
    quick = radius / math.sqrt(2 * GRAVITY * 0.05)           # a splash from 5 cm
    return round(max(slow, quick), 2)


def how_breaks(solid) -> str:
    return row(solid, "solids")[1]["breaks"]


# ------------------------------------------------------------------ the guardrail

def check_tools() -> list:
    """Faults where the studio's own bending and liquid values break the table's order of things."""
    from . import bend, liquid
    faults = []
    if abs(liquid.GRAVITY - GRAVITY) > 0.01:
        faults.append(f"liquids fall at {liquid.GRAVITY} m/s2, not {GRAVITY}")
    for name, spec in bend.MATERIALS.items():
        try:
            kind = how_breaks(name)
        except MatterError as exc:
            faults.append(f"bending knows {name}, the matter table does not: {exc}")
            continue
        if kind == "brittle" and (spec["breaks"] != "shatters" or spec["limit"] > 8):
            faults.append(f"{name} is brittle: it shatters with hardly any bend, not {spec['breaks']} at {spec['limit']} deg")
        if kind == "fibrous" and (spec["breaks"] != "splinters" or spec["limit"] > 35):
            faults.append(f"{name} is fibrous: it splinters after little bending, not {spec['breaks']} at {spec['limit']} deg")
        if kind == "ductile" and (spec["breaks"] not in ("tears", "snaps") or spec["limit"] < 35):
            faults.append(f"{name} is ductile: it bends far before it tears, not {spec['breaks']} at {spec['limit']} deg")
    order = sorted(liquid.LIQUIDS, key=lambda n: value(n, "viscosity_mpas", "liquids"))
    for key, rising, what in (("speed", False, "fly off slower"), ("drag", False, "slow down more")):
        for thin, thick in zip(order, order[1:]):
            a, b = liquid.LIQUIDS[thin][key], liquid.LIQUIDS[thick][key]
            if (b > a) if not rising else (b < a):
                faults.append(f"{thick} is thicker than {thin}, so its drops must {what}: {key} {b} against {a}")
    for name, spec in liquid.LIQUIDS.items():
        if "density" in spec and abs(spec["density"] - value(name, "density", "liquids")) > 1:
            faults.append(f"{name}'s density in the liquid tool differs from the table")
    return faults


def judge_scene(objects) -> dict:
    """Faults of tagged objects: [{"name", "matter", "volume", "open_edges", "z": [low, high], "in_liquid", "held",
    "bent"}] as bfs\\blender\\matter_facts.py reports them."""
    faults, checked, notes = [], 0, []
    for o in objects:
        name, solid = o["name"], o.get("matter")
        if not solid:
            continue
        try:
            kind, material = row(solid)
        except MatterError as exc:
            faults.append(f"{name}: {exc}")
            continue
        if kind == "liquids":
            continue
        checked += 1
        if o.get("open_edges"):
            notes.append(f"{name}: its mesh is open ({o['open_edges']} edges), so its weight is only a guess")
        weight = mass(solid, o.get("volume", 0.0))
        if o.get("held"):
            limit = CARRY.get(int(o["held"]))
            if limit is None:
                faults.append(f"{name}: held by {o['held']} hands")
            elif weight > limit:
                faults.append(f"{name}: {solid} of this size weighs {weight:.0f} kg, too much for "
                              f"{o['held']} hand(s) (about {limit:.0f} kg)")
        if o.get("in_liquid"):
            wet, _, surface = str(o["in_liquid"]).partition(":")
            low, high = o["z"]
            if not surface or high - low < 1e-5:
                faults.append(f"{name}: bfs_in_liquid is \"liquid:surface height\", and the object needs a height")
                continue
            want = floats(solid, wet)
            under = max(0.0, min(1.0, (float(surface) - low) / (high - low)))
            if want["floats"] and abs(under - want["under"]) > 0.25:
                faults.append(f"{name}: {solid} floats in {wet} with {want['under']:.0%} under, it sits {under:.0%} under")
            if not want["floats"] and under < 0.9:
                faults.append(f"{name}: {solid} sinks in {wet}, it sits only {under:.0%} under")
        bent = o.get("bent")
        if bent and material["breaks"] == "brittle" and bent.get("result") == "stays bent":
            faults.append(f"{name}: {solid} is brittle and cannot stay bent")
    return {"faults": faults, "checked": checked, "untagged": sum(1 for o in objects if not o.get("matter")),
            "notes": notes}


def scene(blend) -> dict:
    from . import blender_run
    folder = paths.logs_dir()
    answer, n = folder / "matter_facts.json", 1
    while answer.exists():
        n += 1
        answer = folder / f"matter_facts_{n}.json"
    script = Path(__file__).resolve().parent / "blender" / "matter_facts.py"
    result = blender_run.run(script, ["--blend", Path(blend).resolve(), "--report", answer], timeout=900)
    if not result.ok or not answer.is_file():
        raise MatterError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return judge_scene(json.loads(answer.read_text(encoding="utf-8"))["objects"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.matter")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    s = sub.add_parser("show")
    s.add_argument("name")
    f = sub.add_parser("float")
    f.add_argument("solid")
    f.add_argument("liquid")
    la = sub.add_parser("layers")
    la.add_argument("part", nargs="+")
    sc = sub.add_parser("scratch")
    sc.add_argument("a")
    sc.add_argument("b")
    m = sub.add_parser("mass")
    m.add_argument("solid")
    m.add_argument("--box", nargs=3, type=float, required=True)
    sp = sub.add_parser("spread")
    sp.add_argument("liquid")
    sp.add_argument("--radius", type=float, required=True)
    sp.add_argument("--litres", type=float, required=True)
    c = sub.add_parser("check")
    c.add_argument("--blend")
    c.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        if args.command == "list":
            data = table()
            for kind in ("solids", "liquids"):
                fields = (("density", "mohs", "young_gpa", "elongation_pct") if kind == "solids"
                          else ("density", "viscosity_mpas", "surface_mnm", "mixes_with_water"))
                print(f"{kind:<14}" + "".join(f"{x:>17}" for x in fields))
                for name, r in data[kind].items():
                    cell = lambda x: f"{r[x]['value']:g}{'' if r[x]['confidence'] == 'stated by source' else ' *'}" if x in r else "-"
                    print(f"{name:<14}" + "".join(f"{cell(x):>17}" for x in fields))
            print("* from memory, not looked up")
        elif args.command == "show":
            print(json.dumps(row(args.name)[1], indent=1))
        elif args.command == "float":
            print(json.dumps(floats(args.solid, args.liquid)))
        elif args.command == "layers":
            parts = [(p.split(":")[0], float(p.split(":")[1]) if ":" in p else 1.0) for p in args.part]
            for n, layer in enumerate(layers(parts)):
                print(f"layer {n + 1} (from the bottom): {' + '.join(layer['liquids'])}  {layer['litres']} L  "
                      f"{layer['density']} kg/m3  {layer['viscosity_mpas']} mPa s")
        elif args.command == "scratch":
            print(scratches(args.a, args.b))
        elif args.command == "mass":
            print(f"{mass(args.solid, args.box[0] * args.box[1] * args.box[2]):.3f} kg")
        elif args.command == "spread":
            print(f"{spread_seconds(args.liquid, args.radius, args.litres)} s")
        else:
            report = {"faults": check_tools()}
            if args.blend:
                found = scene(args.blend)
                report.update(faults=report["faults"] + found["faults"], scene=found)
            if args.out:
                saveguard.prepare_write(args.out).write_text(json.dumps(report, indent=1), encoding="utf-8")
            print(json.dumps(report, indent=1))
            if report["faults"]:
                return 1
            return 3 if args.blend and not report["scene"]["checked"] else 0
        return 0
    except (MatterError, saveguard.SaveGuardError, OSError, ValueError, KeyError, IndexError) as exc:
        print(f"matter: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
