---
name: block-world-song-film
description: "Make a Minecraft film in Blender from the owner's real world, builds and skin, with mining, animals, paintings, moving textures and the game's own sounds. Use for a Minecraft music video, a cinematic of a map, base, server or skin, or a server trailer."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: music
  pack: reel-style-pack
  updated: 2026-12-23
---

# Block world song film

The look was studied from a public short video. Everything is real Minecraft: block models, textures, maps and skins come from the owner's own game at run time.

**Category:** music. **Command:** `/block-world-song-film`.

## When to use

- A song or a server needs 10 to 25 seconds with the owner's own builds.
- A map, base or skin should look like a film.
- The owner says Minecraft and video. For a talking explainer use `speefe-mc`.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Find worlds and good places | `tools/mc_data.py` worlds, find, top, blocks | first; read only |
| Check, preview, render | `tools/block_film.py` (Blender in the background, free) | always |
| Look inside the live scene | Blender MCP (`get_objects_summary`, `render_viewport_to_path`) | only if Blender is open and connected |
| Change or build a map piece | skills `minecraft-worldedit-ops`, `minecraft-commands-scripting` | only in a copy of the world |
| Particles and shaders in the game itself | skills `minecraft-particles`, `minecraft-shaderpack` | when the owner films in the game |
| Find the song's name or link | Spotify MCP `search` | read only, gives no audio file |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |

## Steps

1. Ask for the skin file and the world. List worlds: `python tools/mc_data.py worlds`.
2. Find what is worth filming: `python tools/mc_data.py find "World"`, then `top` for the height and `blocks` to see that every block can be drawn.
3. Copy `examples/plan.good.json`. Fields are in `references/plan-format.md`. Keep one set small: a house, not a town.
4. Bring it to life: one thing is mined or built in the first two seconds, an animal or two walks where the camera looks, paintings on bare walls (`mining`, `animals`, `decals`). Moving textures, petals, sparks, wind and dust come by themselves.
5. `python ../video-style-studio/tools/make_film.py block-world-song-film plan.json OUT` checks the plan and writes `OUT/sheet.jpg`. OUT is a work folder outside the skills and your notes. Fix every FAIL, look at the sheet once, improve, repeat.
6. The same command with `--go`, in the background, renders, adds sound, checks loudness, sync and flashes, and writes `OUT/final.mp4`. The owner's own song: `--sound song.mp3 --start SECOND`. No sound: `--mute`.

## The look, measured

| Part | Value |
|---|---|
| Place | a cube with another room on each side, on a floating island over pink clouds |
| Camera | quarter-turn whips on the beat, about one new move a second (110 BPM) |
| Words | block letters that pop in one by one, each word its own colour; one handwritten special |
| Turn | push into the portal to night, then the house recolours block by block |
| End | a giant player holds the island, the camera dives back in: the loop closes |
| Light | soft pink sky, warm lamps, light fog; night is blue, never black |

## Lessons from our own test

- Open close on hands and block: cracks, bits and the item flying up read at once on a phone. The wide view comes after.
- Put animals 3 to 5 blocks in front of the wall and cut the grass low there, or it hides them.
- More than 6 shadow lamps made the night flicker between bright and dark. Six and a larger shadow map held it steady.
- Tilt the giant's head up a little, or the hat hides the face.
- Words near the top edge leave the picture during a whip. Trust the check.
- Feet used to slide while walking. Steps now come from the ground covered: a walk has its foot down half the time, a run a third, and the test allows no slip. Give a walk 1 to 3 blocks a second and a yaw that points along the path; the check says so.
- A pose change starts in the body and ends in the lower arms, and takes longer the further a joint has to go.

## Colour

Two or three hue families, one accent for one thing. A clear lightness change at each scene change. Text contrast at least 4.5:1. At most 3 flashes a second. More: skill `motion-colour`.

## Test, compare, improve

Never stop at the first render. Up to three rounds before the owner sees it: look at the sheet, fix the two weakest things, run again. With a reference add `--ref REEL.mp4`: it prints the biggest gaps. Then `video-qc-check`, and look at the frames yourself.

## Sound and rights

`--go` writes music and effects for this style, in code, free and local. No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

Details on colour, comparing, sound, rights and saving tokens: `../video-style-studio/references/pack-rules.md`. Read it only when a question comes up.

## Files

- `tools/block_film.py`: check, sheet, render.
- `tools/mc_data.py`: worlds, structures, models, textures, skins, font.
- `tools/mc_life.py`: moving textures, animals, air, the game's sounds. `mc_life.py sounds step.grass` lists what a sound name holds.
- `tools/test_block_film.py`, `tools/test_mc_data.py`, `tools/test_mc_life.py`.
- `references/plan-format.md`: every field.
- `examples/plan.good.json` (no private world), `plan.bad.json`.

## Limits

- Needs Minecraft Java installed, Blender 5 and a graphics card. 12 seconds in full size took about 25 minutes here, with other work running.
- Water, lava, portals and fire move as textures; nothing flows, burns or falls. Animals are pig, cow, sheep, chicken and creeper with set moves, and players use set poses. No redstone.
- Mojang's rules: free to watch, no advertising for other products, and the notice "NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT." in the description. Details in `pack-rules.md`.

## Related

- `speefe-mc`: Minecraft Shorts with a voice, built on this tool.
- `animation-principles`: weight, overlap and timing for new poses.
- `synthwave-lyric-edit`: the other 3D song style.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
