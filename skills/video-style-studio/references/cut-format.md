# The cut file of `voice_cut.py`

One JSON per Short. Paths count from the file's own folder.

```json
{"game": "minecraft", "scenes": "scenes", "voice": "voice", "fps": 30,
 "facts": {"stone": {"claim": "a 12 block fall onto stone costs 9 health", "source": "scenes/fall/log.json, health 20 to 11", "proof": "game"}},
 "lines": [{"say": "This fall onto stone costs almost five hearts.", "fact": "stone"}],
 "shots": [{"at": 0, "clip": "fall/top", "from": 0.2}, {"at": "costs almost", "clip": "fall/side", "from": "stone+0.75", "shake": [0.1]}],
 "captions": {"keys": {"stone": "r", "hearts": "r"}},
 "graphics": [{"kind": "bar", "at": "costs almost", "start": 1, "end": 0.55, "text": "HEALTH", "y": 0.13}],
 "sounds": [{"at": "stone", "sound": "boom"}]}
```

| Field | Meaning |
|---|---|
| `game` | `minecraft` or `roblox`: letters, card style, music voice |
| `scenes` | folder with one folder per scene, as `mc_scene.py` or `rblx_scene.py` leaves it: `<camera>.mp4` and `log.json` |
| `voice` | folder with `01.wav`, `02.wav` ... one per line, or one WAV for all. 16 bit |
| `letters`, `tempo` | pace of the own voice, see below |
| `pace` | speed of a Piper voice, smaller is faster (default 0.92; 0.84 gave 3.7 words a second with "ryan") |
| `font` | `minecraft`, `roblox` or a .ttf |
| `tail` | seconds after the last word (0.35) |
| `game_db` | loudness of the clips' own sound (-10; `minecraft` -14) |
| `cuts_late` | A whole number of frames every cut is moved after its word; default 0. `1` lands the cuts where the Scene Engine's editor puts them (within one frame) |
| `auto_sounds` | `minecraft`: `true` adds a boom on every shake and a pop on every `text` and `card`. `roblox`: jumps, landings and steps from the scene log with the sounds of the installed game, a boom on every impact |
| `loudness` | the finished film (-13 LUFS) |
| `voice_over` | how far the voice stands above everything else while it speaks (13 LU) |
| `music` | `{"on": true, "voice": "block", "bpm": 0, "db": -5}` or `{"file": "song.mp3", "start": 12}` for the owner's own licensed song |

## When

`at` is a second, `"line 3"`, or words that are said: `"five hearts"`, second time `"slime#2"`. `until` works the same way.

## Own voice

Films are spoken in the owner's own voice, with accent and way of speaking. It runs on this PC, without upload or cost.

1. Once: the owner records 30 seconds to 2 minutes of plain talking: alone, quiet room, no music, phone 20 cm away, in the language of the films.
2. Once: a Python environment in `~/dev/voice/env` with `chatterbox-tts==0.1.7` and `setuptools<81`, and in `~/dev/voice/model` six files of `ResembleAI/chatterbox` (MIT): `ve.pt`, `s3gen.pt`, `t3_mtl23ls_v3.safetensors`, `conds.pt`, `grapheme_mtl_merged_expanded_v1.json`, `Cangjie5_TC.json`. About 5.5 GB together: ask before the download.
3. `python tools/own_voice.py learn RECORDING` cuts, cleans and lifts a dull recording. It puts the liveliest stretch first (`refL.wav`): the model only hears the first 6 to 10 seconds, and a calm start makes a flat voice. Long pauses are cut to 0.32 s. Then speak four lines with two or three other starting stretches and keep the one with the best likeness and melody: the first pick was not the best one in our test.
4. Per film: `python tools/voice_cut.py say CUT.json own`. Each line gets four takes. Takes with a wrong word go out, then the one stays that is most like the owner in tone and pitch AND moves like the owner. Give each line a `feel`: `calm`, `normal`, `hype`, `shock` or `dry`, and end loud lines with "!". The melody of the take is then stretched to that feeling (`feeling.py`), only as far as every word stays clear. Lines that read `HEARD ...` must be listened to; write the word as it sounds in `read`.
5. `python tools/voice_cut.py say CUT.json draw` only fits the pace again: `letters` a second (18.5), never faster than `tempo` (1.18).

