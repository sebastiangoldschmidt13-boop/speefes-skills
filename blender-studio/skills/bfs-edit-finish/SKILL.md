---
name: bfs-edit-finish
description: "Finish a joined film without changing its frame count: fade in and out, flashes, camera shake on hits, hard impact frames, punch-ins and scan lines, from a bs.edit.v1 list. Use when the user asks for editing, fade in, fade out, impact frames, screen shake, flashes, zoom punch or a finishing pass."
---

# Blender Studio: fades, flashes, shake and impact frames on the cut

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.editfx check --edit projects\<CODE>\edit_vNNN.json --frames 740
python -m bfs.editfx apply --video renders\<film>.mp4 --edit <edit.json> --audio <wav> --out renders\<new>.mp4
```

Tie every effect to a frame where something happens (hit, throw, cut, beat) and to its sound. Impact frames last 1 to 2
frames and are kept for the biggest hits. Effects never replace animation: the hit must read without them. Look at the
frames after applying. Example: projects/REMS/edit_film_v001.json.
