# Plan format for block_film.py

All positions are Minecraft coordinates: x east, y up, z toward the viewer. Times are seconds. Files are looked up beside the plan.

## Film

| Field | Meaning | Default |
|---|---|---|
| `seconds`, `fps` | length and frame rate | needed, 30 |
| `samples`, `motion_blur`, `shutter`, `raytracing` | render quality | 32, true, .5, true |
| `sun` | [turn, height] of the sun in degrees | [46, 32] |
| `exposure`, `view` | Blender colour settings | 0, Standard |
| `fog` | [start, end, strength] | [80, 330, .8] |
| `clouds` | `centres`, `sea_y`, `low`, `high`, `near` | see the example |
| `loop`, `loop_note` | the last frame leads into the first | true |
| `packs` | resource packs (folders or zips) that replace game textures | [] |
| `jar` | game file to read models and textures from | newest one found |

## sets: the places

`name`, `at` [x, y, z], `scale`, `yaw`, `spin`, `show` [from, to], `seed`, and one source:

- `world`: `{"path": "World name or folder", "box": [x0, y0, z0, x1, y1, z1], "island": true, "round": true, "depth": 8, "drop": ["water"]}`. At most 400,000 blocks (house). `island` cuts a floating island out of the ground.
- `schem`: a `.schem`, `.litematic` or `.nbt` file.
- `blocks`: steps in order: `["fill", x0,y0,z0, x1,y1,z1, state]`, `walls`, `clear`, `["set", x,y,z, state]`, `["island", x,y,z, rx, rz, depth]`, `["scatter", x0,z0, x1,z1, y, chance, [states]]`, `["tree", x,y,z, "cherry"]`. A list of states picks one at random.

`swap` recolours a place block by block: `{"start": 7.1, "end": 8.7, "from": "right", "map": {"spruce_planks": "pink_concrete", "spruce_stairs": "cherry_stairs"}}`. Only blocks of the same shape can swap (planks to wool, stairs to stairs). `grow` builds a place up over time in the same way, with `start`, `end` and `from`. `lamps`, `lamp_power`, `lamp_gap`, `lamp_glow` place light at glowing blocks. `lamp_shadows` (6) limits how many lamps throw a shadow: more made the picture flicker in our test.

## players

`name`, `skin` (64 by 64 PNG), `slim`, `scale`, `item`, `on` (name of a set), `show`, and `keys`: `{"t", "at", "yaw", "pose"}`.
Poses: idle walk run wave cheer sit fly hold reach mine sleep look_up carry.

## words

`text` (plain letters, up to 14), `start`, `end`, `at`, `yaw`, `size`, `color`, `edge`, `style` ("script" for a handwritten word), `bob`, `fly_by` (true when it may leave the picture). The check projects each word through the camera and says where it leaves the safe picture.

## sprites

`texture` (`item/diamond`, `gui/sprites/hud/heart/full`), `at`, `size`, `spin`, `float`, `start`, `end`.

## camera and sky

`camera`: `{"t", "pos", "look", "lens", "move", "stop"}`. `move` says how the camera arrives: flow, orbit, whip, push, still.
`sky`: `{"t", "look"}` with pink, day, sunset or night. It blends between keys.

## Life

These come by themselves: moving textures (water, lava, portal, fire, sea lantern), leaves and plants in the wind, falling petals under cherry trees, portal dust, sparks at torches, letters at enchanting tables, dust under running feet.

- `wind` (film): 1 is normal, 0 off. `life` (set): `false`, or counts such as `{"petals": 60, "portal": 0}` with petals, portal, flames, letters, sparks.
- `mining`: `{"set": "cube", "block": [2, 3, 6], "by": "miner", "start": 0, "end": 1.2, "drop": "item/diamond", "take": 1.8, "back": 9.2}`. The block gets ten crack stages, breaks into bits, and the drop flies to the player. The strokes follow the pose `mine`. `back` puts the block back, for a loop.
- `animals`: `{"kind": "sheep", "variant": "pink", "scale": 1.7, "on": "cube", "show": [0, 12], "keys": [{"t": 0, "at": [x, y, z], "yaw": 90, "pose": "walk"}]}`. Kinds: pig, cow, sheep, chicken, creeper. Poses: idle, walk, eat, look, fuse (creeper). Two keys less than 0.05 s apart are a jump between shots.
- `decals`: `{"texture": "painting/sunset", "on": "cube", "at": [6.02, 6.6, -2.6], "yaw": 90}`, or `"file"` for an own PNG. Also `side` (up, down), `size` [w, h], `thick`, `tint`, `glow`, `start`, `end`. Place it 0.02 in front of the wall.

## Sound

`quiet: true` leaves out steps, strokes and animals. `game_sounds: false` uses only made sounds.
