"""Moods and behaviour for any character: a feeling becomes posture, movement, head, eye, mouth and brow motion.

Pure Python, tested without Blender. Three data kinds:

  data\\moods\\<id>.json       bs.mood.v1       how one feeling looks: posture offsets on the upper body, how fast and how
                                             big the base movement is, sway, tremble, looking around, blinking, mouth,
                                             brows, and which stage presets suit it
  data\\behaviours\\<id>.json  bs.behaviour.v1  one character's manner: its resting mood, how strongly it shows feelings,
                                             and which event makes it feel what, how fast and for how long
  a shot's mood plan          bs.mood-plan.v1   length, base clip, the behaviour, events and mood ranges

A plan may also send the eyes somewhere ("looks"), set the pupils bigger or smaller for a while ("pupils") and say
how bright the scene is ("light", 0 dark to 1 bright), which widens or narrows them.

`build` turns a plan and a base clip (bs.anim-clip.v1) into a new clip that apply_clip, apply_face and the foley tools
read unchanged, plus a face track (blink, mouth, brows) for bfs\\blender\\apply_mood.py.

Posture is written once per body part: arms and shoulders take rot_x_deg (negative = forward) and out_deg (away from the
body, mirrored for the two sides); spine, chest, neck and head take rot_x_deg (positive = bows forward), rot_y_deg and
rot_z_deg. Legs, hips and root are never posed: there is no foot solving, so the feet would leave the floor. Arm values
are meant for arms that hang at the sides: apply_mood first brings a rig's resting arms (an A-pose, say) down to
ARM_HANG_DEG and poses from there, so one mood looks the same on different rigs.

Tempo does not blend: a shot plays at the tempo of the mood that weighs most over the whole shot. Posture, face and
movement size blend frame by frame. Every number in the data files is a house choice, to be judged by eye.
"""

import json
import math
import random
from pathlib import Path

from . import clips, face

MOOD_SCHEMA = "bs.mood.v1"
BEHAVIOUR_SCHEMA = "bs.behaviour.v1"
PLAN_SCHEMA = "bs.mood-plan.v1"
FPS = 24
ARM_HANG_DEG = 8.0           # how far from straight down a relaxed arm hangs
CENTRE_PARTS = ("spine", "chest", "neck", "head")
SIDE_PARTS = ("shoulder", "upper_arm", "forearm", "hand")
GROUPS = {"arms": ("shoulder", "upper_arm", "forearm", "hand"), "legs": ("thigh", "shin", "foot"),
          "torso": ("hips", "spine", "chest", "neck", "head", "jaw", "root")}
AMPLITUDE_RANGE = {"arms": (0.0, 2.0), "legs": (0.6, 1.4), "torso": (0.0, 2.0), "bob": (0.0, 2.5)}
MOTION_RANGES = {"sway_deg": (0.0, 15.0), "sway_hz": (0.05, 3.0), "tremble_deg": (0.0, 6.0), "tremble_hz": (1.0, 8.0),
                 "look_deg": (0.0, 60.0), "look_period_s": (0.5, 20.0)}
FACE_RANGES = {"blinks_per_min": (0.0, 60.0), "lid": (0.0, 1.0), "mouth": (0.0, 1.0), "brow_raise": (-0.12, 0.2),
               "brow_inner_up_deg": (-40.0, 40.0), "glow": (0.0, 4.0),      # glow: times the glowing eyes' own strength
               "smile": (-1.0, 1.0),     # mouth corners: up 1, down -1
               "look_x": (-1.0, 1.0), "look_y": (-1.0, 1.0),     # resting gaze: -1 the character's right/down, 1 left/up
               "wander": (0.0, 1.0), "saccade_s": (0.2, 10.0),   # how far the eyes jump about, and how often
               "pupil": (0.4, 2.0)}                              # pupil size, 1 as built
