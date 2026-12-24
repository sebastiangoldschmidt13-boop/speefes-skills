---
name: bfs-shot-diff
description: "Rank every shot of a film (its rendered take frames, or the finished film file with --film) by how far it is from the reference video, with the reason in plain words (layout, brightness, colour, movement rhythm, amount and place of movement, frames not rendered). Use when the user says which shot is worst, what still differs from the reference, what to fix next, compare the whole film to the reference, or before choosing the next shot to work on."
---

# Blender Studio: rank the shots against the reference

Run from `<blender-studio>`. Tool: `bfs\shotdiff.py` (pure numpy, no Blender; about 5 seconds for the film).

```
python -m bfs.shotdiff --reference <video> --segments <segments.json> [--film <our film.mp4>] [--step 2] [--shots 14,15] [--top 12]
python -m bfs.sidebyside --reference <video> --segments <segments.json> --first N --last M --out renders\_checks\<new>.jpg
```

One line for each segment of the film, worst first: the score (0 alike, 1 far apart), a verdict (close below 0.40,
differs, far from 0.70), the reasons in plain words and the film frames. The last line prints the `bfs.sidebyside`
command for the worst one. The full result (every gap per shot and the worst frame) is saved in
`projects\_logs\shotdiff\`.

What it compares, per segment, on the same film frame numbers (96 px wide, every second frame):

| Gap | Means |
|---|---|
| layout | the light and dark areas (16 x 9 blocks) sit in other places |
| brightness, colour | the shot is brighter, darker or tinted differently |
| motion curve | the movement does not rise and fall at the same moments (smoothed, a shift of two frames allowed) |
| motion amount | a lot more or less movement than in the reference |
| subject | the movement happens in another part of the picture |
| missing | frames of the segment are not rendered: counted, never filled in |

Score: half the weighted average of the gaps, half the worst single gap, so one clear difference is not diluted.

**Calibration** (the reference shifted against itself, 33 segments): one frame off scores about 0.35, three frames
about 0.66, six frames about 0.78. The tolerances are starting values; they have not been tuned on our own renders. The
tool finds where to look first. It cannot say what is wrong: look at the sheet, then fix one shot at a time.

**Which pictures are ours.** Without `--film` they are the rendered take frames: before the grade and the edit effects (scanlines, flashes, fades), so a graded shot can look further away than it is. With `--film` they come from the finished film file, which is what the owner watches. Use `--film` to judge the film.

First runs (2026-12-01, film v019 and file REMS_remake_v008.mp4): both rankings put shots 37 (frames 707-730), 17, 36, 33, 9, 10, 12 near the top and the throw (shot 30), 19 and 23 closest. A side by side sheet of frames 288-336 confirms shots 9 to 12 differ in framing and subject (the reference shows a close-up of a yellow-faced player and a grey security view from another angle; ours shows the hero in his hat and a different composition), not only in grade. The ranking says where to look; for the other shots the cause was not looked at.

Not covered: shape of the characters, text, sound. A segment with several shots (1-4, 5-6) is one row.
