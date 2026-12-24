"""Liquid shapes in Blender (shapes from bfs\\liquid.py).

In a set-builder script (headless):
    import liquid_mesh
    liquid_mesh.splat("SET_splat1", at, normal, radius, "blood", seed=3)
    liquid_mesh.pool("SET_pool1", at, radius, "water", seed=5)
    liquid_mesh.frozen("SET_splash1", origin, direction, "blood", at_s=0.12, floor=0.0, seed=7)
take_effects.py uses splash_objects, splat and pool for a take's vfx. As a script: a test picture of one liquid.
"""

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

from bfs import liquid  # noqa: E402


def material(kind):
    name = f"LIQ_{kind}"
    found = bpy.data.materials.get(name)
    if found:
        return found
    spec = liquid.liquid(kind)
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (*spec["colour"], 1.0)
    shader.inputs["Roughness"].default_value = spec["rough"]
    shader.inputs["Coat Weight"].default_value = 0.6
    shader.inputs["Coat Roughness"].default_value = 0.03
    if spec["clear"] > 0:
        shader.inputs["Transmission Weight"].default_value = spec["clear"]
        shader.inputs["IOR"].default_value = 1.33
    shader.inputs["Metallic"].default_value = spec.get("metal", 0.0)
    shader.inputs["Emission Color"].default_value = (*spec["colour"], 1.0)
    shader.inputs["Emission Strength"].default_value = spec.get("glow", 0.06)   # keeps its colour readable in a dark shot
    return mat


def link(name, mesh):
    ob = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def drop_mesh(kind):
    name = f"LIQ_drop_{kind}"
    found = bpy.data.meshes.get(name)
    if found:
        return found
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=2, radius=1.0)
    for v in bm.verts:                       # a teardrop along +Z: round at the head, drawn out behind
        if v.co.z < 0:
            v.co.x *= 1.0 + v.co.z * 0.45
            v.co.y *= 1.0 + v.co.z * 0.45
            v.co.z *= 1.5
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = True
    mesh.materials.append(material(kind))
    return mesh


def plate(name, rings, thick, kind):
    """A thick, soft-edged mark from one or more outlines [(x, y), ...] lying in the XY plane."""
    bm = bmesh.new()
    for ring in rings:
        base = [bm.verts.new((x, y, 0.0)) for x, y in ring]
        top = [bm.verts.new((x * 0.9, y * 0.9, thick)) for x, y in ring]
        n = len(ring)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((base[i], base[j], top[j], top[i]))
        bm.faces.new(top)
        bm.faces.new(list(reversed(base)))
    bm.normal_update()
    mesh = bpy.data.meshes.new(f"{name}_mesh")
    bm.to_mesh(mesh)
    bm.free()
    for poly in mesh.polygons:
        poly.use_smooth = abs(poly.normal.z) < 0.9      # the rim is round; the flat top stays flat (no dark smudges)
    mesh.materials.append(material(kind))
    return link(name, mesh)


def lay(ob, at, normal):
    n = Vector(normal).normalized()
    ob.location = Vector(at) + n * 0.002
    ob.rotation_euler = n.to_track_quat("Z", "Y").to_euler()


def splat(name, at, normal=(0.0, 0.0, 1.0), radius=0.12, kind="blood", seed=1):
    rings = [liquid.outline(seed, radius, 72, 0.3, 8)]
    for x, y, r in liquid.satellites(seed, radius):
        rings.append([(x + px, y + py) for px, py in liquid.outline(seed + int((x + y) * 997), r, 10, 0.18, 1)])
    ob = plate(name, rings, max(0.003, radius * 0.045), kind)
    lay(ob, at, normal)
    return ob


def pool(name, at, radius=0.5, kind="blood", seed=2):
    ob = plate(name, [liquid.outline(seed, radius, 64, 0.2, 0)], max(0.005, radius * 0.018), kind)
    lay(ob, at, (0.0, 0.0, 1.0))
    return ob


def place_drop(ob, entry):
    pos, aim, stretch, radius, flat = entry
    ob.location = pos
    ob.rotation_euler = Vector(aim).to_track_quat("Z", "Y").to_euler()
    ob.scale = (radius, radius, radius * 0.18) if flat else (radius / stretch ** 0.3, radius / stretch ** 0.3, radius * stretch)