EYE_DEFAULTS = {"look_x": 0.0, "look_y": 0.0, "wander": 0.15, "saccade_s": 2.0, "pupil": 1.0}
SACCADE_FRAMES = 3           # an eye jump takes about 0.125 s, as in voicelab.gaze
PUPIL_RANGE = (0.2, 2.5)     # the widest a shot may drive the pupils; moods stay inside FACE_RANGES
PUPIL_RAMP_S = 0.25          # how long a pupil change set in the plan takes
STAGE_KEYS = ("angle", "lighting_rig", "motion_style", "grade")
BLINK_SHAPE = (0.55, 1.0, 0.65, 0.3)          # about 0.04 s down, 0.04 s shut, 0.08 s up at 24 fps
TREMBLE_TARGETS = (("head", "rot_z_deg", 0.0), ("chest", "rot_x_deg", 1.9), ("hand.L", "rot_x_deg", 3.4),
                   ("hand.R", "rot_x_deg", 5.1))


class MoodError(ValueError):
    pass


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _within(v, lo, hi, what):
    if not _num(v) or not lo <= v <= hi:
        raise MoodError(f"{what} must be a number from {lo:g} to {hi:g}, got {v!r}")


def data_dir(kind) -> Path:
    return Path(__file__).resolve().parents[1] / "data" / kind


def validate_mood(m) -> dict:
    if not isinstance(m, dict) or m.get("schema") != MOOD_SCHEMA:
        raise MoodError(f"schema must be {MOOD_SCHEMA}")
    mid = m.get("id", "?")
    for key in ("id", "title", "feeling", "posture", "motion", "face", "basis"):
        if not m.get(key) and m.get(key) != {}:
            raise MoodError(f"{mid}: missing {key}")
    for part, channels in m["posture"].items():
        if part in CENTRE_PARTS:
            allowed = ("rot_x_deg", "rot_y_deg", "rot_z_deg")
        elif part in SIDE_PARTS:
            allowed = ("rot_x_deg", "out_deg")
        else:
            raise MoodError(f"{mid}: posture may pose {', '.join(CENTRE_PARTS + SIDE_PARTS)}, not {part!r} "
                            "(legs and hips would take the feet off the floor)")
        for channel, value in channels.items():
            if channel not in allowed:
                raise MoodError(f"{mid}: {part} takes {', '.join(allowed)}, not {channel}")
            _within(value, -90.0, 90.0, f"{mid}: {part}.{channel}")
    motion = m["motion"]
    _within(motion.get("tempo"), 0.4, 2.0, f"{mid}: motion.tempo")
    for group, value in motion.get("amplitude", {}).items():
        if group not in AMPLITUDE_RANGE:
            raise MoodError(f"{mid}: unknown amplitude group {group}")
        _within(value, *AMPLITUDE_RANGE[group], f"{mid}: amplitude.{group}")
    for key, value in motion.items():
        if key in ("tempo", "amplitude"):
            continue
        if key not in MOTION_RANGES:
            raise MoodError(f"{mid}: unknown motion value {key}")
        _within(value, *MOTION_RANGES[key], f"{mid}: motion.{key}")
    for pair in (("sway_deg", "sway_hz"), ("tremble_deg", "tremble_hz"), ("look_deg", "look_period_s")):
        if (pair[0] in motion) != (pair[1] in motion):
            raise MoodError(f"{mid}: give {pair[0]} and {pair[1]} together")
    for key, value in m["face"].items():
        if key not in FACE_RANGES:
            raise MoodError(f"{mid}: unknown face value {key}")
        _within(value, *FACE_RANGES[key], f"{mid}: face.{key}")
    if "blinks_per_min" not in m["face"]:
        raise MoodError(f"{mid}: face.blinks_per_min is needed")
    for key in m.get("stage", {}):
        if key not in STAGE_KEYS:
            raise MoodError(f"{mid}: stage takes {', '.join(STAGE_KEYS)}, not {key}")
    return m


def validate_behaviour(b, moods=None) -> dict:
    if not isinstance(b, dict) or b.get("schema") != BEHAVIOUR_SCHEMA:
        raise MoodError(f"schema must be {BEHAVIOUR_SCHEMA}")
    bid = b.get("id", "?")
    for key in ("id", "title", "default_mood", "expressiveness", "reactions", "basis"):
        if key not in b:
            raise MoodError(f"{bid}: missing {key}")
    _within(b["expressiveness"], 0.2, 1.5, f"{bid}: expressiveness")
    used = [b["default_mood"]]
    for event, r in b["reactions"].items():
        for key in ("mood", "strength", "attack_s", "hold_s", "fade_s"):
            if key not in r:
                raise MoodError(f"{bid}: reaction {event} is missing {key}")
        _within(r["strength"], 0.0, 1.0, f"{bid}: {event}.strength")
        _within(r["attack_s"], 0.04, 30.0, f"{bid}: {event}.attack_s")
        _within(r["hold_s"], 0.0, 600.0, f"{bid}: {event}.hold_s")
        _within(r["fade_s"], 0.04, 600.0, f"{bid}: {event}.fade_s")
        used.append(r["mood"])
    if moods is not None:
        for mood in used:
            if mood not in moods:
                raise MoodError(f"{bid}: there is no mood {mood!r}")
    return b


