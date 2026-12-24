---
name: bfs-dreamcore
description: "Build and check a dreamcore or liminal-space still in Blender: soft hazy light, one glowing element, lifted blacks, muted colour with one accent, quiet centred framing, gentle grain, no horror cues. Use when the owner asks for dreamcore, liminal space, weirdcore, a dream hallway or poolroom, 'make it look more dreamcore', or a dreamcore check of a render. The checker measures twelve traits on a rendered picture; the owner's eye stays the final gate."
---

# Blender Studio: dreamcore and liminal look

Run from `<blender-studio>`. Blender headless only. Research and sources are in the vault note `06-Projects/Blender-Studio/Frameworks/Dreamcore-Look.md`. The worked example is project DRMC, "Almost Home" (`projects\DRMC\scripts\build_drmc_v007.py`).

## Rule 1: the brief wins

The research describes the genre, while the owner's brief describes this picture. Where they disagree, follow the brief and write down the difference. Examples from DRMC: the brief asked for an endless hall at dusk, while the research says no Backrooms-style endless corridor and "eternal 3 p.m." light. The hall stayed endless and stayed at dusk.

## What makes it read as dreamcore (research, in words)

- **Light:** soft and hazy, with no hard dramatic shadows. One element glows, such as a door of sky or a window, and it bleeds a halo into the haze. Blacks are lifted, never true black.
- **Colour:** muted and faded overall. Strong colour stays on one or two accents (a red balloon, water).
- **Framing:** wide lens (22 to 35 mm) at eye height or lower. A centred single vanishing point, made with lens shift rather than tilt. Tilt stays under 2 degrees for a quiet frame. The whole hall stays sharp (f/8 or no depth of field).
- **Set dressing that works:** childhood-home interiors, clouds and sky in the wrong place, water indoors, a balloon, an old phone, quiet uncanny details.
- **Pushes into horror (avoid):** dark red, eyes, figures, meat, skeletons, glitch overload, repeated text.
- **Hyperreal, not CG:** uneven roughness, soft stains and dirt in corners, seams, wear on edges, and props that sit with weight.

## Steps

1. Read the brief and the note above. List where the brief and the research differ.
2. Build or adjust the scene as a new file version. Render a preview at about 960 px and 64 to 128 samples.
3. Check it: `python -m bfs.dreamcore check --image <preview.png> [--profile dusk|day]`. Each failed trait names the scene lever that fixes it.
4. Change only what failed, rebuild, then compare: `python -m bfs.dreamcore compare --a <old.png> --b <new.png>`.
5. Run `python -m bfs.hyperreal check --blend <file.blend> --out <new report.json>` (skill `bfs-hyperreal-gate`) and fix its faults or accept them in writing.
6. Make the full render. Look at it and at close-ups of every uncanny detail; a relight can hide them. Report what was not checked.

## Commands

```
python -m bfs.dreamcore check --image <render.png> [--profile dusk|day] [--out <new report.json>] [--json]
python -m bfs.dreamcore compare --a <old.png> --b <new.png> [--profile dusk|day]
python -m unittest discover -s bfs/tests -p "test_dreamcore.py"
```

Exit 0 means every trait passes, 1 means one or more fail, and 2 means the picture could not be read or the report name already exists. Reports are never overwritten.

## The twelve traits and their scene levers

| Trait | Measured as | Lever when it fails |
|---|---|---|
| luma_mean | mean display luma | exposure, lamp power, haze density |
| black_lift | 5th-percentile luma | grade offset, fill light, haze |
| glow_fraction | share of pixels at luma ≥ 0.96 | door-light / sky strength (let one element clip a little) |
| glow_halo | ring around the glow, minus the median | Glare fog-glow mix, haze near the glow |
| sat_median | median HSV saturation | grade HueSat, wall and floor colours |
| sat_accent | share of strongly saturated pixels | desaturate large surfaces, keep colour on accents |
| split_tone | R−B of highlights minus R−B of mid-shadows | warmer lamps, cooler fill (dusk profile only) |
| symmetry | mirror correlation of blurred luma | camera on the hall axis, balance props |
| centre_balance | horizontal centre of light, offset from the middle | camera x = 0, bright element on the centre line |
| vignette | corner luma / centre luma | vignette strength |
| grain | fine-detail std in flat areas (full size) | grain overlay strength |
| horror_red | share of dark-red pixels | lighten or desaturate dark red |

## House values (ours, not sourced)

The research described the look only in words. Every range in `bfs/dreamcore.py` (`RANGES`) is a value we chose, with two profiles. `dusk` (default) uses luma 0.34 to 0.60 and requires the warm/cool split. `day` uses luma 0.45 to 0.68 with no split required. Tune them against renders the owner approves, in that one place only.

## Not checked by the tool

Camera tilt (read it in the .blend), whether the frame feels nostalgic rather than eerie (the owner's eye), people, text or logos (the build must not make any), and material realism (use `bfs-hyperreal-gate`).

## Evidence

See the Evidence section of the vault note `Dreamcore-Look.md` for the DRMC v006 and v007 numbers and what the owner said.
