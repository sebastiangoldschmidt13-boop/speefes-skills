---
name: game-beat-edit
description: "Cut real game clips to the kicks of a song: measured drop, speed ramps, 3D camera flights and 3D block text from Blender, sound effects, own original hardtekk or phonk track, 9:16, 4K. Finds free clips. Use for a Minecraft or game edit, hardtekk, phonk, velocity edit, beat sync edit or montage with a named song."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: music
  pack: reel-style-pack
  updated: 2026-12-22
---

# Game beat edit

Built from the owner's Minecraft hardtekk edit: 170 BPM, 43 shots in 25 seconds, every cut on a measured kick.

**Category:** music. **Command:** `/game-beat-edit`.

## When to use

- The owner names a game and a song and wants an edit.
- The owner says hardtekk, phonk, velocity, montage or sync to the beat.
- Not for neon titles and lyric words: that is `synthwave-lyric-edit`. Not for a story with own figures: that is `block-world-song-film`.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Find, look through and fetch free clips | `game_look.py` in `synthwave-lyric-edit/tools`: `find`, `peek`, `whole` | always, unless the owner brings clips |
| Find the exact version of the song, measure it | `tools/song_map.py` | always |
| List the shots of each clip | `tools/clip_shots.py` | always |
| First plan, check, preview, film | `tools/beat_edit.py` | always |
| 3D camera flights and block words | `tools/beat_3d.py` (Blender in the background, free): `box`, `twist`, `tunnel`, `title` | for shots with `scene` or `title` |
| Effects, song on the drop, loudness | `tools/edit_sound.py`, called by `beat_edit.py` | always |
| Make an own track on the same beats, for YouTube and any film without a chart song | `tools/own_track.py` (`--style hardtekk` or `phonk`) | the song may not be used outside the app, or the film needs no known song |
| Pacing theory | skill `beat-sync-editing` | a song with an unusual build |
| Find the song's name or link | Spotify MCP `search` | read only, gives no audio file |
| Look at the finished film | skills `video-qc-check`, `pacing-check` | before hand-over |
| Trend and outlier research | vidIQ MCP, Contendeo MCP | **ask first**: credits |

## Steps

1. Song: `python tools/song_map.py find "TITLE ARTIST"`. Several versions differ in tempo: a link from the owner decides. No link: show the two best and ask.
2. Map: `python tools/song_map.py map FILE song.json`, or `map preview:ID song.json` when there is no file. Read the bars: `X` is a hard kick. `--bpm` and `--drop` correct a wrong result.
3. Clips: `game_look.py find "GAME"`, `peek` the good ones, then `whole LINK CLIPDIR NAME`. Three to five clips with different places and light. Own recordings: copy them there and add author and licence to `clips.json`.
4. `python tools/clip_shots.py CLIPDIR`, then look at each `NAME.jpg`.
5. `python tools/beat_edit.py draft CLIPDIR song.json plan.json`. This is a start, not an edit. Choose the drop picture yourself, then go through every shot: subject in the middle (`x`), light change to its neighbours, no letters. See `references/plan-format.md`.
6. 3D: one `title` as the hook in the first second, one on the heavy kicks, and one or two of `box`, `twist` and `tunnel` where the song changes, four bars apart. `python tools/beat_3d.py demo look.png --scene tunnel --text "HARD|TEKK"` tries a look in seconds.
7. Extra sounds for what is seen (`fx`), at most one every bar.
8. `python tools/beat_edit.py make plan.json OUT`, look at `OUT/sheet.jpg`, fix, repeat. Then the same with `--go` in the background. `--song FILE` when the owner has the song file. When the cut is right, run it once more with `--size 4k`: only one 4K render at a time on this computer. `--name NAME` keeps a second version beside the first.
9. Own track: `python tools/own_track.py song.json track.wav --style hardtekk --title "NAME - TITLE (Hardtekk)" --plan plan.json`. It writes `plan.own.json`: the same film with this track, and `Music: NAME - TITLE` in the end credit in place of the song. Make that plan with `--name owntrack`. Never lay another track under a finished picture that still names the old song. `python tools/edit_sound.py mux plan.own.json --film PICTURE --fx fx.wav --track track.wav --out FILM` only mixes again.
10. Look at the film around the drop and at every shot the check names. At most three rounds, then hand over the film, `description.txt` and the second of the drop.

## What makes it hit

