# How strong Roblox Shorts are filmed and cut

Measured in nine films, first to last second. Take the devices, never anybody's character, words, maps or jokes. Shares are of the 1080x1920 picture. Field names are in `scene-plan.md` and in `cut-format.md` of `video-style-studio`.

## Four looks. Pick one per film

| Look | For | Cuts | Picture |
|---|---|---|---|
| Ladder | limits, levels, tests | every 1.0 to 1.5 s | far side view with the number, then behind the player doing it, then side view as proof |
| Show a thing | an item, a tool, a trap | every 1.5 to 2.4 s | presenter close, thing big and turning, card with its name, back to the presenter |
| Data stage | developer lessons, numbers | 11 cuts in 171 s, but something new every 1 to 3 s | one stage, camera nearly still, props and panels come and go |
| Story | what happened, why | every 1.8 s | a real place for every beat: office, class room, street, over the shoulder at the PC |

A fifth one has its own tool: the desk film, at the end of this page.

## Camera

| Move | Numbers | Field |
|---|---|---|
| Behind the player | game camera, player in the middle, 55 to 70 % down, swings up to 90 degrees a second round the thing | `chase` with `orbit` |
| Far side view | long lens (`fov` 25 to 32), thing 15 to 40 % wide on a thin line of ground, empty sky | `frame` `size` wide, `angle` 90 |
| Closing in | thing from 20 to 40 % of the width in 1.2 s | `size` [wide, full], `take` 1.2 |
| Fast pull back | close to medium in 0.25 to 0.35 s, first frame of the film | `snap`, shot `open` |
| Slow push | all the time a person talks | `drift` 0.05 to 0.08 |
| Punch in | 1.6 times in 0.13 to 0.2 s on the key word, held 0.6 to 1 s | shot `crop` on a new cut, or `punch` |
| Through the eyes | when the viewer should do it | `eyes` |
| Over the shoulder | at a desk, a door, a screen: the person looks at the thing (`lookup` with `to`) | `keys` behind the shoulder, or `chase` with a small `back` and `side` |

Never the same size and angle twice in a row. One set-up at most 4 s, except on a data stage.

## Movement

- Something moves in frame 0: the wall shoots up in 0.25 s, the presenter drops in, a card flies in blurred.
- The presenter never stands dead: `explain` or `talk` while talking, one clear pose on the key word (`shrug`, `cross`, `facepalm`, `shock`, `lookup`, with a real avatar also `reveal`, `disagree`, `celebrate`), back after 1 s. A line without a prop: walk to the other side of the stage.
- Dead still for 1 to 1.5 s only as a joke.
- Things arrive one by one, 0.13 to 0.2 s apart, each on its word.
- A changed prop or costume hides behind a cut, a flash or a glitch.

## Stage

- Plain floor, plain sky, one thing with detail. Horizon in the middle. People at 60 to 80 % of the height, numbers and panels at 10 to 50 %.
- Make a measure countable: black and white stripes, one per unit (`ladder`).
- Number over the thing: 3 to 5 % of the height, green, yellow, orange, red as it gets harder.
- An idea becomes a thing: a number is a `crowd` where most walk off, a rule is a `door` that turns from red to green, a choice is two `podium`s, a reward is a `chest`, proof is a real page on a `screen`.
- `mood`: day for tests, night or storm for the problem, back to day for the answer. Not more than two changes.

## On top of the picture

| Device | Numbers | Field |
|---|---|---|
| Item card | flies in tilted, over its size at 0.13 s, rests at 0.45 s over the head, 34 to 50 % wide | `image` with `frame` card, `enter` drop |
| Lower half panel | rises in 0.2 to 0.4 s, covers half, stays 1 to 1.4 s | `panel` |
| Arrow | red, 15 % wide, flies in, nudges, gone after a second | `point` |
| No-sign, ring | 20 to 50 % wide, one at a time | `forbid`, `ringmark` |
| Big number | counts for about 1 s, then holds 0.6 s | `count` |
| Where are we | row of small pills at the top, the current one lit | `steps` |
| A hint that stays | small pill in a corner | `pill` |
| Real page | browser frame, one line marked, one short takeaway under it | `image` with `frame` browser, `note` |
| Wide clip | full width over its own blurred copy | shot `blurfill` |

Own captures only: your Studio, your editor, your notes, the page you quote. No thumbnails, memes, logos or clips of others.

## Effects

- White flash on the turn, gone in 0.35 s. `glitch` at most twice a film.
- Dissolve 0.1 to 0.2 s between two states from the same spot.
- `boom`, `ring`, `sparks` on the one hit that decides, `aura` for the best level, `beam` for the find.
- Dark around the subject (`spot`) for 1.5 s when a detail matters.
- One big effect per film. Three flashes a second at most, for people who react to flashing.

## Captions

