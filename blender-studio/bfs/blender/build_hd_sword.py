"""Build the film's hero sword: a high-end, blocky-compatible prop of our own design, headless. Nothing downloaded.

python -m bfs blender run bfs\\blender\\build_hd_sword.py -- [--out library\\props\\OBJ-015_hero-sword_v001.blend]
    [--blend <saved sword to look at instead of building>] [--render renders\\_checks\\hdset_sword_v001]
    [--views full,guard] [--engine {cycles,eevee}] [--samples 64] [--report <json under projects or library>]

Without --out nothing is saved: build, look, change, repeat. The file holds ONE mesh object, `hero-sword` (so
bfs\\blender\\animate.py hold() can put it in a hand): blade along local +Z, pommel bottom on z = 0. The film keyframes
the unlinked Emission Strength of the material `hero_sword_glow`.

This file also holds the small helpers the HD set shares (build_hd_hall.py imports them): mesh builder, node shader,
render setup and picture guard.
"""

import json
import math
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402
from mathutils.geometry import tessellate_polygon  # noqa: E402

from bfs import paths, saveguard  # noqa: E402

NAME = "hero-sword"
GRIP = (0.0, 0.0, 0.17)
HOLD_DIR = (0.0, -0.85, 0.52)
TIP_Z = 1.10
BLADE_BASE_Z = 0.362          # where steel first shows above the guard
GLOW_STRENGTH = 5.0


# ---------------------------------------------------------------------------------------------------- shared helpers

def parse_args(defaults, flags=()):
    """--key value pairs (and bare --flag names) after `--`. Unknown arguments stop the run."""
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = dict(defaults)
    opts.update({f: False for f in flags})
    i = 0
    while i < len(argv):
        key = argv[i][2:]
        if argv[i].startswith("--") and key in flags:
            opts[key] = True
            i += 1
            continue
        if not argv[i].startswith("--") or key not in defaults or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    return opts


def picture_path(folder, name):
    """A new .png under the repo's renders folder."""
    target = (Path(folder) / f"{name}.png").resolve()
    if (paths.repo_root() / "renders").resolve() not in target.parents:
        raise SystemExit(f"pictures only go under renders: {target}")
    if target.exists():
        raise SystemExit(f"{target} exists; use a new folder")
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


def setup_render(scene, engine="cycles", samples=64, size=(960, 540), exposure=0.0):
    """Cycles on the OptiX GPU with denoising, or EEVEE with ray tracing. Returns what was really set."""
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.exposure = exposure
    info = {"engine": engine, "samples": samples, "size": list(size), "exposure": exposure}
    if engine == "cycles":
        scene.render.engine = "CYCLES"
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.refresh_devices()
        for dev in prefs.devices:
            dev.use = dev.type == "OPTIX"
        used = [d.name for d in prefs.devices if d.use]
        scene.cycles.device = "GPU" if used else "CPU"
        scene.cycles.samples = samples
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.01
        scene.cycles.use_denoising = True
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
            scene.cycles.denoising_use_gpu = True
        except (TypeError, AttributeError):
            pass
        scene.cycles.sample_clamp_indirect = 8.0
        info.update(devices=used, device=scene.cycles.device, denoiser=scene.cycles.denoiser)
    else:
        items = ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT")
        for ident in items:
            try:
                scene.render.engine = ident
                break
            except TypeError:
                continue
        ee = scene.eevee
        for key, value in (("taa_render_samples", samples), ("use_shadows", True), ("shadow_ray_count", 2),
                           ("shadow_step_count", 12), ("use_raytracing", True), ("ray_tracing_method", "SCREEN"),
                           ("use_fast_gi", True), ("fast_gi_method", "GLOBAL_ILLUMINATION"), ("fast_gi_ray_count", 2),
                           ("fast_gi_step_count", 12), ("volumetric_end", 40.0), ("volumetric_samples", 64),
                           ("use_volumetric_shadows", True)):
            if hasattr(ee, key):
                setattr(ee, key, value)
        info["engine_id"] = scene.render.engine
    return info


