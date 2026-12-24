"""Clipping, flicker, size, texture, visibility, hand and motion check of a built take scene (the file is only read).

    python -m bfs.clipcheck scene --take <take.json> [--blend <scene.blend>] [--frames 1,5,9]
           --out projects\\<CODE>\\check\\clip_vNNN.json [--tolerance 0.02] [--allow "hero,held[=0.12]"]
           [--hold "held.hand.R,hero"] [--main held] [--pair hero,held] [--fast guard] [--camera-only]
    python -m bfs.clipcheck table --report <clip json> [--part contact|hands|motion|all]      frame by frame
    python -m bfs.clipcheck judge --report <clip json> --out <new json> [--allow ... --hold ... --main ... --fast ...]
                                                                    judge old measurements again, no Blender

Groups: each armature with its meshes ("hero", then partners), each set figure SET_fig_<name>_*, the prop (a mesh with
bfs_grip) and "set" (all other meshes; the set against itself is bfs.realcheck's job, not this one's).
Exit code: 0 clean, 1 faults found, 2 could not run, or no fault but something was not run ("not run" is never a pass).
The Blender side is bfs\\blender\\clip_check.py; everything here is pure Python, tested in bfs\\tests\\test_clipcheck.py.
"""

import argparse
import json
import math
import re
import statistics
import sys
from fnmatch import fnmatchcase
from pathlib import Path

from . import animguard, blender_run, paths, realcheck, saveguard, take as takes

SCHEMA = "bs.clipcheck.v1"
SCRIPT = Path(__file__).resolve().parent / "blender" / "clip_check.py"
SIZES = Path(__file__).resolve().parents[1] / "data" / "checks" / "sizes.json"

# ---- limits. Those not taken from another checker are our own assumptions: change them here, with a reason.
TOLERANCE_M = realcheck.INSIDE_M       # 0.02: deeper than this into another group is clipping
ALLOWED_MAX_M = 0.10                   # meant contact (--allow) still fails deeper than this (assumption: half a limb)
SELF_M = realcheck.SELF_M              # 0.045: a person's own boxes that are not joined (thick limbs brush)
SPEED_LIMIT = {"hand": 6.0, "head": 4.0, "body": 3.5}     # m/s, assumption: a struggle, not a thrown punch or a fall
SPIKE_STEP_M = 0.08                    # one step this long ...
SPIKE_RATIO = animguard.POP_RATIO      # ... and this many times its neighbours is a spike (4, as animguard)
POP_STEP_M = 0.05                      # out and straight back within two frames, each step at least this, is a pop
JITTER_STEP_M = 0.008                  # a reversal counts when both steps are this long (8 mm: several pixels in a shot)
JITTER_WINDOW = 6                      # steps looked at together (0.2 s at 30 fps) ...
JITTER_FLIPS = 3                       # ... this many reversals in them: about 7.5 Hz or faster, centimetres wide
TURN_LIMIT_DPS = 1200.0                # degrees per second a hand or head may turn (assumption)
POP_DEG = animguard.POP_DEG            # 30 degrees in one frame and SPIKE_RATIO times the neighbours is a turn pop
JITTER_DEG = 4.0                       # a turn reversal counts from this much (twice animguard's channel value)
DEFORM_LIMIT = 0.08                    # a rigid hand or head whose shape changes by this share of its size is broken
DETACH_M = 0.03                        # joined parts further apart than this have come apart
HOLD_GAP_M = 0.03                      # a hand further than this from what it holds does not touch it
OVERLAY_MIN_CM2 = 1.0                  # smaller flickering patches are not reported
LAYER_MM = 0.2                         # a person's own face part (BFS_*) laid this far above the skin is a made layer
LOW_RES_PX = 128                       # a smoothed (not pixel-art) texture smaller than this on its long side is too small
INVISIBLE = 0.02                       # less than this share of a main actor or prop to be seen is invisible
FACE_SEEN = 0.2                        # this share of the face parts seen, turned under 90 degrees, shows the face
PARKED_M = 15.0                        # a prop this far from every person in every frame was put away on purpose
ALL_FRAMES_UP_TO = 120                 # longer takes sample every 12th frame (and shot ends) for the slow checks

TORSO_BONES = ("hips", "spine", "chest", "shoulder", "torso", "pelvis", "breast", "clavicle", "waist", "lowertorso",
               "uppertorso", "abdomen")
HEAD_BONES = ("head", "jaw", "brow", "eye", "look", "pupil", "lid", "lip", "teeth", "tongue", "ear", "nose", "cheek",
              "chin", "temple", "forehead", "face", "mouth")


class ClipError(ValueError):
    pass


# ---------------------------------------------------------------- names

def side_of(name) -> str:
    low = name.lower()
    if re.search(r"(\.|_|-)l($|[._-])", low) or low.startswith("left") or "mixamorig:left" in low:
        return ".L"
    if re.search(r"(\.|_|-)r($|[._-])", low) or low.startswith("right") or "mixamorig:right" in low:
        return ".R"
    return ""


def part_of(bone) -> str:
    """The body part a bone (or vertex group) belongs to: head, torso, upper_arm.L, forearm.L, hand.L, thigh.L, ..."""
    for std, aliases in animguard.ALIASES.items():          # the rigs the animation guard knows by name
        if bone in aliases:
            base = std.split(".")[0]
            if base in ("root", "hips", "spine", "chest"):
                return "torso"
            if base in ("neck", "head"):
                return "head"
            return std
    low = re.sub(r"^(def|org|mch)-", "", bone.lower())
    side = side_of(bone)
    if re.search(r"hand|finger|thumb|palm|f_(index|middle|ring|pinky)", low):
        return "hand" + side
    if "forearm" in low or "lowerarm" in low or "lower_arm" in low:
        return "forearm" + side
    if "shoulder" in low or "clavicle" in low:
        return "torso"
    if re.search(r"upper_?arm|(^|[:._])(left|right)?arm($|[._])", low):
        return "upper_arm" + side
    if re.search(r"thigh|upper_?leg|upleg", low):
        return "thigh" + side
    if re.search(r"shin|lower_?leg|(^|[:._])(left|right)?leg($|[._])", low):
        return "shin" + side
    if re.search(r"foot|toe|heel", low):
        return "foot" + side
    if any(w in low for w in TORSO_BONES):
        return "torso"
    if "neck" in low or any(re.search(rf"(^|[._-]){w}", low) for w in HEAD_BONES):
        return "head"
    return "other"


