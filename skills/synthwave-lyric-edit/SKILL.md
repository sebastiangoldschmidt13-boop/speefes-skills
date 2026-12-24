---
name: synthwave-lyric-edit
description: "Make a neon 80s edit for a song or for any game: researches free gameplay clips, takes the game's colours, moments and screen layout, and cuts them with 3D props and chrome words. Use for synthwave, retrowave, night drive, fan edit, game hype or game trailer."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: music
  pack: reel-style-pack
  updated: 2026-12-22
---

# Synthwave lyric edit

The look was studied from a public short video. It never stands still: a new picture about every second, and the camera pulses on the beat.

**Category:** music. **Command:** `/synthwave-lyric-edit`.

## When to use

- A song, playlist or game needs heat, night and speed.
- The owner names a game: the film takes that game's own colours, moments and screen layout.
- The owner says neon, vinyl, 80s or sunset.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Research a game: find, fetch and study clips, first plan | `tools/game_look.py` | as soon as a game is named |
| Plan check, preview, render | `tools/synth_lyric.py` | always |
| Record player, glass and the hand with the phone in 3D | `tools/synth_3d.py` (Blender in the background, free; the hand needs the free add-on MPFB) | for the kinds `deck`, `glass` and `phone` |
| A hand that holds another thing | skill `human-grip` | when the phone becomes a cup, a wheel or a mic: solve the grip, look at all 8 sides, then replace `tools/phone-grip.json` |
| Look inside the live scene | Blender MCP (`get_objects_summary`, `render_viewport_to_path`) | only if Blender is open and connected |
| Own figure for silhouette and badge | skill `remove-background` | the owner's own picture |
| Find the song's name or link | Spotify MCP `search` | read only, gives no audio file |
| A shot no tool here can draw | vidIQ `vidiq_generate_video`, ElevenLabs image or video | **ask first**: credits, and it needs an AI label |

## Steps

1. Write 6 to 8 lines of up to five words, or use lines the owner has the rights to.
2. Copy `examples/plan.good.json` and write your shots. The kinds are listed by `python tools/synth_lyric.py --help`.
3. Render the 3D scenes once: `python tools/synth_3d.py render f-deck --view deck --seconds 2.5` and `python tools/synth_3d.py render f-glass --view glass --seconds 1.5`, `python tools/synth_3d.py render f-phone --view phone --seconds 1.5` (`--screen own.png` or a frames folder plays on the phone). Try `--still 0.5` first. Put the folders in the plan as `frames`. Without them the tool draws all three in 2D.
4. `python ../video-style-studio/tools/make_film.py synthwave-lyric-edit plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
5. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## A film for a game

1. `python tools/game_look.py find "GAME"` lists free clips with licence and length. Nothing found, or a better one at hand: ask the owner for a recording and use `add FILE DIR --rights own --owner NAME`. `--rights policy` needs the link to the publisher's video policy.
2. `peek LINK peek.png` shows small pictures across the clip. Choose 5 to 8 different moments: speed, a jump, a close-up, a wide view, the finish.
3. `pull LINK DIR --at 12,48,95 --len 4` fetches only those seconds. DIR is a work folder outside your notes.
4. `study DIR` writes `game.json` and `moments.png`: palette, light, cuts, movement, what sits fixed on the screen, best moments. Look at `moments.png`.
5. Say in one sentence what this game feels like, then `plan DIR plan.json --title "LAST LAP" --lines "a|b|c" --hud race`. `--hud`: race, action, quest or none.
6. Improve the plan: every line fits its picture, no look twice in a row, the fastest moment at the loudest beat. Looks of the kind `clip`: grade, duo, poster, wire, panels, window. `"screen": FOLDER` plays the game on the phone, in the ring and on the comic page.

The film names the makers of the clips at the end, and `OUT/description.txt` holds the links that must go into the description. Never show a game's logo as if the film came from its maker.

## The look, measured

| Part | Value |
|---|---|
| Colours | orange, hot pink, violet and deep blue on near black; teal only for small signs |
| Pace | a change about every 1.1 seconds, no still frames, about 125 BPM |
| Type | chrome title typed on, small captions with the newest letter in magenta, coral 3D words |
| Surface | halftone in the corners, scan lines, slight colour split, grain |
| Order | record, sunset, drive, phone, glass, silhouette, badge, comic page, then again with new words |

## Moves that fit

Push through the record into the sunset. A black palm wipes the picture. A block tear ends the glass. A slanted gradient bar opens the comic page.

The tool does these by itself:

- **Find the people:** the sunset starts close on the glowing title with two blurred friends in front, then the camera pulls back and the focus moves to them.
- **Lights off:** at the end of the drive the hotels go dark and only their neon outlines stay.
- **Focus pull:** each picture comes in soft, gets sharp, and goes soft before the cut. `"focus": false` in the plan turns it off.
- **Light wash:** coloured light crosses each picture once. `"leak"` from 0 to 1 sets how strong (0.34 if left out).
- Captions and stars stay still and sharp while the camera moves under them.

Size: made for [1080, 1920]. [1080, 1350] works too. Square is tight, and in wide format words overlap (tested 2026-12-22): the check warns.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/synth_lyric.py`: check, sheet, render.
- `tools/game_look.py`: find, peek, pull, add, study, plan.
- `tools/synth_3d.py`: the three Blender scenes. `tools/phone-grip.json`: the solved right hand, as numbers.
- `tools/motionkit.py`: the shared drawing engine of the pack.
- `tools/test_synth_lyric.py`, `tools/test_game_look.py`.
- `examples/plan.good.json`, `plan.bad.json`.

## Limits

- Game clips keep their makers' rights. Only clips with a free licence, own recordings, permission or a publisher policy. `find` searches Wikimedia Commons only: many big games have nothing there.
- The 3D scenes need Blender 5 and a graphics card. About 120 frames took a few minutes on this computer.
- Tears and neon can flicker. The flash check decides.

## Related

- `block-world-song-film`: the other 3D song style.
- `title-sequence-3d`: longer 3D openings.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
