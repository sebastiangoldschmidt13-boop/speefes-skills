---
name: bfs-painted-molten
description: "Turn one painted weapon picture in the hand-painted dark fantasy style (chunky slate basalt plates, molten lava seams, glowing eye, wrapped grip, iron fittings, the WoW-like weapon look) into a 3D, rigged, Roblox-ready model whose colour IS the picture's own paint. Use when the user gives a painted or concept weapon and wants it 1:1, 'the same texture as the image', 'no new texture', or molten/lava/dragon-skull weapons. Builds on the drawn weapon pipeline (bfs.shapelib, texlib, wpn_blender)."
---

# Blender Studio: painted molten weapon (copy the picture's paint)

Run from `<blender-studio>`. Library: `projects\_wpncommon\moltenlib.py` (self test: `python projects\_wpncommon\moltenlib.py`). Worked example: `projects\CJAW` (Cinderjaw). Read the drawn weapon pipeline first; this skill only adds the style steps.

## Rule: the paint is the reference
The owner wants the picture's texture, not a new one. Every colour texture is cut from the reference:
- Flat parts (head, blade, jaw): side-projected atlas over the part's box, `ml.ref_fill` pads past the outline, generated plates only as a faint grain (`ref_transfer(..., strength=1.0, detail_gain<=0.06)`). Higher gain prints black crack lines that are not in the picture.
- Round parts (haft, wrap, iron): use the SAME side projection (uv = reference px over a handle box), not a lathe unroll. Unrolls sample the outline and background and show as a dark blob.
- Small parts: mouth core and eye are crops of the picture; teeth colour = median of dark mouth pixels to median of the hottest lava pixels.
- Glow mask = `ml.heat_from_ref`; height = local luminance minus lava (painted grooves and lava low, lit rims high). The same relief drives the slab geometry (`plate`).

## Steps
1. Trace (design script): silhouette by corner colour distance at 3x, cut polygons for the parts, `ml.inflate` slabs at their own thickness.
2. Handle: measure centre and half-width per row from the mask in spike-free rows; type the table from that, never by eye. Put the grip origin (GX) on the handle's axis.
3. Check picture: draw head polygons AND the built handle outline (rasterised side view) on the reference before any build. Fix the outline there.
4. Build (versioned build script): iron `metal <= 0.15` (the paint already carries the light; high metal renders near black), atlas textures with no REPEAT.
5. Checks: `glb_report.py` (20,000 per mesh), `wpn_render.py --src <rbx glb> --out ... --kind sword` (the deliverable, no glow), `wpn_look.py` (Cycles look), then reference | look | rbx side by side.

## Detail pass (CJAW design v005/v006, build v003/v004)
- Spikes, plates and claws that the lathe core misses: reference mask minus the rasterised core (dilated 2 px) minus the head, per connected component a thin `ml.inflate` blade (T 0.07, R 7) on the handle atlas, plus a copy turned 90 deg round the haft. Watch the 20,000 cap (step_b 3, step_i 5).
- Teeth: 4-sided fangs at the painted tips (read the tips off a gridded 4x crop of the mouth), uv = `head_uv`, so they wear the painted teeth.
- Flat parts: inflate R large (48) on blades = a wedge to the edge, not a pillow. Erode masks 3 px before `ref_fill` so rim faces stop sampling haze.
- Check picture: whole-silhouette diff (red = reference only, cyan = model only) and printed IoU (CJAW v005: 0.962).
- Roblox maps: after `strip_blender_only`, `add_rbx_pbr` adds a Normal Map (texlib normals are OpenGL, Roblox's convention; dome test: green > 128 on the upper half) and a COLOURED emissive (paint x glow; a grey mask renders white outside Roblox) from the `_rbx_` copies, for both GLBs. The 3D importer makes SurfaceAppearance from glTF PBR maps; a script cannot set EmissiveMaskContent (PluginSecurity) but can set EmissiveStrength / EmissiveTint.
- Tone check: `projects\_wpncommon\tone_check.py` renders the GLB flat (base colour as emission, Standard view, ortho, pixel-aligned to the reference) and `--compare` prints mean Lab and dE per region. Equal means = the texture is right and any difference is lighting.
- Game Tool: export tiny `FX_*` marker meshes (grip, socket, mouth, hinge_a/b, eyes, throat, embers, trail ends); the server Script reads them relative to the Handle (no axis guess), deletes them, welds parts, hinges the jaw on a Motor6D, sets Tool.Grip (haft = grip up, bite = forward), plays the default slash via a `toolanim` StringValue, and hits with GetPartsInPart once per humanoid per swing. GRIP_TWEAK and JAW_OPEN_DEG are tuned in Studio.

## Sculpt pass (CJAW design v007)
- Round parts: displace each sweep vertex along its radius by the handle relief sampled at its uv (haft 0.035, grip 0.025 studs); use 32/24 sides so the relief has vertices to move.
- Rivets: small `ml.sphere` (r 0.028, 8x5) at 0.95 x the ring radius (8-sided rings: facet middles sit at 0.92 r), counts and heights read off the painting.
- Head plate relief 0.036 studs. Iron reached 19,360 tris with rivets and blades: the next addition to Iron must split the mesh.
- The white box in wpn_render close-ups is the invisible Handle part (hidden by the Tool script in game).

## Spike pass (CJAW design v008, build v005)
- Outline blades as chunky wedges (inflate T 0.13, R 9), each fanned at 0 and +-120 deg round the haft axis, so the edge view shows solid plates all round, not fins in two planes.
- Own meshes: Spikes (crown and neck, centroid above reference y 400) and Claws (pommel); the step size barely changes the count (outline vertices dominate), so split, don't coarsen. IoU drops a little (0.962 -> 0.958) as the fanned copies show in the side view.

## Checks and hand-off (2026-12-07)
- Reference match on the real export: `tone_check.py` render, then `--compare --split <row> --iou`. It prints mean Lab per region and SILHOUETTE_IOU from `moltenlib.ref_mask` (the design scripts' own mask) against the render's alpha, and writes `<out>_iou.png` (red = reference only, cyan = model only). CJAW v07: IoU 0.955 (the design script's polygon fill says 0.958), tones dE 5.0; cyan on the handle's right side = handle a little wider than the painting.
- Game Tool: `bfs-weapon-game-tool` (FX_ markers, `wpn_tool_luau.py`).
- Delivery: `bfs-final-folder` (`<Name>_Final` folder, packed .blend, zip).

## Limits (say them)
- One view: top and back faces get mirrored or smeared paint; rim faces look hazy.
- Look renders have emission, bump and bloom; the Roblox GLB has not. Neon and lights come from the Luau effect script.
- Studio import, grip twist and axis sign need the owner's yes and a test in Studio.
