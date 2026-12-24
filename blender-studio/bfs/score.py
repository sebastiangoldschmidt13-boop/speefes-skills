"""A composed score on sampled instruments plus sound effects on the action, from one cue file.

    python -m bfs.score render --cues <cues.json> --style <name> --out <projects\\...\\name.wav> [--seed N]
    python -m bfs.score check <wav> --cues <cues.json> [--json <projects\\...\\report.json>]
    python -m bfs.score styles
    python -m bfs.score picture <wav> --cues <cues.json> --out <renders\\_checks\\score_x\\name.png> [--ffmpeg]

A style (data\\score\\style-<name>.json) fixes one key, a chord loop per mood, a motif and the instruments. The notes
are written by rules from those (bass on chord roots, voiced chords, the motif in three forms), lightly humanised, and
played by FluidSynth with the GeneralUser GS SoundFont, one MIDI file per instrument. numpy mixes the stems with a
synthetic hall, adds the layered effects of bfs.score_sfx at their cue times, mutes everything older than a silence,
and masters to about -14 LUFS with a true peak under -1 dBTP. Beside the WAV go a report (.json) and the music and
effect stems. `check` measures a finished file: it can find faults, it cannot say whether the music is good.
Writes go under projects\\ or library\\ (pictures under renders\\_checks\\score_*), never over a file.
"""

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import ndimage, signal

from . import deliver, paths, saveguard, score_sfx

RATE = score_sfx.RATE
CUE_SCHEMA = "bs.cues.v1"
STYLE_SCHEMA = "bs.score-style.v1"
REPORT_SCHEMA = "bs.score-report.v1"
DATA = paths.CODE_ROOT / "data" / "score"
MOODS = ("tension", "drive", "silence", "impact", "aftermath")
SOUNDING = tuple(m for m in MOODS if m != "silence")
ROLES = ("chords", "bass", "ostinato", "motif", "drums", "roll", "stabs", "hit", "toll", "swell", "arp")
MOTIFS = ("hint", "drive", "close")
NOTE_PC = {"C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4, "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8,
           "Ab": 8, "A": 9, "A#": 10, "Bb": 10, "B": 11}
# root, third and fifth in semitones above the tonic of a minor key
CHORDS = {"i": (0, 3, 7), "bII": (1, 5, 8), "III": (3, 7, 10), "iv": (5, 8, 12), "v": (7, 10, 14), "V": (7, 11, 14),
          "VI": (8, 12, 15), "VII": (10, 14, 17)}
SCALES = {"minor": (0, 2, 3, 5, 7, 8, 10), "phrygian": (0, 1, 3, 5, 7, 8, 10)}
MIN_FREE_BYTES = 3 * 2 ** 30
LEAD_S = 1.0            # silence before bar one inside each MIDI file, so a slow attack can start early
TAIL_S = 3.0
FADE_S = 1.35
TARGET_LUFS = -14.0
CEILING_DBTP = -1.0
# how far the music steps back (dB) when an effect lands, so the effect is heard
DUCK_DB = {"lightning": -7.0, "sword-draw": -5.0, "grip": -6.0, "heartbeat": -4.0, "whoosh": -7.0, "cloth": -5.0,
           "footstep": -7.0, "charge": -2.0, "debris": -6.0, "sparks": -3.0}
TAILS = ("debris", "sparks")
HUMAN = {"chords": (9, 3), "bass": (5, 4), "ostinato": (5, 4), "motif": (10, 4), "arp": (9, 5),
         "drums": (3.5, 5), "roll": (5, 4), "stabs": (4, 4), "hit": (0, 0), "toll": (0, 0), "swell": (0, 0)}
QUIET_KINDS = ("heartbeat", "cloth", "embers", "wind")      # allowed inside a silence
LICENCE_NAME = "soundfont-licence_GeneralUser-GS.json"


class ScoreError(ValueError):
    pass


def audio_tools() -> Path:
    return Path(os.environ.get("BFS_AUDIO_TOOLS") or Path.home() / "dev" / "audio-tools")


def fluidsynth_exe() -> Path:
    return Path(os.environ.get("BFS_FLUIDSYNTH") or audio_tools() / "fluidsynth" / "bin" / "fluidsynth.exe")


def soundfont() -> Path:
    return Path(os.environ.get("BFS_SOUNDFONT") or audio_tools() / "soundfonts" / "GeneralUser-GS.sf2")


def db(value):
    return 10.0 ** (value / 20.0)


def rms_db(x):
    return 10.0 * math.log10(float(np.mean(np.square(x))) + 1e-20) if np.size(x) else -200.0


def count(seconds):
    return int(round(seconds * RATE))


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


# ------------------------------------------------------------------ cues and styles
def _number(obj, key, low, high, what, default=None):
    value = obj.get(key, default)
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not low <= value <= high:
        raise ScoreError(f"{what}: {key} is a number from {low} to {high}, not {value!r}")
    return float(value)


def validate_cues(d) -> dict:
    if not isinstance(d, dict) or d.get("schema") != CUE_SCHEMA:
        raise ScoreError(f"cues need schema {CUE_SCHEMA}")
    seconds = _number(d, "seconds", 2, 600, "cues")
    bpm = _number(d, "bpm", 40, 220, "cues")
    sections, last = [], 0.0
    if not isinstance(d.get("sections"), list) or not d["sections"]:
        raise ScoreError("cues need a list of sections")
    for i, s in enumerate(d["sections"]):
        if not isinstance(s, dict) or s.get("mood") not in MOODS:
            raise ScoreError(f"section {i}: mood is one of {', '.join(MOODS)}")
        a = _number(s, "from_s", 0, seconds, f"section {i}")
        b = _number(s, "to_s", 0, seconds, f"section {i}")
        if a < last - 1e-6 or b <= a + 0.05:
            raise ScoreError(f"section {i}: sections are in order, do not overlap and last more than 0.05 s")
        sections.append({"from_s": a, "to_s": b, "mood": s["mood"]})
        last = b
    if all(s["mood"] == "silence" for s in sections):
        raise ScoreError("cues need at least one section that is not silence")
    events = []
    if not isinstance(d.get("events", []), list):
        raise ScoreError("events is a list")
    for i, e in enumerate(d.get("events", [])):
        if not isinstance(e, dict) or e.get("kind") not in score_sfx.KINDS:
            raise ScoreError(f"event {i}: kind is one of {', '.join(score_sfx.KINDS)}")
        t = _number(e, "t", 0, seconds - 0.02, f"event {i}")
        events.append({"t": t, "kind": e["kind"],
                       "for_s": _number(e, "for_s", 0.03, seconds, f"event {i}", score_sfx.KINDS[e["kind"]]["for_s"]),
                       "intensity": _number(e, "intensity", 0, 1, f"event {i}", 0.7),
                       "pan": _number(e, "pan", -1, 1, f"event {i}", 0.0)})
    events.sort(key=lambda e: e["t"])
    return {"schema": CUE_SCHEMA, "seconds": seconds, "bpm": bpm, "sections": sections, "events": events,
            "title": str(d.get("title", ""))}


