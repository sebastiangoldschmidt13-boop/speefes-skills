"""Check a voicelab curve file against its schema, and read measured numbers out of an idle file. Standard library only.

Usage:
  python check_curve.py <curve.json>             check the schema; exit 0 good, 1 bad, 2 usage error
  python check_curve.py <curve.json> --metrics   also print numbers for the realism check (blink_interval_s, breath_rate_hz)

Schemas (CONTRACT.md):
  mouth: {"schema":"bfs.anim-curve.v1","fps":24,"frames":N,"duration_s":x,"jaw_open":[0..1 per frame],
          "round":[0..1 per frame],"source":"file.wav","backend":"sapi"}
  idle:  {"schema":"bfs.idle.v1","fps":24,"frames":N,"breath":[...],"head_yaw_deg":[...],"head_pitch_deg":[...],
          "blinks":[frame numbers],"seed":1}

The check reads the file only. It does not hear the audio and cannot say if the mouth matches the words.
"""
import argparse
import json
import math
import sys
from pathlib import Path

MOUTH = "bfs.anim-curve.v1"
IDLE = "bfs.idle.v1"


def is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def series(data, key, frames, errors, low=None, high=None):
    values = data.get(key)
    if not isinstance(values, list):
        errors.append(f"{key} must be a list with one value per frame")
        return
    if len(values) != frames:
        errors.append(f"{key} has {len(values)} values, frames says {frames}")
    bad = [i for i, v in enumerate(values) if not is_num(v)]
    if bad:
        errors.append(f"{key} has non-numbers, first at frame {bad[0]}")
        return
    if low is not None and values and (min(values) < low or max(values) > high):
        errors.append(f"{key} must stay between {low} and {high} (found {min(values)} to {max(values)})")


def check(data):
    """Return a list of error strings. Empty means the file matches its schema."""
    errors = []
    if not isinstance(data, dict):
        return ["the file must hold a JSON object"]
    schema = data.get("schema")
    if schema not in (MOUTH, IDLE):
        return [f"schema must be {MOUTH} or {IDLE}, found {schema!r}"]
    fps, frames = data.get("fps"), data.get("frames")
    if not is_num(fps) or not 1 <= fps <= 240:
        errors.append("fps must be a number from 1 to 240")
    if not is_int(frames) or frames < 1:
        errors.append("frames must be a whole number of at least 1")
        return errors
    if schema == MOUTH:
        duration = data.get("duration_s")
        if not is_num(duration) or duration <= 0:
            errors.append("duration_s must be a positive number")
        elif is_num(fps) and fps > 0 and abs(duration - frames / fps) > 1.0 / fps + 1e-9:
            errors.append(f"duration_s {duration} does not match frames/fps {frames / fps:.4f}")
        series(data, "jaw_open", frames, errors, 0, 1)
        series(data, "round", frames, errors, 0, 1)
        for key in ("source", "backend"):
            if not isinstance(data.get(key), str) or not data[key]:
                errors.append(f"{key} must be a non-empty string")
    else:
        for key in ("breath", "head_yaw_deg", "head_pitch_deg"):
            series(data, key, frames, errors)
        blinks = data.get("blinks")
        if not isinstance(blinks, list) or not all(is_int(b) for b in blinks):
            errors.append("blinks must be a list of frame numbers")
        else:
            if any(b < 0 or b >= frames for b in blinks):
                errors.append("a blink frame is outside 0 to frames-1")
            if blinks != sorted(set(blinks)):
                errors.append("blinks must be in order with no repeats")
        if not is_int(data.get("seed")):
            errors.append("seed must be a whole number")
    return errors


def metrics(data):
    """Numbers an idle file lets us read. Keys follow bfs-realism-harness: blink_interval_s, breath_rate_hz."""
    out = {}
    if data.get("schema") != IDLE:
        return out
    fps = data["fps"]
    blinks = data.get("blinks", [])
    if len(blinks) >= 2:
        gaps = [b - a for a, b in zip(blinks, blinks[1:])]
        out["blink_interval_s"] = round(sum(gaps) / len(gaps) / fps, 3)
    breath = data.get("breath", [])
    if len(breath) >= 3:
        mean = sum(breath) / len(breath)
        ups = [i for i in range(1, len(breath)) if breath[i - 1] < mean <= breath[i]]
        if len(ups) >= 2:
            out["breath_rate_hz"] = round((len(ups) - 1) / ((ups[-1] - ups[0]) / fps), 3)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("curve", help="curve JSON file")
    parser.add_argument("--metrics", action="store_true")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    try:
        data = json.loads(Path(args.curve).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"error: cannot read {args.curve}: {exc}", file=sys.stderr)
        return 2
    errors = check(data)
    if errors:
        print("BAD")
        for e in errors:
            print("  " + e)
        return 1
    print(f"GOOD  {data['schema']}  {data['frames']} frames at {data['fps']} fps")
    if args.metrics:
        print(json.dumps(metrics(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
