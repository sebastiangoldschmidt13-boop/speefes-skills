"""Light a film take by mood and give its electricity a style. Pure Python, tested; the check measures renders.

    python -m bfs.moodlight list
    python -m bfs.moodlight apply --take <take.json> --line "0:moonlit-watch,5:storm-charge:0.4" --out <new take.json>
        [--beats "7.4:1.8:0.05:0:0.7,9.46:2.2:0.03:0:1.1"] [--bolts storm-blue]
    python -m bfs.moodlight check --take <take.json> --report <new report.json> [--preset check]

A mood (data\\lighting\\moods.json) sets every lamp's colour and power, the set's torches and windows, and the dark
around the hall, all at once, so nothing is left from the mood before. The lamps keep their places and movement from
the take. A lightning style (data\\lighting\\bolts.json) colours the strikes, crawls, sparks and flashes; each mood
names its style, so a red mood does not throw blue lightning (--bolts keeps one style for the whole film). A line
entry is time:mood or time:mood:ease seconds. A beat is time:gain:rise:hold:fall: every lamp, torch and window but the
face fill is multiplied by the gain for that moment (a flash, a held dim breath, a surge).
The check renders one frame in each mood and measures: how bright the face is, whether it stands out from what is
around it, how much of the picture is crushed black or blown white, and whether the colour cast is the mood's.
"""

import argparse
import copy
import json
import sys
from pathlib import Path

from . import grade, paths, take as takes

DATA = Path(__file__).resolve().parents[1] / "data" / "lighting"
BOLT_KINDS = {"strike": "shell", "burst": "shell", "crawl": "crawl", "cracks": "crawl", "ring": "shell",
              "sparks": "sparks", "flash": "flash"}
EASE_S = 0.35
CASTS = ("cool", "warm", "green", "any")


class MoodLightError(ValueError):
    pass


def load(name="moods") -> dict:
    data = json.loads((DATA / f"{name}.json").read_text(encoding="utf-8"))
    return validate_moods(data) if name == "moods" else validate_bolts(data)


def _colour(value, where):
    if (not isinstance(value, list) or len(value) != 3
            or not all(isinstance(v, (int, float)) and 0.0 <= v <= 1.0 for v in value)):
        raise MoodLightError(f"{where}: a colour is three numbers from 0 to 1, got {value!r}")


def validate_bolts(data) -> dict:
    for name, style in data.get("styles", {}).items():
        for key in ("core", "shell", "crawl", "sparks", "flash"):
            _colour(style.get(key), f"{name}.{key}")
    if not data.get("styles"):
        raise MoodLightError("no lightning styles")
    return data


def validate_moods(data, bolts=None) -> dict:
    bolts = bolts or load("bolts")
    roles = data.get("roles")
    if not roles or not data.get("moods"):
        raise MoodLightError("moods need roles and moods")
    for name, mood in data["moods"].items():
        if set(mood.get("lamps", {})) != set(roles):
            raise MoodLightError(f"{name}: every lamp role needs a value ({', '.join(sorted(roles))}), or a lamp "
                                 "would keep the mood before")
        for role, lamp in mood["lamps"].items():
            _colour(lamp.get("colour"), f"{name}.{role}")
            if not isinstance(lamp.get("power"), (int, float)) or not 0 <= lamp["power"] <= 5000:
                raise MoodLightError(f"{name}.{role}: power is 0 to 5000 W")
        _colour(mood.get("world", {}).get("colour"), f"{name}.world")
        if mood.get("bolts") not in bolts["styles"]:
            raise MoodLightError(f"{name}: unknown lightning style {mood.get('bolts')!r}")
        expect = mood.get("expect", {})
        if expect.get("cast") not in CASTS or len(expect.get("face_luma", [])) != 2:
            raise MoodLightError(f"{name}: expect needs cast ({', '.join(CASTS)}) and face_luma [low, high]")
    return data


def parse_line(text, moods) -> list:
    """"0:moonlit-watch,5:storm-charge:0.4" as [{t, mood, ease_s}]."""
    line = []
    for part in str(text).split(","):
        bits = part.strip().split(":")
        if len(bits) not in (2, 3) or bits[1] not in moods["moods"]:
            raise MoodLightError(f"a line entry is time:mood[:ease], moods: {', '.join(moods['moods'])}; got {part!r}")
        entry = {"t": float(bits[0]), "mood": bits[1], "ease_s": float(bits[2]) if len(bits) == 3 else EASE_S}
        if not 0.0 <= entry["ease_s"] <= 3.0 or (line and entry["t"] <= line[-1]["t"]):
            raise MoodLightError(f"times rise and ease is 0 to 3 s: {part!r}")
        line.append(entry)
    if not line or line[0]["t"] != 0.0:
        raise MoodLightError("the line starts at time 0")
    return line


