"""Night look-dev helpers and a read-only scene audit (Blender side). Learned on SPRA, the owner's wide banner, 2026-12-07.

Audit (read-only, writes one JSON report):
    python -m bfs blender run bfs/blender/night_lookdev.py -- --blend <edited.blend> --out renders/_checks/<name>.json
        [--base <earlier.blend>]

The report gives the active camera (place, angle, lens), every emitting material (colour, resolved strength, objects,
light group), every light by energy, objects moved against --base, and warnings for the traps met on SPRA:
  - a front light group (head, drl, fog, front, low beam) that emits red: front LEDs that copied the tail material;
  - a Math node feeding an emission strength where both inputs are named "Value", so a dump hides which is linked.

Helpers for a look-dev script (import with `sys.path.insert(0, <repo>/bfs/blender)` then `import night_lookdev as nl`):
    nl.set_unlinked(math_node, value)        set the Math input that is not linked
    nl.emission_strength(material)           strength, read through a Math multiply when there is one
    nl.is_volume(obj)                        True for haze or fog boxes (volume output, no surface)
    nl.find_floor(origin)                    first non-volume surface straight below origin: (object, point)
    nl.head_look(rig, bone, face, head, target, max_yaw=80)   turn a head bone so the face points at target
    nl.thin_lights(lights, keep_xy, tol=0.3) energy 0 on every light not near a kept (x, y); returns (on, off)
    nl.aim(obj, location, target)            place an object and point its -Z at target
Nothing here saves a file. Saving stays with bfs.saveguard in the calling script.
"""

import json
import math
import sys
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

FRONT = ("head", "drl", "fog", "front", "lowbeam", "low_beam", "projector")
VOLUME_WORDS = ("haze", "fog_box", "volume", "mist")


def aim(obj, location, target):
    obj.location = location
    obj.rotation_euler = (Vector(target) - Vector(location)).to_track_quat("-Z", "Y").to_euler()


def set_unlinked(node, value):
    """Math nodes name both inputs 'Value'; set the one that is not linked. Returns its index."""
    for i in (0, 1):
        if not node.inputs[i].is_linked:
            node.inputs[i].default_value = value
            return i
    raise ValueError(f"{node.name}: both inputs are linked")


def _emission_nodes(mat):
    if not (mat and mat.use_nodes and mat.node_tree):
        return []
    return [n for n in mat.node_tree.nodes if n.type == "EMISSION"
            or (n.type == "BSDF_PRINCIPLED" and n.inputs.get("Emission Strength") is not None)]


def emission_strength(mat):
    """(colour, strength, note) of the first emitter in mat, reading through a Math multiply on the strength."""
    for n in _emission_nodes(mat):
        if n.type == "EMISSION":
            col, s_in = n.inputs["Color"], n.inputs["Strength"]
        else:
            col, s_in = n.inputs["Emission Color"], n.inputs["Emission Strength"]
        note = ""
        if s_in.is_linked:
            src = s_in.links[0].from_node
            if src.type == "MATH" and src.operation == "MULTIPLY":
                free = [src.inputs[i] for i in (0, 1) if not src.inputs[i].is_linked]
                strength = free[0].default_value if free else None
                note = "strength = driver x Math constant (both Math inputs are named Value)"
            else:
                strength, note = None, f"strength linked from {src.type}"
        else:
            strength = s_in.default_value
        c = None if col.is_linked else [round(x, 3) for x in col.default_value[:3]]
        if strength is not None and strength > 0 and (c is None or max(c) > 0):
            return c, round(float(strength), 3), note
    return None