def load_moods(folder=None) -> dict:
    out = {}
    for path in sorted(Path(folder or data_dir("moods")).glob("*.json")):
        m = validate_mood(json.loads(path.read_text(encoding="utf-8")))
        if m["id"] != path.stem:
            raise MoodError(f"{path.name}: id {m['id']!r} must equal the file name")
        out[m["id"]] = m
    if not out:
        raise MoodError("no moods found")
    return out


def load_behaviour(bid, moods=None, folder=None) -> dict:
    path = Path(folder or data_dir("behaviours")) / f"{bid}.json"
    if not path.is_file():
        raise MoodError(f"no behaviour {bid!r} in data\\behaviours")
    return validate_behaviour(json.loads(path.read_text(encoding="utf-8")), moods)


def validate_plan(plan, moods, behaviour) -> dict:
    if not isinstance(plan, dict) or plan.get("schema") != PLAN_SCHEMA:
        raise MoodError(f"schema must be {PLAN_SCHEMA}")
    _within(plan.get("seconds"), 0.25, 600.0, "plan.seconds")
    for e in plan.get("events", []):
        if e.get("event") not in behaviour["reactions"]:
            raise MoodError(f"behaviour {behaviour['id']} has no reaction to {e.get('event')!r}; it knows "
                            f"{', '.join(sorted(behaviour['reactions']))}")
        _within(e.get("at_s"), 0.0, plan["seconds"], "event.at_s")
    for look in plan.get("looks", []):
        _within(look.get("at_s"), 0.0, plan["seconds"], "look.at_s")
        _within(look.get("x", 0.0), -1.0, 1.0, "look.x")
        _within(look.get("y", 0.0), -1.0, 1.0, "look.y")
        _within(look.get("hold_s", 1.0), 0.05, 600.0, "look.hold_s")
    if "light" in plan:
        _within(plan["light"], 0.0, 1.0, "plan.light")
    for p in plan.get("pupils", []):
        _within(p.get("at_s"), 0.0, plan["seconds"], "pupils.at_s")
        _within(p.get("size"), *PUPIL_RANGE, "pupils.size")
        _within(p.get("hold_s", 1.0), 0.05, 600.0, "pupils.hold_s")
        _within(p.get("change_s", PUPIL_RAMP_S), 0.04, 30.0, "pupils.change_s")
    for line in plan.get("speech", []):
        _within(line.get("at_s"), 0.0, plan["seconds"], "speech.at_s")
        if not isinstance(line.get("curve"), str) or not line["curve"].endswith(".json"):
            raise MoodError("speech.curve is the path of a mouth curve (.json) made by `python -m voicelab mouth`")
    for r in plan.get("ranges", []):
        if r.get("mood") not in moods:
            raise MoodError(f"there is no mood {r.get('mood')!r}; have {', '.join(sorted(moods))}")
        _within(r.get("from_s"), 0.0, plan["seconds"], "range.from_s")
        _within(r.get("to_s"), r["from_s"], plan["seconds"], "range.to_s")
        _within(r.get("strength", 1.0), 0.0, 1.0, "range.strength")
        _within(r.get("attack_s", 0.4), 0.0, 30.0, "range.attack_s")
        _within(r.get("fade_s", 0.4), 0.0, 30.0, "range.fade_s")
    return plan


def ease(x) -> float:
    """Smoothstep from 0 to 1."""
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def envelope(t, start, attack, hold, fade, strength) -> float:
    """How strong a feeling is at time t: rises over `attack`, holds, fades over `fade`."""
    if t < start:
        return 0.0
    since = t - start
    if since < attack:
        return strength * ease(since / attack)
    since -= attack
    if since <= hold:
        return strength
    since -= hold
    return strength * (1.0 - ease(since / fade)) if fade > 0 and since < fade else 0.0