def parse_beats(text) -> list:
    """"7.4:1.8:0.05:0:0.7" as [{t, gain, rise, hold, fall}], in time order."""
    out = []
    for part in str(text).split(","):
        try:
            t, gain, rise, hold, fall = (float(v) for v in part.strip().split(":"))
        except ValueError as exc:
            raise MoodLightError(f"a beat is time:gain:rise:hold:fall, got {part!r}") from exc
        if t < 0 or not 0.05 <= gain <= 8 or not 0.01 <= rise <= 3 or not 0 <= hold <= 5 or not 0.01 <= fall <= 5:
            raise MoodLightError(f"beat out of range (gain 0.05 to 8, rise and fall at least 0.01 s): {part!r}")
        if out and t < out[-1]["t"]:
            raise MoodLightError("beats come in time order")
        out.append({"t": t, "gain": gain, "rise": rise, "hold": hold, "fall": fall})
    return out


def beat_gain(beats, t) -> float:
    """How much the beats multiply the light at time t."""
    total = 1.0
    for beat in beats:
        u = t - beat["t"]
        up, stay, gain = beat["rise"], beat["rise"] + beat["hold"], beat["gain"]
        if u <= 0 or u >= stay + beat["fall"]:
            continue
        k = u / up if u < up else (1.0 if u <= stay else 1.0 - (u - stay) / beat["fall"])
        total *= 1.0 + (gain - 1.0) * k
    return total


def beat_times(beats, seconds) -> list:
    corners = []
    for b in beats:
        corners += [b["t"], b["t"] + b["rise"], b["t"] + b["rise"] + b["hold"], b["t"] + b["rise"] + b["hold"] + b["fall"]]
    return sorted({round(v, 3) for v in corners if 0.0 <= v <= seconds})


def key_times(line, seconds) -> list:
    """The times at which a value must be written so it holds, then eases into the next mood."""
    out = [(0.0, 0)]
    for i in range(1, len(line)):
        start, end = line[i]["t"], line[i]["t"] + max(0.02, line[i]["ease_s"])
        if i + 1 < len(line):
            end = min(end, line[i + 1]["t"] - 0.02)
        if start > seconds:
            break
        out += [(round(start, 3), i - 1), (round(min(end, seconds), 3), i)]
    out.append((float(seconds), out[-1][1]))
    kept = []
    for t, which in out:
        if kept and t <= kept[-1][0] + 1e-6:
            kept[-1] = (kept[-1][0], which)
        else:
            kept.append((t, which))
    return kept


def between(times, t) -> tuple:
    """(mood before, mood after, share of the way) at time t on the key times."""
    before = [(u, w) for u, w in times if u <= t + 1e-6]
    after = [(u, w) for u, w in times if u >= t - 1e-6]
    (u0, a), (u1, b) = before[-1], after[0]
    return a, b, 0.0 if u1 - u0 < 1e-6 else (t - u0) / (u1 - u0)


def apply(spec, line, moods=None, bolts=None, beats=None, style=None) -> dict:
    """A copy of the take lit by the line of moods, the beats on top, its electricity in each mood's lightning style at
    the time it starts, or all in `style`."""
    moods, bolts = moods or load("moods"), bolts or load("bolts")
    beats = beats or []
    if style and style not in bolts["styles"]:
        raise MoodLightError(f"unknown lightning style {style!r}; have {', '.join(bolts['styles'])}")
    out = copy.deepcopy(spec)
    seconds = float(spec["seconds"])
    times = key_times(line, seconds)
    at = lambda i: moods["moods"][line[i]["mood"]]
    role_of = {name: role for role, names in moods["roles"].items() for name in names}
    unknown = [item["name"] for item in out.get("lights", []) if item["name"] not in role_of]
    if unknown:
        raise MoodLightError(f"these lamps have no role in the moods: {', '.join(unknown)}")
    for item in out.get("lights", []):
        role = role_of[item["name"]]
        pos = takes.curve_of(item["keys"], "pos")
        look = takes.curve_of(item["keys"], "look", [0.0, 0.0, 1.0])
        own = sorted({round(k["t"], 3) for k in item["keys"]})
        keys = []
        for t in sorted(set(own) | {t for t, _ in times} | set(beat_times(beats, seconds))):
            a, b, k = between(times, t)
            one, two = at(a)["lamps"][role], at(b)["lamps"][role]
            gain = 1.0 if role == "face" else beat_gain(beats, t)     # a beat never takes the face away
            keys.append({"t": t, "pos": [round(v, 4) for v in pos(t)], "look": [round(v, 4) for v in look(t)],
                         "colour": [round(x + (y - x) * k, 4) for x, y in zip(one["colour"], two["colour"])],
                         "power": round((one["power"] + (two["power"] - one["power"]) * k) * gain, 2)})
        item["keys"] = keys
    out["set_lights"] = {}
    for prefix in at(0)["set"]:
        rows = []
        for t in sorted({t for t, _ in times} | set(beat_times(beats, seconds))):
            a, b, k = between(times, t)
            one, two = at(a)["set"][prefix], at(b)["set"][prefix]
            rows.append({"t": t, "scale": round((one + (two - one) * k) * beat_gain(beats, t), 4)})
        out["set_lights"][prefix] = rows
    out["world"] = [dict({"t": t}, **at(w)["world"]) for t, w in times]
    for effect in out.get("vfx", []):
        part = BOLT_KINDS.get(effect.get("kind"))
        if not part:
            continue
        current = [e for e in line if e["t"] <= effect.get("from_s", 0.0) + 1e-6][-1]
        chosen = bolts["styles"][style or moods["moods"][current["mood"]]["bolts"]]
        effect["colour"] = list(chosen[part])
        if effect["kind"] in ("strike", "crawl", "burst"):
            effect["core_colour"] = list(chosen["core"])
    out["moods_line"] = line
    out["light_beats"] = beats
    return out


