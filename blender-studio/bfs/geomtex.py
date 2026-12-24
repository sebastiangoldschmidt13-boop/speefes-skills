"""3D textures: real geometry relief from a height map, instead of a flat picture that only pretends. Pure numpy, no Blender.

    cylinder_grid(rings, sides, length, radius_fn, ...)  -> verts, quads, uv, normals     a log (or branch, trunk) as a fine grid with UVs
    displace_along(verts, normals, uv, height, amplitude, tile=(1, 1))                    push each vertex along its normal by the map
    sample_tile(height, u, v)                                                             bilinear lookup in a tileable map
    plane_grid(x0, x1, y0, y1, step, ground_fn)  /  displace_plane(...)                  a ground patch and its relief from a world-space tile
    relief_stats(before, after)                                                           how much it moved (to check the amplitude)

A normal map fakes bumps by changing how light is shaded: silhouettes stay smooth, shadows from the bumps never appear, and from a
low sun (this photo's sun is 18 degrees up) the missing shadows are what makes a surface look painted. Real displacement
moves the vertices: moss stands proud of the bark and shades it, a leaf edge catches the sun, a tread ridge throws a shadow. The
cost is vertices, so the grid must be fine enough for the features: at least two vertices across the smallest feature that
matters (a leaf 5 cm wide needs a step of 2 cm or finer).

The maps come from bfs.texstack (height 0..1, tileable); 0.5 is the undisplaced surface, so the amplitude is the full swing
(+-amplitude/2) and the mean position of the surface does not move.
"""

import math

import numpy as np


class GeomError(ValueError):
    pass


def sample_tile(height, u, v):
    """Bilinear sample of a tileable (n, n) map at (u, v) in tile units (1.0 is one full tile; both wrap)."""
    n = height.shape[0]
    fx = (np.asarray(u, float) % 1.0) * n
    fy = (np.asarray(v, float) % 1.0) * n
    ix, iy = np.floor(fx).astype(int), np.floor(fy).astype(int)
    tx, ty = fx - ix, fy - iy
    ix0, ix1, iy0, iy1 = ix % n, (ix + 1) % n, iy % n, (iy + 1) % n
    return (height[iy0, ix0] * (1 - tx) * (1 - ty) + height[iy0, ix1] * tx * (1 - ty) + height[iy1, ix0] * (1 - tx) * ty + height[iy1, ix1] * tx * ty)


def vertex_normals(verts, faces):
    """Area-weighted vertex normals for triangles or quads (faces as an (F, 3) or (F, 4) integer array)."""
    verts = np.asarray(verts, float)
    faces = np.asarray(faces)
    tri = faces if faces.shape[1] == 3 else np.concatenate([faces[:, [0, 1, 2]], faces[:, [0, 2, 3]]])
    fn = np.cross(verts[tri[:, 1]] - verts[tri[:, 0]], verts[tri[:, 2]] - verts[tri[:, 0]])
    out = np.zeros_like(verts)
    for k in range(3):
        np.add.at(out, tri[:, k], fn)
    ln = np.linalg.norm(out, axis=1, keepdims=True)
    return out / np.maximum(ln, 1e-12)


def cylinder_grid(rings, sides, length, radius_fn, wobble_fn=None, cut_slant=None):
    """A tube along +x from x = 0 to `length`: rings + 1 rings of `sides` vertices, quads between them, closed round (the last side joins
    the first). radius_fn(t) gives the radius at t in 0..1 along it; wobble_fn(t) -> (dy, dz) bends the axis. UV: u = around (0..1),
    v = along, in metres of length so the caller scales it by the tile length. Returns verts, quads, uv (per vertex), normals.
    The vertex order is ring-major: index = ring * sides + side."""
    if rings < 1 or sides < 3 or length <= 0:
        raise GeomError("a tube needs rings >= 1, sides >= 3 and a positive length")
    t = np.linspace(0, 1, rings + 1)
    ang = np.linspace(0, 2 * math.pi, sides, endpoint=False)
    r = np.array([radius_fn(float(x)) for x in t])
    dy, dz = (np.zeros(rings + 1), np.zeros(rings + 1)) if wobble_fn is None else map(np.array, zip(*[wobble_fn(float(x)) for x in t]))
    X = np.repeat(t[:, None] * length, sides, axis=1)
    Y = dy[:, None] + r[:, None] * np.cos(ang)[None, :]
    Z = dz[:, None] + r[:, None] * np.sin(ang)[None, :]
    if cut_slant is not None:                                                # the last ring is a slanted saw cut
        slant_angle, slant_dir = cut_slant
        X[-1] = X[-1] + math.tan(slant_angle) * (Y[-1] * math.cos(slant_dir) + Z[-1] * math.sin(slant_dir))
    verts = np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1)
    quads = []
    for i in range(rings):
        for k in range(sides):
            a, b = i * sides + k, i * sides + (k + 1) % sides
            quads.append([a, b, b + sides, a + sides])
    quads = np.array(quads)
    uv = np.stack([np.tile(np.arange(sides) / sides, rings + 1), np.repeat(t * length, sides)], axis=1)
    normals = np.zeros_like(verts)
    centre = np.stack([X.ravel(), np.repeat(dy, sides), np.repeat(dz, sides)], axis=1)
    radial = verts - centre
    normals = radial / np.maximum(np.linalg.norm(radial, axis=1, keepdims=True), 1e-12)
    return verts, quads, uv, normals


