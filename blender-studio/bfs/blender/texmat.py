"""Blender side of the texture tools: a material from baked PBR maps, and a mesh with real UVs. Import this inside a Blender script
(python -m bfs blender run ...); it needs bpy. The maps come from bfs.texstack (albedo sRGB; roughness, height, normal, ao are data).

    material_from_maps(name, files, mapping="UV", tile_m=1.0, normal_strength=0.6, ao_strength=0.5)
    mesh_with_uv(name, verts, faces, loop_uv, collection, smooth=True, materials=())
    ensure_maps(recipe_name, folder, prefix, size, seed)        bake once; a folder that already has the maps is reused, never overwritten
    albedo_mean_linear(path)                                    the mean colour of an albedo map, in linear light (for detail transfer)

mapping "UV" uses the mesh's UV layer; "OBJECT" projects the maps in object (world, for unmoved meshes) space as a box with tile_m metres
per tile, so a ground patch and its neighbours share one texture without UVs. With real displacement in the geometry the normal map is
kept weak (the geometry already carries the big relief); it adds the fine grain that the mesh is too coarse for.
"""
from pathlib import Path

import bpy
import numpy as np


def _image(path, colour_space):
    img = bpy.data.images.load(str(path), check_existing=True)
    img.colorspace_settings.name = colour_space
    return img


def material_from_maps(name, files, mapping="UV", tile_m=1.0, normal_strength=0.6, ao_strength=0.5, uv_scale=(1.0, 1.0), metallic=0.0):
    """A Principled material from {"albedo", "roughness", "normal", "ao"} PNG paths."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    if mapping == "UV":
        nt.links.new(coord.outputs["UV"], mp.inputs["Vector"])
        mp.inputs["Scale"].default_value = (uv_scale[0], uv_scale[1], 1.0)
    else:
        nt.links.new(coord.outputs["Object"], mp.inputs["Vector"])
        s = 1.0 / float(tile_m)
        mp.inputs["Scale"].default_value = (s, s, s)

    def tex(key, space):
        n = nt.nodes.new("ShaderNodeTexImage")
        n.image = _image(files[key], space)
        n.interpolation = "Cubic"
        n.extension = "REPEAT"
        if mapping == "UV":
            n.projection = "FLAT"
        else:
            n.projection = "BOX"
            n.projection_blend = 0.2
        nt.links.new(mp.outputs["Vector"], n.inputs["Vector"])
        return n

    alb = tex("albedo", "sRGB")
    rgh = tex("roughness", "Non-Color")
    nrm = tex("normal", "Non-Color")
    color = alb.outputs["Color"]
    if "ao" in files and ao_strength > 0:
        ao = tex("ao", "Non-Color")
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs["Factor"].default_value = float(ao_strength)
        nt.links.new(color, mix.inputs["A"])
        nt.links.new(ao.outputs["Color"], mix.inputs["B"])
        color = mix.outputs["Result"]
    nt.links.new(color, bsdf.inputs["Base Color"])
    nt.links.new(rgh.outputs["Color"], bsdf.inputs["Roughness"])
    nmap = nt.nodes.new("ShaderNodeNormalMap")
    nmap.inputs["Strength"].default_value = float(normal_strength)
    if mapping == "UV":
        nmap.space = "TANGENT"
    else:
        nmap.space = "OBJECT"
    nt.links.new(nrm.outputs["Color"], nmap.inputs["Color"])
    nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])
    bsdf.inputs["Metallic"].default_value = float(metallic)
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.3
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return mat


def mesh_with_uv(name, verts, faces, loop_uv, collection, smooth=True, materials=(), face_materials=None):
    """A mesh object from numpy arrays. faces is a list of index lists (quads, n-gons); loop_uv is one (u, v) per face corner in face order
    (or None); face_materials gives a material slot index per face."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([tuple(v) for v in np.asarray(verts, float)], [], [list(map(int, f)) for f in faces])
    mesh.update()
    if loop_uv is not None:
        layer = mesh.uv_layers.new(name="UVMap")
        layer.data.foreach_set("uv", np.asarray(loop_uv, np.float32).reshape(-1))
    if face_materials is not None:
        mesh.polygons.foreach_set("material_index", np.asarray(face_materials, np.int32))
    mesh.polygons.foreach_set("use_smooth", [bool(smooth)] * len(mesh.polygons))
    for m in materials:
        mesh.materials.append(m)
    ob = bpy.data.objects.new(name, mesh)
    collection.objects.link(ob)
    return ob


def ensure_maps(recipe_name, folder, prefix, size=1024, seed=1):
    """The paths of the baked maps folder/<prefix>_*.png. Blender's Python has no Pillow, so the baking is a step outside Blender:
        python -m bfs.texstack RECIPE --out FOLDER --prefix PREFIX --size 1024 --seed N
    This raises with that exact command when a map is missing; existing maps are never overwritten."""
    from bfs import texstack
    folder = Path(folder)
    files = {k: folder / f"{prefix}_{k}.png" for k in texstack.MAPS}
    missing = [k for k, p in files.items() if not p.exists()]
    if missing:
        raise RuntimeError(f"maps missing ({', '.join(missing)}); bake them first: python -m bfs.texstack {recipe_name} --out \"{folder}\" --prefix {prefix} --size {size} --seed {seed}")
    return {k: str(p) for k, p in files.items()}


def image_array(path):
    """A picture as float (h, w, 4) raw 0..1 values (no colour conversion), top row first. Uses Blender's own loader (no Pillow needed)."""
    img = bpy.data.images.load(str(path), check_existing=False)
    img.colorspace_settings.name = "Non-Color"
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    arr = px.reshape(h, w, 4)[::-1]                      # Blender stores the bottom row first
    bpy.data.images.remove(img)
    return arr.astype(np.float64)


def height_array(path):
    """A baked height map as float 0..1 (n, n) for bfs.geomtex."""
    return image_array(path)[..., 0].copy()


def albedo_mean_linear(path):
    a = image_array(path)[..., :3]
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    return tuple(float(v) for v in lin.reshape(-1, 3).mean(0))
