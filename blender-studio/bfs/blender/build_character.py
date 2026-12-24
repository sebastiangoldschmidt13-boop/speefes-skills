"""Build one base character headless and save it to the library.

blender -b --factory-startup --python build_character.py -- --kind {blocky,r15,stylized}
        [--out <file.blend>] [--preview <file.png>] [--report <file.json>] [--no-preview]
        [--jaw-style {strip,hinged,rear}] [--face-rig]

--face-rig (blocky + strip only; off by default, so every older build is unchanged)
  Adds four bones on the head and four rigid blocks on the one skinned mesh (maths and constants in bfs/face.py):
    eye_L, eye_R  a dark eye block each, lowered to z 28.4..29.8 units so the whole eye sits on the skin (v003 had them
                  at 29.4..30.8, the top of each overlapping the hair box). The bone pivots 0.15 m behind the face and
                  points forward, so a small yaw or pitch slides the block along the face.
    lid_L, lid_R  a skin-coloured lid block each, built THIN just above the eye (the eye is open at rest). The bone head
                  is the top edge of the lid; scaling the bone along its length (bfs.face.lid_bone_scale) grows the lid
                  downward over the eye.
  The `blink` shape key is NOT made in this mode (the lids close the eyes); the mouth strip and `mouth_open` are as in v003.
  Armature custom properties record the numbers apply_face.py needs (bfs_face_rig and bfs_face_*).

--parts (blocky + strip + --face-rig only; off by default, so every older build is unchanged)
  Adds rigid add-ons. Each one is a box (or three boxes) on ONE bone, so it moves with that bone and no joint is deformed:
    face_deco (a bone on the head, NOT in the head vertex group, so apply_face measures the skull alone): a nose block,
              an ear block each side, an eyebrow bar above each eye, and glasses (a frame round each eye and a bridge).
    hair_tuft (a bone on the head): a tuft on the top front. It is the one part that moves by a spring (bfs/physics.py).
    hand.L / hand.R: three block fingers carrying on from the hand's tip. No thumb yet.
    hips: a belt. chest: a backpack on the back.
  Every size and place is a house choice, to be judged by eye.

Without --out the next free name comes from bfs.naming (never an existing file). Every write goes
through bfs.saveguard: library and projects only, never over an existing file.

--jaw-style (blocky and r15 only; the stylized mannequin has its own jaw)
  strip   (default for blocky; blocky only) the head is ONE box, with no jaw block and no seam. The mouth is a dark
          strip on the front face of the head, driven by a `mouth_open` shape key: value 0 is a thin closed line, value 1
          lowers the strip's bottom edge to the open height, the top edge stays fixed to the face (the same as scaling the
          strip's height about its top edge). Heights are bfs.curves.MOUTH_CLOSED_H_M and MOUTH_OPEN_H_M (house choice).
          The `jaw` bone is kept for compatibility (same place as in `hinged`) but no vertex is weighted to it.
  hinged  (default for r15) the jaw bone starts on the TOP face of the jaw block, at mid depth, and runs forward to the chin;
          a dark "mouth interior" block sits inside the jaw volume on the head bone, so an open mouth shows a dark
          interior and not a hole to the background.
  rear    what CHR-001 v001 was built with: the hinge 0.054 m in front of the back face and 0.056 m under the top
          face of the jaw block, no interior. At 21 degrees the chin end dropped 0.148 m and the head showed a gap.

blocky    Minecraft-style boxes, 32 units of 0.05625 m = 1.8 m tall.
r15       Roblox-proportion approximation: part sizes in studs (0.28 m) following the R15 joint layout
          (LowerTorso, UpperTorso, Head, arms in three parts, legs in three parts). Not a Roblox asset.
stylized  A human mannequin. Skeleton positions come from Rigify's human metarig when the bundled
          add-on can make it in this Blender; otherwise from a built-in copy of the same positions.
"""

import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import bpy  # noqa: E402
from mathutils import Vector  # noqa: E402

import charlib as cl  # noqa: E402
from bfs import curves, face, naming, paths, saveguard  # noqa: E402

