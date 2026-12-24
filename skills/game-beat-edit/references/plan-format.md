# Plan format

One JSON file. Paths are relative to the plan. Time is counted in eighth notes: 8 are one bar.

## Top level

| Field | Meaning |
|---|---|
| `song` | the file `song_map.py map` wrote |
| `song_name` | "Artist - Title (version)", goes on screen at the end and into the description |
| `track` | an own track from `own_track.py`. It lies in the film from the first picture, and the end credit says `Music: title` in place of `Song: song_name`. The title is in the `.json` beside the wav |
| `size`, `fps` | `[1080, 1920]` and `60` if left out |
| `clips` | short name: file |
| `credits` | for every clip `author`, `licence`, `link`. Without author and licence the check fails |
| `notes` | lines that must stand in the description, for example the Minecraft notice |
| `shots` | in order, no gaps |
| `fx` | extra sounds, see below |
| `auto_fx` | `false` turns off the made air, clicks, riser and deep hits |
| `tilt` | the picture tips in space on each kick. 1 if left out, 0 turns it off |
| `blocks` | names of Minecraft blocks for the 3D scenes, read from the owner's installed game. For other games leave it `[]` and give the scene `stones` |
| `fx_level` | effects under the song, 0.55 if left out |

## A shot

| Field | Meaning |
|---|---|
| `len` | whole eighths. All shots together: (bars before + bars after) x 8 |
| `clip` | a name from `clips`, or `black`. Leave it out for a 3D `scene` |
| `title` | block words in 3D over the clip, see below |
| `scene` | a 3D scene instead of a clip, see below |
| `from`, `to` | seconds in the clip. The tool fills the shot exactly with this piece: faster after each kick, slow until the next |
| `x` | where the camera looks at the start and the end, 0 left to 1 right |
| `y` | height the camera looks at, 0.5 if left out. With `zoom` 1.15 a `y` of 0.45 hides small print at the bottom edge |
| `zoom` | at the start and the end, at least 1 |
| `in` | `cut` `fade` `flash` `zoom` `whipL` `whipR` `spin` `glitch` `blocks`. The move lands on the hit |
| `gamma` | under 1 lifts a dark clip (0.6 to 0.8), 1 leaves it |

Good speed: 0.5 to 2.5 times. Slower than 0.2 smears with 30 fps clips.

## 3D: words and camera moves

Blender renders them in the background, matched to the kicks of the shot.

`"title": {"text": "SEVEN|COPPER|MOONS", "y": 0.46, "colors": ["#35e0ff", "#b98cff", "#ff4fd8"]}`

- One word slams in per kick, up to three words of nine letters. The camera travels round them. `text_color` gives all words one colour, `y` is the height in the picture (keep 0.3 to 0.6), `side_from: -1` starts from the other side.
- Letters: A to Z, digits and `! ? . - + ' : & / #`. No umlauts: write AE, OE, UE.

`"scene": {"type": "box", "clips": [{"clip": "wild", "from": 12.4, "x": [0.5, 0.5], "gamma": 0.8}]}`

| Type | What happens | Needs |
|---|---|---|
| `box` | the running picture pulls back and is the side of a block; a quarter turn on every kick; dive into the next picture | 1 bar, 2 clips or more, best with 3 to 5 kicks |
| `twist` | the picture is the front of a tower cut into slabs (`slabs`, 8 if left out). On each kick the slabs whip round one after the other, every second one the other way, and the next picture falls into place. Bars of light rush past | 1 bar, 2 clips, 2 or 3 kicks after the first; the clips need one clear subject |
| `tunnel` | the picture breaks into blocks; flight past playing clips and words (`text`); landing in the next picture | 1 to 2 bars, 2 or 3 clips |

Every scene takes `colors` (light), `dark` (background) and `stones` (dark parts), as `#rrggbb`.

All three fit the picture before and after to the pixel, so they and the next shot use `"in": "cut"`. Never two scenes in a row, and at most one every four bars: 3D is the accent, the game is the film.

## A sound

`{"at": "d+8", "sound": "mc:entity.creeper.primed", "gain": 0.8, "len": 1.2, "pan": -0.3, "take": 0}`

- `at`: eighths from the first picture, or `d+8` and `d-6`, counted from the drop.
- `sound`: `mc:NAME` from the owner's installed Minecraft (`edit_sound.py list creeper`), or a made one (`edit_sound.py made`).
- `pan` -1 left to 1 right. `take` chooses one of several recordings.

## A map without a song

For a film with an own track the map is written by hand: `bpm`, `eighth` (30 / bpm), `build` and `bars` (bars before and after the drop), `drop` and `seconds`, `hits` as `[eighth from the first picture, strength]`, and `bass`, one number for each bar from 0 to 1.

- 1.0 is the heavy kick on the one, 0.7 to 0.8 the others, 0.3 a hat (no cut needed), 0.16 a tick before the drop. No hit in the last two eighths before the drop.
- Two bars with `bass` under 0.6 and one or two kicks are the break. `own_track.py` hears it there too.
- 150 BPM is kind to 60 pictures a second: an eighth is exactly 12 pictures.

## Size and names

`beat_edit.py make plan.json OUT --size 4k` draws 2160x3840 without a change in the plan. `--name owntrack` writes `final_owntrack.mp4`, `picture_owntrack.mp4` and so on, so two versions stand side by side and shots that look the same are made once.

- Words, 3D and credits are drawn at 4K. A clip of 2160 lines gets about 1.8 times enlarged by the upright cut, one of 1080 lines about 3.6 times (Lanczos, light sharpening). The tool prints the clip heights: do not call the result native 4K.
- Take the largest file the archive has. Try the cut at 1080 first, 4K only for the last round.

## Building the plan

1. The drop gets the one picture with the most light and force. Everything before it is calm and tells who is in danger.
2. Two eighths of black before the drop, with one small sound. The hit feels twice as large.
3. Where the map shows `X`, cut or let the picture jump. Where it shows `-`, let it move.
4. A roll (many `X` in one bar) gets pictures of one eighth each. A bar with one `X` gets one long picture.
5. Every picture must be readable in a third of a second: one subject, in the middle, with a light change to its neighbours.
6. Last eighth: the first picture again. The film loops.