Rules: only the voice of a person who said yes. The recording, `refAB.wav` and the model stay on the PC. The inaudible mark for made speech stays in. Say on the platform that the voice is made with AI when its rules ask for it.

## lines
`say`; `read` if the voice needs another spelling; `fact` for every number or absolute claim, or `"opinion": true`; `pace`.
`facts`: `claim`, `source`, `proof` (`game`, `game files` or `docs`).

## shots
| Field | Meaning |
|---|---|
| `at` | first one 0. Cuts come 0.08 s before the word |
| `clip` | `scene/camera` |
| `from` | second in the clip, or an event of the log: `"go.arrive"`, `"stone+0.75"`; a game tick: `"tick 80-0.2"`; the moment a logged value changes after an event: `"health@land-0.3"`, `"xpLevel@big_orb"` |
| `speed` | 0.5 is half speed. Film with 60 pictures a second for it |
| `whip` | `right` or `left`. `flash`, `zoom`, `burst` (white squares fly out, with a pop): true |
| `split` | `{"clip": "scene/camera", "from": ...}`: two views side by side, this one left |
| `grade` | an ffmpeg filter for this shot: `"eq=gamma=1.2"` |
| `push` | slow push in over the whole shot, 0.08 to 0.12. Use it where the game camera stands still |
| `shake`, `punch` | seconds after the cut |
| `caption_y` | caption height (0 to 1) for this shot only, when a face sits where the words are |
| `band` | a second clip whose lower strip is laid in, for the hot bar and hearts |
| `crop` | `[x, y, zoom]`: a tighter fixed framing out of the same clip, x y = its middle as shares, zoom 1 to 1.8. One filmed clip gives two or three looks. With `split` only the left view; `band` stays whole |
| `crop_to` | second `[x, y, zoom]`, reached with a smooth move over the whole shot. Without `crop` it starts at the full picture |
| `open` | true: the first 0.25 s come out of a zoom blur, with a whoosh. Only the first shot, or a shot that starts with a new line (else WARN) |
| `dissolve` | 0.1 to 0.25 s: crossfade from the last picture of the shot before |
| `glitch` | true: 3 frames of split colour and shifted bands at the cut. Two within a second are a FAIL |
| `blurfill` | true: the wide (16:9) clip in full width in the middle over its own blurred copy. Or a picture file instead: `"blurfill": "map.png"`, then leave `clip` out. Captions move to `caption_y` 0.72 |

## graphics
`kind`, `at`, `dur` or `until`, `x` and `y` (0 to 1), `size`, `color` (w y r g a p o), `quiet` for no sound, `still` for no pop.

| Kind | Fields |
|---|---|
| `text`, `card` | `text`, new lines with `\n` |
| `key` | a key that is pressed: `text` ("SPACE") |
| `bar` | `start`, `end`, `text`, `wait`, `take`: health, progress |
| `timer` | `start`, `end`, `unit`, `digits`, `take` |
| `mark` | `ok`: tick or cross |
| `stamp` | `text`, `tilt` |
| `chat`, `toast` | `text`, `title` |
| `board` | `title`, `rows` `[["Ana", "120"], ...]`, `every` |
| `died` | `text` |
| `flash`, `iris` | `strength`; `radius` |
| `item` | `item`: file name of an item or block (`iron_sword`, `carved_pumpkin`), shown in an inventory slot; `no` crosses it out; `text` under it. Show it when its name is said |
| `versus` | `items`: two of them against each other |
| `tooltip` | `title`, `text`: the plate the game shows for an item |
| `level` | `n`, `of`, `text`: step on a ladder, green to red |
| `ruler` | `text`, `wide` (0 to 1): a bracket that grows between two things, with the measured distance |
| `note` | `text` (lines), `mark` (number of the line, from 0, that is marked yellow), `source`. For measured numbers or a passage of a named source |

