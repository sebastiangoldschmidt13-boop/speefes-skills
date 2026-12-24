"""Script breakdown: read a screenplay's structure, check the agent's reading of it, and turn it into shots.

    python -m bfs.script parse   <script.fountain|.txt> --out <projects\\...\\breakdown.json>
    python -m bfs.script check   <breakdown.json>
    python -m bfs.script compile <breakdown.json> --out-dir <projects\\...> [--voice-dir <folder>]

Three steps, each doing only what it can do honestly:

  parse    code finds the structure: scene headings (INT./EXT.), character cues, parentheticals, dialogue, action and
           transitions (the Fountain screenplay style; plain text becomes one scene of action). It guesses no meaning.
  (read)   the agent reads every beat and fills in what it means: the cast, a summary, each character's feeling or the
           event that causes it, who the camera is on, the shot size, angle, camera move and sounds. Keyword matching
           would read "not happy" as happy, so a reader does this step, never the tool.
  check    the filled file is checked against the real moods, behaviours, events, camera presets and sounds; every
           beat still unread is listed.
  compile  writes one stage shot and one mood plan per beat, the voice lines, the sound cues, a shot list and the
           commands to run. Lengths come from voice files where given, else from an estimate that is labelled so.

Breakdown schema bs.script-breakdown.v1. Nothing is rendered, spoken or sent here.
"""

import argparse
import json
import re
import sys
import wave
from pathlib import Path

from . import models, mood

SCHEMA = "bs.script-breakdown.v1"
HEADING = re.compile(r"^(?:\.(?=\w)|(?:INT\.?/EXT\.?|INT/EXT|I/E|INT\.|EXT\.|EST\.|INT |EXT ))", re.I)
TIMES = ("DAY", "NIGHT", "MORNING", "EVENING", "DAWN", "DUSK", "NOON", "LATER", "CONTINUOUS")
WORDS_PER_SECOND = 2.5          # house estimate for spoken lines without a voice file
ACTION_SECONDS = 2.0            # house estimate for an action beat the reader gave no length
LIGHT = {"NIGHT": 0.15, "EVENING": 0.3, "DUSK": 0.3, "DAWN": 0.45, "MORNING": 0.7, "DAY": 0.8, "NOON": 0.9}
NIGHT_WORLD = {"world": {"colour": [0.012, 0.016, 0.04], "strength": 1.0}, "ground": {"colour": [0.02, 0.04, 0.02]}}
DAY_WORLD = {"world": {"colour": [0.354692, 0.570482, 0.868899], "strength": 10.0},
             "ground": {"colour": [0.147319, 0.380056, 0.059254]}}


class ScriptError(ValueError):
    pass


# ---- parsing -----------------------------------------------------------------------------------------------------

def is_cue(line, before_blank, after) -> bool:
    text = line.strip()
    if text.startswith("@"):
        return True
    name = re.sub(r"\([^)]*\)", "", text).strip()
    return (before_blank and bool(after.strip()) and 0 < len(name) <= 40 and name == name.upper()
            and any(ch.isalpha() for ch in name) and not name.endswith((":", ".", "!", "?"))
            and not HEADING.match(text))


def heading_parts(text):
    text = text.lstrip(".").strip()
    m = re.match(r"^(INT\.?/EXT\.?|INT/EXT|I/E|INT\.?|EXT\.?|EST\.?)\s+(.*)$", text, re.I)
    side, rest = (m.group(1).upper().rstrip("."), m.group(2)) if m else ("", text)
    place, time = rest, ""
    parts = re.split(r"\s+-\s+", rest)
    if len(parts) > 1 and parts[-1].strip().upper() in TIMES:
        place, time = " - ".join(parts[:-1]), parts[-1].strip().upper()
    return side, place.strip(), time


def clean(text) -> list:
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    text = re.sub(r"\[\[.*?\]\]", "", text, flags=re.S)
    lines = text.split("\n")
    # a Fountain title page: "Key: value" lines at the very top
    if lines and re.match(r"^(title|credit|author|source|draft date|contact)\s*:", lines[0], re.I):
        while lines and lines[0].strip():
            lines.pop(0)
    return lines


