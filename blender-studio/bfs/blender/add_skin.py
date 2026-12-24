"""The same character model with another skin. Called by `python -m bfs.avatar make`.

The 64x64 skin picture inside the character is replaced by the new one (same Minecraft layout, so the UVs fit), with
nearest-pixel sampling as before. The mesh, rig and names stay. With --eyes closed the eye pixels of the new copy are
painted shut. --skin own keeps the model's skin; --detail 4 gives the skin finer texture (bfs.skindetail). The source files are only read.
"""

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
SIZES = (64, 128, 256, 512)
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
import numpy as np  # noqa: E402

from bfs import avatar, saveguard, skindetail  # noqa: E402


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"base": None, "skin": None, "out": None, "eyes": "open", "name": None, "report": None, "detail": "1"}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts[k] for k in ("base", "skin", "out", "name")):
        raise SystemExit("need --base, --skin, --name and --out")
    return opts


def pixels(image):
    w, h = image.size
    data = np.empty(w * h * 4, dtype=np.float32)
    image.pixels.foreach_get(data)
    return data.reshape(h, w, 4)


def main():
    opts = parse_args()
    out = Path(opts["out"])
    saveguard.check_write_path(out)
    bpy.ops.wm.open_mainfile(filepath=opts["base"])
    old = next((i for i in bpy.data.images if i.size[0] == i.size[1] and i.size[0] in SIZES), None)
    if old is None:
        raise SystemExit("the base holds no square skin picture")
    own = opts["skin"] == "own"
    new = old if own else bpy.data.images.load(opts["skin"])
    if new.size[0] != new.size[1] or new.size[0] not in SIZES:
        raise SystemExit(f"a skin is square: 64, 128, 256 or 512 pixels; this one is {new.size[0]} x {new.size[1]}")
    size, old_name = new.size[0], old.name
    top = pixels(new)[::-1].copy()                                    # rows from the top, as skin layouts are written
    scale = int(opts["detail"])
    if scale > 1:
        if size != 64:
            raise SystemExit("--detail works on a 64 x 64 skin")
        fine = skindetail.detail((np.clip(top, 0, 1) * 255 + 0.5).astype(np.uint8), scale)
        top, size = fine.astype(np.float32) / 255, 64 * scale
    if avatar.arms_of(top[..., 3]) != avatar.arms_of(pixels(old)[::-1][..., 3]):
        raise SystemExit(f"the skin has {avatar.arms_of(top[..., 3])} arms and the model has "
                         f"{avatar.arms_of(pixels(old)[::-1][..., 3])} arms: use a skin of the model's layout")
    closed = 0
    if opts["eyes"] == "closed":
        k = size // 64
        small, closed = avatar.shut_eyes(top[k // 2::k, k // 2::k] if k > 1 else top)
        if k > 1:                                       # only the changed texels are carried up to the finer skin
            changed = np.abs(small - top[k // 2::k, k // 2::k]).max(axis=2) > 1e-3
            mask = np.repeat(np.repeat(changed, k, axis=0), k, axis=1)
            top = np.where(mask[..., None], np.repeat(np.repeat(small, k, axis=0), k, axis=1), top)
        else:
            top = small
    picture = bpy.data.images.new(f"skin-{opts['name']}", size, size, alpha=True)
    picture.pixels.foreach_set(np.ascontiguousarray(top[::-1], dtype=np.float32).ravel())
    picture.pack()
    swapped = 0
    for material in bpy.data.materials:
        if not material.use_nodes:
            continue
        for node in material.node_tree.nodes:
            if node.type == "TEX_IMAGE" and node.image == old:
                node.image = picture
                node.interpolation = "Closest"
                swapped += 1
    if not swapped:
        raise SystemExit("no material uses the skin picture")
    if not own:
        bpy.data.images.remove(new)
    bpy.data.images.remove(old)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    arm["bfs_avatar"] = opts["name"]
    arm["bfs_skin"] = (old_name if own else Path(opts["skin"]).name) + (f" detail x{scale}" if scale > 1 else "")
    result = {"name": opts["name"], "skin": arm["bfs_skin"], "size": size, "materials": swapped, "eye_pixels_shut": closed,
              "saved": str(saveguard.safe_save_as(out))}
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print("BFS_AVATAR_OK", json.dumps(result))


if __name__ == "__main__":
    main()