def is_volume(obj):
    if any(w in obj.name.lower() for w in VOLUME_WORDS):
        return True
    for slot in getattr(obj, "material_slots", []):
        m = slot.material
        if m and m.use_nodes and m.node_tree:
            outs = [n for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL"]
            if outs and all(o.inputs["Volume"].is_linked and not o.inputs["Surface"].is_linked for o in outs):
                return True
    return False


def find_floor(origin, direction=(0, 0, -1), max_hits=8):
    """First surface along direction that is not a haze or fog volume. A ray from inside a volume box hits its inner
    wall first: the loop steps past it."""
    sc = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    o, d = Vector(origin), Vector(direction).normalized()
    for _ in range(max_hits):
        hit, loc, _n, _i, obj, _m = sc.ray_cast(dg, o, d)
        if not hit:
            return None, None
        if not is_volume(obj):
            return obj, loc
        o = loc + d * 1e-3
    return None, None


def head_look(rig, bone, face_obj, head_obj, target, max_yaw=80.0, max_pitch=25.0):
    """Turn rig's pose bone so the face (centre of face_obj minus centre of head_obj) points at target.
    Rotates about the bone's world head point; keyframes the bone when the rig has an action (or the action wins)."""
    def centre(o):
        pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
        return sum(pts, Vector()) / len(pts)
    pb = rig.pose.bones[bone]
    hc, fc = centre(head_obj), centre(face_obj)
    f = (fc - hc).normalized()
    t = (Vector(target) - hc).normalized()
    yaw = math.atan2(t.y, t.x) - math.atan2(f.y, f.x)
    yaw = (yaw + math.pi) % (2 * math.pi) - math.pi
    pitch = math.asin(max(-1, min(1, t.z))) - math.asin(max(-1, min(1, f.z)))
    yaw = max(-math.radians(max_yaw), min(math.radians(max_yaw), yaw))
    pitch = max(-math.radians(max_pitch), min(math.radians(max_pitch), pitch))
    pivot = rig.matrix_world @ pb.head
    side = Vector((-f.y, f.x, 0)).normalized()
    rot = Matrix.Rotation(yaw, 4, "Z") @ Matrix.Rotation(-pitch, 4, side)
    rw = Matrix.Translation(pivot) @ rot @ Matrix.Translation(-pivot)
    pb.matrix = rig.matrix_world.inverted() @ rw @ rig.matrix_world @ pb.matrix
    if rig.animation_data and rig.animation_data.action:
        pb.keyframe_insert("rotation_quaternion" if pb.rotation_mode == "QUATERNION" else "rotation_euler")
    bpy.context.view_layer.update()
    return math.degrees(yaw), math.degrees(pitch)


def thin_lights(lights, keep_xy, tol=0.3):
    """Energy 0 on each light whose (x, y) is not within tol of a kept point. Returns (on, off)."""
    on = off = 0
    for L in lights:
        p = L.matrix_world.translation
        if any(math.hypot(p.x - x, p.y - y) <= tol for x, y in keep_xy):
            on += 1
        else:
            L.data.energy = 0.0
            off += 1
    return on, off


def _group(obj):
    g = obj.get("bfs_light_group")
    return str(g) if g is not None else ""


def audit(base_positions=None):
    sc = bpy.context.scene
    cam = sc.camera
    rep = {"blend": bpy.data.filepath, "camera": None, "emitters": [], "lights": [], "moved": [], "warnings": []}
    if cam:
        e = cam.matrix_world.to_euler()
        rep["camera"] = {"name": cam.name, "location": [round(v, 3) for v in cam.matrix_world.translation],
                         "rotation_deg": [round(math.degrees(v), 1) for v in e],
                         "lens_mm": round(cam.data.lens, 1) if cam.type == "CAMERA" else None}
    users = {}
    for o in sc.objects:
        for slot in getattr(o, "material_slots", []):
            if slot.material:
                users.setdefault(slot.material.name, []).append(o)
    for name, objs in sorted(users.items()):
        mat = bpy.data.materials[name]
        res = emission_strength(mat)
        if not res:
            continue
        colour, strength, note = res
        groups = sorted({_group(o) for o in objs} - {""})
        rep["emitters"].append({"material": name, "colour": colour, "strength": strength, "note": note,
                                "objects": len(objs), "groups": groups})
        words = (name + " " + " ".join(groups)).lower()
        if colour and any(w in words for w in FRONT) and colour[0] > 0.6 and colour[0] > 3 * max(colour[1], colour[2]):
            rep["warnings"].append(f"{name}: a front light emits red {colour} (copied from the tail material?)")
        if note.startswith("strength = driver"):
            rep.setdefault("math_driven", []).append(name)
    if rep.get("math_driven"):
        rep["warnings"].append(f"{len(rep['math_driven'])} emitter(s) take their strength from a Math multiply whose "
                               "inputs are both named Value (see math_driven): change it with set_unlinked()")
    for L in sorted((o for o in sc.objects if o.type == "LIGHT"), key=lambda o: -o.data.energy):
        rep["lights"].append({"name": L.name, "type": L.data.type, "energy": round(L.data.energy, 2),
                              "colour": [round(c, 3) for c in L.data.color],
                              "location": [round(v, 2) for v in L.matrix_world.translation]})
    rep["lights_on"] = sum(1 for x in rep["lights"] if x["energy"] > 0)
    if base_positions:
        for o in sc.objects:
            b = base_positions.get(o.name)
            if b is None:
                continue
            d = (o.matrix_world.translation - Vector(b)).length
            if d > 1e-3:
                rep["moved"].append({"name": o.name, "moved_m": round(d, 3)})
        rep["moved"].sort(key=lambda r: -r["moved_m"])
    return rep


def positions(path):
    bpy.ops.wm.open_mainfile(filepath=str(path))
    return {o.name: list(o.matrix_world.translation) for o in bpy.context.scene.objects}


def main():
    a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    def arg(k):
        return a[a.index(k) + 1] if k in a else None
    blend, out, base = arg("--blend"), arg("--out"), arg("--base")
    if not blend or not out:
        raise SystemExit("--blend and --out are required")
    out = Path(out)
    if not out.is_absolute():
        out = Path(__file__).resolve().parents[2] / out
    if out.exists():
        raise SystemExit(f"refused: {out} exists")
    base_pos = positions(base) if base else None
    bpy.ops.wm.open_mainfile(filepath=str(blend))
    rep = audit(base_pos)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=1))
    print("BFS_NIGHT_AUDIT", json.dumps({"camera": rep["camera"], "emitters": len(rep["emitters"]),
                                         "lights_on": rep["lights_on"], "moved": len(rep["moved"]),
                                         "warnings": rep["warnings"]}))


if __name__ == "__main__":
    main()
