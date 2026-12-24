"""Looking at a face from the front, inside Blender: where the surface is and what is painted there.

Used by add_face_parts.py and lid_mesh.py. Colours come back as the picture stores them (sRGB), which is what
add_face_parts.material() expects; plain (untextured) materials are converted to the same.
"""

from mathutils import Vector

_PIXELS = {}


def front_y(meshes, x, z, fallback):
    """The y of the frontmost surface at (x, z), seen from the front."""
    best = None
    for ob in meshes:
        inv = ob.matrix_world.inverted()
        direction = (inv.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
        hit, location, _, _ = ob.ray_cast(inv @ Vector((x, -5.0, z)), direction)
        if hit:
            y = (ob.matrix_world @ location).y
            best = y if best is None else min(best, y)
    return fallback if best is None else best


def look(meshes, x, z):
    """{"y", "colour", "material", "uv", "uv_layer"} of the frontmost surface that actually shows at (x, z), or None.
    See-through pixels of an outer skin layer are looked through to what lies behind them."""
    found = layers(meshes, x, z, first=True)
    return found[0] if found else None


def layers(meshes, x, z, first=False):
    """Every painted surface facing the viewer along the straight look at (x, z), front first, as look() gives them: what
    shows, and what a hat or hair layer hides from the front but a view from the side would see. first=True stops at
    the first one."""
    hits, out = [], []
    for ob in meshes:
        inv = ob.matrix_world.inverted()
        direction = (inv.to_3x3() @ Vector((0.0, 1.0, 0.0))).normalized()
        start = inv @ Vector((x, -5.0, z))
        for _ in range(6):
            hit, location, _, index = ob.ray_cast(start, direction)
            if not hit:
                break
            hits.append(((ob.matrix_world @ location).y, len(hits), ob, location.copy(), index))
            start = location + direction * 1e-4
    for y, _, ob, point, index in sorted(hits, key=lambda h: h[:2]):
        if (ob.matrix_world.to_3x3() @ ob.data.polygons[index].normal).y > -0.05:    # the inside of a far wall
            continue
        found = _painted(ob, point, index)
        if found is not None:
            out.append(dict(found, y=y))
            if first:
                break
    return out


def colour_at(meshes, x, z):
    """The painted colour (r, g, b) seen from the front at (x, z), or None."""
    found = look(meshes, x, z)
    return found["colour"] if found else None


def seen_at(meshes, x, z):
    """(y, colour) of the frontmost surface that actually shows at (x, z), or None."""
    found = look(meshes, x, z)
    return (found["y"], found["colour"]) if found else None


def _stored(v):
    return 12.92 * v if v <= 0.0031308 else 1.055 * v ** (1.0 / 2.4) - 0.055


def _pixels(image):
    key = (image.as_pointer(), image.name, tuple(image.size))
    if key not in _PIXELS:
        _PIXELS[key] = list(image.pixels)           # reading one pixel at a time copies the whole picture each time
    return _PIXELS[key]


def _painted(ob, point, index):
    """What one face shows at a point of it (object space), or None where its picture is see-through."""
    mesh, poly = ob.data, ob.data.polygons[index]
    material = ob.material_slots[poly.material_index].material if ob.material_slots else None
    if material is None or not material.node_tree:
        return None
    image = next((n.image for n in material.node_tree.nodes if n.type == "TEX_IMAGE" and n.image), None)
    layer = mesh.uv_layers.active
    if image is None or not layer:
        bsdf = next((n for n in material.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None:
            return None
        colour = tuple(_stored(v) for v in bsdf.inputs["Base Color"].default_value[:3])
        return {"colour": colour, "material": material, "uv": None, "uv_layer": None}
    uvs = layer.data
    loops = list(poly.loop_indices)
    for k in range(1, len(loops) - 1):                       # fan triangles; barycentric weights of the hit point
        corners = (loops[0], loops[k], loops[k + 1])
        a, b, c = (mesh.vertices[mesh.loops[i].vertex_index].co for i in corners)
        v0, v1, v2 = b - a, c - a, point - a
        d00, d01, d11, d20, d21 = v0.dot(v0), v0.dot(v1), v1.dot(v1), v2.dot(v0), v2.dot(v1)
        denom = d00 * d11 - d01 * d01
        if abs(denom) < 1e-12:
            continue
        wb, wc = (d11 * d20 - d01 * d21) / denom, (d00 * d21 - d01 * d20) / denom
        if wb >= -1e-3 and wc >= -1e-3 and wb + wc <= 1.0 + 1e-3:
            uv = uvs[corners[0]].uv * (1 - wb - wc) + uvs[corners[1]].uv * wb + uvs[corners[2]].uv * wc
            break
    else:
        return None
    w, h = image.size
    px = min(w - 1, max(0, int((uv.x % 1.0) * w)))
    py = min(h - 1, max(0, int((uv.y % 1.0) * h)))
    pixels = _pixels(image)
    offset = (py * w + px) * image.channels
    if image.channels == 4 and pixels[offset + 3] < 0.5:
        return None
    centre = ((px + 0.5) / w, (py + 0.5) / h)                # the middle of that pixel: a safe spot to sample again
    return {"colour": tuple(pixels[offset + i] for i in range(3)), "material": material, "uv": centre,
            "uv_layer": layer.name}
