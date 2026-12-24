"""Draw a take's effects into the open scene (used by take_build.py). The shapes come from bfs\\take_fx.py.

Every effect object is named BFS_vfx_*, so framing and checks can leave it out. Lightning is a white-hot core inside a
thin see-through blue shell, with a real light that follows it.
"""

import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from bfs import take, take_fx

import add_vfx


def glow_material(name, colour, strength, see_through=0.0):
    """Self-lit, and `see_through` of it transparent (a soft shell around a bright core)."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs["Color"].default_value = (*colour, 1.0)
    emit.inputs["Strength"].default_value = strength
    if see_through <= 0.0:
        links.new(emit.outputs[0], out.inputs["Surface"])
        return mat
    clear = nodes.new("ShaderNodeBsdfTransparent")
    mix = nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 1.0 - see_through
    links.new(clear.outputs[0], mix.inputs[1])
    links.new(emit.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], out.inputs["Surface"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    return mat


def solid_material(name, colour, roughness=0.9, alpha=1.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (*colour, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Alpha"].default_value = alpha
    return mat


def soft_material(name, colour, alpha):
    """A puff: opaque in the middle, nothing at the edge, broken up by noise."""
    mat = solid_material(name, colour, 1.0)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    bsdf = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    coords = nodes.new("ShaderNodeTexCoord")
    far = nodes.new("ShaderNodeVectorMath")
    far.operation = "LENGTH"
    links.new(coords.outputs["Object"], far.inputs[0])
    edge = nodes.new("ShaderNodeMapRange")
    edge.inputs["From Min"].default_value, edge.inputs["From Max"].default_value = 0.2, 1.0
    edge.inputs["To Min"].default_value, edge.inputs["To Max"].default_value = alpha, 0.0
    links.new(far.outputs["Value"], edge.inputs["Value"])
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.4
    links.new(coords.outputs["Object"], noise.inputs["Vector"])
    times = nodes.new("ShaderNodeMath")
    times.operation = "MULTIPLY"
    links.new(edge.outputs["Result"], times.inputs[0])
    links.new(noise.outputs["Fac"], times.inputs[1])
    links.new(times.outputs[0], bsdf.inputs["Alpha"])
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    return mat


def mesh_object(name, verts, faces, mat):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.materials.append(mat)
    return add_vfx.link(bpy.data.objects.new(name, mesh))


def bolt_pair(name, strands, mats, frame, total, shell=3.6):
    """The core and the shell of one frame's lightning, shown on that frame only."""
    core, haze = mats
    for part, (mat, scale) in enumerate(((core, 0.5), (haze, shell * 0.5))):
        ob = add_vfx.curve_object(f"{name}_{frame}_{part}", [(p, t * scale) for p, t in strands], mat)
        add_vfx.visible_only(ob, [frame], total)
        if part == 1:
            ob.visible_shadow = False


def middle(strands):
    points = [Vector(p) for s, _ in strands for p in s[::4]]
    return sum(points, Vector()) / max(1, len(points))


def keyed_light(name, colour, energy, places, total, size=0.3):
    light = bpy.data.lights.new(name, "POINT")
    light.color = colour
    light.shadow_soft_size = size
    ob = add_vfx.link(bpy.data.objects.new(name, light))
    for f in range(1, total + 1):
        light.energy = energy.get(f, 0.0)
        light.keyframe_insert("energy", frame=f)
        if f in places:
            ob.location = places[f]
            ob.keyframe_insert("location", frame=f)
    return ob


def particle_meshes(name, tracks, verts, faces, mat, total, spin=False, facing=None):
    for i, track in enumerate(tracks):
        ob = mesh_object(f"{name}_{i}", verts, faces, mat)
        for f, entry in track.items():
            if f > total:
                continue
            if spin:
                pos, turn, size = entry
                if facing:
                    toward = Vector(facing[f - 1]["pos"]) - Vector(pos)
                    ob.rotation_euler = toward.to_track_quat("Z", "Y").to_euler()
                else:
                    ob.rotation_euler = turn
                ob.keyframe_insert("rotation_euler", frame=f)
            else:
                pos, size = entry
            ob.location = pos
            ob.scale = (size, size, size)
            ob.keyframe_insert("location", frame=f)
            ob.keyframe_insert("scale", frame=f)
        add_vfx.visible_only(ob, [f for f in track if f <= total], total)


