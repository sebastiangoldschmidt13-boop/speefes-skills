---
name: bfs-camera-edit
description: "Seamless, professional camera switching in Blender Studio: one acted performance filmed by smooth camera shots with planned transitions (cut on action, push continuation, whip pan, flash cut, match cut), a checker for the 30-degree and 180-degree rules, eye trace and momentum, lightning anchored to the sword and floor, a crisp 1920x1080 Cycles render and video checks. Use when the user wants smooth or seamless camera switches, complains about random cuts, jerky camera, blurry picture or effects in the wrong place, or asks for a cinematic remake at higher quality."
---

# Blender Studio: camera edit on one performance

Run from `<blender-studio>`. One file says everything: `projects\<CODE>\take\<CODE>_take_vNNN.json` (schema `bs.take.v1`, see `bfs\take.py`). A change means a new version. Rules and their sources: `data\camera\transitions.json`, findings in `data\research\camera-switching\notes.md`.

## The idea

The acting never stops. A camera switch only changes where it is seen from. Each shot's camera is its own smooth curve that is already moving when the shot starts and still moving when it ends.

Cuts feel random when: nothing moves on either side, the view barely changes (a jump cut), the camera jumps to the other side of the subject, the eyes jump across the screen, or the motion changes direction.

## Transitions (`shot["in"]["type"]`)

| Type | Use | What must be true |
|---|---|---|
| `push` | keep pushing into a closer view | closer by 1.5x or 30 degrees, same zoom direction |
| `action` | cut during a movement (pull, swing, slash) | something moves at the cut |
| `whip` | an energy change; hide the cut in a fast pan (`yaw_deg` about 24, `over_s` 0.2) | both sides turn the same way |
| `flash` | an impact or lightning strike (`stops` about 2.6, `over_s` 0.13) | bright at the cut |
| `match` | keep the eyes where they were | eyes move less than 0.14 of the screen |
| `cut` | a plain new view | 30 degrees or a clear size change, same side |

Cuts that fall on the music's hits feel intended. Most action shots run 1 to 3.5 s.

## Steps

1. Copy the newest take, raise `version`, edit `camera.shots` (`from_s`, `in`, `keys` with t, pos, look, lens, fstop, focus).
2. `python -m bfs.take check --take <file>` (camera speed and turning inside the shots) and `python -m bfs.transitions check --take <file>`: all ok.
3. `python -m bfs.take build --take <file>`; read the report: every cut ok (the build uses the real head), `hand_off_grip_m` under 0.03, `blade_to_head_m` above 0.05, `blocked_views` empty, `sword_over_face_frames` short.
4. Look before rendering: `python -m bfs.take render --take <file> --preset preview --frames <cut-1,cut,...>`; make a sheet and read both sides of every cut.
5. Whole preview with sound: `render --preset preview`, `assemble --preset preview --audio <wav>`, watch it with `video-deep-watch`, then `python -m bfs.qa_video check <mp4> --take <take>`.
6. Full quality, on the owner's go: `render --preset final` (Cycles on the graphics card, about 5 s a frame at 1920x1080 on the RTX 5080 laptop), `assemble --preset final --audio <wav>`, check again. A stopped render goes on where it ended.
7. Another sound track needs no new render: `assemble --preset final --audio <other.wav> --label _name`.

## The performance

- `sword`: `grip` (where the fist is) and `aim` (blade direction) keys; the arms are solved to reach it.
- `hands` (free place, `grab` 0..1, `pole` for the elbow), `feet` (ankle places, lifted mid step), `body` (`turn`, `hips_drop`, `chest`, `spine`, `head`). Keep `hips_drop` at 0.05 or more while the feet are apart.
- `mood`: a mood plan without seconds. `lights`, `set_lights` (lamp name prefixes), `materials` (emission by name), `world`.
- `vfx` (`bfs\take_fx.py`): strike, crawl, burst, cracks, ring, flash, sparks, debris, dust, embers, placed by anchors `sword:tip`, `sword:mid`, `floor:x,y`, `point:x,y,z`, `set:<empty>`. Lightning that would cover the face is re-shaped.

## Assets

Character with the standard bone names and a face map; a set with its floor at z 0 and the camera side clear (lamps named `SET_*` are animated); a sword mesh with `bfs_grip`, `bfs_tip` and `bfs_blade_base`.

## Lessons

- Keys for a cut sit at -0.6 and -0.5 of a frame; closer than 0.01 they merge and motion blur smears one shot into the next (done by `take_build.py`).
- A whip beyond about 30 degrees loses the subject and flashes empty wall.
- Bright emission turns white under AgX: bolt cores near 11 to 14, shells blue.
- Focus at f/4 to f/5 on a blocky head; wider open blurs it.
- Be wide before an impact, not travelling during it.
- End a close-up before the head drops into the next movement.

## Limits

Keyed poses with solved limbs: no motion capture, cloth or fingers. Nothing is posted or published without the owner's yes.
