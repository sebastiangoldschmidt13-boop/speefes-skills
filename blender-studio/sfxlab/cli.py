"""Command line for sfxlab: python -m sfxlab <command>."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, check, common, fetch, foley, repitch, synth, vary
from .providers import PROVIDERS


def _csv(value: str) -> list[str]:
    return [v.strip() for v in value.split(",") if v.strip()]


def _print_json(obj) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, ensure_ascii=True) + "\n")


def _write_sidecar(out: Path, params: dict) -> Path:
    side = out.with_suffix(".json")
    side = common.ensure_new(side)
    side.write_text(json.dumps(params, indent=2), encoding="utf-8")
    return side


# ---------------------------------------------------------------- commands

def cmd_search(a) -> int:
    names = _csv(a.provider) if a.provider else list(PROVIDERS)
    bad = [n for n in names if n not in PROVIDERS]
    if bad:
        print(f"unknown provider(s): {', '.join(bad)}; choose from {', '.join(PROVIDERS)}", file=sys.stderr)
        return 2
    lic = _csv(a.licence)
    status, results = {}, []
    for n in names:
        try:
            found = PROVIDERS[n].search(a.query, lic, a.max_seconds, a.limit)
            status[n] = {"status": "ok", "count": len(found)}
            results.extend(found)
        except common.ProviderDisabled as e:
            status[n] = {"status": f"disabled: {e}", "count": 0}
        except Exception as e:  # one provider failing must not stop the others
            status[n] = {"status": f"error: {type(e).__name__}: {e}", "count": 0}
    if a.json:
        _print_json({"query": a.query, "licence_filter": lic, "max_seconds": a.max_seconds, "providers": status, "results": results})
    else:
        for n, s in status.items():
            print(f"{n}: {s['status']} ({s['count']})")
        for r in results:
            d = "?" if r["duration_s"] is None else f"{r['duration_s']:.1f}s"
            print(f"[{r['provider']}:{r['id']}] {r['licence']:5} {d:>7}  {r['title']}  by {r['author'] or 'unknown'}\n    {r['source_url']}")
    return 0 if any(s["status"] == "ok" for s in status.values()) else 1


def cmd_fetch(a) -> int:
    if ":" not in a.target:
        print("fetch needs <provider>:<id>, for example openverse:83976ac4-...", file=sys.stderr)
        return 2
    prov, _, sid = a.target.partition(":")
    if prov not in PROVIDERS:
        print(f"unknown provider {prov!r}; choose from {', '.join(PROVIDERS)}", file=sys.stderr)
        return 2
    try:
        item = PROVIDERS[prov].get(sid)
        row = fetch.fetch_item(item, allow_unknown=a.allow_unknown)
    except (common.SfxError, common.ProviderDisabled) as e:
        print(f"fetch refused: {e}", file=sys.stderr)
        return 1
    row["credit_line"] = fetch.credit_line(item)
    _print_json(row)
    return 0


def cmd_repitch(a) -> int:
    try:
        p = repitch.process(a.input, a.out, a.semitones, a.tempo, a.formant)
        p["sidecar"] = str(_write_sidecar(Path(a.out), p))
    except common.SfxError as e:
        print(f"repitch failed: {e}", file=sys.stderr)
        return 1
    _print_json(p)
    return 0


def cmd_vary(a) -> int:
    try:
        m = vary.make_variants(a.input, a.out_dir, a.count, a.seed, a.pitch, a.time, a.tilt, a.noise, a.reverse)
    except common.SfxError as e:
        print(f"vary failed: {e}", file=sys.stderr)
        return 1
    _print_json({"out_dir": str(a.out_dir), "manifest": str(Path(a.out_dir) / "variants.json"),
                 "files": [v["file"] for v in m["variants"]]})
    return 0


def _synth_one(preset: str, seconds, seed: int, variant: int, out) -> dict:
    audio = synth.render(preset, seconds, seed, variant)
    out = common.write_wav(out, audio, common.OUT_RATE)
    params = {"preset": preset, "seconds": round(len(audio) / common.OUT_RATE, 4), "seed": seed, "variant": variant,
              "sample_rate": common.OUT_RATE, "codec": "pcm_s16le", "output": str(out),
              "loop": bool(synth.PRESETS[preset].get("loop")),
              "spectral_centroid_hz": round(synth.spectral_centroid(audio), 1)}
    params["sidecar"] = str(_write_sidecar(out, params))
    return params


def cmd_synth(a) -> int:
    if a.list:
        print("\n".join(synth.list_presets()))
        return 0
    try:
        if a.variants is None:
            _print_json(_synth_one(a.preset, a.seconds, a.seed, a.variant, a.out))
            return 0
        if a.variants < 1:
            raise common.SfxError("--variants must be 1 or more")
        synth.render(a.preset, a.seconds, a.seed)  # refuse a bad preset or length before writing anything
        names = [Path(a.out_dir) / f"{a.preset}_s{a.seed}_var{v:02d}.wav" for v in range(1, a.variants + 1)]
        for p in names:
            common.ensure_new(p)
            common.ensure_new(p.with_suffix(".json"))
        done = [_synth_one(a.preset, a.seconds, a.seed, v, p) for v, p in enumerate(names, 1)]
    except common.SfxError as e:
        print(f"synth failed: {e}", file=sys.stderr)
        return 1
    _print_json({"preset": a.preset, "seed": a.seed, "out_dir": str(a.out_dir), "files": [d["output"] for d in done]})
    return 0


def cmd_check(a) -> int:
    try:
        _print_json(check.analyse(a.wav, with_loudness=not a.no_loudness))
    except common.SfxError as e:
        print(f"check failed: {e}", file=sys.stderr)
        return 1
    return 0


# ---------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m sfxlab", description="Sound library, repitch, variation, own synth and checks.")
    p.add_argument("--version", action="version", version=f"sfxlab {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("search", help="search providers (search only, downloads nothing)")
    s.add_argument("query")
    s.add_argument("--provider", help="comma list of: " + ",".join(PROVIDERS) + " (default all)")
    s.add_argument("--licence", default="cc0,by", help="comma list of cc0,by,by-sa (default cc0,by: by-sa is held back for work you sell)")
    s.add_argument("--max-seconds", type=float, default=None, help="skip longer sounds (default no limit; Internet Archive durations are unknown)")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--json", action="store_true")
    s.set_defaults(fn=cmd_search)

    s = sub.add_parser("fetch", help="download ONE file and write a ledger row (only when the owner has asked)")
    s.add_argument("target", help="<provider>:<id>")
    s.add_argument("--allow-unknown", action="store_true", help="allow licence unknown (read the source page first)")
    s.set_defaults(fn=cmd_fetch)

    s = sub.add_parser("repitch", help="shift pitch by semitones and/or change tempo")
    s.add_argument("input")
    s.add_argument("--semitones", type=float, default=0.0)
    s.add_argument("--tempo", type=float, default=1.0, help="speed factor, 2 is twice as fast")
    s.add_argument("--formant", action="store_true", help="keep formants with rubberband when this ffmpeg has it")
    s.add_argument("--out", required=True)
    s.set_defaults(fn=cmd_repitch)

    s = sub.add_parser("vary", help="make N small variations of one sound")
    s.add_argument("input")
    s.add_argument("--count", type=int, required=True)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--pitch", type=float, default=1.0, help="max pitch offset in semitones")
    s.add_argument("--time", type=float, default=0.03, help="max duration change as a fraction (0.03 = 3 percent)")
    s.add_argument("--tilt", type=float, default=1.5, help="max EQ tilt in dB, positive is brighter")
    s.add_argument("--noise", type=float, default=None, help="add a very quiet noise bed at this RMS in dBFS, for example -60")
    s.add_argument("--reverse", action="store_true", help="reverse every variant")
    s.add_argument("--out-dir", required=True)
    s.set_defaults(fn=cmd_vary)

    s = sub.add_parser("synth", help="make a sound with our own synth")
    s.add_argument("preset", nargs="?", help="one of: " + ", ".join(synth.list_presets()))
    s.add_argument("--seconds", type=float, default=None, help="length (default: the preset's own length)")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out")
    s.add_argument("--variant", type=int, default=0, help="0 is the recipe as written; 1, 2, ... are seeded small changes")
    s.add_argument("--variants", type=int, default=None, help="write this many variants (1..N) into --out-dir")
    s.add_argument("--out-dir", help="folder for --variants")
    s.add_argument("--list", action="store_true", help="list presets")
    s.set_defaults(fn=cmd_synth)

    s = sub.add_parser("check", help="print metrics for one WAV as JSON (judges nothing)")
    s.add_argument("wav")
    s.add_argument("--no-loudness", action="store_true", help="skip the ffmpeg loudness pass")
    s.set_defaults(fn=cmd_check)

    s = sub.add_parser("foley", help="steps and swings from a motion export: detect, mix, verify, mux")
    foley.add_commands(s)
    return p


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to cp1252; titles are often not ASCII
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    p = build_parser()
    a = p.parse_args(argv)
    if a.cmd == "synth" and not a.list:
        if a.variants is None and (not a.preset or not a.out):
            p.error("synth needs a preset and --out (or --list)")
        if a.variants is not None and (not a.preset or not a.out_dir or a.out):
            p.error("synth --variants needs a preset and --out-dir, and no --out")
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
