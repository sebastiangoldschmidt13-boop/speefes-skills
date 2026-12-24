# Montage: one unbroken film from a cube to the finished thing

`tools/montage.py` makes the film, `tools/montage_plan.py` holds time and camera, `tools/montage_3d.py` runs inside Blender, `tools/montage_real.py` the photoreal look, `tools/montage_actors.py` the things that move, `tools/montage_physics.py` the debris, `tools/montage_sound.py` every sound.

## What happens (120 BPM, half a second per beat)

| Beat | Picture | Sound |
|---|---|---|
| 0 | an empty Blender file: grey, grid, red and green axis, the selected cube, 3D letters `1 CUBE` standing in front of it | nearly silent |
| 1 to 3 | it shivers, jumps, slams down flat like rubber; the letters are thrown up by the hit and land again; pieces fly off and bounce with real physics | rattle, air, heavy hit, wobble, letters clack down, every bounce ticks |
| 4.5 to 7 | it opens side by side into a floor plan | five hinges, each slaps twice |
| 7 to 9 | tiles turn outwards from the middle | a run of clicks |
| 9 to 22 | the thing builds itself from stones, orange while they fly. Each lands, hops once, sits. Solid 3D numbers (500, 1,000, 1,500) spring out of the ground digit by digit, stand still, hop up and are gone | two clicks per stone, size and material by weight |
| 20 to 22 | a drone brings the last stone and lets go | rotors, grab, release, the biggest hit |
| 23 | everything glows orange for a moment | one tick and a hush |
| 24 | a ball of light rolls out: grey turns into real stone, metal, wet ground, grass, sky and sun. It blows the debris away, birds fly up | deep swell, wings |
| 26 to 36 | the camera dives through the finished thing; parts turn and lock, lamps swing, it shoots out into the sky past birds and a balloon | gears, chains, burner, wind |
| 36 to 47 | brass letters fall one after another on the beat, each lands, hops once and stands; paper lanterns rise, the sun goes down | a thud, a ring and a small second click per letter, a tone per lantern |
| 47 to 53 | the letters leap into the cube, then everything flies back, the last piece of debris too | the build backwards |
| 53 to 58 | the grey file returns, the cube is selected again: last picture = first picture | loops |

No song. All sound comes from what is seen, from the same list of moments (`events.json`), so both stay together. One take: no cut, no pointer, no menu, no flat text.

## Two looks

| Look | How |
|---|---|
| Working view | light that belongs to the eye, drawn edges, orange for what moves, soft shade in the corners. Fast to render |
| Real | path tracing: physical sky with a moving sun, worn slabs with puddles, 260,000 blades of grass, woods, hills in haze, rounded edges, stains, dirt in corners, depth of field, motion blur |

`mo_wave` and `mo_back` are the radius of the light ball; every material mixes both looks with it.

## Models that move (`actors`)

| `model` | What it does | Fields |
|---|---|---|
| `birds` | fly up where the wave reaches them, cross the open sky in a V | `count`, `cross` (beat), `size` |
| `drone` | takes the last stone, brings it, lets go, leaves | `size` |
| `balloon` | blows up behind the thing, drifts, burner lights | `beat` (moment it is placed for), `place` [x, y] in the picture, `far`, `size`, `burn` (beats) |
| `lanterns` | rise round the title, sink in the rewind | `count`, `size`, `glow` |

A new one is a function in `tools/montage_actors.py` that gets the crew object: `path` moves, `show` hides, `say` puts a sound where the camera hears it, `puff` makes dust. Its sound is one branch in `cues` of `tools/montage_sound.py`. Add the name to `ACTORS` in `tools/montage_plan.py`. It has to be out of the picture, or back in its place, when the loop closes.

## Parts of the thing itself (`moves`)

- Turn: `{"parts": ["Tube*", "Glass"], "pivot": "Fork", "axis": [0, 0, 1], "turn": [[27.6, 0], [29.4, -26], [33.2, 0]]}`. Beats and degrees. It overshoots, settles and clicks like a gear. It starts and ends at 0 or at full turns, between `last` and `rewind`. It turns less by itself when it would hit the camera.
- Sway: `{"parts": ["Lantern*", "Chain*"], "sway": 7}`. Parts with the same number in the name hang together. They swing after every heavy hit and when the camera flies past.

## Words and numbers

Rules, checked by the tool and its test:

1. A word is a solid body in the scene, made of single letters. It has one place on the ground and stays there. It never follows, turns to or slides with the camera: the camera goes past it, so its sides are seen.
2. It never just appears or fades. Every letter comes and leaves by itself with squash, overshoot and its own sound.
3. A letter only comes when the camera has its place in view. For every number the tool searches the spot on the ground, the size and the time on which it stays in the picture for the whole pass, and prints it as `COUNT`. `TITLE reaches` over 0.95 means: give the title beats of `flight` a larger `r`.
4. Time to read: about a second for a number, at least 1.5 seconds for the title after its last letter.

