"""Build the film's HD stone hall (set CINE_hall v002 and later), headless. All made here; nothing downloaded.

python -m bfs blender run bfs\\blender\\build_hd_hall.py -- [--out projects\\CINE\\sets\\CINE_hall_v002.blend]
    [--blend <saved set to look at or audit instead of building>] [--render renders\\_checks\\hdset_hall_v001]
    [--views wide-high,back-view] [--engine {cycles,eevee}] [--samples 64] [--exposure -2.8] [--fog {file,on,off}]
    [--hero {on,off}] [--report <json under projects or library>] [--audit]

Without --out nothing is saved: build, look, change, repeat.

Layout (metres): the hero stands at the origin facing -Y (the camera side). Floor tops sit just above z = 0 (the stage
adds its own ground plane at z = 0). Nave |x| < 5.15, columns at |x| = 5.5, side walls at |x| = 8, back wall with three
windows at y = 7.2, door wall at y = -12.3, ribbed vault from z = 6.55 up. Lights are SET_torch_<n> and SET_window_<n>
(a stage shot must say "keep_lights": true to get them), mist is the one object SET_fog, motes SET_dust, and the empty
ANCHOR_impact marks (0, -0.9, 0). Stones, tiles, columns and dressing share mesh data (plain linked duplicates).
"""

import json
import math
import random
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
for _p in (str(HERE), str(REPO)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bmesh  # noqa: E402
import bpy  # noqa: E402
from mathutils import Matrix, Vector, noise as mnoise  # noqa: E402
from mathutils.geometry import tessellate_polygon  # noqa: E402

import build_hd_sword as hd  # noqa: E402  (shared mesh builder, node shader, render setup)
from bfs import models, paths, saveguard  # noqa: E402

HALF_W, BACK_Y, REAR_Y = 8.0, 7.2, -12.3
COL_X, NAVE_X, AISLE_X = 5.5, 5.15, 5.85
COL_YS = (-9.0, -5.5, -2.0, 1.5, 5.0)
SPRING, ARCADE_TOP, VAULT_RISE = 4.45, 6.55, 2.65
WINDOWS = (-2.9, 0.0, 2.9)
WIN_A, WIN_SILL, WIN_SPRING, WIN_RISE = 0.75, 1.35, 4.30, 1.40
CORRIDOR = ((-4.5, 4.5), (-10.0, 3.0), (0.1, 4.5))
CLEAR_R = 3.5
ANCHOR = (0.0, -0.9, 0.0)
EXPOSURE = -2.8                       # the film stage sits between -2.1 and -3.3 EV
ATMOSPHERE = ("SET_fog", "SET_dust")
ROSE_R, ROSE_Z = 0.82, 7.60
DAIS_HALF = 4.85                      # half width of the two back steps: the braziers' feet stand on them
BRAZIER_Y = 6.00                      # all three feet on the front slabs of the upper step (y 5.52 to 6.36)
STANDING = ("HALL_brazier_", "HALL_crate_", "HALL_barrel_", "HALL_drum_", "HALL_rubble_")  # must rest on something
PANE = 0.215                          # window lattice pitch: glass colours and lead cames share it
BACKING = 0.56                        # depth of the dark sheet behind every outer wall (behind frames, glass, door)
FOG_DENSITY = 0.0042
FOG_ON_IN_FILE = False                # the film stage adds its own haze; switch SET_fog on for extra mist
# wet patches on the floor: centre x, y and radii (metres)
WET_PATCHES = ((1.75, -2.55, 1.15, 0.75), (-2.35, 0.55, 0.80, 1.30), (0.55, 2.85, 1.55, 0.80),
               (-1.70, -4.90, 1.35, 0.90), (3.55, 3.60, 0.95, 1.10), (-4.10, 3.30, 1.00, 0.80),
               (2.60, -7.20, 1.20, 1.00), (-0.40, -9.60, 1.60, 0.80))


# ------------------------------------------------------------------------------------------------------ materials

def make_materials():
    out = {}

    def new(name):
        shader = hd.Shader(f"hall_{name}")
        out[name] = shader.mat
        return shader

    def stone(name, cool, warm, dark, bump_d, damp=True, rough=(0.60, 0.88)):
        s = new(name)
        p = s.position()
        rnd = s.object_random()
        big = s.noise(p, 0.9, 4.0, 0.6)
        mid = s.noise(p, 4.5, 5.0, 0.68, 0.4)
        fine = s.noise(p, 38.0, 3.0, 0.6)
        base = s.mix(s.remap(big, 0.38, 0.64, smooth=True), cool, warm)
        base = s.mix(s.remap(mid, 0.44, 0.68, 0.0, 0.85, smooth=True), base, dark)
        light = tuple(min(c * 1.9, 1.0) for c in warm)
        base = s.mix(s.remap(fine, 0.60, 0.78, 0.0, 0.7), base, light)
        base = s.mix(s.remap(fine, 0.24, 0.40, 0.65, 0.0), base, tuple(c * 0.35 for c in dark))
        streak = s.noise(s.mapping(p, scale=(3.4, 3.4, 0.42)), 1.0, 4.0, 0.6)
        base = s.mix(s.remap(streak, 0.52, 0.74, 0.0, 0.6), base, tuple(c * 0.45 for c in cool))
        tone = s.remap(rnd, 0.0, 1.0, 0.68, 1.30)
        base = s.mix(1.0, base, s.combine(tone, tone, s.math("MULTIPLY", tone, 0.99)), "MULTIPLY")
        roughness = s.remap(mid, 0.35, 0.7, rough[0], rough[1])
        if damp:
            low = s.remap(s.math("ADD", s.separate(p)[2], s.math("MULTIPLY", big, 1.3)), 0.65, 1.55, 1.0, 0.0, True)
            base = s.mix(s.math("MULTIPLY", low, 0.62), base, (0.012, 0.019, 0.014))
            roughness = s.math("SUBTRACT", roughness, s.math("MULTIPLY", low, 0.36))
        chips = s.voronoi(s.vadd(p, s.mapping(s.noise(p, 3.0, 3.0, colour=True), scale=(0.25, 0.25, 0.25))), 5.5)
        pits = s.remap(s.voronoi(p, 31.0), 0.02, 0.30, 0.0, 1.0)
        height = s.math("ADD", s.math("MULTIPLY", chips, 0.55), s.math("MULTIPLY", mid, 0.9))
        height = s.math("ADD", height, s.math("MULTIPLY", fine, 0.22))
        height = s.math("ADD", height, s.math("MULTIPLY", pits, 0.16))
        s.principled(Base_Color=base, Roughness=roughness, Normal=s.bump(height, 0.75, bump_d))

    stone("stone", (0.100, 0.108, 0.122), (0.190, 0.165, 0.135), (0.040, 0.040, 0.042), 0.035)
    stone("trim", (0.170, 0.175, 0.185), (0.270, 0.235, 0.190), (0.075, 0.072, 0.070), 0.020, rough=(0.52, 0.80))
    stone("vault", (0.115, 0.120, 0.135), (0.180, 0.160, 0.135), (0.048, 0.047, 0.050), 0.028, damp=False)
    stone("rock", (0.085, 0.085, 0.090), (0.145, 0.125, 0.100), (0.030, 0.030, 0.030), 0.040)

    s = new("mortar")
    p = s.position()
    grit = s.noise(p, 55.0, 4.0, 0.7)
    s.principled(Base_Color=s.ramp(grit, [(0.32, (0.014, 0.012, 0.010)), (0.72, (0.075, 0.062, 0.048))]),
                 Roughness=0.95, Normal=s.bump(grit, 0.8, 0.012))

    s = new("floor")
    p = s.position()
    rnd = s.object_random()
    x, y = s.separate(p)[0], s.separate(p)[1]
    big = s.noise(p, 1.35, 5.0, 0.65, 0.5)
    mid = s.noise(p, 7.0, 4.0, 0.65)
    fine = s.noise(p, 52.0, 3.0, 0.65)
    base = s.ramp(rnd, [(0.0, (0.038, 0.044, 0.058)), (0.3, (0.092, 0.090, 0.088)), (0.55, (0.060, 0.072, 0.074)),
                        (0.8, (0.148, 0.122, 0.095)), (1.0, (0.105, 0.108, 0.120))])
    base = s.mix(s.remap(big, 0.40, 0.66, 0.0, 0.85, True), base, (0.026, 0.030, 0.026))
    base = s.mix(s.remap(mid, 0.55, 0.76, 0.0, 0.55), base, (0.185, 0.165, 0.135))
    base = s.mix(s.remap(fine, 0.62, 0.80, 0.0, 0.5), base, (0.26, 0.25, 0.23))
    base = s.mix(s.remap(fine, 0.22, 0.38, 0.6, 0.0), base, (0.008, 0.008, 0.009))
    wob = s.mapping(s.noise(p, 2.6, 4.0, colour=True), scale=(0.55, 0.55, 0.0))
    cracks = s.voronoi(s.vadd(p, wob), 1.15, feature="DISTANCE_TO_EDGE")
    crack = s.math("MULTIPLY", s.remap(cracks, 0.0, 0.011, 1.0, 0.0), s.remap(big, 0.46, 0.60))
    base = s.mix(crack, base, (0.004, 0.004, 0.004))
    warp = s.math("MULTIPLY", s.math("SUBTRACT", s.noise(p, 1.9, 5.0, 0.62), 0.5), 2.6)
    wet = 0.0
    for cx, cy, rx, ry in WET_PATCHES:
        dx = s.math("DIVIDE", s.math("SUBTRACT", x, cx), rx)
        dy = s.math("DIVIDE", s.math("SUBTRACT", y, cy), ry)
        d = s.math("SQRT", s.math("ADD", s.math("MULTIPLY", dx, dx), s.math("MULTIPLY", dy, dy)))
        blob = s.remap(s.math("ADD", d, warp), 0.55, 1.12, 1.0, 0.0, True)
        wet = s.math("MAXIMUM", wet, blob) if not isinstance(wet, float) else blob
    damp = s.math("MAXIMUM", wet, s.remap(s.noise(p, 0.55, 3.0), 0.52, 0.72, 0.0, 0.5, True))
    base = s.mix(s.math("MULTIPLY", damp, 0.27), base, (0.012, 0.017, 0.024))
    pool = s.remap(wet, 0.55, 0.92, 0.0, 1.0, True)                    # standing water in the middle of a patch
    dry = s.remap(mid, 0.35, 0.72, 0.36, 0.70)
    rough = s.math("ADD", s.math("MULTIPLY", dry, s.math("SUBTRACT", 1.0, damp)), s.math("MULTIPLY", damp, 0.17))
    rough = s.math("ADD", s.math("MULTIPLY", rough, s.math("SUBTRACT", 1.0, pool)), s.math("MULTIPLY", pool, 0.028))
    height = s.math("ADD", s.math("MULTIPLY", mid, 0.7), s.math("MULTIPLY", fine, 0.25))
    height = s.math("ADD", height, s.math("MULTIPLY", s.voronoi(p, 9.0), 0.35))
    height = s.math("SUBTRACT", height, s.math("MULTIPLY", crack, 0.7))
    strength = s.math("SUBTRACT", 0.66, s.math("MULTIPLY", pool, 0.63))
    s.principled(Base_Color=base, Roughness=rough, Normal=s.bump(height, strength, 0.016),
                 Specular_IOR_Level=s.remap(pool, 0.0, 1.0, 0.45, 1.0))

    for name, axis in (("wood", (1.3, 17.0, 17.0)), ("wood_v", (17.0, 17.0, 1.3))):
        s = new(name)
        co = s.object_coords()
        island = s.node("ShaderNodeNewGeometry").outputs["Random Per Island"]
        shift = s.vadd(co, s.combine(s.math("MULTIPLY", island, 13.0), s.math("MULTIPLY", s.object_random(), 7.0), 0.0))
        grain = s.noise(s.mapping(shift, scale=axis), 1.0, 6.0, 0.62, 1.4)
        fibre = s.noise(s.mapping(shift, scale=tuple(a * 5.5 for a in axis)), 1.0, 3.0)
        knots = s.noise(shift, 3.2, 3.0)
        base = s.ramp(grain, [(0.30, (0.012, 0.006, 0.003)), (0.48, (0.075, 0.035, 0.014)),
                              (0.56, (0.040, 0.018, 0.008)), (0.72, (0.190, 0.100, 0.042))])
        base = s.mix(s.remap(knots, 0.52, 0.72, 0.0, 0.7), base, (0.020, 0.012, 0.007))
        tone = s.remap(island, 0.0, 1.0, 0.72, 1.28)
        base = s.mix(1.0, base, s.combine(tone, tone, tone), "MULTIPLY")
        height = s.math("ADD", grain, s.math("MULTIPLY", fibre, 0.35))
        s.principled(Base_Color=base, Roughness=s.remap(knots, 0.3, 0.7, 0.48, 0.78),
                     Normal=s.bump(height, 0.55, 0.006))

    s = new("iron")
    p = s.position()
    rust = s.remap(s.noise(p, 7.0, 6.0, 0.72), 0.52, 0.68, 0.0, 1.0, True)
    hammer = s.voronoi(p, 42.0, feature="SMOOTH_F1")
    speck = s.noise(p, 90.0, 3.0)
    base = s.mix(rust, (0.055, 0.056, 0.062), s.ramp(speck, [(0.35, (0.045, 0.016, 0.006)), (0.7, (0.17, 0.062, 0.018))]))
    s.principled(Base_Color=base, Metallic=s.remap(rust, 0.0, 1.0, 0.95, 0.25),
                 Roughness=s.math("ADD", s.remap(speck, 0.3, 0.7, 0.30, 0.52), s.math("MULTIPLY", rust, 0.35)),
                 Normal=s.bump(s.math("ADD", hammer, s.math("MULTIPLY", speck, 0.3)), 0.4, 0.006))

    for name, dark, light, metal, rough in (("cloth", (0.060, 0.002, 0.008), (0.330, 0.016, 0.024), 0.0, 0.84),
                                            ("cloth_gold", (0.300, 0.165, 0.030), (0.880, 0.600, 0.150), 0.35, 0.48),
                                            ("rag", (0.018, 0.012, 0.007), (0.095, 0.060, 0.032), 0.0, 0.95)):
        s = new(name)
        co = s.object_coords()
        p = s.position()
        warp_t = s.wave(co, 46.0, distortion=1.2, detail=1.0, axis="X")
        weft_t = s.wave(co, 46.0, distortion=1.2, detail=1.0, axis="Z")
        weave = s.math("MULTIPLY", warp_t, weft_t)
        worn = s.noise(p, 2.6, 6.0, 0.68)
        base = s.mix(s.remap(worn, 0.32, 0.72, 0.0, 1.0, True), dark, light)
        base = s.mix(s.remap(weave, 0.0, 0.9, 0.35, 0.0), base, tuple(c * 0.3 for c in dark))
        s.principled(Base_Color=base, Metallic=metal, Roughness=rough, Sheen_Weight=0.35 if metal == 0 else 0.0,
                     Sheen_Tint=(*light, 1.0), Normal=s.bump(s.math("ADD", weave, s.math("MULTIPLY", worn, 1.5)),
                                                             0.5, 0.004))

    for name, stops, strength, density, sharp in (
            ("flame", [(0.0, (1.0, 0.22, 0.006)), (0.35, (1.0, 0.085, 0.001)), (0.7, (0.50, 0.014, 0.0)),
                       (1.0, (0.13, 0.001, 0.0))], 6.5, 0.66, 2.1),
            ("flame_core", [(0.0, (1.0, 0.74, 0.28)), (0.45, (1.0, 0.50, 0.060)), (1.0, (1.0, 0.16, 0.003))], 24.0,
             0.92, 1.3)):
        s = new(name)
        co = s.object_coords()
        height = s.remap(s.separate(co)[2], -0.02, 0.36)
        lick = s.noise(s.mapping(co, scale=(26.0, 26.0, 8.0)), 1.0, 3.0, 0.62, 1.1)
        weight = s.node("ShaderNodeLayerWeight", {"Blend": 0.5}).outputs["Facing"]
        body = s.math("POWER", s.math("SUBTRACT", 1.0, weight, clamp=True), sharp)
        fade = s.remap(s.math("ADD", height, s.math("MULTIPLY", s.math("SUBTRACT", lick, 0.5), 2.1)), 0.30, 1.0,
                       1.0, 0.0, True)
        alpha = s.math("MULTIPLY", s.math("MULTIPLY", body, fade), density, clamp=True)
        streak = s.remap(lick, 0.34, 0.68, 0.30, 1.65, True)
        glow = s.node("ShaderNodeEmission", {"Color": s.ramp(height, stops),
                                             "Strength": s.math("MULTIPLY", streak, strength)})
        clear = s.node("ShaderNodeBsdfTransparent")
        blend = s.node("ShaderNodeMixShader", {"Factor": alpha})
        s.nt.links.new(clear.outputs[0], blend.inputs[1])
        s.nt.links.new(glow.outputs[0], blend.inputs[2])
        s.nt.links.new(blend.outputs[0], s.out.inputs["Surface"])

    s = new("coals")
    p = s.position()
    veins = s.remap(s.voronoi(p, 23.0, feature="DISTANCE_TO_EDGE"), 0.0, 0.11, 1.0, 0.0)
    heat = s.math("MULTIPLY", veins, s.remap(s.noise(p, 8.0, 2.0), 0.35, 0.7))
    s.principled(Base_Color=(0.006, 0.005, 0.005), Roughness=0.85,
                 Emission_Color=s.ramp(heat, [(0.0, (0.0, 0.0, 0.0)), (0.3, (0.35, 0.015, 0.0)),
                                              (0.75, (1.0, 0.24, 0.01)), (1.0, (1.0, 0.62, 0.12))]),
                 Emission_Strength=14.0, Normal=s.bump(s.noise(p, 30.0, 3.0), 0.8, 0.01))

    s = new("window")                              # the film may key Emission Strength: that socket stays unlinked
    co = s.object_coords()
    sep = s.separate(co)
    pane_a = s.math("FLOOR", s.math("DIVIDE", s.math("ADD", sep[0], sep[2]), PANE))
    pane_b = s.math("FLOOR", s.math("DIVIDE", s.math("SUBTRACT", sep[0], sep[2]), PANE))
    which = s.node("ShaderNodeTexWhiteNoise", {"Vector": s.combine(pane_a, pane_b, s.math(
        "MULTIPLY", s.object_random(), 41.0))}, noise_dimensions="3D").outputs["Value"]
    ripple = s.noise(s.mapping(co, scale=(9.0, 9.0, 4.0)), 1.0, 3.0, 0.6, 1.2)
    clouds = s.noise(s.mapping(co, scale=(0.9, 0.9, 1.7)), 1.0, 4.0, 0.6, 0.6)
    colour = s.ramp(which, [(0.0, (0.048, 0.135, 0.34)), (0.5, (0.075, 0.215, 0.49)), (0.85, (0.12, 0.31, 0.62)),
                            (1.0, (0.24, 0.47, 0.76))])
    colour = s.mix(s.remap(clouds, 0.36, 0.66, 0.0, 0.88, True), (0.012, 0.034, 0.11), colour)
    moon_x = s.math("SUBTRACT", sep[0], 0.22)
    moon_z = s.math("SUBTRACT", sep[2], 4.55)
    moon = s.math("SQRT", s.math("ADD", s.math("MULTIPLY", moon_x, moon_x), s.math("MULTIPLY", moon_z, moon_z)))
    sky = s.remap(sep[2], 1.2, 5.6, 0.30, 1.0)
    level = s.math("MULTIPLY", sky, s.remap(ripple, 0.28, 0.75, 0.45, 1.35))
    level = s.math("ADD", level, s.remap(moon, 0.16, 1.15, 1.25, 0.0, True))
    tint = s.mix(s.remap(moon, 0.1, 0.8, 0.8, 0.0, True), colour, (0.55, 0.75, 0.95))
    tint = s.mix(1.0, tint, s.combine(level, level, level), "MULTIPLY")
    s.principled(Base_Color=(0.006, 0.012, 0.028), Roughness=0.12, Emission_Color=tint, Emission_Strength=6.0,
                 Normal=s.bump(ripple, 0.35, 0.01))

    s = new("lead")
    grain = s.noise(s.position(), 60.0, 3.0)
    s.principled(Base_Color=(0.022, 0.024, 0.028), Metallic=0.8, Roughness=s.remap(grain, 0.3, 0.7, 0.4, 0.65))

    s = new("candle")
    s.principled(Base_Color=(0.55, 0.43, 0.25), Roughness=0.5, Emission_Color=(1.0, 0.55, 0.18),
                 Emission_Strength=0.35)

    s = new("dust")
    s.principled(Base_Color=(0.4, 0.45, 0.55), Roughness=1.0, Emission_Color=(0.55, 0.68, 0.95),
                 Emission_Strength=0.9)

    s = new("fog")
    drift = s.remap(s.noise(s.position(), 0.33, 3.0, 0.55), 0.35, 0.7, 0.35, 1.55)
    low = s.remap(s.separate(s.position())[2], 0.1, 3.5, 1.5, 0.7)
    density = s.math("MULTIPLY", s.math("MULTIPLY", drift, low), FOG_DENSITY)
    vol = s.node("ShaderNodeVolumePrincipled", {"Color": (0.62, 0.74, 0.95), "Density": density, "Anisotropy": 0.55})
    s.nt.links.new(vol.outputs[0], s.out.inputs["Volume"])
    return out


# ------------------------------------------------------------------------------------------------------- geometry

def arch_centre(a, rise):
    c = (rise * rise - a * a) / (2.0 * a)
    return c, a + c


def arch_hw(z, a, spring, rise, grow=0.0):
    """Half width of a (pointed when rise > a) arch opening at height z, grown outward by `grow`; None above it."""
    if z <= spring:
        return a + grow
    c, r = arch_centre(a, rise)
    big, dz = r + grow, z - spring
    if dz >= big:
        return None
    w = math.sqrt(big * big - dz * dz) - c
    return w if w > 0 else None


def arch_apex(a, spring, rise, grow=0.0):
    c, r = arch_centre(a, rise)
    return spring + math.sqrt(max((r + grow) ** 2 - c * c, 0.0))


def arch_point(s, a, spring, rise, grow):
    """A point on the left curve of the arch: s = 0 at the springing, 1 at the apex."""
    c, r = arch_centre(a, rise)
    big = r + grow
    top = math.acos(max(-1.0, min(1.0, -c / big)))
    t = math.pi + (top - math.pi) * s
    return (c + big * math.cos(t), spring + big * math.sin(t))


def area_of(poly):
    return 0.5 * sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(poly, poly[1:] + poly[:1]))


