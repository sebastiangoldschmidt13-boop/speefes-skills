---
name: bfs-eyelids
description: "Eyelids that look right on Blender Studio characters: the face's own skin tone, cut to exactly the eye that shows, on every skin layer the eye is painted on, hair kept in front, one dark closed line, nothing visible when open and no eye peeking when shut from any side, proven on rendered pictures. Use when the user says an eyelid is black, the wrong colour, too big or small, looks goofy or buggy, an eye shows through a closed lid, or when a new face gets lids."
---

# Blender Studio: eyelids

Run from `<blender-studio>`. Rules and numbers: `bfs\lids.py`. Builder: `bfs\blender\lid_mesh.py` (through `add_face_parts.py --parts ...,lids`). Pixel check: `bfs\blender\lid_check.py`.

## Steps

1. Build onto the plain character (never onto one that already has lids):
   `python -m bfs blender run bfs/blender/add_face_parts.py -- --blend <plain.blend> --map <face map> --parts brows,lids,pupils,mouth --out projects\<new>\parts.blend --report projects\<new>\parts.json`
   `--lid-type auto` picks mesh lids for eyes on flat layers (blocky faces) and bone lids for curved faces.
2. Prove it: `python -m bfs.lids check --character <parts.blend> --map <face map> --name <new>` renders every pose (open to shut, anger and sorrow slants, lower lid, shut while looking) and five turned views, judges the pixels and writes `renders\_checks\<new>\sheet.png`. It must say `"ok": true`. **Look at the sheet too.**
3. Then `eye_check.py --motion yes` (bfs-eyes) and `python -m bfs.expressions sheet` (bfs-expressions).
4. Promote: `python -m bfs.models promote --blend <parts.blend> --map <face map> --target minecraft`.
5. In a film, render one shut-eye close-up with the film's own lights before the long render and look at it.

## Rules (each came from a fault that showed)

| Rule | Why |
|---|---|
| The lid wears the face's own material, pinned to a skin spot just below the eye | A flat made-up colour or a hair colour read as a black or wrong lid |
| Cut to the eye measured from what the face shows, not the face map's box | The map is a coarse scan: slivers of eye peeked out |
| Lids on every depth the eye is painted on; each iris on its own layer | The owner's skin paints one eye on the hat layer and one 28 mm behind it; parts built only in front floated and the eye peeked from the side |
| A front-layer lid follows the exact shape of the eye painted there, with thin side walls back to the face | Flat copies of hair put in front of a bigger lid showed as brown rectangles on the grained HD hair; walls close the gap seen from an angle |
| 3 mm margin on the deepest layer (less beside hair), 0.4 mm on front layers | Smaller peeks from an angle; larger shows as a box over the face or the hair |
| Never copy or draw hair over a lid | Copies lose the hair's texture and look like patches |
| One closed line per eye in front of the front layer: over the full column it rides the lid's edge, the rest appears as the eye shuts; it settles a little higher when shut | A line per layer broke from an angle; a moving line over a short column crossed the hair above it |
| The slant of anger or sorrow fades as the eye shuts | Otherwise a corner stays open when shut |
| Lids cast no shadow | A raised lid drew its own outline on the face |

## Limits

- Mesh lids need flat eye layers (at most three). Curved faces use bone lids in the skin material; their check allows a 6 mm margin and has not been tried on a round head. Forced onto the layered blocky head (`--lid-type bone`) they peek from the sides and show through the hat layer when open: keep `auto` there.
- Not checked: a slanted half-shut lid seen from the side (the turned views test open and shut).
- Drawn (not painted) eyes get a lid over the drawn white; painted hair detection does not apply to them.
- The turned-view check counts eye-coloured pixels; it does not judge taste. The owner judges the look.