def load_cues(path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise ScoreError(f"no cue file {path}")
    return validate_cues(json.loads(path.read_text(encoding="utf-8")))


def validate_style(s) -> dict:
    if not isinstance(s, dict) or s.get("schema") != STYLE_SCHEMA:
        raise ScoreError(f"a style needs schema {STYLE_SCHEMA}")
    name = s.get("name", "")
    if not re.fullmatch(r"[a-z0-9-]+", str(name)):
        raise ScoreError("style name: lowercase letters, digits and dashes")
    if s.get("tonic") not in NOTE_PC or s.get("mode") not in SCALES:
        raise ScoreError(f"{name}: tonic is a note name, mode is one of {', '.join(SCALES)}")
    for mood in SOUNDING:
        h = s.get("harmony", {}).get(mood)
        if not h or not h.get("chords") or any(c not in CHORDS for c in h["chords"]):
            raise ScoreError(f"{name}: harmony.{mood}.chords uses {', '.join(CHORDS)}")
        if len(h.get("weights", [])) != len(h["chords"]) or min(h["weights"]) <= 0 or not h.get("beats", 0) > 0:
            raise ScoreError(f"{name}: harmony.{mood} needs one positive weight per chord and beats")
        if len(s.get("expression", {}).get(mood, [])) != 2 or mood not in s.get("section_db", {}):
            raise ScoreError(f"{name}: expression.{mood} (two values) and section_db.{mood} are needed")
    allowed = allowed_pitch_classes(s)
    for key in MOTIFS:
        notes = s.get("motif", {}).get(key)
        if not notes:
            raise ScoreError(f"{name}: motif.{key} is needed")
        for n in notes:
            if len(n) != 4 or not (0 <= n[1] < 1 and 0 < n[2] <= 1):
                raise ScoreError(f"{name}: motif notes are [chord slot, start 0..1, length 0..1, semitones]")
            if (NOTE_PC[s["tonic"]] + n[3]) % 12 not in allowed:
                raise ScoreError(f"{name}: motif.{key} leaves the key with {n}")
    ids = set()
    for part in s.get("parts") or [{}]:
        if not part.get("id") or part["id"] in ids:
            raise ScoreError(f"{name}: every part needs its own id")
        ids.add(part["id"])
        if not (0 <= part.get("program", -1) <= 127 and 0 <= part.get("bank", -1) <= 128):
            raise ScoreError(f"{name}/{part['id']}: bank and program")
        if not ({"level_db", "peak_db"} & set(part.get("mix", {}))):
            raise ScoreError(f"{name}/{part['id']}: mix needs level_db or peak_db")
        for mood, rules in part.get("play", {}).items():
            if mood not in SOUNDING or any(r.get("role") not in ROLES for r in rules):
                raise ScoreError(f"{name}/{part['id']}: play.{mood} uses the roles {', '.join(ROLES)}")
    return s


def style_paths():
    return {p.stem[len("style-"):]: p for p in sorted(DATA.glob("style-*.json"))}


def load_style(name) -> dict:
    have = style_paths()
    if name not in have:
        raise ScoreError(f"no style {name!r}; have {', '.join(have)}")
    return validate_style(json.loads(have[name].read_text(encoding="utf-8")))


# ------------------------------------------------------------------ theory and form
def chord_pitch_classes(style, symbol):
    return [(NOTE_PC[style["tonic"]] + step) % 12 for step in CHORDS[symbol]]


def allowed_pitch_classes(style):
    """The key's scale plus the tones of every chord the style uses (the major V adds the raised seventh)."""
    out = {(NOTE_PC[style["tonic"]] + step) % 12 for step in SCALES[style["mode"]]}
    for h in style["harmony"].values():
        for symbol in h["chords"]:
            out.update(chord_pitch_classes(style, symbol))
    return sorted(out)


def pin_time(cues, section):
    """Where a section's first note must land: an impact event's time for the hit, else the section start."""
    if section["mood"] == "impact":
        for e in cues["events"]:
            if e["kind"] == "impact" and section["from_s"] - 0.1 <= e["t"] < section["to_s"]:
                return e["t"]
    return section["from_s"]


def silences(cues):
    return [s for s in cues["sections"] if s["mood"] == "silence"]


def act_of(cues, t):
    """The stretch between silences that t belongs to (0 before the first silence)."""
    return sum(1 for s in silences(cues) if s["from_s"] <= t + 1e-6)


def act_end(cues, act):
    quiet = silences(cues)
    return quiet[act]["from_s"] if act < len(quiet) else cues["seconds"]


def harmony(cues, style) -> list:
    """Chord slots with times. A mood's loop is spread over its section by weight, changes snapped to half beats."""
    beat = 60.0 / cues["bpm"]
    slots = []
    for index, section in enumerate(cues["sections"]):
        if section["mood"] == "silence":
            continue
        plan = style["harmony"][section["mood"]]
        start, end = pin_time(cues, section), section["to_s"]
        length = end - start
        chords, weights = plan["chords"], plan["weights"]
        cycles = max(1, int(length / (len(chords) * plan["beats"] * beat) + 0.5))
        total = float(sum(weights))
        edges = [(start, chords[0])]
        for cycle in range(cycles):
            done = 0.0
            for k, chord in enumerate(chords):
                at = start + (cycle + done / total) / cycles * length
                done += weights[k]
                if cycle == 0 and k == 0:
                    continue
                snapped = start + round((at - start) / (beat / 2)) * (beat / 2)
                if snapped - edges[-1][0] >= beat * 0.49 and end - snapped >= beat * 0.4:
                    at = snapped
                if at - edges[-1][0] >= 0.2 and end - at >= 0.2:
                    edges.append((at, chord))
        for n, (at, chord) in enumerate(edges):
            until = edges[n + 1][0] if n + 1 < len(edges) else end
            slots.append({"from_s": round(at, 4), "to_s": round(until, 4), "chord": chord, "mood": section["mood"],
                          "section": index})
    return slots


def nearest(pc, target):
    low = target - ((target - pc) % 12)
    return low if target - low <= 6 else low + 12


def at_or_above(pc, low):
    return low + ((pc - low) % 12)


def _rule_notes(rule, style, section, slots, start, end, beat):
    """(start, duration, pitch, velocity) for one rule inside one section, before humanising."""
    role = rule["role"]
    vel = rule.get("vel", 80)
    if isinstance(vel, list):
        vel = vel[0]
    length = end - start
    out = []

    def slot_at(t):
        for s in slots:
            if t < s["to_s"] - 1e-6:
                return s
        return slots[-1]

    def named(note, t, low):
        if note in ("root", "fifth"):
            pcs = chord_pitch_classes(style, slot_at(t)["chord"])
            return at_or_above(pcs[0 if note == "root" else 2], low)
        return int(note)

    def tone(pcs, k, base):
        root = at_or_above(pcs[0], base)
        step = [0, (pcs[1] - pcs[0]) % 12, (pcs[2] - pcs[0]) % 12]
        return root + step[k % 3] + 12 * (k // 3)

    if role == "chords":
        held = {}
        for s in slots:
            pcs = chord_pitch_classes(style, s["chord"])
            for voice, (k, target) in enumerate(rule["voices"]):
                pitch = nearest(pcs[k], target)
                last = held.get(voice)
                if last is not None and out[last][2] == pitch:          # a common tone is held over, not struck again
                    out[last][1] = s["to_s"] - out[last][0] + 0.06
                else:
                    held[voice] = len(out)
                    out.append([s["from_s"], s["to_s"] - s["from_s"] + 0.06, pitch, vel])
    elif role == "bass":
        step = rule.get("step")
        for s in slots:
            root = at_or_above(chord_pitch_classes(style, s["chord"])[0], rule["base"])
            if step:
                k, t = 0, s["from_s"]
                while t < s["to_s"] - 0.03:
                    accent = rule.get("accent", [0])
                    out.append([t, step * beat * rule.get("len", 0.8), root, vel + accent[k % len(accent)]])
                    k, t = k + 1, t + step * beat
            else:
                for extra in [0] + rule.get("double", []):
                    out.append([s["from_s"], s["to_s"] - s["from_s"] + 0.04, root + extra, vel])
    elif role == "ostinato":
        step, k, t = rule["step"] * beat, 0, start
        while t < end - 0.03:
            pcs = chord_pitch_classes(style, slot_at(t + 1e-4)["chord"])
            figure, accent = rule["figure"], rule.get("accent", [0])
            rise = -10 + 18 * (t - start) / length
            out.append([t, step * rule.get("len", 0.6), tone(pcs, figure[k % len(figure)], rule["base"]),
                        vel + accent[k % len(accent)] + rise])
            k, t = k + 1, start + (k + 1) * step
    elif role == "motif":
        shape = style["motif"][rule["motif"]]
        span = max(n[0] for n in shape) + 1
        for cycle in range(0, len(slots), span):
            for slot_index, begin, size, semis in shape:
                if cycle + slot_index >= len(slots):
                    continue
                s = slots[cycle + slot_index]
                wide = s["to_s"] - s["from_s"]
                t = s["from_s"] + begin * wide
                out.append([t, size * wide + 0.03, rule["base"] + semis, vel + 6 * (t - start) / length])
    elif role == "drums":
        bar = rule["bar"] * beat
        fill = rule.get("fill", [])
        fill_from = end + min((f[0] for f in fill), default=0.0) * beat
        for k in range(int(math.ceil(length / bar))):
            for when, note, level in rule["hits"]:
                t = start + k * bar + when * beat
                if t < end - 0.05 and not (fill and t >= fill_from - 1e-6):
                    out.append([t, 0.35, named(note, t, rule.get("low", 36)), level])
        for when, note, level in fill:
            t = end + when * beat
            if t >= start:
                out.append([t, 0.3, named(note, t, rule.get("low", 36)), level])
    elif role == "roll":
        t = max(start, end - rule["beats"] * beat)
        first = t
        (r0, r1), (v0, v1) = rule["rate"], rule["vel"]
        while t < end - 0.03:
            frac = (t - first) / max(end - first, 1e-3)
            out.append([t, 0.25, named(rule["note"], t, rule.get("low", 36)), v0 + (v1 - v0) * frac])
            t += 1.0 / (r0 + (r1 - r0) * frac)
    elif role == "stabs":
        for s in slots:
            pcs = chord_pitch_classes(style, s["chord"])
            for k, target in rule["voices"]:
                out.append([s["from_s"], min(rule["beats"] * beat, s["to_s"] - s["from_s"]), nearest(pcs[k], target), vel])
    elif role == "hit":
        for note in rule["notes"]:
            out.append([start, rule.get("seconds", length), named(note, start, rule.get("low", 36)), vel])
    elif role == "toll":
        t = start + rule.get("at", 0.0) * length
        for note in rule["notes"]:
            out.append([t, end - t, int(note), vel])
    elif role == "swell":                                   # a reversed sample whose peak lands on the section end
        t = max(start, end - rule["peak_s"])
        out.append([t, end - t + 0.04, rule.get("note", 60), vel])
    elif role == "arp":
        step = rule["step"] * beat
        for s in slots:
            pcs = chord_pitch_classes(style, s["chord"])
            for k, which in enumerate(rule["figure"]):
                t = s["from_s"] + k * step
                if t < s["to_s"] - 0.05:
                    out.append([t, 1.1, tone(pcs, which, rule["base"]), vel])
    return out


def compose(cues, style, seed=None) -> dict:
    """Notes for every part, the chord slots and the pinned times. Same cues, style and seed give the same notes."""
    seed = style.get("seed", 1) if seed is None else seed
    beat = 60.0 / cues["bpm"]
    slots = harmony(cues, style)
    parts = {}
    for part in style["parts"]:
        rng = np.random.default_rng([seed, zlib.crc32(part["id"].encode())])
        notes = []
        for index, section in enumerate(cues["sections"]):
            own = [s for s in slots if s["section"] == index]
            if not own:
                continue
            start, end = own[0]["from_s"], section["to_s"]
            act = act_of(cues, start)
            for rule in part.get("play", {}).get(section["mood"], []):
                ms, spread = HUMAN[rule["role"]]
                for t, dur, pitch, vel in _rule_notes(rule, style, section, own, start, end, beat):
                    pinned = ms == 0 or (section["mood"] in ("drive", "impact") and abs(t - start) < 1e-6)
                    if not pinned:
                        t += float(np.clip(rng.normal(0.0, ms / 1000.0), -2 * ms / 1000.0, 2 * ms / 1000.0))
                        t = max(t, start)
                        vel += float(rng.normal(0.0, spread))
                    dur = min(dur, act_end(cues, act) - t)
                    if t < cues["seconds"] - 0.05 and dur >= 0.03:
                        notes.append({"start": round(t, 5), "dur": round(dur, 5), "pitch": int(min(127, max(0, pitch))),
                                      "vel": int(min(127, max(1, round(vel)))), "act": act, "pinned": pinned,
                                      "role": rule["role"], "mood": section["mood"]})
        notes.sort(key=lambda n: (n["pitch"], n["start"]))
        kept = []
        for n in notes:                                     # one channel cannot hold the same key twice
            if kept and kept[-1]["pitch"] == n["pitch"] and kept[-1]["start"] + kept[-1]["dur"] > n["start"] - 0.002:
                if n["start"] - kept[-1]["start"] < 0.03:
                    kept[-1]["vel"] = max(kept[-1]["vel"], n["vel"])
                    continue
                kept[-1]["dur"] = n["start"] - kept[-1]["start"] - 0.002
            kept.append(n)
        parts[part["id"]] = sorted(kept, key=lambda n: (n["start"], n["pitch"]))
    pins = [pin_time(cues, s) for s in cues["sections"] if s["mood"] in ("drive", "impact")]
    return {"parts": parts, "slots": slots, "pins": pins, "seed": seed}


# ------------------------------------------------------------------ MIDI and the sampler
def _varlen(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    return bytes(reversed(out))


def midi_file(events) -> bytes:
    """A one-track MIDI file from (seconds, order, message) events. One tick is one millisecond."""
    body = b"\x00\xff\x51\x03" + struct.pack(">I", 1_000_000)[1:]
    last = 0
    for tick, _, message in sorted((int(round(t * 1000)), order, m) for t, order, m in events):
        body += _varlen(tick - last) + message
        last = tick
    body += b"\x00\xff\x2f\x00"
    return b"MThd" + struct.pack(">IHHH", 6, 0, 1, 1000) + b"MTrk" + struct.pack(">I", len(body)) + body


def expression_at(cues, style, slots, t):
    """Channel expression (loudness of held notes): a ramp over each section with a small swell on every chord."""
    value = 100.0
    for section in cues["sections"]:
        if section["mood"] != "silence" and section["from_s"] - 0.1 <= t < section["to_s"]:
            a, b = style["expression"][section["mood"]]
            frac = min(1.0, max(0.0, (t - section["from_s"]) / (section["to_s"] - section["from_s"])))
            value = a + (b - a) * frac
    for s in slots:
        if s["from_s"] <= t < s["to_s"]:
            frac = (t - s["from_s"]) / (s["to_s"] - s["from_s"])
            value *= 0.87 + 0.13 * math.sin(math.pi * min(1.0, 0.12 + frac * 0.8))
    return int(min(127, max(1, round(value))))


def part_midi(part, notes, cues, style, slots) -> bytes:
    drums = bool(part.get("drums"))
    ch = 9 if drums else 0
    lead = part.get("lead_ms", 0) / 1000.0
    head = [] if drums else [bytes([0xB0 | ch, 0, part["bank"]]), bytes([0xB0 | ch, 32, 0])]
    head += [bytes([0xC0 | ch, part["program"]]), bytes([0xB0 | ch, 7, 110]), bytes([0xB0 | ch, 10, 64]),
             bytes([0xB0 | ch, 91, 0]), bytes([0xB0 | ch, 93, 0])]
    events = [(0.0, i, m) for i, m in enumerate(head)]
    first = min(n["start"] for n in notes)
    start_value = expression_at(cues, style, slots, first) if part.get("expressive") else 127
    events.append((0.0, 20, bytes([0xB0 | ch, 11, start_value])))
    for n in notes:
        on = LEAD_S + n["start"] - lead
        off = LEAD_S + n["start"] + n["dur"]
        events.append((on, 30, bytes([0x90 | ch, n["pitch"], n["vel"]])))
        events.append((max(off, on + 0.02), 10, bytes([0x80 | ch, n["pitch"], 0])))
    if part.get("expressive"):
        last = start_value
        for t in np.arange(max(0.0, first - lead), cues["seconds"], 0.04):
            value = expression_at(cues, style, slots, float(t))
            if value != last:
                events.append((LEAD_S + float(t), 25, bytes([0xB0 | ch, 11, value])))
                last = value
    events.append((LEAD_S + cues["seconds"] + TAIL_S, 40, bytes([0xB0 | ch, 123, 0])))
    return midi_file(events)


def play_midi(data, work, name, total):
    """Render MIDI bytes with FluidSynth and return `total` stereo samples from the end of the lead-in."""
    mid, wav = Path(work) / f"{name}.mid", Path(work) / f"{name}.wav"
    mid.write_bytes(data)
    done = subprocess.run([str(fluidsynth_exe()), "-ni", "-q", "-R", "0", "-C", "0", "-g", "0.4", "-r", str(RATE),
                           "-o", "synth.polyphony=512", "-O", "float", "-T", "wav", "-F", str(wav), str(soundfont()),
                           str(mid)], capture_output=True, text=True, errors="replace", timeout=180)
    if done.returncode or not wav.is_file():
        raise ScoreError(f"FluidSynth failed on {name}: {(done.stderr or done.stdout)[-400:]}")
    audio, rate = sf.read(str(wav), dtype="float64", always_2d=True)
    wav.unlink()
    mid.unlink()
    if rate != RATE:
        raise ScoreError(f"FluidSynth wrote {rate} Hz")
    out = np.zeros((total, 2))
    piece = audio[count(LEAD_S):count(LEAD_S) + total]
    out[:len(piece)] = piece
    return out


def sample_hit(work, bank, program, note, total=3.5, velocity=115):
    """One SoundFont note as an effect layer: trimmed to its onset and scaled to a peak of 1."""
    events = [(0.0, 0, bytes([0xB0, 0, bank])), (0.0, 1, bytes([0xC0, program])), (0.0, 2, bytes([0xB0, 91, 0])),
              (LEAD_S, 30, bytes([0x90, note, velocity])), (LEAD_S + total - 0.4, 10, bytes([0x80, note, 0])),
              (LEAD_S + total, 40, bytes([0xB0, 123, 0]))]
    audio = play_midi(midi_file(events), work, f"sample_{bank}_{program}_{note}", count(total))
    peak = float(np.max(np.abs(audio)))
    if peak <= 0:
        raise ScoreError(f"SoundFont preset {bank}:{program} is silent")
    first = int(np.argmax(np.abs(audio).max(axis=1) > peak * 0.04))
    return audio[first:] / peak


# ------------------------------------------------------------------ mix
def active_level_db(x):
    """RMS of the parts of a stem that sound (within 30 dB of its loudest 50 ms)."""
    size = count(0.05)
    power = np.array([np.mean(np.square(x[i:i + size])) for i in range(0, len(x) - size + 1, size)])
    if not len(power) or power.max() <= 0:
        return -200.0
    return 10.0 * math.log10(float(power[power > power.max() * 1e-3].mean()))


def channel_strip(x, mix):
    """High-pass, low-pass, width and balance of one instrument."""
    if mix.get("hp"):
        x = score_sfx.filt(x, "hp", mix["hp"])
    if mix.get("lp"):
        x = score_sfx.filt(x, "lp", mix["lp"])
    if mix.get("haas_ms"):                                   # a mono sample gets two slightly different sides
        d = count(mix["haas_ms"] / 1000.0)
        late = np.concatenate([np.zeros(d), x[:-d, 1]])
        x = np.stack([x[:, 0], 0.62 * x[:, 1] + 0.62 * late], axis=1)
    mid, side = (x[:, 0] + x[:, 1]) / 2, (x[:, 0] - x[:, 1]) / 2 * mix.get("width", 1.0)
    angle = (mix.get("pan", 0.0) + 1.0) * math.pi / 4.0
    return np.stack([(mid + side) * math.cos(angle), (mid - side) * math.sin(angle)], axis=1) * math.sqrt(2.0)


def hall(seconds, predelay_ms, damp_hz, rng):
    """A synthetic hall: early reflections, then decorrelated noise whose highs die faster than its lows."""
    n = count(seconds + predelay_ms / 1000.0)
    t = np.arange(n) / RATE
    out = np.zeros((n, 2))
    start = count(predelay_ms / 1000.0)
    for side in (0, 1):
        raw = rng.standard_normal(n)
        low = score_sfx.filt(raw, "lp", damp_hz) * np.exp(-6.9 * t / seconds)
        high = score_sfx.filt(raw, "hp", damp_hz) * np.exp(-6.9 * t / (seconds * 0.4))
        tail = (low + 0.6 * high) * np.clip(t / 0.045, 0.0, 1.0)
        tail = np.concatenate([np.zeros(start), tail])[:n]
        tail /= math.sqrt(float(np.sum(tail ** 2))) + 1e-12
        for k in range(9):
            at = count(0.009 + 0.0085 * k + rng.uniform(0.0, 0.006))
            if at < n:
                tail[at] += (0.34 * 0.82 ** k) * (1 if rng.random() < 0.5 else -1)
        out[:, side] = tail / (math.sqrt(float(np.sum(tail ** 2))) + 1e-12)
    return out


def reverberate(send, room):
    send = score_sfx.filt(send, "hp", 170)
    out = np.zeros_like(send)
    for side in (0, 1):
        feed = 0.8 * send[:, side] + 0.2 * send[:, 1 - side]
        out[:, side] = signal.fftconvolve(feed, room[:, side])[:len(send)]
    return out


def ramp(n, at_s, length_s, start, end):
    """A gain curve that is `start` before at_s, moves with a raised cosine over length_s and stays at `end`."""
    out = np.full(n, float(start))
    a, b = max(0, count(at_s)), min(n, count(at_s + length_s))
    if b > a:
        x = np.linspace(0.0, 1.0, b - a)
        out[a:b] = start + (end - start) * (0.5 - 0.5 * np.cos(math.pi * x))
    out[max(b, a):] = end
    return out


def act_gate(cues, act, n, opens=True):
    """Everything older than a silence is shut when the silence starts and stays shut; music of a later stretch opens
    on its first pinned note so no early attack leaks into the quiet."""
    gate = np.ones(n)
    quiet = silences(cues)
    for j, s in enumerate(quiet):
        if act <= j:
            gate *= ramp(n, s["from_s"] - 0.012, 0.085, 1.0, 0.0)
    if opens and act > 0:
        after = [x for x in cues["sections"] if x["mood"] != "silence" and x["from_s"] >= quiet[act - 1]["to_s"] - 1e-6]
        at = pin_time(cues, after[0]) if after else quiet[act - 1]["to_s"]
        gate *= ramp(n, at - 0.006, 0.005, 0.0, 1.0)
    return gate


def section_curve(cues, style, n):
    """The arc of the music: one gain per mood, changed in a few milliseconds at each border."""
    sounding = [s for s in cues["sections"] if s["mood"] != "silence"]
    out = np.full(n, db(style["section_db"][sounding[0]["mood"]]))
    for s in sounding[1:]:
        level = db(style["section_db"][s["mood"]])
        at = min(n, count(pin_time(cues, s)))
        before = max(0, at - count(0.012))
        if at > before:
            out[before:at] = np.linspace(out[before], level, at - before)
        out[at:] = level
    return out


def duck_curve(cues, n):
    out = np.ones(n)
    for e in cues["events"]:
        depth = DUCK_DB.get(e["kind"])
        if not depth:
            continue
        weight = 0.4 + 0.6 * e["intensity"]
        hold = 0.09
        if e["kind"] == "whoosh":
            hold = max(0.09, min(0.35, 0.65 * e["for_s"]))
        if e["kind"] in TAILS:                                # only a strong fall of stones or sparks gets room,
            weight = max(0.0, e["intensity"] - 0.5) * 2.0     # and for as long as it lasts
            hold = min(1.0, 0.65 * e["for_s"])
        if weight <= 0:
            continue
        low = db(depth * weight)
        # the music is already down before the effect starts, so the effect's own attack is what rises
        shape = ramp(n, e["t"] - 0.075, 0.05, 1.0, low) + ramp(n, e["t"] + hold, 0.34, 0.0, 1.0 - low)
        out = np.minimum(out, np.minimum(1.0, shape))
    return out


def mix_music(cues, style, stems, room, n):
    """stems: {part id: {act: samples}}. Returns the music bus."""
    mixes = {p["id"]: p["mix"] for p in style["parts"]}
    arc, duck = section_curve(cues, style, n), duck_curve(cues, n)
    acts = sorted({a for by_act in stems.values() for a in by_act})
    dry = {a: np.zeros((n, 2)) for a in acts}
    send = {a: np.zeros((n, 2)) for a in acts}
    for part_id, by_act in stems.items():
        mix = mixes[part_id]
        whole = sum(by_act.values())
        if "peak_db" in mix:
            peak = float(np.max(np.abs(whole)))
            gain = db(mix["peak_db"]) / peak if peak > 0 else 0.0
        else:
            level = active_level_db(whole)
            gain = db(mix["level_db"] - level) if level > -150 else 0.0
        for act, audio in by_act.items():
            x = channel_strip(audio * gain, mix) * arc[:, None]
            dry[act] += x
            send[act] += x * db(mix.get("send_db", -12.0))
    out = np.zeros((n, 2))
    for act in acts:
        wet = reverberate(send[act], room) * db(style["reverb"]["return_db"])
        out += (dry[act] + wet) * (act_gate(cues, act, n) * duck)[:, None]
    return out


def mix_effects(cues, style, room, samples, seed, n):
    """Returns the effect bus and, per event, how long after its cue time its first audible sample falls."""
    dry, send, onsets = {}, {}, []
    for index, e in enumerate(cues["events"]):
        rng = np.random.default_rng([seed, 7000 + index, zlib.crc32(e["kind"].encode())])
        audio = score_sfx.render(e["kind"], e["for_s"], e["intensity"], rng, e["pan"], samples)
        peak = float(np.max(np.abs(audio)))
        first = int(np.argmax(np.abs(audio).max(axis=1) > peak * 0.05))
        onsets.append(round(first / RATE * 1000.0, 2))
        act = act_of(cues, e["t"])
        if act not in dry:
            dry[act], send[act] = np.zeros((n, 2)), np.zeros((n, 2))
        score_sfx.put(dry[act], audio, e["t"])
        score_sfx.put(send[act], audio, e["t"], db(score_sfx.KINDS[e["kind"]]["send_db"]))
    out = np.zeros((n, 2))
    for act in dry:
        wet = reverberate(send[act], room)
        out += (dry[act] + wet) * act_gate(cues, act, n, opens=False)[:, None]
    return out, onsets


# ------------------------------------------------------------------ master
def loudness(path):
    """(integrated LUFS, true peak dBTP) as ffmpeg's EBU R128 meter reads them."""
    done = subprocess.run([deliver.FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-af",
                           "ebur128=peak=true:framelog=verbose", "-f", "null", "-"], capture_output=True, text=True,
                          errors="replace", timeout=180)
    text = done.stderr[done.stderr.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?inf|-?[\d.]+) LUFS", text)
    p = re.search(r"Peak:\s+(-?inf|-?[\d.]+) dBFS", text)
    if done.returncode or not i or not p:
        raise ScoreError(f"ffmpeg could not measure {path}: {done.stderr[-400:]}")
    return float(i.group(1)), float(p.group(1))


def measure_array(x, work, name="measure"):
    path = Path(work) / f"{name}.wav"
    sf.write(str(path), x, RATE, subtype="FLOAT")
    out = loudness(path)
    path.unlink()
    return out


def glue(x, threshold_db=-17.0, ratio=1.8, attack=0.025, release=0.25, knee=8.0):
    """A gentle bus compressor."""
    block = RATE // 1000
    power = ndimage.uniform_filter1d(np.mean(np.square(x), axis=1), size=count(0.015), mode="constant")
    level = 10.0 * np.log10(power[::block] + 1e-12)
    over = level - threshold_db
    slope = 1.0 - 1.0 / ratio
    want = np.where(over > knee / 2, over * slope,
                    np.where(over > -knee / 2, slope * np.square(over + knee / 2) / (2 * knee), 0.0))
    up, down = 1 - math.exp(-0.001 / attack), 1 - math.exp(-0.001 / release)
    got, now = [], 0.0
    for w in want.tolist():
        now += (w - now) * (up if w > now else down)
        got.append(now)
    reduction = np.interp(np.arange(len(x)), np.arange(len(got)) * block, got)
    return x * db(-reduction)[:, None]


def limit(x, ceiling_db, lookahead=0.004, release=0.09):
    """A look-ahead peak limiter that reads peaks four times oversampled."""
    ceiling = db(ceiling_db)
    up = signal.resample_poly(x, 4, 1, axis=0)
    peak = np.abs(up[:len(x) * 4]).max(axis=1).reshape(len(x), 4).max(axis=1)
    peak = np.maximum(peak, np.abs(x).max(axis=1))
    need = np.minimum(1.0, ceiling / np.maximum(peak, 1e-12))
    look = count(lookahead)
    held = ndimage.minimum_filter1d(need, size=2 * look + 1, mode="nearest")
    smooth = ndimage.uniform_filter1d(held, size=look + 1, mode="nearest")
    alpha = 1 - math.exp(-1.0 / (release * RATE))
    gain, now = [], 1.0
    for value in smooth.tolist():
        now = min(value, now + (1.0 - now) * alpha)
        gain.append(now)
    return x * np.array(gain)[:, None]


def end_fades(n):
    out = np.ones(n)
    first = min(n, count(0.004))
    out[:first] = np.linspace(0.0, 1.0, first)
    length = min(n // 3, count(FADE_S))
    still = min(length // 4, count(0.04))
    x = np.linspace(0.0, 1.0, length - still)
    out[n - length:n - still] *= (0.5 + 0.5 * np.cos(math.pi * x)) ** 1.3
    out[n - still:] = 0.0
    return out


def master(x, work, target=TARGET_LUFS, air_db=0.0):
    """High-pass, a little air, glue, one gain and the limiter, repeated until ffmpeg reads the target.
    Returns (audio, facts)."""
    sos = signal.butter(2, 28.0 / (RATE / 2), btype="high", output="sos")
    x = signal.sosfilt(sos, x, axis=0)
    if air_db:
        x = x + (db(air_db) - 1.0) * score_sfx.filt(x, "hp", 4800, order=1)
    first, _ = measure_array(x, work)
    if not math.isfinite(first):
        raise ScoreError("the mix is silent")
    pre = -18.0 - first
    body = glue(x * db(pre)) * end_fades(len(x))[:, None]
    base, _ = measure_array(body, work)
    gain, ceiling = target - base, -1.5
    for turn in range(1, 8):
        out = limit(body * db(gain), ceiling)
        lufs, peak = measure_array(out, work)
        if abs(lufs - target) <= 0.25 and peak <= CEILING_DBTP - 0.1:
            break
        gain += (target - lufs) * 1.1
        if peak > CEILING_DBTP - 0.1:
            ceiling -= peak - CEILING_DBTP + 0.3
    reduction = rms_db(body * db(gain)) - rms_db(out)
    return out, {"pre_gain_db": round(pre, 2), "gain_db": round(gain, 2), "ceiling_db": round(ceiling, 2),
                 "passes": turn, "lufs": lufs, "true_peak_dbtp": peak, "limiter_rms_loss_db": round(reduction, 2),
                 "static_gain": db(pre + gain)}


def write_pcm16(path, x, rng):
    dither = (rng.random(x.shape) - rng.random(x.shape)) / 32768.0
    data = np.clip(np.round((x + dither) * 32767.0), -32767, 32767).astype(np.int16)
    quiet = count(0.02)
    data[-quiet:] = 0
    sf.write(str(path), data, RATE, subtype="PCM_16")


# ------------------------------------------------------------------ render
def require_tools():
    for what, path in (("FluidSynth", fluidsynth_exe()), ("the SoundFont", soundfont()),
                       ("ffmpeg", Path(deliver.FFMPEG))):
        if not path.is_file():
            raise ScoreError(f"{what} is not at {path}; nothing is downloaded by this tool")


def licence_note():
    text_file = soundfont().with_name("GeneralUser-GS-LICENSE.txt")
    return {"soundfont": soundfont().name, "path": str(soundfont()), "sha256": sha256(soundfont()),
            "licence_file": str(text_file),
            "summary": "GeneralUser GS (License v2.0): free to use for music, private or commercial. Its author says "
                       "he cannot be 100 percent sure where every sample came from.",
            "licence_text": text_file.read_text(encoding="utf-8", errors="replace") if text_file.is_file()
            else "LICENCE FILE NOT FOUND beside the SoundFont",
            "player": "FluidSynth (LGPL 2.1 or later); the player is not part of the audio"}


def render(cues_path, style_name, out, seed=None, log=lambda text: None) -> dict:
    cues = load_cues(cues_path)
    style = load_style(style_name)
    out = Path(out)
    if out.suffix.lower() != ".wav":
        raise ScoreError("--out is a .wav")
    target = saveguard.check_write_path(out)
    report_path = saveguard.check_write_path(target.with_suffix(".json"))
    stem_paths = {k: saveguard.check_write_path(target.parent / "score_stems" / f"{target.stem}_{k}.wav")
                  for k in ("music", "sfx")}
    require_tools()
    probe = target.parent
    while not probe.exists():
        probe = probe.parent
    need = MIN_FREE_BYTES + int(cues["seconds"] * RATE * 4 * 3)
    if shutil.disk_usage(probe).free < need:
        raise ScoreError(f"less than {need / 2 ** 30:.2f} GB free: the floor is 3 GB; stop and report")
    arrangement = compose(cues, style, seed)
    seed = arrangement["seed"]
    seconds = cues["seconds"]
    n, total = count(seconds), count(seconds + TAIL_S)
    with tempfile.TemporaryDirectory(prefix="bfs-score-") as work:
        stems = {}
        for part in style["parts"]:
            notes = arrangement["parts"][part["id"]]
            for act in sorted({x["act"] for x in notes}):
                own = [x for x in notes if x["act"] == act]
                midi = part_midi(part, own, cues, style, arrangement["slots"])
                stems.setdefault(part["id"], {})[act] = play_midi(midi, work, f"{part['id']}_{act}", total)
        log(f"played {len(stems)} instruments")
        samples = {"thunder": sample_hit(work, 2, 122, 48), "bassdrum": sample_hit(work, 8, 116, 36),
                   "taiko": sample_hit(work, 0, 116, 43)}
        room = hall(style["reverb"]["seconds"], style["reverb"]["predelay_ms"], style["reverb"]["damp_hz"],
                    np.random.default_rng([seed, 99]))
        music = mix_music(cues, style, stems, room, total)[:n] * db(style.get("music_db", 0.0))
        effects, onsets = mix_effects(cues, style, room, samples, seed, total)
        effects = effects[:n] * db(style.get("sfx_db", 0.0))
        log("mixed; mastering")
        final, facts = master(music + effects, work, air_db=style.get("air_db", 0.0))
    saveguard.prepare_write(target)
    saveguard.prepare_write(stem_paths["music"])
    rng = np.random.default_rng([seed, 3])
    write_pcm16(target, final, rng)
    fades = end_fades(n)[:, None]
    gain = facts.pop("static_gain")
    stem_gain = {}
    for key, audio in (("music", music), ("sfx", effects)):
        y = audio * gain * fades
        peak = float(np.max(np.abs(y)))
        scale = min(1.0, 0.98 / peak) if peak > 0 else 1.0
        stem_gain[key] = round(20 * math.log10(scale), 2)
        write_pcm16(stem_paths[key], y * scale, rng)
    note = licence_note()
    report = {
        "schema": REPORT_SCHEMA, "title": cues["title"], "style": style["name"], "style_title": style["title"],
        "key": f"{style['tonic']} {style['mode']}", "bpm": cues["bpm"], "seconds": seconds, "seed": seed,
        "cues": str(Path(cues_path)), "cues_sha256": sha256(cues_path),
        "wav": target.name, "wav_sha256": sha256(target),
        "stems": {k: f"score_stems/{p.name}" for k, p in stem_paths.items()},
        "stem_gain_db": stem_gain,
        "stem_note": "stems carry the master's static gain and end fade, not its compressor or limiter",
        "harmony": [{k: s[k] for k in ("from_s", "to_s", "chord", "mood")} for s in arrangement["slots"]],
        "pins_s": arrangement["pins"], "allowed_pitch_classes": allowed_pitch_classes(style),
        "parts": [{"id": p["id"], "preset": f"{p['bank']}:{p['program']}",
                   "notes": len(arrangement["parts"][p["id"]])} for p in style["parts"]],
        "events": [dict(e, onset_ms=ms) for e, ms in zip(cues["events"], onsets)],
        "master": facts, "soundfont": note,
        "heard": "Nobody has listened to this file. It was checked by measurement only.",
    }
    report_path.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    shared = target.parent / LICENCE_NAME
    if not shared.exists():
        saveguard.prepare_write(shared).write_text(json.dumps(note, indent=1) + "\n", encoding="utf-8")
    return {"out": str(target), "report": str(report_path), "stems": {k: str(p) for k, p in stem_paths.items()},
            "style": style["name"], "key": report["key"], "seconds": seconds, "master": facts,
            "notes": sum(p["notes"] for p in report["parts"]), "instruments": len(report["parts"])}


# ------------------------------------------------------------------ check
def onset(mono, t, band, others=()):
    """How sharply the level in a band rises at t. Returns (rise of the best peak within 20 ms, its offset, best rise
    elsewhere within 120 ms that no other event explains, that offset). Rises are dB of the next 25 ms over the 42 ms
    before. Only a peak of the rise counts near t: a curve still climbing at the edge of the window is not an onset."""
    a = count(t) - count(0.4)
    piece = np.zeros(count(0.85))
    lo, hi = max(0, a), min(len(mono), a + len(piece))
    piece[lo - a:hi - a] = mono[lo:hi]
    piece = score_sfx.filt(piece, "bp", band)
    total = np.concatenate([[0.0], np.cumsum(piece ** 2)])
    offsets = np.arange(-0.12, 0.1201, 0.001)
    at = np.array([count(t + o) - a for o in offsets])

    def mean(i, j):
        return np.maximum(total[j] - total[i], 0.0) / np.maximum(j - i, 1)

    post = mean(at, at + count(0.025))
    pre = mean(at - count(0.045), at - count(0.003))
    rise = 10 * np.log10((post + 1e-8) / (pre + 1e-8))
    rise[(post < 10 ** -6.5) | (at + count(0.025) > hi - a)] = -99.0
    near = np.abs(offsets) <= 0.0205
    far = ~near
    for other in others:
        if abs(other - t) > 0.021:
            far &= np.abs(offsets - (other - t)) > 0.035
    peaks = np.zeros(len(rise), dtype=bool)
    peaks[1:-1] = (rise[1:-1] >= rise[:-2]) & (rise[1:-1] >= rise[2:])
    inside = near & peaks
    i = int(np.argmax(np.where(inside, rise, -999)))
    j = int(np.argmax(np.where(far, rise, -999))) if far.any() else i
    return (float(rise[i]) if inside.any() else -99.0, float(offsets[i]) if inside.any() else 0.0,
            float(rise[j]) if far.any() else -99.0, float(offsets[j]))


def _lands(result):
    near, _, far, _ = result
    return near >= 3.0 and far - near <= 6.0


def _loudness_of_event(e):
    return score_sfx.gain_db(e["kind"], e["intensity"])


def check_events(mix, stem, cues, faults, warnings):
    hits = [e for e in cues["events"] if score_sfx.KINDS[e["kind"]]["shape"] == "hit"]
    times = [e["t"] for e in hits]
    rows, in_mix = [], 0
    for e in cues["events"]:
        spec = score_sfx.KINDS[e["kind"]]
        row = {"t": e["t"], "kind": e["kind"]}
        name = f"{e['kind']} at {e['t']:.3f} s"
        if spec["shape"] == "hit":
            m = onset(mix, e["t"], spec["band"], times)
            s = onset(stem, e["t"], spec["band"], times) if stem is not None else None
            row.update(mix_rise_db=round(m[0], 1), mix_offset_ms=round(m[1] * 1000))
            if s:
                row.update(stem_rise_db=round(s[0], 1), stem_offset_ms=round(s[1] * 1000))
            in_mix += _lands(m)
            masked = any(f is not e and -0.45 <= f["t"] - e["t"] <= 0.001
                         and _loudness_of_event(f) >= _loudness_of_event(e) - 3.0 for f in hits)
            best = s if s else m
            seen = max(best[0], -99.0)
            elsewhere = f"strongest nearby {best[2]:.1f} dB at {best[3] * 1000:+.0f} ms"
            if _lands(best):
                row["status"] = "ok" if _lands(m) else "ok-stem-only"
                if not _lands(m):
                    warnings.append(f"{name}: lands in the effect stem but shows no onset in the mix")
            elif masked:
                row["status"] = "covered"
                warnings.append(f"{name}: under a louder event, its onset cannot be measured")
            elif s is None and not (seen < 3.0 and best[2] >= 12.0):
                row["status"] = "unconfirmed"     # without the effect stem, covered and missing look the same
                warnings.append(f"{name}: no clear onset in the mix; without the effect stem this cannot be settled")
            else:
                row["status"] = "FAULT"
                row.update(strongest_elsewhere_ms=round(best[3] * 1000), strongest_elsewhere_db=round(best[2], 1))
                rose = "no peak" if seen <= -99 else f"rise {seen:.1f} dB"
                faults.append(f"{name}: no energy onset within 20 ms ({rose}; {elsewhere})")
        else:
            source = stem if stem is not None else mix
            piece = score_sfx.filt(source[count(e["t"]):count(min(cues["seconds"], e["t"] + e["for_s"]))], "bp",
                                   spec["band"])
            quarter = len(piece) // 4
            if spec["shape"] == "swell":                    # measured from the quietest of the first two quarters,
                gain = rms_db(piece[-quarter:]) - min(       # so the tail of an earlier hit does not hide a rise
                    rms_db(piece[:quarter]), rms_db(piece[quarter:2 * quarter]))
                row.update(swell_db=round(gain, 1), status="ok" if gain >= 6 else "FAULT" if stem is not None
                           else "unchecked")
                if gain < 6:
                    (faults if stem is not None else warnings).append(f"{name}: does not swell ({gain:.1f} dB)")
            elif stem is not None:
                level = rms_db(piece)
                row.update(level_db=round(level, 1), status="ok" if level >= -65 else "FAULT")
                if level < -65:
                    faults.append(f"{name}: not present ({level:.0f} dBFS in the effect stem)")
            else:
                row["status"] = "unchecked"
                warnings.append(f"{name}: a continuous sound cannot be picked out of the mix without its stem")
        rows.append(row)
    if hits and in_mix < 0.6 * len(hits):
        faults.append(f"only {in_mix} of {len(hits)} events show an onset in the mix: effects are buried or off time")
    return rows, in_mix, len(hits)


def check_silence(mix, cues, faults, warnings):
    sounding = [rms_db(mix[count(s["from_s"]):count(s["to_s"])]) for s in cues["sections"] if s["mood"] != "silence"]
    loud = max(sounding) if sounding else -200.0
    rows = []
    for s in silences(cues):
        a, b = s["from_s"], s["to_s"]
        until = min([e["t"] for e in cues["events"] if a <= e["t"] < b and e["kind"] not in QUIET_KINDS] or [b])
        lo, hi = a + 0.12, until - 0.004
        row = {"from_s": a, "to_s": b, "judged_to_s": round(hi, 3)}
        if hi - lo < 0.1:
            warnings.append(f"silence at {a} s: too short to judge ({max(0.0, hi - lo):.2f} s)")
            rows.append(row)
            continue
        keep = np.zeros(len(mix), dtype=bool)
        keep[count(lo):count(hi)] = True
        row["level_db"] = round(rms_db(mix[keep]), 1)
        row["below_loudest_section_db"] = round(loud - row["level_db"], 1)
        if row["level_db"] > loud - 15:
            faults.append(f"silence at {a} s is not near silence: only {loud - row['level_db']:.1f} dB under the "
                          f"loudest section (15 needed)")
        for e in cues["events"]:                              # a bed inside the quiet counts: it has to be quiet too
            if a - 0.05 <= e["t"] <= b and score_sfx.KINDS[e["kind"]]["shape"] != "bed":
                keep[count(max(0, e["t"] - 0.01)):count(e["t"] + min(e["for_s"], 0.4))] = False
        if keep.sum() >= count(0.04):
            row["between_events_db"] = round(rms_db(mix[keep]), 1)
            if row["between_events_db"] > -42:
                faults.append(f"silence at {a} s: {row['between_events_db']} dBFS between its events (-42 or less)")
        else:
            warnings.append(f"silence at {a} s: no gap between its events to measure")
        after = [e["t"] for e in cues["events"] if e["kind"] == "impact" and a <= e["t"] < b + 0.6]
        if after and until < after[0]:                      # what leads into the hit must stay well under it
            row["pickup_under_hit_db"] = round(rms_db(mix[count(after[0]):count(after[0] + 0.15)])
                                               - rms_db(mix[count(until):count(after[0])]), 1)
            if row["pickup_under_hit_db"] < 6:
                warnings.append(f"silence at {a} s: the sound leading into the hit at {after[0]} s is only "
                                f"{row['pickup_under_hit_db']} dB under it")
        rows.append(row)
    return rows


def audibility(rows, cues, stems, gains):
    """How far each effect stands over the music in its own band: (effect stem) minus (music stem), in the first
    150 ms and in its best 150 ms. A margin, not a verdict: hearing also depends on timbre and masking."""
    scale = {k: gains.get(k, 0.0) for k in ("music", "sfx")}      # undo the per-stem headroom scaling
    cache = {}
    for row in rows:
        spec = score_sfx.KINDS[row["kind"]]
        e = next(x for x in cues["events"] if x["kind"] == row["kind"] and x["t"] == row["t"])
        stop = min(cues["seconds"], e["t"] + max(0.15, min(e["for_s"], 1.5)))
        key = spec["band"]
        if key not in cache:
            cache[key] = {k: score_sfx.filt(stems[k], "bp", key) for k in ("music", "sfx")}
        margins = []
        t = e["t"]
        while t + 0.15 <= stop + 1e-6:
            a, b = count(t), count(t + 0.15)
            effect = rms_db(cache[key]["sfx"][a:b]) - scale["sfx"]
            music = max(rms_db(cache[key]["music"][a:b]) - scale["music"], -90.0)
            margins.append(effect - music)
            t += 0.05
        if margins:
            row["over_music_db"] = round(margins[0], 1)
            row["best_over_music_db"] = round(max(margins), 1)


def spectrum(mix, cues):
    size, hop = 4096, 2048
    window = np.hanning(size)
    f = np.fft.rfftfreq(size, 1.0 / RATE)
    total = np.zeros(len(f))
    flat = []
    band = (f >= 200) & (f <= 4000)
    for i in range(0, len(mix) - size + 1, hop):
        frame = mix[i:i + size]
        power = np.abs(np.fft.rfft(frame * window)) ** 2
        total += power
        if rms_db(frame) > -45:
            p = power[band] + 1e-20
            flat.append(math.exp(float(np.mean(np.log(p)))) / float(np.mean(p)))
    whole = total.sum() + 1e-20
    blocks, live = 0, 0
    step = count(0.1)
    for i in range(0, len(mix) - count(0.3), step):
        t = i / RATE
        if any(s["from_s"] - 0.1 < t < s["to_s"] for s in silences(cues)):
            continue
        blocks += 1
        live += rms_db(mix[i:i + step]) > -50
    return {"centroid_hz": round(float((total * f).sum() / whole)),
            "below_120_hz": round(float(total[f < 120].sum() / whole), 3),
            "from_150_to_5000_hz": round(float(total[(f >= 150) & (f <= 5000)].sum() / whole), 3),
            "above_2000_hz": round(float(total[f > 2000].sum() / whole), 4),
            "above_6000_hz": round(float(total[f > 6000].sum() / whole), 4),
            "flatness": round(float(np.median(flat)), 3) if flat else 1.0,
            "continuity": round(live / blocks, 3) if blocks else 0.0}


def share_in_key(mix, allowed):
    """Of the strongest spectral peaks from 80 to 1200 Hz, the share of their power that sits on a note of the key."""
    size, hop = 16384, 8192
    window = np.hanning(size)
    inside = whole = 0.0
    low, high = int(80 * size / RATE), int(1200 * size / RATE)
    for i in range(0, len(mix) - size + 1, hop):
        mag = np.abs(np.fft.rfft(mix[i:i + size] * window))[:high + 2]
        floor = mag[low:high].max() * 0.12
        for k in range(low, high):
            if mag[k] > floor and mag[k] >= mag[k - 1] and mag[k] > mag[k + 1] and mag[k] > 1e-3:
                a, b, c = np.log(mag[k - 1:k + 2] + 1e-12)
                shift = 0.5 * (a - c) / (a - 2 * b + c) if (a - 2 * b + c) else 0.0
                note = 69 + 12 * math.log2((k + shift) * RATE / size / 440.0)
                power = mag[k] ** 2
                whole += power
                if abs(note - round(note)) < 0.4 and round(note) % 12 in allowed:
                    inside += power
    return inside / whole if whole else 0.0


def matching_report(wav):
    path = Path(wav).with_suffix(".json")
    if not path.is_file():
        return None
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if d.get("schema") == REPORT_SCHEMA and d.get("wav_sha256") == sha256(wav):
            return d
    except (OSError, ValueError):
        return None
    return None


def check(wav, cues) -> dict:
    wav = Path(wav)
    if not wav.is_file():
        raise ScoreError(f"no file {wav}")
    audio, rate = sf.read(str(wav), dtype="float64", always_2d=True)
    faults, warnings = [], []
    result = {"file": str(wav), "rate": rate, "channels": audio.shape[1],
              "seconds": round(len(audio) / rate, 3), "faults": faults, "warnings": warnings}
    if rate != RATE:
        faults.append(f"sample rate {rate} Hz, not {RATE}")
        return result
    if audio.shape[1] != 2:
        faults.append(f"{audio.shape[1]} channel(s), not stereo")
        audio = np.repeat(audio[:, :1], 2, axis=1)
    if abs(len(audio) / RATE - cues["seconds"]) > 0.05:
        faults.append(f"length {len(audio) / RATE:.3f} s, the cues say {cues['seconds']} s")
    left, right = audio[:, 0], audio[:, 1]
    mix = (left + right) / 2
    side = (left - right) / 2
    lufs, peak = loudness(wav)
    result["lufs"], result["true_peak_dbtp"] = lufs, peak
    if not abs(lufs - TARGET_LUFS) <= 1.0:
        faults.append(f"loudness {lufs} LUFS, wanted {TARGET_LUFS} within 1")
    if peak > CEILING_DBTP:
        faults.append(f"true peak {peak} dBTP, over {CEILING_DBTP}")
    clipped = int(np.sum(np.abs(audio) >= 0.9999))
    result["clipped_samples"] = clipped
    if clipped:
        faults.append(f"{clipped} samples at full scale (clipping)")
    result["dc_offset"] = round(float(np.max(np.abs(audio.mean(axis=0)))), 5)
    if result["dc_offset"] > 0.005:
        faults.append(f"DC offset {result['dc_offset']}")
    denom = math.sqrt(float(np.sum(left ** 2) * np.sum(right ** 2))) + 1e-20
    result["stereo"] = {"side_to_mid_db": round(rms_db(side) - rms_db(mix), 1),
                        "correlation": round(float(np.sum(left * right)) / denom, 3),
                        "left_minus_right_db": round(rms_db(left) - rms_db(right), 2)}
    if result["stereo"]["side_to_mid_db"] < -24:
        faults.append(f"mono or nearly mono: sides {result['stereo']['side_to_mid_db']} dB under the middle")
    if result["stereo"]["correlation"] < 0:
        faults.append("the channels are out of phase")
    if abs(result["stereo"]["left_minus_right_db"]) > 3:
        faults.append(f"left and right differ by {result['stereo']['left_minus_right_db']} dB")
    report = matching_report(wav)
    stems = {}
    if report:
        for key, rel in report.get("stems", {}).items():
            path = wav.parent / rel
            if path.is_file():
                data, r = sf.read(str(path), dtype="float64", always_2d=True)
                if r == RATE:
                    stems[key] = data.mean(axis=1)
    else:
        warnings.append("no render report matches this file: events are checked in the mix only, key not checked")
    result["stems_used"] = sorted(stems)
    if report:                                              # the cues must be the ones this file was made from
        placed = report.get("events", [])
        moved = [e for e in cues["events"]
                 if not any(p["kind"] == e["kind"] and abs(p["t"] - e["t"]) <= 0.02 for p in placed)]
        for e in moved:
            faults.append(f"{e['kind']} at {e['t']:.3f} s is not where this file was rendered (changed cues or a "
                          f"stale render)")
    result["silence"] = check_silence(mix, cues, faults, warnings)
    result["events"], result["events_in_mix"], result["hit_events"] = check_events(
        mix, stems.get("sfx"), cues, faults, warnings)
    for row in result["events"] if report else []:          # the renderer's own measure of each effect alone
        for p in report.get("events", []):
            if p["kind"] == row["kind"] and abs(p["t"] - row["t"]) <= 0.02:
                row["alone_onset_ms"] = p.get("onset_ms")
                if score_sfx.KINDS[row["kind"]]["shape"] == "hit" and p.get("onset_ms", 0) > 20:
                    faults.append(f"{row['kind']} at {row['t']:.3f} s starts {p['onset_ms']} ms late on its own")
    if "music" in stems and "sfx" in stems:
        audibility(result["events"], cues, stems, report.get("stem_gain_db", {}))
        for row in result["events"]:
            if row.get("best_over_music_db", 0.0) < -6:
                warnings.append(f"{row['kind']} at {row['t']:.3f} s: likely buried, {row['best_over_music_db']} dB "
                                f"against the music in its own band")
    result["drops"] = []
    for s in cues["sections"]:
        if s["mood"] == "drive" and s["from_s"] > 0.2:
            r = onset(mix, s["from_s"], (40, 11000))
            result["drops"].append({"t": s["from_s"], "rise_db": round(r[0], 1), "offset_ms": round(r[1] * 1000)})
            if r[0] < 3:
                faults.append(f"the drop at {s['from_s']} s does not hit (rise {r[0]:.1f} dB)")
    spec = spectrum(mix, cues)
    result["spectrum"] = spec
    limits = (("above_6000_hz", ">", 0.15, "shrill: too much above 6 kHz"),
              ("centroid_hz", ">", 3000, "shrill: spectral centre too high"),
              ("below_120_hz", ">", 0.75, "bottom-heavy: small speakers will lose it"),
              ("from_150_to_5000_hz", "<", 0.2, "no body between 150 Hz and 5 kHz"),
              ("flatness", ">", 0.3, "noise-like: little pitched sound"),
              ("continuity", "<", 0.8, "mostly isolated bursts with gaps between them"))
    for key, op, edge, text in limits:
        if (spec[key] > edge) if op == ">" else (spec[key] < edge):
            faults.append(f"{text} ({key} {spec[key]}, limit {edge})")
    end = rms_db(audio[-count(0.05):])
    result["end_level_db"] = round(end, 1)
    if end > -50:
        faults.append(f"no clean fade: the last 50 ms are at {end:.0f} dBFS")
    levels = {}
    for s in cues["sections"]:
        levels.setdefault(s["mood"], []).append(rms_db(audio[count(s["from_s"]):count(s["to_s"])]))
    result["section_level_db"] = {k: round(float(np.mean(v)), 1) for k, v in levels.items()}
    arc = result["section_level_db"]
    for high, low in (("drive", "tension"), ("impact", "aftermath"), ("impact", "tension")):
        if high in arc and low in arc and arc[high] - arc[low] < 4:
            warnings.append(f"weak arc: {high} is only {arc[high] - arc[low]:.1f} dB over {low}")
    if report and "music" in stems:
        share = share_in_key(stems["music"], set(report["allowed_pitch_classes"]))
        result["share_of_tonal_power_in_key"] = round(share, 3)
        if share < 0.75:
            warnings.append(f"only {share:.0%} of the music's tonal peaks sit in {report['key']}")
    result["heard"] = "measurements only: they find faults, they do not judge the music"
    return result


# ------------------------------------------------------------------ pictures
def picture_path(out) -> Path:
    """A check picture goes to renders\\_checks\\score_*\\name.png, new files only."""
    target = Path(os.path.realpath(os.path.abspath(str(out))))
    base = Path(os.path.realpath(str(paths.repo_root() / "renders" / "_checks")))
    try:
        parts = target.relative_to(base).parts
    except ValueError:
        raise ScoreError(f"pictures go under {base}\\score_*, not {target}") from None
    if len(parts) < 2 or not parts[0].startswith("score_") or target.suffix.lower() != ".png":
        raise ScoreError(f"pictures go under {base}\\score_*\\<name>.png, not {target}")
    if target.exists():
        raise ScoreError(f"{target} exists: take a new name")
    return target


def _colours(level):
    """0..1 to a dark-blue, green, yellow scale."""
    stops = np.array([0.0, 0.25, 0.5, 0.75, 1.0])
    table = np.array([[0, 0, 4], [59, 15, 112], [33, 130, 140], [110, 205, 90], [253, 240, 120]], dtype=float)
    return np.stack([np.interp(level, stops, table[:, c]) for c in range(3)], axis=-1)


def spectrogram_image(audio, width, height, low=30.0, high=16000.0):
    """(height, width, 3) with a logarithmic frequency axis. Long windows give the low notes, short ones the timing of
    the highs; the two are cross-faded from 350 to 900 Hz."""
    mono = audio.mean(axis=1)
    edges = np.geomspace(low, high, height + 1)
    centres = np.sqrt(edges[:-1] * edges[1:])
    long_share = np.clip(np.log(900.0 / centres) / math.log(900.0 / 350.0), 0.0, 1.0)
    columns = np.zeros((height, width))
    for size, share in ((8192, long_share), (1024, 1.0 - long_share)):
        window = np.hanning(size)
        norm = float(np.sum(window ** 2))                    # power density: noise reads the same in both
        padded = np.concatenate([np.zeros(size // 2), mono, np.zeros(size)])
        f = np.fft.rfftfreq(size, 1.0 / RATE)
        rows = np.where(share > 0)[0]
        for x in range(width):
            i = int((x + 0.5) / width * len(mono))
            power = np.abs(np.fft.rfft(padded[i:i + size] * window)) ** 2 / norm
            value = np.interp(centres[rows], f, power)
            for k, r in enumerate(rows):
                a, b = np.searchsorted(f, edges[r]), np.searchsorted(f, edges[r + 1])
                if b > a:
                    value[k] = power[a:b].mean()
            columns[rows, x] += share[rows] * 10 * np.log10(value + 1e-14)
    return _colours(np.clip((columns[::-1] + 85.0) / 105.0, 0.0, 1.0))      # -85 dB dark to +20 dB light


def ffmpeg_picture(wav, out) -> Path:
    """ffmpeg's own showspectrumpic with labelled axes (linear to 12 kHz), as a second view of the same file."""
    target = picture_path(out)
    target.parent.mkdir(parents=True, exist_ok=True)
    graph = "showspectrumpic=s=1400x560:mode=combined:color=viridis:scale=log:fscale=lin:stop=12000:legend=1"
    done = subprocess.run([deliver.FFMPEG, "-n", "-v", "error", "-i", str(wav), "-lavfi", graph, "-frames:v", "1",
                           str(target)], capture_output=True, text=True, errors="replace", timeout=180)
    if done.returncode or not target.is_file():
        raise ScoreError(f"ffmpeg failed: {done.stderr[-600:]}")
    return target


def picture(wav, cues, out, width=1600) -> Path:
    """Spectrogram (30 Hz to 16 kHz, logarithmic; grey marks at 100 Hz, 1 kHz and 10 kHz) over the two waveforms.
    White lines mark section borders, yellow ticks the events, grey ticks at the bottom the seconds."""
    target = picture_path(out)
    audio, rate = sf.read(str(wav), dtype="float64", always_2d=True)
    if rate != RATE:
        raise ScoreError(f"{wav} is {rate} Hz, not {RATE}")
    if audio.shape[1] == 1:
        audio = np.repeat(audio, 2, axis=1)
    seconds = len(audio) / RATE
    top, lane = 560, 130
    image = np.zeros((top + 2 * lane + 14, width, 3))
    image[:top] = spectrogram_image(audio, width, top)
    for hz in (100.0, 1000.0, 10000.0):
        y = top - 1 - int(math.log(hz / 30.0) / math.log(16000.0 / 30.0) * top)
        image[y, :28] = (200, 200, 200)
    cuts = (np.arange(width + 1) * len(audio) / width).astype(int)
    for side, colour in ((0, (100, 200, 255)), (1, (150, 255, 150))):
        middle = top + lane * side + lane // 2
        for x in range(width):
            piece = audio[cuts[x]:max(cuts[x + 1], cuts[x] + 1), side]
            a = int(middle - piece.max() * (lane // 2 - 2))
            b = int(middle - piece.min() * (lane // 2 - 2))
            image[a:b + 1, x] = colour

    def column(t):
        return min(width - 2, max(0, int(t / seconds * width)))

    for s in cues["sections"][1:]:
        x = column(s["from_s"])
        image[:, x] = image[:, x] * 0.4 + 150
    for e in cues["events"]:
        x = column(e["t"])
        image[0:22, x:x + 2] = (255, 220, 0)
        image[top:top + 14, x:x + 2] = (255, 220, 0)
    for second in range(int(seconds) + 1):
        x = column(second)
        image[-12:, x:x + 2] = (170, 170, 170)
    target.parent.mkdir(parents=True, exist_ok=True)
    done = subprocess.run([deliver.FFMPEG, "-n", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s",
                           f"{width}x{len(image)}", "-i", "-", "-frames:v", "1", str(target)],
                          input=np.clip(image, 0, 255).astype(np.uint8).tobytes(), capture_output=True, timeout=180)
    if done.returncode or not target.is_file():
        raise ScoreError(f"ffmpeg failed: {done.stderr[-600:].decode(errors='replace')}")
    return target


# ------------------------------------------------------------------ command line
def print_check(r):
    print(f"{r['file']}")
    if "lufs" in r:
        print(f"  {r['seconds']} s, {r['rate']} Hz, {r['channels']} ch; {r['lufs']} LUFS; true peak "
              f"{r['true_peak_dbtp']} dBTP; clipped {r['clipped_samples']}; end {r['end_level_db']} dBFS")
        print(f"  stereo {r['stereo']}")
        print(f"  sections (dBFS RMS) {r['section_level_db']}")
        print(f"  spectrum {r['spectrum']}")
        print(f"  silence {r['silence']}")
        print(f"  drops {r['drops']}; stems used {r['stems_used']}; in key "
              f"{r.get('share_of_tonal_power_in_key', 'not checked')}")
        print(f"  events: {r['events_in_mix']} of {r['hit_events']} hits show in the mix")
        for e in r["events"]:
            extra = " ".join(f"{k}={v}" for k, v in e.items() if k not in ("t", "kind", "status"))
            print(f"    {e['t']:7.3f}  {e['kind']:<11} {e['status']:<13} {extra}")
    for w in r["warnings"]:
        print(f"  WARN  {w}")
    for f in r["faults"]:
        print(f"  FAULT {f}")
    print(f"  {len(r['faults'])} fault(s), {len(r['warnings'])} warning(s). Nobody's ear is part of this check.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.score", description="composed score and timed sound effects")
    sub = ap.add_subparsers(dest="command", required=True)
    r = sub.add_parser("render")
    r.add_argument("--cues", required=True)
    r.add_argument("--style", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--seed", type=int)
    c = sub.add_parser("check")
    c.add_argument("wav")
    c.add_argument("--cues", required=True)
    c.add_argument("--json", help="also write the measurements to a new .json under projects or library")
    sub.add_parser("styles")
    p = sub.add_parser("picture")
    p.add_argument("wav")
    p.add_argument("--cues", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--ffmpeg", action="store_true", help="ffmpeg showspectrumpic with labelled axes instead")
    a = ap.parse_args(argv)
    try:
        if a.command == "styles":
            for name in style_paths():
                s = load_style(name)
                loop = " ".join(s["harmony"]["drive"]["chords"])
                print(f"{name:<17} {s['tonic']} {s['mode']:<9} loop {loop:<14} {len(s['parts'])} instruments: "
                      f"{s['title']}")
            return 0
        if a.command == "render":
            print(json.dumps(render(a.cues, a.style, a.out, a.seed, lambda text: print(text, file=sys.stderr)),
                             indent=1))
            return 0
        if a.command == "picture":
            print(ffmpeg_picture(a.wav, a.out) if a.ffmpeg else picture(a.wav, load_cues(a.cues), a.out))
            return 0
        report_to = saveguard.check_write_path(a.json) if a.json else None
        result = check(a.wav, load_cues(a.cues))
        print_check(result)
        if report_to:
            saveguard.prepare_write(report_to).write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
        return 1 if result["faults"] else 0
    except (ScoreError, saveguard.SaveGuardError, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
