"""Headless Blender probe: how bright does a white card look under one area light? Used to check the power rule
and to calibrate the exposure rule against Blender's own light units.

    blender.exe --factory-startup -b --python light_probe.py -- --cases <cases.json> --out <result.json> [--work <dir>]

cases.json is a list of {"energy_w", "distance_m", "size_m", "albedo" (default 1.0), "azimuth_deg" (default 0),
"elevation_deg" (default 0), "exposure_ev" (default 0)}. For each case it renders a 2 m card (normal toward -Y, at the origin) lit by one
square area light aimed at the card centre, with a black world and the Standard view transform at exposure 0, as an
8-bit PNG. Writes a JSON list of {"case", "file"}; stage\\probe.py (system Python) reads the PNGs and decodes
the centre pixels from sRGB to scene-linear. Frames go to a scratch folder (--work, default next to --out) and
are deleted by the caller. Never saves a .blend.
"""

import json
import math
import sys
from pathlib import Path

import bpy

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from stage import camera as cam  # noqa: E402


def args():
    a = sys.argv[sys.argv.index("--") + 1:]
    opts = {}
    for i in range(0, len(a), 2):
        opts[a[i][2:]] = a[i + 1]
    return opts


def one_case(index, case, work):
    for ob in list(bpy.data.objects):
        bpy.data.objects.remove(ob, do_unlink=True)
    scene = bpy.context.scene
    scene.render.engine = next(i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items if "EEVEE" in i.identifier)
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 64, 36, 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.image_settings.color_depth = "8"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.view_settings.exposure = float(case.get("exposure_ev", 0.0))
    scene.view_settings.gamma = 1.0
    scene.eevee.taa_render_samples = 32
    world = bpy.data.worlds.new(f"W{index}")
    if world.node_tree is None:
        world.use_nodes = True
    next(n for n in world.node_tree.nodes if n.type == "BACKGROUND").inputs["Strength"].default_value = 0.0
    scene.world = world

    mesh = bpy.data.meshes.new(f"Card{index}")
    mesh.from_pydata([(-1, 0, -1), (1, 0, -1), (1, 0, 1), (-1, 0, 1)], [], [(0, 1, 2, 3)])
    mesh.update()
    card = bpy.data.objects.new("Card", mesh)
    scene.collection.objects.link(card)
    mat = bpy.data.materials.new(f"CardMat{index}")
    if mat.node_tree is None:
        mat.use_nodes = True
    bsdf = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    a = float(case.get("albedo", 1.0))
    bsdf.inputs["Base Color"].default_value = (a, a, a, 1.0)
    bsdf.inputs["Roughness"].default_value = 1.0
    for name in ("Specular IOR Level", "Specular"):
        if name in bsdf.inputs:
            bsdf.inputs[name].default_value = 0.0
    mesh.materials.append(mat)

    az, el, d = float(case.get("azimuth_deg", 0)), float(case.get("elevation_deg", 0)), float(case["distance_m"])
    loc = cam.orbit_position(az, el, d, (0, 0, 0))
    mtx = cam.look_at_matrix(loc, (0, 0, 0))
    ldata = bpy.data.lights.new(f"L{index}", "AREA")
    ldata.shape, ldata.size, ldata.energy, ldata.color = "SQUARE", float(case.get("size_m", 1.0)), float(case["energy_w"]), (1, 1, 1)
    lob = bpy.data.objects.new(f"L{index}", ldata)
    lob.location = loc
    lob.rotation_euler = [math.radians(x) for x in cam.matrix_to_euler_xyz_deg(mtx)]
    scene.collection.objects.link(lob)

    cdata = bpy.data.cameras.new(f"C{index}")
    cdata.lens, cdata.sensor_width, cdata.sensor_fit = 85.0, 36.0, "HORIZONTAL"
    cob = bpy.data.objects.new(f"C{index}", cdata)
    place = cam.camera_placement(0, 0, 8.0, (0, 0, 0))
    cob.location = place["location"]
    cob.rotation_euler = [math.radians(x) for x in place["rotation_euler_deg"]]
    scene.collection.objects.link(cob)
    scene.camera = cob

    path = work / f"probe_{index:02d}.png"
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)
    return path.name


def main():
    opts = args()
    cases = json.loads(Path(opts["cases"]).read_text(encoding="utf-8"))
    out = Path(opts["out"])
    work = Path(opts.get("work", out.parent / "probe_work"))
    work.mkdir(parents=True, exist_ok=True)
    results = []
    for i, case in enumerate(cases):
        results.append({"case": case, "file": one_case(i, case, work)})
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"LIGHT_PROBE_OK {out}")


try:
    main()
except Exception:
    import traceback

    traceback.print_exc()
    print("LIGHT_PROBE_ERROR")
    raise SystemExit(1)
