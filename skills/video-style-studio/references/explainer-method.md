# Method for game explainer Shorts

Used by `speefe-mc` and `speefe-rblx-explainer`. Read the part for the step you are at. Numbers are house values: they are where we start, not laws.

## 1. Topic

A good topic is something a player already wants: get richer, stop dying, win the round, own the rare thing, know the secret. "How X works" is a school lesson. "Why X keeps killing you" is a Short.

Pitch five, one line each: working title, kind, first sentence, who wants it and why. Kinds that carry themselves:

| Kind | Shape |
|---|---|
| Wrong belief | everybody says this, the game does that |
| Ladder | worst way, better way, silly best way |
| Number | the exact point where it flips |
| Trap | what goes wrong, why, the one move that saves you |
| Count | how many, how long, how far, shown and not told |
| With nothing | from an empty start to the thing |

Search first. If a big video tells it the same way, bring another angle or drop it. The owner picks. No script before that.

## 2. Facts

1. List every claim with number, version and source.
2. Prove what the game can show. Build a tiny scene that makes it happen, film the log, read the value.
3. **Always film a control.** The same thing without the trick. Without it you cannot tell a real effect from a broken test. (Our first slime test showed no damage because the recording was an old one. The stone next to it told us.)
4. What the game does not confirm is not said. A wiki alone is a hint: games change.

## 3. Script

- Sentence one is the promise or the shock, 12 words or fewer. No greeting, no "in this video".
- One idea a sentence, up to 16 words. About 3.8 to 4 words a second. The length comes from the kind of script (`speefe-mc/tools/script_types.py show TYPE`): most need 60 to 150 words.
- Written for the ear: numbers as words, no brackets, no colons, no roman numerals, no shortcuts a voice trips over.
- Never "might", "maybe" or "probably". Prove it or cut it.
- Every five or six seconds something new: a turn, a number, a bigger version.
- Two lines never start with the same word. "But", "so" and "now" sparingly.
- The end is the twist, the joke, the question or the way back to line one. Behind it stands at most one short request, 12 words or fewer: like and subscribe on YouTube, like and follow on TikTok and Instagram. `tools/asks.py` holds 33 of them, takes another one for every film and says it over the first picture again, so the end runs into the beginning. Never in the first ten seconds, never in the middle of a proof, no made-up numbers, no promised part two.

Proofread aloud once: would a friend say it like this? Then run the script check. The owner sees the words before anything is filmed.

## 4. Shot list

One row per sentence: words, what is on screen, what has to be built, camera, scene.

- Show the claim, not a mood. "Costs five hearts" is a bar that drops while the player turns red.
- An action in the sentence is an action in the picture, at that word.
- A new picture every 1.5 to 2 s. Nothing stays over 3 s unless a lot happens in it.
- Two or three moments get most of the work: first second, the turn, the last picture.
- First picture: the subject is in it, moving, readable without sound. Check frame 0, not second 1.
- One scene serves several lines from different cameras. Three to six scenes are enough.
- Ask of every shot: would it be better as a prop, a scale model, a race, a split, a count? Then build that. The ready devices are a start, not a menu.

## 5. Picture

| Part | Value |
|---|---|
| Subject | 30 to 40 % of the height, near the middle |
| Graphics | upper third, 12 to 35 % from the top, never over a face |
| Captions | 60 to 64 % from the top, up to three words, one coloured key word |
| Camera | moves for about 0.45 s, then holds. The next move is the next cut |
| Graphic in | grows in 0.13 s, settles by 0.23 s, on its word or up to 0.25 s before |
| Cuts | hard cuts carry it. Whips only for a new place, about three. Flash and zoom punch together under one cut in ten |
| Colour | red bad, green good, yellow things and numbers, blue-green water and rare, purple magic |

At most three flashes a second. Contrast of text at least 4.5 to 1.

## 6. Look before you render big

Preview small, open every sheet, fix, preview again. Only then the full export. In every sheet: is the subject inside for the whole shot, does anything stand in front, do props sit where they should, does the event happen inside the clip?

## 7. Check before the owner sees it

1. Frame 0 with the sound off: do you know what it is about?
2. The cut sheet: each picture fits its sentence, no two the same.
3. Every number on screen equals the number that is said and the number in the log.
4. Words and pictures: the action lands on its word.
5. The motion check: no frozen, stepping or black frames. Look at every WARN second yourself.
6. Sound: voice clear over the music, effects on their events, about -14 LUFS, peak under -1 dBTP. A person has to listen. Numbers do not hear.
7. Things a player would call out: wrong block, wrong version, impossible inventory, a tool that does not do that.
8. Last picture leads back to the first.

Fix what you know is wrong before you show it. If something cannot be fixed, say so.

## 8. Rules that stay

- Never the script, set, skin, voice or title of another creator.
- No promise of views or money.
- The voice's licence is checked before a film earns anything. Many free voices are for non-commercial use.
- Say "real game" only if it was.
