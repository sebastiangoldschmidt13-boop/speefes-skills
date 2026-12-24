---
name: human-grip
description: "Make a rigged hand hold an item the way a person does: every finger, the palm, thumb, wrist and forearm get hitboxes, joints stay inside measured human limits, and a solver lays the hand round the item instead of through it. Ships headless Blender and Python tools for first and third person. Use when the user says the fingers clip, the grip looks wrong or fake, fix finger or thumb placement, make him hold the gun, knife, tool or item like a human, or wants a new weapon or item held by an existing character. For Roblox avatars use roblox-grip-craft."
---

# Human grip

A finger pose typed in by hand looks wrong because the palm floats, the thumb sits on the wrong side, or a joint bends further than a person can. Here the hand is solved as a whole: place, turn, four fingers and thumb at once, with collision and joint limits as walls.

## Rules

1. **References first.** Find two or three photos or guides of real people holding that thing. Write down: where the web of the hand sits, which fingers wrap, where the thumb and index point. View only; keep links, not pictures.
2. **Hand on the item, not item in the hand.** Weapon and aim stay where they are. The hand moves, the arm follows by IK. That keeps sights, first person and third person in step.
3. **Limits are walls.** `tools/rom.json` holds the joint limits and their sources. If no grip fits inside them, the item is held the wrong way round. Change the start, not the limits.
4. **Numbers find faults, pictures decide.** A low score can still be a silly grip. Look at all 8 sides of every result.
5. **Only finger motion that acts stays free:** trigger, switch, plunger. Everything else comes from the solved grip.

## Steps

`B` stands for `blender -b --factory-startup --python-exit-code 1 -P`. The rig needs Unreal mannequin bone names (`hand_r`, `index_01_r`, `thumb_03_r`, `lowerarm_r`).

1. **Export.** `B tools/grip_export.py -- hand rig.blend Armature r hand_r.npz` and `B tools/grip_export.py -- item gun.fbx gun.npz [centre mm] [half size mm] [step mm]`. Do the left hand too for two-handed things. Crop long items to the part that is held.
2. **Write the grip sheet**, a json per hand. Start from `examples/`. `start` is the hand matrix in item space (metres); a rough one is enough if the palm faces the item from the correct side.

   | Item | `type` | Say also |
   |---|---|---|
   | Pistol, shotgun wrist | `gun` | `web` behind the backstrap, `index_tip` along the frame, `trigger`, `thumb_tip` |
   | Support hand on a pistol | `gun` | `with` the solved first hand, `allow` below the trigger guard, `thumb_tip` forward on the frame |
   | Knife, bar, torch, bottle | `power` | `allow` so no finger lands on the blade |
   | Case or bag handle | `hook` | `tip_side`: fingertips come up on the far side |
   | Radio, phone, small tool | `tool` | `thumb_tip` on the button or edge |
   | Flat pack, card | `flat` | |

   The other keys are listed at the top of `tools/grip_solve.py`.
3. **Solve.** `python tools/grip_solve.py hand_r.npz gun.npz gun.json gun.grip.json 0:4`. Run several ranges side by side and keep the lowest `total`.
4. **Look.** `B tools/grip_view.py -- rig.blend Armature out 360 gun.npz=gun.grip.json`, then `python tools/sheet.py out out.jpg`. Add `caps=hand_r.npz` to see the hitboxes.
5. **Fix one thing, solve again.** See the table below.
6. **Apply to the clips.** `hand` is the hand matrix in item space, `bones` the finger rotations relative to their parents. Per frame: hand = item matrix x `hand`, solve the arm to it, set the fingers. Blend in and out by distance when the hand lets go or takes hold. Feed the same result to first and third person.
7. **Check in motion.** Photograph the frames where something happens (pull, stab, pump, reload), not only the idle. Check that elbow, wrist and forearm twist stay inside `rom.json`.

## When it looks wrong

| You see | Do |
|---|---|
| Hand lies flat beside the grip | set `web`; it pulls the hand up behind the grip |
| Thumb on the wrong side or floating | set `thumb_tip`, raise `thumb_place_w` |
| Index cannot reach the trigger | set `trigger`; it moves the whole hand, not only the finger |
| Fingers sit on the blade, slide or guard | narrow `allow` |
| Palm hovers | raise `palm_w`, or give `palm_at` |
| Good fingers, bent wrist | set `elbow` in item space so the wrist counts |
| Skin or red inner glove shows at a bent knuckle | the glove has an inner wall too close to the outer one: keep one outer skin and a 3 mm hem, and give skin and hem the bone weights of the leather above them |
| Arm jumps when one clip follows another | start and end every clip on the idle's elbow, not only on its hand |
| Thumb turned inside out, glove tears at its root | the base joint passed about 65 degrees from rest or 50 about its own length: limit it as a last step, then check the item again, because the limited thumb can land inside it |
| Limited thumb now sits inside the item | search directions of the base joint against the item's inside field over all frames of the move, take the lowest depth, ease in and out over 12 frames |
| Fingers cannot close round a bar while it swings | let the hand slide or loosen a little only in the swing, never in idle and walk, or the hand pops between clips |
| Support arm on a long gun is almost straight | the solver sits at its reach limit: turn the body about 30 degrees with the support shoulder forward, bring the hand 3 cm back on the fore-end, aim for an elbow of 100 to 120 degrees |
| Stock sits inside the chest | move gun and both hands together, never the gun alone, so the grip stays the same. Measure the depth per frame, push forward by that amount, smooth it, and close the loop (last frame = first frame) |
| Elbow high like a wing while running | carry the gun close: butt under the arm, muzzle low and forward. Scan yaw, pitch, roll and offset with numbers only (144 poses in 44 s), then render the winner |
| View numbers do not match the picture | check that the test camera has the same height as the game camera |
| Every try ends in another silly pose | the start is wrong: turn it, or move it 2 to 3 cm |

## Reading the report

- `deepest_mm`: how far skin is inside the item. Skin and glove give way 2 to 5 mm in a real firm grip. More than about 6 mm: look closely.
- With `with`, that number is unreliable, because the other hand is a cloud of skin points. Judge by the picture.
- `gap_mm`: distance of each finger part. Fingertips near 0 matter; the middle parts may stand off.
- `wrist`: flexion and side bend in degrees. Comfortable is under 35 and 15.
- `wrist_w` in the grip sheet weighs a comfortable wrist against a tight grip. A lower `total` can still be wrong (fingers inside a trigger guard): the picture decides.
- Measure forearm turn too: about 80 to 85 degrees each way from thumb-to-shoulder. A good wrist can hide an impossible forearm.

## Limits

- Hard shapes only: skin does not flatten where it presses. Small overlaps remain.
- Joint limits are averages of healthy adults, chosen inside the published ranges, which differ by 10 to 20 degrees.
- The solver knows contact and limits, not habit. How soldiers, nurses or climbers hold a thing comes from the references.
- Tested on one gloved adult hand with 14 grips. Another rig needs a new export and a new look.

## Files

- `tools/grip_export.py`, `grip_solve.py`, `grip_view.py`, `sheet.py`, `rom.json`
- `examples/pistol.json`, `pistol_support_hand.json`, `knife.json`, `case_handle.json`

## Related

- `reference-character`: build and likeness from references. Run the body change before the grips.
- `roblox-grip-craft`: the same question for Roblox tools.
