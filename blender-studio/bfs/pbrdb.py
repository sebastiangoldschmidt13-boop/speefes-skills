"""Physically plausible materials: a database of typical reflectances, a checker for any scene, wetness and Fresnel helpers.

    python -m bfs.pbrdb list
    python -m bfs.pbrdb show bark_beech
    python -m bfs.pbrdb scan --blend <scene.blend> [--out projects\\<CODE>\\check\\pbr_vNNN.json]     every material against the limits

The data is data\\materials\\pbr\\photoreal_v1.json (schema bs.pbr.v1). Its ranges are typical published values from general
optics knowledge, not measurements made here: they catch a surface that is too dark, too white, too shiny or not
physical, they do not say a material is right. Colours are handled in linear light (what Blender's Base Color holds).
The Blender side of `scan` is bfs\\blender\\pbr_scan.py (it only reads). Pure Python here, tests in bfs\\tests\\test_pbrdb.py.
"""

import argparse
import json
import math
import sys
from functools import lru_cache
from pathlib import Path

from . import blender_run, paths, saveguard

SCHEMA = "bs.pbr.v1"
DATA = Path(__file__).resolve().parents[1] / "data" / "materials" / "pbr" / "photoreal_v1.json"
SCRIPT = Path(__file__).resolve().parent / "blender" / "pbr_scan.py"


class PbrError(ValueError):
    pass


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear(h):
    h = h.lstrip("#")
    return tuple(srgb_to_linear(int(h[i:i + 2], 16) / 255.0) for i in (0, 2, 4))


def luminance(rgb):
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


