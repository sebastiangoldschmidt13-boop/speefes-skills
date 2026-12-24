---
name: bfs-car-from-reference
description: "Build a car (or truck, bike, any hard-surface vehicle or machine) in Blender to match a reference video, photos or a blueprint, made of separate parts, at true size, and prove how close it is: specs from sources, body from blueprint outlines, parts with real gaps, lights that switch, kit and details, then camera-matched checks against the reference (landmark error in pixels and centimetres, silhouette overlap, dimensions against the spec) with pass/fail gates and nearer/further per pass. Use when the user asks for a car or vehicle model, one to one with a video or picture, a body kit or widebody, a car with working lights/doors/suspension, or to check a car model's accuracy or proportions."
---

# Blender Studio: car from reference

Run from `<blender-studio>`. Accuracy tools: `bfs\carref.py` (`python -m bfs.carref ...`, tests
`bfs\tests\test_carref.py`). Reference build: project SPRA (`projects\SPRA\scripts\`), the black Supra MK4 widebody.
Framework note: `data\frameworks\car-from-reference.md`.

## The one rule

**Every pass ends with `carref gates`.** A change that was not measured against the reference is not finished, and
"looks close" is not a result: say the gate numbers and whether they went nearer or further.

## Route: step, tool, proof

| Step | Tool or skill | Proof before moving on |
|---|---|---|
| 1. Brief | `bfs-project-setup`; owner's yes on any download (blueprint), on badges, logos and plate text | project.json, the yes recorded |
| 2. Watch the reference | `video-deep-watch` (or `video-watch-human`); stills at full size with ffmpeg (`C:\ai_engine\tools`) | straight front, straight rear, side and a 3/4 still on disk |
| 3. Specs | `firecrawl_search`/`firecrawl_scrape`, three sources agreeing | `data\<car>_specs.json`: length, width, height, wheelbase, tracks, tyre sizes, sources |
| 4. Outlines | blueprint (owner's yes) read by hand on `carref grid` zooms; auto tracers fail on watermarked prints | `data\<car>_outline.json` |
| 5. Body | cross-section grid (`supra_shape_v004.py` as template), body score per view | blueprint IoU >= 0.98 front, rear, side, top |
| 6. Parts | shell + EXACT booleans with 4 mm gaps (`car_parts_v001.py`), glass, wheels (`car_wheel_v001.py`) | each part its own object with `bfs_part` |
| 7. Surface details | Catalogue first: view every still, list every vent, grille, handle, wiper, plate in `data\<car>_details_vNNN.json` (id, zone, stills it shows in, object prefix, place). Measure with `carref back` and the surface probe (`car_probe_v001.py`: body heights from every view). Build with the detail kit (`car_details_v001.py`: `louvre`, `honeycomb`, `plateau` for bulges and scoops with open mouths, `rib`, `groove`, `text_plate`, `rounded_rect`), laid on by the Conformer; try one part on bare skin first with `car_detail_probe_v001.py` (close render plus gap to the surface in mm) | no ray misses; `carref audit` says every detail built or skipped with a reason |
| 8. Lights | `car_lights_v003.py`: every emitter has a Value node `SPR_on` and `bfs_light_group` | on and off renders |
| 9. Kit | `car_kit_v004.py`: wing (lofted NACA), diffuser, splitter, skirts, canards, mirrors | renders beside the reference |
| 10. Landmarks | build writes `check\car_<tag>_lm3d.json` and `_dims.json`; read the same names on the stills with `carref grid` into `data\video_landmarks_vNNN.json` | anchors: wheel centres, tyre contacts, lamps |
| 11. Camera match | `carref solve --frames-dir <stills>`; open the `_<frame>.jpg` error drawings; a loose camera goes to `carref diag --frame F` (leave-one-out finds a misread point; a k1/k2 fit finds lens distortion; neither = a shared bias along an axis the other stills do not test, or the car in another state: solve a second oblique still) | anchor rms < 0.4 % of image width |
| 12. Measure unknowns | `carref back --pt NAME U V AXIS VALUE` (check it on a known landmark first) | measured numbers written into the part script |
| 13. Correct | apply each `move_m`, rebuild, re-solve | the point's error dropped |
| 14. Silhouette | build `--cams <match.json> --matte`, then `carref sil`; several candidate parts: one build with `--variants` (A/B by name prefix) | IoU per frame; read the red/blue diff, not only the number; keep a part only if it raised its view |
| 14b. Feature lines | trace the reference's own edges (lip, valance, lamp pods, plate, fins, vent fronts) as pixel polylines into `data\<car>_lines_vNNN.json`; the part script writes the same names as 3D polylines (`check\car_<tag>_lines3d.json`); `carref lines --ref --model --match --frames F --tol 0.005` | accuracy = share of reference points within 0.5 % of the image width, per line, with an overlay jpg; lighting does not change it |
| 15. Gates | `carref gates --match --sil --dims --prev <last gates>` | all pass, or each fail named with its next fix |
| 16. Rig | doors/hood/hatch hinges, suspension and steering bones, light and colour properties | each control moved in a render |
| 17. Save | `library\vehicles\<id>.blend` (packed, never over a file) + vault catalogue note | file reopens; note in `_index.md`; Vault Ops Log |

## Method for one zone (rear, front, side): learned on SPRA 2026-12-06

1. Solve a camera at the owner's own viewing angle first (the oblique still they compare by eye), not only the straight views. A passing outline gate does not mean the zone looks right.
2. Catalogue the big forms (recess, crease, tail band, ducktail, cavity, vent boxes), not only the small details.
3. Trace each form's edges on the still, back-project them with `carref back` (or a traced polygon at a known x), and put those numbers into the geometry. Do not eyeball.
4. Work on a bench: open the last saved blend, swap only the zone (`projects/SPRA/scripts/rear_bench_v001.py --rear <module> --tag rNNN`), render the look camera and the match cameras in about 20-30 s, score with `carref lines`. Rebuild the whole car only when the zone is done.
5. One form per pass; send the owner a video-beside-ours sheet early.
6. Report measured numbers and the frame they came from. A still the zone was measured on is circular; name the independent still and its camera error.

## Planner

`python -m bfs.mind plan "<car request>"` now picks the framework `car-from-reference` (catalogue, measure,
build, camera, silhouette, audit, gates, look, save), from `data\framework\layers.json`.

## Gates (`bfs.carref.GATES`)

- dimensions with a target: within 10 mm (`dims_check` in the build);
- camera solve: anchor rms under 0.4 % of the image width;
- every landmark: under 0.8 % of the image width;
- silhouette IoU per frame: at least 0.92 (GrabCut misses windows and dark louvres: say so when it is the cut, not
  the model).

## Traps (all hit on SPRA)

- Left and right: from behind, the viewer's left is the car's left (+Y); from the front, the viewer's left is the
  car's right. The tail glyphs and the exhaust were first built on the wrong side.
- A coarse read takes the ground shadow for the tyre bottom (80 px off). Zoom each wheel.
- Blueprint lines as light as the watermark: flood fill leaks and path tracing jumps; read by hand on a grid.
- Black gloss renders grey with a metallic base or a bright world: base 0.004, metallic 0, clear coat 1, dark world.
- EXACT booleans can leave an empty material slot 0: clear the slots before adding materials.
- Coplanar transparent sprites drop layers in Cycles: jitter 4 mm.
- The blueprint's hand-read proportions drift about 1 %: the dimension check found the body 31 mm short and the
  wheelbase 18 mm long; scale to the spec, do not trust the print over three sources.
- GrabCut leaks into the wall, the pump or the ground shadow and the IoU drops for the cut, not the model: `carref sil`
  drops reference pixels more than 2 % of the car's size outside the model outline (`clip_band`, count in
  `leak_px_dropped`). Compare passes only at the same clip band.
- Vent insides need a material with no specular: a rough black still mirrors a big softbox at grazing angles
  and the opening reads as grey body (c009c).
- Slats and frames offset along the surface normal stick out of the outline where a vent wraps round a corner;
  the kit scales every offset by how squarely the surface faces the view (`project_facing`, c009b).
- A brake light is off unless braking: set its `SPR_on` to 0 by default or it glows in every render.
- One pass, one kind of change: c006 added five parts at once and lost IoU; `car_build_v006.py --variants` renders
  A/B variants (hide or show parts by name prefix) in one Blender run, so each part is judged alone.
- Third-party logos, badges and tuner text (here Hycade, Toyota) are not modelled unless the owner has the rights;
  the plate and tyre text are the owner's own.

## What the gates do not see

- They measure the outline and about a dozen lamp and wheel points. Vents, intakes, bumper sculpting, glass and
  paint are not measured: put the matched sheet beside the video and say what is short; add their corners as
  landmarks so the next pass measures them.

## Not covered yet

- Wing sub-forms (hatch hoops, outer blades) are not traced as lines yet.
- Interior, under-body and engine bay; tyre sidewall text; the rig (step 16) has no tool yet in this skill.