A card that repeats the spoken words gives a WARN.

## picture graphics
Same `at`, `dur`, `until`, `x`, `y`, `size`, `quiet` as above. Every picture and clip, here and in `blurfill`, is the film maker's own capture: no third-party pictures, thumbnails, memes or logos go in. A clip is held in memory for as long as it is shown (about 4 MB a frame at panel size), so keep it to a few seconds.

| Kind | Fields |
|---|---|
| `image` | `file`: png, jpg, webp, gif, mp4, webm, beside the cut file. GIF and clips play and loop (a GIF keeps its own frame times), a clip's sound is not used. `wide`: share of the picture width (0.7), made smaller if too tall. `enter`: `pop` (default), `drop`, `rise`, `left`, `right`, `none`: 0.3 s with overshoot, a small swing and blur on the 2 fastest frames. `exit`: `fade` (default), `pop`, `up`. `frame`: `plain` (default), `card` (`title` and `text` under the picture, `color` for the title), `browser` (`title` in the bar), `phone`. `tilt` in degrees. `float`: false stops the tiny idle movement |
| `panel` | `file`: slides in over the lower part (`side`: `top` for the upper) as a split screen with a thin line, slides out again. `share` 0.4 to 0.6 (0.5). `fit`: `cover` (default, edges cut off) or `contain` (whole picture over its blurred copy). `x`, `y`, `size` do nothing. Captions lie over it: give the shot a `caption_y` outside the panel |
| `pill` | `text`, `icon`: `dot`, `tick`, `lock`, `star`; `color` (text, white), with `color` the icon too (yellow without). Default place 0.22, 0.11 |
| `point` | `x`, `y`: where the tip of the red arrow lands. `from`: degrees it comes from, 0 right, 90 above, 180 left, 270 below (45). `curve`: true for a bent one. Flies in, then nudges |
| `ringmark` | `x`, `y`, `rx`, `ry` (both as shares of the width): an ellipse drawn by hand in 0.4 s, `color` (r) |
| `forbid` | red see-through no-sign at `x`, `y`; `size` |
| `count` | counts from `start` (0) to `end`, `unit` behind the number, `digits`, `take` seconds, `text` on a dark pill under it, `color` |
| `emoji` | `text`: an emoji, drawn with the Segoe UI Emoji font of this PC; without the font a WARN and nothing. Joined emoji come apart |
| `sticker` | an icon drawn by our own code, white edge, pops in. **`name`**: an icon or a word for it (list below). `x` 0.5, `y` 0.3, `size` 1 (230 px; 0.4 to 3), `color`: letter or `#rrggbb`. `count` 1 to 8 beside each other. `swap`: a second icon it turns into, `swap_at` in seconds (halfway) |
| `picture` | a still of your own as a card that slides in and drifts. **`file`**: png, jpg, webp, gif. `x` 0.5, `y` 0.36, `width` 0.7 (0.1 to 0.95), `tilt` -2.5 (at most 15 either way), `enter`: `up` (default), `left`, `right`. `zoom`: 1 to 2, or `[x, y, zoom]`. `mark`: `[x0, y0, x1, y1]` draws a box, `[x, y]` an arrow; or `{"rect": [...], "at": 0.8, "color": "r"}`, `{"arrow": [x, y], "from": 45}`. All as shares of the picture |
| `reaction` | our own block player acts a feeling in a loop. **`name`**: a loop or a word for it (list below). `x` 0.5, `y` 0.3, `size` 1 (0.4 to 2.5), `color` of the shirt, `flip`, `tilt`, `speed` 1 (0.25 to 4) |
| `gif` | an animated file of your own (GIF, APNG, WebP), looped with the times in the file. **`file`**. `own`: true says that you made it, without it a WARN. `width` 0.5 (0.08 to 0.92), `x` 0.5, `y` 0.3, `frame`: `plain` (cut out, default) or `card`, `flip`, `tilt`, `speed` |
| `steps` | `items`, `now` (counted from 1): a row of pills at the top, the current one lit |

