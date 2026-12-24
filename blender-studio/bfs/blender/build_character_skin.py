"""Build the blocky base with a Minecraft skin on it, headless.

blender -b --factory-startup --python build_character_skin.py -- --skin <64x64 skin.png> --out <CHR-001_blocky-base_vNNN.blend>
        [--preview <png>] [--report <json>] [--no-preview] [--uv-report <json>]

How it is built (nothing in build_character.py or charlib.py is edited):
  * It runs bfs/blender/build_character.py unchanged with --kind blocky, so the skeleton, the part layout, the shape
    keys, the walk cycle and the save guard are exactly the ones of CHR-001 v003.
  * Before that script builds the first box, `charlib.Builder.box` is wrapped. Every box it makes is recognised from its
    bone name and material, gets UVs in the standard Minecraft 64x64 skin layout, and (for the body parts) gets a
    second, slightly larger box for the skin's overlay layer (hat, jacket, sleeves, pants).
  * After `charlib.make_mesh_object` the two skin materials are rewired to the skin image, and the unused flat
    colour slots are removed.

The blocky base is built so that 1 model unit = 1 skin pixel (head 8 x 8 x 8, body 8 x 12 x 4, legs 4 x 12 x 4). The
body is three stacked boxes (hips, spine, chest = 4 rows each), the arms and legs are three boxes (5, 5 and 2 rows),
the head is a 6 row skull and a 2 row hair box. Each box is mapped onto its own band of rows of the part's face.

Slim arms: the owner's skin is the slim (3 pixel arm) layout, so the arm boxes are 3 units wide here instead of 4. That
is the one change to the proportions of CHR-001.

Face parts: the two eye boxes and the mouth strip exist for the blink and mouth_open shape keys. On a painted face
they would be black rectangles, so their faces carry the skin pixels they cover (a flat projection of the head front),
and are invisible at rest. They still move with the shape keys, but they move skin pixels, not the painted eyes.
"""

import hashlib
import json
import runpy
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import charlib  # noqa: E402  (the same module object build_character.py imports)

K = 1.8 / 32.0              # metres per model unit == per skin pixel
SIZE = 64.0
EPS_PX = 0.01               # keep UVs this far inside a rect so nearest sampling never reads the next region

# part: (base origin, overlay origin, (w, h, d) in pixels). Left/right are the character's own sides (+X is left).
PARTS = {
    "head": ((0, 0), (32, 0), (8, 8, 8)),
    "body": ((16, 16), (16, 32), (8, 12, 4)),
    "arm.R": ((40, 16), (40, 32), (3, 12, 4)),     # slim
    "arm.L": ((32, 48), (48, 48), (3, 12, 4)),     # slim
    "leg.R": ((0, 16), (0, 32), (4, 12, 4)),
    "leg.L": ((16, 48), (0, 48), (4, 12, 4)),
}
# bone -> (part, first row, last row, top_is_p1, outer end the overlay grows past or None).
# The overlay only grows past ends that nothing else sits against and that do not move the model off the ground:
# shoulder tops, hand tips and the hat top. It never grows below the feet, below the hips, or below the head.
BANDS = {
    "chest": ("body", 0, 4, True, "p1"), "spine": ("body", 4, 8, True, None), "hips": ("body", 8, 12, True, None),
}
for _s in ("R", "L"):
    BANDS[f"upper_arm.{_s}"] = (f"arm.{_s}", 0, 5, False, "p0")
    BANDS[f"forearm.{_s}"] = (f"arm.{_s}", 5, 10, False, None)
    BANDS[f"hand.{_s}"] = (f"arm.{_s}", 10, 12, False, "p1")
    BANDS[f"thigh.{_s}"] = (f"leg.{_s}", 0, 5, False, None)
    BANDS[f"shin.{_s}"] = (f"leg.{_s}", 5, 10, False, None)
    BANDS[f"foot.{_s}"] = (f"leg.{_s}", 10, 12, False, None)
HEAD_BANDS = {"skull": ("head", 2, 8, True, None), "hair": ("head", 0, 2, True, "p1")}
INFLATE = {"head": 0.5}     # units added on every side of the overlay box; 0.25 for every other part

LOG = {"boxes": [], "overlays": 0, "proxies": 0}


def rects(part, layer):
    base, over, (w, h, d) = PARTS[part]
    u0, v0 = base if layer == "base" else over
    return {
        "top": (u0 + d, v0, w, d), "bottom": (u0 + d + w, v0, w, d),
        "right": (u0, v0 + d, d, h), "front": (u0 + d, v0 + d, w, h),
        "left": (u0 + d + w, v0 + d, d, h), "back": (u0 + d + w + d, v0 + d, w, h),
    }