def weights(plan, behaviour, t) -> dict:
    """{mood: weight} at time t, adding up to 1. What events and ranges leave free belongs to the resting mood."""
    found = {}
    for e in plan.get("events", []):
        r = behaviour["reactions"][e["event"]]
        w = envelope(t, e["at_s"], r["attack_s"], r["hold_s"], r["fade_s"], r["strength"])
        found[r["mood"]] = max(found.get(r["mood"], 0.0), w)
    for r in plan.get("ranges", []):
        attack = r.get("attack_s", 0.4)
        start = r["from_s"]
        # a range that begins the shot is already felt on its first frame
        if start <= 0.0:
            start, attack = -1.0, 1.0
        hold = max(0.0, r["to_s"] - start - attack)
        w = envelope(t, start, attack, hold, r.get("fade_s", 0.4), r.get("strength", 1.0))
        found[r["mood"]] = max(found.get(r["mood"], 0.0), w)
    found = {m: w for m, w in found.items() if w > 1e-6}
    total = sum(found.values())
    if total > 1.0:
        return {m: w / total for m, w in found.items()}
    rest = behaviour["default_mood"]
    found[rest] = found.get(rest, 0.0) + (1.0 - total)
    return {m: w for m, w in found.items() if w > 1e-6}


def part_of(bone) -> str:
    return bone.split(".")[0]


def group_of(bone) -> str:
    part = part_of(bone)
    for group, parts in GROUPS.items():
        if part in parts:
            return group
    raise MoodError(f"no group for bone {bone!r}")


def posture_values(mood) -> dict:
    """{(bone, channel): degrees} for both sides, from the once-written posture."""
    out = {}
    for part, channels in mood["posture"].items():
        for channel, value in channels.items():
            if part in CENTRE_PARTS:
                out[(part, channel)] = float(value)
                continue
            for side, mirror in ((".L", -1.0), (".R", 1.0)):
                if channel == "out_deg":          # rot_y: positive lifts the right arm outward, negative the left
                    out[(part + side, "rot_y_deg")] = mirror * float(value)
                else:
                    out[(part + side, channel)] = float(value)
    return out


def dominant(plan, behaviour, frames) -> str:
    totals = {}
    for f in range(frames + 1):
        for mood, w in weights(plan, behaviour, f / FPS).items():
            totals[mood] = totals.get(mood, 0.0) + w
    return max(totals, key=lambda m: (totals[m], m))


def base_sample(table, last, loop, t, bone, channel) -> float:
    """The base clip's value at clip time t (frames, may be a fraction)."""
    t = t % last if loop and last > 0 else min(t, last)
    lo = int(math.floor(t))
    hi = min(lo + 1, last)
    a = table[lo].get(bone, {}).get(channel, 0.0)
    b = table[hi].get(bone, {}).get(channel, 0.0)
    return a + (b - a) * (t - lo)


SPEECH_BLEND_S = 0.12        # how quickly the lips pass from the mood's mouth to the spoken line and back


def add_speech(track, lines) -> dict:
    """The face track with spoken lines on it: [(at_s, mouth curve)] with curves already read by
    bfs.curves.validate_mouth. While a line plays the lips follow its curve instead of the mood's resting mouth; the
    mood's smile or frown stays. Returns (track, report)."""
    frames = track["frames"]
    mouth, rnd, talking = list(track["mouth"]), [0.0] * frames, [0.0] * frames
    report = []
    for at_s, curve in lines:
        n, rate = len(curve["jaw_open"]), curve["fps"]
        length = n / rate
        for f in range(frames):
            t = f / FPS - at_s
            share = ease((t + SPEECH_BLEND_S) / SPEECH_BLEND_S) * (1.0 - ease((t - length) / SPEECH_BLEND_S))
            if share <= 0.0:
                continue
            pos = max(0.0, min(n - 1.0, t * rate))
            i, part = int(pos), pos - int(pos)
            j = min(i + 1, n - 1)
            inside = 0.0 <= t <= length
            jaw = curve["jaw_open"][i] * (1 - part) + curve["jaw_open"][j] * part if inside else 0.0
            round_ = curve["round"][i] * (1 - part) + curve["round"][j] * part if inside else 0.0
            mouth[f] = round(max(0.0, min(1.0, mouth[f] * (1 - share) + jaw * share)), 4)
            rnd[f] = round(max(rnd[f], min(1.0, round_ * share * min(1.0, jaw * 2.0))), 4)
            talking[f] = max(talking[f], share)
        over = at_s + length - (frames - 1) / FPS
        report.append({"at_s": at_s, "length_s": round(length, 3), "cut_off_s": round(max(0.0, over), 3)})
    return dict(track, mouth=mouth, round=rnd, talking=[round(v, 3) for v in talking]), report