For a list film (`desk_film.py` of `speefe-rblx-explainer` places them by itself, except `stat`). Fields in bold are needed. All take `x`, `y` (middle), `size` (1), `quiet`, and stay 1.2 s without `dur` or `until`.

| Kind | What | Fields and what they are without you |
|---|---|---|
| `chapters` | where are we: a row of numbers in a dark pill, the current one open with its name | **`items`**: the names. `now` (1): counted from 1, 0 opens none. `color` (a): the open one. `line` (none): a small line above, in capitals. `stay` (false): true is there at once, without slide and sound. `stays` (false): true does not fade out, so that the next one can take over. Place 0.5, 0.085 |
| `big` | key words, big, no box | **`text`**: a word with a star in front is coloured: `"3 small *habits*"`. New lines with `\n`. `color` (y): the starred word, all others are white. Too long a line gets smaller. Place 0.5, 0.2 |
| `stat` | a dark panel: what is counted, the number, a bar that fills | **`end`**. `start` (0). `text` (none): what is counted, shown in capitals. `unit` (none): behind the number. `digits` (0). `of` (none): the whole, shown as "/ 100"; the bar is full there, without it at the larger one of `start` and `end`. `take`: seconds it counts (1.2, at most 60 % of its time). `wide` (0.82): share of the picture width. `color`: number and bar; without it a yellow number, white while it counts, and a light blue bar. Place 0.5, 0.2 |
| `recap` | a picture out of the film as a card with its number: comes up big, then flies into a row | **`file`**: a clip or picture beside the cut file. `from` (0.5): second in the clip. `n` (1) and `of` (3): which card of how many. `text` (none): its name. `color` (a): frame and number. `row` (0.2): height of the row. `hold` (0.55): seconds before it flies, the flight takes 0.28 s. `zoom` (1.25), `cx`, `cy` (0.5): the part of the picture that is shown. Comes up at 0.5, 0.42. Give all cards of a row the same `until` |

`check`: FAIL for a missing file or an unknown `enter`, `exit`, `frame` name. WARN when one of these covers the caption line, or lies over another graphic for more than 0.3 s (`point`, `ringmark`, `forbid` may lie on things). `recap` moves, so nothing warns when it covers something. A `from` behind the end of the clip gives a black card, also without a warning. Keep important things out of the lowest 18 % and the right 12 % below the middle.

### Names
`sticker`: robot brain chat prompt folder file note link graph database key lock open_lock shield bug wrench gear plug server cloud laptop phone clock stopwatch hourglass coin money chart_up chart_down warning check cross question bulb star trophy fire bolt rocket bomb magnifier eye trash box blocks chest gate player crowd arrow target.
`reaction`: laugh cry facepalm mindblown sweat sleep shock side_eye thumbs_up dance money_rain think typing party on_fire loading.
`stickers.find(word)` is for things, `reactions.find(word)` for feelings. Both know `think` and `loading`; the `kind` decides.

### Effects of one moment
Same `at`, `dur`, `until`, `quiet`. The first nine change the whole picture; captions and graphics lie over them and stay clean. They are graphics, tied to a word. The shot fields `punch`, `confetti`, `lines`, `spot`, `freeze` and `gray` are something else and stay as they are.