class Shader:
    """A node material written as expressions: every helper returns an output socket."""

    def __init__(self, name):
        self.mat = bpy.data.materials.new(name)
        self.mat.use_nodes = True
        self.nt = self.mat.node_tree
        self.nt.nodes.clear()
        self.out = self.nt.nodes.new("ShaderNodeOutputMaterial")

    @staticmethod
    def _find(sockets, key):
        if isinstance(key, int):
            return sockets[key]
        return next(s for s in sockets if s.name == key and s.enabled)

    def set(self, node, key, value):
        sock = self._find(node.inputs, key)
        if isinstance(value, bpy.types.NodeSocket):
            self.nt.links.new(value, sock)
        else:
            if sock.type == "RGBA" and len(value) == 3:
                value = (*value, 1.0)
            sock.default_value = value

    def node(self, kind, inputs=(), **props):
        n = self.nt.nodes.new(kind)
        for key, value in props.items():
            setattr(n, key, value)
        for key, value in dict(inputs).items():
            if value is not None:
                self.set(n, key, value)
        return n

    def position(self):
        return self.node("ShaderNodeNewGeometry").outputs["Position"]

    def normal(self):
        return self.node("ShaderNodeNewGeometry").outputs["Normal"]

    def object_coords(self):
        return self.node("ShaderNodeTexCoord").outputs["Object"]

    def object_random(self):
        return self.node("ShaderNodeObjectInfo").outputs["Random"]

    def attribute(self, name, output="Factor"):
        return self.node("ShaderNodeAttribute", attribute_name=name).outputs[output]

    def separate(self, vec):
        return self.node("ShaderNodeSeparateXYZ", {"Vector": vec}).outputs

    def combine(self, x=0.0, y=0.0, z=0.0):
        return self.node("ShaderNodeCombineXYZ", {"X": x, "Y": y, "Z": z}).outputs["Vector"]

    def mapping(self, vec, scale=(1, 1, 1), loc=(0, 0, 0), rot=(0, 0, 0)):
        return self.node("ShaderNodeMapping", {"Vector": vec, "Scale": scale, "Location": loc,
                                               "Rotation": rot}).outputs["Vector"]

    def vadd(self, a, b, op="ADD"):
        return self.node("ShaderNodeVectorMath", {0: a, 1: b}, operation=op).outputs["Vector"]

    def noise(self, vec, scale, detail=3.0, rough=0.55, distortion=0.0, colour=False):
        n = self.node("ShaderNodeTexNoise", {"Vector": vec, "Scale": scale, "Detail": detail, "Roughness": rough,
                                             "Distortion": distortion})
        return n.outputs["Color" if colour else "Factor"]

    def voronoi(self, vec, scale, feature="F1", randomness=1.0, colour=False):
        n = self.node("ShaderNodeTexVoronoi", {"Vector": vec, "Scale": scale, "Randomness": randomness},
                      feature=feature)
        return n.outputs["Color" if colour else "Distance"]

    def wave(self, vec, scale, distortion=2.0, detail=2.0, axis="X", detail_scale=1.0):
        n = self.node("ShaderNodeTexWave", {"Vector": vec, "Scale": scale, "Distortion": distortion, "Detail": detail,
                                            "Detail Scale": detail_scale}, bands_direction=axis)
        return n.outputs["Factor"]

    def math(self, op, a, b=0.0, clamp=False):
        return self.node("ShaderNodeMath", {0: a, 1: b}, operation=op, use_clamp=clamp).outputs["Value"]

    def remap(self, value, a, b, c=0.0, d=1.0, smooth=False):
        n = self.node("ShaderNodeMapRange", interpolation_type="SMOOTHSTEP" if smooth else "LINEAR", clamp=True)
        for key, v in (("Value", value), ("From Min", a), ("From Max", b), ("To Min", c), ("To Max", d)):
            self.set(n, key, v)
        return n.outputs["Result"]

    def ramp(self, fac, stops):
        n = self.node("ShaderNodeValToRGB", {0: fac})
        elements = n.color_ramp.elements
        while len(elements) < len(stops):
            elements.new(0.5)
        for el, (pos, colour) in zip(elements, stops):
            el.position = pos
            el.color = (*colour, 1.0)
        return n.outputs["Color"]

    def mix(self, fac, a, b, blend="MIX"):
        n = self.node("ShaderNodeMix", data_type="RGBA", blend_type=blend)
        self.set(n, "Factor", fac)
        self.set(n, "A", a)
        self.set(n, "B", b)
        return next(s for s in n.outputs if s.enabled)

    def bump(self, height, strength=0.5, distance=0.01, normal=None):
        return self.node("ShaderNodeBump", {"Height": height, "Strength": strength, "Distance": distance,
                                            "Normal": normal}).outputs["Normal"]

    def principled(self, **inputs):
        n = self.node("ShaderNodeBsdfPrincipled")
        for key, value in inputs.items():
            if value is not None:
                self.set(n, key.replace("_", " "), value)
        self.nt.links.new(n.outputs["BSDF"], self.out.inputs["Surface"])
        return n


