---
name: bfs-expressions
description: "Facial expressions for Blender Studio characters: 14 named looks (neutral, calm eyes closed, happy, laughing, determined, angry, battle cry, focused, surprised, scared, sad, tired, smug, wink) using brows, upper and lower lids, pupils, gaze and a drawn mouth; closed eyes that blend into the face; a picture sheet with checks; a time line that eases between them in a take. Use when the user asks for expressions, emotions on the face, says eye closing or a face looks goofy, or wants a character to react."
---

# Blender Studio: expressions

Run from `<blender-studio>`. Data: `data\expressions\<id>.json` (schema `bs.expression.v1`); code `bfs\expressions.py`.

## Use

- `python -m bfs.expressions list`
- `python -m bfs.expressions sheet --character main:minecraft --map main:minecraft --name <new>` pictures every face and checks it. Look at the sheet; the checks only catch hidden pupils, open "shut" eyes and brows over pupils.
- In a take: `"expressions": [{"t": 0, "id": "calm-closed"}, {"t": 3.6, "id": "focused", "ease_s": 0.25}, {"t": 5.0, "id": "battle-cry", "strength": 0.9}]`. Each holds until the next and eases in; timed `blinks` go on top.

## Making or changing one

Channels: `lid` (0 open, 1 shut), `lid_tilt` (+ inner end down: anger; - sorrow), `lower_lid` (smile, squint), `brow_raise`, `brow_inner_up_deg`, `mouth`, `round`, `smile`, `pupil`, `look_x`, `look_y`. `lid`, `lid_tilt`, `lower_lid` and the brows take `_L` or `_R` for one side. Set only what the face needs; the mood fills the rest. Add the file, picture the sheet, run `python -m unittest discover -s bfs/tests -p "test_expressions.py"`.

## Rules learned from the owner

- Lids are skin, exactly the eye's size, with hair left in front (`bfs-eyelids`). Lids coloured hair above and skin below read as black and were rejected (2026-11-30).
- A shut eye is one clean line. Laughing with half lids and a raised lower lid made blank blocks: shut the lid instead.
- Half-closed anger or sorrow is a slanted edge cutting the iris, not a strip floating on it.
- Keep a pupil visible in every open-eyed face.

## Not covered

Teeth and tongue, brows that bend, cheeks and tears. Looks are judged by the owner.
