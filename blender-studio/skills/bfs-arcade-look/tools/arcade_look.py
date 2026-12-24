"""Arcade look for Blender Studio: flat base colour, darker bottom band, hard shadow, inverted-hull outline.

Plain Python (no Blender needed) for the token and conversion helpers; the scene work runs headless in Blender 5.x.

  python arcade_look.py palette [--role cyan]               print the colours read from tokens.json
  python arcade_look.py run --prop sign --out-dir renders\\arcade-look_v001 [--role auto] [--size 640x360]
      --outline-scale 0.5 halves the derived outline width (default 1.0 = the icon ratio)
  python arcade_look.py run --blend library\\characters\\CHR-001_blocky-base_v006.blend --per-slot \\
                            --out-dir renders\\arcade-look_v001 --name chr
      `run` starts Blender headless on this same file, renders one still and writes <name>_report.json beside it.

Nothing is saved except the PNG and the JSON report, both under <repo>\\renders\\. The open .blend is never saved,
and a path under library\\ (or anywhere outside renders\\) is refused. Existing files are never overwritten.

Where the numbers come from (never copied into this file):
  tokens.json -> colors, roles, grid.stroke_thick, grid.shadow_dx, grid.shadow_dy.
Choices this skill makes itself (named below, owner can change them): ICON_GRID, BAND_FRACTION, SUN_ELEVATION_DEG.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

DEFAULT_TOKENS = Path(r"<notes>\06-Projects\Roblox\Packs"
                      r"\Arcade-Pack\skills\arcade-style\tokens.json")
DEFAULT_REPO = r"<blender-studio>"
DEFAULT_BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.2\blender.exe"

ICON_GRID = 96          # the arcade icons are drawn on a 96 by 96 grid (arcade-icons SKILL.md); stroke_thick is in those px
BAND_FRACTION = 0.2     # the darker band covers the lowest 20 percent of the object's own height
SUN_ELEVATION_DEG = 50  # sun height above the ground; only the shadow DIRECTION comes from the tokens
GROUND_COLOUR = "lilac"
SHADOW_COLOUR_ROLE = "outline"
WORLD_COLOUR = "cream"
GROUND_SHADOW_CUT = 0.8  # luminance below which the ground counts as shadowed (see builder_ground)


# ---------------------------------------------------------------- pure helpers (no Blender)

def tokens_path() -> Path:
    return Path(os.environ.get("ARCADE_TOKENS") or DEFAULT_TOKENS)


def read_tokens(path=None) -> dict:
    """Read and sanity-check tokens.json. Raises ValueError naming the missing key."""
    p = Path(path) if path else tokens_path()
    data = json.loads(p.read_text(encoding="utf-8"))
    for key in ("colors", "roles", "grid"):
        if key not in data:
            raise ValueError(f"{p}: missing '{key}'")
    for key in ("stroke_thick", "shadow_dx", "shadow_dy"):
        if key not in data["grid"]:
            raise ValueError(f"{p}: grid.{key} missing")
    return data


def hex_to_srgb(value: str) -> tuple:
    """'#19C6E0' -> (r, g, b) floats 0..1 in sRGB."""
    v = value.lstrip("#")
    if len(v) != 6:
        raise ValueError(f"not a #RRGGBB colour: {value!r}")
    return tuple(int(v[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def srgb_to_linear(c: float) -> float:
    """One sRGB channel to scene-linear. Shader node colour inputs in Blender are scene-linear."""
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def hex_to_linear_rgba(value: str) -> tuple:
    r, g, b = (srgb_to_linear(c) for c in hex_to_srgb(value))
    return (r, g, b, 1.0)


def resolve_colour(tokens: dict, name: str) -> tuple:
    """A colour name or a role name -> (colour_name, hex). Roles are looked up first (the token roles)."""
    colors, roles = tokens["colors"], tokens["roles"]
    cname = roles.get(name, name)
    if cname not in colors:
        raise ValueError(f"'{name}' is neither a role nor a colour in tokens.json")
    return cname, colors[cname]


def resolve_role(tokens: dict, name: str) -> dict:
    """The base and the darker band colour for a role such as 'cyan', 'gold', 'accent' or 'button-primary'.

    The darker colour is the token colour '<base>-dark' (cyan-dark, gold-dark); a role with no such colour is refused
    instead of guessing one."""
    cname, base_hex = resolve_colour(tokens, name)
    dark_name = f"{cname}-dark"
    if dark_name not in tokens["colors"]:
        raise ValueError(f"role '{name}' ({cname}) has no darker '{dark_name}' colour in tokens.json")
    return {"role": name, "base_name": cname, "base_hex": base_hex,
            "dark_name": dark_name, "dark_hex": tokens["colors"][dark_name]}


def outline_thickness(stroke_thick: float, ref_size: float, grid: float = ICON_GRID) -> float:
    """Inverted-hull thickness in scene units (metres).

    An icon is `grid` px tall and its outline is `stroke_thick` px wide, so the outline is stroke_thick/grid of the
    thing it frames. A 3D prop is framed as one icon: thickness = stroke_thick / grid * (the largest size of the whole
    prop or figure). One value for every object, so every outline has the same weight (look rule 1)."""
    if ref_size <= 0 or grid <= 0:
        raise ValueError("ref_size and grid must be positive")
    return stroke_thick / grid * ref_size


def sun_direction(dx: float, dy: float, elevation_deg: float = SUN_ELEVATION_DEG) -> tuple:
    """Unit vector the sun's light travels along, so a hard shadow falls right (+X) and toward the camera (-Y),
    in the same ratio as the icon shadow (dx right, dy down). Camera looks along +Y from the -Y side."""
    horiz = math.hypot(dx, dy)
    if horiz == 0:
        raise ValueError("shadow_dx and shadow_dy are both zero")
    ux, uy = dx / horiz, -dy / horiz
    e = math.radians(elevation_deg)
    return (ux * math.cos(e), uy * math.cos(e), -math.sin(e))


def repo_root() -> Path:
    return Path(os.environ.get("BFS_REPO_ROOT") or DEFAULT_REPO)


def check_out_dir(path, repo=None, label=None) -> Path:
    """The folder for the render and report. It must be under <repo>\\renders, never under library\\ or projects\\,
    and must not already hold the still and report of `label` (every still or report when no label is given), so one
    folder can hold a prop and a character side by side. Returns the resolved path; raises ValueError."""
    repo = Path(repo) if repo else repo_root()
    target = Path(os.path.realpath(os.path.abspath(str(path))))
    root = Path(os.path.realpath(str(repo)))
    for forbidden in ("library", "projects"):
        base = root / forbidden
        if target == base or base in target.parents:
            raise ValueError(f"refused: {target} is inside {forbidden}\\ (this skill writes under renders\\ only)")
    renders = root / "renders"
    if renders not in target.parents:
        raise ValueError(f"refused: {target} is not inside {renders}")
    for part in target.parts:
        low = part.lower()
        if low in ("desktop", "downloads") or "onedrive" in low:
            raise ValueError(f"refused: {target} runs through '{part}'")
    if target.exists():
        clash = [target / f"{label}.png", target / f"{label}_report.json"] if label else             list(target.glob("*.png")) + list(target.glob("*_report.json"))
        if any(c.exists() for c in clash):
            raise ValueError(f"refused: {target} already holds a still or a report for '{label or '*'}'; "
                             f"use a new versioned folder")
    return target


# ---------------------------------------------------------------- the Blender side

try:  # only inside Blender
    import bpy  # type: ignore
except ImportError:  # plain Python: the helpers above are all that is used
    bpy = None


def _node_type(candidates):
    """First node class from `candidates` that exists in this Blender (looked up at run time)."""
    for name in candidates:
        if hasattr(bpy.types, name):
            return name
    raise RuntimeError(f"none of these node types exist in this Blender: {candidates}")


def _enabled(sockets, sock_type):
    return [s for s in sockets if s.type == sock_type and getattr(s, "enabled", True)]


def _enum_ids(rna_type, prop):
    return [i.identifier for i in rna_type.bl_rna.properties[prop].enum_items]


def _socket(sockets, *names):
    """A socket found by its identifier or its name (first match of `names`), so a rename in one field is survived."""
    for want in names:
        for s in sockets:
            if s.identifier == want or s.name == want:
                return s
    raise RuntimeError(f"no socket {names} in {[s.identifier for s in sockets]}")


def _pick_enum(rna_type, prop, wanted):
    ids = _enum_ids(rna_type, prop)
    if wanted in ids:
        return wanted
    close = [i for i in ids if wanted.split("_")[0] in i]
    if close:
        return close[0]
    raise RuntimeError(f"{rna_type.__name__}.{prop} has no '{wanted}' (has {ids})")


class Builder:
    """Builds node trees. Every node is made by a looked-up type; sockets are found by their type, or by identifier or
    name where one socket of a type must be told from another (Object coordinates, Z output)."""

    def __init__(self, used):
        self.used = used  # dict logical name -> bl_idname actually used (goes in the report)

    def mat(self, name):
        m = bpy.data.materials.new(name)
        if m.node_tree is None:
            m.use_nodes = True
        m.node_tree.nodes.clear()
        return m

    def node(self, mat, logical, candidates):
        idname = _node_type(candidates)
        self.used[logical] = idname
        return mat.node_tree.nodes.new(idname)

    def link(self, mat, out_socket, in_socket):
        mat.node_tree.links.new(out_socket, in_socket)

    def finish(self, mat, shader_node):
        out = self.node(mat, "material_output", ["ShaderNodeOutputMaterial"])
        shader_in = _enabled(out.inputs, "SHADER")[0]
        self.link(mat, _enabled(shader_node.outputs, "SHADER")[0], shader_in)

    def emission(self, mat, colour_rgba=None):
        n = self.node(mat, "emission", ["ShaderNodeEmission"])
        col_in = _enabled(n.inputs, "RGBA")[0]
        if colour_rgba is not None:
            col_in.default_value = colour_rgba
        return n, col_in

    def mix(self, mat):
        n = self.node(mat, "mix", ["ShaderNodeMix", "ShaderNodeMixRGB"])
        if hasattr(n, "data_type"):
            n.data_type = _pick_enum(type(n), "data_type", "RGBA")
        fac = _enabled(n.inputs, "VALUE")[0]
        a, b = _enabled(n.inputs, "RGBA")[:2]
        out = _enabled(n.outputs, "RGBA")[0]
        return n, fac, a, b, out

    def compare(self, mat, mode):
        """A Math node set to LESS_THAN / GREATER_THAN, found in this Blender's own enum."""
        n = self.node(mat, "math", ["ShaderNodeMath"])
        n.operation = _pick_enum(type(n), "operation", mode)
        return n

    def base_material(self, name, base_hex, dark_hex, z_threshold):
        """Flat base colour; below z_threshold (object-space height) the darker colour. Emission, so the rendered
        colour is the token colour exactly (view transform Standard)."""
        m = self.mat(name)
        coord = self.node(m, "texture_coordinate", ["ShaderNodeTexCoord"])
        sep = self.node(m, "separate_xyz", ["ShaderNodeSeparateXYZ"])
        self.link(m, _socket(coord.outputs, "Object"), sep.inputs[0])
        z_out = [o for o in sep.outputs if o.name.upper() == "Z"][0]
        less = self.compare(m, "LESS_THAN")
        self.link(m, z_out, less.inputs[0])
        less.inputs[1].default_value = z_threshold
        mix, fac, a, b, mix_out = self.mix(m)
        a.default_value = hex_to_linear_rgba(base_hex)
        b.default_value = hex_to_linear_rgba(dark_hex)
        self.link(m, _enabled(less.outputs, "VALUE")[0], fac)
        em, em_col = self.emission(m)
        self.link(m, mix_out, em_col)
        self.finish(m, em)
        return m

    def outline_material(self, name, ink_hex):
        m = self.mat(name)
        em, _ = self.emission(m, hex_to_linear_rgba(ink_hex))
        self.finish(m, em)
        m.use_backface_culling = True   # the hull's inward-facing normals are the culled side
        return m

    def ground_material(self, name, ground_hex, shadow_hex, threshold):
        """Flat ground; where a lit diffuse surface is darker than `threshold` (in the sun's shadow) the shadow colour.
        Hard edge, no gradient. Eevee only (shader-to-RGB)."""
        m = self.mat(name)
        diff = self.node(m, "diffuse", ["ShaderNodeBsdfDiffuse"])
        s2r = self.node(m, "shader_to_rgb", ["ShaderNodeShaderToRGB"])
        self.link(m, _enabled(diff.outputs, "SHADER")[0], s2r.inputs[0])
        bw = self.node(m, "rgb_to_bw", ["ShaderNodeRGBToBW"])
        self.link(m, _enabled(s2r.outputs, "RGBA")[0], bw.inputs[0])
        gt = self.compare(m, "GREATER_THAN")
        self.link(m, _enabled(bw.outputs, "VALUE")[0], gt.inputs[0])
        gt.inputs[1].default_value = threshold
        mix, fac, a, b, mix_out = self.mix(m)
        a.default_value = hex_to_linear_rgba(shadow_hex)   # fac 0: in shadow
        b.default_value = hex_to_linear_rgba(ground_hex)   # fac 1: lit
        self.link(m, _enabled(gt.outputs, "VALUE")[0], fac)
        em, em_col = self.emission(m)
        self.link(m, mix_out, em_col)
        self.finish(m, em)
        return m


