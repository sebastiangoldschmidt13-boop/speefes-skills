---
name: arcade-style
description: "Build the Arcade Style Pack: one token file (colour, type, radius, outline, shadow, motion timings) for a bright cartoon arcade game, with a contrast and token checker and a style-tile renderer. Use when a Roblox game or a Blender scene needs one look across HUD, popups, icons, world and text, or when a style must be checked for legibility."
---

# Arcade style

One file decides the look of an arcade game: `tokens.json`. Colours, type roles, corner radii, outline widths, the hard shadow and the motion timings all live there. The icon set, the Luau GUI module and the Blender motion clips read it, so a single edit restyles all of them. Without one file, each screen drifts to its own blue, and the set stops looking like one game.

## When to use

- A Roblox game needs one look across HUD, popups, shop, index, icons and text.
- A Blender scene (or a Blender-made icon, sign or prop) must match the game's colours and outline.
- A colour or text change must be checked for legibility before it reaches Studio.

## Steps

1. Edit colours or roles only in `tokens.json` (the file is the source; nothing else holds a colour).
2. Check it: `python tools/arcade_style.py check tokens.json` must print `0 errors`. Read every warning and decide. The shipped file has 8 warnings: pairs of near-identical tints (ink and hud-indigo, white, cream and lilac, lilac and lilac-shade, indigo and hud-indigo, lilac-shade and the common rarity grey, gold and the legendary gold). They are deliberate and were reviewed again on 2026-12-04: the tints are surface steps meant to sit close, `cream` is read by the Blender arcade look as the world colour, and the two rarity pairs differ in hue enough on the tile.
3. Read the contrast table: `python tools/arcade_style.py contrast tokens.json`. Every line must say PASS (28 pairs). A FAIL means a text colour must change, not the test. A pair with `"transparency"` sits on a translucent strip (the banner, the billboard plate): it is tested as if a white and a black world showed through, the lower ratio counts, it may carry large text only, and it fails outright when the strip is so clear that some world behind it could match the text.
4. Draw the style tile: `python tools/arcade_style.py tile tokens.json tile.html`, then render it to PNG outside the vault: `python ../arcade-icons/tools/render_svg.py tile.html C:\Users\<you>\dev\RobloxAssets\arcade-pack\style-tile-v2.png --width 960 --height 690` (keep `tile.html` in a scratch folder; an `.svg` name writes the bare SVG). Look at the picture before anything is built on it.
5. Rebuild what reads the tokens: `arcade-icons` (`build`), `arcade-gui` (`theme`), and the motion clips if a timing changed.
6. Run the tests: `python tools/test_arcade_style.py` (15 checks).

## What the file holds

| Part | Holds | Used by |
|---|---|---|
| `colors` | every hex value, by name | theme, icons, tile |
| `roles` | what each job uses (surface-panel, text, accent, button-danger, rarity-epic...) | every component |
| `text_pairs` | text on surface pairs the checker must pass, with `large` for titles and `transparency` for a translucent strip | contrast check |
| `type` | the Roblox built-in font names for display and body, SVG fallbacks, and the text sizes (`scale`, which becomes `ArcadeTheme.textSize`) | GUI, tile |
| `radius`, `stroke`, `size` | corner radii, outline widths, header height in pixels | GUI |
| `grid` | whole-pixel stroke and hard shadow offsets (the same numbers the icons use) | icons, GUI |
| `motion` | press, pop, shut, count, bar, float, beat (the gap between reveal beats), impact and letterbox timings in milliseconds; the press squash; `hold_beats` (how many beats a banner or toast stays) | GUI, Blender clips |
| `overlay` | transparencies of the banner, billboard plate and limit wash, and the letterbox bar height (fraction of the screen) | GUI, tile |
| `backdrop` | the scrim transparency and the menu checker pattern | GUI, tile |

## Limits

- The contrast check covers only the pairs in `text_pairs`. A new text-on-colour pair must be added there, or it is not checked. Text drawn straight over the world with only an ink text stroke (floating gains) has no surface, so no ratio can be computed for it.
- The reference shows reward beats about a second apart; the checker keeps every timing at 600 ms or less, so `beat_ms` is 600. A slower reveal needs a separate rule, not a wider range.
- The style tile renders with web fallback fonts. The real look is judged in Roblox Studio, with Roblox's built-in fonts.
- The palette is an original choice made from the reading of the reference video (see the Arcade pack Reference note). Nothing is copied; no hex value is taken from the video.
- Colour names are the owner's. Changing a hex value changes every icon and screen at once: check the whole set after each change.
