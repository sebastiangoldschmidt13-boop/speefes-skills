# Measured style of the 12 reference thumbnails

Twelve Minecraft thumbnails the owner chose. No picture or crop of them is in this skill. Measured 2026-12-23. `style.json` holds the same numbers for `compare MINE style`.

## Measured

| Measure | Lowest | Middle | Highest |
|---|---|---|---|
| brightness | 20% | 38% | 65% |
| contrast | 17% | 21% | 28% |
| colour saturation | 32% | 58% | 76% |
| subject area in the frame | 8% | 16% | 35% |
| subject distance from the middle (left or right) | 1% | 24% | 32% |
| subject middle, from the top | 40% | 54% | 59% |
| subject brighter than background by | -33% | -6% | 38% |
| corner darkening (minus: corners brighter) | -30% | 22% | 66% |
| bright share of the subject edge | 0% | 17% | 44% |
| readability at 168 px (0 to 100) | 53 | 77.5 | 86 |

## What they share

Measured from the pixels and the judged subject box:

- 11 of 12: saturation at least 45%
- 7 of 12: subject centre left of the middle
- 2 of 12: subject centre right of the middle

Judged by looking:

- 10 of 12: edge or rim light noted by the reviewer
- 6 of 12: subject seen from behind
- 2 of 12: has large text
- 9 of 12: judged mostly composite

## Picture types

Names as in mc_thumb.py. Figure height was judged by eye, as a share of the frame height.

| Type | Pictures | What it shows | Own figure height |
|---|---|---|---|
| overlook | 2 | back view on a ledge or block, wide world below | 60% to 78% |
| item | 2 | split picture: figure and one large thing | 86% to 96% |
| arena | 1 | back view, crowd inside walls, golden sky | 72% |
| chase | 2 | scared figure in front, a monster behind | 91% to 98% |
| army | 1 | one figure on a cliff, ordered army, bright city behind | 85% |
| cave | 1 | figure on a floating block seen from above, glowing hollow | 55% |
| deep | 1 | seen from high above: small boat over a giant eye | 24% |
| duo | 1 | two figures from behind facing an army, storm | 83% |
| space | 1 | small figure, giant light in the sky, short words | 52% |

## How to use it

- The ranges are wide. Read the gap from the middle value, not only whether you are inside.
- What they share: one big clear subject, one background idea, strong colour, a lit edge on the figure, rarely more than a few words, calm bottom right corner.
- Saturation and contrast here are measured shares. They are not the grade values of a plan file.

## Limits

- 12 pictures, 313 to 753 px wide. They describe these pictures, not every good thumbnail.
- 10 of them still carried a player label (duration or episode count) when measured, so colour and edge numbers include it. New runs paint the label over first.
- In two pictures (a monster, a giant eye) the subject numbers sit on the creature or the eye, not on the own figure.
- Views and click rates are not known. Nothing here proves that a number brings clicks.
