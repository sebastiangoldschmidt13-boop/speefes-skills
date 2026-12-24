---
name: rea-image
description: "Take a still picture apart: layers, light, colours, composition, text (read by machine), grade its colours onto an own picture with a .cube LUT, how it was probably made, and a recipe to remake the style with own content. Compare an own thumbnail with a reference or with a measured style, and write a starting plan for mc-thumbnail. Use for how was this made, reverse a thumbnail, why does this thumbnail work, Minecraft thumbnails."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: support
  pack: reel-style-pack
  updated: 2026-12-24
---

# Picture teardown (rea-image)

The tool measures, you look and judge, the report keeps both apart and says what is unknown. It takes the style of a picture, never the picture: own figures, world and words.

**Category:** support. **Command:** `/rea-image`.

## When to use

- The owner shows a picture and asks how it was made, with what, or how to get that look.
- The owner wants to check an own thumbnail against a reference or against the measured style.
- The owner wants a starting plan for a Minecraft thumbnail in the style of a reference.
- Not for videos: that is `rea-video`. Not for rendering the thumbnail: that is `mc-thumbnail`.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Crop, measure, sheet, report, compare | `tools/rea_image.py` (Python, local, free) | always |
| Look at the picture and judge it | Read the picture and `sheet.jpg` | always, the tool cannot name things |
| Starting plan for a Minecraft thumbnail | `tools/rea_image.py mc`, then the skill `mc-thumbnail` | Minecraft pictures |
| Draft and final render | `mc_thumb.py make` of `mc-thumbnail` (Blender, uses the graphics card) | only when the owner wants the picture made |

## Steps

1. Get the picture file. A screenshot of a page is fine: the tool cuts the picture out. A folder outside the skills and your notes is OUT.
2. `python tools/rea_image.py look PICTURE OUT`. Several pictures or a pattern like `*.png` work too.
3. Look at the picture and at `OUT/name/sheet.jpg`. Magenta is the subject box, green is text, red is a player label. Judge with `references/how-it-was-made.md`.
4. Fill `OUT/name/review.json`: what is in it, layers, probabilities that add up to 1, light, camera, text. Set `subject_box` (the guess is wrong about as often as right), `figure_box` and, for Minecraft, `mc_type`. Then `filled: true`.
5. `python tools/rea_image.py apply OUT/name`. It writes `report.md`, `report.html` and `recipe.json`. Check that no sentence contradicts the picture.
6. Minecraft: `python tools/rea_image.py mc OUT/name plan.json --words "OWN WORDS"`. Read the notes, change the plan, then go on with `mc-thumbnail`.
7. Own finished picture: `python tools/rea_image.py compare MINE style --subject x,y,w,h`. Instead of `style`: a report folder, a picture file (add `--ref-subject`) or your own `style.json`. Fix the two biggest gaps, run again.
8. Want the reference's colours on your own render: `python tools/rea_image.py grade MINE REF OUT` (`--strength 0..1`). You get `graded.png`, `before-after.jpg` and `grade.cube` for Blender, DaVinci Resolve or an editor.
9. Several references: `python tools/rea_image.py style OUT` writes what they share.
10. Tell the owner what is measured, what you judged and what is unknown.

## Three kinds of statement

| Kind | Examples | Trust |
|---|---|---|
| Measured | palette, brightness, saturation, edge brightness, readability at 168 px, text boxes | numbers of the pixels; small files weaken the fine ones |
| Judged | what is in it, layers, camera, light, probability of each way of making it | your eyes, with a confidence |
| Unknown | exact shader pack, editor, click rate | say so |

## What it gives

| File | Holds |
|---|---|
| `facts.json` | every number |
| `sheet.jpg` | boxes, cut-out, grey, edges, palette, the picture at 320, 168 and 96 px |
| `report.md`, `report.html` | verdict, content, layers, light, colour, composition, text, how it was made, what not to copy, recipe |
| `recipe.json` | the recipe for a program |
| `graded.png`, `grade.cube`, `before-after.jpg` | from `grade` |
| `plan.json` | from `mc`: a plan for `mc_thumb.py`, already run through its `check` |

## Honest use

Copy the style only. No skins, characters, logos, names, words or the exact layout of the reference. Never call a real creator the maker of a picture without proof in the file or from the owner.

## Files

- `tools/rea_image.py`: look, apply, mc, compare, style, grade.
- `tools/test_rea_image.py`: tests with pictures made by code.
- `references/how-it-was-made.md`: how to judge, with easily confused cases.
- `references/style-of-12.md`: measured style of 12 Minecraft thumbnails. `references/style.json`: the same numbers for `compare`.
- `examples/`: `make_picture.py` draws a small picture; its filled review, report, plan and compare text lie next to it.

## Limits

- It cannot name objects. Words are read with `rapidocr-onnxruntime` when it is installed; check them. The text boxes and text area numbers still come from white or yellow letters only.
- The subject guess overlaps the reviewed box well enough on 10 of 12 references (mean overlap 0.55). The method was chosen on those 12, so expect less on new pictures; `compare` still leaves subject numbers out without a box.
- `grade` moves colour and tone only. It cannot add light, depth or shapes, and a reference with very different content gives odd colours: lower `--strength`.
- The cut-out leaks into a background of a similar colour and joins two figures with the gap between them.
- Player labels are only looked for bottom right, and one round arrow at the right edge. They were found on all 10 labelled references at 640 px wide; at 320 px a small duration label is often missed.
- Camera, light and tools are judged, not measured. The vanishing point is mostly not found in block pictures.
- `mc` changes words, rim light and a few notes. It does not move the figure or camera, and does not set the grade. The plan passed `check`, which reads camera, fov, skins and words only. No plan from it was rendered.
- The shared style rests on 12 pictures and says nothing about clicks.

## Related

- `mc-thumbnail`: makes the thumbnail from the plan.
- `rea-video`: the same question for a video.
- `motion-colour`: colour rules.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