def figure_names(objects) -> dict:
    """{object name: figure name} for set figures. `objects`: [(name, has bfs_set_avatar)]. A figure's own meshes are
    named SET_fig_<name>_<CHR|BFS|DET|HAIR|...>; worn extras take the longest figure name they start with."""
    own = re.compile(r"^SET_fig_(.+?)_(?=(CHR|BFS|DET|HAIR|ACC|FUR)[-_]|held[LR]\d)")
    known = set()
    for name, avatar in objects:
        found = own.match(name)
        if found and (avatar or found.group(1)):
            known.add(found.group(1))
    out = {}
    for name, _ in objects:
        if not name.startswith("SET_fig_"):
            continue
        rest = name[len("SET_fig_"):]
        fits = [k for k in known if rest == k or rest.startswith(k + "_")]
        out[name] = max(fits, key=len) if fits else rest.split("_")[0]
    return out


def self_pair(a, b) -> bool:
    """Two parts of one person that never join, so one deep inside the other is clipping."""
    limbs = ("hand", "forearm")
    pa, pb = a.split("."), b.split(".")
    if pa[0] not in limbs and pb[0] not in limbs:
        return {pa[0], pb[0]} == {"upper_arm", "head"}
    if pa[0] not in limbs:
        pa, pb = pb, pa
    if pb[0] in ("head", "neck", "torso", "thigh", "shin"):
        return True
    return pb[0] in ("hand", "forearm", "upper_arm") and pa[1:] != pb[1:]


def span(frames) -> str:
    return animguard._span(sorted(set(frames)))


def cm(value) -> str:
    return f"{value * 100:.1f} cm"


def deep(row) -> str:
    """A depth as it may be read: at the limit of the piece entered it is only the least the overlap can be."""
    return cm(row["depth_m"]) + (" or more (through the middle)" if row.get("capped") else "")


def label(group, part) -> str:
    if group == "set":
        return f"set {part}"
    if group == part or part == "prop":
        return group
    return f"{group} {part}"


def finding(check, text, severity, frames=(), **more) -> dict:
    return {"check": check, "text": text, "severity": round(float(severity), 4), "frames": sorted(set(frames)), **more}


# ---------------------------------------------------------------- clipping

def parse_allow(text) -> tuple:
    """"a,b" or "a,b=0.12": (a, b, the deepest overlap still meant). a and b are groups, group.part or object names;
    * works."""
    body, cap = text, ALLOWED_MAX_M
    if "=" in text:
        body, number = text.rsplit("=", 1)
        try:
            cap = float(number)
        except ValueError as exc:
            raise ClipError(f"--allow {text!r}: {number!r} is not a depth in metres") from exc
    sides = [s.strip() for s in body.split(",")]
    if len(sides) != 2 or not all(sides) or cap <= 0:
        raise ClipError(f"--allow is \"groupA,groupB\" or \"groupA,groupB=metres\", not {text!r}")
    return sides[0], sides[1], cap


def _matches(pattern, group, part, obj) -> bool:
    return any(fnmatchcase(v, pattern) for v in (group, f"{group}.{part}", obj or "") if v)


def allowed_depth(row, allows):
    """The deepest overlap meant for this pair, or None when nothing allows it."""
    caps = []
    for one, two, cap in allows:
        a = (row["a"], row["pa"], row.get("oa"))
        b = (row["b"], row["pb"], row.get("ob"))
        if (_matches(one, *a) and _matches(two, *b)) or (_matches(one, *b) and _matches(two, *a)):
            caps.append(cap)
    return max(caps) if caps else None


def judge_clipping(rows, tolerance=TOLERANCE_M, allows=()) -> tuple:
    """(faults, meant contact). One line for each pair of parts, with its worst frame."""
    keys = {}
    for r in rows:
        keys.setdefault((r["a"], r["pa"], r["b"], r["pb"]), []).append(r)
    faults, meant = [], []
    for (a, pa, b, pb), listed in keys.items():
        bad, fine = [], []
        for r in listed:
            if r["depth_m"] <= tolerance:
                continue
            cap = allowed_depth(r, allows)
            if cap is None or r["depth_m"] > cap:
                bad.append((r, cap))
            else:
                fine.append(r)
        names = f"{label(a, pa)} and {label(b, pb)}"
        if fine:
            top = max(fine, key=lambda r: r["depth_m"])
            frames = [r["frame"] for r in fine]
            meant.append(finding("clipping", f"{names}: meant contact, up to {deep(top)} ({span(frames)}, worst "
                                 f"frame {top['frame']})", top["depth_m"], frames, pair=[a, pa, b, pb]))
        if bad:
            top, cap = max(bad, key=lambda item: item[0]["depth_m"])
            frames = [r["frame"] for r, _ in bad]
            over = f", over the {cm(cap)} allowed for meant contact" if cap is not None else ""
            extra = {}
            if any("seen" in r for r, _ in bad):          # the camera was asked: say what it sees
                hidden = [r["frame"] for r, _ in bad if r.get("seen") is False]
                shown = [r["frame"] for r, _ in bad if r.get("seen") is True]
                unknown = [r["frame"] for r, _ in bad if "seen" not in r]
                extra = {"seen": bool(shown or unknown), "seen_frames": shown, "hidden_frames": hidden}
                bits = []
                if shown:
                    bits.append(f"seen by the camera in {span(shown)}")
                if hidden:
                    bits.append(f"hidden from it in {span(hidden)}" if shown or unknown else "hidden from the camera in every frame")
                if unknown:
                    bits.append(f"camera not asked in {span(unknown)}")
                over += ", " + ", ".join(bits)
            faults.append(finding("clipping", f"{names} overlap up to {deep(top)}{over} ({span(frames)}, worst "
                                  f"frame {top['frame']}; {top.get('oa')} / {top.get('ob')})", top["depth_m"], frames,
                                  pair=[a, pa, b, pb], **extra))
    order = lambda f: -f["severity"]
    return sorted(faults, key=order), sorted(meant, key=order)


