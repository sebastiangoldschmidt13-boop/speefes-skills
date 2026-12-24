"""Facts of a .blend for bfs.hyperreal. Called by `python -m bfs.hyperreal check` (never run by hand).

    blender -b --factory-startup --python hyperreal_facts.py -- --blend <file.blend> --out <json>

Read only: it opens the file and writes the JSON; it never saves the .blend. Every field is read on its own, so a field
this Blender version does not have is recorded in "unreadable" instead of stopping the run. Property names differ
between Blender 4.x and 5.x, so each one is looked up with getattr and a fallback name.
"""

import json
import sys
from pathlib import Path

import bpy  # noqa: E402

GLASS_TRANSMISSION = ("Transmission Weight", "Transmission")


def _arg(name):
    argv = sys.argv
    if "--" not in argv:
        return None
    rest = argv[argv.index("--") + 1:]
    for i, v in enumerate(rest):
        if v == name and i + 1 < len(rest):
            return rest[i + 1]
    return None


BLEND = _arg("--blend")
OUT = _arg("--out")
unreadable = []


def safe(label, fn, default=None):
    try:
        return fn()
    except Exception as exc:  # noqa: BLE001 - record and go on
        unreadable.append(f"{label}: {type(exc).__name__}: {exc}")
        return default


def input_value(node, names):
    for n in names:
        if n in node.inputs:
            return float(node.inputs[n].default_value)
    return None


bpy.ops.wm.open_mainfile(filepath=str(Path(BLEND).resolve()), load_ui=False)
scene = bpy.context.scene
facts = {"schema": "bs.hyperreal.facts.v1", "blend": str(Path(BLEND).resolve()), "blender_version": bpy.app.version_string}

# scene units and engine
facts["scene"] = {
    "unit_system": safe("unit_system", lambda: scene.unit_settings.system),
    "scale_length": safe("scale_length", lambda: float(scene.unit_settings.scale_length)),
    "engine": safe("engine", lambda: scene.render.engine),
}

# colour management
vs = safe("view_settings", lambda: scene.view_settings)
facts["view"] = {
    "view_transform": safe("view_transform", lambda: vs.view_transform),
    "look": safe("look", lambda: vs.look),
    "exposure": safe("exposure", lambda: float(vs.exposure)),
    "gamma": safe("gamma", lambda: float(vs.gamma)),
}

# light paths (Cycles keeps them on scene.cycles)
cy = safe("cycles", lambda: scene.cycles, None)
facts["light_paths"] = {
    "max_bounces": safe("max_bounces", lambda: int(cy.max_bounces), None) if cy else None,
    "transmission_bounces": safe("transmission_bounces", lambda: int(cy.transmission_bounces), None) if cy else None,
    "glossy_bounces": safe("glossy_bounces", lambda: int(cy.glossy_bounces), None) if cy else None,
    "samples": safe("samples", lambda: int(cy.samples), None) if cy else None,
}

# camera: the active camera, else the first camera object
cam_ob = safe("camera", lambda: scene.camera, None)
if cam_ob is None:
    cams = [o for o in bpy.data.objects if o.type == "CAMERA"]
    cam_ob = cams[0] if cams else None
if cam_ob is None:
    facts["camera"] = {"exists": False}
else:
    dof = safe("dof", lambda: cam_ob.data.dof, None)
    facts["camera"] = {
        "exists": True,
        "name": cam_ob.name,
        "dof_enabled": safe("use_dof", lambda: bool(dof.use_dof), None) if dof else None,
        "focus_object": safe("focus_object", lambda: dof.focus_object.name if dof.focus_object else None, None) if dof else None,
        "focus_distance": safe("focus_distance", lambda: float(dof.focus_distance), None) if dof else None,
        "fstop": safe("fstop", lambda: float(dof.aperture_fstop), None) if dof else None,
    }

# world: environment texture images (HDRI) and their sizes
world = safe("world", lambda: scene.world, None)
env_images = []
world_ok = world is not None and world.node_tree is not None  # Blender 5.2: no World.use_nodes (deprecated)
if world_ok:
    for node in world.node_tree.nodes:
        if node.type == "TEX_ENVIRONMENT":
            img = getattr(node, "image", None)
            size = list(img.size) if img is not None else None
            env_images.append({"name": node.name, "image": img.name if img else None, "size": size})
facts["world"] = {"exists": world is not None, "uses_nodes": world_ok, "environment_textures": env_images}

# lights
lights = []
for ob in bpy.data.objects:
    if ob.type != "LIGHT":
        continue
    d = ob.data
    entry = {"name": ob.name, "type": d.type, "energy": safe("energy", lambda: float(d.energy), None)}
    if d.type == "AREA":
        entry["shape"] = safe("shape", lambda: d.shape, None)
        entry["size"] = safe("size", lambda: float(d.size), None)
    else:
        entry["soft_size"] = safe("shadow_soft_size", lambda: float(d.shadow_soft_size), None)
    lights.append(entry)
facts["lights"] = lights

# compositor: node ids only (Blender 5 may keep the tree in a node group; then it is recorded as unreadable)
# Blender 5.x: the compositor is a node group on the scene; no group means no compositing nodes
comp_attr_present = hasattr(scene, "compositing_node_group")
comp = safe("compositing_node_group", lambda: scene.compositing_node_group, None) if comp_attr_present else None
facts["compositor"] = {
    "node_ids": [n.bl_idname for n in comp.nodes] if comp is not None else [],
    "group": comp.name if comp is not None else None,
    "tree_readable": comp_attr_present,
}

# objects and materials
meshes = [o for o in bpy.data.objects if o.type == "MESH"]
no_material = []
huge = []
for ob in meshes:
    mats = [s.material for s in ob.material_slots if s.material is not None]
    if not mats:
        no_material.append(ob.name)
    dims = max(ob.dimensions) if ob.dimensions else 0.0
    if dims > 60.0:
        huge.append({"name": ob.name, "max_dimension_m": round(float(dims), 3)})
facts["objects"] = {"meshes": len(meshes), "without_material": no_material, "over_60m": huge}

materials = []
for mat in bpy.data.materials:
    if mat.users == 0:
        continue
    entry = {"name": mat.name, "uses_nodes": mat.node_tree is not None}  # Blender 5.2: no Material.use_nodes
    if mat.node_tree is not None:
        pbsdf = [n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"]
        entry["has_principled"] = bool(pbsdf)
        if pbsdf:
            p = pbsdf[0]
            entry["transmission"] = input_value(p, GLASS_TRANSMISSION)
            entry["roughness"] = input_value(p, ("Roughness",))
        images = []
        for n in mat.node_tree.nodes:
            if n.type == "TEX_IMAGE" and n.image is not None:
                images.append({"image": n.image.name, "size": list(n.image.size)})
        entry["image_textures"] = images
        entry["mapping_nodes"] = sum(1 for n in mat.node_tree.nodes if n.type == "MAPPING")
    materials.append(entry)
facts["materials"] = materials
facts["unreadable"] = unreadable

text = json.dumps(facts, indent=2)
if OUT:
    Path(OUT).write_text(text, encoding="utf-8")
print("HYPER_FACTS meshes", facts["objects"]["meshes"], "materials", len(materials), "lights", len(lights),
      "unreadable", len(unreadable))
