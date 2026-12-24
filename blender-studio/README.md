<p align="center"><img src="../results/blender-scene.jpg" width="100%" alt="A long wallpapered hallway with a red balloon, rendered in Blender"></p>

# Speefe Blender Studio

116 skills and the Python code behind them, for making 3D scenes, characters, animation, textures and films in [Blender](https://www.blender.org) with [Claude Code](https://code.claude.com).

## Install

```
/plugin marketplace add sebastiangoldschmidt13-boop/speefes-skills
/plugin install speefes-blender-studio@speefes-skills
```

Run the commands from this `blender-studio` folder. In the skill texts, `<blender-studio>` means this folder and "the owner" means you.

## What you need

- Blender 5.2. Set `BFS_BLENDER` to your `blender.exe` if it is not in the default folder.
- Python 3.11 or newer, ffmpeg, and `pip install -r requirements.txt` (the file is in this folder).
- Made and tested on Windows 11.

This is a working studio published as it is. Some skills expect files you make yourself, such as character `.blend` files, reference pictures and film projects: none of those are included.

## The skills

Every command is listed in [COMMANDS.md](../COMMANDS.md).

<details><summary><b>Tools that run on any model</b> (9)</summary>

| Skill | What it does |
|---|---|
| [bfs-uv-unwrap](skills/bfs-uv-unwrap/SKILL.md) | Unwrap and pack the UVs of meshes that have none, or of all meshes with --replace, and report coverage and texel density. |
| [bfs-texture-bake](skills/bfs-texture-bake/SKILL.md) | Bake colour, roughness, normal and ambient occlusion maps from a model's materials into PNG files. |
| [bfs-geometry-scatter](skills/bfs-geometry-scatter/SKILL.md) | Scatter copies of one object over a surface with an editable Geometry Nodes modifier, with seeded random turn and size. |
| [bfs-lod-levels](skills/bfs-lod-levels/SKILL.md) | Write lighter levels of detail of a model, one GLB per ratio, and report the triangle counts. |
| [bfs-voxel-remesh](skills/bfs-voxel-remesh/SKILL.md) | Merge overlapping parts into one closed surface with voxel remesh and light smoothing. |
| [bfs-cloth-drape](skills/bfs-cloth-drape/SKILL.md) | Drop a sheet of cloth over an object, simulate it and keep the settled shape as a mesh. |
| [bfs-turntable](skills/bfs-turntable/SKILL.md) | Light a model and render one full turn as an MP4. |
| [bfs-video-cut](skills/bfs-video-cut/SKILL.md) | Join video clips with cross fades in Blender's Video Sequencer and write one MP4. |
| [bfs-compositor-finish](skills/bfs-compositor-finish/SKILL.md) | Give a finished render bloom, slight lens fringe, vignette and saturation with Blender's compositor. |

</details>

<details><summary><b>Start here</b> (7)</summary>

| Skill | What it does |
|---|---|
| [bfs-crew](skills/bfs-crew/SKILL.md) | Lead a crew of agents on a big Blender Studio job: one main agent (the strongest model the user picks, such as Opus or Fable) leads, Sonnet and Haiku agents build... |
| [bfs-film-production](skills/bfs-film-production/SKILL.md) | Run a whole film, anime episode, series, Minecraft or Roblox video, or music video in Blender Studio: start it, follow the stages and gates, see where every shot... |
| [bfs-framework](skills/bfs-framework/SKILL.md) | The studio's layered way to think a job through and route it: intent, domain, framework stages, skills, tools, connectors (MCP) with allowed, limited or off,... |
| [bfs-master](skills/bfs-master/SKILL.md) | The entry skill for the Blender Studio: films, scenes, animation, characters, rigs, lights, voice, sound, realism, render and handoff. |
| [bfs-project-setup](skills/bfs-project-setup/SKILL.md) | Set up a Blender Studio project, its scenes and shots, and the names and numbers that go with them. |
| [bfs-script-breakdown](skills/bfs-script-breakdown/SKILL.md) | Read and interpret a script for Blender Studio: parse a screenplay or plain story text into scenes and beats, then read what each beat means (feelings, events, who... |
| [bfs-standards](skills/bfs-standards/SKILL.md) | Check a Blender Studio shot or film against the studio's standards: every owner rule with the tool that proves it, style identification and style comparison, and... |

</details>
<details><summary><b>Animation and performance</b> (20)</summary>

| Skill | What it does |
|---|---|
| [arcade-motion](skills/arcade-motion/SKILL.md) | Build the Arcade Motion Set: small cartoon motion clips (squash on landing, anticipation before a shot, overshoot on a pop, idle bob, hit recoil, celebrate wiggle) as... |
| [bfs-animation-craft](skills/bfs-animation-craft/SKILL.md) | Make Blender Studio animation feel better: check that strikes wind up and hold where they land, that nothing stays frozen, add pull back, wind-up hold, hit stop,... |
| [bfs-animation-guard](skills/bfs-animation-guard/SKILL.md) | Check an animated character for faults and repair what can be repaired: a limb inside the body or head, a knee bent the wrong way, a body sunk under or hovering above... |
| [bfs-body-pose](skills/bfs-body-pose/SKILL.md) | Position every body part of a Blender Studio character from a reference picture: head, neck, shoulders, elbows, hands, hips, knees and feet, with turn, hip height,... |
| [bfs-expressions](skills/bfs-expressions/SKILL.md) | Facial expressions for Blender Studio characters: 14 named looks (neutral, calm eyes closed, happy, laughing, determined, angry, battle cry, focused, surprised,... |
| [bfs-eyelids](skills/bfs-eyelids/SKILL.md) | Eyelids that look right on Blender Studio characters: the face's own skin tone, cut to exactly the eye that shows, on every skin layer the eye is painted on, hair... |
| [bfs-eyes](skills/bfs-eyes/SKILL.md) | Get character eyes right in Blender Studio: the white, coloured iris, black pupil and glint fit each other and move as one eye, pupil a third of the iris, gaze by the... |
| [bfs-face](skills/bfs-face/SKILL.md) | Place, measure and verify the faces of Blender Studio characters: eye size, row and spacing, brows, mouth, forehead and nose, each face different from the others and... |
| [bfs-hard-surface-machine](skills/bfs-hard-surface-machine/SKILL.md) | Model a machine or vehicle in headless Blender from numbers: numpy boxes, cylinders and oriented boxes with bevel modifiers, a tracked undercarriage with chevron... |
| [bfs-hold](skills/bfs-hold/SKILL.md) | Put any object in a character's hand (letter, lantern, cup, phone, tool, weapon): make the prop holdable at a grip point, make it follow the hand through a Blender... |
| [bfs-impact](skills/bfs-impact/SKILL.md) | Hits with real physics for animation: bounce, knockback, recoil, dents, bending that springs back or stays, and metal tearing, wood splintering or glass shattering... |
| [bfs-performance](skills/bfs-performance/SKILL.md) | How a Blender Studio character feels, behaves and looks out of its face: moods and emotions, personality and reactions to events, face analysis (where the eyes and... |
| [bfs-scene-animation](skills/bfs-scene-animation/SKILL.md) | Animate one shot of a Blender Studio film in headless Blender: block the scene, key the body, apply the mouth and idle curves to the jaw and head, preview, render... |
| [bfs-throw](skills/bfs-throw/SKILL.md) | Throw a held prop or weapon so it stays in the hand until the release frame, then flies under gravity, hits its target, sticks and rings; measure the hand to grip gap... |
| [bfs-two-actors](skills/bfs-two-actors/SKILL.md) | Choreograph two characters in one shot (grab, chokehold from behind, struggle, drop, hit and recoil): one table of beats for both, a second actor through take... |
| [bfs-video-fight-remake](skills/bfs-video-fight-remake/SKILL.md) | Remake a fight scene from a reference video shot for shot with the owner's Roblox R15 and R6 rigs: break the reference down (cuts, colour, camera pan, motion,... |
| [bfs-video-motion-check](skills/bfs-video-motion-check/SKILL.md) | Check a reference video and its BVH motion before it goes onto a character rig. |
| [bfs-voice-lines](skills/bfs-voice-lines/SKILL.md) | Make voice lines, mouth curves and idle motion for Blender Studio shots with voicelab: list voices, speak a numbered line into the project with its json sidecar, turn... |
| [bfs-weapon-grip](skills/bfs-weapon-grip/SKILL.md) | Make a character hold a sword or other handled weapon so it looks real: block hands with the handle through them (or a closed fist on a version that has one), the... |
| [human-grip](skills/human-grip/SKILL.md) | Make a rigged hand hold an item the way a person does: every finger, the palm, thumb, wrist and forearm get hitboxes, joints stay inside measured human limits, and a... |

</details>
<details><summary><b>Rigging and characters</b> (9)</summary>

| Skill | What it does |
|---|---|
| [bfs-avatars](skills/bfs-avatars/SKILL.md) | Other people for a Blender Studio scene: the same character model with another skin texture (patient, rival, crowd), finer skin textures with fabric weave, seams,... |
| [bfs-cast](skills/bfs-cast/SKILL.md) | Make, restyle and check Blender Studio's other characters (not the owner's): painted skin with surface finishes, face parts, real strand hair or blocky pixel hair, 3D... |
| [bfs-character-library](skills/bfs-character-library/SKILL.md) | Pick, build and use the three base characters of the Blender Studio library: blocky (Minecraft proportion), r15 (Roblox proportion, 1 stud = 0.28 m) and stylized. |
| [bfs-character-versions](skills/bfs-character-versions/SKILL.md) | Keep several versions of one Blender Studio character (the normal main one, one that holds weapons with its block hands, a high-end one with modelled hands) and... |
| [bfs-human-body](skills/bfs-human-body/SKILL.md) | Build a believable person in a Blender scene from body proportions: a skeleton for a standing, walking or working pose, limb capsules, a lofted torso, head, helmet,... |
| [bfs-outside-rig](skills/bfs-outside-rig/SKILL.md) | Measure an outside character rig the owner supplied (a Roblox R15 or R6, a Rigify file): body height at rest with the control widgets left out, joint offsets against... |
| [bfs-rigging](skills/bfs-rigging/SKILL.md) | Check and build rigs on any model: standard bones, proportions and how far each joint sits from the hips, sizing, guide skeletons, finger and tail bone chains, the... |
| [bfs-tree-character](skills/bfs-tree-character/SKILL.md) | Grow bare trees whose trunks are not ruler-straight: lean toward the light, bend, kink where a limb died, with limbs and branches thick enough to read as solid and to... |
| [reference-character](skills/reference-character/SKILL.md) | Make or change a realistic 3D game character from reference images and check it against them: likeness, body build (muscular, lean, heavy), clothes and gear refitted... |

</details>
<details><summary><b>Texturing, materials and shaders</b> (12)</summary>

| Skill | What it does |
|---|---|
| [arcade-style](skills/arcade-style/SKILL.md) | Build the Arcade Style Pack: one token file (colour, type, radius, outline, shadow, motion timings) for a bright cartoon arcade game, with a contrast and token... |
| [bfs-arcade-look](skills/bfs-arcade-look/SKILL.md) | Give a Blender scene the arcade game look: flat token colours (cyan or gold), a darker bottom band, an inverted-hull ink outline at the icon stroke weight and a hard... |
| [bfs-detail-texture](skills/bfs-detail-texture/SKILL.md) | Give any model (character, prop or set file) finer surface detail while keeping its colours: cloth weave, leather grain, brushed and scratched metal, wood grain,... |
| [bfs-fur-texture](skills/bfs-fur-texture/SKILL.md) | Fur, hair-like coats and surface textures for any Blender Studio model: real strands (velvet, toy plush, long fluffy coat, curly wool, sleek combed coat, mane) that... |
| [bfs-hair](skills/bfs-hair/SKILL.md) | Style Blender Studio's real strand hair: length per region, type 1a to 4c, density, strand thickness, parting, sweep, volume, where the hairline begins and its shape,... |
| [bfs-matter](skills/bfs-matter/SKILL.md) | Real-life hardness, density, stiffness, brittleness and liquid viscosity for Blender Studio, with a guardrail that holds the studio's tools and tagged set objects to... |
| [bfs-painted-molten](skills/bfs-painted-molten/SKILL.md) | Turn one painted weapon picture in the hand-painted dark fantasy style (chunky slate basalt plates, molten lava seams, glowing eye, wrapped grip, iron fittings, the... |
| [bfs-pbr-materials](skills/bfs-pbr-materials/SKILL.md) | Give Blender materials physically plausible values and check a whole scene against them with bfs.pbrdb: a database of 30 typical materials (albedo range, roughness,... |
| [bfs-physics-materials](skills/bfs-physics-materials/SKILL.md) | Motion and surfaces for any model: jiggle springs, cloth and hair bakes, wind, waves on bone chains, water surfaces, and reflection presets (metal, glass, gloss,... |
| [bfs-reflections](skills/bfs-reflections/SKILL.md) | Work out reflections and wet-surface glare from geometry with bfs.reflect before shading them: Fresnel reflectance against viewing angle (exact and Schlick), the... |
| [bfs-shader-lint](skills/bfs-shader-lint/SKILL.md) | Lint Blender material scripts and saved scenes for mistakes that give no error and a wrong picture: colour ramp stops past 1.0 that collapse, four-value colours,... |
| [bfs-texture-stack](skills/bfs-texture-stack/SKILL.md) | Combine several textures into one realistic surface by letting physical rules place each layer (moss where water collects and faces the sky, leaves on top of soil,... |

</details>
<details><summary><b>Modeling and worlds</b> (11)</summary>

| Skill | What it does |
|---|---|
| [bfs-brush-heap](skills/bfs-brush-heap/SKILL.md) | Generate a mound of crooked sticks with side twigs and twiglets as tube segments, with a height profile, a throw direction and a ground function, for brush piles, cut... |
| [bfs-car-from-reference](skills/bfs-car-from-reference/SKILL.md) | Build a car (or truck, bike, any hard-surface vehicle or machine) in Blender to match a reference video, photos or a blueprint, made of separate parts, at true size,... |
| [bfs-custom-build](skills/bfs-custom-build/SKILL.md) | Make anything in Blender that no studio tool covers yet (a spaceship, a creature, a room, a special effect, a new kind of animation or render) by writing a headless... |
| [bfs-dreamcore](skills/bfs-dreamcore/SKILL.md) | Build and check a dreamcore or liminal-space still in Blender: soft hazy light, one glowing element, lifted blacks, muted colour with one accent, quiet centred... |
| [bfs-efx-effects](skills/bfs-efx-effects/SKILL.md) | Make and check the Blender Studio effects library: visual and particle effects (dust, sparks, smoke, flashes, muzzle flash) from data files, each paired with one of... |
| [bfs-forest-realism](skills/bfs-forest-realism/SKILL.md) | The ordered recipe that combines every tool for matching a forest photo in Blender: decode the photo, fit camera and sun, build terrain, crooked trees with body and... |
| [bfs-liquid](skills/bfs-liquid/SKILL.md) | Liquids and blood as real 3D shapes without a fluid simulation: splash, splat, pool, drip, pour, rain, trickle and a bent stream in takes; still shapes and layered... |
| [bfs-nature-scene](skills/bfs-nature-scene/SKILL.md) | Build a natural outdoor set in headless Blender from our own code: a valley height field with a flat working track, ruts and machine tread imprints, procedural bare... |
| [bfs-relief-3d](skills/bfs-relief-3d/SKILL.md) | Turn a baked height map into real geometry (vertices pushed along their normals) for logs, branches and ground patches, with UVs and the matching albedo, roughness... |
| [bfs-settle-physics](skills/bfs-settle-physics/SKILL.md) | Drop rigid bodies (sticks with their twigs, branches, logs) onto a height map so each comes to rest on the ground and on the bodies beneath it with the lowest centre... |
| [bfs-world-building](skills/bfs-world-building/SKILL.md) | Build block worlds (plains, forest, desert, snow, night clearing) with our own terrain and props, and use them as scenery behind any character. |

</details>
<details><summary><b>Camera, light and reference matching</b> (21)</summary>

| Skill | What it does |
|---|---|
| [bfs-angles](skills/bfs-angles/SKILL.md) | Check that objects and characters in a Blender Studio scene are turned, placed and sized as a reference picture shows them (a TV or monitor's angle, furniture, both... |
| [bfs-camera-edit](skills/bfs-camera-edit/SKILL.md) | Seamless, professional camera switching in Blender Studio: one acted performance filmed by smooth camera shots with planned transitions (cut on action, push... |
| [bfs-cinematic](skills/bfs-cinematic/SKILL.md) | Make cinematic animation shorts in Blender Studio at trailer quality: beat-cut structure, shallow depth of field, coloured rim light and haze, lightning, sparks and... |
| [bfs-light-mood](skills/bfs-light-mood/SKILL.md) | Light a Blender Studio film for the right mood and style: named moods (moonlit watch, storm charging, wrath, golden triumph, dread, aftermath, dawn calm) that set... |
| [bfs-match-score](skills/bfs-match-score/SKILL.md) | Measure how close a render is to a reference photo or frame as one score (0-100) plus a ranked list of what to fix, and draw a difference sheet with the worst tiles... |
| [bfs-measure](skills/bfs-measure/SKILL.md) | Find where each body part of every character really is (world boxes), the boxes of figures by name, and what the take camera sees at screen points of the reference,... |
| [bfs-night-banner](skills/bfs-night-banner/SKILL.md) | Turn a Blender scene the owner edited by hand into one finished night hero still or banner: read what they changed (read-only audit of camera, moved objects, every... |
| [bfs-photo-decode](skills/bfs-photo-decode/SKILL.md) | Read a reference photo as a build spec before modelling anything: measure it (luminance percentiles, ten brightness bands, region colours, the sun pixel, edge density... |
| [bfs-photo-fit](skills/bfs-photo-fit/SKILL.md) | Read a reference photo with numbers before building from it: fit the camera (vertical field of view, pitch, height) from objects of known size with bfs.photofit, read... |
| [bfs-photo-light](skills/bfs-photo-light/SKILL.md) | Light a photoreal Blender scene to match a reference photo, above all a backlit one: a Nishita sky in Blender 5.2 with the sun disc at the photo's sun pixel... |
| [bfs-photo-lighting](skills/bfs-photo-lighting/SKILL.md) | Work out daylight from physics with bfs.lightcalc before setting it by eye: the sun's azimuth and elevation for a place and local time (NOAA low precision), the... |
| [bfs-photo-match](skills/bfs-photo-match/SKILL.md) | Compare a photoreal render with its reference photo and decide the next fix: the same measurements on both (luminance percentiles, ten bands, region colours, edge... |
| [bfs-photoreal](skills/bfs-photoreal/SKILL.md) | The master workflow for turning one reference photo into a photoreal Blender scene (a still, a model set or the first frame of an animation): decode the photo, fit... |
| [bfs-placement](skills/bfs-placement/SKILL.md) | Put every object where a reference picture shows it, in the right size, rotation and facing: build a room from the picture, take position and turn from floor points,... |
| [bfs-pov-walk](skills/bfs-pov-walk/SKILL.md) | Make a first-person (POV) walk through a Blender set as a postable video: a person's-eye camera with head bob, breathing and look-arounds, events in the scene (lights... |
| [bfs-reference-match](skills/bfs-reference-match/SKILL.md) | Make a Blender Studio picture or film as near to a reference video or image as it can get, and keep checking: measures the reference shot by shot (light, colour,... |
| [bfs-scene-framing](skills/bfs-scene-framing/SKILL.md) | Make the camera show only what was built to be seen in Blender Studio: no empty void beyond the set, no backs of walls, nothing stuck in front of the lens, lamps... |
| [bfs-shot-diff](skills/bfs-shot-diff/SKILL.md) | Rank every shot of a film (its rendered take frames, or the finished film file with --film) by how far it is from the reference video, with the reason in plain words... |
| [bfs-shot-loop](skills/bfs-shot-loop/SKILL.md) | The whole loop for matching a reference shot by shot and joining the film, with commands for what is missing, the cuts, the checks per take, what failed, swapping a... |
| [bfs-sidebyside](skills/bfs-sidebyside/SKILL.md) | Put the reference video's frame N beside our rendered frame N for any span, from a segment list, with missing frames shown as missing. |
| [bfs-stage-camera-light](skills/bfs-stage-camera-light/SKILL.md) | Set up a Blender Studio shot's camera and lights from the presets: shot size, lens, camera move, three-point lighting rigs, exposure, and headless Blender test... |

</details>
<details><summary><b>Checks and quality</b> (13)</summary>

| Skill | What it does |
|---|---|
| [bfs-accuracy](skills/bfs-accuracy/SKILL.md) | One accuracy check for everything in a Blender Studio shot against its reference: picture match, every object's place, size, light and colour with close-up pairs,... |
| [bfs-auto-tune](skills/bfs-auto-tune/SKILL.md) | Run a closed loop that renders a scene, scores it against a reference, takes the worst check that a knob affects, moves that knob the right way and keeps the move... |
| [bfs-clip-check](skills/bfs-clip-check/SKILL.md) | Check a built Blender Studio take for clipping (people into each other, into the prop, into the floor or set, hands and arms into their own body), flickering surfaces... |
| [bfs-crossline](skills/bfs-crossline/SKILL.md) | Find and draw the line where one mesh comes out of another (a hand through a head, an arm through a body) as the take camera sees it, with the length of line really... |
| [bfs-hyperreal-gate](skills/bfs-hyperreal-gate/SKILL.md) | Check a built Blender scene against the four layers of a hyperrealistic still (scene, materials, light and camera, finish) and name each fault with the skill that... |
| [bfs-no-gap](skills/bfs-no-gap/SKILL.md) | Find and close every gap in a Blender Studio film or character: black, frozen or missing frames, silence, sound shorter than the picture, a wrong length or missing... |
| [bfs-realism-harness](skills/bfs-realism-harness/SKILL.md) | Check a Blender Studio animation against a realism tier: realistic or stylised. |
| [bfs-reality](skills/bfs-reality/SKILL.md) | Physics and reality check for a built Blender Studio take: would the hero fall over, do set pieces float, are sizes right (hero height, chair, table, door, bed, cup,... |
| [bfs-scene-check](skills/bfs-scene-check/SKILL.md) | Check that a Blender Studio scene is physically right and well made, from other angles too: nothing inside anything, nothing floating, every object textured with... |
| [bfs-shot-status](skills/bfs-shot-status/SKILL.md) | List every segment of a film with what exists on disk and what is next: take and version, scene built, frames rendered, the newest clip-check report, the standards... |
| [bfs-show-gate](skills/bfs-show-gate/SKILL.md) | The final gate before a Blender Studio film or shot is shown: reel coverage and frames, the standards gate on every take and on the film, cast, face, hair and... |
| [bfs-tidy](skills/bfs-tidy/SKILL.md) | Plan and delete leftovers of the studio that can be made again: reel pieces, replaced film versions and frame folders of takes that no kept film uses. |
| [bfs-video-review](skills/bfs-video-review/SKILL.md) | Review a rendered Blender Studio video for anything that makes it look broken or cheap: render bugs (black frames, fireflies, grain, banding, missing textures),... |

</details>
<details><summary><b>Sound, editing and export</b> (14)</summary>

| Skill | What it does |
|---|---|
| [bfs-accessories](skills/bfs-accessories/SKILL.md) | Add real 3D accessories to a character (cap, hood, headband, glasses, scarf, sash, belt, cape, backpack, shoulder pads, wrist band) that are made in Blender, fitted... |
| [bfs-data-presets](skills/bfs-data-presets/SKILL.md) | Use and extend the Blender Studio data: named styles, lighting rigs, lenses and shot sizes, physics presets, the licensed asset catalogue, frameworks and card... |
| [bfs-edit-finish](skills/bfs-edit-finish/SKILL.md) | Finish a joined film without changing its frame count: fade in and out, flashes, camera shake on hits, hard impact frames, punch-ins and scan lines, from a bs.edit.v1... |
| [bfs-edit-handoff](skills/bfs-edit-handoff/SKILL.md) | Hand finished Blender Studio shots to the video editing studio: write the shot list and handoff packet with python -m bfs handoff, fill the handoff sheet (files,... |
| [bfs-edit-reel](skills/bfs-edit-reel/SKILL.md) | Join the rendered shots of many Blender Studio takes into one finished film with its sound: plan the reel from segment files, see which frames still need rendering,... |
| [bfs-export-targets](skills/bfs-export-targets/SKILL.md) | Export a Blender Studio character or prop for Unity, Roblox, Minecraft, film or YouTube: the target rules (format, scale, triangle budget), the local export with its... |
| [bfs-final-folder](skills/bfs-final-folder/SKILL.md) | Deliver finished work into the owner's &lt;Project>_Final folder (01_Video or 01_Roblox-Import, 02_Images, 03_Blender-Scene with scripts and tools, 04_Sound,... |
| [bfs-opensoundlibrary](skills/bfs-opensoundlibrary/SKILL.md) | Search opensoundlibrary.com for free sounds, read each sound's real licence, and fetch single files with a ledger row and a credit line, through the CLI-Anything... |
| [bfs-rbx-toolbox](skills/bfs-rbx-toolbox/SKILL.md) | Use the RBX Toolbox Blender add-on (Gl2imm/RBX_Toolbox v7.12, installed in Blender 5.2) from the studio: list its operators, check each one against the policy, and... |
| [bfs-real-sound-3d](skills/bfs-real-sound-3d/SKILL.md) | Build a video's sound from real recordings placed in 3D, timed to the frame and balanced by real-world loudness, as a binaural stereo mix plus a 360 ambisonic master,... |
| [bfs-score-sound](skills/bfs-score-sound/SKILL.md) | Make the sound of a Blender Studio film: a composed score on sampled instruments (FluidSynth and the GeneralUser GS SoundFont) plus layered sound effects placed on... |
| [bfs-sound-lab](skills/bfs-sound-lab/SKILL.md) | Find, repitch, vary and synthesise sounds for Blender Studio films with sfxlab: search Openverse, the Internet Archive, Wikimedia and Freesound by licence, fetch one... |
| [bfs-sound-sync](skills/bfs-sound-sync/SKILL.md) | Compare the audio of our film with the audio of the reference: hit times matched one to one with their offset in frames, hits missing or extra, how far the nearest... |
| [bfs-weapon-game-tool](skills/bfs-weapon-game-tool/SKILL.md) | Make a Blender weapon work as a Roblox Tool: export FX_ marker parts with the GLB, generate the server Script (marker-read grip, welds, optional Motor6D jaw, neon... |

</details>

## Licence

Free to use for your own work, and what you make is yours. No changed copies, no uploading elsewhere. See [LICENSE](LICENSE).
