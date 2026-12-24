"""Check measured animation numbers against a tier and report pass, warn or fail. Standard library only.

Usage:
  python realism_check.py --tier realistic metrics.json        check a metrics file
  python realism_check.py --list-tiers                     every tier, threshold and the basis of each threshold
  add --json for a machine-readable report

metrics.json is either {"metrics": {"foot_slide_m": 0.004, ...}} or the same numbers at the top level. It may carry
"tier".

The thresholds come from ../references/tiers.json. Each is a house starting value, unverified, until Research/Realism-Facts.md
gives a sourced one. This tool measures nothing: it compares numbers somebody else measured. It cannot see the animation. The
owner's eye is the last gate.

Exit codes: 0 pass or warn (style counts as pass), 1 fail, 2 usage error or nothing was measured.
"""
import argparse
import json
import math
import sys
from pathlib import Path

TIERS_FILE = Path(__file__).resolve().parent.parent / "references" / "tiers.json"


def load_tiers(path=TIERS_FILE):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise SystemExit(f"error: cannot read the tiers: {exc}")


ALIASES = {"human": "realistic", "grounded": "realistic", "tier1": "realistic", "tier-1": "realistic",
           "blocky": "stylised", "stylized": "stylised"}


def canonical_tier(name):
    """The tier's own name for a loose one: human is realistic, blocky is stylised."""
    key = str(name).strip().lower()
    return ALIASES.get(key, key)


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def band(kind, limits, value):
    """Return 'pass' or 'warn' or 'fail' for one value. limits is {'pass': .., 'warn': ..}; warn may be absent."""
    if kind in ("max", "abs_max"):
        v = abs(value) if kind == "abs_max" else value
        if v <= limits["pass"]:
            return "pass"
        if "warn" in limits and v <= limits["warn"]:
            return "warn"
        return "fail"
    lo, hi = limits["pass"]
    if lo <= value <= hi:
        return "pass"
    if "warn" in limits:
        wlo, whi = limits["warn"]
        if wlo <= value <= whi:
            return "warn"
    return "fail"


def judge(defn, value, declared=False):
    """One metric. Returns (status, note). status is pass, warn, fail or style."""
    status = band(defn["kind"], defn, value)
    if declared and "style_envelope" in defn:
        env = defn["style_envelope"]
        if status == "pass":
            return "pass", "declared as a deviation but inside the normal band"
        if band(env["kind"], env, value) == "pass":
            return "style", "outside the normal band, inside the style envelope"
        return "fail", "declared as a deviation but outside the style envelope"
    return status, ""


def read_metrics(data):
    nested = data.get("metrics")
    source = nested if isinstance(nested, dict) else data
    return {k: v for k, v in source.items() if k not in ("tier", "style_label", "declared_deviations", "metrics", "note")}


def check(tiers, tier_name, data):
    """Compare data to a tier. Returns the report dict."""
    tier_name = canonical_tier(tier_name)
    if tier_name not in tiers["tiers"]:
        raise ValueError(f"unknown tier '{tier_name}'. Tiers: " + ", ".join(tiers["tiers"]))
    tier = tiers["tiers"][tier_name]
    defs = tier["metrics"]
    values = read_metrics(data)
    problems = []
    declared = []
    results = []
    for name, defn in defs.items():
        if name not in values:
            results.append({"metric": name, "status": "not measured", "value": None, "note": "no value given", "basis": defn["basis"]})
            continue
        value = values[name]
        if not is_number(value):
            results.append({"metric": name, "status": "fail", "value": value, "note": "not a finite number", "basis": defn["basis"]})
            continue
        status, note = judge(defn, value, name in declared)
        results.append({"metric": name, "status": status, "value": value, "note": note, "basis": defn["basis"]})
    unchecked = sorted(k for k in values if k not in defs)
    measured = [r for r in results if r["status"] != "not measured"]
    if any(r["status"] == "fail" for r in results) or problems:
        overall = "fail"
    elif not measured:
        overall = "nothing measured"
    elif any(r["status"] == "warn" for r in results):
        overall = "warn"
    else:
        overall = "pass"
    return {"tier": tier_name, "overall": overall, "problems": problems, "results": results, "not_checked": unchecked}


def format_report(report):
    lines = [f"tier {report['tier']}: {report['overall'].upper()}"]
    for p in report["problems"]:
        lines.append(f"  PROBLEM  {p}")
    for r in report["results"]:
        shown = "-" if r["value"] is None else r["value"]
        note = f"  ({r['note']})" if r["note"] else ""
        lines.append(f"  {r['status']:<12} {r['metric']:<18} {shown}{note}")
    if report["not_checked"]:
        lines.append("  not checked (no threshold for): " + ", ".join(report["not_checked"]))
    not_measured = [r["metric"] for r in report["results"] if r["status"] == "not measured"]
    if not_measured:
        lines.append("  not measured: " + ", ".join(not_measured))
    lines.append("  thresholds: house starting values, unverified, unless the tiers file says a source")
    return "\n".join(lines)


def list_tiers(tiers):
    lines = []
    for name, tier in tiers["tiers"].items():
        lines.append(f"{name}: {tier['description']}")
        for metric, d in tier["metrics"].items():
            extra = f"  style envelope {d['style_envelope']['pass']}" if "style_envelope" in d else ""
            lines.append(f"  {metric:<18} {d['kind']:<8} pass {d['pass']} warn {d.get('warn')}{extra}  [{d['basis']}]")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("metrics", nargs="?", help="metrics JSON file")
    parser.add_argument("--tier", help="realistic or stylised (overrides the tier in the file). Aliases: human, blocky")
    parser.add_argument("--list-tiers", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--tiers-file", default=str(TIERS_FILE), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    tiers = load_tiers(args.tiers_file)
    if args.list_tiers:
        print(list_tiers(tiers))
        return 0
    if not args.metrics:
        parser.print_usage(sys.stderr)
        return 2
    try:
        data = json.loads(Path(args.metrics).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("the file must hold a JSON object")
    except (OSError, ValueError) as exc:
        print(f"error: cannot read {args.metrics}: {exc}", file=sys.stderr)
        return 2
    tier_name = args.tier or data.get("tier")
    if not tier_name:
        print("error: give --tier or put a tier in the file", file=sys.stderr)
        return 2
    try:
        report = check(tiers, tier_name, data)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2) if args.json else format_report(report))
    if report["overall"] == "nothing measured":
        return 2
    return 1 if report["overall"] == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
