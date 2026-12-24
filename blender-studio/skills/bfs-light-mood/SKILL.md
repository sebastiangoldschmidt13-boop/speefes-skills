---
name: bfs-light-mood
description: "Light a Blender Studio film for the right mood and style: named moods (moonlit watch, storm charging, wrath, golden triumph, dread, aftermath, dawn calm) that set every lamp, torch, window and the dark together on a time line, with matching electric lightning colours (storm blue, wrath crimson, arcane violet, golden, toxic green, ember), checked on rendered frames for a readable face, contrast and colour cast. Use when the user asks for lighting, a mood, atmosphere, colour of the scene or of the lightning, says it is too dark, too bright or flat, or a story beat should feel different."
---

# Blender Studio: light by mood

Run from `<blender-studio>`. Moods: `data\lighting\moods.json`. Lightning colours: `data\lighting\bolts.json`. Code: `bfs\moodlight.py`.

## Steps

1. `python -m bfs.moodlight list`.
2. Write a line that follows the story, `time:mood[:ease seconds]`, starting at 0:
   `python -m bfs.moodlight apply --take <take.json> --line "0:moonlit-watch,4.4:storm-charge:0.6,7.35:wrath:0.2,10.6:aftermath:0.8,13:torch-triumph:1.2" --out <new take.json>`
   Lamps keep their places and moves; colour, power, torches, windows and the dark change together; each strike, crawl, spark and flash takes the mood's lightning colour from the moment it starts.
3. Build the take, then `python -m bfs.moodlight check --take <new take.json> --report projects\<new>.json --preset final`: one frame per mood is rendered and measured.
4. **Look at those frames.** A passing number does not mean it looks good.

| Mood | Use for | Lightning |
|---|---|---|
| moonlit-watch | quiet, cold waiting | storm blue |
| storm-charge | power rising | storm blue |
| wrath | an angry strike | wrath crimson |
| torch-triumph | victory | golden |
| dread | something wrong | toxic green |
| aftermath | after the blow | ember |
| dawn-calm | relief | golden |

## Beats and one lightning colour

- `--beats "7.4:1.5:0.05:0:0.7,8.9:0.35:0.15:0.36:0.05,9.46:2.2:0.03:0:1.2"` (time:gain:rise:hold:fall) multiplies every lamp, torch and window but the face fill: a flash, a held dim breath before a hit, a surge on it. Without beats a moods-only film is flat.
- `--bolts storm-blue` keeps one lightning colour for the whole film (a remake of a blue reference keeps blue).
- `check --also 110,140` also reads face close-ups (graded, face only).

## What the check measures

The lit part of the face (inside its box) against a range per mood, the face against what is around it, crushed black and blown white shares, and the cast (cool, warm, green).

## Learned

- Torch scales in this hall are small numbers (about 0.05 to 0.25). Values near 1 washed the whole night out.
- A dark fringe needs a face fill lamp, or the face disappears in blue light.
- Every mood sets every lamp: a lamp left out would keep the previous mood.

## Limits

The check reads the graded picture. A bowed head under a white hat can fail "stands out" although the face reads: look. Values are for the film hall and its five lamp names (moon, key, rim, rim2, eyes). `dread`, `dawn-calm` and the violet style have not been rendered. The owner judges the look.
