---
name: bfs-scene-framing
description: "Make the camera show only what was built to be seen in Blender Studio: no empty void beyond the set, no backs of walls, nothing stuck in front of the lens, lamps invisible, checked with rays over every frame of a take. Use when the user says the camera shows unfinished areas, black or grey emptiness, the edge of the set, things that should not be visible, or asks to check the scene framing before a render."
---

# Blender Studio: the camera sees only the scene

Run from `<blender-studio>`.

1. Build the take: `python -m bfs.take build --take <take>`.
2. `python -m bfs.framing check --take <take>` (every 3rd frame and both sides of every cut; `--step 1` for all). It must say `"ok": true`.
3. Read the faults, then render those frames and look: `python -m bfs.take render --take <take> --preset preview --frames <n,...>`.
4. Fix in this order:
   - **void** (the world seen past the set): add walls, ceiling, a back side or set dressing where the camera looks; only then move or tighten the camera. A set for a film is closed on every side the camera can turn to, including during whips.
   - **back** (the back of a surface): the camera is outside a wall or under the floor, or a one-sided mesh faces away. Move the camera inside or give the piece thickness.
   - **near**: something is in the lens; move the camera or the object.
5. Rebuild and check again.

Rules are in `bfs\framing.py` (void at most 0.3% of a frame, backs 4%, near 0.2%). Effects and objects marked `bfs_see_through` or named `SET_fog` are looked through. `take_build.py` hides all lamps from the camera. A scene that is meant to show sky needs a built sky object, not the empty world.

Not covered: whether what is seen looks good. Look at the pictures.
