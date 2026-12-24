"""Give a finished render bloom, a little lens fringe, a vignette and saturation with Blender's compositor.

blender -b --factory-startup --python-exit-code 1 -P finish.py -- --in render.png --out finished.png
"""
import argparse
import json
import sys
from pathlib import Path

import bpy


def set_input(node, name, value):
    socket = node.inputs.get(name)
    if socket is None:
        raise SystemExit(f"{node.bl_idname} has no input {name!r}; it has {[s.name for s in node.inputs]}")
    socket.default_value = value


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--bloom", type=float, default=0.6)
    ap.add_argument("--fringe", type=float, default=0.008)
    ap.add_argument("--vignette", type=float, default=0.35)
    ap.add_argument("--saturation", type=float, default=1.1)
    ap.add_argument("--threshold", type=float, default=0.55, help="brightness where bloom starts")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    image = bpy.data.images.load(str(Path(a.src).resolve()))
    w, h = image.size
    tree = bpy.data.node_groups.new("finish", "CompositorNodeTree")
    scene.compositing_node_group = tree
    tree.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    add, link = tree.nodes.new, tree.links.new
    source = add("CompositorNodeImage")
    source.image = image
    glare = add("CompositorNodeGlare")
    set_input(glare, "Type", "Bloom")
    set_input(glare, "Strength", a.bloom)
    set_input(glare, "Threshold", a.threshold)
    lens = add("CompositorNodeLensdist")
    set_input(lens, "Dispersion", a.fringe)
    colour = add("CompositorNodeHueSat")
    set_input(colour, "Saturation", a.saturation)
    mask = add("CompositorNodeEllipseMask")
    set_input(mask, "Size", (0.85, 0.85 * h / w))
    soft = add("CompositorNodeBlur")
    set_input(soft, "Size", (w * 0.25, w * 0.25))
    lift = add("ShaderNodeMapRange")
    set_input(lift, "To Min", 1.0 - a.vignette)
    shade = add("ShaderNodeMix")
    shade.data_type, shade.blend_type = "RGBA", "MULTIPLY"
    shade.inputs[0].default_value = 1.0
    result = add("NodeGroupOutput")
    link(source.outputs["Image"], glare.inputs["Image"])
    link(glare.outputs["Image"], lens.inputs["Image"])
    link(lens.outputs["Image"], colour.inputs["Image"])
    link(mask.outputs[0], soft.inputs["Image"])
    link(soft.outputs["Image"], lift.inputs["Value"])
    link(colour.outputs[0], shade.inputs[6])
    link(lift.outputs["Result"], shade.inputs[7])
    link(shade.outputs[2], result.inputs[0])
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x, scene.render.resolution_y = w, h
    scene.render.use_compositing = True
    scene.view_settings.view_transform = "Standard"
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.render.render(write_still=True)
    print("RESULT", json.dumps({"saved": str(out), "width": w, "height": h}))


main()