def tidy(poly, tol=0.004):
    out = []
    for p in poly:
        if not out or (Vector(p) - Vector(out[-1])).length > tol:
            out.append(p)
    if len(out) > 2 and (Vector(out[0]) - Vector(out[-1])).length <= tol:
        out.pop()
    return out


def poly_stone(mb, poly, y0, y1, chamfer, mat):
    """A stone cut to a counter-clockwise (x, z) outline, from y0 (its face, toward -Y) back to y1, with a bevel."""
    poly = tidy(poly)
    if len(poly) < 3 or area_of(poly) < 0.0025:
        return
    inner = hd.inset(poly, chamfer)
    if area_of(inner) <= 0.001:
        inner = poly
    front = mb.loop([(x, y0, z) for x, z in inner])
    edge = mb.loop([(x, y0 + chamfer, z) for x, z in poly])
    back = mb.loop([(x, y1, z) for x, z in poly])
    n = len(poly)
    for i in range(n):
        j = (i + 1) % n
        dx, dz = poly[j][0] - poly[i][0], poly[j][1] - poly[i][1]
        length = math.hypot(dx, dz) or 1.0
        out = (dz / length, 0.0, -dx / length)
        mb.face([front[i], front[j], edge[j], edge[i]], mat, (out[0], -1.0, out[2]))
        mb.face([edge[i], edge[j], back[j], back[i]], mat, out)
    for ids, loop, way in ((front, inner, -1.0), (back, poly, 1.0)):
        for tri in tessellate_polygon([[Vector((x, z, 0.0)) for x, z in loop]]):
            mb.face([ids[k] for k in tri], mat, (0.0, way, 0.0))


def rough_block(mb, w, h, depth, chamfer, rough, seed, nx, nz, mat):
    """A hewn block: front at y = 0 toward -Y, an uneven face, chipped bevels, plain sides, closed back."""
    rng = random.Random(seed)
    offset = Vector((rng.uniform(0, 50), rng.uniform(0, 50), rng.uniform(0, 50)))
    grid, rim = {}, {}
    for j in range(nz + 1):
        for i in range(nx + 1):
            x = -w / 2 + chamfer + (w - 2 * chamfer) * i / nx
            z = -h / 2 + chamfer + (h - 2 * chamfer) * j / nz
            border = i in (0, nx) or j in (0, nz)
            y = mnoise.noise(Vector((x * 5.0, z * 5.0, 0.0)) + offset) * rough
            y += mnoise.noise(Vector((x * 13.0, z * 13.0, 3.0)) + offset) * rough * 0.45
            if border:
                x += rng.uniform(-0.004, 0.004) if i not in (0, nx) else rng.uniform(-0.003, 0.003)
                z += rng.uniform(-0.003, 0.003)
                y += rng.uniform(0.0, rough * 0.7) + (rng.uniform(0.008, 0.022) if rng.random() < 0.09 else 0.0)
            grid[i, j] = mb.vert((x, y, z))
    for j in range(nz):
        for i in range(nx):
            a, b, c, d = grid[i, j], grid[i + 1, j], grid[i + 1, j + 1], grid[i, j + 1]
            if rng.random() < 0.5:
                mb.face([a, b, c], mat, (0, -1, 0))
                mb.face([a, c, d], mat, (0, -1, 0))
            else:
                mb.face([a, b, d], mat, (0, -1, 0))
                mb.face([b, c, d], mat, (0, -1, 0))
    ring = [(i, 0) for i in range(nx + 1)] + [(nx, j) for j in range(1, nz + 1)] + \
           [(i, nz) for i in range(nx - 1, -1, -1)] + [(0, j) for j in range(nz - 1, 0, -1)]
    edge, back = [], []
    for i, j in ring:
        p = mb.verts[grid[i, j]]
        x = -w / 2 if i == 0 else w / 2 if i == nx else p.x
        z = -h / 2 if j == 0 else h / 2 if j == nz else p.z
        edge.append(mb.vert((x, chamfer + rng.uniform(-0.003, 0.006), z)))
        back.append(mb.vert((x, depth, z)))
    inner = [grid[k] for k in ring]
    centre = Vector((0.0, depth * 0.5, 0.0))
    mb.bridge(inner, edge, mat, centre=centre)
    mb.bridge(edge, back, mat, centre=centre)
    mb.face(back, mat, (0, 1, 0))


def sweep(mb, path, side_of, half_w, half_d, mat, chamfer=0.0, smooth=False):
    """A square-section bar along a 3D path. side_of(point, tangent) gives the section's width axis."""
    loops = []
    for i, p in enumerate(path):
        p = Vector(p)
        tangent = (Vector(path[min(i + 1, len(path) - 1)]) - Vector(path[max(i - 1, 0)])).normalized()
        side = Vector(side_of(p, tangent)).normalized()
        up = side.cross(tangent).normalized()
        c = chamfer
        if c > 0:
            ring = [(-half_w + c, -half_d), (half_w - c, -half_d), (half_w, -half_d + c), (half_w, half_d - c),
                    (half_w - c, half_d), (-half_w + c, half_d), (-half_w, half_d - c), (-half_w, -half_d + c)]
        else:
            ring = [(-half_w, -half_d), (half_w, -half_d), (half_w, half_d), (-half_w, half_d)]
        loops.append([p + side * a + up * b for a, b in ring])
    mb.loft(loops, mat, smooth=smooth)


def flat_bar(mb, points, half_w, y0, y1, mat):
    """A bar lying in the (x, z) plane along `points`, from depth y0 to y1."""
    sweep(mb, [(x, (y0 + y1) / 2.0, z) for x, z in points], lambda p, t: (-t.z, 0.0, t.x), half_w, (y1 - y0) / 2.0, mat)


def disc(r, z, sides, turn=0.0, cx=0.0, cy=0.0):
    return [(cx + math.cos(turn + 2 * math.pi * k / sides) * r, cy + math.sin(turn + 2 * math.pi * k / sides) * r, z)
            for k in range(sides)]