SLUGS = {"blocky": "blocky-base", "r15": "r15-base", "stylized": "stylized-base"}
JAW_STYLES = ("hinged", "rear", "strip")
DEFAULT_JAW_STYLE = {"blocky": "strip", "r15": "hinged", "stylized": "hinged"}   # stylized ignores it
# hinged jaw: the interior block is a little narrower than the head so it never touches the head's outer faces,
# it is as tall as this share of the jaw block, and it reaches this share of the jaw height up into the skull
# (inside it, hidden) so no face of it lies in the same plane as the skull's bottom face.
MOUTH_INSET = 0.03
MOUTH_DEPTH_FRAC = 0.4
MOUTH_INTO_SKULL_FRAC = 0.05
A = math.radians(cl.A_POSE_DEG)
ARM_DIR_L = Vector((math.sin(A), 0.0, -math.cos(A)))   # left arm hangs toward +X and down
ARM_DIR_R = Vector((-math.sin(A), 0.0, -math.cos(A)))


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    opts = {"kind": None, "out": None, "preview": None, "report": None, "no_preview": False, "jaw_style": None,
            "face_rig": False, "parts": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--no-preview":
            opts["no_preview"] = True
        elif a == "--face-rig":
            opts["face_rig"] = True
        elif a == "--parts":
            opts["parts"] = True
        elif a in ("--kind", "--out", "--preview", "--report", "--jaw-style"):
            i += 1
            opts[a[2:].replace("-", "_")] = argv[i]
        else:
            raise SystemExit(f"unknown argument {a}")
        i += 1
    if opts["kind"] not in SLUGS:
        raise SystemExit("--kind must be one of blocky, r15, stylized")
    if opts["jaw_style"] is None:
        opts["jaw_style"] = DEFAULT_JAW_STYLE[opts["kind"]]
    if opts["jaw_style"] not in JAW_STYLES:
        raise SystemExit("--jaw-style must be one of " + ", ".join(JAW_STYLES))
    if opts["jaw_style"] == "strip" and opts["kind"] != "blocky":
        raise SystemExit("--jaw-style strip is for the blocky base only (r15 and stylized keep their jaw bone)")
    if opts["face_rig"] and not (opts["kind"] == "blocky" and opts["jaw_style"] == "strip"):
        raise SystemExit("--face-rig is for the blocky base with --jaw-style strip only")
    if opts["parts"] and not opts["face_rig"]:
        raise SystemExit("--parts needs --face-rig (the glasses and brows sit on the face rig's layout)")
    return opts


# ---- boxy humanoids (blocky and r15) ----------------------------------------------------------

BOXY = {
    "blocky": dict(
        k=1.8 / 32.0,
        hips_z=12.0, hips_h=4.0, spine_h=4.0, chest_h=4.0, chest_mesh_from_spine=False,
        neck_h=1.0, head_h=7.0, jaw_h=4.0, hair_h=2.0,
        body_w=8.0, body_d=4.0, head_w=8.0, head_d=8.0,
        arm_x=6.0, arm_z=22.0, arm_segs=(5.0, 5.0, 2.0), limb_w=4.0, limb_d=4.0,
        leg_x=2.0, leg_segs=(5.0, 5.0, 2.0), foot_fwd=4.0,
        colours=dict(skin=(0.86, 0.63, 0.5, 1), shirt=(0.1, 0.55, 0.62, 1), pants=(0.2, 0.22, 0.55, 1),
                     shoe=(0.2, 0.2, 0.22, 1), hair=(0.25, 0.15, 0.08, 1), dark=(0.04, 0.03, 0.03, 1),
                     pack=(0.5, 0.26, 0.12, 1)),
        eye=(1.4, 1.4), eye_x=2.0,
    ),
    "r15": dict(
        k=0.28,
        hips_z=2.0, hips_h=0.4, spine_h=0.2, chest_h=1.3, chest_mesh_from_spine=True,
        neck_h=0.1, head_h=1.0, jaw_h=0.3, hair_h=0.0,
        body_w=2.0, body_d=1.0, head_w=1.2, head_d=1.1,
        arm_x=1.5, arm_z=3.8, arm_segs=(0.9, 0.8, 0.3), limb_w=1.0, limb_d=1.0,
        leg_x=0.5, leg_segs=(0.8, 0.9, 0.3), foot_fwd=0.5,
        colours=dict(skin=(0.97, 0.78, 0.25, 1), shirt=(0.1, 0.35, 0.8, 1), pants=(0.2, 0.6, 0.25, 1),
                     shoe=(0.15, 0.15, 0.18, 1), hair=(0.1, 0.1, 0.1, 1), dark=(0.04, 0.03, 0.03, 1)),
        eye=(0.14, 0.18), eye_x=0.3,
    ),
}


PARTS_BONES = ("face_deco", "hair_tuft")          # --parts: rigid add-on bones, both children of the head
PARTS_PARENT = {"face_deco": "head", "hair_tuft": "head"}


def bone_lists(face_rig=False, parts=False):
    """(bone order, parent map) for the armature, vertex groups and Builder. The face rig appends its four bones; the
    parts add their two."""
    order, parent = cl.BONE_ORDER, cl.PARENT
    if face_rig:
        order, parent = order + list(face.FACE_BONES), {**parent, **face.FACE_PARENT}
    if parts:
        order, parent = order + list(PARTS_BONES), {**parent, **PARTS_PARENT}
    return order, parent


def add_fingers(b, bone, tip, direction, k, mat):
    """Three block fingers that carry on from the hand's tip, spread across the hand's depth. No thumb yet (house choice)."""
    for dy in (-1.0, 0.0, 1.0):
        p0 = tip + Vector((0.0, dy * k, 0.0))
        p1 = p0 + direction * (2.0 * k)
        b.box(bone, p0, p1, 1.0 * k, 1.0 * k, mat)


def add_parts(b, bones, s, k, col, base, head1, hips1, spine1, chest1):
    """Rigid add-ons for the blocky base (--parts). Units are 0.05625 m (k). The face is at y = -4 units (the character
    faces -Y, its back is +Y). Each add-on is one or more boxes on ONE bone, so it moves with that bone."""
    fy = -(s["head_d"] / 2.0) * k                  # the face plane (eyes sit 5 mm in front of it)
    head_mid = (base + head1) / 2.0 * k
    bones["face_deco"] = (Vector((0.0, 0.0, head_mid)), Vector((0.0, 0.0, head_mid + 0.5 * k)))
    tuft_y = fy + 0.6 * k
    bones["hair_tuft"] = (Vector((0.0, tuft_y, head1 * k)), Vector((0.0, tuft_y, (head1 + 0.9) * k)))

    def vertical(bone, x, yc, z0, z1, w, d, mat):          # a box standing along Z: w across X, d across Y
        return b.box(bone, Vector((x, yc, z0)), Vector((x, yc, z1)), w, d, mat)

    def horizontal(bone, x0, x1, yc, z, thick, d, mat):    # a box along X: thick up Z, d across Y
        return b.box(bone, Vector((x0, yc, z)), Vector((x1, yc, z)), thick, d, mat)

    # nose: a block on the face between the eyes and the mouth, 3 cm proud
    vertical("face_deco", 0.0, fy - 0.015, 26.9 * k, 28.2 * k, 1.4 * k, 0.03, col["skin"])
    for sx in (1, -1):
        # ears: one block each side of the skull, flush with the side
        vertical("face_deco", sx * 4.5 * k, 0.0, 26.8 * k, 29.4 * k, 1.0 * k, 2.0 * k, col["skin"])
        # eyebrow: a dark bar just above the lid, 2 cm proud, over the hair line
        vertical("face_deco", sx * 2.0 * k, fy - 0.01, 29.95 * k, 30.45 * k, 1.6 * k, 0.02, col["dark"])
        # glasses: a thin frame round the eye (2 cm proud of the face) with a bar at each side
        gy, gd, bar = fy - 0.027, 0.014, 0.2 * k
        xc = sx * 2.0 * k
        for side in (-1, 1):
            vertical("face_deco", xc + side * 1.0 * k, gy, 28.1 * k, 30.0 * k, bar, gd, col["dark"])
        horizontal("face_deco", xc - 1.1 * k, xc + 1.1 * k, gy, 29.9 * k, bar, gd, col["dark"])   # top
        horizontal("face_deco", xc - 1.1 * k, xc + 1.1 * k, gy, 28.2 * k, bar, gd, col["dark"])   # bottom
    horizontal("face_deco", -0.9 * k, 0.9 * k, fy - 0.027, 29.0 * k, 0.2 * k, 0.014, col["dark"])  # bridge
    # hair tuft: on the top front of the head, the one part with a spring (bfs/physics.py)
    vertical("hair_tuft", 0.0, tuft_y, head1 * k, (head1 + 0.9) * k, 2.0 * k, 1.2 * k, col["hair"])
    # belt on the hips, a touch wider than the hips
    vertical("hips", 0.0, 0.0, (hips1 - 0.5) * k, hips1 * k, (s["body_w"] + 0.1) * k, (s["body_d"] + 0.1) * k, col["dark"])
    # backpack on the back of the chest, 4 cm off the back
    vertical("chest", 0.0, s["body_d"] / 2.0 * k + 0.04, (spine1 + 0.5) * k, (chest1 - 0.5) * k,
             6.0 * k, 0.08, col["pack"])


def build_boxy(kind, jaw_style="hinged", face_rig=False, parts=False):
    s = BOXY[kind]
    k = s["k"]
    order, _ = bone_lists(face_rig, parts)
    b = cl.Builder(order)
    b.face_info = None
    col = {n: b.material(n, c) for n, c in s["colours"].items()}
    blocky = kind == "blocky"

    def P(x, y, z):
        return Vector((x * k, y * k, z * k))

    hips0 = s["hips_z"]
    hips1 = hips0 + s["hips_h"]
    spine1 = hips1 + s["spine_h"]
    chest1 = spine1 + s["chest_h"]
    neck1 = chest1 + s["neck_h"]
    head1 = neck1 + s["head_h"]
    # blocky: the head box sits on the body (z 24..32) and the neck bone is hidden inside it;
    # r15: the UpperTorso runs up to the neck joint and the head part sits on top of it.
    torso_top = chest1 if blocky else neck1
    base = chest1 if blocky else neck1
    jaw_top = base + s["jaw_h"]

    bones = {}
    bones["root"] = (P(0, 0, 0), P(0, -s["body_w"] * 0.8, 0))
    bones["hips"] = (P(0, 0, hips0), P(0, 0, hips1))
    bones["spine"] = (P(0, 0, hips1), P(0, 0, spine1))
    bones["chest"] = (P(0, 0, spine1), P(0, 0, chest1))
    bones["neck"] = (P(0, 0, chest1), P(0, 0, neck1))
    bones["head"] = (P(0, 0, neck1), P(0, 0, head1))
    if jaw_style in ("hinged", "strip"):
        # (strip: the bone is only kept for compatibility, no vertex is weighted to it, the same place is used)
        # hinge on the top face of the jaw block at mid depth: the chin end swings down, the back end swings up
        # into the skull, where it is hidden. The arc is short (half the head depth), so the gap stays small.
        bones["jaw"] = (P(0, 0, jaw_top), P(0, -s["head_d"] * 0.4, jaw_top))
    else:
        hinge_z = base + s["jaw_h"] * 0.75
        bones["jaw"] = (P(0, s["head_d"] * 0.38, hinge_z), P(0, -s["head_d"] * 0.4, hinge_z))

    # torso
    bw, bd = s["body_w"] * k, s["body_d"] * k
    b.box("hips", P(0, 0, hips0), P(0, 0, hips1), bw, bd, col["pants"])
    if blocky:
        b.box("spine", P(0, 0, hips1), P(0, 0, spine1), bw, bd, col["shirt"])
        b.box("chest", P(0, 0, spine1), P(0, 0, torso_top), bw, bd, col["shirt"])
    else:
        # R15: the Waist joint is the spine bone; UpperTorso is one part on the chest bone
        b.box("chest", P(0, 0, hips1), P(0, 0, torso_top), bw, bd, col["shirt"])

    # head: skull (with hair on the blocky one), jaw, eyes, mouth.
    # strip: ONE head box from the chin to the hair line, no jaw block (the mouth is a strip on its front face)
    hw, hd = s["head_w"] * k, s["head_d"] * k
    head_bottom = base if jaw_style == "strip" else jaw_top
    if s["hair_h"] > 0:
        b.box("head", P(0, 0, head_bottom), P(0, 0, head1 - s["hair_h"]), hw, hd, col["skin"])
        b.box("head", P(0, 0, head1 - s["hair_h"]), P(0, 0, head1), hw, hd, col["hair"])
    else:
        b.box("head", P(0, 0, head_bottom), P(0, 0, head1), hw, hd, col["skin"])
    if jaw_style != "strip":
        b.box("jaw", P(0, 0, base), P(0, 0, jaw_top), hw, hd, col["skin"])
    if jaw_style == "hinged":
        # mouth interior: on the HEAD bone, so it stays when the jaw drops and fills the wedge that opens
        cav_w, cav_d = hw * (1.0 - 2 * MOUTH_INSET), hd * (1.0 - 2 * MOUTH_INSET)
        b.box("head", P(0, 0, jaw_top - s["jaw_h"] * MOUTH_DEPTH_FRAC),
              P(0, 0, jaw_top + s["jaw_h"] * MOUTH_INTO_SKULL_FRAC), cav_w, cav_d, col["dark"])
    skull_h = head1 - jaw_top
    ew, eh = s["eye"]
    eye_z = jaw_top + skull_h * (0.35 if blocky else 0.4)
    fy = -(s["head_d"] / 2.0 + 0.02) * k
    if face_rig:
        # two separate eye blocks, each on its own bone, and a thin lid block above each (open at rest). All metres.
        eye_w, eye_h = ew * k, eh * k
        z0 = face.EYE_Z_UNITS * k
        z1 = z0 + eye_h
        zc = (z0 + z1) / 2.0
        y_f = -(s["head_d"] / 2.0) * k                                   # the face plane
        eye_yc = y_f - (face.EYE_PROUD_M - face.EYE_BACK_M) / 2.0
        eye_d = face.EYE_PROUD_M + face.EYE_BACK_M
        lid_top = z1 + face.LID_REST_GAP_M + face.LID_THIN_H_M
        lid_yc = y_f - (face.LID_PROUD_M - face.LID_BACK_M) / 2.0
        lid_d = face.LID_PROUD_M + face.LID_BACK_M
        lid_w = eye_w + 2.0 * face.LID_SIDE_M
        hair_line = (head1 - s["hair_h"]) * k
        if z1 + face.LID_REST_GAP_M + face.LID_THIN_H_M > hair_line + 1e-6:
            raise SystemExit("face rig: the rest lid would reach into the hair box; lower EYE_Z_UNITS")
        for side, sx in (("L", 1), ("R", -1)):
            x = sx * s["eye_x"] * k
            b.box(f"eye_{side}", Vector((x, eye_yc, z0)), Vector((x, eye_yc, z1)), eye_w, eye_d, col["dark"])
            b.box(f"lid_{side}", Vector((x, lid_yc, lid_top - face.LID_THIN_H_M)), Vector((x, lid_yc, lid_top)),
                  lid_w, lid_d, col["skin"])
            bones[f"eye_{side}"] = (Vector((x, y_f + face.EYE_PIVOT_DEPTH_M, zc)), Vector((x, y_f, zc)))
            bones[f"lid_{side}"] = (Vector((x, lid_yc, lid_top)), Vector((x, lid_yc, lid_top - face.LID_THIN_H_M)))
        b.face_info = {"eye_w_m": eye_w, "eye_h_m": eye_h, "eye_z0_m": z0, "face_plane_y_m": y_f,
                       "lid_closed_scale": face.lid_closed_scale(eye_h), "lid_top_m": lid_top, "hair_line_m": hair_line}
    else:
        for sx in (1, -1):
            v = b.box("head", P(sx * s["eye_x"], 0, eye_z), P(sx * s["eye_x"], 0, eye_z + eh), ew * k, 0.08 * k, col["dark"])
            for vert in v:
                vert.co.y += fy
            b.mark_eye(v)
    mouth_z = base + s["jaw_h"] * 0.5
    if jaw_style == "strip":
        # top edge fixed at the same height the old closed mouth ended at; the strip is built CLOSED (thin line) and the
        # mouth_open shape key lowers its bottom edge. It lies on the HEAD bone, so nothing about it can split the head.
        top_m = (mouth_z + eh * 0.4) * k
        closed, opened = curves.MOUTH_CLOSED_H_M, curves.MOUTH_OPEN_H_M
        mv = b.box("head", Vector((0, 0, top_m - closed)), Vector((0, 0, top_m)), s["head_w"] * 0.4 * k, 0.08 * k, col["dark"])
        for vert in mv:
            vert.co.y += fy
        b.mark_mouth_strip(mv, opened - closed)
    else:
        mv = b.box("jaw", P(0, 0, mouth_z), P(0, 0, mouth_z + eh * 0.4), s["head_w"] * 0.4 * k, 0.08 * k, col["dark"])
        for vert in mv:
            vert.co.y += fy

    if parts:
        add_parts(b, bones, s, k, col, base, head1, hips1, spine1, chest1)

    # arms in the A-pose: upper arm, forearm, hand, each a box continuing the same line
    for side, sign, direction in (("L", 1, ARM_DIR_L), ("R", -1, ARM_DIR_R)):
        pivot = P(sign * s["arm_x"], 0, s["arm_z"])
        bones["shoulder." + side] = (P(sign * s["body_w"] / 4.0, 0, s["arm_z"]), pivot)
        pos = pivot
        for name, length, mat in zip(("upper_arm", "forearm", "hand"), s["arm_segs"], (col["shirt"], col["skin"], col["skin"])):
            end = pos + direction * (length * k)
            bones[f"{name}.{side}"] = (pos.copy(), end.copy())
            b.box(f"{name}.{side}", pos, end, s["limb_w"] * k, s["limb_d"] * k, mat)
            if parts and name == "hand":
                add_fingers(b, f"hand.{side}", end, direction, k, col["skin"])
            pos = end

    # legs: thigh, shin, foot (the foot bone points forward, its box is the bottom of the leg)
    for side, sign in (("L", 1), ("R", -1)):
        x = sign * s["leg_x"]
        z = hips0
        pts = []
        for length in s["leg_segs"]:
            pts.append((P(x, 0, z), P(x, 0, z - length)))
            z -= length
        (t0, t1), (s0, s1), (f0, f1) = pts
        bones["thigh." + side] = (t0, t1)
        bones["shin." + side] = (s0, s1)
        bones["foot." + side] = (f0, P(x, -s["foot_fwd"], 0.3 * s["leg_segs"][2]))
        b.box("thigh." + side, t0, t1, s["limb_w"] * k, s["limb_d"] * k, col["pants"])
        b.box("shin." + side, s0, s1, s["limb_w"] * k, s["limb_d"] * k, col["pants"])
        b.box("foot." + side, f0, f1, s["limb_w"] * k, s["limb_d"] * k, col["shoe"])
    return b, bones


# ---- stylized mannequin -----------------------------------------------------------------------

# Rigify human metarig positions (metres, 1.98 m tall), used when the add-on cannot make the metarig.
METARIG_FALLBACK = {
    "spine": ((0, 0.055, 1.01), (0, 0.017, 1.157)),
    "spine.001": ((0, 0.017, 1.157), (0, 0, 1.293)),
    "spine.002": ((0, 0, 1.293), (0, 0.006, 1.466)),
    "spine.003": ((0, 0.006, 1.466), (0, 0.011, 1.658)),
    "spine.004": ((0, 0.011, 1.658), (0, -0.013, 1.72)),
    "spine.005": ((0, -0.013, 1.72), (0, -0.025, 1.781)),
    "spine.006": ((0, -0.025, 1.781), (0, -0.025, 1.98)),
    "shoulder.L": ((0.018, -0.068, 1.605), (0.169, 0.021, 1.605)),
    "upper_arm.L": ((0.195, 0.027, 1.585), (0.442, 0.089, 1.449)),
    "forearm.L": ((0.442, 0.089, 1.449), (0.659, 0.049, 1.306)),
    "hand.L": ((0.659, 0.049, 1.306), (0.723, 0.041, 1.258)),
    "thigh.L": ((0.098, 0.012, 1.072), (0.098, -0.029, 0.537)),
    "shin.L": ((0.098, -0.029, 0.537), (0.098, 0.016, 0.085)),
    "foot.L": ((0.098, 0.016, 0.085), (0.098, -0.093, 0.017)),
    "toe.L": ((0.098, -0.093, 0.017), (0.098, -0.161, 0.017)),
}


def read_rigify_metarig():
    """Try Rigify's human metarig. Returns ({bone: (head, tail)}, 'rigify metarig') or (None, reason)."""
    try:
        import rigify
    except Exception as exc:  # noqa: BLE001
        return None, f"rigify not importable: {exc!r}"
    try:
        rigify.register()          # raises a KeyError about add-on preferences in --factory-startup, harmless
    except Exception:  # noqa: BLE001
        pass
    before = set(bpy.data.objects.keys())
    try:
        bpy.ops.object.armature_human_metarig_add()
    except Exception as exc:  # noqa: BLE001
        return None, f"metarig operator unavailable: {exc!r}"
    new = [o for o in bpy.data.objects if o.name not in before and o.type == "ARMATURE"]
    if not new:
        return None, "metarig operator made no armature"
    obj = new[0]
    out = {}
    for name in METARIG_FALLBACK:
        bone = obj.data.bones.get(name)
        if bone is None:
            bpy.data.objects.remove(obj)
            return None, f"metarig lacks bone {name}"
        out[name] = (tuple(bone.head_local), tuple(bone.tail_local))
    arm_data = obj.data
    bpy.data.objects.remove(obj)
    bpy.data.armatures.remove(arm_data)
    return out, "rigify metarig"


def a_pose_arm(points, pivot, target_deg=cl.A_POSE_DEG, sign=1.0):
    """Rotate arm chain points about the pivot in the XZ plane so the upper arm hangs target_deg from vertical."""
    import math as m
    first = points[0]
    dx, dz = (first.x - pivot.x) * sign, first.z - pivot.z
    cur = m.atan2(-dz, dx)                       # radians below horizontal
    want = m.radians(90.0 - target_deg)          # 45 from vertical == 45 below horizontal
    delta = want - cur
    out = []
    for p in points:
        x, z = (p.x - pivot.x) * sign, p.z - pivot.z
        r = m.hypot(x, z)
        ang = m.atan2(-z, x) + delta
        out.append(Vector((pivot.x + sign * r * m.cos(ang), p.y, pivot.z - r * m.sin(ang))))
    return out


def build_stylized():
    meta, source = read_rigify_metarig()
    if meta is None:
        print("STYLIZED rigify unavailable:", source, "-> built-in copy of the metarig positions")
        meta, source = METARIG_FALLBACK, "built-in copy of the Rigify metarig positions (hand-built armature)"
    S = 1.75 / 1.98     # metarig is 1.98 m tall; this human is 1.75 m

    def pt(name, i):
        return Vector(meta[name][i]) * S

    bones = {}
    bones["root"] = (Vector((0, 0, 0)), Vector((0, -0.18, 0)))
    bones["hips"] = (pt("spine", 0), pt("spine", 1))
    bones["spine"] = (pt("spine.001", 0), pt("spine.001", 1))
    bones["chest"] = (pt("spine.002", 0), pt("spine.003", 1))
    bones["neck"] = (pt("spine.004", 0), pt("spine.005", 1))
    bones["head"] = (pt("spine.006", 0), pt("spine.006", 1))
    head_mid = (bones["head"][0] + bones["head"][1]) / 2
    # the jaw hinge: low and slightly forward of the middle of the head, the bone runs to the chin
    bones["jaw"] = (Vector((0, 0.005, bones["head"][0].z + 0.03)), Vector((0, -0.085, bones["head"][0].z + 0.012)))
    for side, sign in (("L", 1.0), ("R", -1.0)):
        def sx(v, sign=sign):
            return Vector((v.x * sign, v.y, v.z))
        sh0, sh1 = pt("shoulder.L", 0), pt("shoulder.L", 1)
        ua0, ua1 = pt("upper_arm.L", 0), pt("upper_arm.L", 1)
        fa1 = pt("forearm.L", 1)
        h1 = pt("hand.L", 1)
        ua0n, ua1n, fa1n, h1n = a_pose_arm([ua0, ua1, fa1, h1], ua0)
        bones["shoulder." + side] = (sx(sh0), sx(sh1))
        bones["upper_arm." + side] = (sx(ua0n), sx(ua1n))
        bones["forearm." + side] = (sx(ua1n), sx(fa1n))
        bones["hand." + side] = (sx(fa1n), sx(h1n))
        bones["thigh." + side] = (sx(pt("thigh.L", 0)), sx(pt("thigh.L", 1)))
        bones["shin." + side] = (sx(pt("shin.L", 0)), sx(pt("shin.L", 1)))
        bones["foot." + side] = (sx(pt("foot.L", 0)), sx(pt("toe.L", 1)))

    b = cl.Builder(cl.BONE_ORDER)
    clay = b.material("clay", (0.6, 0.47, 0.4, 1))
    joint = b.material("joint", (0.42, 0.33, 0.29, 1))
    dark = b.material("dark", (0.05, 0.04, 0.04, 1))

    def lerp(p, q, t):
        return p + (q - p) * t

    h0, h1 = bones["hips"]
    b.ellipsoid("hips", lerp(h0, h1, 0.45), (0.155, 0.105, 0.105), clay)
    b.segment("spine", bones["spine"][0], bones["spine"][1], 0.115, 0.12, clay, sx=1.25, sy=0.85)
    c0, c1 = bones["chest"]
    b.segment("chest", c0, c1, 0.12, 0.14, clay, sx=1.3, sy=0.85)
    b.ellipsoid("chest", Vector((0, c1.y, c1.z - 0.045)), (0.19, 0.1, 0.07), clay)
    b.segment("neck", bones["neck"][0] - Vector((0, 0, 0.01)), bones["neck"][1] + Vector((0, 0, 0.02)), 0.048, 0.042, clay)
    b.ellipsoid("head", lerp(bones["head"][0], bones["head"][1], 0.6), (0.085, 0.1, 0.105), clay, 16, 10)
    jh = bones["jaw"][0]
    jaw_c = Vector((0, jh.y - 0.04, jh.z - 0.012))
    b.ellipsoid("jaw", jaw_c, (0.055, 0.06, 0.028), clay)
    b.ellipsoid("jaw", Vector((0, jaw_c.y - 0.052, jaw_c.z + 0.012)), (0.022, 0.006, 0.004), dark)
    eye_z = lerp(bones["head"][0], bones["head"][1], 0.66).z
    for sx_ in (1, -1):
        v = b.ellipsoid("head", Vector((sx_ * 0.032, -0.091, eye_z)), (0.012, 0.008, 0.015), dark, 8, 6)
        b.mark_eye(v)
    for side in ("L", "R"):
        u0, u1 = bones["upper_arm." + side]
        f0, f1 = bones["forearm." + side]
        w0, w1 = bones["hand." + side]
        b.ball("upper_arm." + side, u0, 0.056, joint)
        b.segment("upper_arm." + side, u0, u1, 0.05, 0.04, clay)
        b.ball("forearm." + side, f0, 0.04, joint)
        b.segment("forearm." + side, f0, f1, 0.04, 0.03, clay)
        b.segment("hand." + side, w0, w1, 0.032, 0.02, clay, sx=1.25, sy=0.7)
        t0, t1 = bones["thigh." + side]
        s0, s1 = bones["shin." + side]
        fo0, fo1 = bones["foot." + side]
        b.ball("thigh." + side, t0, 0.075, joint)
        b.segment("thigh." + side, t0, t1, 0.085, 0.062, clay)
        b.ball("shin." + side, s0, 0.06, joint)
        b.segment("shin." + side, s0, s1, 0.058, 0.038, clay)
        b.ball("foot." + side, fo0, 0.042, joint)
        b.segment("foot." + side, fo0, fo1, 0.042, 0.028, clay)
    return b, bones, source


# ---- main -------------------------------------------------------------------------------------

def main():
    opts = parse_args()
    kind = opts["kind"]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene

    slug = SLUGS[kind]
    chars = paths.characters_dir()
    if opts["out"]:
        out = Path(opts["out"])
        info = naming.classify(out.name, "character-file")
        if not info or not info["ok"]:
            raise SystemExit(f"--out is not a valid character file name: {out.name}")
        number = int(info["fields"]["number"])
        version = int(info["fields"]["version"])
    else:
        number, version, fname = naming.next_character(chars, slug)
        out = chars / fname
    char_id = naming.character_id(number)
    preview = Path(opts["preview"]) if opts["preview"] else paths.previews_dir() / (out.stem + ".png")
    report_path = Path(opts["report"]) if opts["report"] else paths.logs_dir() / f"{out.stem}.report.json"

    # refuse early, before building anything, if the target is not writable
    saveguard.check_write_path(out)
    if not opts["no_preview"]:
        saveguard.check_write_path(preview)
    saveguard.check_write_path(report_path)

    rig_source = "hand-built armature"
    if kind == "stylized":
        builder, bones, rig_source = build_stylized()
    else:
        builder, bones = build_boxy(kind, opts["jaw_style"], opts["face_rig"], opts["parts"])
    dz = -builder.min_z()
    builder.shift(dz)

    coll = bpy.data.collections.new(char_id)
    scene.collection.children.link(coll)
    order, parent = bone_lists(opts["face_rig"], opts["parts"])
    arm_obj = cl.make_armature(char_id, bones, dz, coll, order, parent)
    mesh_obj, tris = cl.make_mesh_object(char_id, builder, arm_obj, coll, order)
    stats = cl.mesh_stats(mesh_obj)
    height = stats["height_m"]
    action = cl.make_walk(arm_obj, char_id, height)

    arm_obj["bfs_character"] = char_id
    arm_obj["bfs_kind"] = kind
    arm_obj["bfs_slug"] = slug
    arm_obj["bfs_height_m"] = height
    arm_obj["bfs_pose"] = "A-pose (rest), walk cycle 48 frames at 24 fps"
    arm_obj["bfs_licence"] = "self-made, procedural, no third-party assets"
    if kind != "stylized":
        arm_obj["bfs_jaw_style"] = opts["jaw_style"]
    if kind == "r15":
        arm_obj["bfs_note"] = "Roblox-proportion approximation built here, not a Roblox asset"
    strip = opts["jaw_style"] == "strip" and kind == "blocky"
    if strip:
        arm_obj["bfs_mouth_driver"] = "shape key mouth_open on the head mesh (strip on the front face, top edge fixed)"
        arm_obj["bfs_mouth_closed_h_m"] = curves.MOUTH_CLOSED_H_M
        arm_obj["bfs_mouth_open_h_m"] = curves.MOUTH_OPEN_H_M
        arm_obj["bfs_mouth_note"] = "strip heights are a house choice (bfs.curves), to be judged by eye"
    if opts["parts"]:
        arm_obj["bfs_parts"] = ",".join(PARTS_BONES)
        arm_obj["bfs_parts_note"] = ("rigid add-ons on one bone each (nose, ears, brows, glasses on face_deco; a hair tuft "
                                     "on hair_tuft, the one spring; fingers; belt; backpack). House choices, to be judged by eye")
    face_rig = None
    if opts["face_rig"]:
        fi = builder.face_info
        arm_obj["bfs_face_rig"] = ",".join(face.FACE_BONES)
        arm_obj["bfs_face_note"] = ("eye_L/eye_R slide a dark eye block along the face (pivot behind the face); lid_L/lid_R "
                                    "are thin skin blocks above the eyes, scaled along the bone to close them. House "
                                    "choices, to be judged by eye (bfs.face)")
        arm_obj["bfs_eye_pivot_depth_m"] = face.EYE_PIVOT_DEPTH_M
        arm_obj["bfs_lid_closed_scale"] = fi["lid_closed_scale"]
        arm_obj["bfs_face_plane_y_m"] = fi["face_plane_y_m"]
        arm_obj["bfs_eye_h_m"] = fi["eye_h_m"]
        face_rig = {"bones": list(face.FACE_BONES), "eye_pivot_depth_m": face.EYE_PIVOT_DEPTH_M,
                    "eye_w_m": round(fi["eye_w_m"], 5), "eye_h_m": round(fi["eye_h_m"], 5),
                    "eye_z_units": face.EYE_Z_UNITS, "eye_z_bottom_m": round(fi["eye_z0_m"] + dz, 5),
                    "hair_line_m": round(fi["hair_line_m"] + dz, 5), "lid_top_rest_m": round(fi["lid_top_m"] + dz, 5),
                    "lid_thin_h_m": face.LID_THIN_H_M, "lid_closed_scale": round(fi["lid_closed_scale"], 4),
                    "face_plane_y_m": round(fi["face_plane_y_m"], 5), "blink_shape_key": False}
    jaw_group = mesh_obj.vertex_groups.get("jaw")
    jaw_verts = sum(1 for v in mesh_obj.data.vertices if jaw_group is not None
                    and any(g.group == jaw_group.index and g.weight > 0 for g in v.groups))

    bone_names = [b.name for b in arm_obj.data.bones]
    report = {
        "schema": "bfs.character-build.v1",
        "id": char_id, "kind": kind, "slug": slug, "version": version,
        "file": str(out), "preview": None if opts["no_preview"] else str(preview),
        "rig_source": rig_source,
        "bones": bone_names, "has_jaw": "jaw" in bone_names,
        "jaw_style": opts["jaw_style"] if kind != "stylized" else "stylized-own",
        "jaw_bone_head_tail_m": [[round(c, 4) for c in arm_obj.data.bones["jaw"].head_local],
                                 [round(c, 4) for c in arm_obj.data.bones["jaw"].tail_local]],
        "shape_keys": [k.name for k in mesh_obj.data.shape_keys.key_blocks] if mesh_obj.data.shape_keys else [],
        "walk_action": action.name, "walk_frames": 48, "fps": 24,
        "blender": bpy.app.version_string,
        "parts": builder.part_count,
        "jaw_weighted_vertices": jaw_verts,
        "mouth_strip": ({"driver": "shape key mouth_open", "closed_h_m": curves.MOUTH_CLOSED_H_M,
                         "open_h_m": curves.MOUTH_OPEN_H_M, "vertices": len(mesh_obj.get("bfs_mouth_strip_verts", [])),
                         "house_choice": True} if strip else None),
        "face_rig": face_rig,
        "add_ons": ({"bones": list(PARTS_BONES), "fingers_per_hand": 3, "thumb": False,
                     "parts": ["nose", "ears", "eyebrows", "glasses", "hair tuft", "fingers", "belt", "backpack"]}
                    if opts["parts"] else None),
        **stats,
    }
    report["triangles"] = tris

    saved = saveguard.safe_save_as(out)
    report["file_bytes"] = saved.stat().st_size

    # prove the animation chain: the skinned mesh must really move between frame 1 and the quarter cycle
    report["walk_max_vertex_shift_m"] = cl.walk_proof(mesh_obj, 13)
    report["walk_keyed_bones"] = cl.keyed_bones(action)
    cl.reset_pose(arm_obj)   # the preview shows the A-pose; the saved file already holds the walk

    engine = None
    if not opts["no_preview"]:
        engine = cl.render_preview(preview, height)
        report["preview_engine"] = engine
        if engine:
            report["preview_bytes"] = Path(preview).stat().st_size

    rp = saveguard.prepare_write(report_path)
    rp.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_CHARACTER_OK", json.dumps({k: report[k] for k in ("id", "kind", "height_m", "triangles", "file", "rig_source")}))


main()
