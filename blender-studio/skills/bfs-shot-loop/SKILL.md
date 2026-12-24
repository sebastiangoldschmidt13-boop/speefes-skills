---
name: bfs-shot-loop
description: "The whole loop for matching a reference shot by shot and joining the film, with commands for what is missing, the cuts, the checks per take, what failed, swapping a take and making the next film version with its phone copy. Use when the user says match the reference, fix this shot, rebuild the film, make the next version, check every take, or asks how the whole pipeline goes."
---

# Blender Studio: the shot loop: from reference to a finished film

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.sidebyside --reference <video> --segments <segments.json> --first 355 --last 383 --out renders\_checks\<new>.jpg
python -m bfs.measure parts --take <take.json> --frame 3
python -m bfs.shotloop render-missing --segments <segments.json> [--shots 14,15]
python -m bfs.shotloop swap  --segments <segments.json> --shot 14 --take <take.json> --out projects\<CODE>\segments_new.json
python -m bfs.shotloop check-takes --segments <segments.json> --out projects\<CODE>\check\takes_NNN [--accepted <file>]
python -m bfs.shotloop failures --segments <segments.json> --reports projects\<CODE>\check\takes_NNN
python -m bfs.shotloop film --segments <segments.json> --frames 740 --black 731:740 --audio <wav> --edit <edit.json> --name REMS_remake --phone
python -m bfs.tidy plan ... / apply --plan <plan> --yes
```

The loop, one flagged shot at a time:
0. **Rank** the whole film against the reference (`python -m bfs.shotdiff --reference <video> --segments <segments.json>`, skill bfs-shot-diff) to see which shot to take next.
1. **Read** the reference every second frame beside ours (`bfs.sidebyside`). Write a beat table (frame, each body, hands, head, prop, camera, light) to a file in the project.
2. **Measure** the other body and the camera's view (`bfs.measure`) before placing a hand, a mark or a foot. Never guess heights.
3. **Build** the set and take from a script that writes new versions (see projects/REMS/scripts/choke_*.py); two actors: skill bfs-two-actors; throws: bfs-throw.
4. **Check**: `bfs.clipcheck`, `bfs.animguard`, `bfs.standard`. Fix what the camera sees first; say which overlaps stay and why.
5. **Compare** every frame of the span (`bfs.sidebyside`), then `render-missing` for final frames (about 3.5 s a frame).
6. **Join**: `swap` the take into a new segments file, then `film`. Look at full-size frames of every changed shot before sending.
7. **Tidy**: `bfs.tidy` frees reel pieces and replaced films once the film is sent.

Lessons: a take rebuilt from its file loses a scene repaired with `bfs.animguard fix`; blocky arms are short, so a hold from
behind overlaps the heads; waves faster than about 0.6 radians a frame read as shaking; the gate and the review must be run
before calling a film finished.
