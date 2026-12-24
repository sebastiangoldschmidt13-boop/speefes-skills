"""Bending and breaking on impact, keyed over time (physics from bfs\\impact.py and bfs\\bend.py).

    blender -b --python impact_mesh.py -- --blend <b> --object <name> --material steel --striker steel:1.5:14
        --frame 24 --at 0.5 --axis z --toward x --seconds 1.5 --floor 0 --out <new .blend>
The input is only read; the result is saved through bfs.saveguard. Before the hit the object is as it was; from the
hit it bends past, rings and settles (shape keys, one a frame), or breaks into capped pieces that fall to the floor.
"""

import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bend_mesh  # noqa: E402
import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector  # noqa: E402

from bfs import bend, impact, saveguard  # noqa: E402

AXES = {"x": 0, "y": 1, "z": 2}
SHARDS = {"shatters": 6, "splinters": 2, "tears": 2, "snaps": 2}
JAG = {"shatters": 0.05, "splinters": 0.07, "tears": 0.012, "snaps": 0.01}


def split(ob, point, normal, name):
    """Cut a mesh object in two at a plane; both halves closed. Returns the new object holding the far half."""
    far = ob.copy()
    far.data = ob.data.copy()
    far.name = name
    for coll in ob.users_collection:
        coll.objects.link(far)
    for part, outer, inner in ((ob, True, False), (far, False, True)):
        bm = bmesh.new()
        bm.from_mesh(part.data)
        got = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=point, plane_no=normal,
                                     clear_outer=outer, clear_inner=inner)
        edges = [e for e in got["geom_cut"] if isinstance(e, bmesh.types.BMEdge) and e.is_valid and e.is_boundary]
        if edges:
            bmesh.ops.holes_fill(bm, edges=edges, sides=0)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.to_mesh(part.data)
        bm.free()
    return far


def jagged(mesh, point, normal, size, rng):
    """Roughen the broken faces: points on the cut plane move a little along its normal."""
    moved = {}
    for v in mesh.vertices:
        if abs((v.co - point).dot(normal)) < 1e-5:
            key = tuple(round(c, 5) for c in v.co)
            if key not in moved:
                moved[key] = rng.uniform(-size, size)
            v.co += normal * moved[key]
    mesh.update()


def break_up(ob, along, at, kind, rng, name="piece"):
    """The object cut at share `at` of its length (axis `along`) into capped pieces: [the held part, loose pieces...]."""
    zs = [v.co[along] for v in ob.data.vertices]
    low, high = min(zs), max(zs)
    length = high - low
    mid = sum((v.co for v in ob.data.vertices), Vector()) / len(ob.data.vertices)
    cuts = [at]
    count = SHARDS[kind]
    if count > 2:
        spread = min(0.16, (1 - at) * 0.7, at * 0.7)
        cuts = sorted(at + spread * (i / (count - 2) - 0.5) * 2 * rng.uniform(0.8, 1.0) for i in range(count - 1))
    pieces, rest = [], ob
    for n, share in enumerate(cuts):
        point = mid.copy()
        point[along] = low + share * length
        normal = Vector((0.0, 0.0, 0.0))
        normal[along] = 1.0
        side = (along + 1) % 3
        normal[side] = rng.uniform(-0.55, 0.55) if kind != "tears" else rng.uniform(-0.2, 0.2)
        normal[(along + 2) % 3] = rng.uniform(-0.35, 0.35)
        normal.normalize()
        far = split(rest, point, normal, f"{ob.name}_{name}{n + 1}")
        jagged(rest.data, point, normal, JAG[kind] * length * 0.2, random.Random(n))
        jagged(far.data, point, normal, JAG[kind] * length * 0.2, random.Random(n))
        pieces.append(rest)
        rest = far
    pieces.append(rest)
    return [p for p in pieces if len(p.data.vertices) >= 4]


def centre_origin(ob):
    """Move an object's origin to its middle, so it spins about itself."""
    bpy.context.view_layer.update()
    mid = sum((v.co for v in ob.data.vertices), Vector()) / len(ob.data.vertices)
    ob.data.transform(Matrix.Translation(-mid))
    ob.matrix_world = ob.matrix_world @ Matrix.Translation(mid)


def fall(ob, velocity, spin, start, frames, fps, floor, bounce):
    """Keyframes of a loose piece: thrown, spinning, bouncing a little and coming to rest on the floor."""
    ob.rotation_mode = "XYZ"
    pos = ob.matrix_world.translation.copy()
    angle = Vector(ob.rotation_euler)
    local = [v.co.copy() for v in ob.data.vertices]
    vel, turn = Vector(velocity), Vector(spin)
    scale = ob.scale.copy()
    dt = 1.0 / fps
    resting = False
    for f in range(start, frames + 1):
        ob.location, ob.rotation_euler = pos, angle
        ob.keyframe_insert("location", frame=f)
        ob.keyframe_insert("rotation_euler", frame=f)
        if resting:
            continue
        vel.z -= 9.81 * dt
        pos = pos + vel * dt
        angle = angle + turn * dt
        rot = ob.rotation_euler.to_matrix()
        lowest = pos.z + min((rot @ Vector((c.x * scale.x, c.y * scale.y, c.z * scale.z))).z for c in local)
        if lowest < floor:
            pos.z += floor - lowest
            if abs(vel.z) < 0.35:
                vel, turn, resting = Vector((0, 0, 0)), Vector((0, 0, 0)), True
            else:
                vel.z = -vel.z * bounce
                vel.x *= 0.6
                vel.y *= 0.6
                turn *= 0.45


