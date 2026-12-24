"""Prove the eyelids on rendered pictures, headless. Reads only. Rules and limits: bfs\\lids.py.

blender -b --factory-startup --python lid_check.py -- --blend <character or main:..> --map <face map or main:..>
        --out <renders\\_checks\\new folder>

The face is lit flat from every side and pictured once without lids and once in each lid pose. Counted per pose: pixels
the lid changes outside the eye, pixels of the eye still showing when shut, and how far the shut lid's colour is from
the skin under it. When shut, the changed area is also measured against the eye that showed: past it, and short of it.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bpy  # noqa: E402
import numpy as np  # noqa: E402
from mathutils import Vector  # noqa: E402

import charlib as cl  # noqa: E402
import eye_check  # noqa: E402
import facecast  # noqa: E402
from bfs import facemap, lids  # noqa: E402

SIZE = (900, 560)
# name, blink, tilt in degrees, lower lid, where the pupils look (x, y)
STATES = (("open", 0.0, 0.0, 0.0, (0, 0)), ("quarter", 0.25, 0.0, 0.0, (0, 0)), ("half", 0.5, 0.0, 0.0, (0, 0)),
          ("most", 0.8, 0.0, 0.0, (0, 0)), ("shut", 1.0, 0.0, 0.0, (0, 0)), ("angry", 0.3, 20.0, 0.0, (0, 0)),
          ("sorrow", 0.3, -20.0, 0.0, (0, 0)), ("angry-shut", 1.0, 20.0, 0.0, (0, 0)),
          ("sorrow-shut", 1.0, -20.0, 0.0, (0, 0)), ("smile", 0.0, 0.0, 1.0, (0, 0)),
          ("squint", 0.4, 0.0, 0.8, (0, 0)), ("shut-smile", 1.0, 0.0, 1.0, (0, 0)),
          ("shut-looking", 1.0, 0.0, 0.0, (1, 0.5)))


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"blend": None, "map": None, "out": None}
    i = 0
    while i < len(argv):
        key = argv[i].lstrip("-")
        if not argv[i].startswith("--") or key not in opts or i + 1 >= len(argv):
            raise SystemExit(f"bad argument {argv[i]}")
        opts[key] = argv[i + 1]
        i += 2
    if not all(opts.values()):
        raise SystemExit("--blend, --map and --out are required")
    return opts


class View:
    """A straight, flatly lit close-up of the head and the way from metres to its pixels (rows count from below)."""

    def __init__(self, face_map):
        (x0, y0, z0), (x1, _, z1) = face_map["head_box"]
        scene = bpy.context.scene
        for ob in [o for o in bpy.data.objects if o.type == "LIGHT"]:
            ob.hide_render = True
        cam = bpy.data.objects.new("lidcam", bpy.data.cameras.new("lidcam"))
        cam.data.type, cam.data.ortho_scale = "ORTHO", (x1 - x0) * 1.15
        cam.location = Vector(((x0 + x1) / 2.0, y0 - 2.0, z0 + (z1 - z0) * 0.32))
        cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
        scene.collection.objects.link(cam)
        scene.camera = cam
        world = bpy.data.worlds.new("lidworld")
        world.use_nodes = True
        background = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
        background.inputs["Color"].default_value = (0.85, 0.85, 0.85, 1.0)
        background.inputs["Strength"].default_value = 1.0
        scene.world = world
        engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
        scene.render.engine = next(e for e in engines if "EEVEE" in e)
        scene.view_settings.view_transform = "Standard"
        scene.view_settings.exposure, scene.view_settings.gamma = 0.0, 1.0
        scene.render.use_compositing = scene.render.use_sequencer = False
        scene.render.use_motion_blur = False
        scene.render.resolution_x, scene.render.resolution_y = SIZE
        scene.render.resolution_percentage = 100
        scene.render.image_settings.file_format = "PNG"
        scene.render.image_settings.color_mode = "RGB"
        self.per_m = SIZE[0] / cam.data.ortho_scale
        self.centre = (cam.location.x, cam.location.z)
        self.cam, self.target = cam, Vector((cam.location.x, y0, cam.location.z))

    def turn(self, yaw_deg, pitch_deg):
        """Look at the eyes from a side, or from below (positive pitch) or above."""
        yaw, pitch = math.radians(yaw_deg), math.radians(pitch_deg)
        self.right = Vector((math.cos(yaw), math.sin(yaw), 0.0))
        forward = Vector((-math.sin(yaw) * math.cos(pitch), math.cos(yaw) * math.cos(pitch), math.sin(pitch)))
        self.up = self.right.cross(forward)
        self.cam.location = self.target - forward * 2.0
        self.cam.rotation_euler = (math.radians(90.0) + pitch, 0.0, yaw)

    def around(self, box, front, grow_m) -> np.ndarray:
        """The pixels round a box on the face, as the turned camera sees it."""
        corners = [Vector((x, front, z)) - self.cam.location
                   for x in (box[0] - grow_m, box[2] + grow_m) for z in (box[1] - grow_m, box[3] + grow_m)]
        cols = [c.dot(self.right) * self.per_m + SIZE[0] / 2.0 for c in corners]
        rows = [c.dot(self.up) * self.per_m + SIZE[1] / 2.0 for c in corners]
        out = np.zeros((SIZE[1], SIZE[0]), dtype=bool)
        out[max(0, int(min(rows))):max(0, int(max(rows)) + 1),
            max(0, int(min(cols))):max(0, int(max(cols)) + 1)] = True
        return out

    def picture(self, path) -> np.ndarray:
        scene = bpy.context.scene
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(str(path))
        w, h = image.size
        pixels = np.empty(w * h * image.channels, dtype=np.float32)
        image.pixels.foreach_get(pixels)
        out = pixels.reshape(h, w, image.channels)[:, :, :3].copy()
        bpy.data.images.remove(image)
        return out

    def mask(self, box, grow_m=0.0) -> np.ndarray:
        """True for the pixels of a box [x0, z0, x1, z1] in metres, grown by grow_m."""
        out = np.zeros((SIZE[1], SIZE[0]), dtype=bool)
        col = lambda x: (x - self.centre[0]) * self.per_m + SIZE[0] / 2.0
        row = lambda z: (z - self.centre[1]) * self.per_m + SIZE[1] / 2.0
        c0, c1 = int(math.floor(col(box[0] - grow_m))), int(math.ceil(col(box[2] + grow_m)))
        r0, r1 = int(math.floor(row(box[1] - grow_m))), int(math.ceil(row(box[3] + grow_m)))
        out[max(0, r0):max(0, r1), max(0, c0):max(0, c1)] = True
        return out

    def spot(self, picture, x, z):
        c = int((x - self.centre[0]) * self.per_m + SIZE[0] / 2.0)
        r = int((z - self.centre[1]) * self.per_m + SIZE[1] / 2.0)
        return picture[min(SIZE[1] - 1, max(0, r)), min(SIZE[0] - 1, max(0, c))]


def lash_boxes(side) -> list:
    """The posed boxes of the dark closed line of one eye, for mesh lids and bone lids alike."""
    out = []
    graph = bpy.context.evaluated_depsgraph_get()
    for ob in bpy.data.objects:
        if ob.type != "MESH" or not ob.name.startswith("BFS_lids"):
            continue
        names = [slot.material.name if slot.material else "" for slot in ob.material_slots]
        shown = ob.evaluated_get(graph)
        mesh = shown.to_mesh()
        points = [shown.matrix_world @ mesh.vertices[i].co for poly in mesh.polygons
                  if names[poly.material_index].startswith("BFS_lash") for i in poly.vertices]
        shown.to_mesh_clear()
        mine = [p for p in points if (p.x > 0) == (side == "L")]       # the character's left is +X
        if mine:
            out.append(eye_check.bounds(mine))
    return out


def lid_like(shown, base, skins) -> np.ndarray:
    """True where a changed pixel is a real change: it looks like the lid's skin, or differs a lot from before."""
    skin = np.zeros(shown.shape[:2], dtype=bool)
    for colour in skins.values():
        skin |= np.abs(shown - colour).max(axis=2) < lids.LIMITS["skin_like"]
    return skin | (np.abs(shown - base).max(axis=2) > lids.LIMITS["shade"])