| Kind | What | Fields and what they are without you |
|---|---|---|
| `punch` | sudden zoom on a point, 2 px shake, hard stop | `x` 0.5, `y` 0.45, `zoom` 1.35 (1.05 to 2) |
| `freeze_grey` | the picture stops and turns grey, a pen marks one thing | `ring` `[x, y, radius]` (its inside keeps the colour) or `arrow` `[x, y]` with `from` in degrees; `color` (y) of the pen. No cut while it stands: FAIL |
| `speedlines` | rays from the edge to a point | `x` 0.5, `y` 0.45 |
| `spotlight` | all dark but one round place | `x` 0.5, `y` 0.45, `radius` 0.24 of the width (0.08 to 0.6) |
| `alarm` | red edge that pulses | `rate` 1.7 a second, at most 2 |
| `crt` | short old-screen look | none |
| `rewind` | tape look with two arrows. The clip does not really run back | `x` 0.5, `y` 0.42: the arrows |
| `shockring` | a ring that bends the picture runs outward | `x` 0.5, `y` 0.45 |
| `confetti` | paper from both sides, or from one point | `x`, `y` (none) |
| `letters_shake` | ONE word that trembles | **`text`**, `color` (r), `size` 1 (0.4 to 2), `x` 0.5, `y` 0.3 |
| `tier` | a badge slams in: W, FIXED, LEGIT green; L, NOPE, FAIL red with cracks; other words gold | **`text`** up to 8 letters, `color`, `size` 1 (0.4 to 2), `tilt` 6, `x` 0.5, `y` 0.3 |

When to take what (`python tools/memefx.py` prints it, `memefx.suggest(role, used)` picks one):

| Line | Reaction | Effect |
|---|---|---|
| hook | shock, side_eye, mindblown | punch, letters_shake, speedlines |
| question | think, side_eye | spotlight |
| mistake | facepalm, sweat, on_fire, cry | freeze_grey, tier NOPE, alarm |
| danger | sweat, on_fire, shock | alarm, freeze_grey |
| twist | mindblown, shock | shockring, punch, crt |
| the same again | facepalm, side_eye | rewind |
| proof | none | spotlight, freeze_grey, punch |
| result | thumbs_up, party, dance | tier W, confetti, shockring |
| money | money_rain | punch |
| work, waiting | typing; loading, sleep | speedlines; crt |
| joke | laugh, dance | punch |
| a step that is explained | none | none |

At most 4 reactions and 3 effects in 40 s, the effects of the shots counted in; no reaction twice. Never together: two figures; two whole-picture effects; two big words (`tier`, `letters_shake`, `stamp`, `big`); `freeze_grey` and a figure; `alarm`, `crt` or `rewind` and `letters_shake`; `punch`, `shockring` or `freeze_grey` and a `point`, `ringmark` or `forbid`; `confetti` and `alarm` or `freeze_grey`. `check` gives a WARN for each, and a FAIL for more than three changes of light in a second.

A `point` in a `spot` shot is not darkened: graphics lie over the shot's effects.

## sounds
`sound`: whoosh, cut, pop, click, tick, key, chime, boom, stamp, riser, swell, place, step, dig, pass, cards, shutter; `game:block.slime_block.fall` plays the sound from the owner's Minecraft; or a file. `gain`, `after`, `len`. Shots and graphics bring their own sounds.

New since 2026-12-25: `suck` (air before a hit, ends on its moment), `drop` (the floor falls away: once a film), `heart`, `ding` (one step higher each time), `rumble`, `halt` (a tape stops: at the problem), `sparkle`.

`len`: length in seconds, for `whoosh`, `suck`, `riser`, `rumble`, `motor`, `typing`, `risehit`, `reverse`, `airsoft`, `airfast`, `airlow`, `slip`, `ooh`, `cheer`. All others have their own length. `{"at": "writes", "sound": "typing", "len": 1.4}`.

| New since 2026-12-28 | When |
|---|---|
| `deepboom`, `subdrop` | the absurd reveal, at most twice a film; the one biggest moment |
| `thud`, `door` | a verdict or heavy word lands; something is final |
| `heartbeat`, `countdown` | the answer is still open; every step of a number |
| `risehit`, `reverse` | leads into a big picture; pulls into a cut and stops on it |
| `airsoft`, `airfast`, `airlow` | a calm glide; a quick cut or small thing; a big thing moves |
| `tapestop`, `scratch`, `glitch` | "but there is one problem"; "wait, what?"; a crash |
| `correct`, `wrong`, `register` | right; wrong; money |
| `ping`, `camera`, `mouse`, `typing` | a message; a proof or screenshot; a click; text is written |
| `flip`, `slip` | the next page or point; a note or source slides in |
| `spring`, `plop`, `glass`, `glint` | silly; a label appears; a tiny accent; something shines |
| `ooh`, `cheer` | an audience: listen first |

