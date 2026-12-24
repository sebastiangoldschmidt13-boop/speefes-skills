---
name: bfs-script-breakdown
description: "Read and interpret a script for Blender Studio: parse a screenplay or plain story text into scenes and beats, then read what each beat means (feelings, events, who the camera is on, shot size, angle, sounds) and compile it into shots, mood plans, voice lines, sound cues and a shot list. Use when the user gives a script, screenplay or story and wants it broken down, understood, storyboarded or turned into shots."
---

# Blender Studio: script breakdown

The tool reads structure; you read meaning; the tool checks and compiles. Nothing is rendered or spoken here.

## When to use

- A script, screenplay or story text has to become shots.
- The user asks what happens in a script, how characters feel in it, or for a shot list from it.

## Steps

1. Parse: `python -m bfs.script parse <script.fountain> --out projects\<CODE>\script\<name>_v001_breakdown.json`.
   Scene headings start `INT.` or `EXT.`; a character name stands in capitals on its own line above the words.
2. Read the whole script, then fill the file (write a new version):
   - `project` (code), `style`;
   - `cast.<NAME>`: `behaviour` (from `data\behaviours`), `blend` (their character file, `main:minecraft`,
     `main:roblox`, `main:humanoid`, or null), `voice`;
   - every beat's `reading`: `summary` (what happens and why, one sentence), `subject`, `shot_size`
     (EWS WS MS MCU CU ECU), `angle`, `movement`, `base` (clip), `characters` `{NAME: {mood, strength}}`,
     `event` `{who, event, at_s}`, `sounds` (`synth:<preset>` or `find: words`), `seconds`.
3. How to read a beat: ask who wants what, what changes, and what the audience should notice. Read negations, irony and
   subtext ("I am not scared" said while backing away is scared). A feeling carries into later beats until you change
   it. An `event` lets the character's own behaviour decide the feeling; a mood in `characters` states it.
4. Check: `python -m bfs.script check <breakdown.json>`. Fix every error and unread beat.
5. Compile: `python -m bfs.script compile <breakdown.json> --out-dir projects\<CODE>\script\compiled_v001 [--voice-dir <wavs>]`.
   Read `shot_list.md` and the notes; `commands.txt` has the apply and render commands in order.
6. Show the owner the shot list before rendering many shots.

## Limits

- One framed character per shot: others get mood plans but are not placed.
- Shot numbers start at SH010 of each scene. Compile a script under its own project code, or point the renders at a new
  folder, so its names do not collide with shots that already exist.
- A mouth moves with a line only when its voice file exists at compile time (`--voice-dir`): the commands then make
  the mouth curve and the speaker's mood plan carries it. The character needs a mouth (face part or shape key).
- Lengths without voice files are estimates (2.5 words a second) and say so.
- No tool understands the story: the reading is the agent's, and the owner decides whether it is right.
- Voice lines are listed, not spoken (`bfs-voice-lines`); `find:` sounds still have to be found (`bfs-sound-lab`).
