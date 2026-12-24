---
name: bfs-tidy
description: "Plan and delete leftovers of the studio that can be made again: reel pieces, replaced film versions and frame folders of takes that no kept film uses. Use when the disk is full, the user asks to clear or free space, or a film has just been sent."
---

# Blender Studio: free disk space safely

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.tidy plan --keep-segments projects\<CODE>\segments_vNNN.json --names REMS_remake,REMS_clip --codes REMA,REMB,REMC,REMK,REMT --out projects\_logs\tidy_plan_NNN.json
python -m bfs.tidy apply --plan projects\_logs\tidy_plan_NNN.json --yes
```

1. Run `plan` and read the totals by kind. Reel pieces (about 1 GB each film) are the biggest share.
2. Show the owner what goes and that it cannot be undone; run `apply --yes` only on their word to clear space.
3. Frames of takes that a kept segments file uses stay, so the film can be joined again.

Never listed: projects, library, check pictures, films of other names, anything outside `renders\`. A log of what was removed
goes to `projects\_logs\tidy_done_*.json`. Disk space used by other programs or sessions is not touched.