OCTA = ([(1, 0, 0), (0, 1, 0), (-1, 0, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)],
        [(0, 1, 4), (1, 2, 4), (2, 3, 4), (3, 0, 4), (1, 0, 5), (2, 1, 5), (3, 2, 5), (0, 3, 5)])
CUBE = ([(x, y, z) for x in (-0.5, 0.5) for y in (-0.5, 0.5) for z in (-0.5, 0.5)],
        [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
DISC = ([(math.cos(a), math.sin(a), 0.0) for a in (i * math.pi / 8 for i in range(16))], [tuple(range(16))])


def draw(effects, scene_data) -> dict:
    """scene_data: total, fps, camera (path), sword_states, sword, empties, face (points per frame)."""
    total, fps = scene_data["total"], scene_data["fps"]
    cam, states, sword = scene_data["camera"], scene_data["sword_states"], scene_data["sword"]
    face, empties = scene_data["face"], scene_data["empties"]
    where = lambda spec, f: take.anchor(spec, f, states, sword, empties)
    stats = {"dropped_for_face": 0, "effects": []}
    for n, effect in enumerate(take_fx.check(effects)):
        kind, colour = effect["kind"], tuple(effect["colour"])
        span = take_fx.frames(effect, fps, total)
        if not len(span):
            continue
        name = f"BFS_vfx_{kind}_{n}"
        if kind in ("strike", "crawl", "burst"):
            core = glow_material(f"{name}_core", tuple(effect.get("core_colour", (0.55, 0.78, 1.0))),
                                 effect.get("core", 13.0))
            shell = glow_material(f"{name}_shell", colour, effect.get("shell", 5.0), see_through=0.74)
            energy, places = {}, {}
            for f in span:
                view, head = cam[f - 1], face[f - 1]
                k = take_fx.share(effect, f, fps)
                if kind == "strike":
                    thick = effect.get("thick", 0.012) * take_fx.envelope(k)
                    strands, dropped = take_fx.strike(dict(effect, thick=max(thick, 0.001)), f, where(effect["from"], f),
                                                      where(effect["to"], f), view, head)
                elif kind == "crawl":
                    strands, dropped = take_fx.crawl(effect, f, states[f - 1], sword, view, head)
                else:
                    strands, dropped = take_fx.burst(effect, f, where(effect["at"], span.start), fps, view, head)
                stats["dropped_for_face"] += dropped
                if not strands:
                    continue
                bolt_pair(name, strands, (core, shell), f, total)
                flicker = 0.45 + ((f * 7919 + n) % 11) / 11.0
                energy[f] = effect.get("light", 140.0) * flicker * take_fx.envelope(k)
                places[f] = middle(strands)
            keyed_light(f"{name}_light", colour, energy, places, total)
        elif kind == "cracks":
            mat = glow_material(f"{name}_glow", colour, 7.0)
            ob = add_vfx.curve_object(f"{name}_lines", take_fx.cracks(effect, where(effect["at"], span.start)), mat)
            add_vfx.visible_only(ob, list(span), total)
            socket = next(x for x in mat.node_tree.nodes if x.type == "EMISSION").inputs["Strength"]
            for f in span:
                k = take_fx.share(effect, f, fps)
                socket.default_value = 8.0 * (1.0 - k) ** 1.7 + 0.05
                socket.keyframe_insert("default_value", frame=f)
                ob.data.bevel_depth = max(0.0, min(1.0, (1.0 - k) / 0.55))    # thin away instead of lingering
                ob.data.keyframe_insert("bevel_depth", frame=f)
        elif kind == "ring":
            mat = glow_material(f"{name}_glow", colour, 4.0, see_through=0.7)
            bm = bmesh.new()
            steps, width = 72, 0.018
            for radius in (1.0 - width, 1.0 + width):
                for i in range(steps):
                    a = 2 * math.pi * i / steps
                    bm.verts.new((radius * math.cos(a), radius * math.sin(a), 0.0))
            bm.verts.ensure_lookup_table()
            for i in range(steps):
                j = (i + 1) % steps
                bm.faces.new((bm.verts[i], bm.verts[j], bm.verts[steps + j], bm.verts[steps + i]))
            mesh = bpy.data.meshes.new(f"{name}_mesh")
            bm.to_mesh(mesh)
            bm.free()
            mesh.materials.append(mat)
            ob = add_vfx.link(bpy.data.objects.new(name, mesh))
            origin = where(effect["at"], span.start)
            ob.location = (origin[0], origin[1], 0.04)
            socket = next(x for x in mat.node_tree.nodes if x.type == "EMISSION").inputs["Strength"]
            for f in span:
                radius, strength = take_fx.ring(effect, f, fps)
                ob.scale = (radius, radius, 1.0)
                ob.keyframe_insert("scale", frame=f)
                socket.default_value = 5.0 * strength
                socket.keyframe_insert("default_value", frame=f)
            add_vfx.visible_only(ob, list(span), total)
        elif kind == "flash":
            at = where(effect["at"], span.start)
            keyed_light(f"{name}_light", colour, {f: take_fx.flash_power(effect, f, fps) for f in span},
                        {span.start: at}, total, size=0.5)
        elif kind in take_fx.WET:
            import liquid_mesh
            liquid_mesh.animate(name, effect, list(where(effect["at"], span.start)), span, fps, total, add_vfx.visible_only,
                                lambda f: take_fx.share(effect, f, fps))
        elif kind == "sparks":
            origin = where(effect["at"], span.start)
            item = {"kind": "sparks", "from_s": effect["from_s"], "for_s": effect["for_s"], "seed": effect["seed"],
                    "count": effect.get("count", 120), "speed": effect.get("speed", 4.0)}
            mat = glow_material(f"{name}_glow", colour, 30.0)
            for i, track in enumerate(take_fx.vfx.particles(item, tuple(origin), fps)):
                long, thin = 0.06, 0.0028
                verts = [(x * thin, y * thin, z * long * 0.5) for x, y, z in OCTA[0]]
                ob = mesh_object(f"{name}_{i}", verts, OCTA[1], mat)
                ob.rotation_mode = "QUATERNION"
                for f, (pos, direction, size) in track.items():
                    if f > total:
                        continue
                    ob.location, ob.scale = pos, (size, size, size)
                    ob.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(Vector(direction))
                    for path in ("location", "rotation_quaternion", "scale"):
                        ob.keyframe_insert(path, frame=f)
                add_vfx.visible_only(ob, [f for f in track if f <= total], total)
            energy = {f: 90.0 * (1.0 - take_fx.share(effect, f, fps)) for f in span}
            keyed_light(f"{name}_light", colour, energy, {span.start: origin}, total)
        elif kind == "debris":
            mat = solid_material(f"{name}_stone", colour, 0.92)
            tracks = take_fx.thrown(effect, where(effect["at"], span.start), fps, total)
            particle_meshes(name, tracks, CUBE[0], CUBE[1], mat, total, spin=True)
        elif kind == "dust":
            mat = soft_material(f"{name}_puff", colour, effect.get("alpha", 0.34))
            tracks = take_fx.thrown(effect, where(effect["at"], span.start), fps, total)
            particle_meshes(name, tracks, DISC[0], DISC[1], mat, total, spin=True, facing=cam)
        else:                                                                       # embers
            mat = glow_material(f"{name}_glow", colour, 18.0)
            tracks = take_fx.embers(effect, where(effect["at"], span.start), fps, total)
            particle_meshes(name, tracks, OCTA[0], OCTA[1], mat, total)
        stats["effects"].append({"kind": kind, "frames": [span.start, span.stop - 1]})
    return stats
