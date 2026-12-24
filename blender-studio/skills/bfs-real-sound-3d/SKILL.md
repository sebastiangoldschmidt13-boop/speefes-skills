---
name: bfs-real-sound-3d
description: "Build a video's sound from real recordings placed in 3D, timed to the frame and balanced by real-world loudness, as a binaural stereo mix plus a 360 ambisonic master, then check it with numbers. Use when a Blender Studio video needs footsteps, breathing, doors, clocks, phones, hum or score that sound real and sit in the room, when the owner asks for 3D, 360 or spatial sound, realistic timing, or how loud each sound is, or when a walk video's sound should be remade from library sounds."
---

# Blender Studio: real sound in 3D

Run from `<blender-studio>`. Tools: `bfs\samplemix.py` (the mix), `bfs\spatial.py` (ears, room, ambisonics, loudness). Note: `06-Projects/Blender-Studio/Frameworks/Real-Sound-3D-Mix`. Claude cannot hear: the checks prove placement, timing, level order and loudness; the owner's ear judges.

## When to use

- A POV walk or any shot with a compiled walk (`bs.povwalk.walk.v1`) needs sound that sits in the room.
- The owner wants 3D, 360, headphone or spatial sound, exact timing, or asks how loud each sound is.
- Replacing the synth-only sound of `bfs.walksound` with real recordings.

## The chain

1. **Sounds:** get recordings with `bfs-opensoundlibrary` or `bfs-sound-lab` (one file at a time, only when the owner asked; a ledger row each). CC0 first; CC BY needs a credit line in the post caption; never NC or unknown.
2. **Bank:** decode each to 48 kHz mono 16-bit WAV: `ffmpeg -i in.mp3 -ac 1 -ar 48000 bank\<name>.wav`. Which file feeds which role is the `BANK` table in `samplemix.py`.
3. **Mix:** `python -m bfs.samplemix mix --walk <walk.json> --bank <bank folder> --out <new.wav> --foa <new 4ch.wav> --report <new.json> [--lufs -15]`. Never overwrites. It also runs the check and prints faults.
4. **Read the report:** `events[]` lists each sound with its time, travel time, distance, direction and finished-mix peak. Tell the owner the numbers.
5. **Picture and encode:** mux onto the unchanged video (`ffmpeg -i video -i wav -map 0:v -map 1:a -c:v copy -c:a aac -b:a 192k`), then `python -m bfs.deliver verify --preset tiktok-vertical --frames-count <n> <mp4>`.
6. **Say what was not checked:** the sound by ear, headphones versus phone speaker, the 360 file in a real 360 player.

## What it guarantees (and how it is checked)

- Each sound's first instant lands on its walk time plus d/343 s: isolated events within half a frame (21 ms at 24 fps).
- Direction: off-centre sounds are louder in the matching ear; breath and heartbeat are head-locked; the score and heartbeat are non-diegetic.
- Level: peak SPL at 1 m per source (the `SPL` table), 1/d distance law, walls, floor and ceiling reflections, a hall tail; slam is the loudest event.
- Loudness: -15 LUFS integrated (BS.1770, tested against ffmpeg ebur128), true peak -2 dBFS, mono fold-down loss under 3 dB.

## Rules

- No file is overwritten; new names for every version.
- Slices must be single clean hits (`single_hit`); a double hit shifts timing by ~100 ms.
- Be honest about stand-ins (no carpet recording exists on the site: soft wood-and-sock steps, top end rolled off).
- Fetched sounds are never uploaded to Roblox or posted anywhere by Claude. The post credit goes in the caption (the video has no text).
- A new SPL value or compressor setting is a house value: say so and keep it in the note.

## Tests

`python -m unittest discover -s bfs/tests -p "test_spatial.py"` and `-p "test_samplemix.py"`.