class MeshBuilder:
    """Vertex and face lists with a material and a smooth flag per face; faces are turned to face `out`."""

    def __init__(self):
        self.verts, self.faces, self.mats, self.smooth = [], [], [], []

    def vert(self, p):
        self.verts.append(Vector(p))
        return len(self.verts) - 1

    def loop(self, points):
        return [self.vert(p) for p in points]

    def normal_of(self, ids):
        n = Vector((0.0, 0.0, 0.0))
        for a, b in zip(ids, ids[1:] + ids[:1]):
            p, q = self.verts[a], self.verts[b]
            n.x += (p.y - q.y) * (p.z + q.z)
            n.y += (p.z - q.z) * (p.x + q.x)
            n.z += (p.x - q.x) * (p.y + q.y)
        return n

    def centre_of(self, ids):
        return sum((self.verts[i] for i in ids), Vector()) / len(ids)

    def face(self, ids, mat, out=None, smooth=False):
        ids = list(ids)
        if out is not None and self.normal_of(ids).dot(Vector(out)) < 0:
            ids.reverse()
        self.faces.append(ids)
        self.mats.append(mat)
        self.smooth.append(smooth)

    def bridge(self, a, b, mat, centre=None, out=None, smooth=False, closed=True):
        """Quads between two vertex loops of the same length, facing away from `centre` (a point) or along `out`."""
        n = len(a)
        for i in range(n if closed else n - 1):
            j = (i + 1) % n
            ids = [a[i], a[j], b[j], b[i]]
            direction = out(self.centre_of(ids)) if callable(out) else out
            if direction is None:
                direction = self.centre_of(ids) - Vector(centre)
            self.face(ids, mat, direction, smooth)

    def loft(self, loops, mats, smooth=False, cap_start=True, cap_end=True):
        """Join loops of points (each around the loft axis) and close the ends. `mats` is one index or one per band."""
        ids = [self.loop(points) for points in loops]
        centres = [self.centre_of(i) for i in ids]
        bands = len(ids) - 1
        mats = [mats] * bands if isinstance(mats, int) else list(mats)
        for k in range(bands):
            mid = (centres[k] + centres[k + 1]) / 2.0
            self.bridge(ids[k], ids[k + 1], mats[k], centre=mid, smooth=smooth)
        if cap_start:
            self.face(ids[0], mats[0], centres[0] - centres[1])
        if cap_end:
            self.face(ids[-1], mats[-1], centres[-1] - centres[-2])
        return ids

    def box(self, centre, size, mat, chamfer=0.0, turn=None):
        """A box with flat chamfers on every edge (6 faces, 12 edge strips, 8 corner triangles)."""
        h = Vector(size) / 2.0
        c = min(chamfer, min(h) * 0.9)
        turn = turn or Matrix.Identity(3)
        centre = Vector(centre)
        ids = {}
        signs = [(sx, sy, sz) for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)]
        for s in signs:
            if c <= 0:
                i = self.vert(centre + turn @ Vector((s[0] * h.x, s[1] * h.y, s[2] * h.z)))
                ids[s] = [i, i, i]
                continue
            three = []
            for axis in range(3):
                p = [s[k] * (h[k] if k == axis else h[k] - c) for k in range(3)]
                three.append(self.vert(centre + turn @ Vector(p)))
            ids[s] = three
        for axis in range(3):
            u, v = [k for k in range(3) if k != axis]
            for side in (-1, 1):
                ring = []
                for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                    s = [0, 0, 0]
                    s[axis], s[u], s[v] = side, su, sv
                    ring.append(ids[tuple(s)][axis])
                normal = Vector((0, 0, 0))
                normal[axis] = side
                self.face(ring, mat, turn @ normal)
        if c <= 0:
            return
        for axis in range(3):
            u, v = [k for k in range(3) if k != axis]
            for su in (-1, 1):
                for sv in (-1, 1):
                    a, b = [0, 0, 0], [0, 0, 0]
                    a[axis], a[u], a[v] = -1, su, sv
                    b[axis], b[u], b[v] = 1, su, sv
                    ring = [ids[tuple(a)][u], ids[tuple(b)][u], ids[tuple(b)][v], ids[tuple(a)][v]]
                    normal = Vector((0, 0, 0))
                    normal[u], normal[v] = su, sv
                    self.face(ring, mat, turn @ normal)
        for s in signs:
            self.face(list(ids[s]), mat, turn @ Vector(s))

    def mesh(self, name, materials, sharp_deg=32.0):
        me = bpy.data.meshes.new(name)
        me.from_pydata([tuple(v) for v in self.verts], [], self.faces)
        for mat in materials:
            me.materials.append(mat)
        me.polygons.foreach_set("material_index", self.mats)
        me.polygons.foreach_set("use_smooth", self.smooth)
        me.update()
        if any(self.smooth):
            me.set_sharp_from_angle(angle=math.radians(sharp_deg))
        return me

    def object(self, name, materials, collection=None, sharp_deg=32.0):
        ob = bpy.data.objects.new(name, self.mesh(name, materials, sharp_deg))
        (collection or bpy.context.scene.collection).objects.link(ob)
        return ob