def judge_self(rows, limit=SELF_M) -> list:
    keys = {}
    for r in rows:
        if r["depth_m"] > limit:
            keys.setdefault((r["group"], r["pa"], r["pb"]), []).append(r)
    out = []
    for (group, pa, pb), listed in keys.items():
        top = max(listed, key=lambda r: r["depth_m"])
        frames = [r["frame"] for r in listed]
        out.append(finding("self", f"{group}: its own {pa} is {cm(top['depth_m'])} inside its {pb} ({span(frames)}, worst "
                           f"frame {top['frame']})", top["depth_m"], frames, pair=[group, pa, group, pb]))
    return sorted(out, key=lambda f: -f["severity"])


# ---------------------------------------------------------------- flicker, textures, sizes

def made_layer(row) -> bool:
    """One person's face part set a hair above their own skin on purpose (measured 0.4 to 0.45 mm on our characters):
    a path tracer shows the upper one, so it does not flicker."""
    return bool(row.get("one_person") and ("BFS_" in row["a"] or "BFS_" in row["b"]) and row.get("apart_mm", 0) >= LAYER_MM)


def judge_overlays(rows, least=OVERLAY_MIN_CM2) -> tuple:
    """(faults, notes). A patch is a fault when the camera sees it in some frame."""
    keys, layers = {}, {}
    for r in rows:
        if r["area_cm2"] >= least:
            (layers if made_layer(r) else keys).setdefault((r["a"], r["b"]), []).append(r)
    faults, hidden = [], 0
    for (a, b), listed in keys.items():
        seen = [r for r in listed if r["visible"]]
        if not seen:
            hidden += 1
            continue
        top = max(seen, key=lambda r: r["area_cm2"])
        frames = [r["frame"] for r in seen]
        faults.append(finding("overlay", f"{a} and {b} lie in one plane ({top.get('apart_mm', 0):.2f} mm apart) and face "
                              f"the same way over {top['area_cm2']:.0f} cm2 in view: they can flicker ({span(frames)}) at "
                              f"{[round(v, 3) for v in top['point']]}", top["area_cm2"], frames, objects=[a, b]))
    notes = [f"{hidden} pairs of surfaces share a plane where the camera does not see it (no fault)"] if hidden else []
    for (a, b), listed in sorted(layers.items()):
        notes.append(f"{a} lies {min(r['apart_mm'] for r in listed):.2f} mm from {b} on one face: a made face layer (no "
                     "fault; an engine with a coarse depth buffer could still flicker there)")
    return sorted(faults, key=lambda f: -f["severity"]), notes


def judge_textures(facts, low_res=LOW_RES_PX) -> list:
    """facts: [{object, group, uv_layers, faces, faces_no_material, images: [{material, image, w, h, linked, missing,
    empty, needs_uv, interpolation, library_skin}]}]."""
    found = {}

    def add(kind, what, obj):
        found.setdefault((kind, what), []).append(obj)

    for o in facts:
        if o.get("faces_no_material"):
            add("no material", f"{o['faces_no_material']} of {o['faces']} faces", o["object"])
        for i in o.get("images", []):
            if not i.get("linked", True):
                continue
            name = f"{i['material']}: {i.get('image') or 'no image'}"
            if not i.get("image"):
                add("empty image slot", name, o["object"])
                continue
            if i.get("missing") or not i.get("w") or not i.get("h"):
                add("missing image", name, o["object"])
                continue
            if i.get("empty"):
                add("empty image (nothing in it to show)", name, o["object"])
            if i.get("needs_uv") and not o.get("uv_layers"):
                add("image on a mesh without UVs", name, o["object"])
            if (max(i["w"], i["h"]) < low_res and i.get("interpolation") != "Closest" and not i.get("library_skin")):
                add("very low resolution", f"{name} {i['w']}x{i['h']}", o["object"])
    out = []
    for (kind, what), objects in sorted(found.items()):
        listed = ", ".join(sorted(set(objects))[:4]) + (f" and {len(set(objects)) - 4} more" if len(set(objects)) > 4 else "")
        out.append(finding("texture", f"{kind}: {what} on {listed}", len(set(objects)), objects=sorted(set(objects))))
    return out


def load_sizes(path=SIZES) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if data.get("schema") != "bs.sizes.v1" or not all(k in data for k in ("rigs", "meshes", "ranges", "props")):
        raise ClipError("sizes: schema must be bs.sizes.v1 with rigs, meshes, ranges and props")
    return data


def rig_of(row, table):
    if row.get("rig") in table["rigs"]:
        return row["rig"]
    for prefix, rig in table["meshes"].items():
        if prefix in (row.get("mesh") or ""):
            return rig
    return None


