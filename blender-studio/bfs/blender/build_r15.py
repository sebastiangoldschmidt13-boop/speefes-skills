"""Build the Roblox R15 character from the sizes and joints measured on this PC, headless.

blender -b --factory-startup --python build_r15.py -- --out library\\characters\\CHR-00N_roblox-r15_v001.blend
        [--data data\\measured\\roblox-r15.json] [--preview <png>] [--report <json>]

The measurements come from the installed Roblox Studio (`python -m bfs.rbxm extract`). The parts are boxes of the
file's sizes at the file's places, the head a rounded cylinder of its shown size, the eyes our own two dark ovals.
No Roblox mesh or texture is copied. Bone names are the R15 part names, so the maps and a Roblox export find them.
Roblox axes (Y up, facing -Z) are turned, not mirrored, into ours (Z up, facing -Y, the character's left on +X).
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

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

import apply_clip  # noqa: E402
import charlib as cl  # noqa: E402
from bfs import clips, naming, paths, rbxm, saveguard  # noqa: E402

# part -> bone parent; parents come first
PARENT = {
    "HumanoidRootPart": None, "LowerTorso": "HumanoidRootPart", "UpperTorso": "LowerTorso", "Head": "UpperTorso",
    "LeftUpperArm": "UpperTorso", "LeftLowerArm": "LeftUpperArm", "LeftHand": "LeftLowerArm",
    "RightUpperArm": "UpperTorso", "RightLowerArm": "RightUpperArm", "RightHand": "RightLowerArm",
    "LeftUpperLeg": "LowerTorso", "LeftLowerLeg": "LeftUpperLeg", "LeftFoot": "LeftLowerLeg",
    "RightUpperLeg": "LowerTorso", "RightLowerLeg": "RightUpperLeg", "RightFoot": "RightLowerLeg",
}
COLOURS = {"skin": (0.97, 0.78, 0.25, 1), "shirt": (0.03, 0.14, 0.62, 1), "pants": (0.09, 0.34, 0.1, 1),
           "eye": (0.015, 0.012, 0.012, 1)}
PART_COLOUR = {"Head": "skin", "UpperTorso": "shirt", "LowerTorso": "pants",
               **{f"{s}{p}": c for s in ("Left", "Right")
                  for p, c in (("UpperArm", "skin"), ("LowerArm", "skin"), ("Hand", "skin"), ("UpperLeg", "pants"),
                               ("LowerLeg", "pants"), ("Foot", "pants"))}}
# each step down a limb is a hair narrower, so overlapping boxes never share a face
SHRINK = {"UpperArm": 0.996, "LowerArm": 0.992, "Hand": 0.988, "UpperLeg": 0.996, "LowerLeg": 0.992, "Foot": 0.988}
EYE_X, EYE_Z, EYE_W, EYE_H = 0.22, 0.12, 0.13, 0.2          # studs, from the head's centre: our own face
HEAD_EDGE = 0.18                                            # studs of rounding at the head's top and bottom


def to_blender(p, k):
    """A Roblox point (studs) in our axes (metres). The matrix [[-1,0,0],[0,0,1],[0,1,0]] has determinant +1."""
    return Vector((-p[0] * k, p[2] * k, p[1] * k))


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"data": str(rbxm.MEASURED), "out": None, "preview": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not opts["out"]:
        raise SystemExit("--out is required")
    return opts


def rounded_head(builder, bone, centre, radius, half, edge, mat, around=32, steps=5):
    """A cylinder standing along Z with rounded top and bottom edges."""
    profile = [(0.0, -half)]
    for i in range(steps + 1):
        a = -math.pi / 2 + (math.pi / 2) * i / steps
        profile.append((radius - edge + edge * math.cos(a), -half + edge + edge * math.sin(a)))
    for i in range(steps + 1):
        a = (math.pi / 2) * i / steps
        profile.append((radius - edge + edge * math.cos(a), half - edge + edge * math.sin(a)))
    profile.append((0.0, half))
    bm = builder.bm
    rings = []
    for r, z in profile:
        if r < 1e-9:
            rings.append([bm.verts.new(centre + Vector((0.0, 0.0, z)))])
        else:
            rings.append([bm.verts.new(centre + Vector((r * math.sin(2 * math.pi * j / around),
                                                        -r * math.cos(2 * math.pi * j / around), z)))
                          for j in range(around)])
    faces = []
    for low, high in zip(rings, rings[1:]):
        for j in range(around):
            k = (j + 1) % around
            if len(low) == 1:
                faces.append(bm.faces.new((low[0], high[k], high[j])))
            elif len(high) == 1:
                faces.append(bm.faces.new((low[j], low[k], high[0])))
            else:
                faces.append(bm.faces.new((low[j], low[k], high[k], high[j])))
    bmesh.ops.recalc_face_normals(bm, faces=faces)
    verts = [v for ring in rings for v in ring]
    builder._finish(verts, bone, mat)
    for f in faces:
        f.smooth = True
    return verts


def build(data):
    k = data["metres_per_stud"]
    parts, joints = data["parts"], {j["name"]: j["at"] for j in data["joints"]}
    order = list(PARENT)
    if set(order) != set(parts):
        raise SystemExit(f"the measured parts are not R15: {sorted(set(parts) ^ set(order))}")
    b = cl.Builder(order)
    mats = {n: b.material(n, c) for n, c in COLOURS.items()}
    for name in order:
        if name in ("HumanoidRootPart", "Head"):
            continue
        sx, sy, sz = parts[name]["size"]
        f = next((v for key, v in SHRINK.items() if name.endswith(key)), 1.0)
        c = to_blender(parts[name]["centre"], k)
        b.box(name, c - Vector((0, 0, sy * k / 2)), c + Vector((0, 0, sy * k / 2)), sx * k * f, sz * k * f,
              mats[PART_COLOUR[name]])
    head = parts["Head"]
    shown = head.get("shown_size") or head["size"]
    centre = to_blender(head["centre"], k)
    radius, half = shown[0] * k / 2, shown[1] * k / 2
    rounded_head(b, "Head", centre, radius, half, HEAD_EDGE * k, mats["skin"])
    for sign in (1, -1):
        x = sign * EYE_X * k
        y = -math.sqrt(radius * radius - x * x)
        turn = Matrix.Rotation(math.asin(x / radius), 4, "Z")          # lie on the curve of the head
        m = Matrix.Translation(centre + Vector((x, y, EYE_Z * k))) @ turn @ Matrix.Diagonal(
            (EYE_W * k / 2, 0.005 * k, EYE_H * k / 2, 1.0))
        res = bmesh.ops.create_uvsphere(b.bm, u_segments=20, v_segments=12, radius=1.0, matrix=m)
        b._finish(res["verts"], "Head", mats["eye"])

    at = lambda joint: to_blender(joints[joint], k)
    low = lambda part: to_blender(parts[part]["centre"], k) - Vector((0, 0, parts[part]["size"][1] * k / 2))
    root = to_blender(parts["HumanoidRootPart"]["centre"], k)
    bones = {
        "HumanoidRootPart": (root, root + Vector((0, -0.8 * k, 0))),
        "LowerTorso": (at("Root"), at("Waist")),
        "UpperTorso": (at("Waist"), at("Neck")),
        "Head": (at("Neck"), centre + Vector((0, 0, half))),
    }
    for side in ("Left", "Right"):
        bones[f"{side}UpperArm"] = (at(f"{side}Shoulder"), at(f"{side}Elbow"))
        bones[f"{side}LowerArm"] = (at(f"{side}Elbow"), at(f"{side}Wrist"))
        bones[f"{side}Hand"] = (at(f"{side}Wrist"), low(f"{side}Hand"))
        bones[f"{side}UpperLeg"] = (at(f"{side}Hip"), at(f"{side}Knee"))
        bones[f"{side}LowerLeg"] = (at(f"{side}Knee"), at(f"{side}Ankle"))
        ankle = at(f"{side}Ankle")
        bones[f"{side}Foot"] = (ankle, Vector((ankle.x, ankle.y - 0.5 * k, low(f"{side}Foot").z + 0.05 * k)))
    return b, bones, order


def main():
    opts = parse_args()
    data = rbxm.load_measured(opts["data"])
    out = Path(opts["out"])
    info = naming.classify(out.name, "character-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out is not a valid character file name: {out.name}")
    number, version = int(info["fields"]["number"]), int(info["fields"]["version"])
    char_id = naming.character_id(number)
    preview = Path(opts["preview"]) if opts["preview"] else paths.previews_dir() / (out.stem + ".png")
    report_path = Path(opts["report"]) if opts["report"] else paths.logs_dir() / f"{out.stem}.report.json"
    for target in (out, preview, report_path):
        saveguard.check_write_path(target)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    builder, bones, order = build(data)
    dz = -builder.min_z()
    builder.shift(dz)
    coll = bpy.data.collections.new(char_id)
    scene.collection.children.link(coll)
    arm = cl.make_armature(char_id, bones, dz, coll, order, PARENT)
    mesh, tris = cl.make_mesh_object(char_id, builder, arm, coll, order)
    stats = cl.mesh_stats(mesh)
    arm["bfs_character"] = char_id
    arm["bfs_kind"] = "roblox-r15"
    arm["bfs_slug"] = "roblox-r15"
    arm["bfs_rig"] = "humanoid-r15"
    arm["bfs_height_m"] = stats["height_m"]
    arm["bfs_pose"] = "arms straight down (the R15 rest pose), walk cycle 48 frames at 24 fps"
    arm["bfs_arm_rest_deg"] = 0.0
    arm["bfs_licence"] = ("boxes built here from sizes and joints of the installed Roblox Studio's R15 character; "
                          "Roblox names and proportions belong to Roblox: for Roblox work, kept on this PC")

    walk = clips.load_clip(REPO / "data" / "animations" / "walk-cycle.json")
    done, action = apply_clip.apply_plan(arm, clips.bone_plan(walk), 1, True)
    action.name = f"{char_id}_walk"
    action.use_fake_user = True
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, 48
    shift = cl.walk_proof(mesh, 13)
    cl.reset_pose(arm)

    report = {
        "schema": "bfs.character-build.v1", "id": char_id, "kind": "roblox-r15", "slug": "roblox-r15",
        "version": version, "file": str(out), "preview": str(preview),
        "rig_source": data["source"], "check": data["check"],
        "bones": [bn.name for bn in arm.data.bones], "has_jaw": False,
        "walk_action": action.name, "walk_keyed_bones": sorted(done["keyed"]), "walk_skipped": done["skipped"],
        "walk_max_vertex_shift_m": shift, "walk_frames": 48, "fps": 24, "blender": bpy.app.version_string,
        "parts": builder.part_count, **stats,
    }
    report["triangles"] = tris
    saved = saveguard.safe_save_as(out)
    report["file_bytes"] = saved.stat().st_size
    report["preview_engine"] = cl.render_preview(preview, stats["height_m"], 512)
    saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_CHARACTER_OK", json.dumps({n: report[n] for n in ("id", "kind", "height_m", "triangles", "file")}))


if __name__ == "__main__":
    main()