`"sound_design": true` places them by itself: every impact gets `suck` before it, a short hole in the game's own sound and a hit after it, the last impact also `drop`; levels climb with `ding`; a number that falls ticks faster; a bar that falls to a quarter or less brings `heart`; `freeze` brings `halt`; `spot` brings `swell`. Leave `auto_sounds` off then. A graphic with `quiet` stays silent. Shot field `hush: 0.4` makes the hole at that second without an impact.

Picture graphics and `open` bring their own sounds: whoosh for what flies in (`panel`, `point`, `image` with drop, rise, left, right), pop for the rest, ticks while a `count` or `stat` runs, a click for `chapters`, a pop for `key` (with the sound of a key press), a pop and a whoosh for `recap`. `quiet` and `enter: none` stay silent. `confetti` and the `party` reaction bring `sparkle`.

## Words
With whisper.cpp on the computer (`WHISPER_CLI`, `WHISPER_MODEL`, or found by itself) each word is timed from the real voice. Without it the time is shared out by the length of the words: fine for cuts, rough for a hit on one word.

## captions
`size`, `y` (0 to 1, for the whole film: the middle of the line, 0.625 without it), `words` (3), `keys` (word to colour), `caps`: true for capitals as in a Minecraft film, `on`: false. A shot's `caption_y` wins over `y`.

| Field | Meaning |
|---|---|
| `pop` | true: the words grow from 0.7 to 1 within 2 frames |
| `box` | true: a dark box behind the line (default false) |
| `sing` | true: the word being spoken is brighter and larger than the rest of its line (in a `minecraft` film only brighter) |

## A `minecraft` film

- Captions: the game's own letters from the installed client, capitals, up to 3 words, cut at `,.:;?!`, 0.15 s before the word, held until the next ones (the last one 0.6 s after its word). `size` is screen pixels per font pixel (7). `y` is the middle of the line; without it the line starts at pixel 1150.
- `text` graphics: the game's letters, `y` pixel 700, `size` 1.0, on the word itself, 2 s unless `dur` or `until`.
- `whip`: a sideways smear on 1 frame before the cut and 3 after it (30 fps), with a whoosh 0.22 s before it (no slide).
- `shake`: the whole shot 5% closer, jolts that die away.
- Sound: the clips' own sound, only the sounds you name (plus whoosh on a whip, pop on a burst). `pop`, `whoosh` and, from the installed game, `click`, `levelup`, `orb`, `hit`, `explode`.

## The mix
`voice_mix.py` runs in every film. The voice: rumble out, tone moved to the average spectrum of speech with extra weight on 2 to 5 kHz, sharp s held back, every phrase at the same level. The rest: down while somebody speaks, back up between the lines, a quiet game lifted. `make` prints the numbers; good ones are: voice 12 LU or more over the rest, lines even within 7 LU, -13 LUFS, peak under -1 dBTP. A person has to listen once.
Put the music lower with `music.db`, single sounds with `gain`. For a film from another editor: `python tools/voice_mix.py VOICE.wav BED.wav OUT.wav`.

## Effects inside a shot
| Field | Meaning |
|---|---|
| `impact` | `[second]`: three drawn pictures on a hit. `look`, `impact_at`, `impact_box`. One a second at most, only on the big moments |
| `puff` | `[[second, x, y, size]]`: dust ring where feet land, x y as shares of the picture. Take the second from the scene log and the place from the frame |
| `confetti` | `[[second, x, y]]`: paper for the winner |
| `lines` | `[from, to]`: speed lines from the edge, `lines_at` is the free middle |
| `spot` | `[x, y, radius]`: all dark but this place. `spot_at` `[from, to]` |
| `gray` | second at which the colour goes out: only at the biggest hit of the film |
| `shake`, `punch` | `[second]`: jolt, short zoom |
| `game:` sounds in `roblox` | `game:jump`, `land`, `steps`, `up`, `explode`, `ouch`, `splash`, `fall`, read from the installed player, never copied |
