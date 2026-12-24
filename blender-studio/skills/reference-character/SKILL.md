---
name: reference-character
description: "Make or change a realistic 3D game character from reference images and check it against them: likeness, body build (muscular, lean, heavy), clothes and gear refitted to the new body, clipping in real poses, and a clean hand-over for Blender and Unreal. Ships headless Blender tools that reshape a finished, dressed and rigged character without moving a joint, so animations and grips stay valid. Use when the user says make him more muscular, shredded, gym build, slimmer, match the face or body to this picture, 1 to 1 with the reference, or wants any new realistic character part made from references."
---

# Reference character

Every new part starts from reference images and ends next to them on one sheet. Numbers find the faults, the sheet decides.

## Rules

1. **References first.** The owner's picture is the master for likeness and design. For what it is too small to show (skin, stubble, muscle, cloth, how a hand holds a thing) look at real photos. Two or three good ones are enough.
2. **Looking is not copying.** Web photos are for viewing only: never projected or painted into a texture, never saved in the skill, the vault or the delivery folder. Keep the links and list them as sources.
3. **Measure, then look.** Same view, same height, same light. Write the difference down, fix the largest one, compare again.
4. **Order:** face and hair, clothes, gear and props, then the body build, then grips, clips, export. The build runs last because it moves what the others made.
5. **Never write over a finished file.** Each tool writes a new one.
6. **Say what cannot be seen.** Under a jacket a shredded body shows only as shoulder width, sleeve fill, chest, waist and forearms.

## Change the body build

Needs: the full body in MPFB (hm08) vertex order in the rest pose of the game rig, the dressed character file with the same rest pose, and Unreal-style bone names. Without an hm08 body, sculpt by hand; these tools do not apply.

`B` stands for `blender -b --factory-startup --python-exit-code 1 -P`.

1. Copy `examples/lean_gym_build.json`. Set `base_macro` and `base_targets` to what the body was made with, then `macro`, `targets` (names of MPFB targets) and `gain`.
2. `B tools/body_field.py -- --rigged rigged.blend --params build.json --out field.npz --look sheet.png` shows the bare body before and after.
3. `python tools/body_measure.py field.npz` prints girths in cm.
4. `python tools/compare_sheet.py sheet.jpg "ref=photo.jpg" "after=sheet.png@.5,0,1,1"`. Look. Adjust the json until it reads right.
5. `B tools/body_apply.py -- in.blend out.blend field.npz [parts.json]` moves cloth, gear, all LODs and all shape keys. It stops if a finger moved.
6. `B tools/pose_clip.py -- clips.blend in.blend old.json Action:frame ...` and the same with `out.blend`. Compare: hanging arms, aiming, walking, climbing. New numbers must not be clearly higher.
7. Render before and after, dressed, front, three-quarter and back, and show the owner early: how much muscle is their taste.
8. Then: shoulder lamp and stock seat, first-person arms rebuilt from the new file, ragdoll radii, export.

## Match the face

1. Crop the reference face, brighten a copy for looking, and list what makes the person recognisable: brow height and angle, eyelids, nose length and tip, mouth width and corners, chin and jaw outline, hairline, hair volume.
2. Render front, side and three-quarter in the camera of the reference. Mark the same 20 to 30 points in both pictures (`points.json`, format in the tool's header).
3. `python tools/face_compare.py ref.png render.png points.json out.jpg --table out.md`: offset per point in % of the eye distance, framing taken out. Fix points over the limit, largest first.
4. Judge the shape in grey clay without hair before painting. Then skin, stubble and scars, then hair. Texture hides a wrong shape and does not mend it.
5. Look at the profile every round. Numbers from the front do not show a nose that is too long.
6. Move the base mesh and every shape key by the same offset, so speech and expressions still work.

## Items in the hand

- Fit the hand to the item (contact at the finger pads, nothing deeper than 2 to 3 mm), then move the item along its path and let the hand follow. The other way round leaves things floating beside a pointing finger.
- Show every loose part the clip talks about: shell, magazine, battery, cap. A clip that looks right without the part is often wrong with it.
- Look from the side and from below, not only through the player's eyes.
- `B tools/flip_check.py -- new <folder> <name> ...` lists closed parts whose surface faces inward. They are see-through in Unreal and turn "inside the item" into "outside" for any contact solver. Parts with open edges are only counted: look at those.

## Faults seen before

| Seen | Cause | Fix |
|---|---|---|
| Almost no change with full muscle | lower weight cancels it | keep weight near the old value, add targets |
| Step between back and waist, comic look | dorsi target and gain too high | dorsi 0.35, gain 1.0 |
| Arms cut into the ribs | shoulder joints stay, muscles grow inward | the tool damps the inner arm and the side of the chest; keep it |
| Holster and belt sink into the thigh | mean move of a hard part is too small | `under` in parts.json keeps the old distance |
| Sleeve torn at the armpit | nearest point was on the other limb | lookup per limb, by bone weights |
| Hand 3 cm deep in a new item | the item's faces point inward | `flip_check.py`, turn the faces, bake again |
| Gap between boot and sole | flat sole, leather curves up at toe and heel | raise the rim of the sole to the leather |
| Face looks 15 years older | folds from nose to mouth too deep | halve them in mesh and normal map |
| Hair looks like ropes | few thick cards | more, thinner cards with thin tips |
| Blender opens `C:\_tmp...` | relative path after a blend is loaded | absolute paths |

## Check before saying done

- Reference and render side by side, same view: say what still differs.
- Hands and fingers moved 0 mm (the tool stops otherwise). Clipping table old against new.
- Clips play in Blender; exported files read back in. Unreal: say plainly when nothing was opened there.
- Hand-over folder: what to import, in which order, with which settings.

- `B tools/blend_compare.py -- old.blend new.blend`: same bones, no point without a bone, no object lost.

## Limits

- `body_measure.py` ranges are house values for a man of 1.80 m, not a study.
- `pose_clip.py` counts crossing faces and arm depth for the layer names in its `KEEP` and `PAIR` lists. Change them for another outfit. It does not judge looks.
- Tested on one character (Blender 5.2, MPFB 2.0.18).

## Related

- `kp-kailli-three-d-hands-contacts` for hand contact, `blender-asset-qa` before delivery, `blender-export-pipelines` for Unreal export.