def judge_sizes(rows, table) -> tuple:
    """(faults, notes, not run). Every value is judged as a share of the size measured in the library file."""
    faults, notes, not_run, heads = [], [], [], {}
    for r in rows:
        group = r["group"]
        if r["type"] == "prop":
            entry = table["props"].get(r.get("name"))
            if entry is None:
                not_run.append(f"size of prop {r.get('name')}: no entry in data\\checks\\sizes.json (measured "
                               f"{r.get('length_m', 0):.3f} m long)")
                continue
            share = r["length_m"] / entry["length_m"]
            low, high = table["ranges"]["prop"]
            text = f"{group} ({r['name']}) is {r['length_m']:.2f} m long, {share:.2f} of the library's {entry['length_m']:.2f} m"
            if not low <= share <= high:
                faults.append(finding("size", f"{text}; expected {low} to {high}", abs(share - 1)))
            else:
                notes.append(text)
            continue
        rig = rig_of(r, table)
        if rig is None or not r.get("head_m"):
            not_run.append(f"size of {group}: " + ("no head found" if rig else f"unknown rig ({r.get('rig') or r.get('mesh')})"))
            continue
        ref = table["rigs"][rig]
        low, high = table["ranges"][r["type"]]
        share = r["head_m"] / ref["head_m"]
        heads[group] = (r["type"], r["head_m"])
        text = f"{group} head is {r['head_m']:.3f} m corner to corner, {share:.2f} of the {rig} library head"
        if not low <= share <= high:
            faults.append(finding("size", f"{text}; expected {low} to {high} for a {r['type']}", abs(share - 1)))
        else:
            notes.append(text + (f" (so about {share * ref['height_m']:.2f} m tall standing)" if r["type"] == "figure" else ""))
        if r["type"] == "actor":
            if r.get("height_m") is None:
                not_run.append(f"height of {group}: not measured")
            elif not low <= r["height_m"] / ref["height_m"] <= high:
                faults.append(finding("size", f"{group} is {r['height_m']:.2f} m tall at rest, the library {rig} is "
                                      f"{ref['height_m']:.2f} m", abs(r["height_m"] / ref["height_m"] - 1)))
            else:
                notes.append(f"{group} is {r['height_m']:.2f} m tall at rest")
    actors = [h for kind, h in heads.values() if kind == "actor"]
    low, high = table["ranges"]["head_to_actor_head"]
    for group, (kind, head) in heads.items():
        if kind == "figure" and actors:
            share = head / actors[0]
            if not low <= share <= high:
                faults.append(finding("size", f"{group} head is {share:.2f} of the first actor's head; expected {low} to "
                                      f"{high}", abs(share - 1)))
    return faults, notes, not_run


# ---------------------------------------------------------------- visibility

def judge_visibility(rows, main=(), parked=()) -> tuple:
    """(faults, notes). `main` groups must be seen; a `parked` prop is reported, not judged."""
    groups = {}
    for r in rows:
        groups.setdefault(r["group"], []).append(r)
    faults, notes = [], []
    for group, listed in sorted(groups.items()):
        if group in parked:
            continue
        shown = [(r["frame"], r["in_frame"] * (r["seen"] if r["seen"] is not None else 0.0)) for r in listed]
        gone = [f for f, v in shown if v < INVISIBLE]
        inside = [r["in_frame"] for r in listed]
        seen = [r["seen"] for r in listed if r["seen"] is not None]
        line = f"{group}: {min(inside):.0%}-{max(inside):.0%} in frame"
        if seen:
            line += f", {min(seen):.0%}-{max(seen):.0%} of that not hidden"
        blockers = {}
        for r in listed:
            for name, count in r.get("blockers", {}).items():
                blockers[name] = blockers.get(name, 0) + count
        if blockers:
            line += f" (mostly behind {max(blockers, key=blockers.get)})"
        faces = [r for r in listed if r.get("face")]
        if faces:
            ok = [r["frame"] for r in faces if r["face"]["turned_deg"] < 90 and r["face"]["seen"] >= FACE_SEEN]
            no = [r["frame"] for r in faces if r["frame"] not in ok]
            line += "; face seen " + ("in every frame" if not no else "in no frame" if not ok else span(ok))
            why = {}
            for r in faces:
                if r["frame"] in no:
                    face = r["face"]
                    reason = ("turned away" if face["turned_deg"] >= 90 else
                              "out of frame" if face.get("in_frame", 1.0) < FACE_SEEN else
                              f"behind {face.get('behind') or 'something'}")
                    why.setdefault(reason, []).append(r["frame"])
            if why:
                line += " (" + "; ".join(f"{reason} {span(f)}" for reason, f in why.items()) + ")"
        notes.append(line)
        if gone and group in main:
            faults.append(finding("visibility", f"{group} cannot be seen ({span(gone)})", len(gone), gone, group=group))
        elif gone:
            notes.append(f"{group} is out of sight {span(gone)} (not named as a main actor: --main {group})")
    return faults, notes


# ---------------------------------------------------------------- motion

def _sub(a, b):
    return [x - y for x, y in zip(a, b)]


def _len(a):
    return math.sqrt(sum(x * x for x in a))


def steps_of(frames, points, cuts=()) -> list:
    """[(frame stepped into, vector or None)]: None across a camera cut, a missing point or a hole in the frames."""
    out = []
    for i in range(1, len(frames)):
        a, b = points[i - 1], points[i]
        broken = a is None or b is None or frames[i] in cuts or frames[i] - frames[i - 1] != 1
        out.append((frames[i], None if broken else _sub(b, a)))
    return out


def _neighbours(sizes, i, reach=2) -> list:
    return [sizes[j] for j in range(max(0, i - reach), min(len(sizes), i + reach + 1)) if j != i and sizes[j] is not None]


def spikes(sizes, least, floor) -> list:
    """Indexes of steps that stand far above the steps around them."""
    out = []
    for i, size in enumerate(sizes):
        near = _neighbours(sizes, i)
        if size is not None and size >= least and len(near) >= 2 and size > SPIKE_RATIO * max(floor, statistics.median(near)):
            out.append(i)
    return out


def windows(flips, window=JITTER_WINDOW, least=JITTER_FLIPS) -> list:
    """The flip indexes that sit in some window of `window` steps holding `least` reversals or more. A flip at index i
    is between step i and step i+1."""
    listed, found = sorted(flips), set()
    for n, start in enumerate(listed):
        inside = [f for f in listed[n:] if f - start <= window - 2]
        if len(inside) >= least:
            found.update(inside)
    return sorted(found)


