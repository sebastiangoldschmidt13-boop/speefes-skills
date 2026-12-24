---
name: bfs-arcade-look
description: "Give a Blender scene the arcade game look: flat token colours (cyan or gold), a darker bottom band, an inverted-hull ink outline at the icon stroke weight and a hard ink shadow, rendered headless in Blender 5.x with a JSON report. Use when a prop, sign or character in Blender Studio must match the Roblox arcade UI and icons, or when a proof still of the arcade look is wanted. Colours and widths come from the arcade style tokens.json, never from this skill."
---

# Blender Studio: arcade look

One tool, `tools/arcade_look.py`. It reads the arcade style tokens (`skills/arcade-style/tokens.json` of the Arcade pack), builds the look on the objects of a scene in memory, renders one still and writes a JSON report. The scene is never saved: only a PNG and the report are written, under `renders\`.

Run from `<blender-studio>`.

## When to use

- A prop, a sign or a character must look like the game's icons and UI (flat candy colour, dark outline, hard shadow).
- A proof still of that look is wanted before a shot uses it.
- Not for motion: clips come from `arcade-motion` and `bfs\blender\apply_clip.py`.

## Steps

1. See the colours the tool will use: `python skills\bfs-arcade-look\tools\arcade_look.py palette --role gold`.
2. A prop: `python skills\bfs-arcade-look\tools\arcade_look.py run --prop sign --out-dir renders\arcade-look_v001` (`--prop` cube, cylinder or sign).
3. A character or any .blend (opened read-only, never saved): `python skills\bfs-arcade-look\tools\arcade_look.py run --blend library\characters\CHR-001_blocky-base_v006.blend --per-slot --outline-scale 0.4 --out-dir renders\arcade-look_v001 --name chr-001`. `--per-slot` keeps the mesh's material slots and gives each its own colour; without it each mesh object gets one material.
4. Read the PNG and `<name>_report.json` (objects, roles, colours, band height, outline width, sun, engine, node types used, what was not verified).
5. Use a new versioned folder each run: an existing still or report is never overwritten, and `library\` is refused.
6. Run the tests: `python skills\bfs-arcade-look\tests\test_bfs_arcade_look.py` (12 checks; the last one needs Blender and is skipped with a message when it is missing).

## What it sets

| Part | How |
|---|---|
| Base colour | role `cyan` or `gold` (also `accent`, `button-primary`), alternating per object (`--role` pins one). Emission shader, colour set on the node input in scene-linear, view transform Standard, so the render shows the token colour exactly |
| Darker band | the token colour `<base>-dark`, below 20 percent of the object's own height, by object-space Z through a Math node and a Mix node |
| Outline | Solidify modifier, flipped normals, offset outward, a second ink material with backface culling. Width = `grid.stroke_thick` / 96 x the largest size of the whole prop or figure x `--outline-scale` |
| Shadow | one sun with angle 0 (no penumbra); the ground shows the shadow as a hard ink region (shader-to-RGB cut) |

The conversion for the outline width: an icon is 96 px tall with a 6 px outline, so the outline is 6/96 of the thing it frames; a 2 m figure gets 0.125 m. One value for every object keeps the weight equal (look rule 1).

## Limits

- Choices of this skill, not in the tokens: the 96 px icon grid (from `arcade-icons`), the band at 20 percent, sun elevation 50 degrees, the ground colour `lilac`, the world colour `cream`, the ground cut 0.8 measured in Blender 5.2. Only the shadow direction comes from `shadow_dx` and `shadow_dy`; its length does not.
- The inverted hull inks every seam of a mesh made of overlapping blocks: on CHR-001 at the full icon ratio the outline covers the face details. `--outline-scale 0.4` gave a cleaner proof. The right weight for a character is the owner's call.
- Eevee only (the ground shadow colour uses shader-to-RGB). Cycles is not supported.
- One camera angle, one sun, no rig of lights: a proof still, not a shot.
- Not verified: how it looks in motion, Cycles, other Blender versions, and any judgement of the look by eye. The owner judges.
- Nothing is uploaded or published from here.

## Proof so far

Blender 5.2.2, `renders\arcade-look_v004\prop-sign.png`, `renders\arcade-look_v005\chr-001.png` (full icon ratio) and `renders\arcade-look_v006\chr-001.png` (outline scale 0.4).
