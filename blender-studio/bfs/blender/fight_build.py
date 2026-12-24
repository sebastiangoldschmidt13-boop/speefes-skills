"""Build (and optionally render) a fight remake scene from a bs.fightbake.v1 bake, on R15 or R6 block rigs.

blender -b --factory-startup --python bfs/blender/fight_build.py -- --bake DIR --rig r15 --out scene.blend
        [--render DIR] [--frames A-B] [--every K] [--frame-list f1,f2,..] [--res 1920x1080] [--samples 24] [--engine eevee|workbench] [--motion-blur 0.5] [--glare 0.4]

1 Blender unit = 1 Roblox stud. Actors are empty hierarchies (one empty per Roblox joint, world-aligned rest, so the
keyed local quaternion IS the Motor6D.Transform rotation) with block parts parented under them. Everything comes from
the bake, so the Roblox export (bfs.rbxscene) and this scene show the same motion.
"""

import json
import math
import os
import sys
from pathlib import Path

import bpy
from mathutils import Quaternion, Vector
import numpy as np

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from bfs import fightrig as FR  # noqa: E402

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []


def arg(name, default=None):
    if name in argv:
        i = argv.index(name)
        return argv[i + 1] if i + 1 < len(argv) else True
    return default


BAKE = Path(arg("--bake")).resolve()
RIG = arg("--rig", "r15")
OUT = str(Path(arg("--out")).resolve()) if arg("--out") else None
RENDER = str(Path(arg("--render")).resolve()) if arg("--render") else None
FRAMES = arg("--frames")
EVERY = int(arg("--every", 1))
RES = arg("--res", "1920x1080")
SAMPLES = int(arg("--samples", 24))
ENGINE = arg("--engine", "eevee")
OUTLINE_W = float(arg("--outline", 0.0))
MBLUR = float(arg("--motion-blur", 0.0))   # shutter in frames; 0 = off
GLARE = float(arg("--glare", 0.0))   # compositor bloom strength on highlights; 0 = off

meta = json.loads((BAKE / "bake.json").read_text(encoding="utf-8"))
Z = np.load(BAKE / "bake.npz")
N, FPS = meta["frames"], meta["fps"]
PARTS, ORDER, HRPZ = FR.RIGS[RIG]

# ------------------------------------------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scn = bpy.context.scene
scn.render.fps = FPS
scn.frame_start, scn.frame_end = 1, N
scn.unit_settings.system = "NONE"


def col_link(obj, coll=None):
    (coll or scn.collection).objects.link(obj)
    return obj


def new_coll(name):
    c = bpy.data.collections.new(name)
    scn.collection.children.link(c)
    return c