def build(plan, base_clip, moods, behaviour, clip_id="mood-shot", speech=()) -> dict:
    """{"clip": bs.anim-clip.v1, "face": face track, "report": ...} for a plan. `speech` is [(at_s, mouth curve)] for
    the plan's spoken lines, already read."""
    validate_plan(plan, moods, behaviour)
    clips.validate_clip(base_clip)
    frames = int(round(plan["seconds"] * FPS))
    express = behaviour["expressiveness"]
    lead = dominant(plan, behaviour, frames)
    locked = bool(base_clip.get("locked"))          # a compiled walk: its pace and steps belong to the ground it covers
    tempo = 1.0 if locked else 1.0 + (moods[lead]["motion"]["tempo"] - 1.0) * express
    table = clips.per_frame_values(base_clip)
    last = clips.frame_count(base_clip)
    mix = [weights(plan, behaviour, f / FPS) for f in range(frames + 1)]
    used = sorted({m for row in mix for m in row})

    keys = {(b, c) for row in table.values() for b, chans in row.items() for c in chans}
    base_keys = set(keys)
    for mid in used:
        keys |= set(posture_values(moods[mid]))
        motion = moods[mid]["motion"]
        if motion.get("sway_deg"):
            keys.add(("chest", "rot_y_deg"))
        if motion.get("look_deg"):
            keys.add(("head", "rot_z_deg"))
        if motion.get("tremble_deg"):
            keys |= {(b, c) for b, c, _ in TREMBLE_TARGETS}
    postures = {mid: posture_values(moods[mid]) for mid in used}

    rows = []
    for f, row in enumerate(mix):
        t = f / FPS
        for bone, channel in sorted(keys):
            value = 0.0
            if (bone, channel) in base_keys:
                group = "bob" if bone == "hips" and channel.startswith("loc_") else group_of(bone)
                size = sum(w * moods[m]["motion"].get("amplitude", {}).get(group, 1.0) for m, w in row.items())
                size = 1.0 + (size - 1.0) * express
                if locked or bone == "root":      # a compiled animation is already authored: its moves keep their size
                    size = 1.0
                value = base_sample(table, last, base_clip["loop"], f * tempo, bone, channel) * max(0.0, size)
            for m, w in row.items():
                motion = moods[m]["motion"]
                value += w * express * postures[m].get((bone, channel), 0.0)
                if motion.get("sway_deg") and (bone, channel) == ("chest", "rot_y_deg"):
                    value += w * express * motion["sway_deg"] * math.sin(2 * math.pi * motion["sway_hz"] * t)
                if motion.get("look_deg") and (bone, channel) == ("head", "rot_z_deg"):
                    value += w * express * motion["look_deg"] * math.sin(2 * math.pi * t / motion["look_period_s"])
                if motion.get("tremble_deg"):
                    for t_bone, t_channel, phase in TREMBLE_TARGETS:
                        if (bone, channel) == (t_bone, t_channel):
                            value += w * express * motion["tremble_deg"] * math.sin(
                                2 * math.pi * motion["tremble_hz"] * t + phase)
            rows.append([f, bone, channel, round(value, 5)])

    clip = {"schema": clips.SCHEMA, "id": clip_id, "name": clip_id.replace("-", " "), "duration_s": frames / FPS,
            "fps": FPS, "loop": False, "bones_used": sorted({r[1] for r in rows}), "keyframes": rows,
            "minimal_movement": 1.0,
            "basis": f"generated by bfs.mood from clip {base_clip['id']}, behaviour {behaviour['id']}, moods "
                     f"{', '.join(used)}; house values"}
    clips.validate_clip(clip)
    track = face_track(plan, mix, moods, express)
    spoken = []
    if speech:
        track, spoken = add_speech(track, speech)
    report = {"frames": frames, "base": base_clip["id"], "behaviour": behaviour["id"], "moods": used,
              "dominant_mood": lead, "tempo": round(tempo, 4), "blinks": track["blinks"],
              "stage": moods[lead].get("stage", {}),
              "peak_weight": {m: round(max(row.get(m, 0.0) for row in mix), 3) for m in used},
              "speech": spoken}
    return {"clip": clip, "face": track, "report": report}


