# The plan of a build film

`build_film.py plan MODEL plan.json` writes a complete plan. It is a start: names, order and camera angles get better when you go through them once.

## Fields

| Field | Meaning | Default |
|---|---|---|
| `model` | .blend, .glb, .gltf, .fbx, .obj, .stl, .ply. Relative paths count from the plan | |
| `title` | words on the turntable, lines split with `\|`, last line in the accent colour, 16 letters a line | `N parts\|one build` |
| `bpm` | every contact lies on this grid | 120 |
| `fps`, `size` | leave at 60 and 1080x1920. The output size is `--size`, not this | |
| `seed` | another number: other flights and sparks | 3 |
| `split`, `blocks` | `auto`, `loose` (loose pieces of a mesh), `slices` (cut a welded mesh into `blocks`), `no` | auto, 18 |
| `skip` | names or patterns that stay out of the film | |
| `hook` | `{"beats": 4, "text": "437 parts"}`: finished model, one click, it bursts. `null`: start with the drawing | 4 beats |
| `wire` | beats for the drawing that scans up | 2 |
| `steps` | the build, see below | |
| `settle` | beats of rest after the last part | 1.5 |
| `paint` | up to 6 swatches: `label`, `materials` (names, `*` is allowed and takes the rest), `color` of the dot, `at` (part that is clicked, the colour runs out from there), `beats` | by kind |
| `lights` | switches: `label`, `lamps` from `rim`, `key`, `top`, `fill`, `own` (lamps and screens of the model itself), `beats` | 3 |
| `hero` | `{"beats": 8, "turn": 360}`. 360 ends where the film starts, so it loops | |
| `camera` | `az` (0 looks from -Y, 90 from +X), `el`, `orbit` (degrees during the build), `lens`, `wide` (share of the width the model may fill: 0.90, a long model 1.0) | |
| `look` | `clay`, `wire`, `accent`, `back` as #rrggbb, `floor`, `view` (`auto`, `AgX`, `Khronos PBR Neutral`, `Standard`), `exposure`, `env` (room light, 1; shiny black wants 0.6), `hero_gain` (lamps on the turntable) | |

## A step

`{"label": "turbo", "parts": ["turbo_comp"], "with": ["turbo_*"], "move": "screw", "beats": 1.5, "cam": {"az": 44, "el": 32, "zoom": 0.6}}`

- `parts` are carried by the pointer. `with` are small things that tick in by themselves afterwards. Names or patterns with `*`. A pattern takes what is still free, so the order of the steps counts.
- `beats`: time until the contact. 1 is normal, 2 for the first, the biggest and the last one, 0.5 is the fastest the eye can follow.
- `cam` holds until the next step. `zoom` 0 shows all, 0.6 is close. More than 60 degrees between two neighbours feels like a jump.

| Move | For | What happens |
|---|---|---|
| `drag` | one part | comes from the side, the last piece is pulled in |
| `drop` | big and heavy | falls from above, dust, floor hit, small shake |
| `run` | 2 to 12 alike | first one carried, the rest follow on the grid |
| `screw` | round and flat | turns in, teeth are heard |
| `swarm` | many tiny ones | like `run`, from both sides |

## What makes a good order

1. What carries comes first, what covers comes late. The tool measures both: a part that hides others waits for them.
2. One big moment in the middle (the shell, the roof) as a `drop` with 2 beats.
3. Keep neighbours together: all of the front, then all of the rear. The camera travels once.
4. 20 to 28 steps in 28 seconds. Hundreds of parts belong in `with`, not in more steps.
5. Last step: big, visible, 2 beats. Everybody waits for the hood, the roof, the lid.

## Size and time

`--size hd` (1080x1920) for rounds, `--size 4k` (2160x3840) for the final. The 3D picture, pointer and text are drawn in that size. `--render 1440` draws only the 3D smaller and enlarges it. The tool then says "not native": pass that on.

## Song

Without `--music` the film has its own quiet beat in `bpm`. With `--music FILE` tempo and drop are measured and the drop falls on the first part. Use only a file the owner may use.
