"""Finer surface detail on any model (character, prop or set file), keeping its colours.

    python -m bfs.detail list
    python -m bfs.detail apply --blend <in.blend> --out <new .blend> [--preset <id>] [--strength 1.0]
    python -m bfs.detail check --blend <blend>      (JSON on stdout; exit 1 when a check fails)

Each material is matched to a preset in data\\detail\\presets.json by its name (keywords; the longest keyword wins). A
preset makes two periodic height fields of its kind (weave, grain, brushed, scratch, wood, stone, dirt, skin): one
multiplies the base colour, its mean is exactly 1, so the average colour is kept (the check measures it); the other
drives a bump. Both are small images packed into the file, read through the Generated coordinates (so meshes without
UVs get them too). Materials with no matching preset are skipped and listed. Nothing is written to the input.

Pure Python + numpy: the field maths is tested without Blender (bfs\\tests\\test_detail.py).
"""

import argparse
import json
import sys
import zlib
from pathlib import Path

import numpy as np

from . import paths

SCHEMA = "bs.detail.v1"
PRESETS_SCHEMA = "bs.detail.presets.v1"
PRESET_FILE = Path(__file__).resolve().parents[1] / "data" / "detail" / "presets.json"
APPLY_SCRIPT = Path(__file__).resolve().parent / "blender" / "add_detail.py"
KINDS = ("weave", "grain", "brushed", "scratch", "wood", "stone", "dirt", "skin")
DEFAULT_SIZE = 256
COLOUR_TOLERANCE = 0.03          # the mean multiplier may move the average colour by this much (3 %)


class DetailError(ValueError):
    pass


# ------------------------------------------------------------------ presets

def load_presets(path=None) -> dict:
    p = Path(path or PRESET_FILE)
    if not p.is_file():
        raise DetailError(f"no presets file {p}")
    return validate_presets(json.loads(p.read_text(encoding="utf-8")))


def validate_presets(data) -> dict:
    if not isinstance(data, dict) or data.get("schema") != PRESETS_SCHEMA or not isinstance(data.get("presets"), dict):
        raise DetailError(f"presets must have schema {PRESETS_SCHEMA} and a presets object")
    for pid, spec in data["presets"].items():
        if spec.get("kind") not in KINDS:
            raise DetailError(f"{pid}: kind must be one of {KINDS}")
        if not isinstance(spec.get("keywords"), list) or not spec["keywords"]:
            raise DetailError(f"{pid}: keywords are needed")
        for key in ("cell", "colour_amp", "bump", "tolerance"):
            if not isinstance(spec.get(key), (int, float)) or spec[key] < 0:
                raise DetailError(f"{pid}: {key} must be a number of zero or more")
        if spec["colour_amp"] > 0.5:
            raise DetailError(f"{pid}: colour_amp above 0.5 changes the colour too much")
        if spec["tolerance"] > COLOUR_TOLERANCE:
            raise DetailError(f"{pid}: tolerance may not be above {COLOUR_TOLERANCE}")
    return data


def choose(material_name, presets) -> str | None:
    """The preset whose keyword is in the material's name (the longest keyword wins); None when nothing matches."""
    name = str(material_name).lower()
    best, best_len = None, 0
    for pid, spec in presets["presets"].items():
        for word in spec["keywords"]:
            if word.lower() in name and len(word) > best_len:
                best, best_len = pid, len(word)
    return best


# ------------------------------------------------------------------ fields (periodic, so they tile)

def _periodic_blur(a, radius):
    """Box blur that wraps at the edges (periodic), so the field tiles without a seam."""
    if radius <= 0:
        return a
    out = np.zeros_like(a)
    count = 0
    for dy in range(-radius, radius + 1):
        for dx in range(-radius, radius + 1):
            out += np.roll(np.roll(a, dy, axis=0), dx, axis=1)
            count += 1
    return out / count


