"""Eye proportions: is the pupil the right size for the iris and the eye with its white? Pure Python, tested.

    python -m bfs.eyes judge --measure <eye_check report.json>

Ratios are widths: the whole eye (white included, from the face map), the iris and the pupil. The ranges are house
values for stylised characters. A human pupil in normal light is about a third of the iris across; stylised eyes carry
a larger iris than a human eye does. A pupil that grows or shrinks with a mood stays inside the animated range, so it
never reads as huge or as a dot.
"""

import argparse
import json
import sys
from pathlib import Path

RULES = {
    "iris_to_eye": (0.45, 0.72),          # iris width / eye width, white included
    "pupil_to_iris": (0.30, 0.42),        # pupil width / iris width, as built
    "pupil_to_eye": (0.15, 0.30),         # pupil width / eye width
    "highlight_to_pupil": (0.2, 0.55),    # the white glint / pupil width
    "pupil_off_centre": (0.0, 0.12),      # distance of the pupil's middle from the iris's, in iris widths
    "animated_to_iris": (0.26, 0.46),     # the same ratio while moods change the pupil
}
TARGET_PUPIL = 0.36

# the eye in every pose: tolerances in eye widths unless said otherwise
MOTION = {"inside_eye": 0.06, "pupil_in_iris": 0.02, "eyes_agree": 0.12, "gaze_min": 0.08, "lid_covers": 0.97,
          "lid_open": 0.12}
# looking left, right and up (share of the travel the face parts allow), then half and fully shut
STATES = (("centre", 0.0, 0.0, 0.0), ("left", 1.0, 0.0, 0.0), ("right", -1.0, 0.0, 0.0), ("up", 0.0, 1.0, 0.0),
          ("down", 0.0, -1.0, 0.0), ("corner", 0.7, 0.7, 0.0), ("half-blink", 0.0, 0.0, 0.5),
          ("blink", 0.0, 0.0, 1.0), ("blink-looking", 1.0, 0.5, 1.0))
# one blink at 30 frames a second: quick down, a beat shut, softer up
BLINK = (0.45, 0.9, 1.0, 1.0, 0.72, 0.38, 0.14)


class EyeError(ValueError):
    pass


def scale_range(built_ratio, rules=None) -> tuple:
    """(smallest, largest) pupil bone scale that keeps a pupil built at `built_ratio` inside the animated range."""
    if not 0.05 <= built_ratio <= 1.0:
        raise EyeError(f"the pupil to iris ratio is out of the possible range: {built_ratio}")
    low, high = (rules or RULES)["animated_to_iris"]
    return min(1.0, low / built_ratio), max(1.0, high / built_ratio)


def pupil_size_for(iris_width, iris_height, ratio=TARGET_PUPIL) -> float:
    """The add_face_parts.py --pupil-size (share of the iris's shorter side) that gives this width ratio."""
    if iris_width <= 0 or iris_height <= 0:
        raise EyeError("the iris has no size")
    return round(min(0.9, max(0.1, ratio * iris_width / min(iris_width, iris_height))), 3)


def ratios(eye) -> dict:
    """From one eye's widths: eye_w, iris_w, pupil_w, and, when there, highlight_w and the two middles."""
    for key in ("eye_w", "iris_w", "pupil_w"):
        if not eye.get(key) or eye[key] <= 0:
            raise EyeError(f"the eye has no {key}")
    out = {"iris_to_eye": eye["iris_w"] / eye["eye_w"], "pupil_to_iris": eye["pupil_w"] / eye["iris_w"],
           "pupil_to_eye": eye["pupil_w"] / eye["eye_w"]}
    if eye.get("highlight_w"):
        out["highlight_to_pupil"] = eye["highlight_w"] / eye["pupil_w"]
    if eye.get("iris_mid") and eye.get("pupil_mid"):
        dx = eye["pupil_mid"][0] - eye["iris_mid"][0]
        dz = eye["pupil_mid"][1] - eye["iris_mid"][1]
        out["pupil_off_centre"] = (dx * dx + dz * dz) ** 0.5 / eye["iris_w"]
    return {key: round(value, 3) for key, value in out.items()}


def _outside(inner, outer):
    """How far `inner` [x0, z0, x1, z1] reaches past `outer`."""
    return max(outer[0] - inner[0], outer[1] - inner[1], inner[2] - outer[2], inner[3] - outer[3], 0.0)


def _covered(area, lid):
    """The share of `area` that `lid` lies over, seen from the front."""
    w = max(0.0, min(area[2], lid[2]) - max(area[0], lid[0]))
    h = max(0.0, min(area[3], lid[3]) - max(area[1], lid[1]))
    return w * h / max(1e-12, (area[2] - area[0]) * (area[3] - area[1]))