def extent(mask) -> tuple:
    rows, cols = np.nonzero(mask)
    return int(cols.min()), int(rows.min()), int(cols.max()), int(rows.max())


def main():
    opts = parse_args()
    out = Path(opts["out"])
    out = out if out.is_absolute() else REPO / out
    if (REPO / "renders").resolve() not in out.resolve().parents or out.exists():
        raise SystemExit("--out is a new folder under renders\\")
    face_map = json.loads(eye_check.path_of(opts["map"], "face_map").read_text(encoding="utf-8"))
    bpy.ops.wm.open_mainfile(filepath=str(eye_check.path_of(opts["blend"], "acting")))
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    arm.data.pose_position = "POSE"
    cl.reset_pose(arm)
    for key in bpy.data.shape_keys:
        if key.animation_data:
            key.animation_data.action = None
        for block in key.key_blocks[1:]:
            block.value = 0.0
    sheets = [o for o in bpy.data.objects if o.type == "MESH" and o.name.startswith("BFS_lids")]
    if not sheets:
        raise SystemExit("this character has no lids (add_face_parts.py --parts lids)")
    measured = json.loads(arm["bfs_lid_mesh"]) if "bfs_lid_mesh" in arm else None
    boxes = {}
    for side in lids.SIDES:
        if measured:
            boxes[side] = measured[side]["eye"]
        else:
            area = facemap.to_world(face_map["eyes"][side]["box"], face_map["head_box"])
            boxes[side] = [area["x"] - area["width"] / 2, area["z"] - area["height"] / 2,
                           area["x"] + area["width"] / 2, area["z"] + area["height"] / 2]
    out.mkdir(parents=True)
    view = View(face_map)
    bpy.context.view_layer.update()
    for ob in sheets:
        ob.hide_render = True
    bare = view.picture(out / "bare.png")                      # the face without lids
    for ob in sheets:
        ob.hide_render = False

    # what shows of each eye in the bare picture: pixels with a colour of its iris, pupil, glint or white
    skin_painted = tuple(face_map["skin"])
    meshes = [o for o in bpy.data.objects if o.type == "MESH" and o.find_armature() == arm
              and not o.name.startswith("BFS_")]
    eyes_seen, skins = {}, {}
    for side, box in boxes.items():
        entry = face_map["eyes"][side]
        iris = facemap.to_world(entry["iris_box"], face_map["head_box"])
        iris = [iris["x"] - iris["width"] / 2, iris["z"] - iris["height"] / 2, iris["x"] + iris["width"] / 2,
                iris["z"] + iris["height"] / 2]
        samples = []
        for i in range(15):
            for j in range(15):
                x = iris[0] + (iris[2] - iris[0]) * (i + 0.5) / 15
                z = iris[1] + (iris[3] - iris[1]) * (j + 0.5) / 15
                samples.append(view.spot(bare, x, z))
                x = box[0] + (box[2] - box[0]) * (i + 0.5) / 15
                z = box[1] + (box[3] - box[1]) * (j + 0.5) / 15
                found = facecast.look(meshes, x, z)
                if found and lids.colour_gap(found["colour"], tuple(entry.get("sclera_colour") or (9, 9, 9))) < 0.12:
                    samples.append(view.spot(bare, x, z))
        below = view.mask([box[0], box[1] - 0.012, box[2], box[1] - 0.004])
        strip = bare[below]
        near = strip[np.abs(strip - np.median(strip, axis=0)).max(axis=1) < 0.08]
        skins[side] = np.median(near if len(near) else strip, axis=0)
        # a colour that also turns up in a ring around the eye is hair or skin, not the eye
        ring = bare[view.mask(box, 0.03) & ~view.mask(box, 0.003)]
        colours = []
        for s in samples:
            around = (np.abs(ring - s).max(axis=1) < 0.05).mean()
            known = any(np.abs(s - c).max() < 0.03 for c in colours)
            if around < 0.002 and np.abs(s - skins[side]).max() > 0.08 and not known:
                colours.append(s)
        if not colours:
            raise SystemExit(f"eye {side}: nothing of the eye can be told apart from the skin in the picture")
        close = np.zeros(bare.shape[:2], dtype=bool)
        for c in colours:
            close |= np.abs(bare - c).max(axis=2) < 0.05
        shows = close & view.mask(box, 0.002)
        # one pixel in from every edge, so the soft pixels along an edge are not counted
        core = shows & np.roll(shows, 1, 0) & np.roll(shows, -1, 0) & np.roll(shows, 1, 1) & np.roll(shows, -1, 1)
        eyes_seen[side] = {"core": core, "all": shows, "colours": colours}

    size, states = {}, []
    reach = lids.limits_for("mesh" if measured else "bone")["size_m"]
    allowed = view.mask(boxes["L"], reach) | view.mask(boxes["R"], reach)
    for name, blink, tilt, lower, (gx, gy) in STATES:
        eye_check.pose_lids(arm, blink, tilt, lower)
        gaze = arm["bfs_gaze"] if "bfs_gaze" in arm else (0.0, 0.0)
        for side in lids.SIDES:
            pupil = arm.pose.bones.get(f"pupil.{side}")
            if pupil and "bfs_gaze" in arm:
                cl.set_world_offset(pupil, Vector((gx * gaze[0], 0.0, gy * gaze[1])))
        bpy.context.view_layer.update()
        for ob in sheets:
            ob.hide_render = True
        base = view.picture(out / f"{name}_bare.png") if (gx or gy) else bare
        for ob in sheets:
            ob.hide_render = False
        shown = view.picture(out / f"{name}.png")
        changed = np.abs(shown - base).max(axis=2) > lids.LIMITS["visible"]
        spilt = changed & lid_like(shown, base, skins)
        got = {"name": name, "blink": blink, "tilt": tilt, "lower": lower, "changed": int(changed.sum()),
               "outside": int((spilt & ~allowed).sum()), "eye_left": None, "covered": None, "tone": None}
        if blink >= 0.999:
            sheet = eye_check.lid_sheet() or {}
            left, offs, seen, covered = 0, [], 0, 0
            for side in lids.SIDES:
                core = eyes_seen[side]["core"]
                still = int((core & ~changed).sum())
                left, seen, covered = left + still, seen + int(core.sum()), covered + int((core & changed).sum())
                lid_pixels = changed & view.mask(boxes[side], reach)
                for box in lash_boxes(side):                  # the dark closed line is not the lid's tone
                    lid_pixels &= ~view.mask(box, 0.0025)
                if lid_pixels.any():
                    gap = np.abs(shown[lid_pixels] - skins[side]).max(axis=1)
                    offs.append(float(np.percentile(gap, 95)))
                if name == "shut" and lid_pixels.any():
                    half = view.mask(boxes[side], 0.02)
                    c0, r0, c1, r1 = extent(changed & half & lid_like(shown, base, skins))
                    e0, s0, e1, s1 = extent(eyes_seen[side]["all"])
                    size[side] = {"over_m": round(max(0, e0 - c0, s0 - r0, c1 - e1, r1 - s1) / view.per_m, 5),
                                  "short_m": round(max(0, c0 - e0, r0 - s0, e1 - c1, s1 - r1) / view.per_m, 5),
                                  "lid_px": [c0, r0, c1, r1], "eye_px": [e0, s0, e1, s1]}
            got.update(eye_left=left, covered=round(covered / max(1, seen), 5),
                       tone=round(max(offs), 4) if offs else None)
        states.append(got)
    angles = []
    for side in lids.SIDES:
        pupil = arm.pose.bones.get(f"pupil.{side}")
        if pupil and "bfs_gaze" in arm:
            cl.set_world_offset(pupil, Vector((0.0, 0.0, 0.0)))
    front = face_map["eyes"]["L"].get("front_y", face_map["head_box"][0][1])
    for name, yaw, pitch in lids.ANGLES:
        view.turn(yaw, pitch)
        pictures = {}
        for pose, blink, hidden in (("bare", 0.0, True), ("open", 0.0, False), ("shut", 1.0, False)):
            eye_check.pose_lids(arm, blink)
            for ob in sheets:
                ob.hide_render = hidden
            bpy.context.view_layer.update()
            pictures[pose] = view.picture(out / f"turned_{name}_{pose}.png")
        opened = np.abs(pictures["open"] - pictures["bare"]).max(axis=2) > lids.LIMITS["visible"]
        peek = 0
        for side in lids.SIDES:
            # a peeking pixel shows an eye colour both with no lid and with the eye shut, round where the eye is
            still = was = np.zeros(opened.shape, dtype=bool)
            for c in eyes_seen[side]["colours"]:
                still = still | (np.abs(pictures["shut"] - c).max(axis=2) < 0.04)
                was = was | (np.abs(pictures["bare"] - c).max(axis=2) < 0.04)
            left = view.around(boxes[side], front, 0.004) & still & was
            # single soft pixels along an edge are not counted
            left &= np.roll(left, 1, 1) | np.roll(left, -1, 1) | np.roll(left, 1, 0) | np.roll(left, -1, 0)
            peek += int(left.sum())
        angles.append({"name": name, "yaw": yaw, "pitch": pitch, "open_changed": int(opened.sum()), "peek": peek})
    report = {"schema": "bfs.lid-check.v1", "blend": str(opts["blend"]), "type": "mesh" if measured else "bone",
              "states": states, "size": size, "angles": angles}
    report["verdict"] = lids.judge(report)
    (out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_LID_CHECK", json.dumps(report["verdict"]))


if __name__ == "__main__":
    main()