def triangle_count(objects):
    """Triangles of the evaluated meshes, counted per object (every instance counts)."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    total, seen = 0, {}
    for ob in objects:
        if ob.type != "MESH":
            continue
        key = ob.data.name
        if key not in seen or ob.modifiers:
            ev = ob.evaluated_get(depsgraph)
            me = ev.to_mesh()
            me.calc_loop_triangles()
            seen[key] = len(me.loop_triangles)
            ev.to_mesh_clear()
        total += seen[key]
    return total


# ------------------------------------------------------------------------------------------------------ materials

def sword_materials():
    made = {}

    def keep(shader):
        made[shader.mat.name] = shader.mat
        return shader

    s = keep(Shader("hero_sword_steel"))
    co = s.object_coords()
    flow = s.wave(s.mapping(co, scale=(1.0, 1.0, 0.28)), 38.0, distortion=11.0, detail=3.0, axis="X",
                  detail_scale=0.7)
    cloud = s.noise(co, 22.0, 4.0, 0.62)
    base = s.ramp(flow, [(0.15, (0.46, 0.51, 0.60)), (0.5, (0.62, 0.66, 0.74)), (0.9, (0.78, 0.81, 0.86))])
    base = s.mix(s.remap(cloud, 0.4, 0.72, 0.0, 0.55), base, (0.38, 0.42, 0.50))
    streak = s.noise(s.mapping(co, scale=(320.0, 320.0, 12.0)), 1.0, 2.0)
    rough = s.math("ADD", s.remap(streak, 0.3, 0.7, 0.27, 0.37), s.remap(cloud, 0.3, 0.7, -0.05, 0.09))
    scratch = s.noise(s.mapping(co, scale=(700.0, 700.0, 28.0), rot=(0.0, 0.07, 0.0)), 1.0, 1.0)
    height = s.math("ADD", s.math("MULTIPLY", scratch, 0.5), s.math("MULTIPLY", flow, 0.30))
    s.principled(Base_Color=base, Metallic=1.0, Roughness=rough, Normal=s.bump(height, 0.08, 0.0005))

    s = keep(Shader("hero_sword_edge"))
    co = s.object_coords()
    grind = s.noise(s.mapping(co, scale=(260.0, 260.0, 9.0)), 1.0, 2.0)
    s.principled(Base_Color=(0.82, 0.86, 0.92), Metallic=1.0, Roughness=s.remap(grind, 0.3, 0.7, 0.08, 0.2),
                 Normal=s.bump(grind, 0.06, 0.0005))

    s = keep(Shader("hero_sword_channel"))
    co = s.object_coords()
    grain = s.noise(co, 220.0, 3.0)
    s.principled(Base_Color=s.ramp(grain, [(0.35, (0.012, 0.022, 0.036)), (0.7, (0.035, 0.058, 0.082))]),
                 Metallic=1.0, Roughness=s.remap(grain, 0.3, 0.7, 0.34, 0.55), Normal=s.bump(grain, 0.2, 0.0008))

    s = keep(Shader("hero_sword_dark"))
    co = s.object_coords()
    mottle = s.noise(co, 38.0, 5.0, 0.65)
    pits = s.voronoi(co, 260.0)
    base = s.ramp(mottle, [(0.3, (0.018, 0.021, 0.028)), (0.55, (0.055, 0.062, 0.078)), (0.78, (0.14, 0.14, 0.15))])
    s.principled(Base_Color=base, Metallic=1.0, Roughness=s.remap(mottle, 0.3, 0.75, 0.48, 0.24),
                 Normal=s.bump(s.math("ADD", pits, s.math("MULTIPLY", mottle, 1.6)), 0.25, 0.0012))

    s = keep(Shader("hero_sword_gold"))
    co = s.object_coords()
    hammer = s.voronoi(co, 150.0, feature="SMOOTH_F1")
    tarnish = s.noise(co, 30.0, 4.0, 0.65)
    base = s.ramp(tarnish, [(0.32, (0.30, 0.15, 0.035)), (0.55, (0.78, 0.50, 0.15)), (0.8, (0.98, 0.72, 0.30))])
    s.principled(Base_Color=base, Metallic=1.0, Roughness=s.remap(tarnish, 0.3, 0.75, 0.42, 0.18),
                 Normal=s.bump(hammer, 0.22, 0.0015))

    for name, dark, light in (("hero_sword_leather", (0.060, 0.022, 0.010), (0.200, 0.082, 0.030)),
                              ("hero_sword_leather_dark", (0.006, 0.004, 0.004), (0.028, 0.016, 0.012))):
        s = keep(Shader(name))
        co = s.object_coords()
        cells = s.voronoi(co, 520.0, feature="DISTANCE_TO_EDGE")
        wear = s.noise(co, 55.0, 4.0, 0.65)
        base = s.mix(s.remap(wear, 0.35, 0.72), dark, light)
        s.principled(Base_Color=base, Roughness=s.remap(wear, 0.3, 0.75, 0.62, 0.36),
                     Normal=s.bump(s.math("ADD", s.remap(cells, 0.0, 0.18), wear), 0.45, 0.0012))

    s = keep(Shader("hero_sword_glow"))          # the film keys Emission Strength: keep that socket unlinked
    co = s.object_coords()
    flicker = s.noise(s.mapping(co, scale=(90.0, 90.0, 26.0)), 1.0, 2.0)
    hue = s.ramp(flicker, [(0.3, (0.004, 0.14, 0.70)), (0.55, (0.015, 0.46, 1.0)), (0.78, (0.16, 0.82, 1.0))])
    s.principled(Base_Color=(0.004, 0.03, 0.06), Roughness=0.35, Emission_Color=hue,
                 Emission_Strength=GLOW_STRENGTH)

    s = keep(Shader("hero_sword_gem"))
    co = s.object_coords()
    inner = s.voronoi(co, 230.0, colour=True)
    tone = s.separate(inner)[0]
    s.principled(Base_Color=s.ramp(tone, [(0.1, (0.002, 0.05, 0.10)), (0.6, (0.01, 0.30, 0.45)),
                                          (0.95, (0.25, 0.85, 0.95))]),
                 Roughness=0.04, Coat_Weight=1.0, Coat_Roughness=0.02,
                 Emission_Color=s.ramp(tone, [(0.15, (0.0, 0.08, 0.2)), (0.9, (0.1, 0.75, 1.0))]),
                 Emission_Strength=1.1)
    return made


# ------------------------------------------------------------------------------------------------------- geometry

def octagon(rx, ry, z, cut=0.42):
    """Eight points around the Z axis with flat sides facing +-X and +-Y."""
    pts = [(1, -cut), (1, cut), (cut, 1), (-cut, 1), (-1, cut), (-1, -cut), (-cut, -1), (cut, -1)]
    return [(x * rx, y * ry, z) for x, y in pts]


def inset(points, width):
    """Move every corner of a counter-clockwise polygon of (x, z) inward by `width` (mitred)."""
    out = []
    n = len(points)
    for i, p in enumerate(points):
        a, b = Vector(points[i - 1]), Vector(points[(i + 1) % n])
        p = Vector(p)
        e0, e1 = (p - a).normalized(), (b - p).normalized()
        n0, n1 = Vector((-e0.y, e0.x)), Vector((-e1.y, e1.x))
        out.append(tuple(p + (n0 + n1) * (width / max(1.0 + n0.dot(n1), 0.25))))
    return out


BLADE_FLOOR_Y = 0.0042


def face_y(x):
    """Half thickness of the blade's flat at a distance x from the middle: highest at the ridge."""
    return 0.0108 - 0.072 * abs(x)