def eye_track(plan, mix, moods, express):
    """Per frame: look x and y (-1..1) and pupil size. The eyes rest where the mood looks, jump to new points around it
    as often and as far as the mood says (the same seed gives the same jumps), and go where a "look" in the plan sends
    them for as long as it holds."""
    rng = random.Random(int(plan.get("seed", 1)) * 7919 + 17)
    value = lambda row, key: sum(w * moods[m]["face"].get(key, EYE_DEFAULTS[key]) for m, w in row.items())
    target, start_from, since, phase, due = (0.0, 0.0), (0.0, 0.0), SACCADE_FRAMES, rng.uniform(0.3, 0.7), 1.0
    xs, ys, sizes = [], [], []
    for f, row in enumerate(mix):
        phase += 1.0 / FPS / value(row, "saccade_s")
        if phase >= due:
            angle, reach = rng.uniform(0.0, 2.0 * math.pi), rng.uniform(0.35, 1.0)
            start_from = _jump(start_from, target, since)
            target, since = (reach * math.cos(angle), 0.6 * reach * math.sin(angle)), 0
            phase, due = 0.0, rng.uniform(0.6, 1.4)
        where = _jump(start_from, target, since)
        since += 1
        wander = value(row, "wander") * min(1.0, express)
        x = value(row, "look_x") * express + wander * where[0]
        y = value(row, "look_y") * express + wander * where[1]
        t = f / FPS
        for look in plan.get("looks", []):
            begin, end = look["at_s"], look["at_s"] + look.get("hold_s", 1.0)
            ramp = SACCADE_FRAMES / FPS
            share = ease((t - begin) / ramp) * (1.0 - ease((t - end) / ramp))
            if share > 0.0:
                x += share * (look.get("x", 0.0) - x)
                y += share * (look.get("y", 0.0) - y)
        xs.append(round(max(-1.0, min(1.0, x)), 4))
        ys.append(round(max(-1.0, min(1.0, y)), 4))
        size = 1.0 + (value(row, "pupil") - 1.0) * express
        if "light" in plan:                       # the light reflex: wide in the dark, narrow in bright light
            size *= 1.3 - 0.6 * plan["light"]
        for p in plan.get("pupils", []):          # a size the shot asks for, eased in and out
            begin, ramp = p["at_s"], p.get("change_s", PUPIL_RAMP_S)
            end = begin + p.get("hold_s", 1.0)
            share = ease((t - begin) / ramp) * (1.0 - ease((t - end) / ramp))
            if share > 0.0:
                size += share * (p["size"] - size)
        sizes.append(round(max(PUPIL_RANGE[0], min(PUPIL_RANGE[1], size)), 4))
    return xs, ys, sizes


def _jump(start, target, since):
    """Where an eye jump from start to target has got to, `since` frames after it began."""
    k = ease(since / SACCADE_FRAMES)
    return start[0] + (target[0] - start[0]) * k, start[1] + (target[1] - start[1]) * k