def splash_objects(name, effect, origin, frames, fps, floor=0.0):
    """One object per drop with its flight: [(object, {frame: entry})]."""
    spec = liquid.liquid(effect.get("liquid", "blood"))
    made = []
    thrown = liquid.drops(effect.get("seed", 7), origin, effect.get("direction", (0.0, 0.0, 1.0)),
                          effect.get("speed", spec["speed"]), effect.get("spread", 40.0), int(effect.get("count", 70)),
                          effect.get("size", spec["size"]))
    mesh = drop_mesh(effect.get("liquid", "blood"))
    for i, drop in enumerate(thrown):
        ob = link(f"{name}_{i}", mesh)
        made.append((ob, liquid.flight(drop, list(frames), fps, floor, spec["drag"])))
    return made


def frozen(name, origin, direction=(0.0, 0.0, 1.0), kind="blood", at_s=0.12, floor=0.0, seed=7, count=70, speed=None,
           spread=40.0, size=None):
    """A splash standing still `at_s` seconds after it began, for a set."""
    effect = {"liquid": kind, "direction": direction, "seed": seed, "count": count, "spread": spread}
    if speed:
        effect["speed"] = speed
    if size:
        effect["size"] = size
    frames = range(1, max(2, int(round(at_s * 60)) + 1))
    out = []
    for ob, track in splash_objects(name, effect, origin, frames, 60, floor):
        if not track:
            bpy.data.objects.remove(ob)
            continue
        place_drop(ob, track[max(track)])
        out.append(ob)
    return out


