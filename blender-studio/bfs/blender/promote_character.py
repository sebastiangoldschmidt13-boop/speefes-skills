"""Save a finished character from projects\\ into the library as a new character file, headless.

blender -b --factory-startup --python promote_character.py -- --blend <projects\\...blend> --out <library\\characters\\CHR-...>
        --map <face.json> --map-out <library\\characters\\maps\\...json> --slug <slug> [--report <json>]

Every image is packed into the file, so it needs nothing outside the library. The pose is reset and shot actions are
removed; actions kept by the character itself (fake user, such as its walk) stay. Nothing is overwritten.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import naming, saveguard  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "out": None, "map": None, "map-out": None, "slug": None, "report": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    missing = [k for k, v in opts.items() if v is None and k != "report"]
    if missing:
        raise SystemExit("missing --" + ", --".join(missing))
    return opts


def main():
    opts = parse_args()
    out, map_out = Path(opts["out"]), Path(opts["map-out"])
    info = naming.classify(out.name, "character-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out is not a valid character file name: {out.name}")
    saveguard.check_write_path(out)
    saveguard.check_write_path(map_out)
    face_map = json.loads(Path(opts["map"]).read_text(encoding="utf-8"))
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    arm = next((o for o in bpy.data.objects if o.type == "ARMATURE"), None)
    if arm is None:
        raise SystemExit("no armature in the file")
    source_id = arm.get("bfs_character")
    char_id = naming.character_id(int(info["fields"]["number"]))
    cl.reset_pose(arm)
    for action in [a for a in bpy.data.actions if not a.use_fake_user]:
        bpy.data.actions.remove(action)
    for key in bpy.data.shape_keys:
        if key.animation_data:
            key.animation_data.action = None
        for block in key.key_blocks[1:]:
            block.value = 0.0
    packed = []
    for image in bpy.data.images:
        if image.type == "IMAGE" and image.users:
            if not image.packed_file:
                image.pack()
            image.filepath = f"//packed/{image.name}.png"       # the pixels live in the file: no outside path
            packed.append(image.name)
    arm["bfs_character"] = char_id
    arm["bfs_slug"] = opts["slug"]
    arm["bfs_promoted_from"] = f"{source_id} {Path(opts['blend']).name}"
    saved = saveguard.safe_save_as(out)
    face_map["source_blend"] = saved.name
    saveguard.prepare_write(map_out).write_text(json.dumps(face_map, indent=2), encoding="utf-8")
    report = {"schema": "bfs.promote.v1", "id": char_id, "from": source_id, "file": str(saved),
              "face_map": str(map_out), "packed_images": packed,
              "bones": len(arm.data.bones), "parts": sorted(o.name for o in bpy.data.objects
                                                            if o.name.startswith("BFS_"))}
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_PROMOTE_OK", json.dumps({"id": char_id, "file": str(saved)}))


if __name__ == "__main__":
    main()
