# Filming in real Roblox Studio

`tools/rblx_scene.py` opens Studio with the stud world, puts people, props and cameras on it and films frame by frame. Nothing stutters, because Studio draws one frame, saves it, then the next one.

## What has to be there

| Part | For | How |
|---|---|---|
| Roblox Studio | films | create.roblox.com. **The owner signs in**, never you |
| Studio's own MCP server | the wire to Studio | Studio: Assistant, Manage MCP Servers, "Enable Studio as MCP server" |
| ffmpeg, Python with numpy, Pillow | clips | the computer |
| Blender (optional) | `sketch`: a picture sheet without Studio | |
| whisper.cpp, a voice | as for Minecraft | |

`rblx_scene.py doctor` says what is missing. `rblx_scene.py open` starts Studio with the world. Work only in this place file. Never film in, save or publish the owner's own games unless they name one.

## The world

`stud_maps.py list` shows the maps and the marks to film at. All are our own layouts of kinds of maps every player knows. None copies a map of somebody else.

| Map | For |
|---|---|
| `baseplate` | measures, races, anything clean |
| `arena` | brick battle, four towers |
| `obby` | jumps, lava, checkpoints |
| `tycoon` | droppers, belt, buttons, money |
| `hub` | egg stands, gates, leaderboard |
| `town` | houses, shop, role play |
| `defence` | path and tower pads |
| `disaster` | a house to break |
| `swords` | fights over nothing |
| `prison` | cells, yard, gate |

The back end (`backend.luau`) makes it a game when you press play: lava kills, checkpoints save, coins and pads pay, droppers drop, buttons buy, gates open. Eggs hatch a pet for their price, the sell pad pays for pets, tower pads build a tower that shoots, the win pad pays a prize. Two switches for a test: `workspace:SetAttribute("Wave", 8)` sends eight enemies along the path, `workspace:SetAttribute("Disaster", true)` makes the disaster map fall apart. Every player starts with 500 cash. `rblx_scene.py prove TEST.luau OUT.json` starts the game, runs a test on the server and keeps the numbers: the proof for `facts`.

## A plan

```json
{"name": "speed", "map": "town", "at": "street", "length": 5, "time": "14:00",
 "people": [{"id": "me", "at": [0, 0, 0], "yaw": -90, "look": {"skin": "yellow", "shirt": "blue", "pants": "lime"}}],
 "actions": [{"who": "me", "t": 0.2, "do": "walk", "to": [32, 0, 0], "id": "go"}, {"who": "me", "after": "go.arrive", "do": "wave"}],
 "visuals": [{"type": "measure", "id": "tape", "at": [0, 0, -7], "to": [32, 0, -7], "t": 0.6, "text": "32 STUDS"}],
 "cameras": [{"name": "side", "from": 0, "to": 2.4, "frame": {"who": "me", "size": "full", "angle": -60, "height": 10}}]}
```

Seconds and studs. `at` names a mark: all numbers count from there. y = 0 is the ground. yaw 0 looks to -z, 90 to -x, 180 to +z, -90 to +x.

**When:** `t`, or `after` an event with `delay`. Events: an action's `id` (or `me.walk`), `go.arrive`, `me.land`, `tape.in`.

| people | |
|---|---|
| `look` | `skin`, `shirt`, `pants` colours, or `"user"`: a Roblox name or id for the real avatar. Ask whose it is |
| `yaw`, `scale`, `pose` | start |

| `do` | Also |
|---|---|
| `walk` | `to`, `speed` (16 is the game's own), `id` |
| `jump` | `power`, `up` (lands that much higher). 7.2 studs, as in the game |
| `point`, `punch`, `turn`, `look` | `to`: a place or a person |
| `wave`, `cheer`, `dance`, `sit`, `sleep`, `hold`, `think`, `type`, `idle` | |
| `oof` | falls apart |

| props | |
|---|---|
| `shape` | Block, Ball, Cylinder, Wedge, Coin, Text, Bar |
| `at`, `size`, `turn`, `color`, `material`, `alpha` | |
| `in`, `out` | `{"t": 1, "anim": "pop"}`: pop, drop, rise, grow, none; out also fade |
| `keys` | `[{"t": 0.5, "move": [0, 4, 0], "turn": [90, 0, 0], "scale": 2}]`, counted from `in` |
| `idle`, `follow`, `face` | bob, spin; a person's id; `camera` |

| visuals | |
|---|---|
| `label`, `arrow`, `verdict` | text; pointer; tick or cross (`ok`) |
| `counter`, `countdown` | `steps` `[[second, text, colour]]`; `n`, `last` |
| `measure`, `area`, `path` | `to`, `text`; `size`; `points` |
| `bars`, `tower`, `rain`, `burst` | `bars` `[[name, value, colour]]`; `n`; `n`, `radius`; `n`, `reach` |
| `health`, `versus` | `from`, `to`, `follow`; `names`, `colors` |

| cameras | |
|---|---|
| `from`, `to`, `fov` (20 to 100), `take`, `wait` | the move takes 0.45 s, then it holds |
| `frame` | `who` (one, several, or a place), `size` close, medium, full, wide, huge, or two of them; `angle` 0 = face, 90 = one side; `height` degrees |
| `pos` and `look` | fixed. `look` can be a person |
| `keys` | `[{"t", "pos", "look", "fov"}]` |
| `shake`, `roll` | |

A framed camera turns by itself when a wall is in the way, and says so.

## One scene, start to end

1. `rblx_scene.py check PLAN`: walls, blocked views, cut off words, waits that never end. Studio may be closed.
2. `rblx_scene.py sketch PLAN OUT`: a sheet drawn by Blender, to judge the pictures early. With `--film` it writes whole clips and the log, about 0.3 s a picture: a stand-in while Studio is not signed in. Never call it Roblox footage.
3. `rblx_scene.py run PLAN SCENES/<name> --preview`: every third frame, small, in Studio. Open each sheet.
4. `rblx_scene.py run PLAN SCENES/<name>`: 1080x1920, one clip per camera, `log.json` with the events.
5. The cut file finds the events: `"from": "go.arrive-0.2"`.

## Good to know

- Studio's view is wide and low and a Short is tall. One picture is taken as four strips, the camera only tipping up and down, and put together (`tools/tiles.py`). About 3.6 s a picture: a 16 s film with 8 cameras took one hour.
- `run --still` keeps every picture as a file, `prove --side Client` runs a test on the player's side.
- Leave Studio's window alone while it films, and in front.
- The stud look comes from one tile picture: a public Roblox asset (id 73956219029721), not part of this pack, keep to the terms of its uploader (`--stud ID` for another).
- A noob in yellow, blue and lime reads as Roblox at once. A real avatar needs its owner's yes.
- Numbers people argue about: walk speed 16 studs a second, jump 7.2 studs, gravity 196.2. Test in play mode and write down the settings: every game changes them.
- No name, logo or map of a known game in title or picture as if the film came from them.
