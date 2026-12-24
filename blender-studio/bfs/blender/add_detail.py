"""Surface detail in Blender. Called by `python -m bfs.detail` (never run by hand).

    blender -b --python add_detail.py -- --mode apply --blend <in> --out <new> --report <json> [--preset id] [--strength s]
    blender -b --python add_detail.py -- --mode check --blend <in> --report <json>

apply: for each material used by a mesh, picks its preset by name (bfs.detail.choose), makes two packed images from
bfs.detail.field (a colour multiplier with mean 1, and a height), and wires them into the material: the base colour
is multiplied by the multiplier (any picture or colour already there is kept as the input), and a bump node takes the
height into the normal. Materials without a preset are left alone and listed. Saves a NEW file.

check: reads the packed multiplier of every detailed material and reports its mean and range, whether it has any
texture at all, and which materials were skipped. Numbers only; the verdict is bfs.detail.judge.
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
import numpy as np  # noqa: E402

from bfs import detail as D  # noqa: E402
from bfs import saveguard  # noqa: E402

N = 256                 # texels of each detail image
SCALE = 3.0             # repeats of the image across the object's generated box
TEXTURE_IDS = ("ShaderNodeTexNoise", "ShaderNodeTexVoronoi", "ShaderNodeTexChecker", "ShaderNodeTexImage")


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"mode": None, "blend": None, "out": None, "report": None, "preset": None, "strength": "1.0"}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    return opts


def used_materials():
    seen, out = set(), []
    for ob in bpy.context.scene.objects:
        if ob.type != "MESH":
            continue
        for slot in ob.material_slots:
            m = slot.material
            if m is not None and m.name not in seen:
                seen.add(m.name)
                out.append(m)
    return out


def make_image(name, rgba):
    img = bpy.data.images.new(name, width=N, height=N, alpha=True, float_buffer=True)
    img.colorspace_settings.name = "Non-Color"
    img.pixels.foreach_set(rgba.astype(np.float32).ravel())
    img.pack()
    img.update()
    return img


def principled(mat):
    return next((n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)


def has_texture(mat) -> bool:
    if not mat.use_nodes:
        return False
    return any(n.bl_idname in TEXTURE_IDS for n in mat.node_tree.nodes)


def apply_detail(mat, preset_id, spec, strength):
    nt = mat.node_tree
    nodes, links = nt.nodes, nt.links
    bsdf = principled(mat)
    if bsdf is None:
        return {"name": mat.name, "preset": None, "reason": "no Principled BSDF"}
    f = D.field(spec["kind"], N, D.seed_of(mat.name), spec["cell"])
    m = D.multiplier(f, spec["colour_amp"] * strength)
    ones = np.ones_like(m)
    img_m = make_image(f"DETAIL_{mat.name}_mult", np.stack([m, m, m, ones], axis=-1))
    img_h = make_image(f"DETAIL_{mat.name}_height", np.stack([f, f, f, ones], axis=-1))
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (SCALE, SCALE, SCALE)
    links.new(coord.outputs["Generated"], mapping.inputs["Vector"])
    tex_m = nodes.new("ShaderNodeTexImage")
    tex_m.image = img_m
    tex_m.extension = "REPEAT"
    links.new(mapping.outputs["Vector"], tex_m.inputs["Vector"])
    tex_h = nodes.new("ShaderNodeTexImage")
    tex_h.image = img_h
    tex_h.extension = "REPEAT"
    links.new(mapping.outputs["Vector"], tex_h.inputs["Vector"])
    mix = nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    colour_in = [s for s in mix.inputs if s.type == "RGBA" and s.enabled]
    base = bsdf.inputs["Base Color"]
    if base.is_linked:
        src = base.links[0].from_socket
        links.remove(base.links[0])
        links.new(src, colour_in[0])
    else:
        colour_in[0].default_value = tuple(base.default_value)
    links.new(tex_m.outputs["Color"], colour_in[1])
    links.new(mix.outputs["Result"], base)
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = spec["bump"] * strength
    links.new(tex_h.outputs["Color"], bump.inputs["Height"])
    normal = bsdf.inputs["Normal"]
    bump_used = not normal.is_linked
    if bump_used:
        links.new(bump.outputs["Normal"], normal)
    mat["bfs_detail_preset"] = preset_id
    return {"name": mat.name, "preset": preset_id, "kind": spec["kind"], "mean_multiplier": float(m.mean()),
            "min_multiplier": float(m.min()), "max_multiplier": float(m.max()), "tolerance": spec["tolerance"],
            "detail": True, "bump": bump_used, "flat": False}


def apply(opts):
    presets = D.load_presets()
    strength = float(opts["strength"])
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    report = {"schema": D.SCHEMA, "materials": [], "out": None}
    forced = opts.get("preset")
    for mat in used_materials():
        pid = forced or D.choose(mat.name, presets)
        if pid is None:
            report["materials"].append({"name": mat.name, "preset": None, "detail": False,
                                        "flat": not has_texture(mat), "reason": "no preset matches its name"})
            continue
        spec = presets["presets"][pid]
        report["materials"].append(apply_detail(mat, pid, spec, strength))
    report["out"] = str(saveguard.safe_save_as(opts["out"]))
    Path(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")


def check(opts):
    presets = D.load_presets()
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    report = {"schema": D.SCHEMA, "materials": []}
    for mat in used_materials():
        img = None
        if mat.use_nodes:
            img = next((n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE" and n.image is not None
                        and n.image.name.startswith("DETAIL_") and n.image.name.endswith("_mult")), None)
        pid = D.choose(mat.name, presets)
        entry = {"name": mat.name, "preset": pid, "detail": img is not None, "flat": not has_texture(mat)
                 and img is None, "tolerance": presets["presets"][pid]["tolerance"] if pid else None}
        if img is not None:
            arr = np.empty(img.size[0] * img.size[1] * 4, dtype=np.float32)
            img.pixels.foreach_get(arr)
            m = arr.reshape(-1, 4)[:, 0]
            entry.update({"mean_multiplier": float(m.mean()), "min_multiplier": float(m.min()),
                          "max_multiplier": float(m.max())})
        report["materials"].append(entry)
    Path(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")


def main():
    opts = parse_args()
    if not opts["report"]:
        raise SystemExit("--report is needed")
    if opts["mode"] == "apply":
        apply(opts)
    elif opts["mode"] == "check":
        check(opts)
    else:
        raise SystemExit("--mode must be apply or check")


if __name__ == "__main__":
    main()
