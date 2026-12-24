---
name: mc-thumbnail
description: "Make a Minecraft video thumbnail that is placed, lit and rendered, never drawn by a picture or video model: posed figures with own skins, blocks, armies, crowds, a giant eye, a black hole or a real built world with shaders behind, then edge light, haze, glow, words and a layered PSD; also horror game covers and variants to pick from. Use for a Minecraft or horror thumbnail or /mc-thumbnail."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: support
  pack: reel-style-pack
  updated: 2026-12-23
---

# Minecraft thumbnail

One plan file is one picture. Twelve ready types, own content in every one. Background and figures are rendered apart in Blender (or the background is filmed in the real game), then finished in layers.

**Category:** support. **Command:** `/mc-thumbnail`.

## When to use

- The owner asks for a Minecraft thumbnail or cover picture.
- A video needs a picture that reads on a phone at 168 pixels.
- Not for Roblox thumbnails: that is `rbx-thumbnails`. Not for a picture made by an image model: this skill never does that.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Plan, check, skin, render, finish, measure | `tools/mc_thumb.py` | always |
| Render | Blender 5 in the background, free | always |
| A real built world with shaders behind | `tools/game_world.py` with `mc_scene.py` of `speefe-mc` | open landscapes and towns |
| Real blocks, items, mobs, small builds | `tools/mc_assets.py` | when the scene needs game things |
| Several angles to pick from | `mc_thumb.py variants` | before a final, when the owner wants a choice |
| Last step in image software | `tools/finish_app.py` (EffectCraft) | finals, when the app is installed |
| Edit layers by hand | any editor that opens PSD; `tools/finish_krita.py` for Krita, not run yet | only if the owner wants to |
| Title and hook | skill `viral-video-script` | when the owner has no words yet |

## Steps

1. Read `references/thumbnail-method.md`. Name the one thing the picture is about and the words (at most four, or none). Ask the owner only what is missing: topic, words, own skin file.
2. `python tools/mc_thumb.py types`, then `python tools/mc_thumb.py new TYPE plan.json --words "YOUR WORDS"` (add `--skin FILE` for the owner's figure). Fields: `references/plan-format.md`.
3. `python tools/mc_thumb.py check plan.json`. Fix each FAIL, decide on each WARN.
4. `python tools/mc_thumb.py make plan.json OUT`. Run one render at a time.
5. Look at `OUT/draft.jpg` and `OUT/small.jpg`. Judge: what is seen first, is something of known size there, does the figure's outline read, is the lower right corner free. Change the two weakest things. Up to three rounds.
6. For a real world behind: `python tools/game_world.py plan vista.json`, film it with `mc_scene.py run vista.json scenes --export`, `python tools/game_world.py still scenes/thumb_vista .`, set `back.picture`. Stop the game afterwards.
7. To offer a choice: `python tools/mc_thumb.py variants plan.json OUT --n 6`, show `OUT/sheet.jpg`, take the plan of the one picked.
8. `python tools/mc_thumb.py make plan.json OUT --go`. Then `python tools/finish_app.py OUT --look cold` (or clean, warm, horror). Look at both PNGs at full size, hand over the better one with JPG and PSD.

## The twelve types

| Type | Picture |
|---|---|
| overlook | back view on a block, a big own world below, short words in the sky |
| army | one figure on a cliff, an endless ordered army, a dark castle against a bright sky |
| duo | two armoured friends from behind facing an army in a storm |
| arena | back view in front of full stands under a golden sky |
| cave | figure on a floating block, dark web with glowing windows |
| space | small lonely figure, a black hole, lower case words |
| chase | a scared figure in front, something huge behind it, fog |
| deep | a diver in front of a giant eye built from blocks |
| item | split picture: figure in a world, one huge glowing thing |
| horror | indie horror cover: wet corridor, one torch, a tall own creature half in the dark |
| horror-forest | the same creature between trunks in a black wet wood |
| horror-door | a door stands open, one hand on the frame, eyes in the dark |

## Rules

Own skin, own words, own world. Words make no claim the video does not prove: no "built by hand", no "100 days", no prize money unless the video shows it. Letters never cover a face or a head (`check` refuses it). No real creator, brand, logo or known character. No picture or video model at any step. Do not copy a reference picture: take its method (one big subject, depth by haze, two or three hues, clear edge light).

## Files

- `tools/mc_thumb.py`: types, new, skin, check, make, reword, variants, rate; layers, words, PNG, JPG, PSD.
- `tools/thumb_scene.py`: runs inside Blender: figures, armour, items, crowds, blocks, mobs, own creature, horror rooms, backdrops, lights.
- `tools/mc_assets.py`: reads block and item models and textures from the game file; list, block, item, mob, structure, preview.
- `tools/variants.py`: variant plans and the contact sheet.
- `tools/finish_app.py`, `tools/finish_krita.py`: the last step in image software.
- `tools/game_world.py`: an own built world for the real game, and stills from it.
- `tools/test_mc_thumb.py`: tests without Blender or the game.
- `references/thumbnail-method.md`, `references/plan-format.md`, `references/apps-and-mods.md`.
- `examples/`: a plan for each type, `plan.assets.json` (real blocks, items and mobs), `plan.overlook-game.json` (game picture behind, make `vista.png` first) and `plan.bad.json` with typical mistakes. Plans only, no pictures and no game files.

## Limits

- Figures are plain blocky models: no fingers, no facial animation, faces come from the skin.
- It does not paint. Fine hand work (brush fog along one branch, painted light on a cheek) stays for an image editor on the PSD.
- Big organic shapes (eye, web, black hole) are built by code and have less detail than a sculpted model.
- The game world script needs a separately installed Scene Engine and a player position close enough that its chunks are loaded: keep builds within about 100 blocks in front of the camera player.
- The PSD opens in EffectCraft and Pillow; it was not tried in Photoshop, Krita or GIMP. `finish_krita.py` has not been run.
- Mob shapes (zombie, skeleton, creeper, enderman) are laid out by hand in the skill: the game has no model files for them. Blocks the game draws by program (chests, signs, banners, beds) cannot be placed.
- The horror creature is built by code from bones; it has no sculpted detail or face.
- Variants are drafts: in some (mostly top and shoulder views) the hero is small or partly cut. Pick from the sheet, do not take all six.
- `finish_app.py` adds light changes only; it brightens glow areas a little, so compare it with `thumbnail.png` and keep the better one.
- Draft takes about 15 seconds of render per picture, a final a few minutes on an RTX 5080 laptop.

## Related

- `speefe-mc`: the engine that films the real game.
- `rbx-thumbnails`: the same job for Roblox.
- `viral-video-script`: title and hook.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
