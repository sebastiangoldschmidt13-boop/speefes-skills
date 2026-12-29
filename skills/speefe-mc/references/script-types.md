# Thirteen kinds of script

Tool: `python tools/script_types.py list | show TYPE | pick DAILY_FOLDER | new TYPE CUT.json | check CUT.json`. The kinds are in `script-types.json`.

## Where they come from

The owner's wish (2026-12-25): more kinds of scripts, made like one big account makes them. Studied: 60 videos by their numbers, 29 by picture and sound, 25 by what is said. Shapes and habits only. Nothing of theirs is copied: no sentence, set, skin, mod, figure or title, and no "dap", moonwalk or snow angel films from us.

| Seen in their films | Value | What we do |
|---|---|---|
| Words, voiced films | 95 to 200, 3.7 to 4.4 a second | ours had about 62. Now 60 to 130 by kind |
| First line | 5 to 16 words: what I did and what is wrong with it ("might have to delete it", "can get you banned") | the hook holds the thing AND the trouble |
| Second line | in 12 of 25 films it starts with "You see": the reason, told like to a friend | one line of why, in our own words |
| The turn ("but", "however", "problem") | at 14 to 37 % of the script in most | `check` looks for it |
| End with an open design question | middle 2.3 comments per 1,000 views, others 1.3 (8 against 17 films) | ask about the thing itself, with two real answers |
| Ladder with thresholds, no question | their best film by far (544,000) has it, in 24 s | the last picture is the biggest one |
| Two places | a plain lawn from the side to explain, a beautiful world for the use | plan both sets |
| On screen | item in a slot when it is named, crossed out when useless, tooltip for a power, bracket for a distance, number that shrinks, one line marked yellow in a source | graphics `item`, `versus`, `tooltip`, `ruler`, `timer`, `note`, `level` |
| Hits | charge, silence, white frame, wide picture. The colour goes out only at the last one | `impact`, `hush`, `gray` |

Small numbers from one account on one day, with luck in them. A hint where to start, no promise.

## How to choose

1. `pick` ranks them: start weight, what we made last, own numbers from three films on, real wishes of viewers.
2. Never the same kind twice in a row, never the same last words as one of the last six films. The gate stops it.
3. Take the kind that fits the idea. A fact about the normal game: detective, wrong-belief, cheap-saves-big, ugly-bug. An own change: power-ladder, too-strong, what-if, how-big, companion, real-life-move.

## How to write it

1. `new TYPE cut.json`: every line has its job (`_job`) and a rough number of words. The fields with `_` are notes for you, the tools skip them.
2. Fill the shapes with OUR thing. A shape is a skeleton: change the words so that two films of a kind never sound alike.
3. Somebody wants something, loses it or does something stupid. "I" and "you" in most lines.
4. One picture per line that shows exactly this. No picture for it: cut the line.
5. Say only what the game measured. An own change is called one: "I added", never "the game has".
6. `script_types.py check`, then `voice_cut.py text`: 0 FAIL in both. Then read it aloud once: would a friend say it?
7. Hits: impact frames only where something really breaks, at most two, not in two films in a row.
