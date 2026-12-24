---
name: bfs-avatars
description: "Other people for a Blender Studio scene: the same character model with another skin texture (patient, rival, crowd), finer skin textures with fabric weave, seams, hair strands and shoe leather, closed eyes, and a real avatar lying on a bed. Use when the user asks for another avatar, another person, another skin, more detailed or textured skins, or when a box or flat shape stands in for a person."
---

# Blender Studio: avatars and skins

Run from `<blender-studio>`. Tools: `bfs\avatar.py`, `bfs\skindetail.py`, Blender `bfs\blender\add_skin.py`.

## Rule

People are rigged library characters. Another person is the same model with another skin. Never a box or a flat picture.

## Steps

1. `python -m bfs.avatar skins` lists skins (own original designs and the owner's variants; the game's default skins are left out).
2. Finer texture: `python -m bfs.skindetail <skin> --scale 4` writes `library\textures\skins\detailed\<name>-hd4.png`. Look at before and after.
3. New person: `python -m bfs.avatar make --skin mint-sweater --name patient --eyes closed --detail 4` (a new library file, recorded in `data\avatars.json`).
4. A copy of any character with its own skin made finer: `python -m bfs.avatar retexture --blend main:minecraft@film --skin own --detail 4 --out library\characters\<new>.blend`, then `python -m bfs.models add-version` (this is `main:minecraft@detail`). The owner's main model is never switched without asking.
5. In a set: a layout piece `{"kind": "avatar", "avatar": "patient", "on": "bed", "box": <head box>, "depth": d, "blanket": [r,g,b], "head_turn": 38}` lays them on the bed: legs on the mattress, head on the raised back, a pillow wedge under the back (skill bfs-placement).
6. Check: `python -m bfs.realcheck scene` (nothing floating or inside).

## Limits

A skin must match the model's arm width (slim or classic). Closed eyes are painted into the skin copy; there are no moving eyelids on avatars. An avatar in a set is posed geometry without a rig: it does not move. Finer skins were looked at on three designs; eyelid checks were not rerun on the finer main version.