def parse(text, source="") -> dict:
    """The structure of a script as a breakdown with every reading left empty."""
    lines = clean(text)
    scenes, cast, notes = [], [], []
    scene, beat_no, transition = None, 0, None

    def new_scene(heading):
        nonlocal scene, beat_no
        side, place, time = heading_parts(heading) if heading else ("", "", "")
        scene = {"id": f"SC{len(scenes) + 1:02d}", "heading": heading, "int_ext": side, "place": place, "time": time,
                 "set_blend": None, "beats": []}
        scenes.append(scene)
        beat_no = 0

    def add(kind, text_, character=None, parenthetical=None):
        nonlocal beat_no, transition
        if scene is None:
            new_scene("")
            notes.append("text before any scene heading was put in an untitled scene")
        beat_no += 1
        entry = {"id": f"{scene['id']}B{beat_no:03d}", "kind": kind, "text": text_, "reading": None}
        if character:
            entry["character"], entry["parenthetical"] = character, parenthetical
        if transition:
            entry["transition_before"], transition = transition, None
        scene["beats"].append(entry)

    i = 0
    while i < len(lines):
        line = lines[i].strip()
        before_blank = i == 0 or not lines[i - 1].strip()
        after = lines[i + 1] if i + 1 < len(lines) else ""
        if not line:
            i += 1
            continue
        if HEADING.match(line):
            new_scene(line)
            i += 1
        elif line.upper() == line and line.endswith("TO:") and before_blank:
            transition = line
            i += 1
        elif is_cue(line, before_blank, after):
            name = re.sub(r"\([^)]*\)", "", line.lstrip("@")).strip().upper()
            if name not in cast:
                cast.append(name)
            i += 1
            parenthetical, spoken = [], []
            while i < len(lines) and lines[i].strip():
                part = lines[i].strip()
                if part.startswith("(") and part.endswith(")"):
                    if spoken:                          # a new delivery note starts a new beat of the same speech
                        add("dialogue", " ".join(spoken), name, "; ".join(parenthetical) or None)
                        parenthetical, spoken = [], []
                    parenthetical.append(part[1:-1].strip())
                else:
                    spoken.append(part)
                i += 1
            if spoken:
                add("dialogue", " ".join(spoken), name, "; ".join(parenthetical) or None)
            else:
                notes.append(f"{name} has a cue with no words (line {i})")
        else:
            block = []
            while i < len(lines) and lines[i].strip() and not HEADING.match(lines[i].strip()):
                block.append(lines[i].strip().lstrip("!"))
                i += 1
            add("action", " ".join(block))
    if not scenes:
        raise ScriptError("the script is empty")
    return {"schema": SCHEMA, "source": str(source), "project": None, "style": None,
            "cast": {name: {"behaviour": None, "blend": None, "voice": None} for name in cast},
            "scenes": scenes, "parse_notes": notes,
            "how_to_read": "fill cast.<name>.behaviour and every beat's reading: {summary, subject, shot_size, angle, "
                           "movement, base, characters: {NAME: {mood, strength}}, event: {who, event, at_s}, "
                           "sounds: ['synth:<preset>' | 'find: words'], seconds}"}


# ---- checking ----------------------------------------------------------------------------------------------------

def presets(root=None) -> dict:
    from sfxlab import recipes

    data = Path(root or Path(__file__).resolve().parents[1] / "data")
    load = lambda name: json.loads((data / "presets" / f"{name}.json").read_text(encoding="utf-8"))
    cameras = load("cameras")
    ids = lambda value: set(value) if isinstance(value, dict) else {v["id"] for v in value}
    return {"moods": mood.load_moods(data / "moods"), "behaviour_dir": data / "behaviours",
            "shot_size": ids(cameras["shot_sizes"]), "movement": ids(cameras["movements"]),
            "angle": ids(load("angles")["angles"]), "style": {p.stem for p in (data / "styles").glob("*.json")},
            "base": {p.stem for p in (data / "animations").glob("*.json")}, "sound": set(recipes.PRESETS)}


