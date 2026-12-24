# Plan file

One JSON file is one picture. Start from `mc_thumb.py new TYPE plan.json` or from `examples/`.
Units are blocks. x is right, y is away from the camera, z is up. A player is about 2 tall.

| Field | Meaning |
|---|---|
| `camera` | `at`, `look`, `fov` (horizontal degrees), `roll` |
| `sky` | `colours` (horizon, middle, top), `clouds`, `cloud`, `swirl`, `stars`, `sun` |
| `back` | what is behind: `floor`, `land`, `blocks`, `crowds`, `figures`, `backdrops`, `lights`, `fog`, or `picture` |
| `front` | the heroes: `figures`, `blocks` |
| `words` | `text` (up to 4 words, `\|` new line, `*word*` second colour), `at`, `height`, `shadow`, `stroke` |
| `split` | two panels: `at`, `lean`, `line`. The second panel is `right` |
| `rim` | edge light drawn on the figure: `colour`, `width`, `power`, `side` (left, right, top, both) |
| `backlight` | real lamps behind each front figure: `colour`, `second`, `power` |
| `wrap` | how much background light spills over the figure edge (0 to 1) |
| `flare` | soft lights behind the figure: `at` (0 to 1), `size`, `colour`, `power`, `stretch` |
| `mist` | haze bands: `y` (0 top, 1 bottom), `h`, `colour`, `power`, `front` |
| `dust` | `count`, `colour`, `size`, `kind` (`bubble`), `power` |
| `grade` | `saturation`, `contrast`, `vignette`, `bloom`, `sharpen`, `shadows`, `lights`, `tint` (how strongly those two colour the picture), `grain`, `split_colour` |
| `beam` | torch cone in dusty air: `from`, `to` (0 to 1), `spread`, `colour`, `power`, `dust` |
| `mode` | `horror` allows a darker picture without figure warnings |

## Figures

`skin` (`@me`, `@stalker`, `@steve`, `@alex`, or a file), `at`, `turn` (0 faces the camera), `scale`, `pose` (stand, hero, hold, raise_, walk, run, scared, look_up, sit, point, army, swim, reach, row), `joints` to bend single parts, `armour` (head, chest, legs, feet), `armour_dye` (colour), `glint`, `hold` and `left` (`item`, `tilt`, `scale`, `glow`, `dye`).

## Real blocks, items, mobs and small builds

`"models": [...]` inside `back` or `front`. Shapes and textures are read from the game file at run time.

| Entry | Fields |
|---|---|
| `{"block": "lantern", "at": [x, y, z]}` | `state` (such as `{"facing": "west"}`), `turn`, `scale`, `bevel` (near blocks only, about 0.03), `glow_kinds` |
| `{"item": "diamond_sword", "at": [...]}` | `size`, `turn`, `glow`, `glint`, `dye`, `thick` |
| `{"mob": "zombie", "at": [...]}` | zombie, skeleton, creeper, enderman; `turn`, `scale`, `joints` |
| `{"structure": {"parts": [...]}, "at": [...]}` | each part: `block`, `at`, `size`, `hollow`, `state`; `air` cuts a hole |

`python tools/mc_assets.py list block lantern` finds names, `block NAME` shows what a model is made of, `preview plan.json NAME NAME` writes a picture plan that shows them.

## Own creature and horror rooms (no game textures)

`"creatures": [{"style": "smooth" or "blocks", "pose": "stand", "reach" or "loom", "at", "turn", "lean", "scale", "colour", "deep", "eyes", "eye_power"}]`.
`"room": {"kind": "corridor", "forest" or "door", "seed", "wet" (0 to 1)}` builds the set. Lights may be `"kind": "SPOT"`, with `size` as the cone angle.

## Words

- `mc_thumb.py check` FAILS when the box of the letters covers more than 3 % of a head (front figures and own creatures). `variants` tries the other word places, then two lines, then smaller letters, then no words. It also warns when letters reach the lower right corner.
- `python tools/mc_thumb.py reword plan.json OUT` puts new words on a finished `--go` picture without a new render: the layers come back out of `thumbnail.psd`. Run `finish_app.py` again after it. Not for words behind the figure.
- No claim that the video does not prove. "BUILT BY HAND" over a world made by commands or code is false; say "MY CITY" or nothing.

## Variants

`python tools/mc_thumb.py variants plan.json OUT --n 6` writes `OUT/v1..v6/plan.json`, renders a draft of each, one after the other (`--wrap "COMMAND"` puts a command of your own before every render) and writes `OUT/sheet.jpg`. Each variant has another camera (low, over the shoulder, top, face, dutch, wide; the camera turns back to the hero if the head would leave the picture, but a limb or item can still be cut, so look at the sheet), and by turns the lights flipped, another colour set and another word place. `--plans-only` and `--sheet-only` do one half. A plan with a finished back picture cannot turn that picture: only the framing and the figure change.

## Backdrops

| `kind` | What | Main fields |
|---|---|---|
| `eye3d` | a giant eye built from small blocks | `at`, `radius`, `tilt`, `grain`, `inner`, `outer`, `hide`, `deep` |
| `hole` | black hole with a bent disc | `at`, `radius`, `tilt`, `flat`, `light` |
| `web` | dark threads with glowing edges and holes | `colour`, `light`, `edge`, `scale`, `thick`, `near`, `far`, `windows` (x, y, z, half width, half height, colour), `window_power`, `soft` |
| `eye`, `eclipse` | flat discs | `at`, `radius`, `colour`, `light` |

## Real game behind

`"back": {"picture": "vista.png", "zoom": 1.1, "shift": [0.5, 0.5]}`. The picture comes from the game:

1. `python tools/game_world.py plan vista.json`
2. `python <speefe-mc>/tools/mc_scene.py run vista.json scenes --export`
3. `python tools/game_world.py still scenes/thumb_vista .`

Match the camera of the plan to the game picture: similar horizon height, and a figure that stands on its own block so no ground has to line up.

## Example pictures

`examples/plan.TYPE.json` is the plan of each type. `plan.overlook-game.json` puts a picture from the real game behind the figure (own world, not included).