def judge_track(group, part, frames, points, fps, cuts=()) -> list:
    """Faults of one point moving: too fast, a spike, a one-frame pop, shaking."""
    kind = "hand" if part.startswith("hand") else part
    limit = SPEED_LIMIT.get(kind, SPEED_LIMIT["hand"])
    steps = steps_of(frames, points, cuts)
    sizes = [None if v is None else _len(v) for _, v in steps]
    who, out = f"{group} {part}", []
    fast = [(steps[i][0], s * fps) for i, s in enumerate(sizes) if s is not None and s * fps > limit]
    if fast:
        f, top = max(fast, key=lambda item: item[1])
        out.append(finding("motion", f"{who} moves too fast: {top:.1f} m/s into frame {f} (limit {limit}; "
                           f"{span([f for f, _ in fast])})", top / limit, [f for f, _ in fast], kind="fast", group=group,
                           part=part))
    jumps = spikes(sizes, SPIKE_STEP_M, 0.01)
    if jumps:
        at = [steps[i][0] for i in jumps]
        top = max(jumps, key=lambda i: sizes[i])
        out.append(finding("motion", f"{who} jumps: {cm(sizes[top])} in one step into frame {steps[top][0]}, over "
                           f"{SPIKE_RATIO:.0f} times the steps around it ({span(at)})", sizes[top] * fps / limit, at,
                           kind="spike", group=group, part=part))
    popped = []
    for i in range(len(steps) - 1):
        (f, a), (_, b) = steps[i], steps[i + 1]
        if a is None or b is None or min(_len(a), _len(b)) < POP_STEP_M:
            continue
        cosine = sum(x * y for x, y in zip(a, b)) / (_len(a) * _len(b))
        back = _len([x + y for x, y in zip(a, b)])
        if cosine < -0.7 and back <= 0.4 * min(_len(a), _len(b)):
            popped.append((f, min(_len(a), _len(b))))
    if popped:
        f, top = max(popped, key=lambda item: item[1])
        out.append(finding("motion", f"{who} pops for one frame: {cm(top)} out and back at frame {f} "
                           f"({span([f for f, _ in popped])})", top * fps / limit, [f for f, _ in popped], kind="pop",
                           group=group, part=part))
    shaking, widest, axes, count = set(), 0.0, [], 0
    for axis in range(3):
        flips = [i for i in range(len(steps) - 1)
                 if steps[i][1] is not None and steps[i + 1][1] is not None and steps[i][1][axis] * steps[i + 1][1][axis] < 0
                 and min(abs(steps[i][1][axis]), abs(steps[i + 1][1][axis])) >= JITTER_STEP_M]
        held = windows(flips)
        if held:
            axes.append("xyz"[axis])
            count += len(held)
            for i in held:
                shaking.add(steps[i][0])
                widest = max(widest, abs(steps[i][1][axis]), abs(steps[i + 1][1][axis]))
    if shaking:
        out.append(finding("motion", f"{who} shakes: {count} direction reversals on {'/'.join(axes)}, steps up to "
                           f"{cm(widest)}, turning at frames {span(shaking).split(' ', 1)[1]}", widest * fps / limit,
                           shaking, kind="jitter", group=group, part=part))
    return out


def judge_turns(group, part, turns, fps) -> list:
    """`turns`: [{frame, deg, axis}] per step (frame stepped into); a missing step is simply not listed."""
    if not turns:
        return []
    who, out = f"{group} {part}", []
    limit = TURN_LIMIT_DPS / fps
    fast = [t for t in turns if t["deg"] > limit]
    if fast:
        top = max(fast, key=lambda t: t["deg"])
        out.append(finding("motion", f"{who} turns too fast: {top['deg']:.0f} deg into frame {top['frame']} (limit "
                           f"{limit:.0f} a frame; {span([t['frame'] for t in fast])})", top["deg"] / limit,
                           [t["frame"] for t in fast], kind="turn-fast", group=group, part=part))
    jumps = spikes([t["deg"] for t in turns], POP_DEG, 1.0)
    if jumps:
        top = max((turns[i] for i in jumps), key=lambda t: t["deg"])
        at = [turns[i]["frame"] for i in jumps]
        out.append(finding("motion", f"{who} flips: turns {top['deg']:.0f} deg in one step into frame {top['frame']} "
                           f"({span(at)})", top["deg"] / limit, at, kind="turn-pop", group=group, part=part))
    flips = []
    for i in range(len(turns) - 1):
        a, b = turns[i], turns[i + 1]
        if (b["frame"] - a["frame"] == 1 and min(a["deg"], b["deg"]) >= JITTER_DEG
                and sum(x * y for x, y in zip(a["axis"], b["axis"])) < -0.5):
            flips.append(i)
    held = windows(flips)
    if held:
        at = [turns[i]["frame"] for i in held]
        widest = max(max(turns[i]["deg"], turns[i + 1]["deg"]) for i in held)
        out.append(finding("motion", f"{who} twitches: turns back and forth up to {widest:.0f} deg a frame (turning at "
                           f"frames {span(at).split(' ', 1)[1]})", widest / limit, at, kind="turn-jitter", group=group,
                           part=part))
    return out


def judge_motion(motion, frames, fps, cuts=(), fast=()) -> list:
    """motion: {group: {"points": {part: [...]}, "turns": {part: [...]}, "deform": {part: [share or None]}}}. A group
    in `fast` is meant to move fast (a runner, a blow): its speed limits are off, jumps, pops, flips and shaking stay."""
    out = []
    for group, data in sorted(motion.items()):
        for part, points in sorted(data.get("points", {}).items()):
            out += judge_track(group, part, frames, points, fps, cuts)
        for part, turns in sorted(data.get("turns", {}).items()):
            out += judge_turns(group, part, [t for t in turns if t["frame"] not in cuts], fps)
        for part, shares in sorted(data.get("deform", {}).items()):
            bad = [(f, s) for f, s in zip(frames, shares) if s is not None and s > DEFORM_LIMIT]
            if bad:
                f, top = max(bad, key=lambda item: item[1])
                out.append(finding("motion", f"{group} {part} loses its shape: off by {top:.0%} of its size at frame {f} "
                                   f"({span([f for f, _ in bad])})", top / DEFORM_LIMIT, [f for f, _ in bad],
                                   kind="deform", group=group, part=part))
    out = [f for f in out if not (f["group"] in fast and f["kind"] in ("fast", "turn-fast"))]
    return sorted(out, key=lambda f: -f["severity"])


