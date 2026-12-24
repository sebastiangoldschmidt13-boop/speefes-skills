"""Grow hanging locks where a character's hair is and move them with its head and the wind, headless.

blender -b --factory-startup --python hair_physics.py -- --blend <file with the movement> --map <hair.json>
        --out <projects\\...blend> [--preset realistic-short] [--sides back,left,right] [--locks 3] [--wind none]
        [--seed 1] [--length <share of the head height>] [--colour r,g,b] [--report <json>]

Locks are thin pieces in the hair's own colour on bone chains hairlock.<side>.<n>.<segment>, children of the head, in
an object of their own (BFS_hair); the character's mesh is not touched. The swing is bfs\\hair.py (gravity, lag, wind,
never into the head), keyed for every frame of the file. Give the file after the body and face movement (apply_mood),
since the hair follows it. Saved through bfs.saveguard under projects only, never over a file.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import add_face_parts as parts  # noqa: E402
import apply_clip  # noqa: E402
from bfs import hair, models, paths, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "map": None, "out": None, "preset": "realistic-short", "sides": "back,left,right",
            "locks": "3", "wind": "none", "seed": "1", "length": None, "colour": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["blend"] or not opts["map"] or not opts["out"]:
        raise SystemExit("--blend, --map and --out are required")
    opts["sides"] = [s.strip() for s in opts["sides"].split(",") if s.strip()]
    if not opts["sides"] or any(s not in hair.SIDES for s in opts["sides"]):
        raise SystemExit(f"--sides takes {', '.join(hair.SIDES)}")
    if not 1 <= int(opts["locks"]) <= 6:
        raise SystemExit("--locks is 1 to 6 per side")
    if opts["wind"] not in hair.WINDS:
        raise SystemExit(f"--wind takes {', '.join(hair.WINDS)}")
    return opts


def head_motion(arm, head, first, last):
    """Per frame: the head's tilt away from rest (degrees) and where it is."""
    rows = []
    rest = arm.data.bones[head].matrix_local
    for f in range(first, last + 1):
        bpy.context.scene.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()
        pose = arm.evaluated_get(dg).pose.bones[head]
        turn = (arm.matrix_world @ pose.matrix @ rest.inverted()).to_euler("XYZ")
        at = arm.matrix_world @ pose.head
        rows.append({"pitch": math.degrees(turn.x), "roll": math.degrees(turn.y), "pos": (at.x, at.y, at.z)})
    return rows