def judge_motion(states, limits=None) -> dict:
    """states: [{name, blink, eyes: {side: {eye, iris, pupil, glint?, lid?, depth}}}] with boxes [x0, z0, x1, z1] and
    depth {lid, glint, pupil, iris} as the front-most y (smaller is nearer the viewer). Faults name the state."""
    n = limits or MOTION
    faults, rest = [], {}
    mid = lambda b: ((b[0] + b[2]) / 2.0, (b[1] + b[3]) / 2.0)
    for state in states:
        moved = {}
        for side, eye in sorted(state["eyes"].items()):
            where = f"{state['name']}, eye {side}"
            size = eye["eye"][2] - eye["eye"][0]
            if _outside(eye["iris"], eye["eye"]) > n["inside_eye"] * size:
                faults.append(f"{where}: the iris leaves the eye by {_outside(eye['iris'], eye['eye']) / size:.2f}")
            if _outside(eye["pupil"], eye["iris"]) > n["pupil_in_iris"] * size:
                faults.append(f"{where}: the pupil leaves the iris")
            width = eye["iris"][2] - eye["iris"][0]
            at = (mid(eye["pupil"])[0], mid(eye["pupil"])[1])
            first = rest.setdefault(side, at)
            moved[side] = ((at[0] - first[0]) / width, (at[1] - first[1]) / width)
            if eye.get("glint") and _outside(eye["glint"], eye["iris"]) > n["pupil_in_iris"] * size:
                faults.append(f"{where}: the glint leaves the iris")
            depth = eye.get("depth", {})
            if "pupil" in depth and "iris" in depth and depth["pupil"] > depth["iris"] + 1e-6:
                faults.append(f"{where}: the pupil is behind the iris")
            lid = eye.get("lid")
            if state["blink"] >= 0.999:
                share = _covered(eye["eye"], lid) if lid else 0.0
                iris_share = _covered(eye["iris"], lid) if lid else 0.0
                if min(share, iris_share) < n["lid_covers"]:
                    faults.append(f"{where}: shut, the lid covers only {min(share, iris_share):.2f} of the eye")
                front = min(depth.get(k, 9.0) for k in ("pupil", "iris", "glint"))
                if "lid" in depth and depth["lid"] > front + 1e-6:
                    faults.append(f"{where}: shut, the eye shows through the lid")
            elif state["blink"] <= 0.001 and lid and "lid" in depth and depth["lid"] <= depth.get("iris", -9.0):
                if _covered(eye["iris"], lid) > n["lid_open"]:
                    faults.append(f"{where}: open, the lid still covers the iris")
        if len(moved) == 2:
            gap = max(abs(moved["L"][k] - moved["R"][k]) for k in (0, 1))
            if gap > n["eyes_agree"]:
                faults.append(f"{state['name']}: the two eyes look different ways ({gap:.2f} of an iris apart)")
        if state["name"] in ("left", "right", "up", "down") and moved:
            axis = 0 if state["name"] in ("left", "right") else 1
            if max(abs(v[axis]) for v in moved.values()) < n["gaze_min"]:
                faults.append(f"{state['name']}: the eyes do not visibly look that way")
    return {"states": len(states), "faults": faults, "ok": not faults}


def apply_blinks(track, blinks, fps) -> dict:
    """Timed blinks on a face track: blinks are [{"t": seconds, "slow": true?}]; the blink is added on top."""
    sides = [k for k in ("blink", "blink_L", "blink_R") if k in track]
    out = dict(track, **{k: list(track[k]) for k in sides})
    scale = fps / 30.0
    for blink in blinks:
        stretch = (1.9 if blink.get("slow") else 1.0) * scale
        length = max(3, int(round(len(BLINK) * stretch)))
        first = int(round(blink["t"] * fps))
        for i in range(length):
            x = i / max(1, length - 1) * (len(BLINK) - 1)
            j = int(x)
            k, w = min(len(BLINK) - 1, j + 1), x - j
            value = BLINK[j] * (1 - w) + BLINK[k] * w
            for key in sides:
                if 0 <= first + i < len(out[key]):
                    out[key][first + i] = max(out[key][first + i], round(value, 4))
    return out


def blink_report(blink, fps) -> dict:
    """What a per-frame blink track shows: how many times the eyes shut, when, and how fully."""
    shut, i = [], 0
    while i < len(blink):
        if blink[i] >= 0.5:
            j = i
            while j < len(blink) and blink[j] >= 0.5:
                j += 1
            shut.append({"t": round(i / fps, 2), "frames": j - i, "deepest": round(max(blink[i:j]), 2)})
            i = j
        else:
            i += 1
    seconds = len(blink) / fps
    return {"blinks": len(shut), "per_minute": round(len(shut) / seconds * 60.0, 1), "list": shut,
            "full": all(b["deepest"] >= 0.95 for b in shut)}


def judge(measure, rules=None) -> dict:
    """{eyes: {side: ratios}, faults: [...], ok} for {"eyes": {"L": {...}, "R": {...}}, "animated": {...}}."""
    rules = rules or RULES
    if not measure.get("eyes"):
        raise EyeError("no eyes measured")
    out, faults = {}, []
    for side, eye in sorted(measure["eyes"].items()):
        found = ratios(eye)
        out[side] = found
        for name, value in found.items():
            low, high = rules[name]
            if not low - 1e-6 <= value <= high + 1e-6:
                faults.append(f"eye {side}: {name} is {value}, wanted {low} to {high}")
        animated = (measure.get("animated") or {}).get(side)
        if animated:
            low, high = rules["animated_to_iris"]
            small, large = (found["pupil_to_iris"] * animated["min"], found["pupil_to_iris"] * animated["max"])
            if small < low - 0.005 or large > high + 0.005:
                faults.append(f"eye {side}: with its moods the pupil runs {small:.2f} to {large:.2f} of the iris, "
                              f"wanted {low} to {high}")
    widths = [e["pupil_to_iris"] for e in out.values()]
    if len(widths) == 2 and abs(widths[0] - widths[1]) > 0.06:
        faults.append(f"the two pupils differ: {widths[0]} and {widths[1]}")
    return {"eyes": out, "faults": faults, "ok": not faults}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.eyes")
    sub = ap.add_subparsers(dest="command", required=True)
    j = sub.add_parser("judge")
    j.add_argument("--measure", required=True)
    args = ap.parse_args(argv)
    try:
        report = judge(json.loads(Path(args.measure).read_text(encoding="utf-8")))
        print(json.dumps(report, indent=2))
        return 0 if report["ok"] else 1
    except (EyeError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
