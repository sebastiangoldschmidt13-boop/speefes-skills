---
name: bfs-performance
description: "How a Blender Studio character feels, behaves and looks out of its face: moods and emotions, personality and reactions to events, face analysis (where the eyes and mouth are), eyebrows, eyelids, moving eyes with pupils, and glowing eyes with a halo. Use when a character should look happy, sad, scared or angry, react to something, move its eyes, have its face scanned, or get glowing eyes."
---

# Blender Studio: performance (feelings, behaviour, face and eyes)

Works on any rig with standard bone names. Framework and limits: vault `06-Projects/Blender-Studio/Frameworks/Moods-Face-and-Eyes`.

## When to use

- A character should feel something, change feelings during a shot, or react to an event in its own way.
- You need to know where a character's eyes or mouth are, or add brows, lids, moving eyes, pupils or glowing eyes.

## Steps

1. Scan the face once per character (reads only):
   `python -m bfs blender run bfs/blender/face_scan.py -- --blend <file> --out <projects\...face.json> --picture <blender-studio>/renders/_checks/<name>.png`
   Open the picture. Green boxes must sit on the eyes. If they do not, write a hand file
   `{"eyes": {...}}` (boxes as shares of the head picture) and scan again with `--hand`.
2. Add the parts to a new copy:
   `python -m bfs blender run bfs/blender/add_face_parts.py -- --blend <file> --map <face.json> --parts brows,lids,pupils[,glow] --out <new anim version>`
   Options: `--pupil-shape square|round|slit|none`, `--pupil-size`, `--highlight yes`, `--glow-colour r,g,b`,
   `--glow-pulse <Hz>`, `--brow-colour`. A character with face-rig eyes (CHR-001 v005+) takes brows and glow only.