def build_prop(kind):
    """A simple prop from bmesh (data API, no operators). Returns the list of new mesh objects."""
    import bmesh
    from mathutils import Matrix

    def make(name, builder):
        mesh = bpy.data.meshes.new(name)
        bm = bmesh.new()
        builder(bm)
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.scene.collection.objects.link(obj)
        return obj

    def cube(size, loc):
        def b(bm):
            bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(loc) @ Matrix.Diagonal((*size, 1.0)))
        return b

    def cylinder(r, h, loc):
        def b(bm):
            bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=r, radius2=r, depth=h,
                                  matrix=Matrix.Translation(loc))
        return b

    if kind == "cube":
        return [make("prop_cube", cube((1.0, 1.0, 1.0), (0, 0, 0.5)))]
    if kind == "cylinder":
        return [make("prop_cylinder", cylinder(0.5, 1.0, (0, 0, 0.5)))]
    if kind == "sign":
        return [make("prop_sign_post", cylinder(0.06, 1.0, (0, 0, 0.5))),
                make("prop_sign_board", cube((1.1, 0.1, 0.7), (0, 0, 1.35)))]
    raise ValueError(f"unknown prop '{kind}' (cube, cylinder, sign)")


def world_bbox(objs):
    from mathutils import Vector
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def apply_look(objs, tokens, role_names, per_slot, thickness, builder):
    """Give every mesh object the base material, the band and the hull outline. Returns report rows."""
    grid = tokens["grid"]
    ink_name, ink_hex = resolve_colour(tokens, SHADOW_COLOUR_ROLE)
    rows = []
    outline = builder.outline_material("arcade_outline", ink_hex)
    for i, obj in enumerate(objs):
        mesh = obj.data
        zs = [c[2] for c in obj.bound_box]
        z0, z1 = min(zs), max(zs)
        threshold = z0 + BAND_FRACTION * (z1 - z0)
        slots = max(1, len(mesh.materials)) if per_slot else 1
        roles = [resolve_role(tokens, role_names[(i + s) % len(role_names)]) for s in range(slots)]
        keep = [0] * len(mesh.polygons)
        mesh.polygons.foreach_get("material_index", keep)   # clearing the slots resets every face to slot 0
        mesh.materials.clear()
        for s, r in enumerate(roles):
            mesh.materials.append(builder.base_material(f"arcade_{r['base_name']}_{obj.name}_{s}",
                                                        r["base_hex"], r["dark_hex"], threshold))
        for _ in range(slots):                       # shell faces land on slot (face slot + offset)
            mesh.materials.append(outline)
        mesh.polygons.foreach_set("material_index", keep if slots > 1 else [0] * len(keep))
        mesh.update()
        mod = obj.modifiers.new("arcade_outline", _pick_enum(bpy.types.Modifier, "type", "SOLIDIFY"))      # after any Armature modifier already on the object
        mod.thickness = thickness / max(1e-6, sum(obj.scale) / 3.0)  # modifier works in local units
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.material_offset = slots
        rows.append({"object": obj.name, "roles": [r["role"] for r in roles],
                     "base": [r["base_hex"] for r in roles], "dark": [r["dark_hex"] for r in roles],
                     "slots": slots, "band_z_local": round(threshold, 4), "band_fraction": BAND_FRACTION,
                     "outline_thickness_world_m": round(thickness, 5), "outline_hex": ink_hex,
                     "outline_modifier_local": round(mod.thickness, 5)})
    return rows


