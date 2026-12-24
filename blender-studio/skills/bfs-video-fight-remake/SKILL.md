---
name: bfs-video-fight-remake
description: "Remake a fight scene from a reference video shot for shot with the owner's Roblox R15 and R6 rigs: break the reference down (cuts, colour, camera pan, motion, flashes, action placement), author a bs.fightperf.v1 performance per shot, bake it, build and render it in Blender with animations, VFX, lighting and camera, grade it, add the reference sound for private review, score it against the reference, and export both scenes as Roblox Studio .rbxmx packs. Use when the owner asks to replicate, remake or recreate a fight, an action scene or an anime fight 1 to 1 from a video with R15 or R6."
---

# Blender Studio: fight remake from a video (R15 and R6)

Run from `<blender-studio>`. Blender headless only. First worked case: `projects\WVM\` (Wang vs Mushan, 99 s, 98 shots).

## Steps

1. **Reference.** Keep a local copy in `projects\<P>\ref\` (practice only: never upload or publish it).
   `python -m bfs.refbreak analyse ref\<clip>.mp4 --out study\break_vNNN` gives `breakdown.json`: per shot `t0/t1`, mean colour,
   3x3 tone grid, camera pan (px per frame), motion, flash frames and the action grid. `sheets` makes contact sheets.
2. **Watch it** (skill `video-deep-watch`) and write the shot notes: who, what move, which effect, which light.
3. **Author the performance** as a Python builder that writes `spec\<P>_perf_vNNN.json` (example `projects\WVM\spec\build_perf_v001.py`).
   Shot times come from the breakdown, so every cut sits on a reference frame. Per shot: camera keys, actor keys (`at`, `yaw`,
   `pose` from `bfs.fightrig.POSES`, `z`, `tilt`, `ground`, `hide`), `fx` (burst, aura, beam, ribbon, debris, shards, dust,
   bottle, ring, orbs, smear), `screen` (flash, speedlines, silhouette), `light` and `light_at`.
   - **Cameras in shot language** (preferred): `{face: "W", size: "CU", side: -20, pitch, lens}` (helper `F()`): the bake
     reads that head's direction at the key's frame, so `side` 0 looks straight at the face (+ moves round to the actor's
     right); `size` ECU, CU, MCU, MS, MWS, WS, LS, EWS sets the distance from the lens. With `tgt: "mid.chest"` it is a
     two-shot: side 0 is the clean profile across the line between the fighters with `face` on screen left.
     Raw keys (`tgt`, `d`, `yaw`) still work: camera yaw c looks at the face of an actor with yaw a when c = -a.
   - Actor keys carry every field to the next key except `hide` and `tilt` (missing means upright); a key without
     `ground` is grounded at z <= 0.6 and airborne above.
4. `python -m bfs.fightperf check <perf.json>` then `python -m bfs.fightperf bake <perf.json> --out bake\vNNN`.
5. **Look-dev loop** (30 s a pass): `projects\WVM\tools\section.sh vNNN A B` renders the midpoints of shots A..B with the
   library meshes, pairs them with the reference (`renders\cmp\look_vNNN`) and prints `facecam.py` numbers (camera
   yaw against each face). `look.sh vNNN "t1,t2"` does chosen seconds; `ref_sheet.py` makes a labelled reference sheet.
   Read every sheet. Fix staging, framing and light in the spec, not in post. Common faults found on WVM: a raised
   forearm covering the face (move the camera to the other side), a head thrown back (raise the camera), fixed-point
   wides aimed at empty hall (use shot language), two-shots on the line between the fighters (side 0 to 40).
   **Sizes:** the rigs stand 5.5 studs (1.75 m), so 3.14 studs a metre. Size props from real ones (bottle 0.30 m = 0.94 studs,
   table 0.75 m high, chair seat 0.45 m, drum 0.88 m). Never blow a prop up to fill a close shot: move it toward the camera
   by the same factor (start and `start + to`), and the framing stays the same.
6. **Final renders** with the owner's library meshes (`projects\WVM\tools\dump_rig_meshes.py` dumps CHR-020 R15 and CHR-021 R6):
   `blender -b --factory-startup --python bfs\blender\fight_build.py -- --bake bake\vNNN --rig r15|r6 --rig-meshes rigs\<rig>_meshes.json --out scenes\<name>.blend --render renders\<dir> --frames 0-<N-1> --res 1280x720 --samples 32 --motion-blur 0.5 --glare 0.6 --resume`.
   `--glare` adds a compositor bloom on highlights over 0.9 (the emissive effects); frames without effects are unchanged.
   **Effects must keep their colour:** the Standard view clips each channel at 1, so one emission at strength 4+
   renders red, mint or purple as white (an independent vfx-review scored layering 0 for exactly this). The energy
   look is a body (colour cubed, strength capped at 1.25) plus a white core only at the shape's centre; on boxes
   (flat boxes only) the core is measured across the width, since a flat face turned to the lens faces it everywhere.
   Cylinders and cones (beams, ribbon segments, spikes) take the view-facing core: measured across object XY, a
   cylinder side is always at the radius, so it gets no core and only the end caps glow (WVM v024: every beam dim,
   every ribbon a chain of dots). Ribbons are round, non-overlapping segments (an end overlap doubles the alpha and
   reads as beads); `jag=` adds lightning kinks re-rolled every 2 frames from a private generator. Effect
   point lights use the cubed colour at modest energy, or they flood the hall white. Check with
   `projects/WVM/tools/fxstrip.py` (remake over reference around each effect peak) and an independent reviewer.
   **Ease by intent** in the spec builder (roblox-animation skill timing skeleton): strike keys `e="in"` (accelerate into
   contact), hit reactions `e="snap"`, a guard or landing right after a strike `e="out"`, and say `e="io"` on the rest,
   because `e` carries from the key before. Smoothstep everywhere decelerates into every contact frame and reads mushy.
   The frame-difference motion curve cannot see this (it is dominated by camera and effects): judge it on a strip of
   consecutive frames through a strike.
   `--motion-blur` turns on EEVEE motion blur and holds every key on a shot's last frame and on any location jump over 2 studs,
   so blur never smears across a cut or a reset; quaternions are kept in one hemisphere so in-betweens turn the short way.
   The builder hides pillars between camera and actors per shot, lights the hall through skylights, gives effects real looks
   (boiling plasma, volumetric dust, glass shards, concrete debris) and lets bursts, auras and beams light the fighters.
7. **Post:** `python -m bfs.shotgrade grade renders\<dir> --bake bake\vNNN --ref-break study\break_vNNN\breakdown.json --audio ref\<clip>.mp4 --audio-to <end> --res 1920x1080 --out <video>.mp4`.
7a. **Camera match (optional):** `blender -b <scene.blend> --python bfs\blender\cam_match.py -- --bake bake\vNNN --ref-break <breakdown.json> --out edit\camnudge_vNNN.json`
   renders each shot's middle frame small over a yaw x pitch x scale grid and keeps a nudge only if the tone layout gains `--min-gain`
   and no actor leaves frame; `python -m bfs.camnudge apply --bake bake\vNNN --nudges ... --out bake\vNNN+1` writes it. Gains are modest
   (it cannot fix a wrong angle or a mirrored side): fix those in the spec by eye first.
   **Validate before you keep it:** it scores one frame per shot. Render each reference shot's 25/50/75 % points for both
   bakes and run `python projects\WVM\tools\heldout.py <ref> <breakdown> <dirA> <dirB>`, which reads the reference at its own
   frame rate (the WVM reference is 60 fps: seeking it with 24 fps frame numbers compares the wrong moments). On WVM v010 the
   nudges held: tone 42.6 to 48.5 and 41.4 to 47.4 on the held-out points, better on 54-60 % of shots, worse on 8-17 %.
   A second round from the nudged bake added +1.3 to +1.8 more; one nudge that cropped a face was dropped by eye. After later
   spec edits rebuild with `projects\WVM\tools\assemble.sh vNNN <hand-staged shots to skip> nudges1.json nudges2.json`.
7b. **Impact frames and shake from the reference:** `python -m bfs.hitmap find --ref ref\<clip>.mp4 --to <end> --fps 24 --breakdown <breakdown.json> --out edit\hitmap_vNNN.json`
   finds A-B-A inserts (white, ink, invert) and shake jolts. It is a reading: look at each candidate with its neighbour frames,
   keep the real ones in `edit\edit_vNNN.json` (mark anything added by us), then `python -m bfs.editfx apply` (skill `bfs-edit-finish`).
   Do not invent impact frames the reference does not have: WVM has four; its other hits are white flashes already in the performance.
8. **Score:** `python -m bfs.refbreak analyse <video>.mp4 --out study\remake_vNNN` then `python -m bfs.refbreak compare <ref breakdown> <remake breakdown>`.
   Report every part. `colour` is fed by the grade and `cuts`, `camera_pan_direction`, `flash_timing` come from the breakdown, so
   drive work from the independent parts (`tone_layout`, `motion_energy`, `action_placement`) and the `worst_shots` list.
   Score the **ceiling** first: the reference against a re-encoded copy of itself (WVM: 98.3 on metric 3, 97.7 on metric 2). Metric 3 (`"metric": 3` in the
   breakdown) measures motion on every frame; metric 2 sampled every 3rd frame and overrated anime drawn on threes. Never compare
   scores across metrics. No remake can beat the ceiling, so quote
   the remake against the ceiling and never promise a number above it.
8a. **Improvement loop (between full renders):** iterate on the shots a change touches, at final quality, and measure each round.
   - `python projects/WVM/tools/bakediff.py bake/vA bake/vB --out edit/diff.txt`: which frames and shots a spec change touched (the splice list).
   - `python projects/WVM/tools/flashmatch.py <ref breakdown> <remake breakdown> <ref.mp4> <remake.mp4> <out>`: reference flashes the remake
     misses and remake flashes the reference lacks, each on a before|flash sheet. Many "misses" are dark-to-bright cuts, not flashes: add only
     the ones a sheet shows as real, and soften flashes where the reference only brightens (WVM 64.0 s: reference 161->187, remake white-out).
   - `python projects/WVM/tools/flowcmp.py <ref.mp4> <frames dir> ... --ranges a-b`: optical-flow motion per range against the reference
     (refbreak's method at 24 fps). Static speed-line overlays read as no motion: the speedlines material now boils (4D noise on the film clock).
   - `python projects/WVM/tools/fxstrip.py <ref.mp4> <frames dir> <out> <centre frames>` plus an independent reviewer with the `vfx-review`
     rubric (it sees only the strips): the effect loop.
   - **Animation polish:** `"polish": true` in the performance runs `bfs.animpolish` in the bake: follow-through after fast stops (the
     contact frame does not move), head and hand drag, breath on holds; upper body only, so grounded feet do not slide. Stats:
     `python -m bfs.animpolish stats bake/vA bake/vB` (WVM v016 -> v017: frozen part-frames 56 % -> 49 %, acceleration pops 148 -> 129).
     `"handheld": 0.45` adds a zero-mean camera breath (two slow sines per shot); it does not change any shot's pan direction.
   - **Empty frame?** `python projects/WVM/tools/inframe.py bake/vNNN <frames>` projects every actor into the baked camera
     (x, y in 0..1, depth; OFF-SCREEN, behind the lens, hidden). In frame but unseen means an occluder: raycast in the
     built scene. WVM v028: stacked dust puffs (n 8-10 at alpha 0.3) hid the actor twice; a camera framed an actor that
     was still hidden (shot 87).
   - **Audit the whole film before a final render:** `python -m bfs.raytrace actors|fx --bake bake/vNNN --set <set.json> --every 2`
     (7 points per body part, own arms count, the face is half the score; body-wrapped auras/bursts/smears ignore their
     host). Place a missing effect where the reference shows it with `python -m bfs.raytrace place --frame F --xy x,y --depth d`,
     taken from the current bake's camera. Score the raw bake against the nudged one per shot and skip nudges that hurt:
     WVM v031 -> v032 took no-fighter shots 38 -> 28 and hidden effects 24 -> 15 (16 stale v010 nudges skipped). A face
     camera (`F`) re-aims at each key's head direction, so a fighter who turns mid-shot orbits it: use a fixed `C(..., keep=True)`.
     Timing: `bfs.impactframes compare`, `bfs.cutcheck --remake`, `bfs.sfxsync align`, `bfs.edl retime`; watching:
     `bfs.livewatch serve`. All in the vault note Frameworks/Inspection-Tools.
   - **Final render that keeps up with fixes:** `bash projects/WVM/tools/final_run.sh vNNN` (resumes). To fold in a newer
     bake, stop it by command line (on Windows the loop survives a stopped shell and goes on to R6; see the script head),
     move `renders/final_<rig>_<old>` to `_<new>`, delete only frames at or after the first changed shot (`bakediff.py`;
     an "all frames differ" line only means effect indices shifted), drop the last, possibly partial frame, and rerun.
     Check one early frame is unchanged at final settings (mean difference under 0.1 is JPEG noise).
   - **Read the score before you chase it** (WVM v033 to v039):
     - A cut the scorer misses in the remake merges two shots, and tone, motion and placement of both reference shots are
       then read off one wrong frame. Neighbouring shots in one set and one grade do not change the histogram enough
       (hd > 0.18) to read as a cut; `finish.sh` grades with `shotgrade --levels 0.85 --ref-video`, a per-shot luma
       curve toward the reference shot (simulated on v035: cut part 56.7 -> 64.3 with metric v4).
     - The scorer merges cuts under 0.15 s. Where the reference has a 2-3 frame micro-shot, keep the remake's cut on the
       first change: moving it to the second (WVM 2095, 2164, 2284) cost a hit and added an extra each.
     - Drive the camera pan from the newest breakdown (`break_v003`, metric 3+). `break_v001` sampled every 3rd frame
       and had the pan reversed or zero on 20 shots.
     - Impact cards: `front=1` puts a card in front of the shot's own cards and speed lines and keys it stepped, so motion
       blur does not fade a one-frame flash into the next. Keep them partly see-through: the reference's impact frames
       are drawn (silhouettes, bursts, a darker frame), and a flat full card counts but looks worse.
     - `impact_shake` (perf, degrees) kicks the camera at every burst, shards, ring or debris; no reference numbers feed it.
     - Measured floor: tone layout gains about 0.06 total points per re-staged shot, and no global relight helps (+0.8
       tone at best). The refbreak total is not reachable past the low 70s without shot-by-shot staging.
   - **Ruled out:** `projects/WVM/tools/refpose.py` (MediaPipe pose on the anime reference, 70 % of frames detected) with
     `posesync.py` cannot time actions: the real alignment scored mean best-lag correlation 0.45, the same as curves shifted by 240, 700
     and 1300 frames (0.45 to 0.48). Do not retime shots from it.
9. **Roblox:** `python -m bfs.rbxscene export --bake bake\vNNN --rig r15|r6 --set scenes\<name>.blend.set.json --out roblox\<name>.rbxmx`
   then `python -m bfs.rbxscene check roblox\<name>.rbxmx`. The owner inserts it in Studio (Workspace > Insert from File) and presses Play.
10. Review and gates: `python -m bfs.review film`, `python -m bfs.standard check`; tell the owner every accepted difference.

## Rules

- The score is structural (cuts, layout, colour, motion, placement), not pixel identity and not pose likeness. Never call it "the same".
- Do not tune scorer weights after the first full score. Weights frozen 2026-12-06 (refbreak metric v2, sum 1.0).
- The reference audio is a local practice file: the video with it is for private review, never uploaded or posted.
- Roblox: no uploads, no asset ids invented. The pack uses Parts, Motor6Ds, the built-in face and a client Script; it is silent.

## Evidence

- `python bfs\tests\test_animpolish.py`: 3 OK (follow-through after the contact frame, nothing crosses a cut, holds breathe).
- `python bfs\tests\test_camnudge.py`: 1 OK (a nudge turns round the pivot and keeps it in view; apply writes a new bake).
- `python -m unittest test_refbreak_motion` (in bfs\tests): 2 OK (metric 3 counts motion on held frames; metric 4 keeps the 0.15 s minimum shot length in seconds at 24 and 60 fps).
- `python bfs\tests\test_hitmap.py`: 1 OK (a white insert is one impact, a cut is none, hits in one film frame merge, editfx accepts the list).
- `python -m unittest discover -s bfs\tests -p "test_fightremake.py"`: 9 OK (hide, tilt and ground defaults, light_at, grounding, check, shot-language cameras, scorer, grade, Roblox joint round trip for R15 and R6 within 0.05 studs).

## Not verified

- The .rbxmx has not been imported into a live Studio yet (none was connected); the structure check and joint round trip passed.
- Roblox lighting presets approximate the Blender ones; the silhouette shot is approximated by black actors in white haze.

Vault note: `06-Projects/Blender-Studio/Frameworks/Video-Fight-Remake`.