def clamp01(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def face_side(normal, up, left, back):
    """Which side of the part a face is on, from its normal and the part's own axes."""
    scores = {"top": normal.dot(up), "bottom": -normal.dot(up), "left": normal.dot(left), "right": -normal.dot(left),
              "back": normal.dot(back), "front": -normal.dot(back)}
    return max(scores, key=scores.get)


def uv_for(side, fl, fb, fu, rect, rows):
    """Pixel position in the skin for fractions across the part: fl 0..1 right to left side, fb 0..1 front to back,
    fu 0..1 bottom to top. `rows` = (first, last) rows of the part's face this box covers (side faces only)."""
    x0, y0, rw, rh = rect
    if side in ("left", "right", "front", "back"):
        y0 = y0 + rows[0]
        rh = rows[1] - rows[0]
    if side == "front":
        u, v = fl, 1.0 - fu
    elif side == "back":
        u, v = 1.0 - fl, 1.0 - fu
    elif side == "right":
        u, v = 1.0 - fb, 1.0 - fu      # u grows toward the front, where the front face begins
    elif side == "left":
        u, v = fb, 1.0 - fu            # u grows toward the back
    else:                              # top and bottom: the front edge is the lower edge of the rect, u grows to the left side
        u, v = fl, 1.0 - fb
    return x0 + EPS_PX + u * (rw - 2 * EPS_PX), y0 + EPS_PX + v * (rh - 2 * EPS_PX)


def set_uvs(bm, verts, centre, up, hw, hd, hh, part, layer, rows, clamp):
    """UVs for the six faces of one box. Faces that are hidden inside the body (the joint between two bands) still get
    a valid rect of the part, which is never seen."""
    uv_layer = bm.loops.layers.uv.get("UVMap") or bm.loops.layers.uv.new("UVMap")
    left = Vector((0, 1, 0)).cross(up)
    back = Vector((0, 1, 0))
    rc = rects(part, layer)
    faces = {f for v in verts for f in v.link_faces}
    for f in faces:
        f.normal_update()
        side = face_side(f.normal, up, left, back)
        for loop in f.loops:
            rel = loop.vert.co - centre
            fl = rel.dot(left) / (2 * hw) + 0.5
            fb = rel.dot(back) / (2 * hd) + 0.5
            fu = rel.dot(up) / (2 * hh) + 0.5
            if clamp:
                fl, fb, fu = clamp01(fl), clamp01(fb), clamp01(fu)
            px, py = uv_for(side, fl, fb, fu, rc[side], rows)
            loop[uv_layer].uv = Vector((px / SIZE, 1.0 - py / SIZE))


def set_proxy_uvs(bm, verts):
    """Flat projection of the head front: the faces carry the skin pixels they cover (see the module docstring)."""
    uv_layer = bm.loops.layers.uv.get("UVMap") or bm.loops.layers.uv.new("UVMap")
    faces = {f for v in verts for f in v.link_faces}
    for f in faces:
        for loop in f.loops:
            ux = loop.vert.co.x / K + 4.0          # 0..8 across the head front, +X (character's left) to the right
            uz = 32.0 - loop.vert.co.z / K         # 0..8 down the head front
            px = 8.0 + min(max(ux, 0.0), 8.0)
            py = 8.0 + min(max(uz, 0.0), 8.0)
            loop[uv_layer].uv = Vector((px / SIZE, 1.0 - py / SIZE))


def install_box_wrapper():
    orig = charlib.Builder.box

    def box(self, bone, p0, p1, w, d, mat):
        mat_name = self.materials[mat][0]
        tex = self.material("skin-tex", (1.0, 1.0, 1.0, 1.0))
        over = self.material("skin-over", (1.0, 1.0, 1.0, 1.0))
        spec = None
        if bone == "head":
            if mat_name == "skin":
                spec = HEAD_BANDS["skull"]
            elif mat_name == "hair":
                spec = HEAD_BANDS["hair"]
            elif mat_name == "dark":
                verts = orig(self, bone, p0, p1, w, d, tex)
                for f in {f for v in verts for f in v.link_faces}:
                    f.material_index = tex
                set_proxy_uvs(self.bm, verts)
                LOG["proxies"] += 1
                LOG["boxes"].append({"bone": bone, "role": "face-proxy", "uv": "flat projection of the head front"})
                return verts
        elif bone in BANDS:
            spec = BANDS[bone]
        if spec is None:
            return orig(self, bone, p0, p1, w, d, mat)

        part, r0, r1, top_is_p1, outer = spec
        p0, p1 = Vector(p0), Vector(p1)
        if part.startswith("arm"):
            w = w * (3.0 / 4.0)                # slim arms
        verts = orig(self, bone, p0, p1, w, d, tex)
        for f in {f for v in verts for f in v.link_faces}:
            f.material_index = tex
        axis = (p1 - p0).normalized()
        up = axis if top_is_p1 else -axis
        centre = (p0 + p1) / 2.0
        hh = (p1 - p0).length / 2.0
        set_uvs(self.bm, verts, centre, up, w / 2.0, d / 2.0, hh, part, "base", (r0, r1), False)
        LOG["boxes"].append({"bone": bone, "role": "base", "part": part, "rows": [r0, r1],
                             "rects_px": {k: list(v) for k, v in rects(part, "base").items()}})

        # overlay layer: a slightly larger box with the second layer of the skin on it (alpha cut out)
        inf = INFLATE.get(part, 0.25) * K
        q0, q1 = p0.copy(), p1.copy()
        if outer == "p0":
            q0 = p0 - axis * inf
        elif outer == "p1":
            q1 = p1 + axis * inf
        ov = orig(self, bone, q0, q1, w + 2 * inf, d + 2 * inf, over)
        for f in {f for v in ov for f in v.link_faces}:
            f.material_index = over
        set_uvs(self.bm, ov, centre, up, w / 2.0, d / 2.0, hh, part, "overlay", (r0, r1), True)
        LOG["overlays"] += 1
        return verts

    charlib.Builder.box = box


def rewire_material(mat, image, overlay):
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.interpolation = "Closest"
    tex.extension = "EXTEND"
    tex.location = (-500, 0)
    bsdf.location = (-100, 0)
    out.location = (200, 0)
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.9
    for name in ("Specular IOR Level", "Specular"):
        if name in bsdf.inputs:
            bsdf.inputs[name].default_value = 0.2
            break
    if overlay:
        cut = nt.nodes.new("ShaderNodeMath")
        cut.operation = "GREATER_THAN"
        cut.inputs[1].default_value = 0.5
        cut.location = (-300, -250)
        nt.links.new(tex.outputs["Alpha"], cut.inputs[0])
        nt.links.new(cut.outputs["Value"], bsdf.inputs["Alpha"])
        try:
            mat.surface_render_method = "DITHERED"
        except (AttributeError, TypeError):
            pass
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mat.diffuse_color = (1.0, 1.0, 1.0, 1.0)


def install_mesh_wrapper(skin_path):
    orig = charlib.make_mesh_object
    data = Path(skin_path).read_bytes()
    sha = hashlib.sha256(data).hexdigest()

    def make_mesh_object(name, builder, arm_obj, *args, **kwargs):     # whatever else the builder passes goes through
        obj, tris = orig(name, builder, arm_obj, *args, **kwargs)
        mesh = obj.data
        image = bpy.data.images.load(str(skin_path), check_existing=False)
        image.name = Path(skin_path).stem.replace(" ", "-")
        image.alpha_mode = "STRAIGHT"
        image.colorspace_settings.name = "sRGB"
        image.pack()
        used = {p.material_index for p in mesh.polygons}
        for i, m in enumerate(mesh.materials):
            if m.name.endswith("_skin-tex"):
                rewire_material(m, image, False)
            elif m.name.endswith("_skin-over"):
                rewire_material(m, image, True)
        # drop the flat colour slots nothing uses any more, highest first, and prove no face changed material
        before = [mesh.materials[p.material_index].name for p in mesh.polygons]
        for i in sorted((i for i in range(len(mesh.materials)) if i not in used), reverse=True):
            mesh.materials.pop(index=i)
        after = [mesh.materials[p.material_index].name for p in mesh.polygons]
        if before != after:
            raise SystemExit("material slot removal changed a face's material")
        obj["bfs_skin_source"] = str(skin_path)
        obj["bfs_skin_sha256"] = sha
        obj["bfs_skin_layout"] = "Minecraft 64x64, slim (3 px) arms, base and overlay layers"
        return obj, tris

    charlib.make_mesh_object = make_mesh_object
    return sha


def main():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"skin": None, "out": None, "preview": None, "report": None, "no_preview": False, "uv_report": None}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-preview":
            opts["no_preview"] = True
        elif a in ("--skin", "--out", "--preview", "--report", "--uv-report"):
            i += 1
            opts[a[2:].replace("-", "_")] = argv[i]
        else:
            raise SystemExit(f"unknown argument {a}")
        i += 1
    if not opts["skin"] or not opts["out"]:
        raise SystemExit("--skin and --out are required")
    skin = Path(opts["skin"])
    if not skin.is_file():
        raise SystemExit(f"skin not found: {skin}")

    install_box_wrapper()
    sha = install_mesh_wrapper(skin)

    child = ["--kind", "blocky", "--out", opts["out"]]
    for flag in ("preview", "report"):
        if opts[flag]:
            child += [f"--{flag}", opts[flag]]
    if opts["no_preview"]:
        child.append("--no-preview")
    sys.argv = [str(HERE / "build_character.py"), "--"] + child
    runpy.run_path(str(HERE / "build_character.py"), run_name="__main__")

    summary = {"schema": "bfs.skin-build.v1", "skin": str(skin), "skin_sha256": sha, "out": opts["out"],
               "base_boxes": sum(1 for b in LOG["boxes"] if b["role"] == "base"), "overlay_boxes": LOG["overlays"],
               "face_proxy_boxes": LOG["proxies"], "boxes": LOG["boxes"]}
    if opts["uv_report"]:
        from bfs import saveguard
        target = saveguard.prepare_write(opts["uv_report"]) if "library" in opts["uv_report"] or "projects" in opts["uv_report"] else Path(opts["uv_report"])
        target.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("BFS_SKIN_OK", json.dumps({k: summary[k] for k in ("base_boxes", "overlay_boxes", "face_proxy_boxes")}))


main()