def blade(mb, mat):
    right = [(0.040, 0.340), (0.040, 0.405), (0.062, 0.405), (0.062, 0.515), (0.048, 0.515), (0.048, 0.545),
             (0.064, 0.545), (0.064, 0.825), (0.052, 0.825), (0.052, 0.925), (0.040, 0.925), (0.040, 0.985),
             (0.028, 0.985), (0.028, 1.040), (0.015, 1.040), (0.015, 1.072)]
    outline = right + [(0.0, TIP_Z)] + [(-x, z) for x, z in reversed(right)]
    flat = inset(outline, 0.0075)
    edge_y, floor_y = 0.0009, BLADE_FLOOR_Y
    channel = [(0.0, 0.384), (0.0170, 0.408), (0.0170, 0.926), (0.0, 0.962), (-0.0170, 0.926), (-0.0170, 0.408)]
    bottom = inset(channel, 0.0028)
    count = len(right)                                      # outline: the right side, the tip, the left side
    bottom_z, tip_z = flat[0][1], flat[count][1]
    halves = {1: [(0.0, bottom_z)] + flat[:count] + [(0.0, tip_z)] + [(0.0, 0.962), (0.0170, 0.926), (0.0170, 0.408),
                                                                      (0.0, 0.384)],
              -1: [(0.0, tip_z)] + flat[count + 1:] + [(0.0, bottom_z), (0.0, 0.384), (-0.0170, 0.408),
                                                       (-0.0170, 0.926), (0.0, 0.962)]}
    outer = {s: mb.loop([(x, s * edge_y, z) for x, z in outline]) for s in (-1, 1)}
    for s in (-1, 1):
        inner = mb.loop([(x, s * face_y(x), z) for x, z in flat])
        n = len(outline)
        for i in range(n):
            j = (i + 1) % n
            dx, dz = outline[j][0] - outline[i][0], outline[j][1] - outline[i][1]
            mb.face([outer[s][i], outer[s][j], inner[j], inner[i]], mat["edge"], Vector((dz, s * math.hypot(dx, dz), -dx)))
        for half in halves.values():                        # two flats sloping off a middle ridge
            ids = mb.loop([(x, s * face_y(x), z) for x, z in half])
            for tri in tessellate_polygon([[Vector((x, z, 0.0)) for x, z in half]]):
                mb.face([ids[k] for k in tri], mat["steel"], (0.0, s, 0.0))
        rim = mb.loop([(x, s * face_y(x), z) for x, z in channel])
        low = mb.loop([(x, s * floor_y, z) for x, z in bottom])
        mid = Vector((0.0, 0.0, 0.67))
        mb.bridge(rim, low, mat["channel"],
                  out=lambda c, s=s: Vector((-c.x, s * 0.02, (mid.z - c.z) * 0.02 if abs(c.x) < 0.01 else 0.0)))
        mb.face(low, mat["channel"], (0.0, s, 0.0))
    n = len(outline)
    for i in range(n):
        j = (i + 1) % n
        dx, dz = outline[j][0] - outline[i][0], outline[j][1] - outline[i][1]
        mb.face([outer[-1][i], outer[-1][j], outer[1][j], outer[1][i]], mat["edge"], (dz, 0.0, -dx))
    runes(mb, mat, floor_y)
    for s in (-1, 1):                                      # gold inlay lines beside the channel
        for x in (-0.0300, 0.0300):
            for z0, z1 in ((0.425, 0.500), (0.560, 0.700), (0.712, 0.810)):
                mb.box((x, s * (face_y(x) + 0.0002), (z0 + z1) / 2), (0.0026, 0.0016, z1 - z0), mat["gold"], 0.0005)
            for z in (0.5085, 0.706, 0.8185):
                mb.box((x, s * (face_y(x) + 0.0003), z), (0.0052, 0.0020, 0.0052), mat["gold"], 0.0006,
                       Matrix.Rotation(math.pi / 4, 3, "Y"))


GLYPHS = (("#.#", "#.#", ".#.", ".#.", "###"), ("###", "..#", ".#.", "#..", "#.#"),
          (".#.", "###", ".#.", "#.#", "#.#"), ("#..", "###", "..#", ".##", ".#."),
          ("##.", ".#.", "###", ".#.", ".##"), ("#.#", ".#.", "#.#", ".#.", ".#."),
          ("###", "#..", "#.#", "..#", "###"), (".#.", "#.#", "###", ".#.", "#.#"))


def runes(mb, mat, floor_y):
    """Our own block glyphs, raised from the channel floor on both faces, between two thin lines of light."""
    cw, ch, high = 0.0048, 0.0072, 0.0024
    pitch, first = 0.0605, 0.432
    for s in (-1, 1):
        y0, y1 = s * floor_y, s * (floor_y + high)
        for g, glyph in enumerate(GLYPHS):
            rows = [r if s < 0 else r[::-1] for r in glyph]
            base = first + g * pitch
            filled = {(c, 4 - r) for r, row in enumerate(rows) for c, ch_ in enumerate(row) if ch_ == "#"}
            for c, r in sorted(filled):
                x0, x1 = (c - 1.5) * cw, (c - 0.5) * cw
                z0, z1 = base + r * ch, base + (r + 1) * ch
                ring = [(x0, z0), (x1, z0), (x1, z1), (x0, z1)]
                top = mb.loop([(x, y1, z) for x, z in ring])
                low = mb.loop([(x, y0, z) for x, z in ring])
                mb.face(top, mat["glow"], (0, s, 0))
                for k, (dc, dr, normal) in enumerate(((0, -1, (0, 0, -1)), (1, 0, (1, 0, 0)), (0, 1, (0, 0, 1)),
                                                      (-1, 0, (-1, 0, 0)))):
                    if (c + dc, r + dr) in filled:
                        continue
                    j = (k + 1) % 4
                    mb.face([low[k], low[j], top[j], top[k]], mat["glow"], normal)
            if g < len(GLYPHS) - 1:
                mb.box((0.0, s * (floor_y + 0.0008), base + 5 * ch + (pitch - 5 * ch) / 2), (0.0052, 0.0016, 0.0052),
                       mat["glow"], 0.0, Matrix.Rotation(math.pi / 4, 3, "Y"))
        for x in (-0.0112, 0.0112):
            mb.box((x, s * (floor_y + 0.0006), 0.667), (0.0013, 0.0012, 0.500), mat["glow"])
        mb.box((0.0, s * (floor_y + 0.0006), 0.4140), (0.0095, 0.0012, 0.0095), mat["glow"], 0.0,
               Matrix.Rotation(math.pi / 4, 3, "Y"))
        mb.box((0.0, s * (floor_y + 0.0006), 0.9300), (0.0080, 0.0012, 0.0080), mat["glow"], 0.0,
               Matrix.Rotation(math.pi / 4, 3, "Y"))


