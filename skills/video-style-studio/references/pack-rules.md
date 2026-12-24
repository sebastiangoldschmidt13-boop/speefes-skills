# Pack rules

Read a part only when you need it. The short form is in every style skill.

## Colour and transitions

- Two or three hue families plus neutrals. One accent, used for one thing (O'Donovan 2011 for few hues; the accent rule is house).
- Blend in OKLab. Plan one clear lightness change between neighbouring scenes: it is what the eye reads first (house).
- Text contrast at least 4.5:1, or 3:1 when large (WCAG 1.4.3).
- At most 3 flashes in any second, and no saturated red strobe (WCAG 2.3.1).
- Carry one thing over each cut: a colour, a shape or a direction. Matching motion hides a cut (Smith and Henderson 2008).
- Land big changes on a strong beat. The measured effect is small (Lin, Yeh and Shams 2022): do it, but do not promise views from it.

## Compare with a reference

- Sheet, theirs above yours: `python tools/style_compare.py sheet REF.mp4 MINE.mp4 out.png`.
- Numbers, biggest gap first: `python tools/style_compare.py score REF.mp4 MINE.mp4 --log rounds.md`. `make_film.py --ref REF.mp4` prints the first lines of it.
- Fix the two biggest gaps, then repeat. At most three rounds before the owner sees it (house).
- More small things are seldom the answer. Life, light and a second movement are: something that breathes, steams, blinks, ticks or casts a shadow.

## Sound, step by step

`make_film.py --go` does this. By hand, for finer work:

1. `python tools/reel_sound.py cues plan.json cues.json --style NAME --video film.mp4`. Read the list, change what does not fit.
2. `python tools/reel_sound.py make cues.json snd`. `--voice voice.wav` lowers the music under a speaker.
3. `python tools/reel_sound.py check cues.json snd --video film.mp4`, then `mux film.mp4 snd/mix.wav final.mp4`. The picture is copied, not encoded again.

It needs the installed skill `sound` (numpy, scipy, soundfile, pyloudnorm, pedalboard). Target -14 LUFS, at most -1 dBTP (house).

## Songs and rights

- Instagram's music library is for personal, non-commercial use. Business posts need Meta Sound Collection or a licence; on TikTok, businesses use the Commercial Music Library (platform rules, read 2026-12-22).
- Do not put a real song's lyrics on screen without permission. Write your own words with `viral-video-script`.
- Footage: own recording, a free licence with its credit on screen, written permission, or the publisher's video policy. Never rip a video site.

## Minecraft

Minecraft usage guidelines, read 2026-12-22 (https://www.minecraft.net/en-us/usage-guidelines):

- Videos may show the game's textures, models and sounds, may be shared and may earn advertising money, if they are free to watch and hold enough of your own content.
- Do not use them to advertise a product or service that has nothing to do with Minecraft, and do not sell copies.
- Put this in the description where people see it: "NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT."
- The tools read textures and sounds from the owner's installed game while they run. Never copy them into a skill, a repo or your notes.

## Watermark

The styles render clean. Put your own name on a copy before you post it, half see-through, in any editor, and keep the clean film.

## Cheap to run

- Look at `sheet.jpg` once a round. It is at most 1400 pixels wide, about 1,500 tokens. Do not open single frames unless something is unclear.
- Do not read the tools' code or `--help` when a plan example answers the question.
- Render in the background and wait for the end message. Do not poll.
