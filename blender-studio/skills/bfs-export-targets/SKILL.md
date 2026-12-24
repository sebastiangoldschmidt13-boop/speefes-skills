---
name: bfs-export-targets
description: "Export a Blender Studio character or prop for Unity, Roblox, Minecraft, film or YouTube: the target rules (format, scale, triangle budget), the local export with its report, and the checks. Use when an asset must leave Blender for a game engine or a video, or when a target's numbers are needed."
---

# Export targets

Every export is local. Nothing is uploaded to Roblox, Unity, Minecraft or YouTube; an upload needs the owner's yes for that file.

## When to use

- A character or prop must go to Unity, Roblox or Minecraft.
- A film or YouTube frame sequence or MP4 is needed from a shot.
- A target's budget or scale is needed for a check.

## Steps

1. Read the target in `data\targets\` (unity, roblox, minecraft, film, youtube, own-game). Each number says whether it is sourced or unverified.
2. Export: `bfs\export.py` runs headless Blender, applies the transforms, checks the triangle count against the budget, sets the scale for the target, and writes the file into `exports\<target>\`. Each export writes an `export_report.json`.
3. Read the report: the triangle count, the bounding box in metres and, for Roblox, in studs, and each check as pass, warn or fail.
4. Re-import checks: a Roblox FBX was re-imported with the same triangle count and heights.

## Rules

- Roblox: 1 stud is 0.28 m. The character must sit near 5 studs tall; the export report shows the height in studs.
- The Roblox budget and the other Roblox numbers come from the vault notes, and are marked unverified where they were not read from Creator Docs.
- No upload happens without the owner's yes, and no upload is made by this skill.

Links: Export targets.