# ---- measuring -------------------------------------------------------------------------------------------

def judge_frame(measured, expect) -> list:
    """Faults of one frame: {face_luma, face_over_back, crushed, clipped, rgb: [r, g, b]}."""
    faults = []
    low, high = expect["face_luma"]
    if measured.get("face_luma") is None:
        faults.append("the face is not in the frame")
    else:
        if measured["face_luma"] < low:
            faults.append(f"the face is too dark ({measured['face_luma']:.3f}, wanted {low} or more)")
        if measured["face_luma"] > high:
            faults.append(f"the face is blown out ({measured['face_luma']:.3f}, wanted {high} or less)")
        if measured["face_over_back"] < expect["face_over_back"]:
            faults.append(f"the face does not stand out ({measured['face_over_back']:.2f}, wanted "
                          f"{expect['face_over_back']})")
    for key, words in (("crushed", "crushed black"), ("clipped", "blown white")):
        if measured[key] > expect[key]:
            faults.append(f"{measured[key]:.2f} of the picture is {words} (limit {expect[key]})")
    r, g, b = measured["rgb"]
    cast = expect["cast"]
    if (cast == "cool" and not b > r) or (cast == "warm" and not r > b) or (cast == "green" and not g >= max(r, b)):
        faults.append(f"the colour cast is not {cast} (red {r:.3f}, green {g:.3f}, blue {b:.3f})")
    return faults


def measure(picture, face_box) -> dict:
    """Numbers of a rendered frame. face_box: [x0, y0, x1, y1] as shares of the picture, y from the bottom."""
    import numpy as np
    from PIL import Image
    data = np.asarray(Image.open(picture).convert("RGB"), dtype=np.float32) / 255.0
    height, width = data.shape[:2]
    luma = data @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    out = {"crushed": float((luma < 0.015).mean()), "clipped": float((luma > 0.985).mean()),
           "rgb": [float(data[:, :, i].mean()) for i in range(3)], "face_luma": None, "face_over_back": None}
    if face_box:
        x0, y0, x1, y1 = face_box
        left, right = max(0, int(x0 * width)), min(width, int(x1 * width))
        top, bottom = max(0, int((1 - y1) * height)), min(height, int((1 - y0) * height))
        if right - left > 4 and bottom - top > 4:
            face = luma[top:bottom, left:right]
            grow_x, grow_y = (right - left), (bottom - top)
            around = luma[max(0, top - grow_y):min(height, bottom + grow_y),
                          max(0, left - grow_x):min(width, right + grow_x)]
            rest = float((around.sum() - face.sum()) / max(1, around.size - face.size))
            lit = float(np.percentile(face, 60))           # the lit part: hair and shadow must not pull it down
            out.update(face_luma=lit, face_over_back=lit / max(0.01, rest))
    return {k: (round(v, 4) if isinstance(v, float) else v) for k, v in out.items()}


def check_frames(spec, line) -> list:
    """(frame, mood) to measure: the middle of every stretch a mood holds."""
    seconds, fps = float(spec["seconds"]), spec["fps"]
    out = []
    for i, entry in enumerate(line):
        start = entry["t"] + (entry["ease_s"] if i else 0.0)      # the first mood is there from the start
        end = line[i + 1]["t"] if i + 1 < len(line) else seconds
        middle = (start + end) / 2.0
        out.append((min(takes.frame_count(spec), max(1, int(round(middle * fps)) + 1)), entry["mood"]))
    return out


