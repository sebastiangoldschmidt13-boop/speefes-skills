---
name: bfs-shot-status
description: "List every segment of a film with what exists on disk and what is next: take and version, scene built, frames rendered, the newest clip-check report, the standards gate result, the shot-diff score and the next thing to do. Use when the user asks what is done, what is left, which shots are not checked, where things stand, or before choosing what to work on next. It only reads files."
---

# Blender Studio: the status board of a film

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.shotstatus --segments <segments.json> [--shots 14,15] [--diff <shotdiff json>] [--reports <gate folder>]
```

One line per segment of the film: shots, film frames, take and version, scene built (yes, NO or ?), frames rendered (final or check) out of the frames the segment uses, the newest clip-check report for that take (exit code and faults), the shot-diff score if `--diff` is given (from `bfs.shotdiff`), the standards gate result if `--reports` is given (the folder `bfs.shotloop check-takes` wrote), and the next things to do. The result is written to `projects\_logs\status\`.

- Nothing is run and nothing is changed: it only reads files.
- A fact it could not find is `?` and counts as a thing to do (`not clip-checked`), never as good.
- The clip report is found by the take's version number in `projects/<CODE>/check/clip_v<NNN>*.json`; the newest file wins.
- Frames older than the scene file are counted (`stale`): the scene was rebuilt after they were rendered, so they may show an earlier version. A flag to look at, not proof.
- A segment note that says NOT READY is repeated as a thing to do.
- Take numbers run across a whole project, so a higher number on disk is NOT a newer version of the same shot; the tool keeps it in the JSON as `newer_in_project` and gives no advice from it.

Related: `bfs.film status <CODE>` (route film-status) reads a project's shots by stage and gate from their own file names; this board reads what one assembled film (segments file) joins, across projects.

Not covered: whether the picture is right (use `bfs.shotdiff` and the side by side sheet), sound, and the show gate.