def gem(mb, mat, x, y, z, radius, side):
    """An eight-sided cut stone in a gold bezel, facing `side` (-1 or +1 along Y)."""
    def ring(r, depth):
        return [(x + math.cos(math.pi / 8 + k * math.pi / 4) * r, y + side * depth,
                 z + math.sin(math.pi / 8 + k * math.pi / 4) * r) for k in range(8)]

    mb.loft([ring(radius * 1.42, -0.002), ring(radius * 1.42, 0.0034), ring(radius * 1.22, 0.0052),
             ring(radius * 1.06, 0.0034)], mat["gold"], cap_start=False, cap_end=False)
    mb.loft([ring(radius * 1.08, 0.0022), ring(radius * 0.92, 0.0066), ring(radius * 0.52, 0.0100)], mat["gem"],
            cap_start=False, cap_end=True)
    for k in range(4):                                     # four claws
        a = math.pi / 4 + k * math.pi / 2
        mb.box((x + math.cos(a) * radius * 1.12, y + side * 0.0055, z + math.sin(a) * radius * 1.12),
               (0.0050, 0.0042, 0.0050), mat["gold"], 0.0013, Matrix.Rotation(-a, 3, "Y"))


def guard(mb, mat):
    mb.box((0.0, 0.0, 0.3320), (0.090, 0.052, 0.068), mat["dark"], 0.0075)
    for s in (-1, 1):
        face = s * 0.0262
        for z in (0.3040, 0.3600):                          # gold frame round the stone
            mb.box((0.0, face, z), (0.070, 0.0040, 0.0055), mat["gold"], 0.0016)
        for x in (-0.0355, 0.0355):
            mb.box((x, face, 0.3320), (0.0055, 0.0040, 0.0510), mat["gold"], 0.0016)
        for x in (-0.0262, 0.0262):
            for z in (0.3133, 0.3507):
                mb.box((x, face, z), (0.0058, 0.0048, 0.0058), mat["gold"], 0.0020, Matrix.Rotation(math.pi / 4, 3, "Y"))
        gem(mb, mat, 0.0, s * 0.0250, 0.3320, 0.0172, s)
        langet = [(-0.0300, 0.3640), (0.0300, 0.3640), (0.0300, 0.3820), (0.0135, 0.3880), (0.0, 0.4060),
                  (-0.0135, 0.3880), (-0.0300, 0.3820)]
        small = inset(langet, 0.0030)
        mb.loft([[(x, s * 0.0088, z) for x, z in langet], [(x, s * 0.0122, z) for x, z in langet],
                 [(x, s * 0.0143, z) for x, z in small]], mat["gold"], cap_start=False)
        mb.box((0.0, s * 0.0148, 0.3752), (0.0090, 0.0026, 0.0090), mat["glow"], 0.0,
               Matrix.Rotation(math.pi / 4, 3, "Y"))
    for m in (-1, 1):
        mb.box((m * 0.0730, 0.0, 0.3180), (0.0660, 0.0330, 0.0330), mat["dark"], 0.0060)
        mb.box((m * 0.1175, 0.0, 0.3300), (0.0360, 0.0370, 0.0340), mat["dark"], 0.0060)
        mb.box((m * 0.1520, 0.0, 0.3520), (0.0380, 0.0440, 0.0540), mat["dark"], 0.0075)
        mb.box((m * 0.1520, 0.0, 0.3835), (0.0430, 0.0500, 0.0130), mat["gold"], 0.0040)
        mb.box((m * 0.1520, 0.0, 0.3945), (0.0230, 0.0270, 0.0105), mat["gold"], 0.0040)
        mb.box((m * 0.1520, 0.0, 0.3215), (0.0300, 0.0360, 0.0090), mat["gold"], 0.0028)
        mb.box((m * 0.0720, 0.0, 0.2990), (0.0600, 0.0260, 0.0075), mat["gold"], 0.0022)
        mb.box((m * 0.1170, 0.0, 0.3105), (0.0300, 0.0290, 0.0075), mat["gold"], 0.0022)
        mb.box((m * 0.1060, 0.0, 0.3300), (0.0075, 0.0415, 0.0400), mat["gold"], 0.0024)
        mb.box((m * 0.0500, 0.0, 0.3180), (0.0090, 0.0390, 0.0390), mat["gold"], 0.0028)
        for s in (-1, 1):
            for x in (0.0655, 0.0870):
                mb.box((m * x, s * 0.0170, 0.3180), (0.0100, 0.0050, 0.0100), mat["gold"], 0.0028,
                       Matrix.Rotation(math.pi / 4, 3, "Y"))
            mb.box((m * 0.1520, s * 0.0224, 0.3520), (0.0165, 0.0030, 0.0165), mat["gold"], 0.0012,
                   Matrix.Rotation(math.pi / 4, 3, "Y"))
            mb.box((m * 0.1520, s * 0.0242, 0.3520), (0.0085, 0.0024, 0.0085), mat["glow"], 0.0,
                   Matrix.Rotation(math.pi / 4, 3, "Y"))


