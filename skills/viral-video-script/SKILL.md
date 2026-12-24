---
name: viral-video-script
description: "Write and check a short-video script: hook, beats on the song's grid, words, transitions, colour, sound, looping end. Use for a script, hook, storyboard, shot list or idea for a Reel, TikTok, Short, lyric video, explainer or product film."
license: "Speefe Reel Style Pack Licence: all rights reserved, no changes, no sharing, see LICENSE"
metadata:
  category: support
  pack: reel-style-pack
  updated: 2026-12-22
---

# Viral video script

A script here is a table a renderer can follow: time, words, picture, move, colour, sound. The checker reads it before anything is drawn.

**Category:** support. **Command:** `/viral-video-script`.

## When to use

- The owner asks for a video idea, script, hook or storyboard.
- A style skill in this pack is about to start.
- A finished video loses people early and needs a new opening.

## Apps, tools and MCPs

Free and local: use without asking. **ask first**: it spends credits, sends files out or publishes. Before: skills `viral-video-script`, `motion-colour`. After: `video-qc-check`, `delivery-check`.

| Job | Use | When |
|---|---|---|
| Beat grid, skeleton, check, table | `tools/script_check.py` | always |
| Palette per scene | skill `motion-colour` | always |
| Which style fits | skill `video-style-studio` | when the owner has not picked one |
| Facts in the script | Firecrawl or web search | any claim the viewer could check |
| Trend and outlier research | vidIQ MCP, Contendeo MCP | **ask first**: credits |
| Voiceover | ElevenLabs MCP or vidIQ `vidiq_voiceover_generate` | **ask first**: credits |

## Steps

1. Ask only what is missing: topic, length, song or voice, who it is for. If the owner says "you do it", choose and say what you chose.
2. Pick one idea that carries the film: one object or picture that changes from start to end.
3. Write three hooks. Keep the one that shows the change at once and asks a question the ending answers.
4. `python tools/script_check.py new out.json --title T --seconds 30 --bpm 122` makes the skeleton on the beat.
5. Fill it: words, picture, move, transition, colour, sound for each beat.
6. `python tools/script_check.py check out.json`. Fix each FAIL, decide on each WARN.
7. `python tools/script_check.py table out.json` for the owner. Then hand the file to the style skill.

## Hook patterns

| Pattern | First second | Pays off with |
|---|---|---|
| Countdown | a number and the thing being counted | the last one |
| Scale break | something tiny held by something huge | the camera pulls back |
| Question | half a sentence | the other half at the end |
| Mistake | the wrong result, already visible | the fix |
| Object that breaks | a thing under stress | it lets go on the drop |
| Rule broken | the look changes against its own rule | the new rule |

Practice, not proof. Test two openings of the same film when the owner can post both.

## What the evidence says

| Claim | Source and weight |
|---|---|
| Instagram predicts whether someone watches past 3 seconds | platform: Meta system card, Nov 2025 |
| Speech in the first 3 s goes with +11.7% kept at 3 s; words on music Reels +4% at 3 s and +9.8% at 30 s | vendor data, Emplifi 2026, a link and not a cause |
| Seamless loops up to 7 s go with +18.7% replays, less when longer | vendor data, Emplifi 2026 |
| 90% of ad recall comes in the first 6 s | platform, TikTok Creative Codes 2023, ads only |
| Matching motion hides a cut | study: Smith and Henderson 2008 |
| Cuts on strong beats feel a little better | study: Lin, Yeh and Shams 2022, small effect |
| People read about 238 words a minute | study: Brysbaert 2019. House rule from it: 3 to 7 words a card, words divided by 3 = seconds |
| Reels that are mostly text, muted, bordered or watermarked are shown less | platform: Instagram, 2023 |

Do not claim: a magic cut interval, that a share is worth N likes, fixed "300 view" test batches, or one best length. No source was found.

## Script rules

- One idea, one object, one change. Everything else goes.
- First picture is readable with the sound off.
- 3 to 7 words a card. The key word is bigger and has the accent colour.
- Every scene ends by handing something to the next one.
- The biggest moment sits on the drop. Leave a quiet beat before it.
- The ending answers the hook and matches the first frame, so it loops.
- One request at the end at most, and it fits the film ("Which one is yours?"), never "like and follow".

## Sound and rights

No song is included or downloaded. The owner brings a licensed file, or adds the song in the app. No real lyrics on screen without permission.

## Files

- `tools/script_check.py`: beats, new, check, table.
- `tools/test_script_check.py`: 25 checks.
- `examples/`: a full 30-second script that passes and one that fails.

## Limits

- Nothing makes a video go viral. This raises the odds of being understood and finished.
- It checks structure and reading time. It cannot tell whether the idea is good.
- Vendor numbers are correlations from their own customers.

## Related

- `video-style-studio`: picks the look.
- `motion-colour`: colours per beat.
- `social-media-skills:hook-writer`: more hook wording.

## Licence

Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see `LICENSE`. The videos you make are yours.
