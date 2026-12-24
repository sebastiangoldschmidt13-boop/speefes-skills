# Story style

A Short about one own change to the game that gets out of hand. You add one small thing with a datapack or mod, film what it really does, and tell it like a story. For a fact, tip or myth use the explainer style (`../video-style-studio/references/explainer-method.md`). Both use the same tools: `mc_scene.py` films, `voice_cut.py` cuts.

| | Explainer | Story |
|---|---|---|
| Promise | you learn one true thing | you see what happens to me |
| Proof | the game's log against a control | the log shows that the change really works |
| Length | 20 to 60 s | 24 to 45 s |
| Picture | sets, labels, counters | dark room with the owner's skin, evidence cards, levels, one big break |
| End | a tip or a joke | a choice for the viewer |

## Script, in this order

1. **Damage first.** First sentence: what I did and what it cost me. The first picture is the biggest moment of the film.
2. **Why.** One true fact about the normal game that makes the change funny.
3. **The rule**, short enough to repeat to a friend: "Sneak to hold it in, let go to sneeze."
4. **Ladder.** The same thing three or four times, each time bigger, with a number that counts up. The first step is a let-down on purpose.
5. **It bites back.** A normal habit of every player sets it off at the worst time.
6. **Top of the ladder** hits something the player cares about.
7. **A choice**, not "comment below": two answers that both make sense.

3.3 to 3.9 words a second, a cut every 1.2 to 1.6 seconds, no sentence over 14 words. Do not invent time ("I spent 40 hours") or people ("a viewer asked me"): `voice_cut.py text` stops at lengths of time without a fact. If a viewer really asked, show the real comment with the name covered.

## Fields in CUT.json, on top of `../video-style-studio/references/cut-format.md`

| Field | Meaning |
|---|---|
| `host` | `{"skin": PNG, "slim": true, "owner": "own skin", "acts": [...]}`. Only the owner's skin, or one they may use: say which in `owner` |
| act | `{"at": words, "do": gesture, "size": "half", "x": 0.5, "turn": 0, "until": words}` |
| gestures | stand, talk, open, point_up, point_side, point_you, think, facepalm, shrug, crossed, cheer, shock, sad, look_left, look_right, back, walk, type, present |
| `size` | head, half, full, small |
| shot `"clip": "room"` | dark room with drifting lights for the host, `tint` [r, g, b] |
| shot `impact` | seconds after the cut: two to three drawn frames on a hit. `look`: gold, ice, lime, mono. At most one a second, four in a film |
| shot `freeze` | second at which the picture stops with a pause sign |
| shot `slide` | `up` or `down`: the new picture pushes the old one away |
| shot `dim`, `fringe` | darker 0 to 1; colour edges that fade |
| graphic `label` | small plate: `LEVEL 3`, a version |
| graphic `inset` | a card with a picture: `clip` and `from`, or `file`; `crop` [x0, y0, x1, y1] as shares |
| graphic `no` | red forbidden sign |

Rules for the look: the host never stands on game pictures where the player is seen too. One card at a time. Words, host and card must not cover each other: open `OUT_cuts.jpg`.

## Order of work

1. Idea: `references/why-it-spreads.md`, five ideas, the owner picks.
2. The change itself: `references/add-to-the-game.md`. Test it in a bare lab scene before any film.
3. Script and `text`, voice, then `words` to know the length of each shot.
4. One scene plan for the whole film: the same place, rebuilt between the steps, so all light fits. A close camera on the face, one from the side, one over the shoulder per step.
5. Preview, open every sheet, export once, cut, `smooth`, look at every cut.

Complete example: `examples/hold-it-in/`.
