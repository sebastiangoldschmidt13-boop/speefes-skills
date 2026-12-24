---
name: bfs-show-gate
description: "The final gate before a Blender Studio film or shot is shown: reel coverage and frames, the standards gate on every take and on the film, cast, face, hair and material checks, with every failed, not run and accepted item listed. Use when about to show any finished video to the user, or when they ask for a guardrail over all tools."
---

# Blender Studio: the gate before anything is shown

Run from `<blender-studio>`. Blender headless only.

## Steps

1. `python -m bfs.showgate check --reel <reel.json> --video renders\<film>.mp4 --reference <ref> --cuts <first frames> --cast <names> --accepted <json> --out renders\_checks\<new>`.
2. Exit 0 finished by the tools, 1 failed, 3 not finished (something not run).
3. Fix failed items in new versions. Send the film only with the gate's list of failed, not run and accepted items.
4. Verdicts by eye still come from `bfs.verify` packs and the owner.

## Limits

- Taste, sound by ear and publishing are the owner's; a skipped check is listed as not run.