3. Write a mood plan (`bs.mood-plan.v1`): seconds, base clip (`idle-breathe`, `walk-cycle`), behaviour, `ranges`
   (a mood between two times), `events` (what happens to the character) and `looks` (send the eyes somewhere:
   `{"at_s": 1.0, "x": -1, "y": 0, "hold_s": 0.5}`; x -1 is the character's right, y 1 is up).
4. Apply it: `python -m bfs blender run bfs/blender/apply_mood.py -- --blend <file> --plan <plan.json> --out <new version>`.
   `--mood <id> --seconds <n>` holds one mood. `--stills a,b,c --render-dir renders\_checks\<new folder>` renders one
   picture per mood to compare. Read the report: `shown` and `skipped` say what the character could do.
5. Glowing eyes with a halo: add `"glow_halo": true` (or `{"strength": 1.6, "size": 0.45}`) to the stage shot, in a
   dim world. Only things that emit light bloom.
6. Render a close shot and look. Order matters: moods go on before jiggle and cloth or hair bakes.

## Pupils bigger and smaller

- By mood: scared and surprised shrink them (cartoon convention), excited and happy widen them.
- In a plan: `"pupils": [{"at_s": 1.0, "size": 1.8, "hold_s": 0.5, "change_s": 0.25}]` (size 0.2 to 2.5, 1 as built).
- By light: `"light": 0.15` (0 dark, 1 bright) widens them in the dark and narrows them in bright light. The script
  compiler sets it from NIGHT or DAY.
- A pupil never grows past its iris; the cap is stored on the character.

## Any model

| The character | What to do | Pupils |
|---|---|---|
| Painted face (Minecraft skins, textured faces) | scan, then `brows,lids,pupils` | iris moves over the painted eye, pupil on it |
| Dark dot eyes (R15, simple models) | same | the dot itself grows and shrinks (`--iris-colour` adds an iris) |
| Face rig `eye_L`, `eye_R` (CHR-001 v005+) | `brows,pupils` (it has lids) | on the rig's own eyes |
| No eyes at all (blank head) | hand file with `eyes` and `"draw_white": true`, then `--hand` | whole eyes drawn |
| Eyes on the side of the head (animals) | same; brows are skipped | seen edge-on from the front |
| Other bone names (Mixamo, R15 names) | the head is found by itself; `apply_mood --bone-map` if not | as above |

An imported rig that is rotated or scaled is refused: apply its transforms first.

## Hair: where it is, and how it moves

1. Find it: `python -m bfs blender run bfs/blender/hair_scan.py -- --blend <file> --face <face.json> --out <hair.json> --picture <blender-studio>/renders/_checks/<name>.png`.
   Hair is found by name (meshes, materials, bones) or by the colour that frames the face; a hat is reported as
   headwear. Look at the picture (magenta is hair); `--hair-colour r,g,b` overrules it.
2. Move it, after the mood step: `python -m bfs blender run bfs/blender/hair_physics.py -- --blend <moved file> --map <hair.json> --preset realistic-long --sides back,left,right --wind breeze --out <new version>`.
   Presets: `realistic-short`, `realistic-long`, `cartoon-bouncy`, `anime-flowing`, `stiff-blocky`.
3. It grows thin locks in the hair colour that hang, lag and blow; it does not move the painted hair itself, and the
   swing is a spring model, not strands. Back and side hair hangs straight when the head bows; a fringe stays off the
   face. No collision with shoulders or clothes.

## Looks: realism or cartoon in one command

`python -m bfs.look list`, then
`python -m bfs.look build --look cartoon --blend <character> --face <face.json> --hair <hair.json> --mood happy --code MINE --out-dir <projects folder>`.
It runs the face parts, mood, hair and shading steps and writes the stage shot; it prints the render command.
Looks (`data\looks`): `realistic`, `cartoon` (on twos, round eyes, toon and outline), `anime`, `blocky`, `film`,
`horror`. `--dry-run` shows the steps only.

## Data

- `data\moods` (16): neutral, calm, happy, excited, curious, proud, determined, shy, nervous, scared, surprised,
  angry, sad, tired, bored, confused. Each: posture, tempo, movement size, sway, tremble, blinking, lids, mouth,
  brows, eye direction and darting, pupil size, glow strength, and the stage presets that suit it.
- `data\behaviours` (5): plain, hero, cheerful, timid, grumpy. Resting mood, how strongly feelings show, and which
  event causes what, how fast and for how long (`sees-monster`, `gets-gift`, `wins`, `loses`, `is-insulted`,
  `loud-noise`, `finds-something`, `is-watched`, `waits-too-long`, `works-all-night`).
- A new mood or personality is one data file; `python data/tools/check_data.py` checks it.

## Limits

- Every number is a house choice, to be judged by eye. Nothing here comes from a psychology study.
- Mood and lip sync do not combine yet: `apply_curves` replaces the action `apply_mood` keyed.
- The owner's skin has no mouth, so no mood or spoken line shows on it. A half-closed lid paints skin over the hair
  at the top of its eyes.
- The face scan is a heuristic: always look at its picture. It found the owner's, Steve's and Alex's eyes and the R15
  base's; the stylised base has none to find; mouths are often not found on pixel faces.
- Legs and hips are never posed, so no mood bends the knees. One tempo per shot (the strongest mood's).
- Arm poses assume the rest arms are brought down to the sides (`--hang`).
- The built-in `blink` and `mouth_open` shapes of skinned characters sit in the wrong place; they are left alone.
- Moving eyes on a painted face draw a new iris over the old one; large looks show the patch behind it.

## Mouth, speech and feeling marks (added 2026-11-30)

- Face part `mouth` (`add_face_parts.py --parts brows,lids,pupils,mouth`) with mouth_open, mouth_round, smile, frown.
- Speak while feeling: `voicelab speak`, `voicelab mouth`, then `apply_mood.py --mouth <curve.json> --mouth-at 0.4` or plan "speech".
- Marks: `python -m bfs blender run bfs/blender/add_emotes.py -- --blend <anim> --plan <mood.json> --out <blend>` (sweat, anger, blush, tear, sparkle, question, exclaim, zzz, heart, gloom).