# ------------------------------------------------------------------------------------------------- materials
def principled(name, rgb, rough=0.55, metal=0.0, emit=None, emit_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit is not None:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = emit_strength
    return m


def actor_material(name, rgb):
    """Principled block colour, switched to flat black when scene['sil'] is 1 (silhouette shots)."""
    m = principled(name, rgb, rough=0.48)
    nt = m.node_tree
    out = next(n for n in nt.nodes if n.type == "OUTPUT_MATERIAL")
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_type = "VIEW_LAYER"
    attr.attribute_name = "sil"
    black = nt.nodes.new("ShaderNodeEmission")
    black.inputs["Color"].default_value = (0.004, 0.004, 0.006, 1)
    black.inputs["Strength"].default_value = 1.0
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(attr.outputs["Fac"], mix.inputs["Fac"])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[1])
    nt.links.new(black.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    return m


OUTLINE = principled("outline", (0, 0, 0))
OUTLINE.use_backface_culling = True
_ob = OUTLINE.node_tree
_e = _ob.nodes.new("ShaderNodeEmission")
_e.inputs["Color"].default_value = (0.01, 0.008, 0.008, 1)
_ob.links.new(_e.outputs["Emission"], next(n for n in _ob.nodes if n.type == "OUTPUT_MATERIAL").inputs["Surface"])


def fx_material():
    """One material for every effect: colour and alpha come from the object colour, strength from obj['emit']."""
    m = bpy.data.materials.new("fx_mat")
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    em_attr = nt.nodes.new("ShaderNodeAttribute")
    em_attr.attribute_type = "OBJECT"
    em_attr.attribute_name = "emit"
    em = nt.nodes.new("ShaderNodeEmission")
    diff = nt.nodes.new("ShaderNodeBsdfPrincipled")
    diff.inputs["Roughness"].default_value = 0.8
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    add = nt.nodes.new("ShaderNodeAddShader")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(info.outputs["Color"], em.inputs["Color"])
    nt.links.new(em_attr.outputs["Fac"], em.inputs["Strength"])
    nt.links.new(info.outputs["Color"], diff.inputs["Base Color"])
    nt.links.new(em.outputs["Emission"], add.inputs[0])
    nt.links.new(diff.outputs["BSDF"], add.inputs[1])
    nt.links.new(info.outputs["Alpha"], mix.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(add.outputs["Shader"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    try:
        m.surface_render_method = "BLENDED"
    except Exception:
        m.blend_method = "BLEND"
    return m


FXMAT = fx_material()

# ---- effect looks: one material per kind of effect, all reading colour/alpha from the object colour and
# strength from obj["emit"], so the bake drives them unchanged.


def _fx_base(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return m, nt


def _clock(nt):
    v = nt.nodes.new("ShaderNodeValue")
    v.outputs[0].default_value = 0.0
    nt_path = f'nodes["{v.name}"].outputs[0].default_value'
    FX_CLOCKS.append((nt, nt_path))
    return v


FX_CLOCKS = []


def energy_material(box=False):
    """Plasma look: 4D noise that boils every frame, a white-hot core facing the lens, soft edges that fade out.
    box=True (ribbons, smears): the core runs along the box's long object Z axis, measured across its width, because a
    flat face turned to the lens faces it everywhere and would be all core."""
    m, nt = _fx_base("fx_energy_box" if box else "fx_energy")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    ea = nt.nodes.new("ShaderNodeAttribute"); ea.attribute_type = "OBJECT"; ea.attribute_name = "emit"
    tc = nt.nodes.new("ShaderNodeTexCoord")
    clock = _clock(nt)
    w = nt.nodes.new("ShaderNodeMath"); w.operation = "MULTIPLY_ADD"; w.inputs[1].default_value = 2.5
    nt.links.new(clock.outputs[0], w.inputs[0]); nt.links.new(info.outputs["Random"], w.inputs[2])
    noise = nt.nodes.new("ShaderNodeTexNoise"); noise.noise_dimensions = "4D"
    noise.inputs["Scale"].default_value = 2.6; noise.inputs["Detail"].default_value = 6.0
    noise.inputs["Roughness"].default_value = 0.62
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"]); nt.links.new(w.outputs[0], noise.inputs["W"])
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = 0.32, 0.72
    nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
    face = nt.nodes.new("ShaderNodeMath"); face.operation = "SUBTRACT"; face.inputs[0].default_value = 1.0
    if box:
        sx = nt.nodes.new("ShaderNodeSeparateXYZ"); nt.links.new(tc.outputs["Object"], sx.inputs[0])
        cxy = nt.nodes.new("ShaderNodeCombineXYZ")
        nt.links.new(sx.outputs["X"], cxy.inputs["X"]); nt.links.new(sx.outputs["Y"], cxy.inputs["Y"])
        rl = nt.nodes.new("ShaderNodeVectorMath"); rl.operation = "LENGTH"; nt.links.new(cxy.outputs[0], rl.inputs[0])
        rs = nt.nodes.new("ShaderNodeMath"); rs.operation = "MULTIPLY"; rs.use_clamp = True
        rs.inputs[1].default_value = 1.6   # object coords run -0.5..0.5: 0 on the centre line, 1 at the corners
        nt.links.new(rl.outputs["Value"], rs.inputs[0]); nt.links.new(rs.outputs[0], face.inputs[1])
    else:
        lw = nt.nodes.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = 0.35
        nt.links.new(lw.outputs["Facing"], face.inputs[1])            # 1 at the centre of the shape, 0 at its rim
    core = nt.nodes.new("ShaderNodeMath"); core.operation = "POWER"; core.inputs[1].default_value = 5.0
    nt.links.new(face.outputs[0], core.inputs[0])
    st = nt.nodes.new("ShaderNodeMath"); st.operation = "MULTIPLY_ADD"
    nt.links.new(ramp.outputs["Color"], st.inputs[0]); st.inputs[1].default_value = 1.1; st.inputs[2].default_value = 0.45
    st2 = nt.nodes.new("ShaderNodeMath"); st2.operation = "MULTIPLY"
    nt.links.new(st.outputs[0], st2.inputs[0]); nt.links.new(ea.outputs["Fac"], st2.inputs[1])
    # Layered, not flat: the Standard view clips each channel at 1, so one emission at strength 4+ turns every colour
    # white.  Body = the colour cubed (more saturated) at a capped strength, so only the dominant channel clips and
    # bloom spreads it into a coloured glow; core = white carrying the full strength, only at the centre of the shape.
    sat = nt.nodes.new("ShaderNodeVectorMath"); sat.operation = "MULTIPLY"
    nt.links.new(info.outputs["Color"], sat.inputs[0]); nt.links.new(info.outputs["Color"], sat.inputs[1])
    sat3 = nt.nodes.new("ShaderNodeVectorMath"); sat3.operation = "MULTIPLY"   # cubed: pale mint (0.75,1,0.85) -> (0.42,1,0.61)
    nt.links.new(sat.outputs[0], sat3.inputs[0]); nt.links.new(info.outputs["Color"], sat3.inputs[1])
    sat = sat3
    bstr = nt.nodes.new("ShaderNodeMath"); bstr.operation = "MINIMUM"; bstr.inputs[1].default_value = 1.25
    nt.links.new(st2.outputs[0], bstr.inputs[0])
    emb = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(sat.outputs[0], emb.inputs["Color"]); nt.links.new(bstr.outputs[0], emb.inputs["Strength"])
    cstr = nt.nodes.new("ShaderNodeMath"); cstr.operation = "MULTIPLY"
    nt.links.new(st2.outputs[0], cstr.inputs[0]); nt.links.new(core.outputs[0], cstr.inputs[1])
    emc = nt.nodes.new("ShaderNodeEmission"); emc.inputs["Color"].default_value = (1.0, 0.97, 0.93, 1.0)
    nt.links.new(cstr.outputs[0], emc.inputs["Strength"])
    em = nt.nodes.new("ShaderNodeAddShader")
    nt.links.new(emb.outputs["Emission"], em.inputs[0]); nt.links.new(emc.outputs["Emission"], em.inputs[1])
    soft = nt.nodes.new("ShaderNodeMath"); soft.operation = "POWER"; soft.inputs[1].default_value = 0.7
    nt.links.new(face.outputs[0], soft.inputs[0])
    a1 = nt.nodes.new("ShaderNodeMath"); a1.operation = "MULTIPLY"
    nt.links.new(soft.outputs[0], a1.inputs[0]); nt.links.new(ramp.outputs["Color"], a1.inputs[1])
    a2 = nt.nodes.new("ShaderNodeMath"); a2.operation = "MULTIPLY_ADD"; a2.inputs[2].default_value = 0.0
    nt.links.new(a1.outputs[0], a2.inputs[0]); a2.inputs[1].default_value = 1.6
    a3 = nt.nodes.new("ShaderNodeMath"); a3.operation = "MULTIPLY"; a3.use_clamp = True
    nt.links.new(a2.outputs[0], a3.inputs[0]); nt.links.new(info.outputs["Alpha"], a3.inputs[1])
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(a3.outputs[0], mix.inputs["Fac"]); nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2]); nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    m.surface_render_method = "BLENDED"
    m.use_transparency_overlap = True
    return m


def dust_material():
    """Real smoke: a volume inside the puff, densest at the middle, torn by noise, fading with the object alpha."""
    m, nt = _fx_base("fx_dust")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    clock = _clock(nt)
    w = nt.nodes.new("ShaderNodeMath"); w.operation = "MULTIPLY_ADD"; w.inputs[1].default_value = 0.25
    nt.links.new(clock.outputs[0], w.inputs[0]); nt.links.new(info.outputs["Random"], w.inputs[2])
    noise = nt.nodes.new("ShaderNodeTexNoise"); noise.noise_dimensions = "4D"
    noise.inputs["Scale"].default_value = 3.2; noise.inputs["Detail"].default_value = 8.0
    noise.inputs["Roughness"].default_value = 0.6
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"]); nt.links.new(w.outputs[0], noise.inputs["W"])
    ln = nt.nodes.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"
    nt.links.new(tc.outputs["Object"], ln.inputs[0])
    fall = nt.nodes.new("ShaderNodeMapRange")   # object coords run -0.5..0.5 on the unit sphere
    fall.inputs["From Min"].default_value, fall.inputs["From Max"].default_value = 0.5, 0.05
    nt.links.new(ln.outputs["Value"], fall.inputs["Value"])
    nm = nt.nodes.new("ShaderNodeMapRange")
    nm.inputs["From Min"].default_value, nm.inputs["From Max"].default_value = 0.42, 0.7
    nt.links.new(noise.outputs["Fac"], nm.inputs["Value"])
    d1 = nt.nodes.new("ShaderNodeMath"); d1.operation = "MULTIPLY"
    nt.links.new(fall.outputs["Result"], d1.inputs[0]); nt.links.new(nm.outputs["Result"], d1.inputs[1])
    d2 = nt.nodes.new("ShaderNodeMath"); d2.operation = "MULTIPLY"
    nt.links.new(d1.outputs[0], d2.inputs[0]); nt.links.new(info.outputs["Alpha"], d2.inputs[1])
    d3 = nt.nodes.new("ShaderNodeMath"); d3.operation = "MULTIPLY"; d3.inputs[1].default_value = 6.0
    nt.links.new(d2.outputs[0], d3.inputs[0])
    vol = nt.nodes.new("ShaderNodeVolumePrincipled")
    nt.links.new(info.outputs["Color"], vol.inputs["Color"]); nt.links.new(d3.outputs[0], vol.inputs["Density"])
    vol.inputs["Anisotropy"].default_value = 0.45
    nt.links.new(vol.outputs["Volume"], out.inputs["Volume"])
    return m


def debris_material():
    """Broken concrete and brick: rough, bumpy, takes the hall light; fades out only at the end of its life."""
    m, nt = _fx_base("fx_debris")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    tc = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise"); noise.inputs["Scale"].default_value = 9.0
    noise.inputs["Detail"].default_value = 10.0
    nt.links.new(tc.outputs["Object"], noise.inputs["Vector"])
    bump = nt.nodes.new("ShaderNodeBump"); bump.inputs["Strength"].default_value = 0.6
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    tint = nt.nodes.new("ShaderNodeMix"); tint.data_type = "RGBA"; tint.inputs["Factor"].default_value = 0.35
    nt.links.new(info.outputs["Color"], tint.inputs["A"]); nt.links.new(noise.outputs["Color"], tint.inputs["B"])
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled"); bs.inputs["Roughness"].default_value = 0.92
    nt.links.new(tint.outputs["Result"], bs.inputs["Base Color"]); nt.links.new(bump.outputs["Normal"], bs.inputs["Normal"])
    nt.links.new(info.outputs["Alpha"], bs.inputs["Alpha"])
    nt.links.new(bs.outputs["BSDF"], out.inputs["Surface"])
    m.surface_render_method = "BLENDED"
    return m


def glass_material():
    """Shards and bottles: real glass (transmission, low roughness) with an emissive rim when the effect glows."""
    m, nt = _fx_base("fx_glass")
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    ea = nt.nodes.new("ShaderNodeAttribute"); ea.attribute_type = "OBJECT"; ea.attribute_name = "emit"
    bs = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bs.inputs["Roughness"].default_value = 0.04
    bs.inputs["IOR"].default_value = 1.5
    bs.inputs["Transmission Weight"].default_value = 0.85
    bs.inputs["Specular IOR Level"].default_value = 0.8
    nt.links.new(info.outputs["Color"], bs.inputs["Base Color"])
    lw = nt.nodes.new("ShaderNodeLayerWeight"); lw.inputs["Blend"].default_value = 0.2
    rim = nt.nodes.new("ShaderNodeMath"); rim.operation = "MULTIPLY"
    nt.links.new(lw.outputs["Fresnel"], rim.inputs[0]); nt.links.new(ea.outputs["Fac"], rim.inputs[1])
    nt.links.new(info.outputs["Color"], bs.inputs["Emission Color"])
    nt.links.new(rim.outputs[0], bs.inputs["Emission Strength"])
    nt.links.new(info.outputs["Alpha"], bs.inputs["Alpha"])
    nt.links.new(bs.outputs["BSDF"], out.inputs["Surface"])
    m.surface_render_method = "BLENDED"
    return m


FX_LOOKS = {"energy": energy_material(), "energy_box": energy_material(box=True), "dust": dust_material(), "debris": debris_material(), "glass": glass_material()}


def fx_look(name, shape, emit):
    if name == "dust":
        return FX_LOOKS["dust"]
    if name in ("debris",):
        return FX_LOOKS["debris"] if emit < 0.5 else FX_LOOKS["energy"]
    if name in ("shards", "bottle") or shape in ("shard", "bottle"):
        return FX_LOOKS["glass"]
    if emit < 0.3:   # unlit smears and dark ribbons keep the plain material
        return FXMAT
    return FX_LOOKS["energy_box" if shape == "box" else "energy"]   # round shapes take the view-facing core: radial XY is constant on a cylinder side (no core, dots on the caps)


def screen_material(name, kind, center=(0.5, 0.5)):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    info = nt.nodes.new("ShaderNodeObjectInfo")
    em = nt.nodes.new("ShaderNodeEmission")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(info.outputs["Color"], em.inputs["Color"])
    alpha = info.outputs["Alpha"]
    if kind == "speedlines":
        tc = nt.nodes.new("ShaderNodeTexCoord")
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["UV"], sep.inputs[0])
        cx = nt.nodes.new("ShaderNodeMath"); cx.operation = "SUBTRACT"; cx.inputs[1].default_value = float(center[0])
        cy = nt.nodes.new("ShaderNodeMath"); cy.operation = "SUBTRACT"; cy.inputs[1].default_value = float(center[1])   # focus in UV (0..1, may sit off-frame: lines stream diagonally)
        nt.links.new(sep.outputs[0], cx.inputs[0]); nt.links.new(sep.outputs[1], cy.inputs[0])
        sy = nt.nodes.new("ShaderNodeMath"); sy.operation = "MULTIPLY"; sy.inputs[1].default_value = 0.5625
        nt.links.new(cy.outputs[0], sy.inputs[0])
        at = nt.nodes.new("ShaderNodeMath"); at.operation = "ARCTAN2"
        nt.links.new(sy.outputs[0], at.inputs[0]); nt.links.new(cx.outputs[0], at.inputs[1])
        noise = nt.nodes.new("ShaderNodeTexNoise"); noise.inputs["Scale"].default_value = 1.0
        noise.noise_dimensions = "4D"   # the lines rush and flicker like drawn speed lines (a new set every frame)
        wclk = nt.nodes.new("ShaderNodeMath"); wclk.operation = "MULTIPLY"; wclk.inputs[1].default_value = 7.0
        sclk = _clock(nt)   # screen planes are built after the effect clocks are keyed: key this one here
        _snt, _spath = FX_CLOCKS.pop()
        key(_snt, _spath, np.array([0.0, N / FPS], np.float32), np.array([1, N + 1], np.float32))
        nt.links.new(sclk.outputs[0], wclk.inputs[0]); nt.links.new(wclk.outputs[0], noise.inputs["W"])
        comb = nt.nodes.new("ShaderNodeCombineXYZ")
        sc = nt.nodes.new("ShaderNodeMath"); sc.operation = "MULTIPLY"; sc.inputs[1].default_value = 9.0
        nt.links.new(at.outputs[0], sc.inputs[0])
        nt.links.new(sc.outputs[0], comb.inputs[0])
        nt.links.new(comb.outputs[0], noise.inputs["Vector"])
        ramp = nt.nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.55
        ramp.color_ramp.elements[1].position = 0.62
        nt.links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        rad = nt.nodes.new("ShaderNodeVectorMath"); rad.operation = "LENGTH"
        comb2 = nt.nodes.new("ShaderNodeCombineXYZ")
        nt.links.new(cx.outputs[0], comb2.inputs[0]); nt.links.new(sy.outputs[0], comb2.inputs[1])
        nt.links.new(comb2.outputs[0], rad.inputs[0])
        rr = nt.nodes.new("ShaderNodeMapRange")
        rr.inputs["From Min"].default_value = 0.12
        rr.inputs["From Max"].default_value = 0.4
        nt.links.new(rad.outputs["Value"], rr.inputs["Value"])
        m1 = nt.nodes.new("ShaderNodeMath"); m1.operation = "MULTIPLY"
        nt.links.new(ramp.outputs["Color"], m1.inputs[0]); nt.links.new(rr.outputs["Result"], m1.inputs[1])
        m2 = nt.nodes.new("ShaderNodeMath"); m2.operation = "MULTIPLY"
        nt.links.new(m1.outputs[0], m2.inputs[0]); nt.links.new(info.outputs["Alpha"], m2.inputs[1])
        alpha = m2.outputs[0]
    em.inputs["Strength"].default_value = 1.0
    nt.links.new(alpha, mix.inputs["Fac"])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[1])
    nt.links.new(em.outputs["Emission"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])
    try:
        m.surface_render_method = "BLENDED"
    except Exception:
        m.blend_method = "BLEND"
    return m


# ------------------------------------------------------------------------------------------------- mesh helpers
def box(name, size, loc=(0, 0, 0), mat=None, coll=None, bevel=0.0, outline=0.0):
    me = bpy.data.meshes.new(name)
    sx, sy, sz = [s / 2 for s in size]
    v = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz), (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
    f = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    me.from_pydata(v, [], f)
    me.update()
    ob = bpy.data.objects.new(name, me)
    ob.location = loc
    if mat:
        me.materials.append(mat)
    col_link(ob, coll)
    if bevel:
        bm = ob.modifiers.new("bevel", "BEVEL")
        bm.width = bevel
        bm.segments = 2
    if outline:
        me.materials.append(OUTLINE)
        so = ob.modifiers.new("outline", "SOLIDIFY")
        so.thickness = outline
        so.use_flip_normals = True
        so.material_offset = 1
        so.offset = 1
    return ob


def prim_mesh(shape, name):
    """Unit-sized meshes for effects (size 1 along each axis; cones and cylinders along +Z, centred)."""
    import bmesh
    bm = bmesh.new()
    if shape == "sphere":
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=0.5)
    elif shape == "cone":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=6, radius1=0.5, radius2=0.0, depth=1.0)
    elif shape == "cylinder":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.5, radius2=0.5, depth=1.0)
    elif shape == "ring":
        bmesh.ops.create_circle(bm, cap_ends=False, segments=32, radius=1.0)
        ret = bmesh.ops.extrude_edge_only(bm, edges=bm.edges[:])
        for v in [e for e in ret["geom"] if isinstance(e, bmesh.types.BMVert)]:
            v.co *= 0.82
    elif shape == "bottle":
        bmesh.ops.create_cone(bm, cap_ends=True, segments=10, radius1=0.22, radius2=0.22, depth=0.75)
        r2 = bmesh.new()
        bmesh.ops.create_cone(r2, cap_ends=True, segments=10, radius1=0.2, radius2=0.08, depth=0.45, matrix=__import__("mathutils").Matrix.Translation((0, 0, 0.58)))
        me2 = bpy.data.meshes.new("tmp")
        r2.to_mesh(me2)
        bm.from_mesh(me2)
        bpy.data.meshes.remove(me2)
    else:  # box / shard
        bmesh.ops.create_cube(bm, size=1.0)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    return me


