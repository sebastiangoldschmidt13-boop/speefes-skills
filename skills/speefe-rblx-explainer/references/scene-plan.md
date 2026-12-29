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
| `user` | a Roblox name or its number: the **real avatar** with everything it wears, moved by Roblox's own animations. Ask whose it is. The number is safer than the name |
| `look` | without `user`: a classic noob, `skin`, `shirt`, `pants` colours |
| `rig` | `"R6"`: the avatar as the old stiff figure, all parts posed by hand. Leave it out |
| `yaw`, `scale`, `pose` | start |

| `do` | Also |
|---|---|
| `walk` | `to`, `speed` (16 is the game's own), `id` |
| `jump` | `power`, `up` (lands that much higher). 7.2 studs, as in the game |
| `point`, `punch`, `turn`, `look` | `to`: a place or a person |
| `wave`, `present`, `cheer`, `dance`, `sit`, `sleep`, `hold`, `think`, `type`, `idle` | |
| `oof` | falls apart |
| `shrug`, `cross`, `facepalm`, `laugh`, `clap` | arms crossed is `cross`. They settle in with a small overshoot |
| `shock` | jumps back, arms up |
| `explain` | open hand beats, one arm then the other; livelier than `talk` |
| `lookup` | head and one arm up towards something above |
| `sway`, `float`, `spin` | weight shifts from foot to foot; hovers; turns round and round |
| `run` | with `to`: a faster walk (speed 28), leaning, then back to idle. Events `me.run`, `me.run.arrive`. Without `to`: on the spot. Also as a walk's `pose` |

## The real avatar

A person with `user` is a real R15 character. Walking, running, jumping, falling and standing come from the avatar's own animation pack. The poses above are played as Roblox emotes or as our own gestures over the standing body, and everything blends in 0.1 to 0.2 s. More words for `do`, only for a real avatar:

`salute`, `tilt`, `hello`, `highwave`, `point2`, `reveal`, `celebrate`, `happy`, `hero`, `power`, `godlike`, `stadium`, `applaud`, `agree`, `disagree`, `nope`, `confused`, `bored`, `sad`, `haha`, `cower`, `slash`, `lunge`, `dance2`, `dance3`

- They are Roblox's own free emotes, loaded by number. Nothing is uploaded and nothing is bought. The first load takes a few seconds.
- Own gestures are lists of angles in `tools/anims.py` (`GESTURES`). They live only while Studio is open.
- Sparks and smoke of the avatar run one film frame at a time, so they never flicker.
- A black avatar needs a bright wall behind it and `"sun": "front"`. Look for the side on which hair, horns or things on the shoulder hide the face, and film from the other one.
- `oof` makes it cower: a real avatar does not fall apart.

Every `do` but `walk`, `jump`, `turn`, `look`, `oof` takes `take`: seconds it lasts, then back to `idle` (or to `sway` or `idle` if that was the person's starting `pose`).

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

| scenery | Front faces -z at `turn` 0. All take `at`, `turn` (yaw), `t` (appears), `until` |
|---|---|
| `ladder` | `{"type":"ladder","id":"up","at":[3,0,0],"size":[2,2],"axis":"y","unit":1,"steps":[[0.3,1],[1.1,5]],"text":"stud"}` black and white stripes, one per unit, only growing, 60 at most. `size` is the cross section, `axis` x, y or z (grows towards + from `at`). Over it "1 stud", "5 studs", green to red; `letters` sets its size. `turn` turns it |
| `bubble` | `{"type":"bubble","id":"say","follow":"me","text":"TEN?!","size":1.2,"color":"black"}` white speech bubble over a person. One line, keep it short |
| `door` | `{"size":[5,8],"text":"VIP","color":"black","frame":"brown","state":[[2,"red"],[4,"lime"]]}` `color` is the opening, `state` changes it (a colour other than black glows) |
| `desk` | `{"color":"wood"}` table with an open laptop. The person sits (`pose` sit) or stands at +2.3 in z, `yaw` 0 |
| `chest` | `{"open":2.5,"color":"brown"}` lid swings up at second `open`, gold inside. Event `id.open` |
| `podium` | steps 1 (3 studs high, middle), 2 (2 high, at +4 in x), 3 (1.4 high, at -4). Stand a person on one with `at` y; `check` then warns of no ground, which is expected |
| `screen` | `{"size":[9,6],"color":"sky","rows":[[0.5,"WALK: 16"],[1.2,"JUMP: 7.2","yellow"]]}` big screen on legs. `log.json` gets `screens.<id>.<camera>`: per frame of that camera the face's corners top left, top right, bottom right, bottom left as shares of the picture (0 to 1, from the top left), `null` when it is behind the camera or not there. Parts in front of it are not noticed |
| `crowd` | `{"type":"crowd","id":"fans","at":[0,0,9],"n":12,"cols":4,"gap":5,"yaw":0,"do":"cheer","to":[0,0,0],"t":0.2,"every":0.12,"leave":4,"lose":5,"seed":6}` `n` noobs (40 at most) with mixed shirts come up out of the ground one after another; `at` is the middle of the front row, more rows behind. `to`: they walk there (`"do":"run"` runs). At `leave`, `lose` of them (half if not given) walk out to the sides. They are people `fans.0`, `fans.1`, ...; a camera's `who` can be `fans`. Event `fans.in` |

| effects | Neon parts, fade by see-through, 60 parts at most. `at`, `t`, `color`, `seed` |
|---|---|
| `boom` | `{"size":1}` white core, orange shell, dark smoke, shards; 0.7 s; its colours are fixed |
| `ring` | `{"size":10}` flat shock ring growing to that radius; 0.6 s |
| `sparks` | `{"n":20,"reach":4}` 0.55 s. `follow` puts `at` on a person |
| `aura` | `{"follow":"me","n":4,"radius":2.6,"period":0.9,"height":5.5,"until":5}` rings rising around a person, `n` 5 at most |
| `trail` | `{"follow":"me","n":4,"gap":0.07,"until":5}` ghosts of the body behind a moving person, `gap` seconds apart, `n` 10 at most |
| `beam` | `{"size":[4,40],"until":5}` column of light, width and height. `follow` as for sparks |

| cameras | |
|---|---|
| `from`, `to`, `fov` (20 to 100), `take`, `wait` | the move takes 0.45 s, then it holds |
| `frame` | `who` (one, several, or a place), `size` close, medium, full, wide, huge, or two of them; `angle` 0 = face, 90 = one side; `height` degrees |
| `pos` and `look` | fixed. `look` can be a person |
| `keys` | `[{"t", "pos", "look", "fov"}]` |
| `shake`, `roll` | |
| `chase` | `{"name":"c","chase":{"who":"me","back":13,"up":6.5,"side":0,"orbit":0,"lag":0.2}}` the game's own view from behind, following smoothly and turning round more slowly than the person; `orbit` degrees swung over the shot. `fov` 70 if not given. It is not turned away from walls, only warned |
| `eyes` | `{"name":"e","eyes":{"who":"me","lag":0.1}}` first person from the head. That person's body, and what follows them (bubble, aura, label), is not drawn for this camera. `fov` 70 |
| `drift` | with `frame`: slow push in over the rest of the shot after the move, a share such as 0.06 |
| `hand` | with `frame`: small handheld motion, a share of the picture such as 0.008. 0 if not given |
| `snap` | `true` with `"size":["close","medium"],"take":0.25`: a fast pull back that starts at once and lands softly, and no "jerks" warning for this camera |

## Sun

`"sun": "front"` puts the sun behind the camera that looks towards +z, `"back"` behind the stage. Without it the place's own sun stays. Faces and signs in the shade look muddy: use it.

## Mood

`"mood": "sunset"` in the plan: `day` (as without it), `vivid` (clear early afternoon with strong colours and a light blue haze: the desk film uses it), `sunset`, `night`, `studio` (soft and bright, hazed sky), `storm`, `arcade`. It sets the time (the plan's own `time` wins), ambient light, brightness, colour correction, bloom and air, under names starting `SpeefeMood`. The place's own Atmosphere waits in a folder; `clear` and the next build put everything back. The values are in `studio_stage.luau`. `sketch` does not show moods, fading or colour changes of light.

## Floor

`"floor": "#a99bf2"` in the plan gives the ground plate of the map another colour: a name, `#rrggbb` or `[r, g, b]`. The next build or `clear` puts the old colour back. It works on `baseplate`, `arena`, `tycoon`, `town`, `defence` and `prison`. `obby`, `hub`, `disaster` and `swords` have no such plate: nothing happens. `check` does not look at it: a colour that does not exist stops `run`. `sketch` does not show it.

A framed camera turns by itself when a wall is in the way, and says so.

## One scene, start to end

1. `rblx_scene.py check PLAN`: walls, blocked views, cut off words, waits that never end. Studio may be closed.
2. `rblx_scene.py sketch PLAN OUT`: a sheet drawn by Blender, to judge the pictures early. With `--film` it writes whole clips and the log, about 0.3 s a picture: a stand-in while Studio is not signed in. Never call it Roblox footage.
3. `rblx_scene.py run PLAN SCENES/<name> --preview`: every third frame, small, in Studio. Open each sheet.
4. `rblx_scene.py run PLAN SCENES/<name>`: 1080x1920, one clip per camera, `log.json` with the events.
5. The cut file finds the events: `"from": "go.arrive-0.2"`.

## Good to know

- Studio's view is wide and low and a Short is tall. One picture is taken as two to four strips (`SPEEFE_STRIPS`, 4 without it; two do when Studio's window is narrow and tall), the camera only tipping up and down, and put together (`tools/tiles.py`). About 3.6 s a picture: a 16 s film with 8 cameras took one hour.
- The strips overlap. Where they do, they are compared a little softened: thin hair and letters may differ by half a pixel, an old picture still stands out and is taken again.
- `run --still` keeps every picture as a file, `prove --side Client` runs a test on the player's side.
- Leave Studio's window alone while it films, and in front.
- The stud look comes from one tile picture: a public Roblox asset (id 73956219029721), not part of this pack, keep to the terms of its uploader (`--stud ID` for another).
- A noob in yellow, blue and lime reads as Roblox at once. A real avatar needs its owner's yes.
- Numbers people argue about: walk speed 16 studs a second, jump 7.2 studs, gravity 196.2. Test in play mode and write down the settings: every game changes them.
- No name, logo or map of a known game in title or picture as if the film came from them.
