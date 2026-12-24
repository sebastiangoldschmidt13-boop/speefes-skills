---
name: bfs-sound-lab
description: "Find, repitch, vary and synthesise sounds for Blender Studio films with sfxlab: search Openverse, the Internet Archive, Wikimedia and Freesound by licence, fetch one file only when the owner asks, repitch and retime, make seeded variations so a sound never repeats, synthesise from presets, and print metrics. Use when a film shot needs a sound effect or ambience, when a found sound must be changed, when footsteps or hits repeat too obviously, or when licence of a sound matters. The owner's ear decides quality, not the checker."
---

# Blender Studio: sound lab

`sfxlab` searches free sound libraries, changes sounds and makes new ones, and keeps a licence ledger. It prints numbers about a sound. It never says a sound is good.

## When to use

- A shot needs a sound: search first, synth second.
- A sound is right but wrong in pitch or length: repitch.
- One sound repeats too often (footsteps, hits): vary.
- Somebody asks if a sound can be used in a film: check the ledger.

## Steps

1. Search: `python -m sfxlab search "door slam" --licence cc0,by --max-seconds 10 --limit 20 --json`. Providers: openverse, internet-archive, wikimedia, freesound. Search downloads nothing.
2. Put the best hits in a `Templates/Sound-Card`: source link, licence, length, why it fits. Tell the owner.
3. Fetch only when the owner asks for that file: `python -m sfxlab fetch <provider>:<id>`. It writes a ledger row. Never pass `--allow-unknown` without the owner's yes (Guardrails 8).
4. Repitch: `python -m sfxlab repitch <in.wav> --semitones -3 [--tempo 1.0] [--formant for voices and creatures] --out <out.wav>`. Output is PCM wav and an existing file is never overwritten.
5. Vary: `python -m sfxlab vary <in.wav> --count 8 --seed 7 [--pitch 1.0] [--time 0.03] [--tilt 1.5] --out-dir <dir>`. Method (vault `Sound-Lab/Repitch-and-Variation`): small moves only, about 0.5 to 2 semitones, about 3 percent of time and about 1.5 dB of tilt keep a sound the same event; past about 3 semitones it reads as a different object. The first 30 ms are not stretched, so the hit stays a hit. `variants.json` logs every parameter. Keep the seed in the Sound-Card so the set can be rebuilt, and play the set to listen for near-identical files.
6. Synthesise: `python -m sfxlab synth --list`, then `python -m sfxlab synth <preset> --seconds 1.2 --seed 1 --out <wav>`. For game-style recipes with their own checks, use `sfx-craft` or `roblox-sfx-forge` and bring the wav back.
7. Measure: `python -m sfxlab check <wav>` prints metrics as JSON.
8. Name the cue for the shot: `IKF_SC01_SH010_sfx_003_door-slam.wav` in `audio\sfx\`.
9. The owner listens and decides.

## Own foley sounds and motion-synced steps

- 60 synth presets, all our own. For footsteps use `step-grass|stone|wood|sand|gravel|snow|metal|wool|water`; for
  moves `swoosh-light|heavy|cape|sword`; also jump, land-soft, land-heavy, cloth-rustle, splash-big, wind-loop,
  water-loop, impacts and UI. Variants: `python -m sfxlab synth step-grass --seed 1 --variants 6 --out-dir <new dir>`.
- From an animation: export the motion (`python -m bfs blender run bfs\blender\export_motion.py -- --blend <shot.blend> --out projects\<CODE>\audio\sfx\<name>_motion.json`),
  find the steps (`python -m sfxlab foley detect <motion.json> --out <events.json> --profile walk --surface grass --loop --frame-end 48`),
  mix (`python -m sfxlab foley mix <events.json> --out <shot.wav> [--ambience wind-loop --ambience-db -30]`), then check
  (`python -m sfxlab foley verify <wav or mp4> --events <events.json>`).
- The contact frame is the lowest ankle frame. On the in-place walk the sound lands about 11 frames after the legs are
  furthest forward: watch it; `--contact touchdown`, `--foot-point lowest` or `--add` change it.
- Nobody has listened to these sounds yet.

## Licence rules

- Every library file has a ledger row. Unknown licence means listening tests only, never a shipped shot (Rule R8, Guardrails 8).
- Attribution licences (by, by-sa) need their credit line kept with the sound. CC0 needs none, but record the source.
- The Freesound token comes from the environment variable `FREESOUND_TOKEN`. It is never written to a file or note.
- Log every repitch and variation with its parameters.

## Limits

- This skill has no checker of its own: `check` reports metrics, it does not judge. Only the owner's ear says if a sound is good.
- Quality words (warm, punchy) are not measured here.
- Downloads happen only when the owner asks for a named file (Guardrails 2).
