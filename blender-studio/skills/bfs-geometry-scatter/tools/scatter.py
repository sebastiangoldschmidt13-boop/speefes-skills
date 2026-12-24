"""Scatter copies of an object over a surface with a Geometry Nodes modifier that stays editable.

blender -b --factory-startup --python-exit-code 1 -P scatter.py -- --out field.blend --density 4 --seed 3
Without --in it makes a ground plane and a small cone to scatter, as a starting point.
"""
import argparse
import json
import math
import sys
from pathlib import Path

import bpy


def build_tree(item, density, seed, smin, smax):
    tree = bpy.data.node_groups.new("Scatter", "GeometryNodeTree")
    tree.is_modifier = True
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    add, link = tree.nodes.new, tree.links.new
    gin, gout = add("NodeGroupInput"), add("NodeGroupOutput")
    points = add("GeometryNodeDistributePointsOnFaces")
    points.inputs["Density"].default_value = density
    points.inputs["Seed"].default_value = seed
    info = add("GeometryNodeObjectInfo")
    info.inputs["Object"].default_value = item
    place = add("GeometryNodeInstanceOnPoints")
    turn = add("FunctionNodeRandomValue")
    turn.data_type = "FLOAT_VECTOR"
    turn.inputs["Max"].default_value = (0.0, 0.0, math.tau)
    turn.inputs["Seed"].default_value = seed + 1
    size = add("FunctionNodeRandomValue")
    size.data_type = "FLOAT"
    size.inputs["Min"].default_value, size.inputs["Max"].default_value = smin, smax
    size.inputs["Seed"].default_value = seed + 2
    join = add("GeometryNodeJoinGeometry")
    link(gin.outputs[0], points.inputs["Mesh"])
    link(points.outputs["Points"], place.inputs["Points"])
    link(info.outputs["Geometry"], place.inputs["Instance"])
    link(turn.outputs[0], place.inputs["Rotation"])
    link(size.outputs[0], place.inputs["Scale"])
    link(gin.outputs[0], join.inputs[0])
    link(place.outputs["Instances"], join.inputs[0])
    link(join.outputs[0], gout.inputs[0])
    return tree


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src")
    ap.add_argument("--out", required=True)
    ap.add_argument("--surface", default="Ground")
    ap.add_argument("--item", default="Item")
    ap.add_argument("--density", type=float, default=4.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--min", type=float, default=0.6)
    ap.add_argument("--max", type=float, default=1.3)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    if a.src:
        bpy.ops.wm.open_mainfile(filepath=str(Path(a.src).resolve()))
        surface, item = bpy.data.objects.get(a.surface), bpy.data.objects.get(a.item)
        if not surface or not item:
            raise SystemExit(f"need objects named {a.surface!r} and {a.item!r}")
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.mesh.primitive_plane_add(size=8)
        surface = bpy.context.object
        surface.name = "Ground"
        bpy.ops.mesh.primitive_cone_add(radius1=0.08, depth=0.35, location=(0, 0, -50))
        item = bpy.context.object
        item.name = "Item"
    mod = surface.modifiers.new("Scatter", "NODES")
    mod.node_group = build_tree(item, a.density, a.seed, a.min, a.max)
    depsgraph = bpy.context.evaluated_depsgraph_get()
    count = sum(1 for i in depsgraph.object_instances if i.is_instance and i.parent and i.parent.original == surface)
    if not count:
        raise SystemExit("nothing was scattered: raise --density or check the surface has faces")
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(out))
    print("RESULT", json.dumps({"saved": str(out), "instances": count, "seed": a.seed}))


main()