One line, 1 to 4 words, always at the same height (35, 62 or 66 %), 3 to 4 % high, thick dark edge, grows in 0.1 s. At most one word in capitals or colour per sentence. A data stage has key words only: 1 to 3 words at 16 %.

## Sound

About 90 small sounds a minute in the densest film: pop when a word or thing appears, whoosh when something flies, ding when a number is right, hit on the punch. Quiet, under the voice. No music in the short ones.

## End

Stop on the last step, a dare or a question. No summary, no black, no outro. "Follow" at most as a small word over the last second and a half while the action goes on.

## Desk film

One stage that fills up. For lists, comparisons and countdowns. `tools/desk_film.py` builds it from a form, steps in `SKILL.md`. The devices come from films of one account (numbers and limits in `what-gets-views.md`), the staging is our own.

| Mechanism | Why | What the tool does |
|---|---|---|
| One stage that fills up | one sees how far the list is | each point has its own stand behind the desk. Its things stay to the end, only its signs go with the line. A second acted line of the same point takes the place of the first |
| Two results at once | the hook is proved before it is explained | line 1 is acted out: `compare` has the bad thing left, the good one right, and players run over |
| A beginner makes the mistake, the presenter helps | nobody has to feel meant | a noob with a helmet stands beside the desk and reacts. In `pile`, `break` and `build` another one stands on the stand. The presenter speaks from the desk |
| The source on the laptop | proof instead of claim | `laptop`: the camera looks at the screen, the exact sentence is there and gets a yellow mark |
| What one types | can be copied | `type`: the line writes itself in 0.5 to 1.5 s, with key sounds |
| One sentence "so do this" after each point | the point can be used | you write it, as the last line of the point |
| Only key words are big | one reads while listening | graphic `big`, the last word that carries something in colour, small captions below |
| A row of chapters at the top | where are we | graphic `chapters`, the current point open with its name |
| Recap out of the film | one remembers pictures, not words | graphic `recap`: the best picture of each point comes up when its name is said and flies into a row |
| Game signs instead of a title | everybody knows them | `break` and `pile`: `hud_health`, the hearts fall at the hit. `build` and `chest`: `hud_toast` "Unlocked" when it works, only if it can stay a second. Never beside a big title |
| A drawn change of picture opens each point | one feels: next one | two kinds a film, three at most: studs, a push, a page. On a cut that has no whip |
| Player, cat and robot react in turns | not the same face in every film | three a film: at the turn, at the best tip, at the question |
| A question or a dare at the end | somebody answers | the camera pulls back over all stands, a crowd cheers, the question is the last line |

| Camera | When |
|---|---|
| wide, near, wide | an acted line of `compare`, `gate`, `swap`, `build`, `chest`. The others stay wide: they need the room. |
| middle, close, both people | the presenter speaks. The order changes from line to line |
| the laptop from the front | `laptop`, `type` |
| fast pull back | the last line, one shot |

Every camera moves slowly all the time. Cuts lie on a word, about every 1.9 s. Light is `vivid` with the sun in front, the floor has the light colour of the look.

This form has a recap and the short films above have none: a list is worth repeating, a test is not. Keep the recap to one sentence with the names.

## Test film

Two runners, the same distance, 2 to 4 courses, real times. `tools/race_film.py` builds it from a form (`examples/race.form.json`, its numbers are made up). Measure first, with a test script in play mode: `race_film.py rounds RESULT.json flat ramp water` turns what it returned into the `rounds` of the form. Then `check`, `cut`, the voice, `build`, as in the desk film.

| Mechanism | What the tool does |
|---|---|
| The film opens in the middle of a race | the round with the biggest difference, both already running, names over them. A second picture after 0.6 to 1.25 s: one runner close |
| It can answer a viewer | `comment` in the form: the words, never the name. A `comment_card` lies over the upper third for the first 2 to 3 seconds and the runners stay below it. Without that graphic in the editor the title stands there |
| They run as measured | way and height every 0.1 s, the jumps as Roblox flies them. Who got stuck runs against the wall |
| A race keeps its real length | the winner comes in just after the cut to the result line. When the words before are shorter than the race, the clock starts later in the race, it never runs faster |
| Each round has its own strip | `flat`, `ice`, `ramp`, `stairs`, `blocks`, `water`. A new course is one line in `COURSES`: ground, height, parts |
| Start, clock, result | 3, 2, 1 when there is time, else only GO, or the race is already on. `hud_timer`, then a `board` with both times. Up to 0.05 s apart is a tie |
| Reactions | the winner cheers, the other one shrugs, at a tie they look at each other |
| Question at the end | both on their steps, the one with more rounds higher, a few fans behind |

| Camera | When |
|---|---|
| line, near | before the start |
| chase, side, front, near | during the race, never the same twice in a row |
| low at the finish | the result line |
| near, both, over, from the side at the wall | after it |

The tool tries every side for each picture and takes the nearest one in which nobody is hidden. Say only what was measured: the course, the body, the distance. "Why" only when the path shows it.