@lru_cache(maxsize=1)
def load():
    data = json.loads(DATA.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise PbrError(f"{DATA}: schema must be {SCHEMA}")
    return data


def ids():
    return [m["id"] for m in load()["materials"]]


def get(material_id) -> dict:
    for m in load()["materials"]:
        if m["id"] == material_id:
            return m
    raise PbrError(f"no material {material_id!r}; known: {', '.join(ids())}")


def linear_albedo(material_id):
    return hex_to_linear(get(material_id)["albedo_hex"])


def principled_inputs(material_id, wet=0.0) -> dict:
    """Starting Principled BSDF inputs for a material (Base Color in linear light), optionally wetted (0 to 1)."""
    m = get(material_id)
    rgb = wetness(linear_albedo(material_id), wet) if m["kind"] == "dielectric" else linear_albedo(material_id)
    rough = m["roughness"][0] if m.get("transmission") else sum(m["roughness"]) / 2.0          # glass and water are smooth
    rough = rough * (1.0 - 0.6 * wet) if m["kind"] == "dielectric" and not m.get("transmission") else rough
    out = {"Base Color": tuple(round(v, 5) for v in rgb), "Roughness": round(rough, 3),
           "Metallic": 1.0 if m["kind"] == "metal" else 0.0, "IOR": m["ior"] if m["kind"] == "dielectric" else 1.45}
    if m.get("transmission"):
        out["Transmission Weight"] = m["transmission"]
    if m.get("coat"):
        out["Coat Weight"] = m["coat"]
    return out


def wetness(rgb, amount=1.0):
    """A wet dielectric is darker: its albedo falls to about 0.55 of the dry value at full wetness (a water film traps light)."""
    k = 1.0 - 0.45 * max(0.0, min(1.0, amount))
    return tuple(v * k for v in rgb)


def f0_from_ior(ior) -> float:
    """Reflectance at normal incidence: ((n - 1) / (n + 1))^2; 0.02 for water, 0.04 for common dielectrics, 0.09 for diamond-like."""
    return ((ior - 1.0) / (ior + 1.0)) ** 2


def nearest(rgb, among=None) -> str:
    """The material whose mid albedo is closest to a linear colour (a way to name what a texture is meant to be)."""
    best, best_d = None, 1e9
    for m in load()["materials"]:
        if among and m["id"] not in among:
            continue
        c = hex_to_linear(m["albedo_hex"])
        d = sum((a - b) ** 2 for a, b in zip(rgb, c))
        if d < best_d:
            best, best_d = m["id"], d
    return best


# ---------------------------------------------------------------- the checker

def check_row(row) -> list:
    """Problems with one material. row: name, base_color (linear rgb) or None when textured, roughness, metallic, ior,
    transmission, emission (strength), textured (bool)."""
    lim = load()["limits"]
    out = []
    name = row.get("name", "?")
    rgb, metallic = row.get("base_color"), row.get("metallic", 0.0) or 0.0
    rough, trans = row.get("roughness"), row.get("transmission", 0.0) or 0.0
    if rgb is not None and not row.get("textured"):
        y = luminance(rgb)
        if metallic < 0.5 and not trans:
            if y < lim["dielectric_albedo_min"]:
                out.append(f"{name}: albedo {y:.3f} is darker than any natural surface (limit {lim['dielectric_albedo_min']}); black paint is about 0.03")
            if y > lim["dielectric_albedo_max"]:
                out.append(f"{name}: albedo {y:.2f} is brighter than fresh snow (limit {lim['dielectric_albedo_max']})")
            if max(rgb) > lim["blown_channel"]:
                out.append(f"{name}: a base colour channel is {max(rgb):.2f}: pure white does not exist, even snow is about 0.9")
        elif metallic >= 0.5 and min(rgb) < 0.3:
            out.append(f"{name}: a metal's base colour is its reflectance and is above 0.3 in every channel (steel is about 0.56)")
    if 0.05 < metallic < 0.95 and not row.get("textured_metallic"):
        out.append(f"{name}: metallic {metallic:.2f} is neither a metal nor a dielectric (use 0 or 1; blend only at a worn edge by a mask)")
    if rough is not None and not trans and rough < lim["min_roughness_opaque"] and metallic < 0.5:
        out.append(f"{name}: roughness {rough:.2f} on an opaque dielectric is a mirror; real surfaces are 0.05 or more (a wet film is about 0.1)")
    ior = row.get("ior")
    if ior is not None and metallic < 0.5 and not (lim["ior_min"] <= ior <= lim["ior_max"]):
        out.append(f"{name}: IOR {ior} is outside {lim['ior_min']} to {lim['ior_max']}")
    if (row.get("emission") or 0.0) > 0:
        out.append(f"{name}: emission {row['emission']} on a surface (only lamps and screens emit; check it is meant)")
    return out


def check_scene(rows) -> dict:
    problems = []
    for r in rows:
        problems.extend(check_row(r))
    return {"materials": len(rows), "problems": problems, "clean": not problems}


def run_scan(blend, out) -> dict:
    blend = Path(blend).resolve()
    if not blend.is_file():
        raise PbrError(f"no file {blend}")
    out = Path(out) if out else paths.repo_root() / "projects" / "_logs" / f"pbr_{blend.stem}.json"
    out = out if out.is_absolute() else paths.repo_root() / out
    saveguard.check_write_path(out)
    result = blender_run.run(SCRIPT, ["--blend", blend, "--out", out], timeout=900)
    if not result.ok or not out.is_file():
        raise PbrError(f"Blender failed; log {result.log_path}")
    data = json.loads(out.read_text(encoding="utf-8"))
    report = check_scene(data["materials"])
    report["file"] = str(out)
    report["rows"] = data["materials"]
    return report


def main(argv=None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="python -m bfs.pbrdb")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    s = sub.add_parser("show")
    s.add_argument("id")
    sc = sub.add_parser("scan")
    sc.add_argument("--blend", required=True)
    sc.add_argument("--out")
    args = ap.parse_args(argv)
    try:
        if args.command == "list":
            for m in load()["materials"]:
                print(f"{m['id']:<22} {m['kind']:<10} albedo {m['albedo_range'][0]:.2f}-{m['albedo_range'][1]:.2f}  rough {m['roughness'][0]:.2f}-{m['roughness'][1]:.2f}  ior {m['ior']}")
            return 0
        if args.command == "show":
            print(json.dumps({**get(args.id), "principled_dry": principled_inputs(args.id), "principled_wet": principled_inputs(args.id, 1.0)}, indent=1))
            return 0
        report = run_scan(args.blend, args.out)
        print(f"{report['materials']} materials, {len(report['problems'])} problems")
        for p in report["problems"]:
            print("  -", p)
        print(f"written: {report['file']}")
        return 0 if report["clean"] else 1
    except (PbrError, OSError, ValueError, blender_run.BlenderNotFound, saveguard.SaveGuardError) as error:
        print(f"pbrdb: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