def stage(scene, objs, tokens, builder, size):
    """Camera, hard sun, flat world and ground. Returns a dict for the report."""
    from mathutils import Vector
    lo, hi = world_bbox(objs)
    centre = (lo + hi) * 0.5
    radius = (hi - lo).length * 0.5

    engines = _enum_ids(bpy.types.RenderSettings, "engine")
    eevee = [e for e in engines if "EEVEE" in e]
    if not eevee:
        raise RuntimeError(f"no Eevee engine in {engines}")
    scene.render.engine = eevee[0]
    w, h = (int(v) for v in size.lower().split("x"))
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = w, h, 100
    scene.render.image_settings.file_format = _pick_enum(type(scene.render.image_settings), "file_format", "PNG")
    view = "unset"
    for candidate in ("Standard", "Raw"):   # colour-management view names (OCIO), not a fixed enum: try, then read back
        try:
            scene.view_settings.view_transform = candidate
            view = scene.view_settings.view_transform
            break
        except TypeError as exc:
            view = f"not set: {exc}"
    try:
        scene.eevee.taa_render_samples = 16
    except Exception:  # noqa: BLE001
        pass

    cam_data = bpy.data.cameras.new("arcade_cam")
    cam_data.lens, cam_data.sensor_width = 50, 36
    cam = bpy.data.objects.new("arcade_cam", cam_data)
    scene.collection.objects.link(cam)
    vfov = 2 * math.atan((36.0 * h / w / 2) / cam_data.lens)
    hfov = 2 * math.atan((36.0 / 2) / cam_data.lens)
    dist = radius * 1.08 / math.sin(min(vfov, hfov) / 2)
    pos = centre + Vector((-0.45, -1.0, 0.18)).normalized() * dist
    cam.location = pos
    cam.rotation_euler = (centre - pos).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam

    d = Vector(sun_direction(tokens["grid"]["shadow_dx"], tokens["grid"]["shadow_dy"]))
    sun_data = bpy.data.lights.new("arcade_sun", _pick_enum(bpy.types.Light, "type", "SUN"))
    sun_data.energy = 4.0
    sun_data.angle = 0.0            # a point-like sun: a hard shadow edge, no penumbra
    sun_data.use_shadow = True
    sun = bpy.data.objects.new("arcade_sun", sun_data)
    sun.rotation_euler = Vector((0, 0, -1)).rotation_difference(d).to_euler()
    scene.collection.objects.link(sun)

    size_g = max(hi.x - lo.x, hi.y - lo.y, 1.0) * 6
    gm = bpy.data.meshes.new("arcade_ground")
    gm.from_pydata([(-size_g, -size_g, 0), (size_g, -size_g, 0), (size_g, size_g, 0), (-size_g, size_g, 0)], [],
                   [(0, 1, 2, 3)])
    gm.update()
    ground = bpy.data.objects.new("arcade_ground", gm)
    ground.location = (0, 0, lo.z)
    scene.collection.objects.link(ground)
    ground_name, ground_hex = resolve_colour(tokens, GROUND_COLOUR)
    _, shadow_hex = resolve_colour(tokens, SHADOW_COLOUR_ROLE)
    ground_shadow = True
    try:
        gm.materials.append(builder_ground(tokens, ground_hex, shadow_hex))
    except RuntimeError as exc:           # an Eevee node is missing in this Blender: flat ground, no shadow colour
        ground_shadow = f"no: {exc}"
        flat = Builder(stage.used).mat("arcade_ground_flat")
        b = Builder(stage.used)
        em, _ = b.emission(flat, hex_to_linear_rgba(ground_hex))
        b.finish(flat, em)
        gm.materials.append(flat)

    world = bpy.data.worlds.new("arcade_world")
    if world.node_tree is None:
        world.use_nodes = True
    bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
    world_name, world_hex = resolve_colour(tokens, WORLD_COLOUR)
    _socket(bg.inputs, "Color").default_value = hex_to_linear_rgba(world_hex)
    _socket(bg.inputs, "Strength").default_value = 0.8
    scene.world = world
    return {"engine": eevee[0], "view_transform": view, "size": [w, h], "camera_distance_m": round(dist, 3),
            "sun_direction": [round(x, 4) for x in d], "sun_elevation_deg": SUN_ELEVATION_DEG,
            "sun_angle_rad": sun_data.angle, "sun_use_shadow": sun_data.use_shadow,
            "ground_colour": ground_hex, "ground_hard_shadow_colour": shadow_hex,
            "ground_shadow_node": ground_shadow, "world_colour": world_hex}


