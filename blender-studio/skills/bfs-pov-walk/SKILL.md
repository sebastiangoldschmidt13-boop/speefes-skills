---
name: bfs-pov-walk
description: "Make a first-person (POV) walk through a Blender set as a postable video: a person's-eye camera with head bob, breathing and look-arounds, events in the scene (lights flicker or die, a door slams, ripples where steps land in water), a placed stereo sound mix (footsteps per surface, breathing, room tone, lamp hum, positional props, drone), an optional creepy edit, and a 9:16 encode. Use when the owner asks for a camera walk, someone walking through, POV, found-footage or backrooms-style walk, footsteps and breathing, or a creepy/liminal walk video."
---

# Blender Studio: POV walk video (camera, sound, edit, encode)

Run from `<blender-studio>`. Blender headless only. The worked example is project DRMC, "Almost Home: don't look back" (`projects\DRMC\walk\`).

## The chain

1. **Plan** (`bs.povwalk.v1` JSON, written by hand). It holds the path, speed keys, eye height, stride, looks (targets, or yaw/pitch offsets; `snap` marks a startled turn), surfaces, breath keys, gasps, lights (keys, flicker), rotations, water ripples, and sound sources. Write the beats first as a timeline: when the walker passes each prop, what they look at, and when the scare lands. Then place the looks and events on that timeline.
2. **Compile:** `python -m bfs.povwalk plan --plan <plan.json> --out <new walk.json>`. It works out every frame and every event, and checks head-turn speed, step cadence and bob size.
3. **Apply and test frames:**
   `blender -b --factory-startup <scene.blend> --python bfs/blender/povwalk_apply.py -- --walk <walk.json> --out <new.blend> --frames-dir <new folder> --samples 64 --only 1,100,200`
   Look at the test frames: framing, whether looks land on the props, light events, ripples. Note the seconds per frame before committing to the full render.
4. **Full render:** the same command without `--only`, run in the background. Frames are JPEG (disk is tight).
5. **Sound:** `python -m bfs.walksound mix --walk <walk.json> --out <new.wav> --mood creepy|calm`. The check reports faults only (clipping, silence, length, footsteps that do not stand out). Claude cannot hear, so the owner's ear judges the sound.
   Real recordings placed in 3D (binaural stereo and a 360 master) instead of synthesis: `python -m bfs.samplemix mix --walk <walk.json> --bank <folder> --out <new.wav> --foa <new 4ch.wav> --report <new.json>`; skill `bfs-real-sound-3d`. Recordings come from `bfs-opensoundlibrary`.
6. **Edit (optional, creepy):** `python -m bfs.creepyedit apply --frames <frames> --walk <walk.json> --out <new folder>`. It never draws text.
7. **Encode for posting:** `python -m bfs.deliver encode --preset tiktok-vertical --frames <edited> --fps 24 --audio <wav> --out renders\<CODE>\<name>.mp4`, then `python -m bfs.deliver verify --preset tiktok-vertical <mp4>`.
8. **Review:** watch frames across the clip, check the hits line up with the sound, and say what was not checked. Delete only our own intermediate frames once the mp4 is verified.

## House values (ours, not sourced)

- Walk: bob 2.2 cm at 1 m/s, sway 1.2 cm, roll 0.5°, handheld 0.35°, stride 0.62 m. A head turn faster than 260°/s fails the check unless the look is marked `snap`.
- Sound levels in dBFS at 1 m: carpet step -17, water step -13, gasp -14, clock -26, phone -5, drip -27, lamp clunk -10, slam +8 at a 3 m reference. The mix body sits at -21 dBFS RMS with a -1 dBFS ceiling. The hall reverb has RT60 1.05 s.
- Creepy edit: saturation goes from 0.62 down to 0.40 over the clip, the frame darkens by up to 28%, grain is 0.022 to 0.034, the heartbeat vignette pulses at 1.25 Hz in the last third, and the slam gets 0.4 s of shake with three glitch frames.

## Rules

- **The scare must be fair:** set it up with sound first (a phone that stops, a flicker), then land it on one clear event. No jump-scare faces or figures. The studio builds no people for scares, and no text appears on screen.
- **Steps must match the picture:** footsteps come only from the walk's own step list, so the sound and the head bob agree. A step in water also starts a ripple ring in the water material.
- **Disk and files:** C: is near its floor. Render JPEG frames, encode, verify, then remove our own frame folders. Never overwrite anything: every output is a new name.

## Tests

```
python -m unittest discover -s bfs/tests -p "test_povwalk.py"
python -m unittest discover -s bfs/tests -p "test_walksound.py"
python -m unittest discover -s bfs/tests -p "test_creepyedit.py"
```

## Limits

- The camera has no body: no hands or feet are ever in frame.
- The pan is simple stereo, with a low-pass for sounds behind the camera; there is no HRTF.
- The ripples are bump rings on the water shader, not a fluid simulation.
- The walk does not test for collisions: keep the path inside the set by hand.
