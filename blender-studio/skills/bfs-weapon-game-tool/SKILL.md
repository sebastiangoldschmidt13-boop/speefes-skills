---
name: bfs-weapon-game-tool
description: "Make a Blender weapon work as a Roblox Tool: export FX_ marker parts with the GLB, generate the server Script (marker-read grip, welds, optional Motor6D jaw, neon eyes, lights, embers, swing trail, default slash, server hits once per humanoid per swing with a team check) and the setup steps. Use when the user says rig it so I can use it as a tool, a weapon in a game, make it swingable, or wants a sword, axe or creature weapon to deal damage in Roblox."
---

# Blender Studio: weapon as a Roblox game Tool

Run from `<blender-studio>`. Generator: `projects\_wpncommon\wpn_tool_luau.py` with template `wpn_tool.luau.tmpl` (system Python). Tests: `python -m unittest test_wpn_tool_luau` from `projects\_wpncommon` (6 pass). Worked example: CJAW Cinderjaw v07 (`projects\CJAW\export\CJAW_Roblox_v07`). For the grip numbers and hold checks (handle too thick, item too long, two-hand span) use `roblox-grip-craft`; this skill does not redo that.

## Steps
1. **Config:** name, `hit_parts` (the mesh parts that deal damage), `features` (`jaw`, `eyes`, `glowlight`, `eyelights`, `embers`, `trail`), `parts` (skull, jaw, jaw_teeth, eyes when those features are on), damage, cooldown, hit window.
2. **Markers:** `wpn_tool_luau.required_markers(cfg)` lists the `FX_` names. In the build script make each one a 0.04 box at its point (`wpn_blender.box_object`) and export them in the static GLB only, with a part named `Handle`. Points: `grip` where the hand holds, `socket` further up the haft, `mouth` on the striking side; hinge ends 0.3 studs either side of the jaw hinge.
3. **Script:** `python projects\_wpncommon\wpn_tool_luau.py <cfg.json> <out>.server.luau` (refuses to overwrite).
4. **Checks before handing over:** `glb_report.py` on the GLB (20,000 per mesh), marker names in the GLB equal `required_markers`, and the README's Tool steps (import, put every part plus Handle and the FX_ parts in a Tool in StarterPack, the Script inside, play; tune `GRIP_TWEAK`, flip `JAW_OPEN_DEG` if the jaw opens upward).

## What the script does (so it can be explained)
- Reads markers relative to the Handle, then deletes them: no guess about the importer's axes.
- `Tool.Grip = CFrame.fromMatrix(grip, haft x -strike, haft, -strike) * GRIP_TWEAK` (Tool.Grip lives in Handle space).
- Welds every part to the Handle except the jaw; the jaw turns on a Motor6D about the hinge axis.
- SurfaceAppearance EmissiveStrength and EmissiveTint are set by script; EmissiveMaskContent cannot be (PluginSecurity), so the glow map must come in through the importer.
- Swing: a `toolanim` StringValue "Slash" plays Roblox's default slash; hits are `workspace:GetPartsInPart` on the hit parts during the hit window, once per humanoid per swing, never the owner, never a teammate.

## Limits (say them)
- Not tested in Roblox Studio. No Luau checker is installed here; syntax is checked by block balance in the tests, and the CJAW config reproduces the delivered v07 script line for line apart from its title.
- Any Studio import, and running `roblox-mesh-check` first, needs the owner's yes.