def peak_speeds(motion, frames, fps, cuts=()) -> dict:
    """{(group, part): (metres a second, the frame stepped into)}."""
    out = {}
    for group, data in motion.items():
        for part, points in data.get("points", {}).items():
            steps = [(_len(v) * fps, f) for f, v in steps_of(frames, points, cuts) if v is not None]
            if steps:
                out[(group, part)] = max(steps)
    return out


def judge_attach(rows, limit=DETACH_M) -> tuple:
    """(faults, notes). A gap is a fault when it is there even counting see-through layers; one only between painted
    surfaces is noted for a look."""
    keys = {}
    for r in rows:
        if r["gap_m"] > limit:
            keys.setdefault((r["group"], r["child"], r["parent"]), []).append(r)
    out, notes = [], []
    for (group, child, parent), listed in keys.items():
        top = max(listed, key=lambda r: r["gap_m"])
        frames = [r["frame"] for r in listed]
        every = max(r.get("gap_all_m", r["gap_m"]) for r in listed)
        both = f"; {cm(every)} counting see-through layers" if every < top["gap_m"] - 0.002 else ""
        text = (f"{group} {child} comes away from its {parent}: {cm(top['gap_m'])} between painted surfaces at frame "
                f"{top['frame']} ({span(frames)}){both}")
        if every > limit:
            out.append(finding("hands", text, top["gap_m"], frames))
        else:
            notes.append(text + ": under the limit with those layers, so look at it in a render (no fault)")
    return sorted(out, key=lambda f: -f["severity"]), notes


def parse_hold(text) -> tuple:
    """"group.hand.R,other": (group, hand, other)."""
    sides = [s.strip() for s in text.split(",")]
    if len(sides) != 2 or not all(sides) or not re.fullmatch(r".+\.hand\.[LR]", sides[0]):
        raise ClipError(f"--hold is \"group.hand.R,otherGroup\", not {text!r}")
    group, hand = sides[0].split(".", 1)
    return group, hand, sides[1]


def judge_hands(rows, holds=(), limit=HOLD_GAP_M) -> tuple:
    """(faults, notes). `holds`: ["group.hand.R,other"]: that hand must touch that group in every frame."""
    keys = {}
    for r in rows:
        keys.setdefault((r["group"], r["hand"], r["other"]), []).append(r)
    wanted = [parse_hold(text) for text in holds]
    faults, notes = [], []
    for key in wanted:
        if key not in keys:
            raise ClipError(f"--hold {key[0]}.{key[1]},{key[2]}: no such hand was measured (measured: "
                            f"{', '.join(sorted(f'{g}.{h},{o}' for g, h, o in keys)) or 'none'})")
    for (group, hand, other), listed in sorted(keys.items()):
        touching = [r["frame"] for r in listed if r["gap_m"] <= limit]
        away = [r for r in listed if r["gap_m"] > limit]
        top = max(listed, key=lambda r: r.get("depth_m", 0.0))
        deepest = top.get("depth_m", 0.0)
        line = f"{group} {hand} touches {other} in {len(touching)} of {len(listed)} frames"
        if away:
            line += f", up to {cm(max(r['gap_m'] for r in away))} away"
        if deepest > 0:
            line += f", sinks up to {deep(top)} into it"
        notes.append(line)
        if (group, hand, other) in wanted and away:
            top = max(away, key=lambda r: r["gap_m"])
            frames = [r["frame"] for r in away]
            faults.append(finding("hands", f"{group} {hand} should hold {other} but is {cm(top['gap_m'])} away at frame "
                                  f"{top['frame']} ({span(frames)})", top["gap_m"], frames))
    return faults, notes


# ---------------------------------------------------------------- all together

CHECKS = ("clipping", "self", "hands", "motion", "overlay", "size", "texture", "visibility")


def judge(report, tolerance=TOLERANCE_M, allows=(), holds=(), main=(), sizes=None, fast=(), camera_only=False) -> dict:
    """The report with "faults", "meant", "notes", "not_run" and "exit" added. A part of the measurements that is
    missing is listed as not run. camera_only: an overlap the camera never sees is noted, not a fault."""
    if report.get("schema") != SCHEMA:
        raise ClipError(f"report schema must be {SCHEMA}")
    allows = [parse_allow(a) if isinstance(a, str) else a for a in allows]
    faults, meant, notes = [], [], list(report.get("notes_measured", []))
    not_run = list(report.get("not_run_measured", []))
    groups = report.get("groups", {})

    def have(key, check):
        if report.get(key) is None:
            not_run.append(f"{check}: no measurements in the report")
            return False
        return True

    if have("pairs", "clipping between groups"):
        found, meant = judge_clipping(report["pairs"], tolerance, allows)
        if camera_only:
            hidden = [f for f in found if f.get("seen") is False]
            found = [f for f in found if f.get("seen") is not False]
            notes += [f"not judged (camera only): {f['text']}" for f in hidden]
            # "not run is never a pass": what was left unjudged keeps the exit code at 2
            not_run += [f"clipping not judged (camera only): {f['text']}" for f in hidden]
            if not any("seen" in r for r in report["pairs"]):
                not_run.append("camera only: the report has no camera answers for the overlaps (measure again)")
        faults += found
    if have("self", "own-body clipping"):
        faults += judge_self(report["self"])
    if have("attach", "joined parts"):
        found, said = judge_attach(report["attach"])
        faults, notes = faults + found, notes + said
    if have("hands", "hands"):
        found, said = judge_hands(report["hands"], holds)
        faults, notes = faults + found, notes + said
    if have("motion", "motion"):
        unknown = sorted(set(fast) - set(groups))
        if unknown:
            raise ClipError(f"--fast {', '.join(unknown)}: no such group ({', '.join(sorted(groups))})")
        cuts = set(report.get("cuts", []))
        faults += judge_motion(report["motion"], report["all_frames"], report["fps"], cuts, set(fast))
        peaks = peak_speeds(report["motion"], report["all_frames"], report["fps"], cuts)
        for group in sorted(report["motion"]):
            mine = [f"{part} {speed:.1f} (frame {frame})" for (g, part), (speed, frame) in sorted(peaks.items()) if g == group]
            if mine:
                notes.append(f"{group} fastest, m/s: {', '.join(mine)}" + ("; meant to move fast" if group in fast else ""))
        if len(report["all_frames"]) < 3:
            not_run.append("motion: fewer than 3 frames")
    if have("overlays", "flicker"):
        found, said = judge_overlays(report["overlays"])
        faults, notes = faults + found, notes + said
    if have("sizes", "sizes"):
        found, said, missing = judge_sizes(report["sizes"], sizes or load_sizes())
        faults, notes, not_run = faults + found, notes + said, not_run + missing
    if have("textures", "textures"):
        faults += judge_textures(report["textures"])
    if have("visibility", "visibility"):
        parked = []
        for name, away in report.get("prop_distance_m", {}).items():
            if away is not None and away > PARKED_M:
                parked.append(name)
                notes.append(f"{name} is put away {away:.0f} m or more from every person in every frame: treated as not "
                             "in this shot, its sight and clipping are not judged")
        wanted = {n for n, g in groups.items() if g.get("kind") in ("actor", "prop")} | set(main)
        unknown = sorted(set(main) - set(groups))
        if unknown:
            raise ClipError(f"--main {', '.join(unknown)}: no such group ({', '.join(sorted(groups))})")
        found, said = judge_visibility(report["visibility"], wanted - set(parked), parked)
        faults, notes = faults + found, notes + said
    not_run = list(dict.fromkeys(not_run))
    order = {c: i for i, c in enumerate(CHECKS)}
    faults.sort(key=lambda f: (order.get(f["check"], 99), 1 if f.get("seen") is False else 0, -f["severity"]))
    clip = [f for f in faults if f["check"] == "clipping" and "seen" in f]
    report["clipping_seen"] = {"seen": sum(1 for f in clip if f["seen"]), "hidden": sum(1 for f in clip if not f["seen"])}
    report.update(faults=faults, meant=meant, notes=notes, not_run=not_run,
                  limits={"tolerance_m": tolerance, "allowed_max_m": ALLOWED_MAX_M, "self_m": SELF_M,
                          "speed_m_s": SPEED_LIMIT, "allow": [list(a) for a in allows], "hold": list(holds),
                          "main": sorted(main), "fast": sorted(fast), "camera_only": bool(camera_only)})
    report["exit"] = exit_code(report)
    return report