def grip(mb, mat):
    z0, z1 = 0.0740, 0.2920
    sides = 28

    def oval(rx, ry, z):
        pts = []
        for k in range(sides):
            a = 2 * math.pi * k / sides
            c, s = math.cos(a), math.sin(a)
            pts.append((math.copysign(abs(c) ** 0.75, c) * rx, math.copysign(abs(s) ** 0.75, s) * ry, z))
        return pts

    swell = [(z0, 0.0158), (0.120, 0.0170), (0.180, 0.0176), (0.240, 0.0168), (z1, 0.0156)]
    mb.loft([oval(r, r * 0.84, z) for z, r in swell], mat["leather_dark"], smooth=True)

    def radius_at(z):
        for (a, ra), (b, rb) in zip(swell, swell[1:]):
            if a <= z <= b:
                return ra + (rb - ra) * (z - a) / (b - a)
        return swell[0][1] if z < swell[0][0] else swell[-1][1]

    lo, hi, pitch, width, steps = 0.0860, 0.2735, 0.0440, 0.0152, 32
    for turn, lift, phase in ((1.0, 0.0017, 0.0), (-1.0, 0.0030, math.pi)):
        count = int(math.ceil((hi - lo + width) / pitch * steps)) + 1
        rows = []
        for i in range(count):
            mid = lo - width / 2 + i * pitch / steps
            a = turn * 2 * math.pi * (mid - lo) / pitch + phase
            c, s = math.cos(a), math.sin(a)
            profile = ((-width / 2, -0.0004), (-width / 2 + 0.0022, lift), (0.0, lift + 0.0004),
                       (width / 2 - 0.0022, lift), (width / 2, -0.0004))
            row = []
            for dz, dr in profile:
                z = min(max(mid + dz, lo), hi)
                r = radius_at(z) + dr
                row.append(mb.vert((math.copysign(abs(c) ** 0.75, c) * r,
                                    math.copysign(abs(s) ** 0.75, s) * r * 0.86, z)))
            rows.append(row)
        for a, b in zip(rows, rows[1:]):
            for k in range(len(a) - 1):
                ids = [a[k], a[k + 1], b[k + 1], b[k]]
                if (mb.verts[ids[0]] - mb.verts[ids[1]]).length < 1e-6 and (
                        mb.verts[ids[2]] - mb.verts[ids[3]]).length < 1e-6:
                    continue                                 # a band that has run into a ferrule
                c = mb.centre_of(ids)
                mb.face(ids, mat["leather"], (c.x, c.y, 0.0), smooth=True)
    for z, tall, r in ((0.0805, 0.0170, 0.0222), (0.1765, 0.0120, 0.0228), (0.2862, 0.0270, 0.0234)):
        half = tall / 2
        mb.loft([octagon(r * 0.88, r * 0.78, z - half), octagon(r, r * 0.89, z - half + 0.0030),
                 octagon(r, r * 0.89, z + half - 0.0030), octagon(r * 0.88, r * 0.78, z + half)], mat["gold"])
        mb.loft([octagon(r * 1.05, r * 0.945, z - 0.0014), octagon(r * 1.05, r * 0.945, z + 0.0014)], mat["dark"],
                cap_start=True, cap_end=True)


def pommel(mb, mat):
    mb.loft([octagon(0.0125, 0.0110, 0.0), octagon(0.0230, 0.0200, 0.0090), octagon(0.0230, 0.0200, 0.0135)],
            mat["gold"])
    mb.loft([octagon(0.0270, 0.0215, 0.0125), octagon(0.0345, 0.0275, 0.0215), octagon(0.0345, 0.0275, 0.0500),
             octagon(0.0270, 0.0215, 0.0590)], mat["dark"])
    for z in (0.0215, 0.0500):
        mb.loft([octagon(0.0357, 0.0287, z - 0.0020), octagon(0.0370, 0.0298, z), octagon(0.0357, 0.0287, z + 0.0020)],
                mat["gold"])
    mb.loft([octagon(0.0225, 0.0190, 0.0575), octagon(0.0245, 0.0208, 0.0630), octagon(0.0195, 0.0170, 0.0740)],
            mat["gold"])
    for s in (-1, 1):
        gem(mb, mat, 0.0, s * 0.0262, 0.0358, 0.0095, s)
        mb.box((s * 0.0348, 0.0, 0.0358), (0.0034, 0.0130, 0.0130), mat["gold"], 0.0012,
               Matrix.Rotation(math.pi / 4, 3, "X"))


def build():
    """Make the sword object in the current scene and return it."""
    materials = sword_materials()
    order = ("steel", "edge", "channel", "dark", "gold", "leather", "leather_dark", "glow", "gem")
    mat = {key: i for i, key in enumerate(order)}
    mb = MeshBuilder()
    pommel(mb, mat)
    grip(mb, mat)
    guard(mb, mat)
    blade(mb, mat)
    ob = mb.object(NAME, [materials[f"hero_sword_{key}"] for key in order])
    ob["bfs_prop"] = NAME
    ob["bfs_grip"] = [float(v) for v in GRIP]
    ob["bfs_hold_dir"] = [float(v) for v in HOLD_DIR]
    ob["bfs_hold_off"] = 0.0
    ob["bfs_tip"] = [0.0, 0.0, float(TIP_Z)]
    ob["bfs_blade_base"] = [0.0, 0.0, float(BLADE_BASE_Z)]
    ob["bfs_licence"] = "self-made, procedural"
    return ob


# ------------------------------------------------------------------------------------------------------- pictures