| Word | Comes | Leaves |
|---|---|---|
| `start` | stands from the first picture; at the end it springs up again in front of the cube | is thrown up by the slam, lands, then ducks and pops letter by letter |
| `counts` | digits spring out of the ground from left to right | duck, hop, half a turn, gone |
| `title` | letters fall one by one on the beat, the last one on `title_lock` | leap into the cube in a high curve when `rewind` starts |

The motion is one function: `letter()` in `tools/montage_plan.py`. A new way of coming or leaving is one more branch there and one sound in `cues` of `tools/montage_sound.py`.

## Physics

`tools/montage_physics.py` lets Blender's rigid bodies calculate all debris once, when the scene is built: fall, bounce, knock into each other, roll down the finished roof, get blown away. `debris` pieces thrown by stones (150), `roll` pieces from the top (70), `blast` push of the wave (3.2). The bounces that can be heard are read from the result and clicked on the same picture.

## Plan

| Field | Meaning |
|---|---|
| `model` | .blend, .glb, .gltf, .fbx, .obj, .stl, .ply. Only read |
| `kind` | `object`: seen from outside. `place`: the drone flies through it |
| `stones` | how many pieces the model breaks into, about. 1500 to 3000 |
| `start`, `title` | words as 3D letters. `|` starts a second line, two at most, up to 12 signs each. `{stones}` becomes the real number. `null` leaves them out |
| `sun_start`, `sun_end` | where the sun stands at the wave and at the title: [direction, height] in degrees, 180 is behind a camera at `az` 0. Keep the title side lit |
| `counts`, `count_at`, `count_size` | numbers that stand up while it builds, their largest distance and size (the tool finds the place), `count_depth` how thick. `[]` leaves them out |
| `exposure_day`, `exposure_dusk`, `adapt` | camera exposure in stops; how far it opens up under a roof (0.75) |
| `az` | side the first and last picture look from, degrees. 0 is from -y, 90 from +x |
| `beats` | when each stage starts. Stretch or shorten here |
| `flight` | the way of the drone, see below |
| `core` | box `[[x,y,z],[x,y,z]]` in metres round the thing itself. What lies outside (ground, far houses) is backdrop: no stones, it comes with the light |
| `skip` | names to leave out, `*` allowed |
| `wave_from` | place in metres where the light starts, for example the lamp in the middle of a hall |
| `clear` | distance the drone keeps from surfaces, share of the size. 0.022, small rooms 0.012 |
| `look` | `stone back line hot copper wave` colours, `letters` brass steel copper plaster black glow, `fog exposure sun bloom` 1 = normal |
| `title_size`, `depth`, `font` | letters bigger, thicker, another font file |
| `actors`, `moves` | things that move, see above |
| `debris`, `roll`, `blast` | physics, see above |
| `size`, `fstop`, `dof`, `bank`, `cube`, `tile`, `seed` | picture size, blur, lean in curves (5), cube and tile size, another random order |

## Flight

A point is one of two kinds. Between points the way is one smooth curve, closed to a loop.

- **Round the thing**: `{"beat": 29, "az": 372, "el": 9, "r": 0.5, "z": 0.4, "roll": -9}`. `r` 1 = the whole thing fits the picture, 0.5 = twice as close. `z` 0 to 1 is the height it looks at. `az` keeps counting up, 360 more is one more round. `"on": "cube"` frames the cube, `"on": "title"` leaves room for the letters.
- **Free, for places**: `{"beat": 28.6, "at": [x, y, z], "look": [x, y, z]}`. Numbers count from the middle of the core: x and y from -1 to 1, z from 0 (floor) to 1 (top). `montage.py map plan.json map.jpg` draws the parts with these numbers and the way with its seconds.

Rules that made the difference:

1. Enter low and slow, leave fast. Fly through at least one opening.
2. The point it looks at must never jump across the camera. Going out of a window: look ahead first, then sideways, then back.
3. A camera closer than a tenth of a room to one thing shows nothing but that thing. Stay at the wall and look across.
4. An empty sky lasts half a second at most, then the roof, the sun or a tower is in the picture.
5. Flat things (cars): camera low at the sides, look at the narrow end when the letters stand.
6. `TOO CLOSE` in the output names seconds where the drone still touches something: move that point.

## Good to know

- The film has its own sky, sun and lamps. Lamps of the file are not used; glowing materials are.
- Rigs stand still, as saved. Give parts a job with `moves`.
- `montage.py make plan.json OUT` gives 28 small pictures. `--at 12.7,15` gives those seconds in full size. Both are cheap. `--draft` shows motion and sound before the long render.
- `tools/example_observatory.py` makes a hollow building from code for trying a place. Its plan is `examples/montage-observatory.json`.
