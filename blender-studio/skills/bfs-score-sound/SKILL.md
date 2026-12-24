---
name: bfs-score-sound
description: "Make the sound of a Blender Studio film: a composed score on sampled instruments (FluidSynth and the GeneralUser GS SoundFont) plus layered sound effects placed on cue times, mastered to about -14 LUFS, with a checker and spectrogram pictures. Use when a video needs music and sound effects, when the old synth music sounds like random beeps, when sound has to hit the cuts, drops, silences and impacts of a cue file, or to check a finished audio file for loudness, clipping, stereo, silence and timing."
---

# Blender Studio: score and sound

Run from `<blender-studio>`. Nothing is downloaded or uploaded. This replaces the sine-and-noise bed of `bfs.music` for films that need real music.

**A passing check is not a good soundtrack.** The tool measures faults. Nobody's ear is part of it. The owner listens and decides.

## Commands

```
python -m bfs.score styles
python -m bfs.score render --cues data\score\take-v1.cues.json --style dark-orchestral --out projects\CINE\audio\CINE_score_dark-orchestral_v002.wav
python -m bfs.score check projects\CINE\audio\CINE_score_dark-orchestral_v002.wav --cues data\score\take-v1.cues.json
python -m bfs.score picture <wav> --cues <cues.json> --out renders\_checks\score_v002\<name>.png
python -m bfs.score picture <wav> --cues <cues.json> --out renders\_checks\score_v002\<name>_ffmpeg.png --ffmpeg
```

Nothing is overwritten: take the next version number. `--seed N` on `render` gives another performance of the same notes' rules. The same cues, style and seed give the same file.

## Steps

1. Write the cue file from the edit (below). Use the real cut and action times.
2. Render two or three styles. A 15 s film takes about 15 s each.
3. `check` each file. Exit 1 means a fault: fix the cues or the style, render under a new name, check again. Read every warning.
4. Draw the pictures of the mix and of the effect stem and look at them.
5. Give the owner the files to hear, with the warnings. They pick the style.
6. Put the chosen WAV on the picture (`python -m bfs.deliver encode --preset <id> --frames <folder> --fps 24 --audio <wav> --out renders\<name>.mp4`).

## Cue file (schema `bs.cues.v1`)

```
{"schema":"bs.cues.v1","seconds":15.0,"bpm":96,
 "sections":[{"from_s":0,"to_s":5.0,"mood":"tension"}, ...],
 "events":[{"t":4.5,"kind":"grip","for_s":0.4,"intensity":0.6,"pan":0.0}, ...]}
```

- Moods: `tension`, `drive`, `silence`, `impact`, `aftermath`. Sections are in order and do not overlap.
- The first `drive` start is the drop. Chords restart on each section, so put section borders on the beats you want.
- In an `impact` section the music lands on the first `impact` event inside it, not on the section border.
- At the start of a `silence` everything that began before it (music, effect tails, reverb) is muted and stays muted. Events inside the silence still play.
- Kinds: footstep, cloth, grip, sword-draw, whoosh, charge, lightning, impact, boom, debris, sparks, embers, riser, heartbeat, wind.
- `t` is where the sound **starts**. A `whoosh` starts at `t` and peaks about 0.45 x `for_s` later. A `riser` starts at `t` and ends, at its loudest, at `t + for_s`. `wind` and `embers` fade in from `t`.
- `intensity` 0 to 1 (0 is about 14 dB under 1). `pan` -1 to 1. `for_s` is optional.
- The film example is `data\score\take-v1.cues.json`.

## Styles (`data\score\style-<name>.json`)

| Style | Key | Loop | Character |
|---|---|---|---|
| dark-orchestral | D minor | i VI iv V | low strings, horn tune, choir, timpani, taiko |
| epic-hybrid | C minor | i VI III VII | synth bass and sub, rock-style kit, fast strings, trumpet and horns |
| eerie-then-huge | A phrygian | i bII iv bII | music box, bowed glass, slow cello pulse, no kit, then full choir and orchestra on the hit |

A style holds the key, a chord loop per mood with weights, a motif in three forms (`hint`, `drive`, `close`; notes are `[chord slot, start 0..1, length 0..1, semitones above the tonic]`), and parts. A part is a SoundFont preset (`bank`, `program`; drum kits use bank 128), a mix strip (`level_db` or `peak_db`, `pan`, `width`, `hp`, `lp`, `send_db`, `haas_ms`) and, per mood, rules with a role: chords, bass, ostinato, motif, drums, roll, stabs, hit, toll, swell, arp. Notes come only from these rules; the random generator only moves timing (a few ms) and velocity. Keys: `minor` or `phrygian`. Bar of four beats.

## What a render writes

- `<name>.wav`: stereo, 48 kHz, 16 bit.
- `<name>.json`: chords, parts, event placement, master numbers, SoundFont licence.
- `score_stems\<name>_music.wav` and `_sfx.wav`: the master's gain and fade, without its compressor and limiter.
- `soundfont-licence_GeneralUser-GS.json` beside the renders. Keep it with the audio: the SoundFont is free for music, private or commercial, and its author says he cannot be 100 percent sure where every sample came from.

## What `check` measures

Faults: not stereo 48 kHz or the wrong length; loudness more than 1 LU from -14; true peak over -1 dBTP; samples at full scale; DC offset; near mono or out of phase; a silence less than 15 dB under the loudest section or over -42 dBFS between its events; a hit event with no energy onset within 20 ms; fewer than 60 percent of hit events showing in the mix; no onset at the drop; a riser that does not swell; shrill, bass-only, noise-like or gappy sound; no fade at the end.

Event status: `ok` (onset in the mix), `ok-stem-only` (onset in the effect stem, none in the mix), `covered` (under a louder event: only its placement in the report supports it), `unconfirmed` (no stems to settle it).

Warnings: `likely buried` (the effect is more than 6 dB under the music in its own band), a loud lead-in to the hit, a weak loud-quiet arc, few notes in the key.

The strict test needs the `.json` report and `score_stems\` beside the WAV. A WAV alone still checks, but a single late effect may only show as `unconfirmed`: move the three together.

## Limits

- Nobody has heard these tracks through this tool. Judge them by ear, on headphones and on a phone.
- The checker finds shrill sound, not muffled sound. These mixes are dark (well under 1 percent of the power is above 6 kHz).
- An onset in the mix is hard to measure for soft or slow sounds (cloth, whoosh) and impossible under a louder hit. The 25 ms rise test says whether a start can be measured, not whether it is heard.
- The band margin (`over_music_db`) compares levels, not hearing.
- One SoundFont: solo strings and brass sound sampled. No live playing, no articulation changes within a note.
- The writing is rule-based on a hand-written motif and loop per style. A new film of another shape gets the same ideas arranged to its sections, not a new composition.
- Pictures: the default one is our own FFT (logarithmic, long and short windows cross-faded around 350 to 900 Hz). `--ffmpeg` uses `showspectrumpic` with a linear axis (its logarithmic axis drew a false line near 560 Hz).

## Files

- `bfs\score.py`: cues, styles, writing, FluidSynth, mix, master, check, pictures.
- `bfs\score_sfx.py`: the layered effects.
- `bfs\tests\test_score.py`: `python -m unittest discover -s bfs\tests -p "test_score.py"`.
- Needs `<dev>/audio-tools` (or `BFS_FLUIDSYNTH`, `BFS_SOUNDFONT`) and ffmpeg. A render refuses to start under 3 GB free on the drive.
