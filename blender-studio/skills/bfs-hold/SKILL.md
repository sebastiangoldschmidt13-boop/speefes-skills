---
name: bfs-hold
description: "Put any object in a character's hand (letter, lantern, cup, phone, tool, weapon): make the prop holdable at a grip point, make it follow the hand through a Blender Studio take, give posed set figures things to hold, and check the grip sits in the palm, touches the hand and goes into nothing. Use when the user asks for a character to hold or carry something, or a held object floats, clips or faces the wrong way."
---

# Blender Studio: held things

Run from `<blender-studio>`. Tool: `bfs\hold.py`, Blender `bfs\blender\hold_object.py`, tests `bfs\tests\test_hold.py`. A sword fight with cuts and trails: skill `bfs-weapon-grip`.

## Steps

1. Make the prop holdable (new file): `python -m bfs.hold ready --blend <prop> --grip x,y,z --up x,y,z --out library\props\<new>.blend` (`--up` points from the grip toward its far end).
2. Build the take with the hand posed where the object should be, then:
   `python -m bfs.hold follow --take <built take> --hand R --prop <holdable prop> --out <new take> --aim=x,y,z` (or `--aim hand` to turn with the hand). Write `--aim=...` with the equals sign so minus values are read.
3. Build the new take, check: `python -m bfs.hold check --take <new take> --hand R`.
4. LOOK at first, middle and last frame: is the readable side toward the camera?
5. A figure in a set: `figures.place(who, name, at, turn, pose, holding={"R": prop})` or `(prop, aim)`.

## Limits

Palm within 3.5 cm, touching within 1.5 cm, at most 2.5 cm inside head or body. One held thing per take (the take's `sword` asset). Block hands have no fingers: nothing wraps around the object. A thin sheet needs writing on both sides if either may be seen.