| Part | Value |
|---|---|
| Build | 4 bars, long pictures, then two eighths of black with one small sound |
| Drop | the brightest, strongest picture, with the only white flash of the first half |
| Cuts | only on measured kicks, half a beat to one bar long. One eighth each in a roll |
| Speed | fast after each kick, slow until the next. In-between pictures come from optical flow |
| Camera | push, shake, tilt in space and colour edge on each kick. Shutter blur in every move |
| 3D | the game picture becomes a side of a block, a tower whose slabs whip round one after the other, or breaks into blocks and opens a tunnel. Starts and ends exactly on the game picture |
| Words | block letters, one per kick, two to three words. Song title, a call or the name of the game, never lyrics |
| Way in | whip, zoom, spin, glitch, blocks, never four times the same. On fast rolls plain cuts |
| Light | bright and dark pictures alternate, but at most 3 flashes a second |
| End | the first picture again for one eighth, so the film loops |

## The song

The tool never fetches a song from YouTube, Spotify or TikTok, and neither do you: it is against their terms. Three ways are open:

- The owner gives a file they bought or have the rights to: `--song FILE`. The tool finds the drop in it and refuses another version by its tempo.
- The owner picks the song in the app. Hand over the film with effects only and say at which second the drop must fall. TikTok and Instagram license music only inside the app, and a business account sees fewer songs.
- An own track: `own_track.py` reads only tempo, bars and kick places from the map. It never reads the name of the song and cannot copy melody, sound or words. This is the version for YouTube. The title must not play on the title of the known song. A map can also be written by hand (see `references/plan-format.md`), then no song is needed at all.

The public 30 second preview is measured in memory and thrown away. If the drop is not in the preview, ask for the file.

## Clips and rights

Only free licences, own recordings, written permission or a publisher's video policy. Author and licence of every clip are fields in the plan, stand on screen at the end and in `description.txt`. A licence of the uploader does not cover the music in a trailer, so the clips' own sound is never used. Minecraft films carry the notice from `references/pack-rules.md` of `video-style-studio`.

## Files

- `tools/song_map.py`: find, map, align.
- `tools/clip_shots.py`: shots, movement, light, focus, subtitles.
- `tools/beat_edit.py`: draft, check, make.
- `tools/own_track.py`: own hardtekk or phonk track on a song map, made in code.
- `tools/beat_3d.py`: box, twist, tunnel, title.
- `tools/edit_sound.py`: effects, song, own track, loudness; `list` names the game sounds.
- `tools/test_game_beat_edit.py`.
- `references/plan-format.md`: every field and how to build the plan.
- `examples/plan.good.json` with `song.json`: the owner's edit. Its clips are not included: `check` names each missing one until yours are in `examples/clips`. `plan.bad.json`: typical mistakes.

## Limits

- Tempo and drop were tested on nine made songs and two real ones, all with a steady beat. Live drums or a changing tempo need `--bpm` and `--drop`.
- The draft knows movement and light, not meaning. Without a second look it is a random edit.
- The film needs about 6 minutes for 25 seconds at 1080x1920 and 60 pictures a second.
- 3D needs Blender 5 and a graphics card. Without it leave out `scene` and `title`: the rest works.
- Sound was checked by numbers. Listen once with the song before you publish.
- A free licence does not stop a platform's automatic claim. Keep the links.
- The own track was checked by numbers: kicks within one picture of the map, -14 LUFS, true peak under -1 dBTP, silence before the drop. Nobody has judged it by ear. Listen once. `--take 1`, `2` and so on give another hook, key and bass line.
- The hooks are written by hand in the tool: three for each style. After a few films with the same style add new ones.
- Small print and logos inside a trailer stay in the picture unless the crop leaves them out: `y` 0.44 with `zoom` 1.15 hides the lowest line, `x` from 0.42 hides a logo at the top left.
- The colour split on hits repeats the edge pixels. Films made before 2026-12-23 have a thin green or red stripe at the left and right edge on hits (np.roll brought in the opposite side).
- Blender gets 2048 MB shadow memory. After each 3D shot the tool prints "shadow memory enough" or "WARN | 3D ... | shadow memory full": then look at the shadows of that shot for flicker.
- Each Blender picture is checked; a damaged one is made again, three times at most.
- A clip that ffmpeg reads with errors is refused: download it again. Damage without a read error is not seen by the tool: compare the 4K film with the 1080 film picture by picture before you deliver.
- A very fast car or camera melts when a short piece is stretched over a long shot: keep the piece near real time there.
- `--size 4k` draws words, 3D and credits at 2160x3840. Clips are enlarged: 1.8 times from 2160 lines, 3.6 times from 1080 lines. Do not call that native 4K.
- A film of 25 seconds in 4K takes about 25 to 30 minutes (measured while other renders ran) and up to 10 GB of memory; the 1080 version stays the way to work.

## Related

- `synthwave-lyric-edit`: neon look and the clip search.
- `video-edit-master`: editing the owner's camera footage.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