def check(breakdown, known=None) -> dict:
    """{'errors': [...], 'unread': [beat ids], 'ready': bool}."""
    if not isinstance(breakdown, dict) or breakdown.get("schema") != SCHEMA:
        raise ScriptError(f"schema must be {SCHEMA}")
    known = known or presets()
    errors, unread = [], []
    code = breakdown.get("project")
    if not (isinstance(code, str) and re.fullmatch(r"[A-Z][A-Z0-9]{1,7}", code)):
        errors.append("project must be a project code such as MINE")
    if breakdown.get("style") and breakdown["style"] not in known["style"]:
        errors.append(f"there is no style {breakdown['style']!r}")
    behaviours = {}
    for name, member in breakdown.get("cast", {}).items():
        blend = member.get("blend")
        if isinstance(blend, str) and blend.startswith(models.PREFIX):
            try:
                models.resolve(blend)
            except models.ModelError as exc:
                errors.append(f"cast {name}: {exc}")
        bid = member.get("behaviour")
        if not bid:
            errors.append(f"cast {name}: give a behaviour from data\\behaviours")
            continue
        try:
            behaviours[name] = mood.load_behaviour(bid, known["moods"], known["behaviour_dir"])
        except mood.MoodError as exc:
            errors.append(f"cast {name}: {exc}")
    for scene in breakdown.get("scenes", []):
        for beat in scene.get("beats", []):
            bid, reading = beat["id"], beat.get("reading")
            if not reading:
                unread.append(bid)
                continue
            bad = lambda text: errors.append(f"{bid}: {text}")
            if not str(reading.get("summary", "")).strip():
                bad("summary is empty")
            unknown = set(reading) - {"summary", "subject", "shot_size", "angle", "movement", "base", "characters",
                                      "event", "sounds", "seconds", "notes"}
            if unknown:
                bad(f"unknown fields {', '.join(sorted(unknown))}")
            for key in ("shot_size", "angle", "movement", "base"):
                value = reading.get(key)
                if value is None:
                    if key == "shot_size":
                        bad("shot_size is needed")
                elif value not in known[key]:
                    bad(f"there is no {key} {value!r}; have {', '.join(sorted(known[key]))}")
            cast = breakdown.get("cast", {})
            subject = reading.get("subject")
            if subject is not None and subject not in cast:
                bad(f"subject {subject!r} is not in the cast")
            for name, state in (reading.get("characters") or {}).items():
                if name not in cast:
                    bad(f"{name!r} is not in the cast")
                if state.get("mood") not in known["moods"]:
                    bad(f"{name}: there is no mood {state.get('mood')!r}")
                strength = state.get("strength", 1.0)
                if not isinstance(strength, (int, float)) or not 0.0 <= strength <= 1.0:
                    bad(f"{name}: strength is 0 to 1")
            event = reading.get("event")
            if event:
                who = event.get("who")
                if who not in behaviours:
                    bad(f"event: {who!r} is not a cast member with a behaviour")
                elif event.get("event") not in behaviours[who]["reactions"]:
                    bad(f"event: {behaviours[who]['id']} has no reaction to {event.get('event')!r}; it knows "
                        f"{', '.join(sorted(behaviours[who]['reactions']))}")
            for sound in reading.get("sounds") or []:
                if sound.startswith("find:"):
                    continue
                if not sound.startswith("synth:") or sound[6:] not in known["sound"]:
                    bad(f"sound {sound!r}: use synth:<preset> that exists, or find: <words>")
            seconds = reading.get("seconds")
            if seconds is not None and not (isinstance(seconds, (int, float)) and 0.25 <= seconds <= 600):
                bad("seconds is 0.25 to 600")
    return {"errors": errors, "unread": unread, "ready": not errors and not unread}


# ---- compiling ---------------------------------------------------------------------------------------------------

def wav_seconds(path) -> float:
    with wave.open(str(path), "rb") as fh:
        return fh.getnframes() / float(fh.getframerate())


SPEECH_AT_S = 0.2             # a spoken line starts a moment into its shot (the shot is 0.4 s longer than the line)


def voice_file(beat, voice_dir=None, shot=None):
    """The voice file made for a beat (named by its beat id or its shot), or None."""
    if voice_dir:
        for stem in (beat["id"], shot):
            path = Path(voice_dir) / f"{stem}.wav"
            if stem and path.is_file():
                return path
    return None


def beat_seconds(beat, voice_dir=None, shot=None):
    """(seconds, where the number comes from)."""
    reading = beat.get("reading") or {}
    path = voice_file(beat, voice_dir, shot)
    if path:
        return max(wav_seconds(path) + 0.4, reading.get("seconds") or 0.0), "voice file"
    if reading.get("seconds"):
        return float(reading["seconds"]), "the reader"
    if beat["kind"] == "dialogue":
        return round(max(1.5, len(beat["text"].split()) / WORDS_PER_SECOND + 0.5), 2), "estimate from the words"
    return ACTION_SECONDS, "estimate"