def face_track(plan, mix, moods, express) -> dict:
    """Per frame: blink 0..1, mouth 0..1, brow raise (share of the head bone's length), inner-end tilt (degrees), eye
    glow, look x and y, and pupil size."""
    rng = random.Random(int(plan.get("seed", 1)))
    value = lambda row, key: sum(w * moods[m]["face"].get(key, 0.0) for m, w in row.items())
    blink = [value(row, "lid") * min(1.0, express) for row in mix]
    phase, due, starts = rng.uniform(0.35, 0.65), 1.0, []
    for f, row in enumerate(mix):
        phase += value(row, "blinks_per_min") / 60.0 / FPS
        if phase >= due:
            starts.append(f)
            phase, due = 0.0, rng.uniform(0.75, 1.25)
    for start in starts:
        for i, shut in enumerate(BLINK_SHAPE):
            if start + i < len(blink):
                blink[start + i] = max(blink[start + i], shut)
    clamp = lambda v, key: max(FACE_RANGES[key][0], min(FACE_RANGES[key][1], v))
    look_x, look_y, pupil = eye_track(plan, mix, moods, express)
    return {"fps": FPS, "frames": len(mix), "blinks": len(starts), "look_x": look_x, "look_y": look_y, "pupil": pupil,
            "blink": [round(min(1.0, v), 4) for v in blink],
            "mouth": [round(clamp(value(row, "mouth") * express, "mouth"), 4) for row in mix],
            "smile": [round(clamp(value(row, "smile") * express, "smile"), 4) for row in mix],
            "brow_raise": [round(clamp(value(row, "brow_raise") * express, "brow_raise"), 5) for row in mix],
            "brow_inner_up_deg": [round(clamp(value(row, "brow_inner_up_deg") * express, "brow_inner_up_deg"), 4)
                                  for row in mix],
            "glow": [round(clamp(1.0 + express * sum(w * (moods[m]["face"].get("glow", 1.0) - 1.0)
                                                     for m, w in row.items()), "glow"), 4) for row in mix]}


def hold(built, frames) -> dict:
    """Animate on twos (or threes): every pose and face value is held for `frames` frames, the cartoon way."""
    if not isinstance(frames, int) or not 1 <= frames <= 4:
        raise MoodError("hold is 1 to 4 frames")
    if frames == 1:
        return built
    clip = dict(built["clip"])
    table = {(f, b, c): v for f, b, c, v in clip["keyframes"]}
    clip["keyframes"] = [[f, b, c, table[(f - f % frames, b, c)]] for f, b, c, _ in clip["keyframes"]]
    track = {k: ([v[i - i % frames] for i in range(len(v))] if isinstance(v, list) else v) for k, v in built["face"].items()}
    clips.validate_clip(clip)
    return {"clip": clip, "face": track, "report": dict(built["report"], hold_frames=frames)}


def single(mood_id, seconds, behaviour_id="plain", seed=1) -> dict:
    """A plan that holds one mood for the whole shot."""
    return {"schema": PLAN_SCHEMA, "behaviour": behaviour_id, "seconds": seconds, "seed": seed,
            "ranges": [{"from_s": 0.0, "to_s": seconds, "mood": mood_id}]}


def measures(built) -> dict:
    """A few numbers that tell one mood's motion from another's."""
    clip, track = built["clip"], built["face"]
    series = {}
    for f, bone, channel, v in clip["keyframes"]:
        series.setdefault((bone, channel), []).append(v)
    mean = lambda key: round(sum(series.get(key, [0.0])) / len(series.get(key, [0.0])), 3)
    span = lambda key: round(max(series.get(key, [0.0])) - min(series.get(key, [0.0])), 3)
    avg = lambda values: round(sum(values) / len(values), 4)
    steps = [math.hypot(track["look_x"][i] - track["look_x"][i - 1], track["look_y"][i] - track["look_y"][i - 1])
             for i in range(1, len(track["look_x"]))]
    return {"eye_travel": round(sum(steps), 3), "look_x": avg(track["look_x"]), "look_y": avg(track["look_y"]),
            "pupil": avg(track["pupil"]),
            "head_pitch_deg": mean(("head", "rot_x_deg")), "chest_pitch_deg": mean(("chest", "rot_x_deg")),
            "arm_out_deg": mean(("upper_arm.R", "rot_y_deg")), "arm_swing_deg": span(("upper_arm.L", "rot_x_deg")),
            "forearm_bend_deg": mean(("forearm.L", "rot_x_deg")), "head_turn_span_deg": span(("head", "rot_z_deg")),
            "shake_deg": span(("hand.L", "rot_x_deg")), "tempo": built["report"]["tempo"], "blinks": track["blinks"],
            "lid_mean": avg(track["blink"]), "mouth": avg(track["mouth"]), "smile": avg(track["smile"]),
            "brow_raise": avg(track["brow_raise"]),
            "brow_tilt_deg": avg(track["brow_inner_up_deg"])}


# face.py is the owner of the blink timing numbers; this keeps the two from drifting apart silently
assert len(BLINK_SHAPE) >= int(round((face.BLINK_CLOSE_S) * FPS))
