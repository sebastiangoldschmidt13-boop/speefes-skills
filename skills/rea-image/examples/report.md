# rea-image: picture

## Verdict

Flat 2D drawing made by code: a blocky figure from behind on a ledge, block hills, big white words.


## What is in it

A blocky figure stands on a dirt block and looks over block hills under a blue sky.

Story: A builder looks over an own island.

Hook: Two big words and one figure.

Props: none


## Layers

| layer (back to front) | what | how it was made (guess) | basis |
|---|---|---|---|
| sky | blue gradient | painting/2D 100% | seen |
| hills | two rows of block columns and a front row | painting/2D 100% | seen |
| figure and ledge | rectangles | painting/2D 100% | seen |
| words | white letters with a dark outline | painting/2D 100% | seen |


## Light

- key: none, flat colours
- rim: light strip on the right side, warm on the head
- fill: none
- colours: blue, green, orange
- basis: seen
- Measured: 8% of the subject edge is bright (colour #ffdc64); just outside the edge is 8.9 luma steps brighter than further out
- Glow round bright areas: 21.2 luma steps


## Colour

two hues apart; saturation 58%, brightness 53%, contrast 14%, corners darker than the middle by 19%.

Palette: #4e8b3c 32%, #73b2f2 28%, #3e90ec 23%, #78adb2 9%, #2e6884 6%, #e3dfd4 2%

Warm/cool share: subject 24%/70%, background 4%/63%.

Grade: clean, bright, flat


## Composition

Words top, figure in the right third, calm sky.

- Subject (judged box): 6% of the frame, its middle at x=0.75, y=0.57.
- Detail subject/background 1.03 (flat block faces read below 1, so this is no proof of depth of field).
- Readability at 168 px: 58/100.
- No clear vanishing point.
- Calm space for text, most first: bottom third 37%, left third 17%, right third 6%, top third 0%.
- Bottom right corner is free.


## Text

- words: MY ISLAND
- font_feel: plain bold sans
- colour: white
- outline: dark
- basis: seen

Detector boxes: 1, area 6.4%


## How it was made

| class | probability |
|---|---|
| painting/2D | 100% |
| game screenshot | 0% |
| game + shader | 0% |
| 3D render | 0% |
| photo | 0% |
| AI generated | 0% |
| composite | 0% |

- [seen, 95%] Flat fills with no perspective or shading: a drawing, not a render.

| tool (guess) | evidence | confidence |
|---|---|---|
| a drawing program or code | perfectly flat rectangles | 90% |

Metadata marks: none found. A screenshot or re-encode removes such marks, so none found proves nothing.

Source file: PNG [640, 360], whole file [640, 360]. Weak numbers here: noise, sharpen_ratio, jpeg_blockiness, fine_detail, axis_edge_share.


## Do not copy

- Characters, skins, logos, channel or product names, and the exact layout of this one picture. Take the style only.


## Recipe

- Picture type: overlook. Start the plan: `rea_image.py mc OUT/name plan.json --words "YOUR WORDS"` (tool mc_thumb.py of the sister skill mc-thumbnail, which renders with Blender).
- Camera: fov none (flat drawing), height the figure's head, side behind, tilt level. Plan field `camera` (at, look, fov).
- Light: key none, flat colours; fill none. Plan field `lights`.
- Glow edge on the figure: light strip on the right side, warm on the head. Plan field `rim` (colour, width, power, side); a soft halo behind the figure is `glow`, a hard line is `outline`.
- Background: block hills under a sky; depth two paler rows; haze none. Plan fields `sky` and `back` (land, floor, crowds, fog).
- Figure size: own figure about 49% of the frame height, its middle at x=0.76. Set by the `camera` distance and `front.figures` (at, scale).
- Words: own words, plain bold sans, white, dark. Plan field `words`.

Other route, by hand, without mc_thumb.py:

- Build or pick your own world/scene (Minecraft Java with a free shader pack such as Complementary or BSL, or Blender). Background: block hills under a sky; depth: two paler rows.
- Use your own skin or character. View: back; pose: standing.
- Camera: FOV none (flat drawing), height the figure's head, side behind, tilt level. In game use F1 and a free camera mod or replay mod; in Blender set the camera to these.
- Place the subject at about x=0.75, y=0.57 of the frame, filling about 6% of it.
- Light: key none, flat colours; rim light strip on the right side, warm on the head; fill none.
- Render subject and background as separate layers (transparent background or a plain colour key), so they can be graded apart.
- Composite in GIMP, Krita or Blender's compositor. Grade: clean, bright, flat.
- Add your own words in a free heavy font (for example Montserrat ExtraBold, OFL); feel: plain bold sans.
- Export 1280x720, check it at 168 px wide, keep the bottom right corner free, then run `compare`.

Machine-readable version: recipe.json
