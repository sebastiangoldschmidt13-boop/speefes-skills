# How to judge how a picture was made

Look at the sheet, then at the picture at full size. Give a probability for each class in review.json. They add up to 1. A small or re-encoded picture hides most proof: say "unknown" then.

## Three kinds of statement

| Basis | Means |
|---|---|
| seen | anyone can see it in the picture (white words, a split line) |
| inferred | several clues point the same way |
| unknown | the picture cannot tell. Say what would (bigger file, layers, a second picture) |

## Easily confused

| Looks like | Could also be | What to check | Still unsure when |
|---|---|---|---|
| game + shader | 3D render (Blender or an animation tool) | Game: blocks on one grid, flat limbs without bevel, fog that eats far chunks. Render: soft contact shadows, bent or bevelled limbs, poses the game cannot make | the figure stands still and the file is small |
| 3D render | AI generated | AI: block edges melt, pixel textures change size on one face, fingers or tools merge, no two soldiers alike in a blurry way. Render: square pixels stay square, copies are exact copies | heavy bloom or blur covers the detail |
| AI generated | painting/2D | Painting: brush strokes with a direction, clean flat shapes. AI: detail that looks rich from far and means nothing near | a painted backdrop behind a render |
| one render | composite | Composite: sharpness, grain, light direction or colour temperature differ between layers; a cut edge or an added outline | one person graded it all well |
| composite | one render with depth of field | Depth of field changes smoothly with distance. Pasted layers jump | flat block faces give no detail to judge |
| game screenshot | game + shader | Shader: soft shadows, light rays, water reflections, warm and cool light at once | the screenshot was graded afterwards |
| rim light | pale surface or added outline | Rim light is on one side and follows the light source. An outline has one width all round. A pale surface also shows inside the shape | the background is bright too |
| words of the picture | player overlay | Duration, "N episodes", arrow buttons and progress bars belong to the site. The tool paints over the common bottom right label and a round arrow; name any other in review.json | a creator drew a fake label on purpose |

## Tools, mods and shaders

- Name a tool only as a guess, with the clue and a confidence. A look alone never proves which shader pack or which editor was used.
- File data can prove a generator (a text block or a C2PA mark). No mark proves nothing: a screenshot removes it.
- Never name a real creator as the maker of a picture unless the file or the user says so.