VIEWS = {  # name: (target, direction from target to camera, distance, lens, roll of the sword in the picture)
    "full": ((0.0, 0.0, 0.55), (0.28, -1.0, 0.10), 1.90, 62, 74.0),
    "full-back": ((0.0, 0.0, 0.55), (-0.55, 0.85, 0.15), 1.90, 62, -74.0),
    "guard": ((0.02, 0.0, 0.355), (0.40, -1.0, 0.18), 0.78, 85, 24.0),
    "blade": ((0.0, 0.0, 0.76), (-0.50, -1.0, 0.05), 0.82, 85, 62.0),
    "grip": ((0.0, 0.0, 0.15), (0.30, -1.0, 0.12), 0.62, 85, 66.0),
    "edge": ((0.0, 0.0, 0.90), (1.0, -0.55, 0.25), 0.70, 85, 38.0),
}


def look_at(cam, target, roll=0.0):
    quat = (Vector(target) - cam.location).to_track_quat("-Z", "Y")
    cam.rotation_euler = (quat.to_matrix() @ Matrix.Rotation(math.radians(roll), 3, "Z")).to_euler()


def render_views(ob, folder, views, engine, samples):
    """Studio pictures of the sword. Adds cameras and lights to the open scene; never call before saving."""
    scene = bpy.context.scene
    info = setup_render(scene, engine, samples, (960, 540), 0.0)
    world = bpy.data.worlds.new("sword_check_world")
    world.use_nodes = True
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    coords = nt.nodes.new("ShaderNodeTexCoord")                    # a soft studio sky, so the metal has something to show
    split = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    remap = nt.nodes.new("ShaderNodeMapRange")
    remap.inputs["From Min"].default_value, remap.inputs["From Max"].default_value = -1.0, 1.0
    stops = ((0.30, (0.012, 0.012, 0.016)), (0.50, (0.030, 0.036, 0.052)), (0.62, (0.16, 0.20, 0.28)),
             (0.75, (0.035, 0.045, 0.07)), (0.95, (0.30, 0.34, 0.42)))
    elements = ramp.color_ramp.elements
    while len(elements) < len(stops):
        elements.new(0.5)
    for el, (pos, colour) in zip(elements, stops):
        el.position, el.color = pos, (*colour, 1.0)
    nt.links.new(coords.outputs["Generated"], split.inputs[0])
    nt.links.new(split.outputs["Z"], remap.inputs["Value"])
    nt.links.new(remap.outputs["Result"], ramp.inputs[0])
    nt.links.new(ramp.outputs["Color"], bg.inputs["Color"])
    scene.world = world

    def area(name, at, power, size, colour):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.size, light.color = power, size, colour
        lo = bpy.data.objects.new(name, light)
        lo.location = at
        scene.collection.objects.link(lo)
        look_at(lo, (0.0, 0.0, 0.55))

    area("key", (1.1, -1.2, 1.5), 22.0, 0.5, (1.0, 0.92, 0.82))
    area("fill", (-1.5, -0.8, 0.4), 7.0, 1.2, (0.55, 0.70, 1.0))
    area("rim", (-0.7, 0.9, 1.3), 24.0, 0.25, (0.35, 0.70, 1.0))
    area("warm", (1.2, 0.7, -0.1), 12.0, 0.35, (1.0, 0.55, 0.25))
    area("strip", (-0.15, -1.3, 1.35), 10.0, 0.9, (0.9, 0.95, 1.0))
    cam = bpy.data.objects.new("sword_check_cam", bpy.data.cameras.new("sword_check_cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    times = {}
    for name in views:
        target, direction, distance, lens, roll = VIEWS[name]
        cam.data.lens = lens
        cam.data.clip_start = 0.02
        cam.location = Vector(target) + Vector(direction).normalized() * distance
        look_at(cam, target, roll)
        scene.render.filepath = str(picture_path(folder, name))
        start = time.time()
        bpy.ops.render.render(write_still=True)
        times[name] = round(time.time() - start, 2)
    info["seconds"] = times
    return info


def facts(ob):
    xs = [v.co for v in ob.data.vertices]
    low = [round(min(v[i] for v in xs), 4) for i in range(3)]
    high = [round(max(v[i] for v in xs), 4) for i in range(3)]
    return {"object": ob.name, "triangles": triangle_count([ob]), "min": low, "max": high,
            "length_m": round(high[2] - low[2], 4), "materials": [m.name for m in ob.data.materials],
            "properties": {k: (list(ob[k]) if hasattr(ob[k], "__len__") and not isinstance(ob[k], str) else ob[k])
                           for k in ob.keys() if k.startswith("bfs_")}}


def main():
    opts = parse_args({"out": None, "blend": None, "render": None, "views": ",".join(VIEWS), "engine": "cycles",
                       "samples": "64", "report": None})
    if opts["out"]:
        saveguard.check_write_path(opts["out"])
        if Path(opts["out"]).suffix.lower() != ".blend":
            raise SystemExit("--out must be a .blend")
    if opts["report"]:
        saveguard.check_write_path(opts["report"])
    views = [v for v in opts["views"].split(",") if v]
    unknown = [v for v in views if v not in VIEWS]
    if unknown or opts["engine"] not in ("cycles", "eevee"):
        raise SystemExit(f"--views from {', '.join(VIEWS)}; --engine cycles or eevee")
    started = time.time()
    if opts["blend"]:
        bpy.ops.wm.open_mainfile(filepath=str(Path(opts["blend"]).resolve()))
        ob = bpy.data.objects[NAME]
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        ob = build()
    report = {"schema": "bfs.hd-sword.v1", **facts(ob), "build_seconds": round(time.time() - started, 2)}
    if opts["out"]:
        report["saved"] = str(saveguard.safe_save_as(opts["out"]))
    if opts["render"]:
        report["render"] = render_views(ob, opts["render"], views, opts["engine"], int(opts["samples"]))
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_HD_SWORD_OK", json.dumps(report))


if __name__ == "__main__":
    main()