def compile_breakdown(breakdown, out_dir, voice_dir=None, known=None) -> dict:
    """{relative file name: text} plus a report. Pure apart from reading voice files."""
    known = known or presets()
    result = check(breakdown, known)
    if not result["ready"]:
        raise ScriptError("the breakdown is not ready:\n  " + "\n  ".join(
            result["errors"] + [f"{b}: not read yet" for b in result["unread"]]))
    code, files, shots, lines, cues, commands, warnings = breakdown["project"], {}, [], [], [], [], []
    out_dir = Path(out_dir)
    feeling = {}                                      # what each character felt last: it carries into later shots
    for scene in breakdown["scenes"]:
        for number, beat in enumerate(scene["beats"], start=1):
            r = beat["reading"]
            shot = f"{code}_{scene['id']}_SH{number * 10:03d}"
            seconds, basis = beat_seconds(beat, voice_dir, shot)
            frames = max(6, int(round(seconds * mood.FPS)))
            states = r.get("characters") or {}
            for name, state in states.items():
                feeling[name] = (state["mood"], state.get("strength", 1.0))
            subject = r.get("subject") or beat.get("character")
            event = r.get("event")
            present = [n for n in breakdown["cast"]
                       if n in states or n in (subject, beat.get("character")) or (event and event["who"] == n)]
            anim = None
            for name in present:
                member = breakdown["cast"][name]
                plan = {"schema": mood.PLAN_SCHEMA, "behaviour": member["behaviour"], "base": r.get("base") or "idle-breathe",
                        "seconds": round(frames / mood.FPS, 4), "seed": number, "ranges": [], "events": []}
                if scene.get("time") in LIGHT:
                    plan["light"] = LIGHT[scene["time"]]
                struck = bool(event and event["who"] == name)
                if name in feeling and (name in states or not struck):    # else the event decides this shot's feeling
                    kind, strength = feeling[name]
                    plan["ranges"].append({"from_s": 0.0, "to_s": plan["seconds"], "mood": kind, "strength": strength})
                    if name not in states:
                        warnings.append(f"{shot}: {name} keeps feeling {kind} from an earlier beat")
                if struck:
                    at = min(float(event.get("at_s", 0.2)), plan["seconds"])
                    plan["events"].append({"at_s": at, "event": event["event"]})
                    reaction = mood.load_behaviour(member["behaviour"], known["moods"], known["behaviour_dir"])
                    hit = reaction["reactions"][event["event"]]
                    feeling[name] = (hit["mood"], hit["strength"])
                spoken_wav = voice_file(beat, voice_dir, shot)
                if beat["kind"] == "dialogue" and name == beat.get("character"):
                    if spoken_wav:
                        curve = out_dir / f"{shot}_mouth.json"
                        plan["speech"] = [{"at_s": SPEECH_AT_S, "curve": str(curve)}]
                        commands.append(f"python -m voicelab mouth \"{spoken_wav}\" --out \"{curve}\"")
                    else:
                        warnings.append(f"{shot}: no voice file yet, so {name}'s mouth does not speak: make the line, "
                                        "then compile again with --voice-dir")
                plan_name = f"{shot}_{re.sub(r'[^A-Za-z0-9]+', '-', name).strip('-').lower()}_moodplan.json"
                files[plan_name] = json.dumps(plan, indent=2) + "\n"
                letters = re.sub(r"[^A-Za-z]+", "", name).lower()[:6]       # a task word is 2 to 8 letters
                target = out_dir / (f"{shot}_anim_v001.blend" if name == subject else
                                    f"{shot}_{letters if len(letters) >= 2 else 'other'}_v001.blend")
                if member.get("blend"):
                    commands.append("python -m bfs blender run bfs/blender/apply_mood.py -- "
                                    f"--blend \"{member['blend']}\" --plan \"{out_dir / plan_name}\" --out \"{target}\"")
                    if name == subject:
                        anim = str(target)
                    else:
                        warnings.append(f"{shot}: {name} gets a mood plan but is not placed: a shot frames one character")
                else:
                    warnings.append(f"{shot}: {name} has no character file in the cast, so nothing is animated for them")
            stage = {"schema": "bs.shot.v1", "id": shot, "shot_size": r["shot_size"], "angle": r.get("angle") or "eye-level",
                     "movement": r.get("movement") or "static", "frames": frames, "fps": mood.FPS,
                     "quality": "preview", "subject": {"blend": anim} if anim else {}}
            if breakdown.get("style"):
                stage["style"] = breakdown["style"]
            if scene.get("time") in ("NIGHT", "EVENING", "DUSK"):
                stage.update(json.loads(json.dumps(NIGHT_WORLD)))
            elif scene.get("time") in ("DAY", "MORNING", "NOON", "DAWN"):
                stage.update(json.loads(json.dumps(DAY_WORLD)))
            if scene.get("set_blend"):
                stage["scenery"] = [{"blend": scene["set_blend"], "position": [0.0, 0.0, 0.01]}]
            files[f"{shot}_stage.json"] = json.dumps(stage, indent=2) + "\n"
            commands.append("python -m bfs blender run stage/blender/stage_apply.py -- "
                            f"--shot \"{out_dir / (shot + '_stage.json')}\" --out \"<renders folder>/{shot}_render_v001\"")
            if beat["kind"] == "dialogue":
                lines.append({"shot": shot, "beat": beat["id"], "character": beat["character"], "text": beat["text"],
                              "delivery": beat.get("parenthetical"), "mood": feeling.get(beat["character"], (None, 0))[0],
                              "voice": breakdown["cast"][beat["character"]].get("voice"),
                              "seconds": round(seconds, 2), "length_from": basis})
            for sound in r.get("sounds") or []:
                cues.append({"shot": shot, "beat": beat["id"], "sound": sound})
            shots.append({"shot": shot, "beat": beat["id"], "scene": scene["heading"], "size": r["shot_size"],
                          "angle": stage["angle"], "movement": stage["movement"], "subject": subject,
                          "seconds": round(frames / mood.FPS, 2), "length_from": basis, "summary": r["summary"]})
    table = ["# Shot list", "", "| Shot | Scene | Size, angle, move | On | Seconds | What happens |", "|---|---|---|---|---|---|"]
    cell = lambda v: str(v or "").replace("|", "/").replace("\n", " ")
    for s in shots:
        table.append(f"| {s['shot']} | {cell(s['scene'])} | {s['size']}, {s['angle']}, {s['movement']} | "
                     f"{cell(s['subject'])} | {s['seconds']} ({s['length_from']}) | {cell(s['summary'])} |")
    total = round(sum(s["seconds"] for s in shots), 2)
    table += ["", f"Total: {len(shots)} shots, {total} seconds."]
    files["shot_list.md"] = "\n".join(table) + "\n"
    files["voice_lines.json"] = json.dumps({"schema": "bs.voice-lines.v1", "lines": lines}, indent=2) + "\n"
    files["sound_cues.json"] = json.dumps({"schema": "bs.sound-cues.v1", "cues": cues}, indent=2) + "\n"
    files["commands.txt"] = "\n".join(commands) + "\n"
    report = {"shots": len(shots), "seconds": total, "voice_lines": len(lines), "sound_cues": len(cues),
              "warnings": warnings}
    files["compile_report.json"] = json.dumps(report, indent=2) + "\n"
    return {"files": files, "report": report}


