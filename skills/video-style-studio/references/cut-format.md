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
`sticker`: robot brain chat prompt folder file note link graph database key lock open_lock shield bug wrench gear plug server cloud laptop phone clock stopwatch hourglass coin money chart_up chart_down warning check cross question bulb star trophy fire bolt rocket bomb magnifier eye trash box blocks chest gate player crowd arrow target basepart luau remote_event spawn baseplate curve playtest player_count mesh shop prompt_bubble text_token context_window skill_card rules chip robot_team toolbox branch tag table_view calendar pencil book sword pickaxe heart potion torch egg dynamite bucket armour gem island portal map flag gamepad exclamation skull score_100 crown boom eyes broken_heart siren running_out arrow_up arrow_down gift bell video image camera palette speaker microphone cursor download.
`reaction`: laugh cry facepalm mindblown sweat sleep shock side_eye thumbs_up dance money_rain think typing party on_fire loading rage wait_what slow_clap mic_drop panic_run popcorn salute big_brain; a block cat: cat_stare cat_nod cat_cup cat_type cat_sleep cat_jump; a robot: bot_think bot_error bot_love bot_lift.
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

### More effects of one moment, and drawn transitions
Same `at`, `dur`, `until`, `quiet`. They change the picture itself; captions and graphics lie over them and stay clean. The kind `impact` is a drawn star at one place. The shot field `impact` is something else and stays as it is.