class Hall:
    def __init__(self, seed=7):
        self.rng = random.Random(seed)
        self.scene = bpy.context.scene
        self.mats = make_materials()
        self.groups = {}
        self.meshes = {}
        self.torches = 0

    # ---- bookkeeping
    def group(self, name):
        if name not in self.groups:
            coll = bpy.data.collections.new(f"HALL_{name}")
            self.scene.collection.children.link(coll)
            self.groups[name] = coll
        return self.groups[name]

    def mesh(self, key, mats, build, sharp=32.0):
        """The shared mesh of this key; build(mb, index) fills it the first time."""
        if key not in self.meshes:
            mb = hd.MeshBuilder()
            build(mb, {name: i for i, name in enumerate(mats)})
            self.meshes[key] = mb.mesh(f"hall_{key}", [self.mats[n] for n in mats], sharp)
        return self.meshes[key]

    def put(self, name, mesh, group, at=(0, 0, 0), turn=(0, 0, 0), scale=(1, 1, 1)):
        ob = bpy.data.objects.new(name, mesh)
        ob.location, ob.rotation_euler, ob.scale = at, turn, scale
        self.group(group).objects.link(ob)
        return ob

    def unique(self, name, mats, build, group, at=(0, 0, 0), turn=(0, 0, 0), sharp=32.0):
        mb = hd.MeshBuilder()
        build(mb, {n: i for i, n in enumerate(mats)})
        if not mb.faces:
            return None
        return self.put(name, mb.mesh(name, [self.mats[n] for n in mats], sharp), group, at, turn)

    # ---- floor
    def floor(self):
        rng = self.rng
        widths, depths = (0.50, 0.72, 0.98, 1.34), (0.60, 0.80, 1.04)
        gap = 0.018

        def tile(w, d, seed):
            def build(mb, m):
                r = random.Random(seed)
                off = Vector((r.uniform(0, 40), r.uniform(0, 40), 0))
                nx, ny, c = 6, 5, 0.014
                grid = {}
                for j in range(ny + 1):
                    for i in range(nx + 1):
                        x = -w / 2 + c + (w - 2 * c) * i / nx
                        y = -d / 2 + c + (d - 2 * c) * j / ny
                        z = mnoise.noise(Vector((x * 4.0, y * 4.0, 0)) + off) * 0.0014
                        if i in (0, nx) or j in (0, ny):
                            x += r.uniform(-0.006, 0.006)
                            y += r.uniform(-0.006, 0.006)
                            z -= r.uniform(0.0, 0.0015) + (0.006 if r.random() < 0.08 else 0.0)
                        grid[i, j] = mb.vert((x, y, z))
                for j in range(ny):
                    for i in range(nx):
                        a, b, cc, dd = grid[i, j], grid[i + 1, j], grid[i + 1, j + 1], grid[i, j + 1]
                        mb.face([a, b, cc], m["floor"], (0, 0, 1))
                        mb.face([a, cc, dd], m["floor"], (0, 0, 1))
                ring = [(i, 0) for i in range(nx + 1)] + [(nx, j) for j in range(1, ny + 1)] + \
                       [(i, ny) for i in range(nx - 1, -1, -1)] + [(0, j) for j in range(ny - 1, 0, -1)]
                edge, low = [], []
                for i, j in ring:
                    p = mb.verts[grid[i, j]]
                    x = -w / 2 if i == 0 else w / 2 if i == nx else p.x
                    y = -d / 2 if j == 0 else d / 2 if j == ny else p.y
                    edge.append(mb.vert((x, y, -0.012 - r.uniform(0.0, 0.003))))
                    low.append(mb.vert((x, y, -0.05)))
                inner = [grid[k] for k in ring]
                mb.bridge(inner, edge, m["floor"], centre=(0, 0, -0.05))
                mb.bridge(edge, low, m["floor"], centre=(0, 0, -0.03))
            return self.mesh(f"tile_{int(w * 100)}_{int(d * 100)}_{seed % 3}", ["floor"], build)

        y, number = REAR_Y, 0
        while y < BACK_Y - 0.05:
            d = rng.choice(depths)
            if BACK_Y - (y + d) < 0.35:
                d = BACK_Y - y
            x = -HALF_W - rng.uniform(0.0, 0.6)
            while x < HALF_W - 0.02:
                w = rng.choice(widths)
                x0, x1 = max(x, -HALF_W), min(x + w, HALF_W)
                if HALF_W - x1 < 0.3:
                    x1 = HALF_W
                x = x1 if x1 == HALF_W else x + w
                if x1 - x0 < 0.12:
                    continue
                if y >= 4.95 and x0 >= -(DAIS_HALF - 0.05) and x1 <= DAIS_HALF - 0.05:
                    continue                                   # under the dais
                bw = min(widths, key=lambda v: abs(v - (x1 - x0)))
                bd = min(depths, key=lambda v: abs(v - d))
                variant = rng.randrange(3)
                mesh = tile(bw, bd, 300 + int(bw * 100) * 30 + int(bd * 100) * 3 + variant)   # seed % 3 is the variant
                number += 1
                self.put(f"HALL_tile_{number:03d}", mesh, "floor",
                         ((x0 + x1) / 2 + rng.uniform(-0.004, 0.004), y + d / 2 + rng.uniform(-0.004, 0.004),
                          rng.uniform(0.0050, 0.0076)),
                         (rng.uniform(-0.0016, 0.0016), rng.uniform(-0.0016, 0.0016),
                          math.pi * rng.randrange(2) + rng.uniform(-0.006, 0.006)),
                         ((x1 - x0 - gap) / bw, (d - gap) / bd, 1.0))
            y += d

        def bed(mb, m):
            ids = mb.loop([(-HALF_W - 0.7, REAR_Y - 0.7, -0.016), (HALF_W + 0.7, REAR_Y - 0.7, -0.016),
                           (HALF_W + 0.7, BACK_Y + 0.7, -0.016), (-HALF_W - 0.7, BACK_Y + 0.7, -0.016)])
            mb.face(ids, m["mortar"], (0, 0, 1))
        self.unique("HALL_floor_bed", ["mortar"], bed, "floor")

        number = 0
        for z, y0, y1, rows in ((0.18, 4.90, 5.56, 1), (0.36, 5.52, 7.2, 2)):
            for row in range(rows):
                ya, yb = y0 + (y1 - y0) * row / rows, y0 + (y1 - y0) * (row + 1) / rows
                x = -DAIS_HALF
                while x < DAIS_HALF - 0.01:
                    w = min(rng.uniform(0.8, 1.35), DAIS_HALF - x)
                    if DAIS_HALF - (x + w) < 0.4:
                        w = DAIS_HALF - x
                    number += 1
                    self.unique(f"HALL_dais_{number:02d}", ["floor", "trim"], lambda mb, m, w=w, ya=ya, yb=yb, z=z, row=row: (
                        mb.box((0, 0, -z / 2 - 0.004), (w - 0.012, yb - ya - 0.01, z), m["floor"], 0.016),
                        mb.box((0, -(yb - ya) / 2 - 0.012, -0.035), (w - 0.03, 0.05, 0.055), m["trim"], 0.014)
                        if row == 0 else None), "floor", (x + w / 2, (ya + yb) / 2, z + rng.uniform(-0.003, 0.003)))
                    x += w

    # ---- walls
    def block(self, width, variant):
        def build(mb, m):
            nx = max(3, int(round(width / 0.19)))
            rough_block(mb, width, 0.44, 0.16, 0.020, 0.013, 1000 + int(width * 100) * 10 + variant, nx, 3, m["stone"])
        return self.mesh(f"block_{int(width * 100)}_{variant}", ["stone"], build)

    def wall(self, tag, origin, angle, u0, u1, z0, z1, openings=(), group="walls"):
        """Coursed stones on a plane. Local x runs along the wall (u), local -Y looks into the room."""
        rng, widths, gap = self.rng, (0.55, 0.75, 0.95, 1.15), 0.016
        turn = Matrix.Rotation(angle, 3, "Z")
        origin = Vector(origin)
        cut = hd.MeshBuilder()
        z, number = z0, 0
        while z < z1 - 0.04:
            h = rng.choice((0.38, 0.44, 0.44, 0.52))
            if z1 - (z + h) < 0.2:
                h = z1 - z
            top = z + h
            u = u0 - rng.uniform(0.0, 0.5)
            while u < u1 - 0.01:
                w = rng.choice(widths) * rng.uniform(0.9, 1.1)
                ua, ub = max(u, u0), min(u + w, u1)
                if u1 - ub < 0.28:
                    ub = u1
                u = ub if ub == u1 else u + w
                if ub - ua < 0.07:
                    continue

                def hits(a, b):
                    return [o for o in openings if top > o["z0"] and z < o["z1"] and b > o["u"] - o["max"]
                            and a < o["u"] + o["max"]]
                spans = [(ua, ub)]
                near = sorted(hits(ua, ub), key=lambda o: o["u"])
                if len(near) > 1:                              # one stone never answers to two openings: split it
                    mids = [(p["u"] + q["u"]) / 2 for p, q in zip(near, near[1:])]
                    marks = [ua] + [m for m in mids if ua < m < ub] + [ub]
                    spans = list(zip(marks, marks[1:]))
                for sa, sb in spans:
                    if sb - sa < 0.07:
                        continue
                    found = hits(sa, sb)
                    if found:
                        self._cut_stone(cut, found[0], sa, sb, z, top, gap)
                        continue
                    base = min(widths, key=lambda v: abs(v - (sb - sa)))
                    number += 1
                    flip = rng.random() < 0.5
                    local = Vector(((sa + sb) / 2, rng.uniform(-0.012, 0.012), (z + top) / 2))
                    self.put(f"HALL_{tag}_{number:03d}", self.block(base, rng.randrange(3)), group,
                             origin + turn @ local, (0.0, math.pi if flip else 0.0, angle),
                             ((sb - sa - gap) / base, 1.0, (h - gap) / 0.44))
            z = top
        if cut.faces:
            self.put(f"HALL_{tag}_cut", cut.mesh(f"HALL_{tag}_cut", [self.mats["stone"]]), group, origin,
                     (0.0, 0.0, angle))

        mortar = hd.MeshBuilder()
        z = z0
        while z < z1 - 1e-4:
            top = min(z + 0.11, z1)
            spans = [(u0, u1)]
            for o in openings:
                if not (top > o["z0"] + 0.05 and z < o["z1"] - 0.05):
                    continue
                values = [o["hw"](min(max(v, o["z0"]), o["z1"] - 1e-4)) for v in (z, (z + top) / 2, top)]
                values = [v for v in values if v is not None]
                if not values:
                    continue
                w = min(values) - 0.06
                if w <= 0.01:
                    continue
                spans = [s for a, b in spans for s in ((a, min(b, o["u"] - w)), (max(a, o["u"] + w), b))
                         if s[1] - s[0] > 0.01]
            for a, b in spans:
                ids = mortar.loop([(a, 0.030, z), (b, 0.030, z), (b, 0.030, top), (a, 0.030, top)])
                mortar.face(ids, 0, (0, -1, 0))
            z = top
        self.put(f"HALL_{tag}_mortar", mortar.mesh(f"HALL_{tag}_mortar", [self.mats["mortar"]]), group, origin,
                 (0.0, 0.0, angle))

    def backing(self, tag, origin, angle, u0, u1, z0, z1, openings=()):
        """A plain dark sheet behind the stones, frames and door, so no joint ever shows the void outside."""
        def build(mb, m):
            z = z0
            while z < z1 - 1e-4:
                top = min(z + 0.06, z1)
                spans = [(u0, u1)]
                for o in openings:
                    values = [o["hw"](v) for v in (z, top) if o["z0"] <= v <= o["z1"]]
                    values = [v for v in values if v is not None]
                    if not values:
                        continue
                    w = max(values)
                    spans = [s for a, b in spans for s in ((a, min(b, o["u"] - w)), (max(a, o["u"] + w), b))
                             if s[1] - s[0] > 0.004]
                for a, b in spans:
                    ids = mb.loop([(a, BACKING, z), (b, BACKING, z), (b, BACKING, top), (a, BACKING, top)])
                    mb.face(ids, m["mortar"], (0, -1, 0))
                z = top
        self.unique(f"HALL_{tag}_backing", ["mortar"], build, "walls", origin, (0.0, 0.0, angle))

    def _cut_stone(self, mb, o, ua, ub, za, zb, gap):
        """The parts of one course stone that remain outside an opening."""
        g = gap / 2
        bands = ((za, min(zb, o["z0"]), False), (max(za, o["z0"]), min(zb, o["z1"]), True),
                 (max(za, o["z1"]), zb, False))
        face = self.rng.uniform(-0.008, 0.008)
        for a, b, inside in bands:
            if b - a < 0.05:
                continue
            if not inside:
                poly_stone(mb, [(ua + g, a + g), (ub - g, a + g), (ub - g, b - g), (ua + g, b - g)], face, 0.16,
                           0.018, 0)
                continue
            zs = [a + g + (b - a - 2 * g) * i / 8 for i in range(9)]
            widths = [o["hw"](min(v, o["z1"] - 1e-4)) or 0.0 for v in zs]
            for side in (-1, 1):
                outer = ua + g if side < 0 else ub - g
                rows = []
                for v, w in zip(zs, widths):
                    edge = o["u"] + side * (w + g)
                    edge = min(max(edge, ua + g), ub - g)
                    if abs(edge - outer) > 0.035:
                        rows.append((edge, v))
                if len(rows) < 2:
                    continue
                low, high = rows[0][1], rows[-1][1]
                if side < 0:
                    poly = [(outer, low)] + rows + [(outer, high)]
                else:
                    poly = [rows[0], (outer, low), (outer, high)] + rows[:0:-1]
                poly_stone(mb, poly, face, 0.16, 0.018, 0)

    # ---- arches, windows, doors
    def arch_ring(self, mb, mat, a, spring, rise, sill, inner, outer, y0, y1, jambs=0, stones=7, gap=0.012):
        """Voussoirs (and jamb stones from `sill`) between the arch grown by `inner` and by `outer`, centred on x = 0."""
        pieces = []
        for k in range(jambs):
            z_a, z_b = sill + (spring - sill) * k / jambs, sill + (spring - sill) * (k + 1) / jambs
            extra = 0.07 if k % 2 == 0 else 0.0
            pieces.append([(-(a + inner), z_a), (-(a + inner), z_b), (-(a + outer + extra), z_b),
                           (-(a + outer + extra), z_a)])
        for k in range(stones):
            s0, s1 = k / stones, (k + 1) / stones
            steps = [s0 + (s1 - s0) * i / 3 for i in range(4)]
            pieces.append([arch_point(s, a, spring, rise, inner) for s in steps] +
                          [arch_point(s, a, spring, rise, outer) for s in reversed(steps)])
        for piece in pieces:
            if area_of(piece) < 0:
                piece = piece[::-1]
            for mirrored in (piece, [(-x, z) for x, z in reversed(piece)]):
                depth = y0 + self.rng.uniform(-0.008, 0.008)
                poly_stone(mb, hd.inset(mirrored, gap / 2), depth, y1, 0.022, mat)

    def window(self, number, uc):
        a, sill, spring, rise = WIN_A, WIN_SILL, WIN_SPRING, WIN_RISE
        at = (uc, BACK_Y, 0.0)

        def frame(mb, m):
            self.arch_ring(mb, m["trim"], a, spring, rise, sill, 0.0, 0.25, -0.13, 0.55, jambs=6, stones=7)
            self.arch_ring(mb, m["trim"], a, spring, rise, sill, 0.25, 0.33, -0.07, 0.10, jambs=0, stones=9)
            mb.box((0, 0.17, sill - 0.09), (2 * a + 0.72, 0.78, 0.18), m["trim"], 0.030)
            mb.box((0, -0.14, sill - 0.235), (2 * a + 0.50, 0.15, 0.11), m["trim"], 0.025)
            for x in (-a - 0.12, a + 0.12):
                mb.box((x, -0.12, sill - 0.37), (0.20, 0.17, 0.16), m["trim"], 0.030)
            mb.box((0, 0.39, (sill + spring + 0.12) / 2), (0.085, 0.15, spring + 0.12 - sill), m["trim"], 0.018)
            for z in (2.52, 3.52):
                mb.box((0, 0.405, z), (2 * a + 0.02, 0.10, 0.060), m["trim"], 0.014)
            for side in (-1, 1):                               # two little arches over the lancets
                pts = [(side * (a / 2 + (a / 2) * math.cos(math.pi * i / 12)),
                        spring - 0.22 + 0.46 * math.sin(math.pi * i / 12)) for i in range(13)]
                flat_bar(mb, pts, 0.030, 0.35, 0.45, m["trim"])
            cz = spring + 0.66
            flat_bar(mb, [(0.255 * math.cos(2 * math.pi * i / 20), cz + 0.255 * math.sin(2 * math.pi * i / 20))
                          for i in range(21)], 0.030, 0.35, 0.45, m["trim"])
            for k in range(4):
                t = math.pi / 4 + k * math.pi / 2
                flat_bar(mb, [(0.0, cz), (0.235 * math.cos(t), cz + 0.235 * math.sin(t))], 0.016, 0.37, 0.43, m["trim"])
            apex = arch_apex(a, spring, rise)
            for sign in (-1, 1):                               # lead cames: a diamond lattice on the glass
                first = int((-a - apex) / PANE) - 1
                for k in range(first, -first):
                    run = []
                    steps = 150
                    for i in range(steps + 1):
                        z = sill + (apex - sill) * i / steps
                        x = k * PANE - sign * z
                        w = arch_hw(z, a, spring, rise)
                        if w is not None and abs(x) < w - 0.004:
                            run.append((x, z))
                        elif run:
                            if len(run) > 2:
                                flat_bar(mb, [run[0], run[-1]], 0.0055, 0.432, 0.452, m["lead"])
                            run = []
                    if len(run) > 2:
                        flat_bar(mb, [run[0], run[-1]], 0.0055, 0.432, 0.452, m["lead"])
            for z in (sill + 0.06, 1.93, 3.02, spring - 0.24):
                flat_bar(mb, [(-a, z), (a, z)], 0.014, 0.415, 0.445, m["lead"])
        self.unique(f"HALL_window_frame_{number}", ["trim", "lead"], frame, "windows", at)

        def glass(mb, m):
            left = [(-(a + 0.04), sill - 0.02), (-(a + 0.04), spring)] + \
                   [arch_point(i / 14, a, spring, rise, 0.04) for i in range(1, 15)]
            outline = left + [(-x, z) for x, z in reversed(left[:-1])]
            outline = [outline[0]] + outline[::-1][:-1]
            ids = mb.loop([(x, 0.455, z) for x, z in outline])
            for tri in tessellate_polygon([[Vector((x, z, 0.0)) for x, z in outline]]):
                mb.face([ids[k] for k in tri], m["window"], (0, -1, 0))
        pane = self.unique(f"HALL_window_glass_{number}", ["window"], glass, "windows", at)
        pane.visible_shadow = False                            # the moon lamp outside shines through the glass
        light = bpy.data.lights.new(f"SET_window_{number}", "AREA")
        light.shape, light.size, light.size_y = "RECTANGLE", 1.45, 3.9
        light.energy, light.color = 1500.0, (0.36, 0.58, 1.0)
        light.spread = math.radians(120)
        lamp = self.put(f"SET_window_{number}", light, "lights", (uc, BACK_Y + 1.15, 4.15))
        lamp.rotation_euler = Vector((-uc * 0.06, -1.0, -0.46)).to_track_quat("-Z", "Y").to_euler()

    def rose(self):
        """A round window over the door, facing back into the hall."""
        r, cz = ROSE_R, ROSE_Z
        at, turn = (0.0, REAR_Y, 0.0), (0.0, 0.0, math.pi)

        def circle(rad, n=40):
            return [(rad * math.cos(2 * math.pi * i / n), cz + rad * math.sin(2 * math.pi * i / n)) for i in range(n)]

        def frame(mb, m):
            for k in range(14):
                t0, t1 = 2 * math.pi * k / 14, 2 * math.pi * (k + 1) / 14
                steps = [t0 + (t1 - t0) * i / 3 for i in range(4)]
                piece = [((r + 0.27) * math.cos(t), cz + (r + 0.27) * math.sin(t)) for t in steps] + \
                        [(r * math.cos(t), cz + r * math.sin(t)) for t in reversed(steps)]
                poly_stone(mb, hd.inset(piece, 0.006), -0.12 + self.rng.uniform(-0.008, 0.008), 0.5, 0.022, m["trim"])
            flat_bar(mb, circle(0.30) + circle(0.30)[:1], 0.030, 0.34, 0.44, m["trim"])
            for k in range(8):
                t = 2 * math.pi * k / 8 + math.pi / 8
                flat_bar(mb, [(0.30 * math.cos(t), cz + 0.30 * math.sin(t)), (r * math.cos(t), cz + r * math.sin(t))],
                         0.024, 0.35, 0.43, m["trim"])
        self.unique("HALL_rose_frame", ["trim"], frame, "windows", at, turn)

        def glass(mb, m):
            ids = mb.loop([(x, 0.45, z) for x, z in circle(r + 0.03)])
            mb.face(ids, m["window"], (0, -1, 0))
        pane = self.unique("HALL_rose_glass", ["window"], glass, "windows", at, turn)
        pane.visible_shadow = False
        light = bpy.data.lights.new("SET_window_4", "AREA")
        light.shape, light.size = "DISK", 1.6
        light.energy, light.color = 650.0, (0.40, 0.62, 1.0)
        light.spread = math.radians(110)
        lamp = self.put("SET_window_4", light, "lights", (0.0, REAR_Y - 0.95, ROSE_Z + 0.4))
        lamp.rotation_euler = Vector((0.0, 1.0, -0.45)).to_track_quat("-Z", "Y").to_euler()

    def door(self):
        a, spring = 1.55, 2.85
        at, turn = (0.0, REAR_Y, 0.0), (0.0, 0.0, math.pi)

        def frame(mb, m):
            self.arch_ring(mb, m["trim"], a, spring, a, 0.0, 0.0, 0.34, -0.18, 0.45, jambs=6, stones=7)
            self.arch_ring(mb, m["trim"], a, spring, a, 0.0, 0.34, 0.50, -0.09, 0.10, jambs=6, stones=9)
            for x in (-a - 0.17, a + 0.17):
                mb.box((x, -0.13, spring + 0.02), (0.56, 0.34, 0.17), m["trim"], 0.035)
                mb.box((x, -0.13, 0.13), (0.52, 0.34, 0.26), m["trim"], 0.040)
        self.unique("HALL_door_frame", ["trim"], frame, "walls", at, turn)

        def leaves(mb, m):
            plank = (a * 2) / 14
            for k in range(14):
                x0, x1 = -a + k * plank + 0.006, -a + (k + 1) * plank - 0.006
                top = [spring + math.sqrt(max((a + 0.02) ** 2 - x * x, 0.0)) for x in
                       (x0 + (x1 - x0) * i / 3 for i in range(4))]
                poly = [(x0, 0.02), (x1, 0.02)] + [(x0 + (x1 - x0) * i / 3, top[i]) for i in (3, 2, 1, 0)]
                poly_stone(mb, poly, 0.30 + self.rng.uniform(-0.008, 0.008), 0.42, 0.012, m["wood_v"])
            for z in (0.42, 1.58, 2.74):
                for side in (-1, 1):
                    mb.box((side * (a / 2 + 0.03), 0.275, z), (a - 0.10, 0.035, 0.13), m["iron"], 0.010)
                    for i in range(7):
                        x = side * (0.17 + (a - 0.30) * i / 6)
                        mb.loft([[(x + math.cos(t) * 0.032, 0.262, z + math.sin(t) * 0.032) for t in
                                  (2 * math.pi * j / 8 for j in range(8))],
                                 [(x + math.cos(t) * 0.014, 0.225, z + math.sin(t) * 0.014) for t in
                                  (2 * math.pi * j / 8 for j in range(8))]], m["iron"], cap_start=False)
            mb.box((0.0, 0.29, 2.16), (0.05, 0.05, 4.1), m["iron"], 0.012)
            for side in (-1, 1):
                x = side * 0.27
                mb.box((x, 0.26, 1.28), (0.14, 0.05, 0.14), m["iron"], 0.025)
                ring = [(x + 0.11 * math.cos(2 * math.pi * i / 18), 0.215, 1.15 + 0.11 * math.sin(2 * math.pi * i / 18))
                        for i in range(19)]
                sweep(mb, ring, lambda p, t: (0, 1, 0), 0.016, 0.016, m["iron"], 0.006)
        self.unique("HALL_door_leaves", ["wood_v", "iron"], leaves, "walls", at, turn)

    # ---- columns, arcade, vault
    def column_mesh(self):
        def build(mb, m):
            t = m["trim"]
            rng = random.Random(55)
            mb.box((0, 0, 0.11), (1.00, 1.00, 0.22), t, 0.035)
            mb.box((0, 0, 0.255), (0.90, 0.90, 0.075), t, 0.022)
            mb.loft([hd.octagon(0.40, 0.40, 0.29), hd.octagon(0.47, 0.47, 0.34), hd.octagon(0.47, 0.47, 0.37),
                     hd.octagon(0.38, 0.38, 0.42), hd.octagon(0.425, 0.425, 0.46), hd.octagon(0.37, 0.37, 0.52)], t)
            z = 0.52
            for k, h in enumerate((0.58, 0.52, 0.56, 0.50, 0.60, 0.55)):
                h = h if k < 5 else 3.86 - z
                j = rng.uniform(-0.006, 0.006)
                mb.loft([hd.octagon(0.315 + j, 0.315 + j, z + 0.006), hd.octagon(0.335 + j, 0.335 + j, z + 0.024),
                         hd.octagon(0.335 + j, 0.335 + j, z + h - 0.024), hd.octagon(0.315 + j, 0.315 + j, z + h - 0.006)], t)
                mb.loft([hd.octagon(0.29, 0.29, z - 0.008), hd.octagon(0.29, 0.29, z + 0.008)], m["mortar"])
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    cx, cy = dx * 0.345, dy * 0.345
                    mb.loft([disc(0.082, z + 0.010, 10, 0.31, cx, cy), disc(0.100, z + 0.026, 10, 0.31, cx, cy),
                             disc(0.100, z + h - 0.026, 10, 0.31, cx, cy), disc(0.082, z + h - 0.010, 10, 0.31, cx, cy)], t)
                z += h
            mb.loft([hd.octagon(0.40, 0.40, 3.84), hd.octagon(0.47, 0.47, 3.87), hd.octagon(0.47, 0.47, 3.93),
                     hd.octagon(0.37, 0.37, 3.96), hd.octagon(0.385, 0.385, 4.04), hd.octagon(0.52, 0.52, 4.22)], t)
            for k in range(-2, 3):
                for face in (-1, 1):
                    mb.box((k * 0.20, face * 0.485, 4.215), (0.105, 0.10, 0.075), t, 0.016)
                    mb.box((face * 0.485, k * 0.20, 4.215), (0.10, 0.105, 0.075), t, 0.016)
            mb.box((0, 0, 4.315), (1.08, 1.08, 0.13), t, 0.030)
            mb.box((0, 0, 4.415), (0.96, 0.96, 0.07), t, 0.018)
            for z in (1.64, 2.66):                           # iron straps
                mb.loft([hd.octagon(0.345, 0.345, z - 0.030), hd.octagon(0.355, 0.355, z - 0.022),
                         hd.octagon(0.355, 0.355, z + 0.022), hd.octagon(0.345, 0.345, z + 0.030)], m["iron"])
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    cx, cy = dx * 0.345, dy * 0.345
                    mb.loft([disc(0.108, z - 0.030, 10, 0.31, cx, cy), disc(0.108, z + 0.030, 10, 0.31, cx, cy)], m["iron"])
        return self.mesh("column", ["trim", "mortar", "iron"], build)

    def arcade(self):
        mesh = self.column_mesh()
        n = 0
        for side in (-1, 1):
            for y in COL_YS:
                n += 1
                self.put(f"HALL_column_{n:02d}", mesh, "columns", (side * COL_X, y, 0.0),
                         (0.0, 0.0, math.pi / 2 * self.rng.randrange(4)))
        stops = [REAR_Y - 0.15] + list(COL_YS) + [BACK_Y + 0.15]
        bays = []
        for a, b in zip(stops, stops[1:]):
            radius = (b - a) / 2 - (0.38 if (a in COL_YS and b in COL_YS) else 0.30)
            bays.append(((a + b) / 2, max(radius, 0.55)))
        for side in (-1, 1):
            angle = -side * math.pi / 2                       # local -Y faces the nave
            openings = []
            for k, (mid, radius) in enumerate(bays):
                u = -side * mid
                outer = radius + 0.30
                openings.append({"u": u, "z0": 0.0, "z1": SPRING + outer, "max": outer,
                                 "hw": lambda z, r=radius: arch_hw(z, r, SPRING, r, 0.30)})

                def ring(mb, m, radius=radius):
                    self.arch_ring(mb, m["trim"], radius, SPRING, radius, SPRING, 0.0, 0.34, -0.07, 0.68,
                                   jambs=0, stones=6, gap=0.014)
                    mb.box((0, 0.25, SPRING + radius + 0.17), (0.20, 0.72, 0.42), m["trim"], 0.035)
                mesh = self.mesh(f"arch_{int(radius * 100)}", ["trim"], ring)
                self.put(f"HALL_arch_{'L' if side < 0 else 'R'}{k}", mesh, "columns", (side * NAVE_X, mid, 0.0),
                         (0.0, 0.0, angle))
            u0, u1 = sorted((-side * REAR_Y, -side * BACK_Y))
            self.wall(f"arcade{'L' if side < 0 else 'R'}", (side * NAVE_X, 0.0, 0.0), angle, u0, u1, SPRING - 0.01,
                      ARCADE_TOP, openings)

            def cornice(mb, m, side=side):
                y = REAR_Y
                while y < BACK_Y - 0.01:
                    w = min(self.rng.uniform(0.9, 1.5), BACK_Y - y)
                    mb.box((side * (NAVE_X - 0.07), y + w / 2, ARCADE_TOP + 0.025), (0.30, w - 0.012, 0.11), m["trim"], 0.030)
                    mb.box((side * (NAVE_X - 0.02), y + w / 2, ARCADE_TOP - 0.075), (0.16, w - 0.012, 0.08), m["trim"], 0.022)
                    mb.box((side * (NAVE_X + 0.30), y + w / 2, ARCADE_TOP + 0.04), (0.62, w - 0.004, 0.12), m["trim"], 0.01)
                    y += w
            self.unique(f"HALL_cornice_{'L' if side < 0 else 'R'}", ["trim"], cornice, "walls")

    def vault(self):
        rng = self.rng
        a, b, z0 = NAVE_X + 0.06, VAULT_RISE, ARCADE_TOP + 0.04

        def point(t, y, lift=0.0):
            normal = Vector((b * math.cos(t), 0.0, a * math.sin(t))).normalized()
            return Vector((a * math.cos(t), y, z0 + b * math.sin(t))) - normal * lift

        def shell(mb, m):
            rows = 26
            for r in range(rows):
                t0, t1 = math.pi * r / rows, math.pi * (r + 1) / rows
                y = REAR_Y - rng.uniform(0.0, 0.8)
                while y < BACK_Y + 0.1:
                    w = rng.uniform(0.62, 1.15)
                    y0, y1 = max(y, REAR_Y - 0.2), min(y + w, BACK_Y + 0.2)
                    y += w
                    if y1 - y0 < 0.06:
                        continue
                    outer = mb.loop([point(t0, y0), point(t1, y0), point(t1, y1), point(t0, y1)])
                    dt, dy = (t1 - t0) * 0.07, min(0.028, (y1 - y0) * 0.2)
                    lift = rng.uniform(0.018, 0.040)
                    inner = mb.loop([point(t0 + dt, y0 + dy, lift), point(t1 - dt, y0 + dy, lift),
                                     point(t1 - dt, y1 - dy, lift), point(t0 + dt, y1 - dy, lift)])
                    axis = Vector((0.0, (y0 + y1) / 2, z0))
                    for i in range(4):
                        j = (i + 1) % 4
                        ids = [outer[i], outer[j], inner[j], inner[i]]
                        mb.face(ids, m["vault"], axis - mb.centre_of(ids))
                    mb.face(inner, m["vault"], axis - mb.centre_of(inner))
        self.unique("HALL_vault", ["vault"], shell, "ceiling")

        def rib(mb, m):
            pieces = 15
            for k in range(pieces):
                t0, t1 = math.pi * k / pieces + 0.003, math.pi * (k + 1) / pieces - 0.003
                path = [point(t0 + (t1 - t0) * i / 4, 0.0, 0.14) for i in range(5)]
                sweep(mb, path, lambda p, t: (0, 1, 0), 0.17, 0.14, m["trim"], 0.045)
                path = [point(t0 + (t1 - t0) * i / 4, 0.0, 0.30) for i in range(5)]
                sweep(mb, path, lambda p, t: (0, 1, 0), 0.075, 0.045, m["trim"], 0.020)
        rib_mesh = self.mesh("rib", ["trim"], rib)
        ys = [REAR_Y + 0.16] + list(COL_YS) + [BACK_Y - 0.16]
        for i, y in enumerate(ys):
            self.put(f"HALL_rib_{i}", rib_mesh, "ceiling", (0.0, y, 0.0))
            for side in (-1, 1):
                self.put(f"HALL_corbel_{i}_{'L' if side < 0 else 'R'}", self.mesh("corbel", ["trim"], lambda mb, m: (
                    mb.box((-0.05, 0, 0.0), (0.40, 0.50, 0.17), m["trim"], 0.035),
                    mb.box((-0.01, 0, -0.17), (0.30, 0.38, 0.17), m["trim"], 0.035),
                    mb.box((0.03, 0, -0.33), (0.20, 0.26, 0.15), m["trim"], 0.035))), "ceiling",
                    (side * (NAVE_X - 0.08), y, ARCADE_TOP - 0.10), (0.0, 0.0, 0.0 if side > 0 else math.pi))

        def cross(mb, m):
            for y0, y1 in zip(ys, ys[1:]):
                for flip in (False, True):
                    path = []
                    for i in range(25):
                        s = i / 24
                        t = math.pi * (1.0 - s if flip else s)
                        path.append(point(t, y0 + (y1 - y0) * s, 0.10))
                    sweep(mb, path, lambda p, t: Vector((0, 0, 1)).cross(t) if abs(t.z) < 0.99 else Vector((0, 1, 0)),
                          0.065, 0.085, m["trim"], 0.025)
                mid = point(math.pi / 2, (y0 + y1) / 2, 0.16)
                mb.loft([hd.octagon(0.10, 0.10, mid.z - 0.17), hd.octagon(0.23, 0.23, mid.z - 0.09),
                         hd.octagon(0.20, 0.20, mid.z + 0.07)], m["trim"])
                for i in range(len(mb.verts) - 24, len(mb.verts)):
                    mb.verts[i].y += mid.y
            ridge = [point(math.pi / 2, REAR_Y + (BACK_Y - REAR_Y) * i / 40, 0.07) for i in range(41)]
            sweep(mb, ridge, lambda p, t: (1, 0, 0), 0.075, 0.06, m["trim"], 0.025)
        self.unique("HALL_cross_ribs", ["trim"], cross, "ceiling")

    def aisles(self):
        """Low timber ceilings over the side aisles."""
        def beam(mb, m):
            mb.box((0, 0, 0), (HALF_W - AISLE_X + 0.5, 0.20, 0.24), m["wood"], 0.025)
            for x in (-0.95, 0.95):
                mb.box((x, 0, -0.005), (0.07, 0.225, 0.265), m["iron"], 0.010)
        mesh = self.mesh("beam", ["wood", "iron"], beam)
        for side in (-1, 1):
            y, k = REAR_Y + 0.5, 0
            while y < BACK_Y - 0.2:
                self.put(f"HALL_beam_{'L' if side < 0 else 'R'}{k:02d}", mesh, "ceiling",
                         (side * (HALF_W + AISLE_X - 0.25) / 2, y, 6.12), (0, 0, 0))
                y += 1.08
                k += 1

            def planks(mb, m, side=side):
                x = NAVE_X + 0.3
                while x < HALF_W + 0.1:
                    w = min(self.rng.uniform(0.22, 0.36), HALF_W + 0.15 - x)
                    mb.box((side * (x + w / 2), (REAR_Y + BACK_Y) / 2, 6.28 + self.rng.uniform(-0.006, 0.006)),
                           (w - 0.008, BACK_Y - REAR_Y + 0.3, 0.07), m["wood_v"], 0.008)
                    x += w
                mb.box((side * (NAVE_X + HALF_W) / 2, (REAR_Y + BACK_Y) / 2, 6.42),
                       (HALF_W - NAVE_X + 0.4, BACK_Y - REAR_Y + 0.4, 0.04), m["wood_v"], 0.0)
            self.unique(f"HALL_planks_{'L' if side < 0 else 'R'}", ["wood_v"], planks, "ceiling")

    def walls(self):
        openings = [{"u": uc, "z0": WIN_SILL - 0.16, "z1": arch_apex(WIN_A, WIN_SPRING, WIN_RISE, 0.2),
                     "max": WIN_A + 0.2, "hw": lambda z: arch_hw(z, WIN_A, WIN_SPRING, WIN_RISE, 0.2)} for uc in WINDOWS]
        self.wall("back", (0.0, BACK_Y, 0.0), 0.0, -HALF_W - 0.05, HALF_W + 0.05, 0.0, 6.5, openings)
        self.wall("backgable", (0.0, BACK_Y, 0.0), 0.0, -NAVE_X - 0.35, NAVE_X + 0.35, 6.5, 9.55, ())
        door = [{"u": 0.0, "z0": 0.0, "z1": arch_apex(1.55, 2.85, 1.55, 0.3), "max": 1.86,
                 "hw": lambda z: arch_hw(z, 1.55, 2.85, 1.55, 0.3)}]
        self.wall("rear", (0.0, REAR_Y, 0.0), math.pi, -HALF_W - 0.05, HALF_W + 0.05, 0.0, 6.5, door)
        cut = ROSE_R + 0.16
        rose = [{"u": 0.0, "z0": ROSE_Z - cut, "z1": ROSE_Z + cut, "max": cut,
                 "hw": lambda z: math.sqrt(max(cut ** 2 - (z - ROSE_Z) ** 2, 0.0)) or None}]
        self.wall("reargable", (0.0, REAR_Y, 0.0), math.pi, -NAVE_X - 0.35, NAVE_X + 0.35, 6.5, 9.55, rose)
        glass = [{"u": uc, "z0": WIN_SILL, "z1": arch_apex(WIN_A, WIN_SPRING, WIN_RISE),
                  "hw": lambda z: arch_hw(z, WIN_A, WIN_SPRING, WIN_RISE)} for uc in WINDOWS]
        self.backing("back", (0.0, BACK_Y, 0.0), 0.0, -HALF_W - 0.45, HALF_W + 0.45, -0.05, 9.75, glass)
        eye = [{"u": 0.0, "z0": ROSE_Z - ROSE_R, "z1": ROSE_Z + ROSE_R,
                "hw": lambda z: math.sqrt(max(ROSE_R ** 2 - (z - ROSE_Z) ** 2, 0.0)) or None}]
        self.backing("rear", (0.0, REAR_Y, 0.0), math.pi, -HALF_W - 0.45, HALF_W + 0.45, -0.05, 9.75, eye)
        stops = [REAR_Y] + list(COL_YS) + [BACK_Y]
        mids = [(a + b) / 2 for a, b in zip(stops, stops[1:]) if b - a > 2.8]
        for side in (-1, 1):
            angle = -side * math.pi / 2
            niches = [{"u": -side * mid, "z0": 0.95, "z1": 2.75 + 0.9, "max": 0.9,
                       "hw": lambda z: arch_hw(z, 0.70, 2.75, 0.70, 0.18)} for mid in mids]
            u0, u1 = sorted((-side * REAR_Y, -side * BACK_Y))
            self.wall(f"side{'L' if side < 0 else 'R'}", (side * HALF_W, 0.0, 0.0), angle, u0, u1, 0.0, 6.4, niches)
            self.backing(f"side{'L' if side < 0 else 'R'}", (side * HALF_W, 0.0, 0.0), angle, u0 - 0.6, u1 + 0.6,
                         -0.05, 6.6)

            def niche(mb, m):
                self.arch_ring(mb, m["trim"], 0.70, 2.75, 0.70, 1.1, 0.0, 0.24, -0.09, 0.42, jambs=4, stones=5)
                mb.box((0, 0.12, 1.02), (1.95, 0.55, 0.16), m["trim"], 0.030)
                for row in range(7):
                    z = 1.1 + row * 0.36
                    x = -0.95 + (0.22 if row % 2 else 0.0)
                    while x < 0.9:
                        mb.box((x + 0.22, 0.40, z + 0.18), (0.43, 0.10, 0.345), m["stone"], 0.022)
                        x += 0.45
                mb.box((0, 0.47, 2.35), (2.0, 0.03, 2.9), m["mortar"], 0.0)
            mesh = self.mesh("niche", ["trim", "stone", "mortar"], niche)
            for k, mid in enumerate(mids):
                self.put(f"HALL_niche_{'L' if side < 0 else 'R'}{k}", mesh, "walls", (side * HALF_W, mid, 0.0),
                         (0.0, 0.0, angle))

    # ---- fire
    def flame_mesh(self, small=False):
        """Twisted tongues of fire around a hot core; the small one is for candles."""
        def build(mb, m):
            rng = random.Random(91)
            rows, sides = (7, 8) if small else (10, 10)

            def tongue(cx, cy, radius, height, mat, phase, lean):
                loops = []
                for i in range(rows):
                    t = i / (rows - 1)
                    r = radius * math.sin(math.pi * (0.16 + 0.80 * t)) ** 0.85 * (1.0 - 0.62 * t) + 0.002
                    sx = cx + lean[0] * t * t + 0.030 * t * math.sin(7.0 * t + phase)
                    sy = cy + lean[1] * t * t + 0.024 * t * math.cos(9.0 * t + phase * 1.7)
                    loops.append([(sx + r * math.cos(2 * math.pi * k / sides) * (1 + 0.18 * math.sin(3 * k + 9 * t + phase)),
                                   sy + r * math.sin(2 * math.pi * k / sides) * (1 + 0.18 * math.cos(2 * k + 7 * t + phase)),
                                   -0.015 + height * t) for k in range(sides)])
                mb.loft(loops, mat, smooth=True)

            tongue(0.0, 0.0, 0.050, 0.23, m["flame_core"], 0.4, (0.006, 0.0))
            tongue(0.0, 0.0, 0.088, 0.33, m["flame"], 1.9, (0.012, -0.008))
            for k in range(0 if small else 5):
                a = 2 * math.pi * k / 5 + 0.5
                tongue(0.040 * math.cos(a), 0.040 * math.sin(a), rng.uniform(0.030, 0.048), rng.uniform(0.22, 0.40),
                       m["flame"], rng.uniform(0, 6), (0.045 * math.cos(a), 0.045 * math.sin(a)))
        return self.mesh("flame_small" if small else "flame", ["flame", "flame_core"], build, sharp=80.0)

    def fire_light(self, at, energy, radius):
        self.torches += 1
        light = bpy.data.lights.new(f"SET_torch_{self.torches}", "POINT")
        light.energy, light.color, light.shadow_soft_size = energy, (1.0, 0.42, 0.115), radius
        return self.put(f"SET_torch_{self.torches}", light, "lights", at)

    def flame(self, name, at, scale, turn):
        ob = self.put(name, self.flame_mesh(small=scale < 0.5), "fire", at, (0.0, 0.0, turn), (scale, scale, scale))
        ob.visible_shadow = False
        return ob

    def torch(self, wall_point, facing, energy):
        """A wall torch at `wall_point` (its iron plate), sticking out toward `facing` (a horizontal unit vector)."""
        def build(mb, m):
            iron = m["iron"]
            mb.box((0.012, 0, 0.0), (0.030, 0.17, 0.34), iron, 0.008)
            for y in (-0.055, 0.055):
                for z in (-0.13, 0.13):
                    mb.box((0.032, y, z), (0.018, 0.026, 0.026), iron, 0.008)
            sweep(mb, [(0.02, 0, -0.12), (0.10, 0, -0.14), (0.17, 0, -0.09), (0.205, 0, -0.01)],
                  lambda p, t: (0, 1, 0), 0.020, 0.012, iron, 0.004)
            sweep(mb, [(0.02, 0, 0.09), (0.12, 0, 0.10), (0.19, 0, 0.09)], lambda p, t: (0, 1, 0), 0.016, 0.010, iron)
            axis = [(0.185, 0.0, -0.20), (0.255, 0.0, 0.25)]
            direction = (Vector(axis[1]) - Vector(axis[0])).normalized()
            turn = Vector((0, 0, 1)).rotation_difference(direction).to_matrix()

            def along(s, r, sides=10):
                centre = Vector(axis[0]).lerp(Vector(axis[1]), s)
                return [centre + turn @ Vector((math.cos(2 * math.pi * k / sides) * r,
                                                math.sin(2 * math.pi * k / sides) * r, 0)) for k in range(sides)]
            mb.loft([along(0.0, 0.020), along(0.05, 0.027), along(0.75, 0.030), along(0.78, 0.022)], m["wood_v"])
            for s in (0.20, 0.50):
                mb.loft([along(s, 0.037), along(s + 0.07, 0.037)], iron)
            mb.loft([along(0.74, 0.032), along(0.79, 0.056), along(0.90, 0.062), along(0.97, 0.050)], m["rag"])
            mb.loft([along(0.86, 0.066), along(0.90, 0.070)], iron)
            for k in range(6):
                a = 2 * math.pi * k / 6
                base = Vector(axis[0]).lerp(Vector(axis[1]), 0.88) + turn @ Vector((0.068 * math.cos(a), 0.068 * math.sin(a), 0))
                tip = Vector(axis[0]).lerp(Vector(axis[1]), 1.10) + turn @ Vector((0.086 * math.cos(a), 0.086 * math.sin(a), 0))
                sweep(mb, [base, tip], lambda p, t, a=a: turn @ Vector((-math.sin(a), math.cos(a), 0)), 0.009, 0.005, iron)
        mesh = self.mesh("torch", ["iron", "wood_v", "rag"], build)
        facing = Vector(facing).normalized()
        angle = math.atan2(facing.y, facing.x)
        at = Vector(wall_point)
        self.put(f"HALL_torch_{self.torches + 1}", mesh, "fire", at, (0.0, 0.0, angle))
        tip = at + facing * 0.262 + Vector((0, 0, 0.255))
        self.flame(f"HALL_flame_{self.torches + 1}", tip, 1.0, self.rng.uniform(0, 6.28))
        self.fire_light(tip + facing * 0.10 + Vector((0, 0, 0.17)), energy, 0.10)

    def rock_meshes(self, detail=2):
        out = []
        for v in range(5):
            def build(mb, m, v=v):
                rng = random.Random(700 + v)
                bm = bmesh.new()
                bmesh.ops.create_icosphere(bm, subdivisions=detail, radius=1.0)
                squash = Vector((rng.uniform(0.8, 1.3), rng.uniform(0.7, 1.1), rng.uniform(0.45, 0.75)))
                off = Vector((rng.uniform(0, 30), rng.uniform(0, 30), rng.uniform(0, 30)))
                bm.verts.ensure_lookup_table()
                ids = []
                for vert in bm.verts:
                    p = vert.co.copy()
                    k = 1.0 + mnoise.noise(p * 1.4 + off) * 0.55
                    q = Vector((p.x * squash.x * k, p.y * squash.y * k, max(p.z * squash.z * k, -0.30)))
                    ids.append(mb.vert(q))
                for f in bm.faces:
                    mb.face([ids[x.index] for x in f.verts], m["rock"], f.calc_center_median())
                bm.free()
            out.append(self.mesh(f"rock_{v}" if detail == 2 else f"grit_{v}", ["rock"], build))
        return out

    def brazier(self, name, at):
        def build(mb, m):
            iron = m["iron"]
            for k in range(3):
                a = 2 * math.pi * k / 3 + 0.3
                c, s = math.cos(a), math.sin(a)
                sweep(mb, [(0.40 * c, 0.40 * s, 0.015), (0.31 * c, 0.31 * s, 0.10), (0.17 * c, 0.17 * s, 0.38),
                           (0.20 * c, 0.20 * s, 0.66)], lambda p, t, c=c, s=s: (-s, c, 0), 0.028, 0.020, iron, 0.008)
                mb.box((0.40 * c, 0.40 * s, 0.018), (0.10, 0.10, 0.036), iron, 0.012)
            ring = [(0.19 * math.cos(2 * math.pi * i / 20), 0.19 * math.sin(2 * math.pi * i / 20), 0.34) for i in range(21)]
            sweep(mb, ring, lambda p, t: (0, 0, 1), 0.018, 0.012, iron)
            mb.loft([disc(0.10, 0.60, 14), disc(0.24, 0.65, 14), disc(0.34, 0.76, 14), disc(0.385, 0.88, 14),
                     disc(0.40, 0.885, 14), disc(0.40, 0.915, 14), disc(0.355, 0.915, 14), disc(0.31, 0.80, 14),
                     disc(0.05, 0.76, 14)], iron)
            for k in range(14):
                a = 2 * math.pi * k / 14
                mb.box((0.40 * math.cos(a), 0.40 * math.sin(a), 0.905), (0.035, 0.035, 0.065), iron, 0.012,
                       Matrix.Rotation(a, 3, "Z"))
        self.put(name, self.mesh("brazier", ["iron"], build), "fire", at)
        rocks = self.rock_meshes_coal
        for k in range(26):
            r, a = math.sqrt(self.rng.random()) * 0.27, self.rng.uniform(0, 6.28)
            s = self.rng.uniform(0.045, 0.080)
            self.put(f"{name}_coal_{k:02d}", rocks[k % 3], "fire",
                     (at[0] + r * math.cos(a), at[1] + r * math.sin(a), at[2] + 0.825 + (0.27 - r) * 0.22),
                     (self.rng.uniform(-0.6, 0.6), self.rng.uniform(-0.6, 0.6), self.rng.uniform(0, 6.28)), (s, s, s))
        for k, (dx, dy, s) in enumerate(((0.0, 0.0, 1.85), (-0.15, 0.06, 1.25), (0.13, -0.10, 1.35), (0.06, 0.15, 1.0))):
            self.flame(f"{name}_flame_{k}", (at[0] + dx, at[1] + dy, at[2] + 0.88), s, self.rng.uniform(0, 6.28))
        self.fire_light((at[0], at[1], at[2] + 1.38), 520.0, 0.26)

    def fires(self):
        coal = []
        for v in range(3):
            source = self.rock_meshes()[v].copy()
            source.name = f"hall_coal_{v}"
            source.materials[0] = self.mats["coals"]
            coal.append(source)
        self.rock_meshes_coal = coal
        for y in (-5.5, 1.5):
            for side in (-1, 1):
                self.torch((side * (COL_X - 0.445), y, 2.30), (-side, 0.0, 0.0), 360.0)
        for side in (-1, 1):                                   # beside the door
            self.torch((side * 2.62, REAR_Y + 0.02, 2.30), (0.0, 1.0, 0.0), 440.0)
        for side in (-1, 1):                                   # deep in the aisles, between the niches
            for y in (-2.0, 4.75):
                self.torch((side * (HALF_W - 0.01), y, 2.55), (-side, 0.0, 0.0), 330.0)
        for i, side in enumerate((-1, 1)):
            self.brazier(f"HALL_brazier_{i + 1}", (side * 4.28, BRAZIER_Y, 0.36))

    # ---- cloth, iron and dressing
    def banner(self, name, at, angle, width, height, phase):
        sigil = ("......#......", ".....###.....", "....##.##....", "....#.#.#....", ".....###.....",
                 "......#......", "#...#####...#", "##.#.#.#.#.##", ".###########.", "....##.##....",
                 "....##.##....", "...###.###...", "..#########..")
        nx = 19
        cell = width / nx
        nz = int(height / cell)

        def build(mb, m):
            def pos(i, j):
                u, v = i / nx, j / nz
                low = 0.30 * (1.0 - abs(2 * u - 1)) * (1.0 - v) ** 6 * 1.0
                z = (v * height) + (0.34 * (1.0 - abs(2 * u - 1)) * max(0.0, 1.0 - v * 5.0))
                hang = 0.30 + 0.70 * (1.0 - v) ** 0.7
                y = 0.060 * math.sin(2 * math.pi * 2.15 * u + phase + 0.9 * v) * hang
                y += 0.018 * math.sin(2 * math.pi * 4.7 * u - phase * 2 + 3.1 * v) * hang
                y += 0.012 * math.sin(v * 17 + u * 5 + phase) * (1.0 - v)
                return (u * width - width / 2 + 0.012 * math.sin(v * 7 + phase) * (1 - v), y, z + low * 0.0)
            grid = [[mb.vert(pos(i, j)) for i in range(nx + 1)] for j in range(nz + 1)]
            top_row = nz - 16
            for j in range(nz):
                for i in range(nx):
                    gold = i in (1, nx - 2) or j in (nz - 4, 8)
                    si, sj = i - 3, top_row - j
                    if 0 <= sj < len(sigil) and 0 <= si < len(sigil[0]) and sigil[sj][si] == "#":
                        gold = True
                    mb.face([grid[j][i], grid[j][i + 1], grid[j + 1][i + 1], grid[j + 1][i]],
                            m["cloth_gold" if gold else "cloth"], (0, -1, 0), smooth=True)
            for k in range(0, nx, 2):                          # fringe on the lower edge
                a, b = Vector(mb.verts[grid[0][k]]), Vector(mb.verts[grid[0][k + 1]])
                mid = (a + b) / 2
                mb.box((mid.x, mid.y, mid.z - 0.035), (cell * 0.8, 0.012, 0.075), m["cloth_gold"], 0.004)
            mb.loft([[(x, -0.0 + math.cos(2 * math.pi * k / 10) * 0.024,
                       height + 0.025 + math.sin(2 * math.pi * k / 10) * 0.024) for k in range(10)]
                     for x in (-width / 2 - 0.09, width / 2 + 0.09)], m["iron"])
            for x in (-width / 2 - 0.12, width / 2 + 0.12):
                mb.box((x, 0.0, height + 0.025), (0.07, 0.07, 0.07), m["cloth_gold"], 0.022,
                       Matrix.Rotation(math.pi / 4, 3, "Y"))
            for x in (-width / 2 + 0.06, width / 2 - 0.06):
                mb.box((x, 0.075, height + 0.025), (0.035, 0.18, 0.035), m["iron"], 0.008)
        return self.unique(name, ["cloth", "cloth_gold", "iron"], build, "cloth", at, (0.0, 0.0, angle), sharp=75.0)

    def banners(self):
        n = 0
        for x, w, h, z in ((-1.45, 0.72, 3.45, 2.05), (1.45, 0.72, 3.45, 2.05), (-4.47, 0.66, 3.0, 2.35),
                           (4.47, 0.66, 3.0, 2.35)):
            n += 1
            self.banner(f"HALL_banner_{n}", (x, BACK_Y - 0.17, z), 0.0, w, h, n * 1.7)
        for x in (-3.35, 3.35):
            n += 1
            self.banner(f"HALL_banner_{n}", (x, REAR_Y + 0.18, 1.75), math.pi, 0.95, 3.9, n * 2.3)
        for side in (-1, 1):
            for y in (-3.75, 3.25):
                n += 1
                self.banner(f"HALL_banner_{n}", (side * (NAVE_X + 0.10), y, 3.30), -side * math.pi / 2, 0.95, 2.38,
                            n * 1.3)

    def link_mesh(self):
        def build(mb, m):
            path = []
            for k in range(13):
                t = 2 * math.pi * k / 12 + math.pi / 12
                c, s = math.cos(t), math.sin(t)
                path.append((0.030 * c, 0.0, 0.030 * s + (0.030 if s > 0 else -0.030)))
            sweep(mb, path, lambda p, t: (0, 1, 0), 0.0100, 0.0100, m["iron"], 0.0, smooth=False)
        return self.mesh("link", ["iron"], build)

    def chain(self, name, points, jitter=0.12):
        """Iron links strung along a polyline, every other one turned a quarter."""
        mesh = self.link_mesh()
        pitch, travelled, count = 0.088, 0.0, 0
        for a, b in zip(points, points[1:]):
            a, b = Vector(a), Vector(b)
            length = (b - a).length
            direction = (b - a).normalized()
            base = Vector((0, 0, 1)).rotation_difference(direction).to_matrix()
            while travelled < length:
                spin = Matrix.Rotation((count % 2) * math.pi / 2 + self.rng.uniform(-jitter, jitter), 3, "Z")
                self.put(f"{name}_{count:03d}", mesh, "dressing", a + direction * travelled,
                         (base @ spin).to_euler())
                travelled += pitch
                count += 1
            travelled -= length

    def chandelier(self, name, y, z):
        def build(mb, m):
            iron = m["iron"]
            for radius, high, thick in ((0.95, 0.0, 0.035), (0.50, 0.30, 0.026)):
                ring = [(radius * math.cos(2 * math.pi * i / 36), radius * math.sin(2 * math.pi * i / 36), high)
                        for i in range(37)]
                sweep(mb, ring, lambda p, t: (0, 0, 1), thick, 0.018, iron, 0.008)
            for k in range(6):
                a = 2 * math.pi * k / 6
                c, s = math.cos(a), math.sin(a)
                sweep(mb, [(0.0, 0.0, -0.05), (0.50 * c, 0.50 * s, 0.30), (0.95 * c, 0.95 * s, 0.0), (0, 0, -0.05)],
                      lambda p, t, c=c, s=s: (-s, c, 0), 0.012, 0.012, iron)
                sweep(mb, [(0.50 * c, 0.50 * s, 0.30), (0.04 * c, 0.04 * s, 0.85)],
                      lambda p, t, c=c, s=s: (-s, c, 0), 0.010, 0.010, iron)
            mb.box((0, 0, -0.07), (0.16, 0.16, 0.16), iron, 0.05)
            mb.box((0, 0, 0.88), (0.12, 0.12, 0.12), iron, 0.035)
            for k in range(12):
                a = 2 * math.pi * k / 12
                cx, cy = 0.95 * math.cos(a), 0.95 * math.sin(a)
                mb.loft([disc(0.030, 0.015, 8, 0, cx, cy), disc(0.060, 0.045, 8, 0, cx, cy),
                         disc(0.058, 0.060, 8, 0, cx, cy)], iron)
                tall = 0.13 + 0.07 * ((k * 5) % 3) / 2
                mb.loft([disc(0.025, 0.055, 8, 0, cx, cy), disc(0.023, 0.055 + tall, 8, 0, cx, cy)], m["candle"])
        self.put(name, self.mesh("chandelier", ["iron", "candle"], build), "dressing", (0.0, y, z))
        for k in range(12):
            a = 2 * math.pi * k / 12
            tall = 0.13 + 0.07 * ((k * 5) % 3) / 2
            self.flame(f"{name}_flame_{k:02d}", (0.95 * math.cos(a), y + 0.95 * math.sin(a), z + 0.065 + tall), 0.30,
                       self.rng.uniform(0, 6.28))
        self.chain(f"{name}_chain", [(0.0, y, z + 0.93), (0.0, y, ARCADE_TOP + VAULT_RISE - 0.02)], 0.05)

    def crate_mesh(self, variant):
        def build(mb, m):
            rng = random.Random(40 + variant)
            half, size = 0.35, 0.70
            mb.box((0, 0, half), (size - 0.05, size - 0.05, size - 0.05), m["wood_v"], 0.01)
            boards = 4 + variant
            for face in range(4):
                turn = Matrix.Rotation(face * math.pi / 2, 3, "Z")
                for k in range(boards):
                    h = (size - 0.02) / boards
                    mb.box(turn @ Vector((0, -half + 0.014, 0.01 + h * (k + 0.5))) ,
                           (size - 0.03, 0.026 + rng.uniform(-0.004, 0.004), h - 0.012), m["wood"], 0.007, turn)
                for x in (-half + 0.045, half - 0.045):
                    mb.box(turn @ Vector((x, -half - 0.006, half)), (0.085, 0.032, size), m["wood_v"], 0.009, turn)
                    for z in (0.05, size - 0.05, half):
                        mb.box(turn @ Vector((x, -half - 0.026, z)), (0.020, 0.012, 0.020), m["iron"], 0.006, turn)
                for z in (0.045, size - 0.045):
                    mb.box(turn @ Vector((0, -half - 0.004, z)), (size - 0.17, 0.030, 0.085), m["wood"], 0.009, turn)
                if (face + variant) % 2 == 0:
                    tilt = Matrix.Rotation(math.radians(44 if face < 2 else -44), 3, "Y")
                    mb.box(turn @ Vector((0, -half + 0.001, half)), (0.74, 0.020, 0.080), m["wood"], 0.008, turn @ tilt)
            for k in range(5):
                w = (size - 0.02) / 5
                mb.box((-half + 0.01 + w * (k + 0.5), 0, size + 0.004), (w - 0.012, size - 0.02, 0.028), m["wood_v"], 0.007)
        return self.mesh(f"crate_{variant}", ["wood", "wood_v", "iron"], build)

    def barrel_mesh(self):
        def build(mb, m):
            rng = random.Random(61)
            height, radius, staves = 0.95, 0.34, 18

            def r_at(z):
                k = (z - height / 2) / (height / 2)
                return radius * (1.0 - 0.17 * k * k)
            for s in range(staves):
                a0, a1 = 2 * math.pi * s / staves + 0.008, 2 * math.pi * (s + 1) / staves - 0.008
                out = rng.uniform(-0.004, 0.004)
                loops = []
                for i in range(8):
                    z = height * i / 7
                    r = r_at(z) + out
                    loops.append([((r - 0.035) * math.cos(a0), (r - 0.035) * math.sin(a0), z),
                                  (r * math.cos(a0), r * math.sin(a0), z),
                                  (r * 1.006 * math.cos((a0 + a1) / 2), r * 1.006 * math.sin((a0 + a1) / 2), z),
                                  (r * math.cos(a1), r * math.sin(a1), z),
                                  ((r - 0.035) * math.cos(a1), (r - 0.035) * math.sin(a1), z)])
                mb.loft(loops, m["wood_v"])
            for z in (0.07, 0.24, height - 0.24, height - 0.07):
                mb.loft([disc(r_at(z - 0.028) + 0.004, z - 0.028, 36), disc(r_at(z) + 0.016, z - 0.016, 36),
                         disc(r_at(z) + 0.016, z + 0.016, 36), disc(r_at(z + 0.028) + 0.004, z + 0.028, 36)],
                        m["iron"], cap_start=False, cap_end=False)
                for k in range(6):
                    a = 2 * math.pi * k / 6
                    mb.box(((r_at(z) + 0.02) * math.cos(a), (r_at(z) + 0.02) * math.sin(a), z), (0.014, 0.022, 0.022),
                           m["iron"], 0.006, Matrix.Rotation(a, 3, "Z"))
            top = height - 0.05
            for k in range(5):
                x = -0.24 + 0.12 * k
                depth = 2 * math.sqrt(max((r_at(top) - 0.02) ** 2 - (abs(x) + 0.04) ** 2, 0.01))
                mb.box((x, 0, top), (0.112, depth, 0.03), m["wood"], 0.006)
        return self.mesh("barrel", ["wood", "wood_v", "iron"], build)

    def dressing(self):
        rng = self.rng
        crates = [self.crate_mesh(v) for v in range(2)]
        # (x, y, z, scale, turn in degrees)
        for i, (x, y, z, s, t) in enumerate((
                (-6.55, 5.95, 0.0, 1.15, 8), (-7.30, 5.00, 0.0, 0.95, -14), (-6.56, 5.94, 0.825, 0.76, 31),
                (6.85, 4.20, 0.0, 1.00, 22), (7.25, 3.35, 0.0, 0.75, -5), (-6.75, -0.65, 0.0, 0.90, 41),
                (-6.74, -0.64, 0.646, 0.58, 12), (6.60, -4.30, 0.0, 1.10, -19), (6.61, -4.32, 0.789, 0.70, 15),
                (7.10, -5.30, 0.0, 0.72, 55), (-7.05, -8.10, 0.0, 1.05, -33), (6.30, -10.90, 0.0, 1.00, 9),
                (-5.95, 3.45, 0.0, 0.62, 27), (5.38, 6.50, 0.0, 0.80, -18), (-5.36, 6.58, 0.0, 0.72, 12))):
            self.put(f"HALL_crate_{i:02d}", crates[i % 2], "dressing", (x, y, z), (0, 0, math.radians(t)), (s, s, s))
        barrel = self.barrel_mesh()
        for i, (x, y, s, t) in enumerate((
                (-7.30, 3.70, 1.05, 0), (-6.55, 4.25, 0.92, 40), (7.30, 6.35, 1.05, 80), (6.50, 6.45, 0.95, 20),
                (6.95, -0.35, 1.0, 140), (-7.25, -4.55, 1.0, 200), (-6.50, -5.00, 0.88, 260), (-6.15, -10.90, 1.0, 30),
                (7.20, -8.30, 0.95, 10), (-7.30, 1.05, 0.9, 120))):
            self.put(f"HALL_barrel_{i:02d}", barrel, "dressing", (x, y, 0.004), (0, 0, math.radians(t)), (s, s, s))
        self.put("HALL_barrel_fallen", barrel, "dressing", (6.45, 0.55, 0.325), (math.pi / 2, 0, math.radians(52)),
                 (0.95, 0.95, 0.95))

        drum = self.mesh("drum", ["trim"], lambda mb, m: mb.loft([hd.octagon(0.31, 0.31, -0.30), hd.octagon(0.34, 0.34, -0.27),
                                                                  hd.octagon(0.34, 0.34, 0.27), hd.octagon(0.31, 0.31, 0.30)], m["trim"]))
        self.put("HALL_drum_a", drum, "dressing", (-6.55, 2.30, 0.335), (math.pi / 2, math.radians(9), math.radians(63)))
        self.put("HALL_drum_b", drum, "dressing", (-7.05, 1.90, 0.28), (math.radians(8), math.radians(-6), 0.4),
                 (0.95, 0.95, 0.9))

        rocks, grit = self.rock_meshes(), self.rock_meshes(detail=1)
        number = 0

        def scatter(cx, cy, rx, ry, count, small, big, z=0.0):
            nonlocal number
            for _ in range(count):
                x, y = cx + rng.gauss(0, rx), cy + rng.gauss(0, ry)
                x = min(max(x, -HALF_W + 0.1), HALF_W - 0.1)
                y = min(max(y, REAR_Y + 0.1), BACK_Y - 0.1)
                s = small + (big - small) * rng.random() ** 2.6
                if abs(x) < 4.75 and y < 3.4:
                    s = min(s, 0.035)                         # only grit inside the camera corridor
                if math.hypot(x, y) < CLEAR_R + 0.15:
                    continue
                if abs(x) < DAIS_HALF + 0.1 and y > 4.8:
                    continue
                number += 1
                self.put(f"HALL_rubble_{number:03d}", rng.choice(rocks if s > 0.04 else grit), "dressing",
                         (x, y, z + s * 0.22),
                         (rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0, 6.28)), (s, s, s))

        for side in (-1, 1):
            for y in COL_YS:
                scatter(side * 6.02, y + rng.uniform(-0.5, 0.5), 0.16, 0.45, 13, 0.018, 0.13)
            scatter(side * 7.70, -2.0, 0.18, 4.8, 80, 0.020, 0.17)
            scatter(side * 7.40, 6.60, 0.40, 0.35, 30, 0.035, 0.27)
            scatter(side * 4.85, -2.0, 0.22, 4.5, 60, 0.010, 0.034)
            scatter(side * 4.70, 4.30, 0.35, 0.35, 22, 0.012, 0.075)
        scatter(-5.9, -11.5, 0.8, 0.35, 40, 0.03, 0.26)
        scatter(4.6, -11.7, 0.9, 0.30, 26, 0.02, 0.16)
        scatter(0.0, 0.0, 3.8, 5.0, 140, 0.006, 0.019)

        k = 0
        for side in (-1, 1):
            for y, low in ((-7.25, 3.4), (-0.25, 4.1), (5.9, 3.7)):
                x = side * (NAVE_X - 0.22)
                k += 1
                self.chain(f"HALL_chain_{k}", [(x, y, ARCADE_TOP - 0.02), (x, y, low + (side > 0) * 0.35)])
                self.put(f"HALL_hook_{k}", self.mesh("hook", ["iron"], lambda mb, m: (
                    sweep(mb, [(0, 0, 0.0), (0.0, 0, -0.10), (0.07, 0, -0.17), (0.13, 0, -0.10), (0.12, 0, -0.05)],
                          lambda p, t: (0, 1, 0), 0.016, 0.016, m["iron"], 0.006))), "dressing",
                    (x, y, low + (side > 0) * 0.35))
        for side in (-1, 1):
            pts = []
            for i in range(17):
                s = i / 16
                x = side * (6.05 + 1.9 * s)
                pts.append((x, -2.0 + side * 0.3 * s, 4.35 - 1.1 * math.sin(math.pi * s) + 0.5 * s))
            self.chain(f"HALL_sag_{'L' if side < 0 else 'R'}", pts, 0.2)
        pts = [(-5.85 - 0.9 * s - 0.35 * math.sin(7 * s), 4.0 - 2.6 * s, 0.032) for s in (i / 20 for i in range(21))]
        self.chain("HALL_floorchain", pts, 0.5)
        self.chandelier("HALL_chandelier_a", -4.4, 6.15)
        self.chandelier("HALL_chandelier_b", 4.6, 6.10)

    def atmosphere(self):
        rng = self.rng

        def motes(mb, m):
            for _ in range(420):
                if rng.random() < 0.72:
                    x, y = rng.uniform(-4.4, 4.4), rng.uniform(3.65, 6.8)
                else:
                    x, y = rng.choice((-1, 1)) * rng.uniform(4.75, 7.6), rng.uniform(-9.0, 6.5)
                z = rng.uniform(0.35, 5.2)
                r = rng.uniform(0.0012, 0.0034)
                ids = [mb.vert((x + dx * r, y + dy * r, z + dz * r)) for dx, dy, dz in
                       ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
                for a in (0, 1):
                    for b in (2, 3):
                        for c in (4, 5):
                            tri = [ids[a], ids[b], ids[c]]
                            mb.face(tri, m["dust"], mb.centre_of(tri) - Vector((x, y, z)))
        dust = self.unique("SET_dust", ["dust"], motes, "atmosphere")
        dust.visible_shadow = False

        def fog(mb, m):
            mb.box((0.0, (REAR_Y + BACK_Y) / 2, 4.75), (2 * HALF_W - 0.04, BACK_Y - REAR_Y - 0.04, 9.4), m["fog"])
        self.unique("SET_fog", ["fog"], fog, "atmosphere")

    def anchor(self):
        empty = bpy.data.objects.new("ANCHOR_impact", None)
        empty.empty_display_type, empty.empty_display_size = "PLAIN_AXES", 0.4
        empty.location = ANCHOR
        self.group("anchors").objects.link(empty)

    def scene_settings(self):
        scene = self.scene
        world = bpy.data.worlds.new("hall_world")
        world.use_nodes = True
        bg = next(n for n in world.node_tree.nodes if n.type == "BACKGROUND")
        bg.inputs["Color"].default_value = (0.004, 0.006, 0.012, 1.0)
        scene.world = world
        hd.setup_render(scene, "eevee", 48, (1920, 1080), EXPOSURE)
        if hasattr(scene.eevee, "shadow_pool_size"):
            scene.eevee.shadow_pool_size = "512"

    def build(self):
        self.floor()
        self.walls()
        for i, uc in enumerate(WINDOWS):
            self.window(i + 1, uc)
        self.rose()
        self.door()
        self.arcade()
        self.vault()
        self.aisles()
        self.fires()
        self.banners()
        self.dressing()
        self.atmosphere()
        self.anchor()
        self.scene_settings()
        bpy.context.view_layer.update()


# --------------------------------------------------------------------------------------------------------- audit

def _tri_box(tri, centre, half):
    """Separating-axis test of a triangle against an axis-aligned box."""
    pts = [p - centre for p in tri]
    for axis in range(3):
        vals = [p[axis] for p in pts]
        if min(vals) > half[axis] or max(vals) < -half[axis]:
            return False
    edges = (pts[1] - pts[0], pts[2] - pts[1], pts[0] - pts[2])
    normal = edges[0].cross(edges[1])
    for axis in [normal] + [e.cross(Vector(u)) for e in edges for u in ((1, 0, 0), (0, 1, 0), (0, 0, 1))]:
        if axis.length_squared < 1e-14:
            continue
        vals = [p.dot(axis) for p in pts]
        reach = sum(half[i] * abs(axis[i]) for i in range(3))
        if min(vals) > reach or max(vals) < -reach:
            return False
    return True


def _distance_2d(tri):
    """Horizontal distance from the Z axis to a triangle (0 when the axis passes through it)."""
    pts = [Vector((p.x, p.y)) for p in tri]
    signs = []
    best = 1e9
    for a, b in zip(pts, pts[1:] + pts[:1]):
        edge = b - a
        signs.append(edge.x * -a.y - edge.y * -a.x)
        t = 0.0 if edge.length_squared < 1e-12 else max(0.0, min(1.0, -a.dot(edge) / edge.length_squared))
        best = min(best, (a + edge * t).length)
    if all(s > 1e-9 for s in signs) or all(s < -1e-9 for s in signs):
        return 0.0
    return best


def _fibonacci(count):
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(count):
        z = 1.0 - 2.0 * (i + 0.5) / count
        r = math.sqrt(1.0 - z * z)
        yield Vector((math.cos(golden * i) * r, math.sin(golden * i) * r, z))


def audit(scene, rays=700):
    """Facts about the open set: clearances, floor height, holes seen from the camera corridor, counts."""
    bpy.context.view_layer.update()
    meshes = [o for o in scene.objects if o.type == "MESH" and o.name not in ATMOSPHERE]
    (x0, x1), (y0, y1), (z0, z1) = CORRIDOR
    centre = Vector(((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
    half = Vector(((x1 - x0) / 2, (y1 - y0) / 2, (z1 - z0) / 2))
    corridor, radius, floor_top = [], [], -1e9
    nearest = 1e9
    for ob in meshes:
        mw = ob.matrix_world
        box = [mw @ Vector(c) for c in ob.bound_box]
        lo = Vector([min(p[i] for p in box) for i in range(3)])
        hi = Vector([max(p[i] for p in box) for i in range(3)])
        near_x = max(lo.x, -hi.x, 0.0) if lo.x > 0 or hi.x < 0 else 0.0
        near_y = max(lo.y, -hi.y, 0.0) if lo.y > 0 or hi.y < 0 else 0.0
        in_box = all(lo[i] <= centre[i] + half[i] and hi[i] >= centre[i] - half[i] for i in range(3))
        in_ring = math.hypot(near_x, near_y) < CLEAR_R and hi.z > 0.1 and lo.z < 4.5
        in_floor = math.hypot(near_x, near_y) < CLEAR_R and lo.z < 0.1
        if not (in_box or in_ring or in_floor):
            continue
        me = ob.data
        me.calc_loop_triangles()
        verts = [mw @ v.co for v in me.vertices]
        if in_floor:
            floor_top = max([floor_top] + [v.z for v in verts if v.z < 0.1 and math.hypot(v.x, v.y) < CLEAR_R])
        if not (in_box or in_ring):
            continue
        hit_box = hit_ring = False
        for lt in me.loop_triangles:
            tri = [verts[i] for i in lt.vertices]
            if in_box and not hit_box and _tri_box(tri, centre, half):
                hit_box = True
            if in_ring and not hit_ring and max(p.z for p in tri) > 0.1 and min(p.z for p in tri) < 4.5:
                d = _distance_2d(tri)
                nearest = min(nearest, d)
                hit_ring = d < CLEAR_R
            if (hit_box or not in_box) and (hit_ring or not in_ring):
                break
        if hit_box:
            corridor.append(ob.name)
        if hit_ring:
            radius.append(ob.name)

    hidden = [o for o in scene.objects if o.name in ATMOSPHERE]
    was = [o.hide_viewport for o in hidden]
    for o in hidden:
        o.hide_viewport = True
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    unsupported, standing = [], 0
    for ob in scene.objects:                 # things that stand: every lowest point is on the floor or on a solid
        if ob.type != "MESH" or not ob.name.startswith(STANDING) or "_coal_" in ob.name or "_flame_" in ob.name:
            continue
        standing += 1
        verts = [ob.matrix_world @ v.co for v in ob.data.vertices]
        lowest = min(v.z for v in verts)
        if lowest <= 0.03:
            continue
        for v in (p for p in verts if p.z <= lowest + 0.004):
            start, held = v.z + 0.03, False                  # from just above, so a foot sunk a few mm still counts
            for _ in range(12):
                hit, point, _, _, other, _ = scene.ray_cast(depsgraph, Vector((v.x, v.y, start)),
                                                            Vector((0.0, 0.0, -1.0)), distance=start - v.z + 0.07)
                if not hit:
                    break
                if other.name != ob.name:
                    held = True
                    break
                start = point.z - 0.0005                     # its own surface: look further down
            if not held:
                unsupported.append(ob.name)
                break
    eyes = [(x, y, z) for x in (-4.4, 0.0, 4.4) for y in (-9.9, -5.0, -0.5, 2.9) for z in (0.15, 1.7, 5.1)]
    misses, cast, examples = 0, 0, []
    for eye in eyes:
        for direction in _fibonacci(rays):
            cast += 1
            if not scene.ray_cast(depsgraph, Vector(eye), direction)[0]:
                misses += 1
                if len(examples) < 8:
                    examples.append({"from": list(eye), "toward": [round(v, 3) for v in direction]})
    for o, state in zip(hidden, was):
        o.hide_viewport = state

    all_meshes = [o for o in scene.objects if o.type == "MESH"]
    lights = {o.name: {"type": o.data.type, "energy_w": round(o.data.energy, 1), "at": [round(v, 3) for v in o.location]}
              for o in scene.objects if o.type == "LIGHT"}
    anchor = scene.objects.get("ANCHOR_impact")
    unique = {o.data.name for o in all_meshes}
    atmosphere = {name: None if (ob := scene.objects.get(name)) is None else
                  {"type": ob.type, "hidden_in_render": ob.hide_render} for name in ATMOSPHERE}
    keyable = {}
    for name in ("hall_window",):
        mat = bpy.data.materials.get(name)
        if mat is not None:
            node = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            socket = node.inputs["Emission Strength"]
            keyable[name] = {"unlinked": not socket.is_linked, "value": round(socket.default_value, 3)}
    flames = [o for o in all_meshes if o.data.name.startswith("hall_flame")]
    glass = [o for o in all_meshes if "_glass" in o.name]
    return {
        "standing_objects": standing, "unsupported_objects": sorted(unsupported),
        "atmosphere": atmosphere, "keyable_emission": keyable, "flames": len(flames),
        "flames_that_cast_shadows": sum(o.visible_shadow for o in flames),
        "glass_panes": len(glass), "glass_that_casts_shadows": sum(o.visible_shadow for o in glass),
        "cameras": sum(o.type == "CAMERA" for o in scene.objects),
        "corridor_box": CORRIDOR, "corridor_intrusions": sorted(corridor), "clear_radius_m": CLEAR_R,
        "clear_radius_intrusions": sorted(radius), "nearest_solid_in_radius_check_m": None if nearest > 1e8 else round(nearest, 3),
        "floor_top_max_m": round(floor_top, 4), "rays_cast": cast, "rays_without_a_hit": misses, "miss_examples": examples,
        "triangles": hd.triangle_count(all_meshes), "mesh_objects": len(all_meshes), "unique_meshes": len(unique),
        "lights": lights, "anchor": None if anchor is None else [round(v, 4) for v in anchor.location],
        "materials": sorted({m.name for o in all_meshes for m in o.data.materials if m}),
    }


# ------------------------------------------------------------------------------------------------------- pictures

VIEWS = {  # name: (camera, target, lens, hero shown, f-stop or None)
    "wide-high": ((0.0, -8.93, 5.11), (0.0, 0.0, 0.95), 32, True, None),
    "eye-mid": ((0.35, -6.4, 1.55), (0.0, 7.0, 2.35), 32, True, None),
    "low-angle": ((-1.55, -3.35, 0.28), (0.25, 1.0, 1.85), 24, True, None),
    "side-right": ((-3.9, -3.4, 1.75), (6.0, 0.9, 2.1), 26, True, None),
    "side-left": ((4.1, 1.9, 2.1), (-6.0, -2.4, 2.1), 26, False, None),
    "back-view": ((0.9, 2.7, 1.75), (-0.15, -12.0, 2.75), 28, True, None),
    "corner-high": ((4.35, -9.85, 4.35), (-2.2, 3.0, 1.3), 24, True, None),
    "up-vault": ((-0.7, -7.6, 0.55), (0.15, 1.5, 6.0), 20, False, None),
    "close-hero": ((0.55, -2.75, 1.55), (0.0, 0.0, 1.48), 85, True, 1.8),
    "window": ((-0.9, 0.9, 1.9), (-2.35, 7.2, 3.1), 48, False, None),
    "props": ((3.9, 2.55, 2.05), (7.1, 4.45, 0.45), 28, False, None),
    "torch": ((2.6, -0.45, 2.15), (5.25, 1.55, 2.5), 55, False, None),
    "brazier": ((2.1, 2.7, 1.5), (4.35, 6.05, 1.25), 50, False, None),
    "floor": ((0.2, -5.2, 1.05), (0.6, -1.4, 0.0), 35, False, None),
    "dais-right": ((4.95, 2.9, 1.15), (4.35, 5.9, 0.62), 40, False, None),
    "dais-left": ((-4.95, 2.9, 1.15), (-4.35, 5.9, 0.62), 40, False, None),
}


def add_hero(scene, pose="blade-high"):
    """The owner's character with the hero sword, in memory, for the check pictures only."""
    import animate as blender_animate                       # bfs/blender/animate.py: the real hold()
    import apply_clip
    from bfs import animate, bonemap, clips

    path = models.resolve("main:minecraft", "acting")
    with bpy.data.libraries.load(str(path), link=False) as (src, dst):
        dst.objects = list(src.objects)
    kept = [o for o in dst.objects if o is not None and o.type not in {"CAMERA", "LIGHT"}]
    for ob in kept:
        scene.collection.objects.link(ob)
    bpy.context.view_layer.update()
    arm = next(o for o in kept if o.type == "ARMATURE")
    _, data = bonemap.detect(b.name for b in arm.data.bones)
    plan = {"schema": "bs.animation.v1", "seconds": 1.0, "start": {"at": [0.0, 0.0], "facing_deg": 8},
            "steps": [{"at_s": 0.0, "pose": pose, "hold_s": 10}, {"at_s": 0.0, "hold": "hero-sword", "hand": "R"}]}
    built = animate.compile_plan(plan, blender_animate.leg_length(arm, data), clip_id="hallcheck")
    apply_clip.apply_plan(arm, clips.bone_plan(built["clip"]), 1, False)
    before = set(scene.collection.objects)
    for event in built["props"]:
        blender_animate.hold(arm, data, event, animate.FPS)
    extra = [o for o in scene.collection.objects if o not in before]
    for ob in extra:
        ob.animation_data_clear()               # the held prop keys its visibility; a picture without the hero hides it
        ob.hide_render = ob.hide_viewport = False
    scene.frame_set(20)
    bpy.context.view_layer.update()
    lamps = []
    for name, at, power, size, colour in (("check_key", (-2.4, -2.6, 3.1), 220.0, 0.5, (1.0, 0.86, 0.68)),
                                          ("check_rim", (2.1, 1.9, 2.8), 260.0, 0.35, (0.38, 0.66, 1.0))):
        light = bpy.data.lights.new(name, "AREA")
        light.energy, light.size, light.color = power, size, colour
        ob = bpy.data.objects.new(name, light)
        ob.location = at
        scene.collection.objects.link(ob)
        hd.look_at(ob, (0.0, 0.0, 1.1))
        lamps.append(ob)
    return kept + extra + lamps


def render_views(scene, folder, views, engine, samples, exposure, hero, fog):
    info = hd.setup_render(scene, engine, samples, (960, 540), exposure)
    if hasattr(scene.eevee, "shadow_pool_size"):
        scene.eevee.shadow_pool_size = "512"
    mist = scene.objects.get("SET_fog")
    if mist is not None and fog != "file":
        mist.hide_render = fog == "off"
    info["fog"] = None if mist is None else ("off" if mist.hide_render else "on")
    cast = add_hero(scene) if hero == "on" else []
    cam = bpy.data.objects.new("hall_check_cam", bpy.data.cameras.new("hall_check_cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    states = {ob: ob.hide_render for ob in cast}
    times = {}
    for name in views:
        at, target, lens, with_hero, fstop = VIEWS[name]
        cam.location, cam.data.lens = at, lens
        cam.data.clip_start, cam.data.clip_end = 0.05, 200.0
        cam.data.dof.use_dof = fstop is not None
        if fstop is not None:
            cam.data.dof.aperture_fstop = fstop
            cam.data.dof.focus_distance = (Vector(target) - Vector(at)).length - 0.2
        hd.look_at(cam, target)
        for ob in cast:
            ob.hide_render = states[ob] or not with_hero
        scene.render.filepath = str(hd.picture_path(folder, f"{name}_{engine}"))
        start = time.time()
        bpy.ops.render.render(write_still=True)
        times[name] = round(time.time() - start, 2)
    info["seconds"] = times
    info["hero"] = hero
    return info


def main():
    opts = hd.parse_args({"out": None, "blend": None, "render": None, "views": ",".join(VIEWS), "engine": "cycles",
                          "samples": "64", "exposure": str(EXPOSURE), "report": None, "seed": "7", "fog": "file",
                          "hero": "on"}, flags=("audit",))
    for key in ("out", "report"):
        if opts[key]:
            saveguard.check_write_path(opts[key])
    if opts["out"] and Path(opts["out"]).suffix.lower() != ".blend":
        raise SystemExit("--out must be a .blend")
    views = [v for v in opts["views"].split(",") if v]
    if [v for v in views if v not in VIEWS] or opts["engine"] not in ("cycles", "eevee") or \
            opts["fog"] not in ("file", "on", "off") or opts["hero"] not in ("on", "off"):
        raise SystemExit(f"--views from {', '.join(VIEWS)}; --engine cycles|eevee; --fog file|on|off; --hero on|off")
    started = time.time()
    if opts["blend"]:
        bpy.ops.wm.open_mainfile(filepath=str(Path(opts["blend"]).resolve()))
    else:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        hall = Hall(int(opts["seed"]))
        hall.build()
        mist = bpy.data.objects["SET_fog"]
        mist.hide_render = mist.hide_viewport = not FOG_ON_IN_FILE
    report = {"schema": "bfs.hd-hall.v1", "build_seconds": round(time.time() - started, 2)}
    if opts["audit"]:
        report["audit"] = audit(bpy.context.scene)
    report["triangles"] = hd.triangle_count([o for o in bpy.context.scene.objects if o.type == "MESH"])
    if opts["out"]:
        report["saved"] = str(saveguard.safe_save_as(opts["out"]))
        report["bytes"] = Path(report["saved"]).stat().st_size
    if opts["render"]:
        report["render"] = render_views(bpy.context.scene, opts["render"], views, opts["engine"],
                                        int(opts["samples"]), float(opts["exposure"]), opts["hero"], opts["fog"])
    if opts["report"]:
        saveguard.prepare_write(opts["report"]).write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("BFS_HD_HALL_OK", json.dumps(report))


if __name__ == "__main__":
    main()