def main():
    opts = parse_args()
    preset = hair.load_preset(opts["preset"])
    hair_map = json.loads(Path(opts["map"]).read_text(encoding="utf-8"))
    if hair_map.get("schema") != hair.MAP_SCHEMA:
        raise SystemExit(f"--map must be a {hair.MAP_SCHEMA} file (hair_scan.py)")
    if not hair_map.get("colour") and not opts["colour"]:
        raise SystemExit("the hair map found no hair: give --colour and a map with places, or scan with --face")
    out = Path(opts["out"])
    if out.suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    if paths.library_dir().resolve() in out.resolve().parents:
        raise SystemExit("refused: hair goes on a copy, never into library\\")
    saveguard.check_write_path(out)
    report_path = Path(opts["report"]) if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    bpy.ops.wm.open_mainfile(filepath=models.resolve(str(opts["blend"]), "acting"))
    head = hair_map["head_bone"]
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE" and head in o.data.bones), None)
    if arm is None:
        raise SystemExit(f"no armature with the head bone {head!r}")
    if any(b.name.startswith("hairlock.") for b in arm.data.bones):
        raise SystemExit("this character already has hair locks (nothing was changed)")
    (x0, y0, z0), (x1, y1, z1) = hair_map["head_box"]
    height = z1 - z0
    length = float(opts["length"]) * height if opts["length"] else preset["length"] * height
    segments = int(preset["segments"])
    count = int(opts["locks"])
    rgb = parts.colour(opts["colour"]) if opts["colour"] else tuple(hair_map["colour"])

    arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    bones, boxes, locks = {}, [], []
    mat = parts.material("BFS_hair_colour", rgb)
    for side in opts["sides"]:
        places = hair_map["places"].get(side) or []
        if not places:
            continue
        n = min(count, len(places))
        picks = [places[int((i + 0.5) / n * len(places))] for i in range(n)]
        thick = 0.03 * height
        wide = {"back": (x1 - x0) / n * 0.82, "front": (x1 - x0) / max(n, 3) * 0.45,
                "left": (y1 - y0) / n * 0.5, "right": (y1 - y0) / n * 0.5}[side]
        push = {"back": Vector((0, 1, 0)), "front": Vector((0, -1, 0)), "left": Vector((1, 0, 0)),
                "right": Vector((-1, 0, 0))}[side] * (thick / 2.0)
        for i, place in enumerate(picks, start=1):
            root = Vector((place["x"], place["y"], place["z"])) + push
            seg = length / segments
            parent = head
            names = []
            for k in range(1, segments + 1):
                name = f"hairlock.{side}.{i}.{k}"
                top = root - Vector((0.0, 0.0, (k - 1) * seg))
                bones[name] = (tuple(top), tuple(top - Vector((0.0, 0.0, seg))), parent)
                taper = 1.0 - 0.45 * (k - 1) / segments
                size = ((wide * taper, thick, seg * 1.04) if side in ("back", "front")
                        else (thick, wide * taper, seg * 1.04))
                boxes.append((name, top - Vector((0.0, 0.0, seg / 2.0)), size, mat))
                parent, names = name, names + [name]
            locks.append({"side": side, "bones": names, "root": [round(v, 4) for v in root]})
    if not locks:
        raise SystemExit(f"no places to hang locks on {', '.join(opts['sides'])}: the map has "
                         f"{ {k: len(v) for k, v in hair_map['places'].items()} }")
    arm.data.pose_position = "POSE"
    parts.add_bones(arm, bones)
    parts.part_object("BFS_hair", arm, boxes)

    scene = bpy.context.scene
    first, last = scene.frame_start, scene.frame_end
    motion = head_motion(arm, head, first, last)
    report = {"schema": "bfs.hair-physics.v1", "source_blend": str(opts["blend"]), "preset": preset["id"],
              "wind": opts["wind"], "frames": [first, last], "locks": [], "head_pitch_range_deg":
                  [round(min(m["pitch"] for m in motion), 2), round(max(m["pitch"] for m in motion), 2)]}
    for number, lock in enumerate(locks):
        wind = hair.wind_series(opts["wind"], len(motion), scene.render.fps, int(opts["seed"]) * 101 + number)
        swing = hair.simulate(motion, lock["side"], preset, fps=scene.render.fps, wind=wind)
        axis = hair.SWING[lock["side"]][0]
        for i, row in enumerate(swing):
            for k, name in enumerate(lock["bones"]):
                deg = (row[k], 0.0, 0.0) if axis == "x" else (0.0, row[k], 0.0)
                apply_clip.key_rot(arm.pose.bones[name], deg, first + i)
        lean = []                                        # how far the first segment is from hanging straight down
        for f in range(first, last + 1):
            scene.frame_set(f)
            dg = bpy.context.evaluated_depsgraph_get()
            pb = arm.evaluated_get(dg).pose.bones[lock["bones"][0]]
            d = (arm.matrix_world @ pb.tail - arm.matrix_world @ pb.head).normalized()
            lean.append(math.degrees(d.angle(Vector((0.0, 0.0, -1.0)))))
        report["locks"].append({"side": lock["side"], "name": lock["bones"][0],
                                "largest_bend_deg": round(max(abs(a) for row in swing for a in row), 2),
                                "first_segment_lean_deg": {"mean": round(sum(lean) / len(lean), 2),
                                                           "max": round(max(lean), 2)}})
    report["saved"] = str(saveguard.safe_save_as(out))
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_HAIR_PHYSICS_OK", json.dumps({"locks": len(locks), "saved": report["saved"]}))


main()
