"""Plan a cinematic short on a beat: how long each shot is and where it cuts. Pure Python, tested.

    python -m bfs.beats plan --structure action-short --bpm 128 --seconds 20 [--out <projects\\...json>]

A structure (data\\cinematic\\structures\\<id>.json) lists the acts as shot slots counted in beats: a quiet setup with
one idea per shot, a drop cut on the beat, a short silence before the biggest hit, a payoff and a cut to black. The plan
keeps the order and scales how many beat shots the middle has to fit the wanted length.
"""

import argparse
import json
import sys
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "cinematic" / "structures"
SCHEMA = "bs.structure.v1"
ROLES = ("setup", "key-object", "drop", "action", "stop", "hit", "payoff", "black")


class BeatError(ValueError):
    pass


def load(structure_id, folder=None) -> dict:
    path = Path(folder or DATA) / f"{structure_id}.json"
    if not path.is_file():
        have = ", ".join(p.stem for p in sorted(Path(folder or DATA).glob("*.json")))
        raise BeatError(f"no structure {structure_id!r}; have {have}")
    return validate(json.loads(path.read_text(encoding="utf-8")))


def validate(s) -> dict:
    if not isinstance(s, dict) or s.get("schema") != SCHEMA or not s.get("slots"):
        raise BeatError(f"a structure needs schema {SCHEMA} and slots")
    repeats = 0
    for i, slot in enumerate(s["slots"]):
        if slot.get("role") not in ROLES:
            raise BeatError(f"slot {i}: role is one of {', '.join(ROLES)}")
        if not isinstance(slot.get("beats"), (int, float)) or not 0.5 <= slot["beats"] <= 16:
            raise BeatError(f"slot {i}: beats is 0.5 to 16")
        for key in ("size", "idea"):
            if not slot.get(key):
                raise BeatError(f"slot {i}: {key} is needed")
        repeats += bool(slot.get("repeat"))
    if repeats > 4:
        raise BeatError("at most four slots can repeat")
    return s


def plan(structure, bpm=128.0, seconds=20.0, fps=24) -> dict:
    """Shot slots with start and end times on beat edges (rounded to whole frames without drifting off the beat)."""
    if not 60 <= bpm <= 220:
        raise BeatError("bpm is 60 to 220")
    if not 4 <= seconds <= 180:
        raise BeatError("seconds is 4 to 180")
    beat = 60.0 / bpm
    slots = [dict(s) for s in structure["slots"]]
    fixed = sum(s["beats"] for s in slots)
    repeating = [i for i, s in enumerate(slots) if s.get("repeat")]
    want = seconds / beat
    extra = []
    if repeating and want > fixed:
        total, k = fixed, 0
        while True:
            source = slots[repeating[k % len(repeating)]]
            if total + source["beats"] > want + 0.5:
                break
            extra.append((repeating[-1], dict(source, repeated=True)))
            total += source["beats"]
            k += 1
    if extra:
        at = repeating[-1] + 1
        slots[at:at] = [slot for _, slot in extra]
    shots, beats_done = [], 0.0
    for n, slot in enumerate(slots, 1):
        start, end = round(beats_done * beat * fps), round((beats_done + slot["beats"]) * beat * fps)
        beats_done += slot["beats"]
        shots.append({"shot": n, "role": slot["role"], "size": slot["size"], "idea": slot["idea"],
                      "beats": slot["beats"], "start_frame": start + 1, "frames": end - start,
                      "start_s": round(start / fps, 3), "seconds": round((end - start) / fps, 3),
                      **{k: slot[k] for k in ("camera", "grade", "effects", "sound") if k in slot}})
    drop = next((s["start_s"] for s in shots if s["role"] == "drop"), None)
    stop = [s for s in shots if s["role"] == "stop"]
    return {"schema": "bs.beat-plan.v1", "structure": structure["id"], "bpm": bpm, "fps": fps,
            "beat_s": round(beat, 5), "seconds": round(sum(s["frames"] for s in shots) / fps, 3), "drop_s": drop,
            "stop_s": [[s["start_s"], round(s["start_s"] + s["seconds"], 3)] for s in stop],
            "hit_s": [s["start_s"] for s in shots if s["role"] == "hit"], "shots": shots}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.beats")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--structure", default="action-short")
    p.add_argument("--bpm", type=float, default=128)
    p.add_argument("--seconds", type=float, default=20)
    p.add_argument("--out")
    a = ap.parse_args(argv)
    try:
        result = plan(load(a.structure), a.bpm, a.seconds)
        text = json.dumps(result, indent=2)
        if a.out:
            from . import saveguard

            target = saveguard.prepare_write(a.out)
            target.write_text(text + "\n", encoding="utf-8")
            print(f"{target}: {len(result['shots'])} shots, {result['seconds']} s, drop at {result['drop_s']} s")
        else:
            print(text)
        return 0
    except (BeatError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