def tube(name, points, thick, kind):
    """A round stream through `points`, a little uneven like moving liquid."""
    curve = bpy.data.curves.new(f"{name}_curve", "CURVE")
    curve.dimensions, curve.bevel_depth, curve.bevel_resolution, curve.use_fill_caps = "3D", thick, 4, True
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for i, p in enumerate(points):
        spline.points[i].co = (*p, 1.0)
        spline.points[i].radius = 1.0 + 0.14 * math.sin(i * 1.9)
    curve.materials.append(material(kind))
    ob = bpy.data.objects.new(name, curve)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def glass(name, at, radius, parts, wall=0.004):
    """A round glass standing at `at` with liquids in their real layers: returns the objects."""
    made = []
    bands = liquid.layered(parts, radius)
    for n, band in enumerate(bands):
        bm = bmesh.new()
        tall = band["to"] - band["from"]
        bmesh.ops.create_cone(bm, cap_ends=True, segments=64, radius1=radius, radius2=radius, depth=tall)
        mesh = bpy.data.meshes.new(f"{name}_layer{n}")
        bm.to_mesh(mesh)
        bm.free()
        mat = bpy.data.materials.new(f"LIQ_{name}_layer{n}")
        mat.use_nodes = True
        shader = next(x for x in mat.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = (*band["colour"], 1.0)
        shader.inputs["Roughness"].default_value = band["rough"]
        shader.inputs["Transmission Weight"].default_value = band["clear"] * 0.85
        shader.inputs["IOR"].default_value = 1.33
        shader.inputs["Metallic"].default_value = max(LIQ.get("metal", 0.0) for LIQ in
                                                      (liquid.LIQUIDS[x] for x in band["liquids"]))
        shader.inputs["Emission Color"].default_value = (*band["colour"], 1.0)
        shader.inputs["Emission Strength"].default_value = 0.08
        mesh.materials.append(mat)
        ob = link(f"{name}_layer{n}", mesh)
        ob.location = (at[0], at[1], at[2] + band["from"] + tall / 2)
        ob["bfs_liquid"] = ",".join(band["liquids"])
        made.append(ob)
    top = (bands[-1]["to"] if bands else 0.0) * 1.25 + 0.02
    bm = bmesh.new()
    ring = lambda r, z: [bm.verts.new((r * math.cos(2 * math.pi * i / 64), r * math.sin(2 * math.pi * i / 64), z))
                         for i in range(64)]
    loops = [ring(radius + wall, -wall), ring(radius + wall, top), ring(radius + wall * 0.25, top),
             ring(radius + wall * 0.25, -wall * 0.5)]
    for a, b in zip(loops, loops[1:]):
        for i in range(64):
            bm.faces.new((a[i], a[(i + 1) % 64], b[(i + 1) % 64], b[i]))
    bm.faces.new(list(reversed(loops[0])))
    bm.faces.new(loops[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    mesh = bpy.data.meshes.new(f"{name}_glass")
    bm.to_mesh(mesh)
    bm.free()
    mat = bpy.data.materials.new(f"{name}_glass")
    mat.use_nodes = True
    shader = next(x for x in mat.node_tree.nodes if x.type == "BSDF_PRINCIPLED")
    shader.inputs["Transmission Weight"].default_value = 1.0
    shader.inputs["Roughness"].default_value = 0.02
    shader.inputs["IOR"].default_value = 1.05
    mesh.materials.append(mat)
    ob = link(f"{name}_glass", mesh)
    ob.location = at
    ob["bfs_matter"] = "glass"
    made.append(ob)
    return made


def moving(objects_and_tracks, total, add_visible):
    """Keyframe drops along their tracks and show each only while it exists."""
    for ob, track in objects_and_tracks:
        for f, entry in track.items():
            if f > total:
                continue
            place_drop(ob, entry)
            for path in ("location", "rotation_euler", "scale"):
                ob.keyframe_insert(path, frame=f)
        add_visible(ob, [f for f in track if f <= total], total)


def animate(name, effect, origin, span, fps, total, add_visible, share):
    """One take effect of a wet kind, keyed over the film. `add_visible(object, frames, total)` hides it otherwise;
    `share(frame)` is 0 to 1 over the effect."""
    kind, wet = effect["kind"], effect.get("liquid", "blood")
    spec = liquid.liquid(wet)
    floor, seed = effect.get("floor", 0.0), effect["seed"]
    rest = range(span.start, total + 1)

    def drops_for(tracks, tag):
        mesh = drop_mesh(wet)
        return [(link(f"{name}_{tag}{i}", mesh), track) for i, track in enumerate(tracks) if track]

    def stays(ob, sizes):
        for f, size in sizes.items():
            ob.scale = (size, size, 1.0)
            ob.keyframe_insert("scale", frame=f)
        add_visible(ob, list(sizes), total)

    if kind == "splash":
        moving(splash_objects(name, effect, origin, list(span), fps, floor), total, add_visible)
    elif kind == "splat":
        ob = splat(name, origin, effect.get("normal", (0.0, 0.0, 1.0)), effect.get("radius", 0.12), wet, seed)
        grows = effect.get("grow", True)                 # false: a mark that was already there before the shot
        stays(ob, {f: min(1.0, 0.45 + 0.28 * (f - span.start)) if grows else 1.0 for f in rest})
    elif kind == "pool":
        ob = pool(name, origin, effect.get("radius", 0.5), wet, seed)
        stays(ob, {f: liquid.spread(share(f)) for f in rest})
    elif kind == "drip":
        moving(drops_for(liquid.drip(seed, origin, span, fps, effect.get("every", 0.35), effect.get("hang", 0.22),
                                     effect.get("size", spec["size"]), floor), "drip"), total, add_visible)
    elif kind == "rain":
        moving(drops_for(liquid.rain(seed, origin, effect.get("radius", 2.0), effect.get("height", 4.0), span, fps,
                                     effect.get("rate", 140), effect.get("size", 0.008), floor), "rain"), total, add_visible)
    elif kind == "trickle":
        path = liquid.trickle(seed, origin, effect.get("length", 0.6), effect.get("normal", (0.0, -1.0, 0.0)))
        thick, steps = effect.get("thick", 0.008), len(path) - 1
        for i in range(steps):
            born = span.start + int(i / steps * max(1, len(span) - 1))
            ob = tube(f"{name}_run{i}", path[i:i + 2], thick * (1.0 - 0.4 * i / steps), wet)
            add_visible(ob, list(range(born, total + 1)), total)
        head = {f: (path[min(steps, int(share(f) * steps))], (0.0, 0.0, -1.0), 1.4, thick * 1.7, False) for f in rest}
        moving(drops_for([head], "head"), total, add_visible)
    elif kind == "bend":
        speed, thick = effect.get("speed", 2.4), effect.get("thick", 0.03)
        path = liquid.through([list(origin), *effect["points"]])
        flight_s = liquid.path_length(path) / speed
        curve = tube(f"{name}_bend", path, thick, wet)
        data = curve.data
        for i, point in enumerate(data.splines[0].points):       # thinner toward the far end, with moving bulges
            k = i / max(1, len(path) - 1)
            point.radius = (1.0 - 0.45 * k) * (1.0 + 0.16 * math.sin(i * 0.9))
        arrive = max(1, int(round(flight_s * fps)))
        for f in range(span.start, min(total, span.stop + arrive) + 1):
            head = min(1.0, (f - span.start + 1) / arrive)
            tail = max(0.0, min(1.0, (f - (span.stop - 1)) / arrive))
            data.bevel_factor_start, data.bevel_factor_end = tail, max(tail, head)
            data.keyframe_insert("bevel_factor_start", frame=f)
            data.keyframe_insert("bevel_factor_end", frame=f)
        add_visible(curve, list(range(span.start, min(total, span.stop + arrive - 1) + 1)), total)
        for n, (i, point, way) in enumerate(liquid.flung(path, speed)[:5]):
            born = span.start + int(i / (len(path) - 1) * arrive)
            if born >= total:
                continue
            thrown = {"liquid": wet, "direction": way, "seed": seed + n, "count": 16, "spread": 22.0,
                      "speed": speed * 0.75, "size": spec["size"] * 0.5}
            moving(splash_objects(f"{name}_flung{n}", thrown, list(point),
                                  list(range(born, min(total, born + int(fps)) + 1)), fps, floor), total, add_visible)
    elif kind == "pour":
        speed = effect.get("speed", 1.6)
        aim = liquid.unit(effect.get("direction", (1.0, 0.0, 0.1)))
        path = liquid.arc(origin, [a * speed for a in aim], floor)
        landing = path[-1][1]
        flight_frames = max(1, int(round(path[-1][0] * fps)))
        pieces = max(1, min(16, len(path) // 3))
        edge = [int(round(i * (len(path) - 1) / pieces)) for i in range(pieces + 1)]
        for i in range(pieces):
            on = span.start + int(i / pieces * flight_frames)
            off = span.stop - 1 + int((i + 1) / pieces * flight_frames)       # the tail follows the front down
            part = [p for _, p in path[edge[i]:edge[i + 1] + 1]]
            if len(part) > 1 and on <= total:
                ob = tube(f"{name}_stream{i}", part, effect.get("thick", 0.018), wet)
                add_visible(ob, list(range(on, min(total, off) + 1)), total)
        hit = span.start + flight_frames
        for n, born in enumerate(range(hit, min(total, span.stop + flight_frames), 3)):
            thrown = {"liquid": wet, "direction": (0.0, 0.0, 1.0), "seed": seed + n, "count": 9, "spread": 65.0,
                      "speed": spec["speed"] * 0.35, "size": spec["size"] * 0.55}
            moving(splash_objects(f"{name}_hit{n}", thrown, [landing[0], landing[1], floor + 0.01],
                                  list(range(born, min(total, born + 14) + 1)), fps, floor), total, add_visible)
        if hit <= total:
            ob = pool(f"{name}_pool", (landing[0], landing[1], floor), effect.get("radius", 0.35), wet, seed)
            long = max(1, span.stop - hit)
            stays(ob, {f: liquid.spread((f - hit) / long) for f in range(hit, total + 1)})


def preview(kind, out):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    ground = bpy.data.materials.new("floor")
    ground.use_nodes = True
    shader = next(n for n in ground.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = (0.32, 0.34, 0.37, 1.0)
    shader.inputs["Roughness"].default_value = 0.55
    bpy.ops.mesh.primitive_plane_add(size=14)
    bpy.context.active_object.data.materials.append(ground)
    pool("pool", (-1.25, 0.15, 0.0), 0.45, kind)
    splat("splat", (0.05, -0.1, 0.0), (0.0, 0.0, 1.0), 0.2, kind, seed=11)
    frozen("splash", (1.15, 0.2, 0.55), (-0.2, -0.1, 0.8), kind, at_s=0.16, seed=4, count=110)
    for name, at, power in (("key", (-2.5, -3, 3.5), 260), ("rim", (2.5, 2, 2.5), 200)):
        data = bpy.data.lights.new(name, "AREA")
        data.energy, data.size = power, 1.5
        lamp = bpy.data.objects.new(name, data)
        scene.collection.objects.link(lamp)
        lamp.location = at
        lamp.rotation_euler = (-Vector(at)).to_track_quat("-Z", "Y").to_euler()
    cam_data = bpy.data.cameras.new("cam")
    cam_data.lens = 55
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    cam.location = (0.0, -4.0, 2.1)
    cam.rotation_euler = (Vector((0, 0, 0.25)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.08, 0.09, 0.11, 1.0)
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 64
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1600, 800
    out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:]
    opts = dict(zip((a.lstrip("-") for a in argv[0::2]), argv[1::2]))
    target = Path(opts["out"]).resolve()
    if (REPO / "renders").resolve() not in target.parents or target.exists():
        raise SystemExit("--out is a new picture under renders")
    preview(opts["liquid"], target)
    print("BFS_LIQUID_OK", target)