| Kind | What | Fields and what they are without you |
|---|---|---|
| `impact` | a drawn star bursts at the place of the hit, splinters fall. 0.6 s | `x` 0.5, `y` 0.45, `size` 1 (0.4 to 2), `color` (o) |
| `lightning` | a bolt from the upper edge into a point. 0.6 s | `x` 0.5, `y` 0.5, `size` 1 (0.4 to 2.5), `color` (a), `from` in degrees (it comes from the outer side) |
| `smoke_poof` | a drawn cloud jumps up and is eaten by holes. 0.75 s. It covers from 0.05 to 0.15 s: put the swap there | `x` 0.5, `y` 0.45, `size` 1 (0.4 to 1.6), `color` (#eef0f6) |
| `sparks` | hot splinters fly up and fall. 0.9 s | `x` 0.5, `y` 0.45, `size` 1 (0.4 to 2.5), `way` 90 (degrees, 90 is up), `spread` 150 (20 to 360) |
| `glow_outline` | a line of light runs round the thing in a circle and stays on it. 1.1 s. Finds nothing: the circle glows | `x` 0.5, `y` 0.45, `radius` 0.22 of the width (0.08 to 0.45), `pick` bright, dark or colour (bright): what sets the thing apart, `color` (a) |
| `hologram` | a box of blue scan light opens over a part of the picture. 1.1 s | `box` `[x0, y0, x1, y1]` [0.18, 0.28, 0.82, 0.62], `color` (a) |
| `zoom_blur` | the picture rushes at a point and is sharp again. 0.5 s | `x` 0.5, `y` 0.45, `size` 1 (0.4 to 2.5) |
| `magnify` | a lens stands on a point and shows it bigger. 1.15 s, to read something take `until` | `x` 0.5, `y` 0.45, `radius` 0.25 of the width (0.08 to 0.45), `zoom` 2 (1.3 to 5), `color` (y) of the rim |

**Transitions.** `at` is the same `at` as that of the shot they lead to. Half of the frames lie before the cut, half after it. No `dur` and no `until`: `frames` is 6, 8, 10, 12 or 14, counted at 30 a second.

| Kind | What | Fields and what they are without you |
|---|---|---|
| `slide_push` | the new picture pushes the old one out | `frames` 10, `way` left, right, up or down (left) |
| `zoom_through` | into a point of the old picture, the new one opens there | `frames` 10, `x` 0.5, `y` 0.45 |
| `shape_wipe` | studs or blocks cover all, the cut lies under them | `frames` 14 (10 or more), `shape` stud or block (stud), `way` left, right, up or down (up), `color` (a for stud, g for block; white is made darker) |
| `glitch_cut` | strips slip and the colours part, strips of the new picture come through | `frames` 8 |
| `page_peel` | the old picture is a sheet that is pulled off by its corner | `frames` 14 (12 or more), `way` left or right (left) |
| `pixel_melt` | the old picture turns to big pixels and runs down | `frames` 14 (10 or more) |

When to take what (`python tools/vfx_more.py` prints it, `vfx_more.suggest(role, used)` gives effect, transition, why and what may not lie beside it):

| Line | Effect | Transition |
|---|---|---|
| hook | impact, zoom_blur | none |
| question | magnify, hologram | none |
| mistake | smoke_poof, impact | glitch_cut, pixel_melt |
| danger | lightning, impact | glitch_cut |
| twist | lightning, zoom_blur, smoke_poof | zoom_through, glitch_cut |
| the same again | none | pixel_melt, slide_push |
| proof | magnify, glow_outline | zoom_through |
| result | sparks, glow_outline, impact | shape_wipe |
| money | sparks, glow_outline | none |
| work, waiting | sparks, hologram; hologram | slide_push; pixel_melt |
| joke | smoke_poof, impact | slide_push |
| a new chapter | none | shape_wipe, page_peel, slide_push |
| a step that is explained | none | none |

At most 3 effects in 40 s, those of `memefx` and of the shots counted in, and 3 transitions of at most two kinds. Never together: a transition and any effect; `magnify`, `glow_outline`, `hologram` with each other, with `point`, `ringmark`, `forbid` or `spotlight`, or with anything that moves the picture; `impact` and `lightning`; `zoom_blur` and another whole-picture effect; `lightning` and `alarm`, `flash`, `died` or `spotlight`; `hologram` and `alarm` or `freeze_grey`. `check` gives a WARN for each. It gives a FAIL for a transition without a cut, on a cut with `whip`, `dissolve`, `glitch`, `open`, `zoom`, `flash` or `burst`, beside a shot shorter than half of it, for two transitions on one cut, and for more than three changes of light in a second.

### Game HUD: health, level, timer, combo (`tools/hud.py`)

Own design, no copy of a real game. `at`, `dur`, `until` and `quiet` as everywhere. Every kind also takes `x`, `y` (0 to 1, the middle of the plate or the point meant), `size` (0.5 to 2, [1]) and, where the table says so, `color` (a letter such as `y` or `#rrggbb`, at least 4.5:1 on the dark plate). Without `x` and `y` a plate stands in the upper part, under the chapter pill, clear of the captions and of the right 12 %. Seconds inside a graphic (`done`, `hits`, `values`, `wait`, `take`) count from its start. `from` and `to` may also be written `start` and `end`. Bold = needed, [ ] = what you get without it.

Give them time, the usual 1.2 s is too short for some. Shortest: `hud_quest` 1.5 s, `hud_xp` and `hud_versus` 1.4 s, `hud_health` `hud_toast` `hud_timer` `hud_counter` `hud_selection` 1.2 s, `hud_combo` 1 s, the others 0.6 to 0.9 s.

| Kind | What | Fields and what they are without you |
|---|---|---|
| `hud_health` | Hearts or a bar. The lost part flashes white once, shakes and drops off. Below 30 % the heart beats. With `to` above `from` it heals | **`to`**, `from` [full], `of` [5 hearts, 100 for the bar], `style` `hearts` or `bar` [hearts], `wait` [0.4], `text` (line above), `color` |
| `hud_xp` | The bar fills. If it reaches `of`, LEVEL UP jumps out and the level goes up by one | **`to`**, `from` [0], `of` [100], `level` [none: a star], `text` [LEVEL UP], `take` [up to 1 s], `color` [a] |
| `hud_toast` | An achievement slides in: icon and two lines | **`text`**, `title` [Achievement], `icon` [trophy], `enter` `top` or `left` [top], `color` [y] |
| `hud_quest` | Small list of 1 to 5, items are ticked and struck through | **`items`**, `done` [none]: one second for each item, `null` for one that stays open, `title` [Quest], `color` [y] |
| `hud_timer` | Counts down or up, the last seconds red. From 60 on as 1:30 | `from` [10], `to` [0], `take` [until half a second before the end], `red` [3], `digits` [0], `text`, `color` [w] |
| `hud_versus` | Two names, two bars, live values | **`items`** (two names), **`values`**: `[left, right]` or `[[second, left, right], ...]`, `of` [100, or the largest value], `colors` [`["a", "o"]`], `digits` [0], `take`, `win` [false]: a trophy for the higher one |
| `hud_counter` | Digits roll like a slot machine and stop from left to right | **`to`**, `from` [0], `take` [up to 1.2 s], `digits` [0], `unit`, `icon`, `text` (line above), `color` [y] |
| `hud_combo` | x2, x3, x4: every step hits harder | **`to`**, `from` [2], `every` [0.45, at least 0.34] or `hits`: a second for each step, the first is 0, `text` [COMBO], `color` |
| `hud_alert` | Warning strip with running stripes | `title` [Warning], `text` (line below), `enter` `left` or `top` [left], `color` [y] |
| `hud_selection` | A row of 2 to 7 slots. The light runs to one, it jumps up | **`items`** (icon names, `null` = empty slot), **`now`** (from 1), `from` [1], `text`, `color` [y] |
| `hud_damage` | Numbers fly off a point. The last one hangs until the end | **`x`**, **`y`**, **`hits`**: `[12, 8]` or `[[second, number, true], ...]`, `true` = critical, words up to 8 letters too, `every` [0.4], `color` (normal ones) |
| `hud_target` | Brackets lock onto a point, thin line, label | **`x`**, **`y`**, `text`, `radius` [0.11 of the width], `color` [r] |
| `hud_arrow` | Bouncing arrow at a point | **`x`**, **`y`**, `side` it stands on: `top` `bottom` `left` `right` [top], `text`, `color` [y] |
| `hud_cursor` | A mouse pointer moves to a point and clicks | **`x`**, **`y`**, `from` `[x, y]` [a quarter of the width away], `take` [0.6], `clicks` 0 to 3 [1], `color` of the click [y] |

```json
{"kind": "hud_health", "at": "crashed", "dur": 2, "from": 5, "to": 2, "text": "your focus"}
{"kind": "hud_quest", "at": "first", "dur": 4, "items": ["Fork the work", "Return summary"], "done": [1.2, 3]}
{"kind": "hud_damage", "at": "costs", "dur": 2, "x": 0.5, "y": 0.5, "hits": [12, 8, [0.9, 45, true]]}
```

| Line | Take |
|---|---|
| hook | `hud_alert`, `hud_counter`, `hud_target` |
| question, choice | `hud_selection`, `hud_timer` |
| mistake, loss | `hud_health`, `hud_damage` |
| danger, deadline | `hud_alert`, `hud_timer`, `hud_health` |
| twist | `hud_target`, `hud_counter` |
| again, streak | `hud_combo`, `hud_damage` |
| proof, number, money | `hud_counter`, `hud_versus`, `hud_target`, `hud_damage` |
| compare | `hud_versus` |
| result | `hud_xp`, `hud_toast`, `hud_counter` |
| work, step, list | `hud_quest`, `hud_xp`, `hud_cursor`, `hud_selection` |
| wait | `hud_timer` |
| joke | `hud_toast`, `hud_combo` |
| point, click | `hud_arrow`, `hud_target`, `hud_cursor` |

At most one for each 8 seconds of film (5 in 40 s), `hud_alert` once, never `hud_target` and `hud_arrow` together. `check` stops more than three hits in a second and warns when a graphic is too short to read, lies in the caption band (y .62 to .84) or in the right 12 %, or when a text has to be cut off to keep 34 px letters.

### Comments, crafting, tiers, a gauge for the film, places, abilities (`tools/hud2.py`)

Same rules as the game HUD above: `at`, `dur`, `until`, `quiet`, `x`, `y`, `color`, and `size` from 0.6 to 1.4 [1]. Every second inside these graphics may also be words that are said (`"two hearts"`). Seconds count from the start of the graphic, in `hud_gauge` from the start of the film. Text is never cut off: it wraps, gets smaller down to 34 px, and what does not fit then is a FAIL. The usual 1.2 s is too short: without `dur` and `until` they stand 3 s.

| Kind | What | Fields and what they are without you |
|---|---|---|
| `comment_card` | A viewer's comment drops in: drawn round picture, a soft bar where the name would be, text, reply line, heart | **`text`** (up to 120 letters, 5 lines), `look` `paper` or `dark` [paper], `reply` [My answer], `likes` [none], `seed` [0]: another picture and bar, `words`: a second for every word, or `spoken` `true`: every word comes when it is said, `color` [a]. A `name` is never drawn |
| `comment_wall` | The first card, then 6 to 20 more until they cover the person, blown away by one hit | **`text`** (first card), **`items`**: 6 to 20 texts of up to 60 letters, `hit` [the blow ends with the graphic]: second or words, `wait` [up to 1.2 s] before the first one falls, `every` [up to 0.3 s], `look` `reply` `likes` `seed` as above |
| `hud_craft` | 3 x 3 slots fill one by one, the arrow runs, the result flashes | **`items`**: up to 9 slots row by row, an icon name, a `.png` beside the cut file, or `null`, **`result`**, `text` (its name), `count` [1], `title` [Recipe], `hits`: a second for each filled slot and one for the result, `color` [y] |
| `hud_tier` | Badge, name, a value that counts up, the sum behind it. A new tier comes with a punch | **`name`** and **`to`**, `from` [0], `sum` (`"8 x 512"`), or **`steps`**: `[[second, name, value, sum], ...]`, up to 7, the first at 0, `number` of the first [1], `take` [0.7], `digits` [0], `color` [one for each tier] |
| `hud_gauge` | One gauge for the whole film: hearts, percent of a world, or 7 of 10. It flashes when the value changes and does not care about cuts | **`values`**: `[[second of the film, value], ...]`, `style` `hearts` `percent` `ticks` [hearts], `of` [5, 100, 10], `way` `up` (left edge) or `across` [up], `text` (up: about 5 letters), `color`. No `at` and `dur`: from 0 to the end |
| `hud_place` | 3rd, 2nd and 1st place rise, their values count up, a crown for the winner | **`items`**: 2 or 3 `[name, value]`, the winner first, `hits`: a second for each, the last place first, `unit` (up to 3 letters), `digits` [0], `icon` [crown], `color` of the winner [gold] |
| `ability_title` | SKILL 1 and its name at the top, a bar shows how long it still stands. The old name leaves before the new one comes | **`items`**: `[[second, name], ...]`, up to 9, the first at 0, `title` [Skill], `number` of the first [1], `count` [true], `icons` (`null` = none), `color` [one for each] |
| `hud_ask` | One row of buttons for the moment the voice asks: the thumb or heart fills with a few sparks, Subscribe turns into Subscribed with a tick, comment, share and save light up | **`do`**: 1 to 3 of `like` `subscribe` `follow` `comment` `share` `save`, in the order shown, `press`: a second or a said word for each button, in any order [evenly spread], `style` `game` (blocky, thumb) or `clean` (round, heart) [`game` in a Minecraft film, else `clean`], `y` [.53, above the captions], `color` [y] |

```json
{"kind": "comment_card", "at": "somebody asked", "dur": 3.5, "text": "Can you build a city in one day?", "words": [0.4, 0.6, 0.8, 1, 1.1, 1.4, 1.6, 1.8], "likes": 1204}
{"kind": "hud_gauge", "values": [[0, 5], ["lost a heart", 4], [21.5, 2.5]]}
{"kind": "hud_tier", "at": "first", "dur": 6, "steps": [[0, "Wood", 512, "8 x 64"], ["then stone", "Stone", 4096, "8 x 512"]]}
{"kind": "hud_place", "at": "third place", "dur": 5, "items": [["Ocean base", 98], ["Sky tower", 91], ["Mud hut", 47]], "unit": "%"}
```

| Line | Take |
|---|---|
| hook | `comment_card`, `comment_wall`, `ability_title` |
| question | `comment_card` |
| again, joke | `comment_wall` |
| work, step | `hud_craft` |
| list | `ability_title`, `hud_craft` |
| number, proof | `hud_tier` |
| result, compare, ending | `hud_place` |
| loss, streak | `hud_gauge` |

Shortest: `comment_wall` 2.6 s, `hud_place` 2.2 s, `hud_craft` 1.8 s, `hud_gauge` 1.5 s, `comment_card` and `hud_tier` 1.4 s, `ability_title` 1.2 s. A name in `ability_title` stands at least 0.9 s, a tier 0.7 s. **A comment card shows a comment that somebody really wrote, `likes` is its real number or left out. Never make up a viewer. Numbers in `hud_place`, `hud_tier` and `hud_gauge` are measured or worked out.** `comment_wall`, `hud_gauge` and `hud_place` once in a film, one plate at a time, only the gauge stands beside others. `comment_wall` covers y .11 to .61: captions at .625 lie under it, give the shot a `caption_y` of .7 or more.

`hud_ask` for the line that asks (role `ask`): once in a film, 1.4 to 5 s, on the word itself (`{"kind": "hud_ask", "at": "leave a like", "dur": 2.6, "do": ["like", "subscribe"], "press": ["like", "subscribe"]}`, a word said before in the film is `"like#2"`), only the buttons the app really has, never a number of likes or followers. It never reaches into the right 150 px or the lowest 420 px.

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
