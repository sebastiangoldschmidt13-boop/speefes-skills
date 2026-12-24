# Apps, mods and shader: what does what

None of these is part of the skill. Read the licence of each one yourself before you use it, they change.

## Needed

| Name | Job here | Licence, as written by its maker |
|---|---|---|
| Blender 5 | renders background and figure layers (Cycles) | GNU GPL |
| Python with Pillow, NumPy, opencv-python | layers, words, PNG, JPG, PSD writer, blur, glow, edges | MIT-CMU; BSD-3-Clause and others; Apache 2.0 |
| Minecraft Java Edition | block, item, armour and mob models and textures, read at run time from your own installed game | Mojang's own terms. Textures are never copied into the skill. |

## Optional: the last step in image software

| Name | Job here | Licence, as written by its maker |
|---|---|---|
| EffectCraft (ArtCraft Team) | `tools/finish_app.py` drives it without a window: dodge and burn, levels, colour balance, glow, sharpening. Set `EFFECTCRAFT_CLI` if it is not found | MIT or Apache 2.0; name and logo are trademarks |
| Krita | `tools/finish_krita.py` is prepared for it and has not been run | GNU GPL v3 |
| Any editor that opens PSD | hand work on the layers | its own terms |

A PSD cannot carry EffectCraft's adjustment layers: `thumbnail-app.psd` holds the picture layers, the dodge and burn layer and the finished look as the top layer.

## Optional: the real game as background

| Name | Job | Where | Licence |
|---|---|---|---|
| Scene Engine by Tenax | builds a world from commands and films fixed cameras | https://github.com/tenaxtime/claude-mc-shorts | own terms: free to use and change for your own videos; no selling; no copy anywhere but GitHub |
| Iris | loads shader packs | https://github.com/IrisShaders/Iris | LGPL-3.0-only |
| Sodium | faster drawing, needed by Iris | https://github.com/CaffeineMC/sodium | PolyForm Shield 1.0.0 |
| Flashback | records and exports frames | https://github.com/Moulberry/Flashback | see its LICENSE.md |
| Complementary Reimagined | the shader look | Complementary Development | Complementary License Agreement: footage may be used in videos, no passing on or changing the pack, no use of such footage to train AI |
| ffmpeg | takes one frame from a game clip | https://ffmpeg.org | LGPL or GPL, by build |

No picture or video model at any step: placed, lit and rendered only.
