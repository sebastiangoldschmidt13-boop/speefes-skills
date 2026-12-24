---
name: bfs-auto-tune
description: "Run a closed loop that renders a scene, scores it against a reference, takes the worst check that a knob affects, moves that knob the right way and keeps the move only if the score rose. Use when you need to tune sky strength, haze density, ground brightness, exposure or any command-line number of a build script against a reference picture without doing each render by hand."
---

# Blender Studio: a render, measure and adjust loop for global scene knobs

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.autotune SPEC.json
```

The spec names the reference, an optional regions file, a NEW workdir, the render command with `{knob}` placeholders (and `{png}`, `{scene}`, `{graded}`), an optional grade command, and the knobs: name, lo, hi, start, log (true for numbers that act by ratio), and `affects`: a list of (check name or prefix, sign). Sign +1 means a bigger knob value raises that check's measured number (a brighter band), -1 lowers it. Example: `projects/FRST` runs used `renders/_tune_spec_frst_02.json` (sky, haze, ground gain, bark) with checks like `band_luma_0` and `region:right_slope`.

The loop: measure, take the worst check some knob affects, move that knob a step in log or linear space against the error, render, keep if the score rose, otherwise put it back and halve that knob's step. It stops at the target, when the render budget is spent, or when nothing is left to try. Every trial is a new file in the workdir with a `trials.jsonl` log and a `best.json`; it never edits the scene or the script, and refuses a workdir that already has trials.

What it is good for: bands and exposure. What it is not: a way to get detail, shape or composition right. In FRST it lifted the score about one point in 12 renders because the remaining gaps were structure (tree crowns shading the slope, a dense brush pile casting a shadow over the track), which no global knob moves. When a run stalls, read `trials.jsonl`: knobs that changed the score little tell you the gap is in the scene, so look at `bfs.diffmap` and change geometry. The loop improves numbers, not looks; look at the result.