def show(ob, first, last, frames):
    for f in sorted({1, max(1, first - 1), first, last, min(frames, last + 1)}):
        on = first <= f <= last
        ob.hide_render = ob.hide_viewport = not on
        ob.keyframe_insert("hide_render", frame=f)
        ob.keyframe_insert("hide_viewport", frame=f)


def main():
    argv = sys.argv[sys.argv.index("--") + 1:]
    opts = dict(zip((a.lstrip("-") for a in argv[0::2]), argv[1::2]))
    bpy.ops.wm.open_mainfile(filepath=opts["blend"])
    scene = bpy.context.scene
    ob = bpy.data.objects.get(opts["object"])
    if ob is None or ob.type != "MESH":
        raise SystemExit(f"no mesh object {opts['object']}")
    name, mass, speed = impact.thing(opts["striker"])
    material = opts["material"]
    along, aside = AXES[opts["axis"]], AXES[opts["toward"]]
    hit_frame, at = int(opts["frame"]), float(opts["at"])
    fps = scene.render.fps / scene.render.fps_base
    frames = max(scene.frame_end, hit_frame + int(float(opts["seconds"]) * fps))
    scene.frame_end = frames
    ob.data = ob.data.copy()
    bpy.context.view_layer.update()
    if ob.parent:                                    # its pieces move in the world
        world = ob.matrix_world.copy()
        ob.parent = None
        ob.matrix_world = world
        bpy.context.view_layer.update()
    size = [ob.dimensions[i] for i in range(3)]
    length, thick = size[along], size[aside]
    width = size[3 - along - aside]
    hit = impact.strike(name, mass, speed, material, length, width, thick)
    rng = random.Random(7)
    report = {"result": hit["result"], "pushed_deg": hit["pushed_deg"], "kept_deg": hit["kept_deg"],
              "energy_j": hit["energy_lost"], "frame": hit_frame}
    if hit["result"] in ("shatters", "splinters", "tears"):
        broken = ob.copy()
        broken.data = ob.data.copy()
        broken.name = f"{ob.name}_broken"
        for coll in ob.users_collection:
            coll.objects.link(broken)
        pieces = break_up(broken, along, at, hit["result"], rng)
        show(ob, 1, hit_frame - 1, frames)
        push = min(1.8, hit["impulse"] / max(0.5, hit["target_mass"]) * 0.1)      # shards drift, not rockets
        floor = float(opts["floor"])
        for n, piece in enumerate(pieces):
            if n == 0:                                   # the part still held where it was
                show(piece, hit_frame, frames, frames)
                continue
            centre_origin(piece)
            way = Vector((0.0, 0.0, 0.0))
            way[aside] = push * rng.uniform(0.5, 1.0)
            way += Vector((rng.uniform(-0.5, 0.5), rng.uniform(-0.5, 0.5), rng.uniform(0.2, 1.4)))
            spin = (rng.uniform(-5, 5), rng.uniform(-5, 5), rng.uniform(-3, 3))
            show(piece, hit_frame, frames, frames)
            fall(piece, way, spin, hit_frame, frames, fps, floor, impact.matter.value(material, "bounce", "solids") * 0.5)
        report["pieces"] = len(pieces)
    else:
        low = min(v.co[along] for v in ob.data.vertices)
        long = max(v.co[along] for v in ob.data.vertices) - low           # in the mesh's own units
        bend_mesh.fine(ob.data, long / 48)
        rest = [v.co.copy() for v in ob.data.vertices]
        mid_aside = sum(c[aside] for c in rest) / len(rest)
        ob.shape_key_add(name="Basis", from_mix=False)
        spec = bend.material(material)
        for f in range(hit_frame + 1, frames + 1):
            t = (f - hit_frame) / fps
            ringing = (hit["pushed_deg"] - hit["kept_deg"]) * math.exp(-spec["damping"] * t)                 * math.cos(2 * math.pi * spec["ring"] * t)
            angle = hit["kept_deg"] + ringing
            key = ob.shape_key_add(name=f"hit_{f}", from_mix=False)
            for i, co in enumerate(rest):
                a, b = bend.bend_point(co[along] - low, co[aside] - mid_aside, long, at, angle, spec["zone"])
                moved = co.copy()
                moved[along], moved[aside] = low + a, mid_aside + b
                key.data[i].co = moved
            for g, value in ((f - 1, 0.0), (f, 1.0), (f + 1, 1.0 if f == frames else 0.0)):
                if hit_frame <= g <= frames:
                    key.value = value
                    key.keyframe_insert("value", frame=g)
        report["frames"] = frames - hit_frame
    ob["bfs_bent"] = json.dumps({"material": material, "result": hit["result"], "kept": hit["kept_deg"]})
    ob["bfs_matter"] = material
    saveguard.safe_save_as(opts["out"])
    print("BFS_IMPACT_OK", json.dumps(report))


if __name__ == "__main__":
    main()
