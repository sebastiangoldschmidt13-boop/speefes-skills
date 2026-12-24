---
name: arcade-motion
description: "Build the Arcade Motion Set: small cartoon motion clips (squash on landing, anticipation before a shot, overshoot on a pop, idle bob, hit recoil, celebrate wiggle) as bs.anim-clip.v1 JSON for the Blender Studio apply script, plus a Roblox tween table. Use when a character, prop or UI element needs bouncy arcade motion in Blender or in Roblox."
---

# Arcade motion

Six short clips in the Blender Studio clip format, plus the Roblox timing table. The clips use the house units (degrees about armature axes, metres for location), so the existing `apply_clip.py` plays them on any character with the standard bones. Every non-loop clip ends at rest; the idle loop closes on its first frame.

## When to use

- A Blender character needs a landing, a shot anticipation, a hop, an idle, a recoil or a win pose in the arcade style.
- A Roblox UI element needs the same timing as the in-world motion (see the tween table below).
- A new clip is wanted: copy the pattern in `tools/arcade_motion.py` (anticipation, action, overshoot, settle).

## Steps

1. List the clips: `python tools/arcade_motion.py list`.
2. Write them to the studio catalogue: `python tools/arcade_motion.py write <blender-studio>/data/animations`. The writer refuses to overwrite a different file.
3. Check them with the Blender Studio clip maths: `python tools/arcade_motion.py check <clip.json>` (needs the blender-studio repo; set `BFS_REPO` if it is elsewhere).
4. Apply one to a character and render proof stills (headless, outside Studio):
   `blender.exe --factory-startup -b --python bfs\blender\apply_clip.py -- --blend library\characters\CHR-001_blocky-base_v006.blend --clip data\animations\arcade-anticipate-shot.json --render-dir renders\arcade-anticipate-shot_v001 --render-count 6 --size 640x360`
   Read the frames. Change amplitude or timing only in the clip JSON, then write and apply again.
5. Run the tests: `python tools/test_arcade_motion.py` (11 checks).

## The clips

| Clip | Length | Loops | Shows |
|---|---|---|---|
| `arcade-squash-land` | 0.5 s | no | hips drop on impact, overshoot up, settle |
| `arcade-anticipate-shot` | 0.75 s | no | lean back and raise the right arm, snap forward, recoil, settle |
| `arcade-hop-pop` | 0.8 s | no | crouch, hop, overshoot, land, settle, arms swing |
| `arcade-idle-bob` | 1.5 s | yes | slow bob (3.5 cm) with the head looking 11 degrees left, then 11 degrees right |
| `arcade-hit-recoil` | 0.5 s | no | sharp knock back, head lags and rights itself |
| `arcade-celebrate-wiggle` | 1.2 s | no | arms swing out of step, hips rock |

Proof: `arcade-anticipate-shot` applied to CHR-001 blocky base v006 with 18 frames keyed (13 keys written, no bones skipped), six stills rendered; the arm lift and the forward snap show in frames 4 and 11. The strip is outside the vault.

`arcade-idle-bob` was proof-rendered the same way (`renders\arcade-idle-bob_v002`, 11 keys written, none skipped, six stills). The first version (2 cm bob, a 4 degree head turn to one side only) moved the picture by about 3 pixels at 640 by 360 and did not match its own description, so it was rewritten: the bob now lifts the figure top edge by about 5 pixels and the head turn to both sides shows in frames 7 and 29. The old file is in `data\animations\_archive`.

## Roblox tween table

Roblox does not read the clip file. The same timings live in the style file (`motion` in `arcade-style/tokens.json`) and are used by `ArcadeUI` in `arcade-gui`:

| Use | Time | Easing |
|---|---|---|
| press squash (scale to `motion.squash`) | `press_ms` | Quad, Out |
| spring back after a press | `spring_ms` | Back, Out |
| popup open (scale 0.6 to 1, overshoot) | `pop_ms` | Back, Out |
| popup or toast close | `shut_ms` | Quad, In |
| counter count-up | `count_ms` | Quad, Out |
| progress bar fill | `bar_ms` | Quad, Out |
| floating gain text | `float_ms` | Quad, Out |

## Limits

- The clips follow general cartoon principles (anticipation, squash, overshoot, settle). They were **not** taken from the reference video: at one frame per second the reference shows no squash, no anticipation and no landing. Its usable motion facts are about the HUD and the rewards (see the Arcade pack Reference note).
- The clips are judged by the proof stills and by numbers, not by watching them moving. The owner judges the motion by eye before any clip is used in a shot.
- The idle loop is closed (last frame equals first) but has not been played in a loop in Blender. Its motion is small by design (3.5 cm, 11 degrees); whether that reads as lively enough is the owner's call.
- No further clips were added: a reward pop and a hit shove are already `arcade-hop-pop`, `arcade-celebrate-wiggle` and `arcade-hit-recoil`, and a count pop is a UI tween (`count_ms` in the table below), not a rig clip.
- Roblox motion is not tested in Studio. The tween table is a spec, and `ArcadeUI` is unverified until the owner runs it.

## Change log

- 2026-12-04: `arcade-hit-recoil` lengthened from 0.4 s (10 frames) to 0.5 s (12 frames) with rest keys at frame 12. Reason: the Blender Studio proof routine needs at least 12 distinct frames (bfs test `test_proof_frames_include_start_mid_end`). The old studio copy is archived beside the new one in `data/animations/_archive/`.