# ---- command line ------------------------------------------------------------------------------------------------

def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bfs.script")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("parse")
    a.add_argument("script")
    a.add_argument("--out", required=True)
    c = sub.add_parser("check")
    c.add_argument("breakdown")
    b = sub.add_parser("compile")
    b.add_argument("breakdown")
    b.add_argument("--out-dir", required=True)
    b.add_argument("--voice-dir")
    args = p.parse_args(argv)
    from . import saveguard

    try:
        if args.cmd == "parse":
            result = parse(Path(args.script).read_text(encoding="utf-8-sig"), source=args.script)
            out = saveguard.prepare_write(args.out)
            out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            beats = sum(len(s["beats"]) for s in result["scenes"])
            print(f"{out}\n{len(result['scenes'])} scenes, {beats} beats, cast: {', '.join(result['cast']) or 'none'}")
            for note in result["parse_notes"]:
                print("note:", note)
            return 0
        breakdown = json.loads(Path(args.breakdown).read_text(encoding="utf-8"))
        if args.cmd == "check":
            result = check(breakdown)
            for e in result["errors"]:
                print("ERROR ", e)
            for beat in result["unread"]:
                print("UNREAD", beat)
            print("READY" if result["ready"] else f"NOT READY: {len(result['errors'])} errors, {len(result['unread'])} unread")
            return 0 if result["ready"] else 1
        out_dir = Path(args.out_dir).resolve()
        built = compile_breakdown(breakdown, out_dir, args.voice_dir)
        targets = [saveguard.prepare_write(out_dir / name) for name in built["files"]]     # all checked before writing
        for target, text in zip(targets, built["files"].values()):
            target.write_text(text, encoding="utf-8")
        r = built["report"]
        print(f"{out_dir}\n{r['shots']} shots, {r['seconds']} s, {r['voice_lines']} voice lines, {r['sound_cues']} sound cues")
        for w in r["warnings"]:
            print("note:", w)
        return 0
    except (ScriptError, saveguard.SaveGuardError, mood.MoodError, OSError, ValueError, wave.Error) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