def exit_code(report) -> int:
    """1 faults found; 2 nothing failed but something was not run; 0 clean."""
    if report.get("faults"):
        return 1
    return 2 if report.get("not_run") else 0


def note_order(text) -> int:
    for rank, word in enumerate((" touches ", "painted surfaces", "put away", " in frame", "fastest")):
        if word in text:
            return rank
    return 9


def summary(report, most=5, most_notes=8) -> str:
    lines = [f"clipcheck: {Path(report.get('scene', '?')).name}, {len(report.get('frames', []))} frames "
             f"(motion on {len(report.get('all_frames', []))}), groups: {', '.join(sorted(report.get('groups', {})))}"]
    faults = report.get("faults", [])
    if not faults:
        lines.append("No fault found." if not report.get("not_run") else
                     "No fault found in what was run: NOT a pass, see not run.")
    for check in CHECKS:
        mine = [f for f in faults if f["check"] == check]
        if mine:
            lines.append(f"{check.upper()} ({len(mine)})")
            if check == "clipping" and report.get("clipping_seen", {}).get("hidden"):
                lines.append(f"  seen by the camera: {report['clipping_seen']['seen']}, hidden from it: "
                             f"{report['clipping_seen']['hidden']} (hidden ones are listed last)")
            lines += [f"  - {f['text']}" for f in mine[:most]]
            if len(mine) > most:
                lines.append(f"  ... and {len(mine) - most} more in the report")
    if report.get("meant"):
        lines.append(f"MEANT CONTACT, allowed ({len(report['meant'])})")
        lines += [f"  - {f['text']}" for f in report["meant"][:most]]
    if report.get("not_run"):
        lines.append(f"NOT RUN ({len(report['not_run'])})")
        lines += [f"  - {t}" for t in report["not_run"][:most]]
        if len(report["not_run"]) > most:
            lines.append(f"  ... and {len(report['not_run']) - most} more in the report")
    if report.get("notes"):
        lines.append("NOTES")
        notes = sorted(report["notes"], key=note_order)
        lines += [f"  - {t}" for t in notes[:most_notes]]
        if len(notes) > most_notes:
            lines.append(f"  ... and {len(notes) - most_notes} more in the report")
    return "\n".join(lines)


def contact_table(report) -> list:
    """Per frame, the first actor against the held figure: each pair of parts and its depth."""
    pair = report.get("pair")
    if not pair:
        return ["no actor and figure pair in this scene"]
    a, b = pair
    lines = [f"frame | {a} part > {b} part, depth in cm (deepest first; + = through the middle, the least it can be)"]
    for f in report["all_frames"]:
        rows = [r for r in report.get("pairs", []) if r["frame"] == f and {r["a"], r["b"]} == {a, b}]
        cells = []
        for r in sorted(rows, key=lambda r: -r["depth_m"]):
            mine, theirs = (r["pa"], r["pb"]) if r["a"] == a else (r["pb"], r["pa"])
            cells.append(f"{mine}>{theirs} {r['depth_m'] * 100:.1f}" + ("+" if r.get("capped") else ""))
        lines.append(f"{f:5d} | " + (", ".join(cells) if cells else "no overlap"))
    return lines


def hands_table(report) -> list:
    rows = report.get("hands") or []
    keys = sorted({(r["group"], r["hand"], r["other"]) for r in rows})
    if not keys:
        return ["no hands measured against another person"]
    lines = ["frame | " + " | ".join(f"{g} {h}: nearest part of {o}, gap or -depth in cm" for g, h, o in keys)]
    for f in report["all_frames"]:
        cells = []
        for g, h, o in keys:
            r = next((r for r in rows if r["frame"] == f and (r["group"], r["hand"], r["other"]) == (g, h, o)), None)
            if r is None:
                cells.append("-")
            else:
                value = -r["depth_m"] if r.get("depth_m", 0) > 0 else r["gap_m"]
                cells.append(f"{r['part']} {value * 100:+.1f}" + ("+" if r.get("capped") else ""))
        lines.append(f"{f:5d} | " + " | ".join(cells))
    return lines