def displace_along(verts, normals, uv, height, amplitude, tile=(1.0, 1.0), offset=0.5):
    """Move each vertex along its normal by (height(u, v) - offset) * amplitude. uv is (N, 2); `tile` is the size in uv units that one
    repeat of the map covers (u by v), so a log with v in metres and a 1.5 m tile uses tile=(1.0, 1.5)."""
    verts = np.asarray(verts, float)
    if len(verts) != len(uv) or len(verts) != len(normals):
        raise GeomError("verts, normals and uv must have the same length")
    h = sample_tile(height, uv[:, 0] / tile[0], uv[:, 1] / tile[1])
    return verts + normals * ((h - offset) * float(amplitude))[:, None]


def plane_grid(x0, x1, y0, y1, step, ground_fn):
    """A ground patch as a grid: returns verts (N, 3), quads (M, 4), uv in metres (N, 2) and the grid shape (nx, ny). The z comes from ground_fn."""
    xs = np.arange(x0, x1 + 1e-9, step)
    ys = np.arange(y0, y1 + 1e-9, step)
    X, Y = np.meshgrid(xs, ys, indexing="xy")
    try:
        Z = np.asarray(ground_fn(X, Y), float)
        if Z.shape != X.shape:
            Z = np.full(X.shape, float(Z)) if Z.ndim == 0 else np.vectorize(ground_fn)(X, Y)
    except (TypeError, ValueError):
        Z = np.vectorize(ground_fn)(X, Y)
    nx, ny = len(xs), len(ys)
    verts = np.stack([X.ravel(), Y.ravel(), Z.ravel()], axis=1)
    idx = np.arange(nx * ny).reshape(ny, nx)
    quads = np.stack([idx[:-1, :-1].ravel(), idx[:-1, 1:].ravel(), idx[1:, 1:].ravel(), idx[1:, :-1].ravel()], axis=1)
    uv = np.stack([X.ravel(), Y.ravel()], axis=1)
    return verts, quads, uv, (nx, ny)


def displace_plane(verts, uv, height, amplitude, tile_m, offset=0.5):
    """Vertical relief for a ground patch: z += (height(x / tile_m, y / tile_m) - offset) * amplitude. The same world-space tile gives the
    same relief across patches, so neighbouring pieces meet without a seam."""
    h = sample_tile(height, uv[:, 0] / tile_m, uv[:, 1] / tile_m)
    out = np.asarray(verts, float).copy()
    out[:, 2] += (h - offset) * float(amplitude)
    return out


def relief_stats(before, after) -> dict:
    d = np.linalg.norm(np.asarray(after, float) - np.asarray(before, float), axis=1)
    return {"max_move": float(d.max()), "mean_move": float(d.mean()), "vertices": int(len(d))}


def triplanar(points, normals, height, scale, sharpness=4.0):
    """A height sample for points with no UV: the map looked up along x, y and z and blended by how much the normal faces each axis.
    scale is the tile size in metres."""
    p = np.asarray(points, float) / scale
    w = np.abs(np.asarray(normals, float)) ** sharpness
    w = w / np.maximum(w.sum(axis=1, keepdims=True), 1e-12)
    return (w[:, 0] * sample_tile(height, p[:, 1], p[:, 2]) + w[:, 1] * sample_tile(height, p[:, 0], p[:, 2]) + w[:, 2] * sample_tile(height, p[:, 0], p[:, 1]))
