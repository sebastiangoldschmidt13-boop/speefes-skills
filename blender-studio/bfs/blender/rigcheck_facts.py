"""Read the facts a rig check needs from a .blend, headless. Judging is done in Python by bfs.rigcheck.

blender -b --factory-startup <file.blend> --python rigcheck_facts.py -- --out <facts.json>

Read only: the file is opened by Blender's command line and never saved. The armature is put in REST
pose (a data flag on the in-memory copy) so the feet are measured in the rest pose, not in a saved walk.
"""

import json
import sys

import bpy


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    if len(argv) != 2 or argv[0] != "--out":
        raise SystemExit("usage: -- --out <facts.json>")
    return argv[1]


def r(x, n=5):
    return round(float(x), n) + 0.0     # + 0.0 turns -0.0 into 0.0


def vec(v):
    return [r(v[0]), r(v[1]), r(v[2])]


def constraint_facts(pbone):
    out = []
    for c in pbone.constraints:
        item = {"type": c.type, "name": c.name, "enabled": not c.mute}
        if c.type == "LIMIT_ROTATION":
            item.update({
                "use_limit_x": c.use_limit_x, "use_limit_y": c.use_limit_y, "use_limit_z": c.use_limit_z,
                "min_x": r(c.min_x), "max_x": r(c.max_x), "min_y": r(c.min_y), "max_y": r(c.max_y),
                "min_z": r(c.min_z), "max_z": r(c.max_z),
            })
        out.append(item)
    return out


def main():
    out_path = parse_args()
    facts = {"schema": "bfs.rigcheck-facts.v1", "blender": bpy.app.version_string,
             "file": bpy.data.filepath, "unit_scale": r(bpy.context.scene.unit_settings.scale_length),
             "armatures": [], "meshes": []}

    armature_objs = [o for o in bpy.data.objects if o.type == "ARMATURE"]
    facts["armature_object_count"] = len(armature_objs)
    facts["armature_data_count"] = len(bpy.data.armatures)

    for arm in armature_objs:
        arm.data.pose_position = "REST"
    bpy.context.view_layer.update()
    deps = bpy.context.evaluated_depsgraph_get()

    for arm in armature_objs:
        mw = arm.matrix_world
        bones = []
        for b in arm.data.bones:
            head = mw @ b.head_local
            tail = mw @ b.tail_local
            pb = arm.pose.bones.get(b.name)
            bones.append({
                "name": b.name, "parent": b.parent.name if b.parent else None,
                "length": r(b.length), "head": vec(head), "tail": vec(tail),
                "ik_limit": {a: bool(getattr(pb, f"use_ik_limit_{a}", False)) for a in "xyz"} if pb else {},
                "ik_range_deg": {a: [r(getattr(pb, f"ik_min_{a}") * 57.29578, 2), r(getattr(pb, f"ik_max_{a}") * 57.29578, 2)]
                                 for a in "xyz"} if pb else {},
                "constraints": constraint_facts(pb) if pb else [],
            })
        facts["armatures"].append({
            "name": arm.name, "scale": vec(arm.matrix_world.to_scale()), "object_scale": vec(arm.scale),
            "location": vec(arm.location), "rotation_euler": vec(arm.rotation_euler),
            "props": {k: str(arm[k]) for k in arm.keys() if str(k).startswith("bfs_")},
            "has_animation": bool(arm.animation_data and arm.animation_data.action),
            "bones": bones,
        })

    for obj in bpy.data.objects:
        if obj.type != "MESH":
            continue
        skin = [m.object.name for m in obj.modifiers if m.type == "ARMATURE" and m.object]
        item = {"name": obj.name, "scale": vec(obj.matrix_world.to_scale()), "parent": obj.parent.name if obj.parent else None,
                "armature_modifier_targets": skin, "vertex_groups": [g.name for g in obj.vertex_groups],
                "vertices": len(obj.data.vertices)}
        if skin:
            ev = obj.evaluated_get(deps)
            mesh = ev.to_mesh()
            mw = ev.matrix_world
            names = {g.index: g.name for g in obj.vertex_groups}
            src = obj.data.vertices
            lowest = {}
            min_z = None
            for i, v in enumerate(mesh.vertices):
                z = (mw @ v.co).z
                if min_z is None or z < min_z:
                    min_z = z
                if i < len(src) and src[i].groups:
                    top = max(src[i].groups, key=lambda g: g.weight)
                    gname = names.get(top.group)
                    if gname and (gname not in lowest or z < lowest[gname]):
                        lowest[gname] = z
            ev.to_mesh_clear()
            item["rest_min_z"] = r(min_z) if min_z is not None else None
            item["rest_min_z_by_group"] = {k: r(v) for k, v in lowest.items()}
        facts["meshes"].append(item)

    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(facts, fh, indent=2)
    print("BFS_RIGCHECK_FACTS_OK", out_path)


main()