def motion_table(report) -> list:
    motion, frames, fps = report.get("motion") or {}, report.get("all_frames", []), report.get("fps", 30)
    cuts = set(report.get("cuts", []))
    cols = [(g, p) for g in sorted(motion) for p in ("head", "hand.L", "hand.R", "body") if p in motion[g].get("points", {})]
    if not cols:
        return ["no motion measured"]
    lines = ["into frame | speed m/s (pixels a frame) [turn deg]: " + " | ".join(f"{g} {p}" for g, p in cols)]
    speeds = {}
    for g, p in cols:
        speeds[(g, p)] = dict(steps_of(frames, motion[g]["points"][p], cuts))
    for i, f in enumerate(frames[1:], 1):
        cells = []
        for g, p in cols:
            v = speeds[(g, p)].get(f)
            if v is None:
                cells.append("cut" if f in cuts else "-")
                continue
            cell = f"{_len(v) * fps:.2f}"
            screen = motion[g].get("screen", {}).get(p)
            if screen and screen[i] is not None and screen[i - 1] is not None:
                cell += f" ({_len(_sub(screen[i], screen[i - 1])):.0f})"
            turn = next((t for t in motion[g].get("turns", {}).get(p, []) if t["frame"] == f), None)
            if turn:
                cell += f" [{turn['deg']:.0f}]"
            cells.append(cell)
        lines.append(f"{f:10d} | " + " | ".join(cells))
    return lines


def frames_for(spec) -> list:
    """Every frame of a short take; for a long one the ends and a spread of each shot (as bfs.realcheck)."""
    count = takes.frame_count(spec)
    return list(range(1, count + 1)) if count <= ALL_FRAMES_UP_TO else realcheck.check_frames(spec)


def run(take=None, blend=None, frames=None, out=None, pair=None, **options) -> dict:
    if not take and not blend:
        raise ClipError("give --take or --blend")
    if not out:
        raise ClipError("give --out, a new file under projects\\")
    spec = takes.load(take) if take else None
    scene = Path(blend).resolve() if blend else takes.names(spec)["scene"]
    if not scene.is_file():
        raise ClipError(f"no scene {scene}: build the take first")
    out = Path(out)
    out = (out if out.is_absolute() else paths.repo_root() / out).resolve()
    saveguard.check_write_path(out)
    for text in options.get("allows", ()):
        parse_allow(text)
    for text in options.get("holds", ()):
        parse_hold(text)
    passed = ["--blend", scene, "--report", out]
    if take:
        passed += ["--take", Path(take).resolve()]
    if frames:
        passed += ["--frames", ",".join(str(f) for f in frames)]
    elif spec:
        passed += ["--frames", ",".join(str(f) for f in frames_for(spec))]
    if pair:
        passed += ["--pair", pair]
    result = blender_run.run(SCRIPT, passed, timeout=3600)
    if not result.ok or not out.is_file():
        raise ClipError(f"Blender failed; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    try:
        report = judge(json.loads(out.read_text(encoding="utf-8")), **options)
    except ClipError as exc:
        raise ClipError(f"{exc}\nthe measurements are kept in {out}: judge them again (judge --report, no Blender)") from exc
    report["file"] = str(out)
    saveguard.prepare_write(out, allow_overwrite=True).write_text(json.dumps(report), encoding="utf-8")   # our own new file
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.clipcheck")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("scene")
    s.add_argument("--take")
    s.add_argument("--blend")
    s.add_argument("--frames", help="frames for the slow checks, e.g. 1,5,9 (motion and the actor pair use every frame)")
    s.add_argument("--pair", help="actor,figure for the per-frame tables (default: the first actor and the figure 'held')")
    j = sub.add_parser("judge")
    j.add_argument("--report", required=True)
    for p in (s, j):
        p.add_argument("--out", required=True)
        p.add_argument("--tolerance", type=float, default=TOLERANCE_M)
        p.add_argument("--allow", action="append", default=[])
        p.add_argument("--hold", action="append", default=[])
        p.add_argument("--main", action="append", default=[])
        p.add_argument("--fast", action="append", default=[], help="a group meant to move fast: no speed limits for it")
        p.add_argument("--camera-only", action="store_true", help="an overlap the take camera never sees is noted, not a fault")
    t = sub.add_parser("table")
    t.add_argument("--report", required=True)
    t.add_argument("--part", choices=("contact", "hands", "motion", "all"), default="all")
    args = ap.parse_args(argv)
    try:
        if args.command == "table":
            report = json.loads(Path(args.report).read_text(encoding="utf-8"))
            for name, make in (("contact", contact_table), ("hands", hands_table), ("motion", motion_table)):
                if args.part in (name, "all"):
                    print("\n".join(make(report)) + "\n")
            return 0
        options = dict(tolerance=args.tolerance, allows=args.allow, holds=args.hold, main=args.main, fast=args.fast,
                       camera_only=args.camera_only)
        if args.command == "judge":
            report = judge(json.loads(Path(args.report).read_text(encoding="utf-8")), **options)
            report["file"] = str(saveguard.prepare_write(args.out))
            Path(report["file"]).write_text(json.dumps(report), encoding="utf-8")
        else:
            frames = [int(v) for v in args.frames.split(",")] if args.frames else None
            report = run(args.take, args.blend, frames, args.out, args.pair, **options)
        text = summary(report) + f"\nreport: {report['file']}\nexit {report['exit']}"
        encoding = sys.stdout.encoding or "utf-8"
        print(text.encode(encoding, "replace").decode(encoding))
        return report["exit"]
    except (ClipError, takes.TakeError, saveguard.SaveGuardError, OSError, ValueError, KeyError,
            blender_run.BlenderNotFound) as exc:
        print(f"clipcheck: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
