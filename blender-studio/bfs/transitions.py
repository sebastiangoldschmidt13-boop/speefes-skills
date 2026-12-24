"""Does each camera switch read as one flowing piece? Pure Python, tested.

    python -m bfs.transitions check --take <take.json>

For every cut: the new picture differs enough from the old one (a turn of 30 degrees or more, or a clear change of
size), the subject's eyes land near where they were (eye trace), the camera keeps moving the same way across it
(momentum), a cut on action happens while something moves, a whip turns the same way on both sides, a flash cut is
bright at the cut, and no shot is too short. Numbers come from data\\camera\\transitions.json where it gives them.
"""

import argparse
import json
import math
import sys
from pathlib import Path

from . import take

DATA = Path(__file__).resolve().parents[1] / "data" / "camera" / "transitions.json"
NUMBERS = {"min_angle_deg": 30.0, "min_size_ratio": 1.4, "max_eye_jump": 0.3, "match_eye_jump": 0.14,
           "min_action_speed": 0.35, "min_shot_s": 0.7, "momentum_min": 0.012, "line_side_m": 0.45,
           "direction_min": 0.006}


def numbers(path=None) -> dict:
    """The house numbers, with any of them replaced by the research data's rules."""
    out = dict(NUMBERS)
    source = Path(path or DATA)
    if source.is_file():
        data = json.loads(source.read_text(encoding="utf-8"))
        for rule in data.get("rules", []):
            for key, value in (rule.get("numbers") or {}).items():
                if key in out and isinstance(value, (int, float)) and not isinstance(value, bool):
                    out[key] = float(value)
    return out


def screen_motion(path, index, step, subject):
    """How the subject slides across the picture per frame around `index` (looking `step` = -1 back, 1 forward)."""
    other = index + 2 * step
    if not 0 <= other < len(path) or path[other]["shot"] != path[index]["shot"]:
        return None
    a, b = (index + 2 * step, index) if step < 0 else (index, index + 2 * step)
    pa, pb = take.project(path[a], subject), take.project(path[b], subject)
    if not pa or not pb:
        return None
    zoom = pb[2] and math.log(max(1e-6, (path[b]["lens"] / pb[2]) / (path[a]["lens"] / pa[2])))
    return ((pb[0] - pa[0]) / 2, (pb[1] - pa[1]) / 2, zoom / 2)


def check(path, listed, eyes, action_speed, fps, limits=None) -> list:
    """One row per cut: {frame, type, checks: {name: {value, ok}}, ok, notes}. `eyes` is the subject's eye place per
    frame, `action_speed` how fast the performance moves per frame (m/s)."""
    n = limits or numbers()
    rows = []
    for shot in listed[1:]:
        cut, way = shot["first"], shot["in"].get("type", "cut")
        i, j = cut - 2, cut - 1                              # the last frame before and the first after (from 0)
        a, b = path[i], path[j]
        va, vb = take.unit(take.sub(a["look"], a["pos"])), take.unit(take.sub(b["look"], b["pos"]))
        angle = math.degrees(math.acos(max(-1.0, min(1.0, take.dot(va, vb)))))
        pa, pb = take.project(a, eyes[i]), take.project(b, eyes[j])
        size = None
        if pa and pb:
            size = (b["lens"] / pb[2]) / (a["lens"] / pa[2])
            size = max(size, 1 / size)
        jump = math.hypot(pa[0] - pb[0], (pa[1] - pb[1]) * 9 / 16) if pa and pb else None
        checks = {}
        if way not in ("whip", "flash"):
            checks["different_enough"] = {"value": {"angle_deg": round(angle, 1), "size_ratio": size and round(size, 2)},
                                          "ok": angle >= n["min_angle_deg"] or (size or 0) >= n["min_size_ratio"]}
        limit = n["match_eye_jump"] if way == "match" else n["max_eye_jump"]
        if way != "whip":
            checks["eye_trace"] = {"value": jump and round(jump, 3), "ok": jump is not None and jump <= limit}
        if way == "action":
            speed = max(action_speed[max(0, j - 2): j + 3])
            checks["on_action"] = {"value": round(speed, 2), "ok": speed >= n["min_action_speed"]}
        before, after = screen_motion(path, i, -1, eyes[i]), screen_motion(path, j, 1, eyes[j])
        if way == "push" and before and after:
            same = before[2] * after[2] > 0 and abs(after[2]) > 0.0008
            checks["momentum"] = {"value": [round(before[2], 4), round(after[2], 4)], "ok": same}
        if way == "whip":
            same = a["whip"] * b["whip"] < 0 and abs(a["whip"]) > 8 and abs(b["whip"]) > 8
            checks["whip_carries"] = {"value": [round(a["whip"], 1), round(b["whip"], 1)], "ok": same}
        if way == "flash":
            bright = min(a["flash"], b["flash"])
            checks["hidden_in_flash"] = {"value": round(bright, 2), "ok": bright >= 1.0}
        if way in ("cut", "action", "push", "match"):
            # 180-degree line: the subject faces -Y, so the camera's side is the sign of its x from the subject
            left, right = a["pos"][0] - eyes[i][0], b["pos"][0] - eyes[j][0]
            checks["same_side"] = {"value": [round(left, 2), round(right, 2)],
                                   "ok": not (left * right < 0 and min(abs(left), abs(right)) > n["line_side_m"])}
            if before and after and min(abs(before[0]), abs(after[0])) > n["direction_min"]:
                checks["screen_direction"] = {"value": [round(before[0], 4), round(after[0], 4)],
                                              "ok": before[0] * after[0] > 0}
        seconds = (shot["last"] - shot["first"] + 1) / fps
        checks["shot_length"] = {"value": round(seconds, 2), "ok": seconds >= n["min_shot_s"]}
        rows.append({"frame": cut, "time_s": round((cut - 1) / fps, 2), "type": way, "checks": checks,
                     "ok": all(c["ok"] for c in checks.values())})
    return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.transitions")
    sub = ap.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--take", required=True)
    args = ap.parse_args(argv)
    try:
        data = take.load(args.take)
        path = take.camera_path(data)
        states = take.sword_path(data)
        speed = [0.0] + [take.length(take.sub(b["grip"], a["grip"])) * data["fps"]
                         + 0.5 * take.length(take.sub(b["aim"], a["aim"])) * data["fps"]
                         for a, b in zip(states, states[1:])]
        eyes = [(0.0, -0.26, 1.47)] * len(path)               # the build repeats this with the real head
        rows = check(path, take.shots(data), eyes, speed, data["fps"])
        for row in rows:
            bad = ", ".join(f"{k} {v['value']}" for k, v in row["checks"].items() if not v["ok"])
            print(f"{row['time_s']:6.2f} s  {row['type']:<7} {'ok' if row['ok'] else 'CHECK  ' + bad}")
        return 0 if all(r["ok"] for r in rows) else 1
    except (take.TakeError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