def face_box(cam, points) -> list:
    """The face's box in the picture from its world points, or None when it is behind the camera or off the frame."""
    seen = [takes.project(cam, p) for p in points]
    if not seen or any(p is None for p in seen):
        return None
    box = [min(p[0] for p in seen), min(p[1] for p in seen), max(p[0] for p in seen), max(p[1] for p in seen)]
    if box[2] < 0.0 or box[0] > 1.0 or box[3] < 0.0 or box[1] > 1.0:
        return None
    return box


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.moodlight")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    a = sub.add_parser("apply")
    a.add_argument("--take", required=True)
    a.add_argument("--line", required=True)
    a.add_argument("--out", required=True, help="a new take file")
    a.add_argument("--beats", help="time:gain:rise:hold:fall, ...")
    a.add_argument("--bolts", help="one lightning style for the whole film")
    c = sub.add_parser("check", help="render a frame in each mood of a built take and measure it")
    c.add_argument("--take", required=True)
    c.add_argument("--report", required=True, help="a new .json under projects")
    c.add_argument("--preset", default="check", choices=("preview", "check", "final"))
    c.add_argument("--also", help="more frames to measure (face close-ups), such as 110,140")
    args = ap.parse_args(argv)
    try:
        moods = load("moods")
        if args.command == "list":
            for name, mood in moods["moods"].items():
                print(f"{name:<14} {mood['title']:<18} lightning {mood['bolts']:<14} {mood['use_for']}")
            return 0
        spec = json.loads(Path(args.take).read_text(encoding="utf-8"))
        if args.command == "apply":
            out = Path(args.out)
            if out.exists():
                raise MoodLightError(f"{out} exists: a lit take is a new version")
            lit = apply(spec, parse_line(args.line, moods), moods,
                        beats=parse_beats(args.beats) if args.beats else None, style=args.bolts)
            stem = out.stem.rsplit("_v", 1)
            if len(stem) == 2 and stem[1].isdigit():
                lit["version"] = int(stem[1])
            takes.validate(lit)
            out.write_text(json.dumps(lit, indent=2) + "\n", encoding="utf-8", newline="\n")
            print(json.dumps({"saved": str(out), "version": lit["version"]}))
            return 0
        line = spec.get("moods_line")
        if not line:
            raise MoodLightError("this take has no moods_line: light it with `apply` first")
        report_path = Path(args.report)
        if report_path.exists() or paths.projects_dir().resolve() not in report_path.resolve().parents:
            raise MoodLightError("--report is a new file under projects")
        places = takes.names(spec)
        built = json.loads(places["report"].read_text(encoding="utf-8"))
        if "face_points" not in built:
            raise MoodLightError("the build report has no face points: build the take again")
        wanted = check_frames(spec, line)
        close = set()                # extra frames are read for the face only: skin in a close-up decides no cast
        for frame in (int(v) for v in args.also.split(",")) if args.also else ():
            mood = [e for e in line if e["t"] <= (frame - 1) / spec["fps"] + 1e-6][-1]["mood"]
            wanted.append((frame, mood))
            close.add(frame)
        folder = places["frames"]("check" if args.preset == "final" else args.preset)
        missing = [f for f, _ in wanted if not (folder / f"frame_{f:04d}.jpg").is_file()]
        if missing:
            code = takes.main(["render", "--take", args.take, "--preset", args.preset, "--frames",
                               ",".join(str(f) for f in missing)])
            if code:
                raise MoodLightError("the frames could not be rendered")
        cam = takes.camera_path(spec)
        rows = []
        for frame, name in wanted:
            path = folder / f"frame_{frame:04d}.jpg"
            if not path.is_file():
                raise MoodLightError(f"no frame {path}")
            if spec.get("grade"):                # measure what the viewer sees: the picture after the grade
                graded = paths.repo_root() / "renders" / "_checks" / f"{report_path.stem}_{frame:04d}.png"
                path = grade.still(path, graded, spec["grade"])
            got = measure(path, face_box(cam[frame - 1], built["face_points"][frame - 1]))
            expect = moods["moods"][name]["expect"]
            faults = judge_frame(got, dict(expect, cast="any") if frame in close else expect)
            rows.append({"frame": frame, "mood": name, "measured": got, "faults": faults})
        result = {"schema": "bs.mood-check.v1", "take": args.take, "frames": rows,
                  "ok": all(not r["faults"] for r in rows)}
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    except (MoodLightError, takes.TakeError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
