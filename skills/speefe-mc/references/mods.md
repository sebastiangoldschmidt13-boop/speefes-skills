# What the mods can do

Separate installations. None is part of this skill and none may be packed into it. The Scene Engine is a git clone (`real-game.md`). Its setup, run by `mc_scene.py setup`, downloads Flashback from Modrinth, and with `--shaders` also Iris, Sodium and Complementary. Licence notes below are read from each one's own files; read them again after an update.

| Mod | Made by | From | Licence as written | How our tool uses it |
|---|---|---|---|---|
| Scene Engine | Tenax (@tenaxtime) | github.com/tenaxtime/claude-mc-shorts | own terms: free to use and change for your own videos, the videos are yours; no selling; no passing on (changed or not) anywhere but GitHub | `mc_scene.py` hands it the plan: it builds, acts, records, logs and exports |
| Flashback | Moulberry | flashback.moulberry.com | the jar only links to `github.com/Moulberry/Flashback/blob/master/LICENSE.md`; the engine's notes say it forbids redistribution | records one run and renders it again from any camera |
| Iris | coderbot, IMS212, Justsnoopy30, FoundationGames | github.com/IrisShaders/Iris | LGPL-3.0-only | loads the shader pack |
| Sodium | JellySquid | github.com/CaffeineMC/sodium | PolyForm Shield 1.0.0: any use except making a competing product; passing it on needs its terms and notices | faster drawing, needed by Iris |
| Complementary Reimagined (shader pack) | Complementary Development | Modrinth | Complementary License Agreement 1.8: videos made with it are allowed; a modpack only with the unchanged file and credit; footage made with it must not train AI models; other rights reserved | light, shadow and water in the export |

Seen with Minecraft 26.3, Flashback 0.43.6, Iris 1.12.3, Sodium 0.9.3, Complementary Reimagined r5.10.1.

## Scene Engine

Plan fields and exact words: its `engine/README.md`. "Tried" below means the engine's authors list it without a warning. "Experimental" is their own word for not filmed yet: look at every frame of such a thing before you use it.

| What | Tried | Experimental |
|---|---|---|
| The player | walk, sprint, stop, look | jump, sneak, attack, use an item, swing, hotbar slot, game mode, mine (breaks a block the real way), dig |
| Fights and items | give items with setup commands | `attack` (turns to the nearest mob and hits), `use` (right click), so a fight or an item use must be checked frame by frame |
| Stand-in figures | mannequins ("people") with their own skins, wide or slim arms; walk, path, face | |
| Mobs | summoned by commands, listed in `watch` so the log follows them | some special moves (charge, warn, shriek) |
| Props | item pictures in the air that pop, drop or grow, then bob or spin | rise |
| Devices | labels, bars, counters, timers, verdict | ruler, sphere, dial, boss bar, glow |
| Cameras | fixed; moving cameras with `keys`; `frame` cameras that follow a player, mob or point (full, medium, close, wide); named moves; first person | a frame camera does not notice walls |

Export is 1080x1920, 30 pictures a second, or `"fps": 60` for one camera. The set stands on a flat world, or on real terrain with `"stage": {"type": "natural"}`, the Nether and the End included. One real player, no if/else in a plan. A new skin restarts the game.

## Good to know

- The log (`log.json`) gives positions and values tick by tick (20 a second). It is the proof for a fact.
- Two runs of one plan do not start on the same frame: expect 1 to 2 frames between their films.
- A recording is kept. Changing only cameras renders it again without playing.
