---
name: bfs-reflections
description: "Work out reflections and wet-surface glare from geometry with bfs.reflect before shading them: Fresnel reflectance against viewing angle (exact and Schlick), the Brewster angle, mirror images in a plane, the pixel where a point shows in a calm puddle, the facet normal (half vector) that sends the sun into the camera and how far it must tilt, and how this maps onto the FRST ground shader's wet patches and frost glints. Use when the user asks why does the wet ground shine, why does it glare toward the sun, where should the reflection in this puddle be, how much does water reflect, why is the puddle dark from above and bright far away, where do the frost sparkles go, or the wet road or mud looks wrong."
---

# Blender Studio: reflections and wet surfaces

Run from `<blender-studio>`. Blender headless only. Code: `bfs\reflect.py` (pure Python and numpy, tests `bfs\tests\test_reflect.py`), camera from `bfs\sunfit.py`. Shader: `ground_material2` in `projects\FRST\scripts\frst_lib.py`. Part of `bfs-photoreal`; wet material values are `bfs-pbr-materials`, the sun and sky `bfs-photo-light`.

## Commands

```
python -m bfs.reflect fresnel --ior 1.333 [--angles 0,30,60,80,88]
python -m bfs.reflect puddle --cam fov,pitch,height --point x,y,z [--plane 0.0] [--size 900,1600]
python -m bfs.reflect glint --sun-az A --sun-el E --view-az A --view-el E
```

Angles in degrees. Fresnel angles are from the **surface normal** (0 straight on, 90 grazing). Azimuths are to the right of scene +y. Exit 2 on a bad call (a sun exactly opposite the viewer).

## Fresnel

`fresnel_dielectric(angle, ior)` is the exact unpolarised curve; `fresnel_schlick(angle, f0)` = f0 + (1 - f0)(1 - cos)^5; `brewster_angle(n) = atan(n)`.

| Water (IOR 1.333) | Exact | Schlick | Source |
|---|---|---|---|
| 0 degrees | 0.020 | 0.020 | `fresnel` output |
| 30 | 0.021 | 0.020 | output |
| 60 | 0.060 | 0.051 | output |
| 80 | 0.348 | 0.398 | output |
| 85 | about 0.58 | about 0.64 | by hand from the two formulas (not run) |
| 88 | 0.804 | 0.841 | output |
| Brewster | 53.1 (water), 56.3 (glass) | | test |

Glass at 0 degrees is 0.04 (test). Schlick reads a little low near 60 degrees and **high at grazing**, by 0.05 at 80, about 0.06 at 85 and 0.04 at 88 for water. Blender's Principled BSDF does its own Fresnel; these numbers are for judging a render, not for typing in.

`view_angle_from_normal(h, d) = atan2(d, h)`: from a 1.55 m eye, ground 10 m away is seen about 81 degrees from the normal (by hand), so near water reflects a few percent and far water a third or more. A higher camera looks nearer the normal (test).

## Mirror images and puddles

`mirror_point(p, plane_point, plane_normal)` and `reflect_vector(i, n)`. `puddle_pixel(cam, point, water_z)` projects the point's mirror image below the water; None when the image is behind the camera. The image of a point at height h shows as far below the water as the point is above it, so its reflection lands **below its own foot** in the picture (test).

`puddle --cam 67,0,1.6 --point 1,12,2`: reflection at pixel (551, 1163) (output); by hand the point itself is at about row 760 and its foot at about row 961. A puddle shows only what lies above it along the mirrored ray: a small puddle near the camera shows sky and treetops, not the machine.

## Glints: the half vector

`glint_normal(sun_az, sun_el, view_az, view_el)` returns the unit half vector of the direction to the sun and the direction **from the surface to the viewer**; `tilt_of_normal(n)` is how far it leans from straight up.

- For ground in front of a camera looking along +y, the viewer lies behind the point: `view_az` is about 180, `view_el` the depression angle of that point (positive).
- FRST sun (azimuth -9.3, elevation 18.5), ground point seen 5 degrees down (about 18 m from a 1.55 m eye): by hand the facet must tilt about 22 degrees. Not run.
- The documented command `glint --sun-az -9.3 --sun-el 18.5 --view-az 0 --view-el 5` gives normal (-0.077, 0.976, 0.204), tilt 78.2 degrees (output): that is a viewer on the sun's side of the facet, not the FRST camera. The module docstring's `--view-el -5` is a sign slip; the test uses +5.

## Why low sun on wet ground glares

The camera faces the sun (backlight). A flat wet surface mirrors the sun along the line 18.5 degrees below the horizon toward the sun, where water reflects far more than straight down, and the sun is the brightest thing in the scene. Roughness spreads that mirror image into a glossy streak. For the FRST camera (fov 67, pitch 2.0) the flat-ground mirror point is near row 1250 below the sun's column (by hand, unverified by any render).

## The FRST ground shader (`ground_material2(name, frost=0.5)`)

Builds v005 to v012 call it with the default frost 0.5 (`ground = L.ground_material2()`). As the node maths reads:

- Wet patches: noise ramp, colour multiplied by 0.55 (the same factor as `pbrdb.wetness`), roughness 0.92 - 0.65 = 0.27 (the comment says 0.25).
- Frost glints: Voronoi specks (scale 260) masked by noise, mixed toward `#9ba5a8` and roughness lowered by 0.6 x glint x frost, floor 0.15; a full speck on dry ground at frost 0.5 is 0.62.
- Normals come from a bump (strength 0.6, distance 0.03); no speck is aimed by a half vector.

It is one opaque BSDF with no water layer and no roughness below 0.15, so a sharp plane-mirror puddle cannot appear: the theory above is an upper bound on what it can show.

## Lessons

- `view_az` is the direction from the surface to the viewer; for ground ahead of the camera it is about 180, not 0.
- Schlick overshoots the exact curve at grazing (about 0.06 for water at 85 degrees); use the exact function when judging far wet ground.
- A reflection hangs below the object's foot, not at its base line.
- Frost sparkle in the shader is a colour and roughness change, not geometry: where it glints follows the bump normals.

## Limits

- No render check of a puddle reflection or the wet glare against the photo has been made.
- Calm, flat water only: no ripples, no wind, no reflection blur from roughness.
- Unpolarised light; skylight polarisation near the Brewster angle is ignored.
- Metals and coloured conductors are not modelled.
