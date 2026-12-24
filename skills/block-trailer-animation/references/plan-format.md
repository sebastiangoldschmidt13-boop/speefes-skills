# Plan format

One JSON file. Lengths are blocks: x right, y away from the viewer, z up. A figure at yaw 0 faces the viewer; plus turns it to the right. Times inside a shot count from the start of that shot; only `start` and `end` are film time.

| Top level | Meaning |
|---|---|
| `title`, `fps` (30), `size` ([1080, 1920]), `seed` | `seed` changes the ground |
| `sound` | `voice` and `bpm` for the music of video-style-studio, `end_hit` in film time |
| `bloom` (.32), `bloom_from` (.9), `shutter` (.45), `film_look` | finish |
| `shots` | list, no gaps |

| Shot | Meaning |
|---|---|
| `start`, `end`, `place`, `time` | `hollow` cave, `glade` valley, `ridge` peak; `day`, `dawn`, `dusk`, `night` |
| `characters` | see below |
| `creatures` | `glim` (small floating light) or `mossback` (a hill that is an animal) |
| `camera` | `preset` or `move`, and `look` |
| `light` | `beam`, `key`, `rim`, `fill`, `sky`, `sun`, `sun_at`, `haze`, `exposure`, `key_color`, `rim_color`, `key_side`, `lamps` |
| `crystals`, `crystal_light`, `wake` | extra crystals [x, y], their light, and who wakes them: `{"by": "glim", "reach": 4.5}` |
| `props` | boxes and crystals: `at`, `size`, `color`, `kind` |
| `particles` | `motes`, `petals`, `trail` (`on`), `burst` (`t`, `at` or `on`) with `count`, `color`, `size`, `glow` |
| `words` | block letters: `text` (a bar breaks the line), `at`, `size`, `t`, `color`, `edge` |
| `sounds` | `t`, `sound`, `gain`: boom, chime, swell, riser, pop, dig, step, key, needle and more from reel_sound.py |

| Character | Meaning |
|---|---|
| `name`, `look_as`, `colors` | `nori`, `bram`, `suki` or own colours: coat, lining, skin, hair, boots, trim, eye |
| `skin` | your own 64 by 64 skin file: its main colours dress the figure, the pixel drawing is not wrapped on |
| `at`, `yaw` or `path` | path keys: `t`, `at`, `yaw`, `ease`, `hop` |
| `beats` | `t`, `act`, `mood`, `look` (a name or a point), `tilt`, `squash`, `snap` |
| `hold`, `flame` | `lantern`, and its power over time |

Creature beats: `light`, `eyes` (0 shut, 1 open), `rise` (0 lies, 1 stands), `neck` [nod, turn], `fade`.

Camera moves: `push` and `crane` go `from` to `to`, `look` to `look_to`; `orbit` has `angle`, `radius`, `height`; `track` stays at `from` steps from the subject; `whip` turns fast in the part `whip` of the shot; `keys` is free. Also `lens`, `fstop`, `offset`, `focus` (a name, or a list with `t` and `on`), `hits` ([time, strength] shakes), `roll`.