def builder_ground(tokens, ground_hex, shadow_hex):
    # measured in Blender 5.2 Eevee (sun 4.0, world 0.8): a white diffuse floor reads about 0.62 in the sun's shadow and
    # 1.0 or more in the sun, so the cut is 0.8. Re-measure if the sun or world strength changes.
    return Builder(stage.used).ground_material("arcade_ground_mat", ground_hex, shadow_hex, GROUND_SHADOW_CUT)


stage.used = {}


def parse_args(argv):
    opts = {"prop": None, "blend": None, "role": "auto", "per_slot": False, "out_dir": None, "size": "640x360",
            "name": None, "tokens": None, "outline_scale": 1.0}
    flags = {"--prop": "prop", "--blend": "blend", "--role": "role", "--out-dir": "out_dir", "--size": "size",
             "--name": "name", "--tokens": "tokens", "--outline-scale": "outline_scale"}
    it = iter(argv)
    for a in it:
        if a == "--per-slot":
            opts["per_slot"] = True
        elif a in flags:
            opts[flags[a]] = float(next(it)) if a == "--outline-scale" else next(it)
        else:
            raise SystemExit(f"unknown argument {a}")
    return opts


def blender_main(argv):
    opts = parse_args(argv)
    if not opts["out_dir"]:
        raise SystemExit("--out-dir is required")
    label = opts["name"] or (f"prop-{opts['prop']}" if opts["prop"] else "blend")
    out_dir = check_out_dir(opts["out_dir"], label=label)
    tokens = read_tokens(opts["tokens"])
    scene = bpy.context.scene
    used = stage.used
    if opts["prop"]:
        for stale in list(bpy.data.objects):        # the factory-startup cube, light and camera are not ours
            bpy.data.objects.remove(stale, do_unlink=True)
        objs = build_prop(opts["prop"])
    else:
        objs = [o for o in bpy.data.objects if o.type == "MESH"]
        if not objs:
            raise SystemExit("the opened .blend has no mesh objects")
    # object count is the real meshes only; stage helpers are added after and listed apart
    role_names = ["cyan", "gold"] if opts["role"] == "auto" else [opts["role"]]
    lo, hi = world_bbox(objs)
    ref = max(hi.x - lo.x, hi.y - lo.y, hi.z - lo.z)
    thickness = outline_thickness(tokens["grid"]["stroke_thick"], ref) * opts["outline_scale"]
    builder = Builder(used)
    rows = apply_look(objs, tokens, role_names, opts["per_slot"], thickness, builder)
    staged = stage(scene, objs, tokens, builder, opts["size"])

    out_dir.mkdir(parents=True, exist_ok=True)
    png = out_dir / f"{label}.png"
    report_path = out_dir / f"{label}_report.json"
    if png.exists() or report_path.exists():
        raise SystemExit(f"refused: {png} or its report exists")
    scene.render.filepath = str(png)
    bpy.ops.render.render(write_still=True)
    report = {
        "schema": "bfs.arcade-look.v1", "label": label, "tokens": str(tokens_path() if not opts["tokens"] else opts["tokens"]),
        "tokens_name": tokens.get("name"), "tokens_version": tokens.get("version"),
        "blender": bpy.app.version_string, "source": opts["blend"] or f"prop:{opts['prop']}",
        "object_count": len(objs), "objects": rows,
        "helpers": ["arcade_cam", "arcade_sun", "arcade_ground"],
        "grid": {"icon_grid_px": ICON_GRID, "stroke_thick": tokens["grid"]["stroke_thick"],
                 "shadow_dx": tokens["grid"]["shadow_dx"], "shadow_dy": tokens["grid"]["shadow_dy"]},
        "outline": {"ref_size_m": round(ref, 4), "thickness_m": round(thickness, 5),
                    "scale": opts["outline_scale"],
                    "rule": "stroke_thick / 96 * largest size of the whole prop or figure * scale"},
        "stage": staged, "node_types_used": dict(used), "backface_culling": True,
        "png": str(png), "png_bytes": png.stat().st_size if png.exists() else 0,
        "not_verified": ["the owner has not judged the look", "no .blend saved; the scene exists only in this run",
                         "Eevee only; Cycles would ignore shader-to-RGB on the ground"],
    }
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_ARCADE_LOOK_OK", json.dumps({"png": str(png), "objects": len(objs), "bytes": report["png_bytes"]}))


