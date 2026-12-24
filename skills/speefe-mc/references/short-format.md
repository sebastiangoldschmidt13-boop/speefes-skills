# Script format for explainer.py

One JSON file holds the words, the facts and the pictures. Times come from the voice, so nothing in it is a second count except small delays.

## Top level

| Field | Meaning | Default |
|---|---|---|
| `title`, `version` | name of the Short, game version the facts are for | version is needed |
| `voice` | folder with `01.wav`, `02.wav` ... or one WAV (16 bit) | estimated times |
| `tail` | seconds after the last word | .5 |
| `accent` | colour of the key word and the card text | `#ffd83d` |
| `caption_y` | height of the captions, 0 top to 1 bottom | .66 |
| `facts` | name to `{"claim", "source", "proof"}` | {} |
| `players` | as in block_film.py, with a start `at`, `yaw`, `pose` instead of keys | [] |
| `sets`, `sky`, `clouds`, `sun`, `fog`, `exposure`, `samples`, `packs`, `jar` | passed on to block_film.py | see `block-world-song-film/references/plan-format.md` |

`proof` is `game` (you saw it happen), `game files` (read from the owner's jar) or anything else, which gives a WARN.

## lines

| Field | Meaning |
|---|---|
| `say` | the spoken words, one sentence |
| `key` | word or words of `say` that get the accent colour |
| `fact` | name of the fact behind the line. Needed for numbers and words such as never, every, only |
| `opinion` | true: the line claims nothing that can be checked |
| `shot` | `who` (a player) or `at` [x, y, z]; `size` close, medium, wide, huge; `side` and `height` in degrees; `move` push, pull, orbit, hold; `cut` false stops the second view of a long line; `turn` sets how far the second view goes round |
| `act` | per player: `pose`, `at`, `yaw`, and for a walk `to`, `take` (seconds), `then` (pose after it), `then_yaw` |
| `drops` | items that pop up: `texture` (`item/diamond`), `at`, `count`, `spread`, `size` in blocks, `after` |
| `card` | small box at the top: `text`, `icon` (a texture), `after` |

`side` 0 looks from the south (positive z), 90 from the east (positive x). `yaw` 0 faces south, 90 east.
