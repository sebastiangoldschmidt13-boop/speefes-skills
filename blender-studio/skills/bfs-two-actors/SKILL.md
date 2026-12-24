---
name: bfs-two-actors
description: "Choreograph two characters in one shot (grab, chokehold from behind, struggle, drop, hit and recoil): one table of beats for both, a second actor through take 'partners' or a moving set figure, smooth keys with no jitter, and checks for speed, clipping and hands. Use when the user asks for one character to grab, choke, hold, push, hit or carry another, or says the second character moves wrong."
---

# Blender Studio: two characters acting together: holds, chokes, grabs and falls

Run from `<blender-studio>`. Blender headless only.

1. Watch the reference every second frame; write one beat table for both people (who is in front, hand places, head, fall).
2. Second actor, either:
   - take `"partners": [{"name", "character", "face_map", "body", "hands", "feet", "expressions"}]` (bfs/take.py), or
   - a moving set figure (`rema_lib.moving_figure`) when it wears a set costume (see projects/REMS/scripts/choke_sets_v001.py).
3. Measure the other body (head, collar, chest in world metres) before placing hands; never guess neck height.
4. Interpolate keys smoothly (no corner in the speed, flat at turning points); struggle waves slower than 0.6 radians a frame,
   or it reads as shaking.
5. Check: hand speeds, `python -m bfs.clipcheck scene --take <take>`, then every frame side by side (`bfs.sidebyside`).

Worked example: projects/REMS/scripts/choke_data.py (victim and hero in one file).

Limits: bfs.animguard and bfs.realcheck look only at the first character; say that the partner is not checked by them.