# ---------------------------------------------------------------- command line (plain Python)

def blender_exe() -> Path:
    return Path(os.environ.get("BFS_BLENDER") or DEFAULT_BLENDER)


def run_blender(args, blend=None, timeout=300, env=None):
    """Start Blender headless on this file. Returns the CompletedProcess. Raises FileNotFoundError if no Blender."""
    exe = blender_exe()
    if not exe.is_file():
        raise FileNotFoundError(f"blender.exe not found at {exe} (set BFS_BLENDER)")
    cmd = [str(exe), "-b", "--factory-startup", "-noaudio"]
    if blend:
        cmd.append(str(blend))
    cmd += ["--python", str(Path(__file__).resolve()), "--"] + [str(a) for a in args]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)


def main(argv):
    if len(argv) >= 2 and argv[1] == "palette":
        tokens = read_tokens()
        role = argv[argv.index("--role") + 1] if "--role" in argv else "cyan"
        print(json.dumps({"tokens": tokens.get("name"), "role": resolve_role(tokens, role),
                          "linear_base": hex_to_linear_rgba(resolve_role(tokens, role)["base_hex"]),
                          "outline": resolve_colour(tokens, SHADOW_COLOUR_ROLE),
                          "outline_thickness_for_1m": outline_thickness(tokens["grid"]["stroke_thick"], 1.0)}, indent=1))
        return 0
    if len(argv) >= 2 and argv[1] == "run":
        args = argv[2:]
        opts = parse_args(args)
        label = opts["name"] or (f"prop-{opts['prop']}" if opts["prop"] else "blend")
        check_out_dir(opts["out_dir"] or "", label=label)   # refuse early, before Blender starts
        proc = run_blender(args, blend=opts["blend"])
        sys.stdout.write("\n".join(l for l in proc.stdout.splitlines() if "BFS_ARCADE_LOOK" in l or "rror" in l) + "\n")
        if proc.returncode != 0 or "Traceback" in proc.stdout + proc.stderr or "BFS_ARCADE_LOOK_OK" not in proc.stdout:
            sys.stderr.write(proc.stdout[-2000:] + proc.stderr[-2000:])
            return 1
        return 0
    print(__doc__)
    return 2


if bpy is not None and "--" in sys.argv:
    blender_main(sys.argv[sys.argv.index("--") + 1:])
elif __name__ == "__main__":
    raise SystemExit(main(sys.argv))
