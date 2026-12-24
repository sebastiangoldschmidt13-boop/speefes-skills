# Add one own thing to the game

`tools/mc_pack.py` turns a folder with commands into a small Fabric mod. No Java, no Gradle.

1. Folder: `pack.json` (`id`, `name`, `version`, `about`, `author`), `data/<id>/function/*.mcfunction`, `data/minecraft/tags/function/tick.json` and `load.json`. Copy `examples/hold-it-in`.
2. `python tools/mc_pack.py check FOLDER`, then `build FOLDER OUT.jar`.
3. `install OUT.jar ENGINE` before filming, `remove OUT.jar ENGINE` after it. ENGINE is the folder of the Scene Engine. Never put it into the owner's own game or world without asking.
4. Lab scene: flat ground, one lane per level, a camera from the side, and `tellraw` lines with a word like `LAB` in front of each number. They land in `run/logs/latest.log`.
5. Read the log before you look at pictures. "It looked like it worked" is not proof.

## Faults that cost time

| Seen | Cause |
|---|---|
| Nothing happens, no message in the game | a function did not load. Look in the log for `Failed to load function` |
| `Failed to load function` with a predicate in 26.3 | the key is called `type`, not `condition` |
| The level is one too low | the engine lets go of a key some ticks early: 10 planned were 7 counted. Plan 5 more than the limit |
| A mob is not thrown | it has `NoAI`. Switch it off a moment before: `data merge entity @e[tag=x,limit=1] {NoAI:0b}` |
| A mob walks out of the picture | the other way round: `NoAI:1b` until its moment |
| The player dies in their own blast | `effect give @s resistance 5 4 true` in the function |
| The next step stands in the last crater | rebuild ground and set with `fill` between the steps, film the biggest one last |

Useful pieces of the game: `playsound`, `particle`, `summon tnt {fuse:0s,explosion_power:12.0f}`, `data modify entity Motion`, scoreboards, `predicate` for sneaking, sprinting, jumping, `execute anchored eyes positioned ^ ^ ^3`. For a new item, block or menu the skills `minecraft-datapack` and `minecraft-modding` are the way.
