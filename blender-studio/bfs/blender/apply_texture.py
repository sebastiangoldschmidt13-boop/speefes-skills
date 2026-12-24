"""Make a procedural texture preset (data/texturing, bs.texture.v1) and wire it into the materials of ANY .blend.

blender -b --factory-startup --python apply_texture.py -- --blend <any.blend> --out <PILOT_SC01_SH010_tex_v001.blend>
        (--preset <id> [--objects a,b | all] [--material name,name]  |  --assign "material=preset,material=preset")
        [--uv keep|box|smart] [--size 1024] [--seed N] [--tiles-per-metre X] [--maps-dir <folder under projects\\>]
        [--keep-colour] [--replace-base] [--report <json>]

UVs
  keep (default)  a mesh that has UVs keeps them and uses its active render layer; a mesh with none gets box UVs.
  box / smart     a NEW layer "BFS_tex" is written (box projection in metres, or Blender's smart project). Existing
                  layers, the active layer and the render layer of a character skin are never rewritten or switched.
Scale: the Mapping node turns UV units into tiles per metre, from the measured UV area over surface area.

Materials
  Base colour (sRGB), roughness and a normal map (both Non-Color, through a Normal Map node) go into the Principled
  BSDF, found by type. A base colour already fed by an image is kept unless --replace-base. --keep-colour tints the
  new base colour to the material's own flat colour. A material that is also used by an object that was not chosen is
  copied first, so the other object does not change. A second run removes this script's own nodes and images first.

Images are packed into the saved .blend. Saved through bfs.saveguard: projects only, never over a file.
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

from bfs import models, naming, paths, saveguard, texgen  # noqa: E402

UV_LAYER = "BFS_tex"
PREFIX = "BFS_TEX_"
TAG = "bfs_tex"
FLAGS = ("--keep-colour", "--replace-base")
VALUES = ("--blend", "--out", "--preset", "--assign", "--objects", "--material", "--uv", "--size", "--seed",
          "--tiles-per-metre", "--maps-dir", "--report")


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {v[2:].replace("-", "_"): None for v in VALUES}
    opts.update({f[2:].replace("-", "_"): False for f in FLAGS})
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in FLAGS:
            opts[a[2:].replace("-", "_")] = True
        elif a in VALUES:
            i += 1
            if i >= len(argv):
                raise SystemExit(f"{a} needs a value")
            opts[a[2:].replace("-", "_")] = argv[i]
        else:
            raise SystemExit(f"unknown argument {a}")
        i += 1
    opts["objects"] = opts["objects"] or "all"
    opts["uv"] = opts["uv"] or "keep"
    if opts["uv"] not in ("keep", "box", "smart"):
        raise SystemExit("--uv must be keep, box or smart")
    if not opts["blend"] or not opts["out"] or bool(opts["preset"]) == bool(opts["assign"]):
        raise SystemExit("--blend, --out and exactly one of --preset or --assign are required")
    if opts["assign"] and opts["material"]:
        raise SystemExit("--material goes with --preset; --assign already names the materials")
    return opts


# ---- UVs ------------------------------------------------------------------------------------------

def box_uvs(ob, layer_name):
    """Box projection in metres: each face is flattened along its main axis. Not mirrored on any side."""
    mesh = ob.data
    scale = [abs(s) or 1.0 for s in ob.matrix_world.to_scale()]
    layer = mesh.uv_layers.get(layer_name) or mesh.uv_layers.new(name=layer_name, do_init=False)
    for poly in mesh.polygons:
        n = [poly.normal[a] / scale[a] for a in range(3)]
        axis = max(range(3), key=lambda a: abs(n[a]))
        sign = 1.0 if n[axis] >= 0 else -1.0
        for li in poly.loop_indices:
            co = mesh.vertices[mesh.loops[li].vertex_index].co
            x, y, z = (co[a] * scale[a] for a in range(3))
            uv = (sign * y, z) if axis == 0 else (-sign * x, z) if axis == 1 else (x, sign * y)
            layer.uv[li].vector = uv


def smart_uvs(ob, layer_name):
    mesh = ob.data
    layer = mesh.uv_layers.get(layer_name) or mesh.uv_layers.new(name=layer_name)
    before = mesh.uv_layers.active_index
    mesh.uv_layers.active = layer
    view = bpy.context.view_layer
    if ob.name not in view.objects:
        raise SystemExit(f"{ob.name} is not in the active view layer; smart project cannot reach it (use --uv box)")
    hidden = (ob.hide_get(), ob.hide_viewport, ob.hide_select)
    ob.hide_viewport = ob.hide_select = False
    ob.hide_set(False)
    for other in view.objects:
        other.select_set(False)
    ob.select_set(True)
    view.objects.active = ob
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.reveal(select=True)
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.02)
    bpy.ops.object.mode_set(mode="OBJECT")
    ob.hide_set(hidden[0])
    ob.hide_viewport, ob.hide_select = hidden[1], hidden[2]
    mesh.uv_layers.active_index = before if before >= 0 else 0


def prepare_uvs(ob, mode):
    """Give the object the UVs the mode asks for. Returns what happened."""
    mesh = ob.data
    had = [l.name for l in mesh.uv_layers]
    render = next((l.name for l in mesh.uv_layers if l.active_render), None)
    active = mesh.uv_layers.active.name if mesh.uv_layers.active else None
    if mode == "keep" and had:
        return {"action": "kept", "layer": render, "existing": had}
    if UV_LAYER not in had and len(had) >= 8:
        raise SystemExit(f"{ob.name} already has 8 UV layers; no room for {UV_LAYER}")
    (smart_uvs if mode == "smart" else box_uvs)(ob, UV_LAYER)
    if render:      # the layer that was used for rendering stays the one used for rendering
        mesh.uv_layers[render].active_render = True
        mesh.uv_layers.active = mesh.uv_layers[active]
    else:
        mesh.uv_layers[UV_LAYER].active_render = True
        mesh.uv_layers.active = mesh.uv_layers[UV_LAYER]
    return {"action": "smart" if mode == "smart" else "box", "layer": UV_LAYER, "existing": had}


def uv_density(objs, mat, layer_name):
    """UV units per metre over the faces that use `mat`: sqrt(UV area / surface area in world scale)."""
    uv_area = surface = 0.0
    for ob in objs:
        mesh = ob.data
        layer = mesh.uv_layers.get(layer_name) if layer_name else None
        layer = layer or next((l for l in mesh.uv_layers if l.active_render), None)
        slots = {i for i, s in enumerate(ob.material_slots) if s.material == mat}
        world = ob.matrix_world
        for poly in mesh.polygons:
            if poly.material_index not in slots:
                continue
            idx = list(poly.loop_indices)
            pts = [world @ mesh.vertices[mesh.loops[i].vertex_index].co for i in idx]
            uvs = [layer.uv[i].vector.copy() for i in idx]
            for k in range(1, len(idx) - 1):
                surface += (pts[k] - pts[0]).cross(pts[k + 1] - pts[0]).length / 2.0
                a, b = uvs[k] - uvs[0], uvs[k + 1] - uvs[0]
                uv_area += abs(a.x * b.y - a.y * b.x) / 2.0
    if surface <= 1e-12 or uv_area <= 1e-12:
        return None
    return math.sqrt(uv_area / surface)


# ---- materials ------------------------------------------------------------------------------------

def remove_own_nodes(tree):
    own = [n for n in tree.nodes if n.get(TAG) or n.name.startswith(PREFIX)]
    for node in own:
        tree.nodes.remove(node)
    return len(own)


def fed_by_image(socket):
    """True when an image texture that is not ours sits anywhere upstream of this input."""
    todo, seen = [l.from_node for l in socket.links], set()
    while todo:
        node = todo.pop()
        if node.name in seen:
            continue
        seen.add(node.name)
        if node.type == "TEX_IMAGE" and not node.get(TAG):
            return True
        if node.type == "GROUP" and node.node_tree and any(n.type == "TEX_IMAGE" for n in node.node_tree.nodes):
            return True
        for inp in node.inputs:
            todo.extend(l.from_node for l in inp.links)
    return False


def load_image(path, colourspace):
    img = bpy.data.images.load(str(path), check_existing=False)
    img.name = PREFIX + path.stem
    img[TAG] = True
    img.colorspace_settings.name = colourspace
    img.pack()
    return img


def new_node(tree, kind, name, x, y):
    node = tree.nodes.new(kind)
    node.name = node.label = PREFIX + name
    node[TAG] = True
    node.location = (x, y)
    return node


def wire(tree, bsdf, images, uv_name, scale, pixel_art, keep_base):
    left, top = bsdf.location.x - 1100, bsdf.location.y
    uv = new_node(tree, "ShaderNodeUVMap", "uv", left, top)
    uv.uv_map = uv_name
    mapping = new_node(tree, "ShaderNodeMapping", "mapping", left + 220, top)
    mapping.inputs["Scale"].default_value = (scale, scale, 1.0)
    tree.links.new(uv.outputs["UV"], mapping.inputs["Vector"])
    replaced = []
    targets = [("base", "Base Color", 0), ("roughness", "Roughness", -300), ("normal", "Normal", -600)]
    for kind, socket_name, dy in targets:
        if kind == "base" and keep_base:
            continue
        socket = bsdf.inputs[socket_name]
        if socket.is_linked:
            replaced.append({"input": socket_name, "was": socket.links[0].from_node.name})
        tex = new_node(tree, "ShaderNodeTexImage", kind, left + 480, top + dy)
        tex.image = images[kind]
        tex.interpolation = "Closest" if pixel_art else "Linear"
        tex.extension = "REPEAT"
        tree.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
        if kind == "normal":
            nmap = new_node(tree, "ShaderNodeNormalMap", "normal_map", left + 800, top + dy)
            nmap.space = "TANGENT"
            nmap.uv_map = uv_name
            tree.links.new(tex.outputs["Color"], nmap.inputs["Color"])
            tree.links.new(nmap.outputs["Normal"], socket)
        else:
            tree.links.new(tex.outputs["Color"], socket)
    return replaced


def write_map(path, data):
    """Write a map through the save guard. An identical file left by an earlier try is used again."""
    if path.is_file() and path.read_bytes() == data:
        return path
    target = saveguard.prepare_write(path)
    target.write_bytes(data)
    return target


def safe_name(text):
    return "".join(c if c.isalnum() or c in "-_" else "-" for c in text)


# ---- main -----------------------------------------------------------------------------------------

def main():
    opts = parse_args()
    opts["blend"] = models.resolve(str(opts["blend"]), "plain")
    out = Path(opts["out"]).resolve()
    info = naming.classify(out.name, "shot-file")
    if not info or not info["ok"]:
        raise SystemExit(f"--out must be a shot file name like PILOT_SC01_SH010_tex_v001.blend, got {out.name}")
    projects = paths.projects_dir().resolve()
    if projects not in out.parents:
        raise SystemExit("refused: textured files are saved under projects\\, never into library\\ or elsewhere")
    saveguard.check_write_path(out)
    maps_dir = Path(opts["maps_dir"]).resolve() if opts["maps_dir"] else out.parent / f"{out.stem}_maps"
    if projects not in maps_dir.parents:
        raise SystemExit("refused: --maps-dir must be under projects\\")
    report_path = Path(opts["report"]).resolve() if opts["report"] else None
    if report_path:
        saveguard.check_write_path(report_path)

    folder = texgen.preset_dir(paths.repo_root())
    assign = {}
    if opts["assign"]:
        for part in opts["assign"].split(","):
            name, sep, pid = part.partition("=")
            if not sep or not name.strip() or not pid.strip():
                raise SystemExit(f"--assign needs material=preset pairs, got {part!r}")
            assign[name.strip()] = pid.strip()
    presets = {}
    for pid in sorted(set(assign.values()) or {opts["preset"]}):
        path = folder / f"{pid}.json"
        if not path.is_file():
            raise SystemExit(f"no texture preset {pid} in {folder}")
        preset = dict(texgen.load_preset(path))
        if opts["tiles_per_metre"]:
            preset["tiles_per_metre"] = float(opts["tiles_per_metre"])
        if opts["size"]:
            preset["size"] = int(opts["size"])
        if opts["seed"] is not None:
            preset["seed"] = int(opts["seed"])
        presets[pid] = texgen.validate(preset)

    bpy.ops.wm.open_mainfile(filepath=str(Path(opts["blend"]).resolve()))
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.library is None]
    named = opts["objects"] != "all"
    if named:
        names = set(opts["objects"].split(","))
        missing = names - {o.name for o in meshes}
        if missing:
            raise SystemExit(f"mesh objects not in the file: {sorted(missing)}")
        chosen = [o for o in meshes if o.name in names]
    else:
        chosen = list(meshes)
    mat_filter = set(opts["material"].split(",")) if opts["material"] else None
    wanted_names = set(assign) if assign else mat_filter
    if wanted_names:
        have = {s.material.name for o in chosen for s in o.material_slots if s.material}
        if wanted_names - have:
            raise SystemExit(f"materials not on the chosen objects: {sorted(wanted_names - have)}; they have {sorted(have)}")

    # an object that was named but has no material gets one, so a bare mesh can be textured too
    if named and not wanted_names:
        for ob in chosen:
            if not any(s.material for s in ob.material_slots):
                mat = bpy.data.materials.new(f"{ob.name}_surface")
                mat.use_nodes = True
                if ob.material_slots:
                    ob.material_slots[0].material = mat
                else:
                    ob.data.materials.append(mat)

    # which materials, and on which chosen objects
    jobs = {}
    for ob in chosen:
        for slot in ob.material_slots:
            mat = slot.material
            if mat is None or (wanted_names is not None and mat.name not in wanted_names):
                continue
            jobs.setdefault(mat.name, [])
            if ob not in jobs[mat.name]:
                jobs[mat.name].append(ob)
    if not jobs:
        raise SystemExit("nothing to texture: the chosen objects have no matching materials (name objects with "
                         "--objects to give a bare mesh a material)")

    uv_report = {}
    cache, touched, skipped, copied = {}, {}, [], {}
    for mat_name, objs in jobs.items():
        mat = bpy.data.materials[mat_name]
        pid = assign.get(mat_name) or opts["preset"]
        preset = presets[pid]
        if mat.node_tree is None:
            mat.use_nodes = True
        if not any(n.type == "BSDF_PRINCIPLED" for n in mat.node_tree.nodes):
            skipped.append(mat_name)
            continue
        others = [o for o in meshes if o not in chosen and any(s.material == mat for s in o.material_slots)]
        if others:
            dup = mat.copy()
            for ob in objs:
                for slot in ob.material_slots:
                    if slot.material == mat:
                        if any(o.data == ob.data for o in others):      # linked duplicate: assign on the object only
                            slot.link = "OBJECT"
                        slot.material = dup
            copied[mat_name] = {"copy": dup.name, "left_alone_on": [o.name for o in others]}
            mat = dup
        for ob in objs:
            if ob.name not in uv_report:
                uv_report[ob.name] = prepare_uvs(ob, opts["uv"])
        tree = mat.node_tree
        removed = remove_own_nodes(tree)
        active_out = next((n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None)
        bsdfs = [n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"]
        direct = [l.from_node for l in active_out.inputs["Surface"].links] if active_out else []
        bsdf = next((n for n in bsdfs if n in direct), bsdfs[0])

        keep_base = fed_by_image(bsdf.inputs["Base Color"]) and not opts["replace_base"]
        colour = None
        if opts["keep_colour"] and not bsdf.inputs["Base Color"].is_linked:
            colour = [round(float(c), 5) for c in bsdf.inputs["Base Color"].default_value[:3]]

        key = (pid, tuple(colour) if colour else None)
        if key not in cache:
            maps = texgen.generate(preset)
            if colour:
                maps["base"] = texgen.recolour(maps["base"], colour)
            files = {}
            for kind in ("base", "roughness", "normal"):
                stem = f"{pid}_{safe_name(mat_name)}_base" if kind == "base" and colour else f"{pid}_{kind}"
                files[kind] = write_map(maps_dir / f"{stem}.png", texgen.png_bytes(maps[kind]))
            cache[key] = {"files": files, "info": maps["info"], "images": {}}
        entry = cache[key]
        for kind, path in entry["files"].items():
            if kind not in entry["images"] and not (kind == "base" and keep_base):
                entry["images"][kind] = load_image(path, "sRGB" if kind == "base" else "Non-Color")

        layers = {uv_report[o.name]["layer"] for o in objs}
        # keep mode: an empty name means "the render layer" of each object; a remap names our new layer
        uv_name = UV_LAYER if opts["uv"] != "keep" else ""
        density = uv_density(objs, mat, uv_name)
        if density is None:
            scale = preset["tiles_per_metre"]
        else:
            scale = preset["tiles_per_metre"] / density
        replaced = wire(tree, bsdf, entry["images"], uv_name, scale, entry["info"]["pixel_art"], keep_base)

        metal = bsdf.inputs["Metallic"]
        metal_state = "left (linked)"
        if not metal.is_linked:
            metal.default_value = preset.get("metallic", 0.0)
            metal_state = preset.get("metallic", 0.0)
        touched[mat.name] = {
            "preset": pid, "objects": [o.name for o in objs], "uv_layers": sorted(x for x in layers if x),
            "uv_units_per_metre": None if density is None else round(density, 5),
            "mapping_scale": round(scale, 5), "base": "kept existing image" if keep_base else
            ("tinted to the material colour" if colour else "preset colour"),
            "metallic": metal_state, "replaced_links": replaced, "own_nodes_removed": removed,
            "maps": {k: str(v) for k, v in entry["files"].items() if not (k == "base" and keep_base)}}

    if not touched:
        raise SystemExit(f"nothing textured: no Principled BSDF in {skipped}")
    # images of an earlier run that nothing uses any more
    stale = [i for i in bpy.data.images if i.get(TAG) and i.users == 0]
    for img in stale:
        bpy.data.images.remove(img)
    for entry in cache.values():        # the names are free again, so a second run does not pile up .001 names
        for kind, img in entry["images"].items():
            img.name = PREFIX + entry["files"][kind].stem

    saved = saveguard.safe_save_as(out)
    report = {"schema": "bfs.apply-texture.v1", "blend": str(opts["blend"]), "uv_mode": opts["uv"], "uvs": uv_report,
              "presets": {k[0]: v["info"] for k, v in cache.items()}, "materials": touched,
              "copied_shared_materials": copied, "skipped_no_principled": skipped,
              "stale_images_removed": len(stale), "saved": str(saved)}
    if report_path:
        saveguard.prepare_write(report_path).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_APPLY_TEXTURE_OK", json.dumps({"materials": sorted(touched), "skipped": skipped,
                                              "saved": str(saved)}))


main()