PRIM_MESHES = {}


def prim(shape):
    if shape not in PRIM_MESHES:
        PRIM_MESHES[shape] = prim_mesh(shape, "prim_" + shape)
        PRIM_MESHES[shape].materials.append(FXMAT)
    return PRIM_MESHES[shape]


# ------------------------------------------------------------------------------------------------- keying
def key_array(obj, path, arr, frames=None, interp="LINEAR", idblock=None):
    """arr shape (n, k) or (n,): one key per frame (frames are 1-based Blender frames)."""
    idb = idblock or obj
    if idb.animation_data is None:
        idb.animation_data_create()
    act = idb.animation_data.action
    if act is None:
        act = bpy.data.actions.new(f"{idb.name}_act")
        idb.animation_data.action = act
    arr = np.asarray(arr, np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    n, k = arr.shape
    fr = np.arange(1, n + 1, dtype=np.float32) if frames is None else np.asarray(frames, np.float32)
    for i in range(k):
        try:
            fc = act.fcurves.new(path, index=i)
        except Exception:
            fc = idb.animation_data.action.fcurves.find(path, index=i)
            if fc is None:
                # Blender 5 layered actions: use keyframe_insert once to create the channel, then fill
                idb.keyframe_insert(path, index=i, frame=1)
                fc = _find_fc(idb, path, i)
        fc.keyframe_points.add(n)
        co = np.empty(2 * n, np.float32)
        co[0::2] = fr
        co[1::2] = arr[:, i]
        fc.keyframe_points.foreach_set("co", co)
        ip = {"LINEAR": 1, "CONSTANT": 0, "BEZIER": 2}[interp]
        fc.keyframe_points.foreach_set("interpolation", np.full(n, ip, np.int32))
        fc.update()


def _find_fc(idb, path, i):
    ad = idb.animation_data
    act = ad.action
    if hasattr(act, "fcurves"):
        return act.fcurves.find(path, index=i)
    for layer in act.layers:
        for strip in layer.strips:
            cb = strip.channelbag(ad.action_slot)
            if cb:
                fc = cb.fcurves.find(path, index=i)
                if fc:
                    return fc
    return None


def _fcurves_container(idb):
    """Blender 5.x layered actions: get (or make) the channelbag for this ID."""
    if idb.animation_data is None:
        idb.animation_data_create()
    ad = idb.animation_data
    if ad.action is None:
        ad.action = bpy.data.actions.new(f"{idb.name}_act")
    act = ad.action
    if hasattr(act, "fcurves") and not hasattr(act, "layers"):
        return act.fcurves
    if ad.action_slot is None:
        slot = act.slots.new(idb.id_type, idb.name)
        ad.action_slot = slot
    if not act.layers:
        layer = act.layers.new("Layer")
        layer.strips.new(type="KEYFRAME")
    strip = act.layers[0].strips[0]
    cb = strip.channelbag(ad.action_slot, ensure=True)
    return cb.fcurves


def qcont(q):
    """Same rotations, signs flipped so each quaternion sits in the same hemisphere as the one before: in-between
    samples (motion blur) then turn the short way instead of passing through zero."""
    q = np.array(q, np.float32, copy=True)
    for f in range(1, len(q)):
        if float(np.dot(q[f], q[f - 1])) < 0.0:
            q[f] = -q[f]
    return q


def key(idb, path, arr, frames=None, interp="LINEAR"):
    arr = np.asarray(arr, np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    n, k = arr.shape
    fr = np.arange(1, n + 1, dtype=np.float32) if frames is None else np.asarray(frames, np.float32)
    fcs = _fcurves_container(idb)
    ip = {"LINEAR": 1, "CONSTANT": 0, "BEZIER": 2}[interp]
    for i in range(k):
        fc = fcs.find(path, index=i) or fcs.new(path, index=i)
        fc.keyframe_points.add(n)
        co = np.empty(2 * n, np.float32)
        co[0::2] = fr
        co[1::2] = arr[:, i]
        fc.keyframe_points.foreach_set("co", co)
        fc.keyframe_points.foreach_set("interpolation", np.full(n, ip, np.int32))
        fc.update()


# ------------------------------------------------------------------------------------------------- set
SETC = new_coll("SET")
concrete = principled("concrete", (0.62, 0.48, 0.38), rough=0.9)
concrete_dark = principled("concrete_dark", (0.42, 0.32, 0.26), rough=0.9)
beam_mat = principled("beam", (0.5, 0.38, 0.3), rough=0.85)
window_mat = principled("window", (0.0, 0.0, 0.0), emit=(1.0, 0.78, 0.55), emit_strength=6.0)   # dark base: the glow, not the sun, sets its look
crate_mat = principled("crate", (0.55, 0.38, 0.22), rough=0.8)
bottle_mat = principled("bottle_glass", (0.15, 0.45, 0.12), rough=0.15)
barrel_mat = principled("barrel", (0.38, 0.3, 0.26), rough=0.6, metal=0.3)
rubble_mat = principled("rubble", (0.58, 0.44, 0.34), rough=0.95)

box("floor", (260, 180, 1), (0, 20, -0.5), concrete, SETC)
WALL_H, WIN_Z0, WIN_Z1 = 30.0, 9.0, 17.0
# back wall (+Y) and left wall (-X) with window gaps, right and front walls solid with some windows
for (axis, fixed, lo, hi, step, win_w) in (("y", 80.0, -100, 100, 20, 11.0), ("x", -100.0, -40, 80, 20, 11.0), ("x", 100.0, -40, 80, 20, 8.0)):
    pos = lo
    while pos < hi:
        mid = pos + step / 2
        solid_w = step - win_w
        if axis == "y":
            box(f"wall_y_{pos}", (solid_w, 1.5, WALL_H), (pos + solid_w / 2, fixed, WALL_H / 2), concrete_dark, SETC)
            box(f"wall_y_low_{pos}", (win_w, 1.5, WIN_Z0), (mid + solid_w / 2, fixed, WIN_Z0 / 2), concrete_dark, SETC)
            box(f"wall_y_high_{pos}", (win_w, 1.5, WALL_H - WIN_Z1), (mid + solid_w / 2, fixed, (WALL_H + WIN_Z1) / 2), concrete_dark, SETC)
            w = box(f"win_y_{pos}", (win_w, 0.2, WIN_Z1 - WIN_Z0), (mid + solid_w / 2, fixed + 0.6, (WIN_Z0 + WIN_Z1) / 2), window_mat, SETC)
        else:
            box(f"wall_x{int(fixed)}_{pos}", (1.5, solid_w, WALL_H), (fixed, pos + solid_w / 2, WALL_H / 2), concrete_dark, SETC)
            box(f"wall_x{int(fixed)}_low_{pos}", (1.5, win_w, WIN_Z0), (fixed, mid + solid_w / 2, WIN_Z0 / 2), concrete_dark, SETC)
            box(f"wall_x{int(fixed)}_high_{pos}", (1.5, win_w, WALL_H - WIN_Z1), (fixed, mid + solid_w / 2, (WALL_H + WIN_Z1) / 2), concrete_dark, SETC)
            w = box(f"win_x{int(fixed)}_{pos}", (0.2, win_w, WIN_Z1 - WIN_Z0), (fixed + (0.6 if fixed < 0 else -0.6), mid + solid_w / 2, (WIN_Z0 + WIN_Z1) / 2), window_mat, SETC)
        w.visible_shadow = False
        pos += step
box("wall_front", (200, 1.5, WALL_H), (0, -40, WALL_H / 2), concrete_dark, SETC)
for cy in range(-40, 80, 10):   # roof in strips with skylight gaps: the sun reaches the floor as shafts in the haze
    box(f"ceiling_{cy}", (200, 7.0, 1), (0, cy + 3.5, WALL_H + 0.5), concrete_dark, SETC)
for x in range(-90, 91, 20):
    for y in range(-20, 61, 20):
        box(f"pillar_{x}_{y}", (2.6, 2.6, WALL_H), (x, y, WALL_H / 2), concrete, SETC, bevel=0.08)
for y in range(-20, 61, 20):
    box(f"beam_x_{y}", (200, 1.6, 2.2), (0, y, WALL_H - 1.1), beam_mat, SETC)
for x in range(-90, 91, 20):
    box(f"beam_y_{x}", (1.6, 120, 2.2), (x, 20, WALL_H - 3.3), beam_mat, SETC)
    for y in range(-20, 61, 10):   # cross bracing like the reference roof trusses
        b = box(f"brace_{x}_{y}", (0.6, 0.6, 9), (x, y + 5, WALL_H - 6), beam_mat, SETC)
        b.rotation_euler = (math.radians(55), 0, 0)

rng = np.random.default_rng(7)
for prop in meta.get("props", []):
    kind, at = prop["kind"], prop["at"]
    rot = math.radians(prop.get("yaw", 0))
    if kind == "crate":
        s = prop.get("size", 2.4)
        o = box("crate", (s, s, s), (at[0], at[1], s / 2 + at[2] if len(at) > 2 else s / 2), crate_mat, SETC, bevel=0.05)
        o.rotation_euler[2] = rot
    elif kind == "bottles":
        for i in range(prop.get("n", 6)):
            o = bpy.data.objects.new("bottle", prim("bottle"))
            o.data.materials[0] = FXMAT
            # a real glass bottle is 0.30 m tall and 8 cm across; the rigs stand 5.5 studs (1.75 m), 3.14 studs a metre
            o.location = (at[0] + rng.uniform(-3, 3), at[1] + rng.uniform(-1, 1), 0.3)
            o.scale = (0.6, 0.6, 0.8)
            o.color = (0.15, 0.5, 0.12, 1)
            o["emit"] = 0.0
            col_link(o, SETC)
    elif kind == "rubble":
        for i in range(prop.get("n", 25)):
            s = rng.uniform(0.4, 1.6)
            o = box("rubble", (s, s * 0.8, s * 0.5), (at[0] + rng.normal() * prop.get("r", 4), at[1] + rng.normal() * prop.get("r", 4), s * 0.25), rubble_mat, SETC)
            o.rotation_euler = (rng.uniform(0, 0.4), rng.uniform(0, 0.4), rng.uniform(0, 6.3))
    elif kind == "barrels":
        for i in range(prop.get("n", 8)):
            me = prim_mesh("cylinder", "barrel")
            me.materials.append(barrel_mat)
            o = bpy.data.objects.new("barrel", me)
            lying = rng.random() < 0.5
            o.scale = (2.0, 2.0, 2.8)
            o.location = (at[0] + rng.uniform(-6, 6), at[1] + rng.uniform(-4, 4), 1.0 if lying else 1.4)
            o.rotation_euler = (math.pi / 2 if lying else 0, 0, rng.uniform(0, 6.3))
            col_link(o, SETC)
    elif kind == "ladder":
        for sx in (-0.8, 0.8):
            r = box("ladder_rail", (0.2, 0.2, 9), (at[0] + sx, at[1], 4.4), principled("ladder", (0.1, 0.1, 0.1), metal=0.6), SETC)
            r.rotation_euler = (math.radians(12), 0, 0)
        for i in range(8):
            box("ladder_step", (1.8, 0.15, 0.12), (at[0], at[1] - 0.2 - i * 0.12, 1 + i * 1.0), principled("ladder2", (0.1, 0.1, 0.1)), SETC)
    elif kind == "table":
        # work table 1.6 x 0.95 m, 0.75 m high (2.35 studs)
        box("table_top", (5, 3, 0.2), (at[0], at[1], 2.25), crate_mat, SETC)
        for dx in (-2.2, 2.2):
            for dy in (-1.2, 1.2):
                box("table_leg", (0.22, 0.22, 2.15), (at[0] + dx, at[1] + dy, 1.075), crate_mat, SETC)
    elif kind == "chair":
        # chair: seat 0.45 m high and 0.45 m across, back to 0.9 m
        box("chair_seat", (1.4, 1.4, 0.15), (at[0], at[1], 1.4), crate_mat, SETC)
        box("chair_back", (1.4, 0.15, 1.4), (at[0], at[1] + 0.63, 2.15), crate_mat, SETC)
        for dx in (-0.6, 0.6):
            for dy in (-0.6, 0.6):
                box("chair_leg", (0.14, 0.14, 1.33), (at[0] + dx, at[1] + dy, 0.665), crate_mat, SETC)

# set dump for the Roblox exporter (bfs.rbxscene): every set piece as a box or cylinder with its world transform
def _mat_rgb(o):
    if o.data and o.data.materials and o.data.materials[0]:
        m = o.data.materials[0]
        if m.node_tree:
            b = next((n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
            if b and not b.inputs["Base Color"].is_linked:
                c = b.inputs["Base Color"].default_value
                if m.name.startswith("fx"):
                    c = o.color
                return [round(float(c[0]), 3), round(float(c[1]), 3), round(float(c[2]), 3)]
    return [round(float(o.color[0]), 3), round(float(o.color[1]), 3), round(float(o.color[2]), 3)]


bpy.context.view_layer.update()
_set_dump = []
for o in SETC.objects:
    if o.type != "MESH" or o.name.startswith("FOG"):
        continue
    bb = np.array([c[:] for c in o.bound_box])
    lo, hi = bb.min(0), bb.max(0)
    mw = np.array(o.matrix_world)
    centre = (mw @ np.append((lo + hi) / 2, 1.0))[:3]
    size = (hi - lo) * np.array(o.scale)
    _set_dump.append({"name": o.name, "shape": "cyl" if o.name.startswith(("barrel", "bottle")) else "box",
                      "centre": [round(float(x), 3) for x in centre], "size": [round(float(x), 3) for x in size],
                      "rot": [[round(float(x), 5) for x in row] for row in (mw[:3, :3] / np.maximum(np.array(o.scale), 1e-6))],
                      "rgb": _mat_rgb(o), "neon": o.name.startswith("win_")})
if OUT:
    Path(str(Path(OUT).resolve()) + ".set.json").write_text(json.dumps(_set_dump), encoding="utf-8")

# ------------------------------------------------------------------------------------------------- actors
ACTC = new_coll("ACTORS")


def face_image(name, style):
    W = H = 128
    img = np.zeros((H, W, 4), np.float32)
    yy, xx = np.mgrid[0:H, 0:W]
    def ellipse(cx, cy, rx, ry):
        return ((xx - cx) / rx) ** 2 + ((yy - cy) / ry) ** 2 <= 1
    eye_y = 74 if style != "angry" else 76
    for cx in (44, 84):
        m = ellipse(cx, eye_y, 6, 11)
        img[m] = (0.02, 0.02, 0.02, 1)
    if style == "angry":
        for cx, d in ((44, 1), (84, -1)):
            m = (np.abs((yy - (eye_y + 15)) + d * 0.45 * (xx - cx)) < 2.2) & (np.abs(xx - cx) < 11)
            img[m] = (0.02, 0.02, 0.02, 1)
        mouth = ellipse(64, 40, 18, 8)
        img[mouth] = (0.05, 0.02, 0.02, 1)
        teeth = mouth & (np.abs(yy - 43) < 2.5)
        img[teeth] = (0.95, 0.95, 0.95, 1)
    elif style == "smirk":
        r = np.sqrt((xx - 60) ** 2 + (yy - 62) ** 2)
        m = (np.abs(r - 22) < 2.6) & (yy < 50) & (xx > 52)
        img[m] = (0.02, 0.02, 0.02, 1)
    else:
        r = np.sqrt((xx - 64) ** 2 + (yy - 64) ** 2)
        m = (np.abs(r - 24) < 2.6) & (yy < 50)
        img[m] = (0.02, 0.02, 0.02, 1)
    im = bpy.data.images.new(name, W, H, alpha=True)
    im.pixels.foreach_set(img.ravel())
    im.pack()
    return im


def face_material(name, style):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = face_image(name + "_img", style)
    tex.interpolation = "Closest"
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    try:
        m.surface_render_method = "BLENDED"
    except Exception:
        m.blend_method = "CLIP"
    return m


def head_mesh(name, mat):
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.6, radius2=0.6, depth=1.2)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    return me


# the owner's library rig meshes (CHR-020 R15, CHR-021 R6 Blocky), dumped per part by projects/WVM/tools/dump_rig_meshes.py
RIG_MESHES = None
_rm = arg("--rig-meshes")
if _rm and Path(_rm).exists():
    RIG_MESHES = json.loads(Path(_rm).read_text(encoding="utf-8"))
    print(f"[fight_build] rig meshes: {len(RIG_MESHES)} parts from {_rm}")
else:
    print("[fight_build] WARNING: no --rig-meshes file: parts are plain boxes")


def lib_part_mesh(name, part, mat):
    d = RIG_MESHES[part]
    c = np.array(d["centre"])
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(np.array(v) - c) for v in d["v"]], [], d["f"])
    if d.get("uv"):
        uvl = me.uv_layers.new(name="UVMap")
        uvl.data.foreach_set("uv", np.array(d["uv"], np.float32).ravel())
    me.update()
    if part == "Head":
        for poly in me.polygons:
            poly.use_smooth = True
    me.materials.append(mat)
    return me


ACTOR_OBJ = {}
for aid, info in meta["actors"].items():
    cols = info.get("colors", {})
    skin = actor_material(f"{aid}_skin", cols.get("skin", [0.9, 0.7, 0.55]))
    shirt = actor_material(f"{aid}_shirt", cols.get("shirt", [0.5, 0.5, 0.5]))
    sleeve = actor_material(f"{aid}_sleeve", cols.get("sleeve", cols.get("shirt", [0.5, 0.5, 0.5])))
    pants = actor_material(f"{aid}_pants", cols.get("pants", [0.2, 0.2, 0.25]))
    shoes = actor_material(f"{aid}_shoes", cols.get("shoes", cols.get("pants", [0.1, 0.1, 0.1])))
    root = bpy.data.objects.new(f"{aid}_HumanoidRootPart", None)
    root.empty_display_size = 0.5
    root.rotation_mode = "QUATERNION"
    col_link(root, ACTC)
    piv = {"HumanoidRootPart": (root, np.zeros(3))}
    for p in ORDER:
        parent, joint, pivot, centre, size = PARTS[p]
        e = bpy.data.objects.new(f"{aid}_{joint}", None)
        e.empty_display_size = 0.25
        e.rotation_mode = "QUATERNION"
        col_link(e, ACTC)
        pe, ppos = piv[parent]
        e.parent = pe
        e.location = tuple(np.array(pivot) - ppos)
        piv[p] = (e, np.array(pivot))
        if "Head" == p:
            if RIG_MESHES:
                o = bpy.data.objects.new(f"{aid}_{p}", lib_part_mesh(f"{aid}_head", "Head", skin))
                col_link(o, ACTC)
            else:
                o = bpy.data.objects.new(f"{aid}_{p}", head_mesh(f"{aid}_head", skin))
                col_link(o, ACTC)
                bv = o.modifiers.new("bevel", "BEVEL"); bv.width = 0.18; bv.segments = 3
            if OUTLINE_W:
                so = o.modifiers.new("outline", "SOLIDIFY")
                o.data.materials.append(OUTLINE)
                so.thickness, so.use_flip_normals, so.material_offset, so.offset = OUTLINE_W, True, 1, 1
            fc = box(f"{aid}_face", (0.95, 0.02, 0.95), (0, 0.61, 0), face_material(f"{aid}_face", info.get("face", "smile")), ACTC)
            fc.parent = o
            # the decal needs UVs: map the +Y (front) side, the character's right (+X) on the image's left
            me_ = fc.data
            uvl = me_.uv_layers.new(name="UVMap")
            for poly in me_.polygons:
                for li in poly.loop_indices:
                    v = me_.vertices[me_.loops[li].vertex_index].co
                    uvl.data[li].uv = (0.5 - v.x / 0.95, 0.5 + v.z / 0.95)
        else:
            if p in ("LeftHand", "RightHand"):
                mat = skin
            elif "Arm" in p:
                mat = sleeve if ("Lower" in p or RIG == "r6") else shirt
            elif "Torso" in p:
                mat = shirt if p != "LowerTorso" else pants
            elif "Foot" in p:
                mat = shoes
            else:
                mat = pants
            if RIG_MESHES and p in RIG_MESHES:
                o = bpy.data.objects.new(f"{aid}_{p}", lib_part_mesh(f"{aid}_{p}", p, mat))
                col_link(o, ACTC)
            else:
                o = box(f"{aid}_{p}", size, (0, 0, 0), mat, ACTC, bevel=0.05, outline=OUTLINE_W)
        o.parent = e
        o.location = tuple(np.array(centre) - np.array(pivot))
        ACTOR_OBJ[(aid, p)] = e
    ACTOR_OBJ[(aid, "root")] = root
    # keys
    key(root, "location", Z[f"pos__{aid}__{RIG}"])
    key(root, "rotation_quaternion", qcont(Z[f"quat__{aid}__{RIG}"]))
    for p in ORDER:
        key(ACTOR_OBJ[(aid, p)], "rotation_quaternion", qcont(Z[f"loc__{aid}__{RIG}__{p}"]))

# ------------------------------------------------------------------------------------------------- camera
cam_data = bpy.data.cameras.new("CAM")
cam_data.sensor_width = 36
cam_data.clip_start = 0.05
cam_data.clip_end = 600
cam = bpy.data.objects.new("CAM", cam_data)
cam.rotation_mode = "QUATERNION"
col_link(cam)
scn.camera = cam
key(cam, "location", Z["cam_pos"])
key(cam, "rotation_quaternion", qcont(Z["cam_quat"]))
key(cam_data, "lens", Z["cam_lens"])

# ------------------------------------------------------------------------------------------------- line-of-sight clearing
# Like flying out a wall on a film set: a pillar, brace or prop that stands between the camera and an actor (or in
# front of the lens) is hidden for that whole shot, so no shot ends up looking at the back of a pillar.
OCC_PREFIX = ("pillar_", "brace_", "beam_y_")   # structure only: story props stay in shot


def _seg_hits_box(p, q, lo, hi):
    d = q - p
    t0, t1 = 0.0, 1.0
    for k in range(3):
        if abs(d[k]) < 1e-9:
            if p[k] < lo[k] or p[k] > hi[k]:
                return False
            continue
        a, b = (lo[k] - p[k]) / d[k], (hi[k] - p[k]) / d[k]
        if a > b:
            a, b = b, a
        t0, t1 = max(t0, a), min(t1, b)
        if t0 > t1:
            return False
    return True


bpy.context.view_layer.update()
occ = []
for o in SETC.objects:
    if o.name.startswith(OCC_PREFIX) and o.type == "MESH":
        bb = np.array([o.matrix_world @ Vector(c) for c in o.bound_box])
        occ.append((o, bb.min(axis=0) - 0.25, bb.max(axis=0) + 0.25))
shot_of = Z["shot_of"].astype(int)
hide = {o.name: np.zeros(N, bool) for o, _, _ in occ}
f = 0
while f < N:
    g = f
    while g < N and shot_of[g] == shot_of[f]:
        g += 1
    hits = set()
    for ff in range(f, g, 3):
        cp = Z["cam_pos"][ff]
        w_, x_, y_, z_ = Z["cam_quat"][ff]
        fwd = np.array(Quaternion((w_, x_, y_, z_)) @ Vector((0, 0, -1)))
        ends = [cp + fwd * 4.0]
        for a in meta["actors"]:
            if Z[f"vis__{a}"][ff]:
                pa = Z[f"pos__{a}__{RIG}"][ff]
                ends += [pa, pa + np.array([0, 0, 1.6]), pa + np.array([0, 0, -1.6])]
        for o, lo, hi in occ:
            if o.name in hits:
                continue
            if all(lo <= cp) and all(cp <= hi) or any(_seg_hits_box(cp, e, lo, hi) for e in ends):
                hits.add(o.name)
    for nm in hits:
        hide[nm][f:g] = True
    f = g
n_hidden = 0
for o, _, _ in occ:
    h = hide[o.name]
    if h.any():
        n_hidden += 1
        ch = [0] + [k for k in range(1, N) if h[k] != h[k - 1]]
        key(o, "hide_render", h[ch].astype(np.float32), np.array(ch) + 1, "CONSTANT")
        key(o, "hide_viewport", h[ch].astype(np.float32), np.array(ch) + 1, "CONSTANT")
print(f"[fight_build] line of sight: {n_hidden} of {len(occ)} set pieces hidden in some shots")

# ------------------------------------------------------------------------------------------------- effects
FXC = new_coll("FX")
for i, fm in enumerate(meta["fx"]):
    alpha = Z[f"fx{i}__alpha"]
    on = np.nonzero(alpha > 0.002)[0]
    if len(on) == 0:
        continue
    a, b = max(0, on[0] - 1), min(N - 1, on[-1] + 1)
    fr = np.arange(a, b + 1)
    o = bpy.data.objects.new(f"fx{i}_{fm['name']}", prim(fm["shape"]))
    o.rotation_mode = "QUATERNION"
    o["emit"] = float(fm["emit"])
    o.visible_shadow = fm["name"] in ("debris",)
    col_link(o, FXC)
    look = fx_look(fm["name"], fm["shape"], float(fm["emit"]))
    if look is not FXMAT and o.material_slots:
        o.material_slots[0].link = "OBJECT"
        o.material_slots[0].material = look
    sc = Z[f"fx{i}__scale"][fr].copy()
    al = alpha[fr].copy()
    sc[al <= 0.002] = 0.0
    c = np.zeros((len(fr), 4), np.float32)
    c[:, :3] = fm["color"]
    c[:, 3] = al
    key(o, "location", Z[f"fx{i}__pos"][fr], fr + 1)
    key(o, "rotation_quaternion", qcont(Z[f"fx{i}__quat"][fr]), fr + 1)
    key(o, "scale", np.vstack([np.zeros((1, 3)), sc, np.zeros((1, 3))]), np.concatenate([[a], fr + 1, [b + 2]]), )
    key(o, "color", c, fr + 1)
    # glowing effects light the hall and the fighters around them
    if fm["name"] in ("burst_core", "aura_core", "beam", "orb") and float(fm["emit"]) > 0.5:
        ld = bpy.data.lights.new(f"fxl{i}", "POINT")
        ld.color = tuple(c_ ** 3 / max(x ** 3 for x in fm["color"][:3]) for c_ in fm["color"][:3])   # saturated: a pale
        # effect colour at full energy lit the whole hall white; the reference keeps the hall dark around the glow
        ld.shadow_soft_size = 0.6
        ld.use_shadow = False   # dozens of effect lights would overflow the EEVEE shadow pool
        lo = bpy.data.objects.new(f"fxl{i}", ld)
        col_link(lo, FXC)
        k_ = {"burst_core": 240.0, "aura_core": 220.0, "beam": 300.0, "orb": 30.0}[fm["name"]]
        en = np.concatenate([[0.0], al * float(fm["emit"]) * k_, [0.0]]).astype(np.float32)
        key(lo, "location", Z[f"fx{i}__pos"][fr], fr + 1)
        key(ld, "energy", en, np.concatenate([[a], fr + 1, [b + 2]]))

# the effects' noise clock: seconds, linear over the whole film
for _nt, _path in FX_CLOCKS:
    key(_nt, _path, np.array([0.0, N / FPS], np.float32), np.array([1, N + 1], np.float32))

# screen planes (parented to the camera, scaled each frame to fill the view)
lens = Z["cam_lens"]
for i, sm in enumerate(meta["screen"]):
    alpha = Z[f"scr{i}__alpha"]
    on = np.nonzero(alpha > 0.002)[0]
    if sm["kind"] == "silhouette":
        if len(on):
            scn["sil"] = 0.0
            key(scn, '["sil"]', (alpha > 0.5).astype(np.float32), interp="CONSTANT")
        kind = "flash"
        sm = dict(sm, color=[1, 1, 1])
        depth = 200.0
    else:
        kind = sm["kind"] if sm["kind"] in ("speedlines",) else "flash"
        depth = (0.15 if kind == "speedlines" else 0.2) + 0.001 * i   # lines sit in front of a flash
        if (sm.get("params") or {}).get("depth"):   # a backdrop: behind the shot's props (a thrown bottle), in front of the set
            depth = float(sm["params"]["depth"]) - 0.01 * i
        elif (sm.get("params") or {}).get("front"):   # an impact frame: covers the shot's own cards and speed lines
            depth = 0.12 - 0.001 * i
    if len(on) == 0:
        continue
    me = bpy.data.meshes.new(f"scr{i}")
    me.from_pydata([(-0.5, -0.5, 0), (0.5, -0.5, 0), (0.5, 0.5, 0), (-0.5, 0.5, 0)], [], [(0, 1, 2, 3)])
    me.uv_layers.new()
    me.materials.append(screen_material(f"scr{i}_{sm['kind']}", kind, (sm.get("params") or {}).get("center", (0.5, 0.5))))
    o = bpy.data.objects.new(f"screen{i}_{sm['kind']}", me)
    o.parent = cam
    o.location = (0, 0, -depth)
    o.visible_shadow = False
    col_link(o, FXC)
    w = 2 * depth * (36.0 / (2 * lens)) * 1.08
    sc = np.stack([w, w * 9 / 16, np.ones_like(w)], axis=1)
    c = np.zeros((N, 4), np.float32)
    c[:, :3] = sm["color"]
    c[:, 3] = alpha if sm["kind"] != "silhouette" else (alpha > 0.5).astype(np.float32)
    key(o, "scale", sc)
    # an impact frame is one hard frame: stepped, so motion blur does not fade it into the next frame
    key(o, "color", c, interp="CONSTANT" if (sm.get("params") or {}).get("front") else "LINEAR")

# ------------------------------------------------------------------------------------------------- lighting presets
sun_d = bpy.data.lights.new("SUN", "SUN")
sun_d.angle = math.radians(1.5)
sun = bpy.data.objects.new("SUN", sun_d)
sun.rotation_euler = (math.radians(50), math.radians(-38), math.radians(-70))
col_link(sun)
fill_d = bpy.data.lights.new("FILL", "AREA")
fill_d.size = 60
fill = bpy.data.objects.new("FILL", fill_d)
fill.location = (0, -30, 26)
fill.rotation_euler = (math.radians(-60), 0, 0)
col_link(fill)
glow_d = bpy.data.lights.new("GLOW", "POINT")
glow_d.shadow_soft_size = 2.0
glow = bpy.data.objects.new("GLOW", glow_d)
col_link(glow)

world = bpy.data.worlds.new("WORLD")
scn.world = world
world.use_nodes = True
wnt = world.node_tree
bg = next(n for n in wnt.nodes if n.type == "BACKGROUND")
# EEVEE treats a world volume as blocking sun and world light: use a fog box inside the hall instead
fogmat = bpy.data.materials.new("fog")
fogmat.use_nodes = True
fnt = fogmat.node_tree
for n in list(fnt.nodes):
    fnt.nodes.remove(n)
vol = fnt.nodes.new("ShaderNodeVolumeScatter")
vol.name = "FOG"
vol.inputs["Density"].default_value = 0.004
vol.inputs["Anisotropy"].default_value = 0.55
fout = fnt.nodes.new("ShaderNodeOutputMaterial")
fnt.links.new(vol.outputs["Volume"], fout.inputs["Volume"])
fog = box("FOG_volume", (198, 118, 29.5), (0, 20, 14.9), fogmat)
fog.visible_shadow = False

# preset: sun energy, sun rgb, world rgb, world strength, fog density, fog rgb, fill energy, glow energy, glow rgb, window emit
PRESETS = {
    "warm":        (9.0, (1.0, 0.72, 0.45), (0.95, 0.62, 0.42), 0.22, 0.004, (1.0, 0.78, 0.6), 3000, 0, (1, 1, 1), 1.1),
    "dim_warm":    (5.0, (1.0, 0.7, 0.45), (0.5, 0.33, 0.24), 0.1, 0.002, (0.7, 0.5, 0.4), 1600, 600, (0.85, 0.3, 1.0), 0.8),
    "warm_bright": (18.0, (1.0, 0.8, 0.55), (1.0, 0.75, 0.55), 1.2, 0.005, (1.0, 0.85, 0.7), 16000, 0, (1, 1, 1), 9.0),
    "dust_haze":   (4.0, (1.0, 0.72, 0.45), (0.95, 0.65, 0.45), 0.14, 0.006, (1.0, 0.72, 0.5), 2200, 0, (1, 1, 1), 3.0),
    "dark_purple": (0.0, (1, 1, 1), (0.32, 0.08, 0.48), 0.35, 0.004, (0.6, 0.25, 0.85), 900, 600, (0.85, 0.3, 1.0), 0.15),
    "dark_green":  (0.6, (0.5, 0.8, 0.9), (0.04, 0.09, 0.09), 0.25, 0.002, (0.4, 0.9, 0.8), 1200, 2500, (0.35, 1.0, 0.75), 0.4),
    "red_dark":    (0.0, (1, 1, 1), (0.1, 0.02, 0.03), 0.3, 0.008, (1, 0.3, 0.3), 1500, 2500, (1.0, 0.15, 0.25), 0.3),
    "sunset_back": (0.3, (1.0, 0.7, 0.5), (1.0, 0.72, 0.55), 0.035, 0.005, (1.0, 0.72, 0.55), 40, 0, (1, 1, 1), 16.0),
    "white_void":  (0.0, (1, 1, 1), (1, 1, 1), 1.0, 0.0, (1, 1, 1), 0, 0, (1, 1, 1), 0.0),
    "black":       (0.0, (1, 1, 1), (0, 0, 0), 0.0, 0.0, (0, 0, 0), 0, 0, (1, 1, 1), 0.0),
}
light_idx = Z["light"].astype(int)
changes = [0] + [f for f in range(1, N) if light_idx[f] != light_idx[f - 1]]
fr = np.array(changes) + 1
vals = [PRESETS[meta["lights"][light_idx[f]]] for f in changes]
key(sun_d, "energy", [v[0] for v in vals], fr, "CONSTANT")
key(sun_d, "color", [v[1] for v in vals], fr, "CONSTANT")
key(fill_d, "energy", [v[6] for v in vals], fr, "CONSTANT")
key(glow_d, "energy", [v[7] for v in vals], fr, "CONSTANT")
key(glow_d, "color", [v[8] for v in vals], fr, "CONSTANT")
key(wnt, 'nodes["Background"].inputs[0].default_value', [(*v[2], 1) for v in vals], fr, "CONSTANT")
key(wnt, 'nodes["Background"].inputs[1].default_value', [v[3] for v in vals], fr, "CONSTANT")
key(fnt, 'nodes["FOG"].inputs["Density"].default_value', [v[4] for v in vals], fr, "CONSTANT")
key(fnt, 'nodes["FOG"].inputs["Color"].default_value', [(*v[5], 1) for v in vals], fr, "CONSTANT")
wb = next(n for n in window_mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
key(window_mat.node_tree, f'nodes["{wb.name}"].inputs["Emission Strength"].default_value', [v[9] for v in vals], fr, "CONSTANT")
# glow light follows the visible actors' midpoint
mids = np.zeros((N, 3))
for f in range(N):
    pts = [Z[f"pos__{a}__{RIG}"][f] for a in meta["actors"] if Z[f"vis__{a}"][f]]
    mids[f] = (np.mean(pts, axis=0) if pts else np.zeros(3)) + np.array([0, 0, 2.5])
key(glow, "location", mids)

# ------------------------------------------------------------------------------------------------- render settings
w, h = [int(x) for x in RES.split("x")]
scn.render.resolution_x, scn.render.resolution_y = w, h
scn.render.resolution_percentage = 100
engines = [i.identifier for i in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
if ENGINE == "workbench":
    scn.render.engine = "BLENDER_WORKBENCH"
else:
    scn.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    ee = scn.eevee
    ee.taa_render_samples = SAMPLES
    for attr, val in (("use_shadows", True), ("use_volumetric_shadows", True), ("volumetric_tile_size", "8"),
                      ("volumetric_end", 220.0), ("use_raytracing", True)):
        try:
            setattr(ee, attr, val)
        except Exception:
            pass
def _all_fcurves():
    for act in bpy.data.actions:
        if hasattr(act, "layers") and act.layers:
            for layer in act.layers:
                for strip in layer.strips:
                    for cb in getattr(strip, "channelbags", []):
                        yield from cb.fcurves
        elif hasattr(act, "fcurves"):
            yield from act.fcurves


def hold_for_motion_blur(jump=2.0):
    """Motion blur samples between frames. Hold every key on a shot's last frame (the next frame is another shot)
    and every location key where a part jumps more than `jump` studs (a reset, not a move), so blur never smears
    across a cut or a teleport. Returns how many keys were set to hold."""
    starts = [s["f0"] for s in meta["shots"]]
    cut_last = {float(f0) for f0 in starts[1:]}   # bake frame f0-1 sits on Blender frame f0
    held = 0
    for fc in _all_fcurves():
        kp = fc.keyframe_points
        n = len(kp)
        if n < 2:
            continue
        co = np.empty(2 * n, np.float32)
        kp.foreach_get("co", co)
        ip = np.empty(n, np.int32)
        kp.foreach_get("interpolation", ip)
        x, y = co[0::2], co[1::2]
        mask = np.isin(x, list(cut_last))
        if fc.data_path.endswith("location"):
            mask[:-1] |= np.abs(np.diff(y)) > jump
        mask &= ip != 0
        if mask.any():
            ip[mask] = 0
            kp.foreach_set("interpolation", ip)
            fc.update()
            held += int(mask.sum())
    return held


if MBLUR > 0 and ENGINE != "workbench":
    scn.render.use_motion_blur = True
    scn.render.motion_blur_shutter = MBLUR
    scn.render.motion_blur_position = "START"
    try:
        scn.eevee.motion_blur_steps = 1
    except Exception:
        pass
    print(f"[fight_build] motion blur shutter {MBLUR}: {hold_for_motion_blur()} keys held at cuts and resets")
if GLARE > 0 and ENGINE != "workbench":
    # bloom on the emissive effects only (threshold above the lit hall), Blender 5.2 compositor node group
    ng = bpy.data.node_groups.new("FX_Glare", "CompositorNodeTree")
    ng.interface.new_socket("Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    gi, go = ng.nodes.new("CompositorNodeRLayers"), ng.nodes.new("NodeGroupOutput")   # a Group Input gets no render here
    gl = ng.nodes.new("CompositorNodeGlare")
    gl.inputs["Type"].default_value = "Bloom"
    gl.inputs["Quality"].default_value = "High"
    gl.inputs["Threshold"].default_value = 0.9
    gl.inputs["Strength"].default_value = GLARE
    gl.inputs["Size"].default_value = 0.6
    ng.links.new(gi.outputs["Image"], gl.inputs["Image"])
    ng.links.new(gl.outputs[0], go.inputs[0])
    scn.compositing_node_group = ng
    print(f"[fight_build] bloom {GLARE} on highlights over 0.9")
try:
    scn.view_settings.view_transform = "Standard"
    scn.view_settings.look = "None"
    scn.view_settings.exposure = 0.0
except Exception:
    pass
scn.render.image_settings.file_format = "JPEG"
scn.render.image_settings.quality = 94
scn["sil"] = scn.get("sil", 0.0)
scn["wvm_rig"] = RIG

if OUT:
    Path(OUT).parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT), compress=True)
    print(f"[fight_build] saved {OUT}")

if RENDER:
    rd = Path(RENDER)
    rd.mkdir(parents=True, exist_ok=True)
    if FRAMES:
        a, b = [int(x) for x in FRAMES.split("-")]
    else:
        a, b = 1, N
    import time
    t0 = time.time()
    done = 0
    flist = [int(x) for x in arg("--frame-list").split(",")] if arg("--frame-list") else range(a, b + 1, EVERY)
    for f in flist:
        fp = rd / f"frame_{f:05d}.jpg"
        if fp.exists() and arg("--resume"):
            continue
        scn.frame_set(f + 1)   # bake frame f is keyed on Blender frame f + 1
        scn.render.filepath = str(fp)
        bpy.ops.render.render(write_still=True)
        done += 1
        if done % 25 == 0:
            el = time.time() - t0
            print(f"[fight_build] {done} frames, {el / done:.2f} s/frame", flush=True)
    print(f"[fight_build] rendered {done} frames in {time.time() - t0:.1f} s -> {rd}")