def field(kind, size=DEFAULT_SIZE, seed=1, cell=6.0) -> np.ndarray:
    """A periodic height field in 0..1 of the given kind. cell is a feature size in texels."""
    if kind not in KINDS:
        raise DetailError(f"no field kind {kind}")
    rng = np.random.default_rng(seed)
    n = size
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float64)
    if kind == "weave":
        period = max(2.0, float(cell))
        f = 0.5 + 0.25 * np.cos(2 * np.pi * xx / period) + 0.25 * np.cos(2 * np.pi * yy / period)
        f = f + 0.1 * (_periodic_blur(rng.random((n, n)), 1) - 0.5)
    elif kind == "grain":
        f = _periodic_blur(rng.random((n, n)), max(1, int(cell / 2)))
        f = f + 0.5 * _periodic_blur(rng.random((n, n)), max(1, int(cell)))
    elif kind == "brushed":
        streaks = rng.random((n, 1))
        f = np.broadcast_to(streaks, (n, n)).astype(np.float64)
        f = _periodic_blur(f, max(1, int(cell)))
    elif kind == "scratch":
        f = np.zeros((n, n))
        for _ in range(max(4, n // 12)):
            x0, y0 = rng.integers(0, n, 2)
            length = int(rng.integers(n // 8, n // 2))
            slope = rng.uniform(-0.3, 0.3)
            for t in range(length):
                x = int((x0 + t) % n)
                y = int((y0 + slope * t) % n)
                f[y, x] = 1.0
        f = _periodic_blur(f, 1) + 0.05 * rng.random((n, n))
    elif kind == "wood":
        base = _periodic_blur(rng.random((n, n)), max(2, int(cell)))
        f = 0.5 + 0.5 * np.sin(2 * np.pi * (yy / n * 6.0 + 2.0 * base))
    elif kind == "stone":
        f = _periodic_blur(rng.random((n, n)), max(2, int(cell)))
        f = f + 0.5 * _periodic_blur(rng.random((n, n)), max(1, int(cell / 3)))
    elif kind == "dirt":
        f = _periodic_blur(rng.random((n, n)), max(2, int(cell)))
        f = np.where(f > np.percentile(f, 70), f, 0.0)
    else:  # skin: fine and soft
        f = _periodic_blur(rng.random((n, n)), max(1, int(cell)))
    lo, hi = float(f.min()), float(f.max())
    return (f - lo) / (hi - lo) if hi > lo else np.zeros_like(f)


def multiplier(f, amp) -> np.ndarray:
    """1 + amp * (f - mean)/range: mean exactly 1 and no value below 1 - amp."""
    f = np.asarray(f, dtype=np.float64)
    centred = f - f.mean()
    span = float(np.abs(centred).max())
    if span < 1e-9:                # a flat field has no detail to add (rounding noise must not be amplified)
        return np.ones_like(f)
    return 1.0 + float(amp) * centred / span


def seed_of(name) -> int:
    return int(zlib.crc32(str(name).encode("utf-8")) & 0x7FFFFFFF)


# ------------------------------------------------------------------ judging (pure)

def judge(report) -> dict:
    """report: {"materials": [{"name", "preset" (or null), "mean_multiplier", "min_multiplier", "max_multiplier",
    "tolerance", "detail": bool, "flat": bool}]}. Checks: the colour is kept within the preset's tolerance; no material
    is left flat (one colour, no texture) unless it was skipped on purpose, and the skipped ones are listed."""
    checks, skipped = [], []
    for m in report.get("materials", []):
        name = m["name"]
        if m.get("preset") is None:
            skipped.append(name)
            continue
        mean = float(m["mean_multiplier"])
        tol = float(m.get("tolerance", COLOUR_TOLERANCE))
        kept = abs(mean - 1.0) <= tol
        checks.append({"material": name, "check": "colour", "ok": kept,
                       "text": f"{name} ({m['preset']}): average colour moves {abs(mean - 1) * 100:.2f} % "
                               f"(limit {tol * 100:.0f} %)"})
        ok_detail = bool(m.get("detail"))
        checks.append({"material": name, "check": "detail", "ok": ok_detail,
                       "text": f"{name}: {'has' if ok_detail else 'has no'} detail texture"})
        flat = bool(m.get("flat"))
        checks.append({"material": name, "check": "flat", "ok": not flat,
                       "text": f"{name} is {'one flat colour' if flat else 'not flat'}"})
    not_checked = [f"{n}: no preset matches its name, skipped on purpose" for n in skipped]
    ok = bool(checks) and all(c["ok"] for c in checks)
    return {"schema": SCHEMA, "ok": ok, "checks": checks, "skipped": skipped, "not_checked": not_checked}


# ------------------------------------------------------------------ CLI

def run_apply(blend, out, preset=None, strength=1.0, timeout=600) -> dict:
    from . import blender_run, saveguard
    src = Path(blend)
    if not src.is_file():
        raise DetailError(f"no file {blend}")
    out = Path(out)
    saveguard.check_write_path(out)
    log_dir = paths.logs_dir() / "detail"
    log_dir.mkdir(parents=True, exist_ok=True)
    report = log_dir / f"{out.stem}.apply.json"
    args = ["--mode", "apply", "--blend", src.resolve(), "--out", out.resolve(), "--report", report,
            "--strength", str(strength)]
    if preset:
        args += ["--preset", preset]
    result = blender_run.run(APPLY_SCRIPT, args, timeout=timeout)
    if not result.ok or not report.is_file():
        raise DetailError(f"Blender could not apply the detail; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return json.loads(report.read_text(encoding="utf-8"))


def run_check(blend, timeout=600) -> dict:
    from . import blender_run
    src = Path(blend)
    if not src.is_file():
        raise DetailError(f"no file {blend}")
    log_dir = paths.logs_dir() / "detail"
    log_dir.mkdir(parents=True, exist_ok=True)
    report = log_dir / f"{src.stem}.check.json"
    result = blender_run.run(APPLY_SCRIPT, ["--mode", "check", "--blend", src.resolve(), "--report", report],
                             timeout=timeout)
    if not result.ok or not report.is_file():
        raise DetailError(f"Blender could not check it; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    measure = json.loads(report.read_text(encoding="utf-8"))
    verdict = judge(measure)
    verdict["measure_report"] = str(report)
    return verdict


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.detail", description="finer surface detail, colours kept")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="the presets and their keywords")
    a = sub.add_parser("apply", help="write a new .blend with detail on the matching materials")
    a.add_argument("--blend", required=True)
    a.add_argument("--out", required=True)
    a.add_argument("--preset")
    a.add_argument("--strength", type=float, default=1.0)
    c = sub.add_parser("check", help="measure the detail in a file; exit 1 when a check fails")
    c.add_argument("--blend", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "list":
            for pid, spec in load_presets()["presets"].items():
                print(f"{pid:<16} {spec['kind']:<8} {', '.join(spec['keywords'])}")
            return 0
        if args.command == "apply":
            if args.preset and args.preset not in load_presets()["presets"]:
                raise DetailError(f"no preset {args.preset}")
            print(json.dumps(run_apply(args.blend, args.out, args.preset, args.strength), indent=2))
            return 0
        verdict = run_check(args.blend)
        print(json.dumps(verdict, indent=2))
        return 0 if verdict["ok"] else 1
    except (DetailError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
