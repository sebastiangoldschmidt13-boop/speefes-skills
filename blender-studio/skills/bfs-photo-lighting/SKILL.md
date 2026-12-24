---
name: bfs-photo-lighting
description: "Work out daylight from physics with bfs.lightcalc before setting it by eye: the sun's azimuth and elevation for a place and local time (NOAA low precision), the latitude a low noon sun points to, air mass, a redder and weaker low sun, black-body colours, exposure values, and haze by Koschmieder's law (extinction from visibility, or fitted from contrast measured at known distances), then carry the angles into Blender's sky node. Use when the user asks what colour is the sun at this time, where is the sun at this place and hour, how low is the winter sun, where was this photo taken, how strong is the sunlight, how thick is the haze or fog, how far can you see, or what exposure the scene needs."
---

# Blender Studio: daylight from physics

Run from `<blender-studio>`. Blender headless only. Code: `bfs\lightcalc.py` (pure Python, tests `bfs\tests\test_lightcalc.py`). Part of `bfs-photoreal`. Building the sky node, the haze box, Cycles settings and the exposure probe is `bfs-photo-light`; the sun pixel and its angles are `bfs-photo-decode`. This skill gives the numbers those steps start from.

## Commands

```
python -m bfs.lightcalc sun --lat 48 --lon 11 --when 2026-12-04T12:15 --utc-offset 1 [--aerosol 0.08]
python -m bfs.lightcalc latitude --elevation 18.5 --date 2026-12-04
python -m bfs.lightcalc haze --visibility 400
python -m bfs.lightcalc haze --fit "20:0.62,60:0.38,150:0.14"
```

`--when` is local time; `--utc-offset` its offset in hours. Exit 2 on a bad call (for example `haze` with neither option).

## Sun position, colour and strength

- `sun_position(lat, lon, when, utc_offset)`: NOAA low-precision formulas (the module states about 0.1 degree). Azimuth from **north, clockwise** (east 90).
- `air_mass(el)`: Kasten and Young 1989; `inf` below -1 degree.
- `transmittance(el, aerosol_tau)`: per channel exp(-(Rayleigh + aerosol) x air mass), Rayleigh depths 0.0434, 0.0962, 0.2327 at 650, 550, 450 nm, aerosol scaled by wavelength^-1.3.
- `sun_irradiance` = 0.88 x 1361 W/m2 x weighted transmittance; `sun_colour` = transmittance scaled so the top channel is 1.
- `kelvin_to_rgb(K)`: Planck at three wavelengths, 1000 to 40000 K. `ev100(L) = log2(L x 100 / 12.5)`.

This is a trend model (redder and weaker as the sun drops), **not a measured spectrum**: no ozone band shape, no multiple scattering, no sky light.

| Number | Value | Source |
|---|---|---|
| 48 N 11 E, 4 Dec 2026 12:15, UTC+1 | azimuth 182.1, elevation 19.8, air mass 2.93 | `sun` output |
| Its direct sun and colour | 720 W/m2, linear RGB (1.0, 0.8186, 0.512) | `sun` output |
| Midwinter noon at 48 N | about 18.5 degrees, azimuth near 180 | test (within 0.8 and 3 degrees) |
| Air mass | 1.0 overhead, about 3.1 at 18 degrees | test |
| Overhead clear sun (aerosol 0.05) | about 1000 W/m2 (within 150) | test |
| EV of L = 128 cd/m2 | 10 | test |

## The latitude clue

`latitude_for_noon_elevation(el, date) = 90 - el + declination`. The FRST photo's sun stands at about 18.5 degrees (from `bfs-photo-decode`, which rests on the assumed fov 67 and pitch 2.0). Taking 4 December, the formula gives about 49.4 N (by hand from the declination code, about -22.1; the `latitude` command was not run here); the test bounds the answer between 44 and 50. Because the sun is highest at noon, this is a **northern limit**: a lower latitude reaches 18.5 degrees before or after noon. So the sun is consistent with central-European latitudes, roughly 46 to 49 N, but the lower bound is not computed in any file (unverified), and the photo's date, time and place are in no file: **the real place is unknown**. Say so.

## Haze by Koschmieder

- `extinction_from_visibility(V) = -ln(0.02) / V` per metre; `visibility_from_extinction` inverts it.
- `contrast_at(d, beta, c0) = c0 x exp(-beta d)`.
- `fit_extinction([(d, contrast), ...])`: log-linear least squares; needs two or more pairs (test recovers 0.011 to 6 places).

`haze --visibility 400`: extinction 0.00978 per metre; contrast kept at 10 / 50 / 200 / 1000 m: 0.91, 0.61, 0.14, 0.00 (output). Distances for a fit can come from `bfs.photofit` (skill `bfs-photo-fit`): the FRST fit puts the cab at 16.1 m and the worker at 38.3 m.

## Into Blender's sky node

`bfs-photo-light` calibrated `sun_rotation` = the azimuth measured from scene **+y** (within 0.25 degrees), and `sun_elevation` = elevation. lightcalc's azimuth is from north, so scene azimuth = compass azimuth - the camera's compass heading. No function does this subtraction (the lightcalc docstring says sunfit does; it does not), and the FRST camera heading is unknown, so the FRST sky uses the photo's angles (azimuth -9.34, elevation 18.48) directly. `blender_sky_settings(el)` returns air, dust and ozone densities plus the irradiance and colour; its `dust_density` does nothing in Blender 5.2.2 (`bfs-photo-light`).

## What was not done

- The FRST haze density was tuned by eye (build defaults 0.006 in v001, 0.0035 in v003 to v005, 0.0028 in v006 to v008, 0.002 from v009), not set from a fitted extinction. The box's density is also multiplied by a height factor and noise, so it is not directly a Koschmieder extinction (unverified equivalence).
- No FRST script imports lightcalc; its sun colour and irradiance were not used for the lamp or sky.

## Lessons

- Two azimuth frames: map (from north) here, scene (+y) in `sunfit` and the sky node. Convert with the camera heading or the sun lands on the wrong side.
- The noon latitude is a limit, not an answer; it also inherits every error of the assumed lens and pitch.
- `sun_colour` is normalised: strength is `sun_irradiance`, a separate number.
- A setting the sky node lacks (`dust_density`) is silently ignored; read nodes back.

## Limits

- One clear-sky model: no clouds, no sky radiance, no ground bounce.
- The aerosol depth (default 0.08) is a guess unless measured.
- Koschmieder assumes uniform haze along the line of sight; valley mist is not uniform.
- EV gives a camera exposure for real luminance; Blender's exposure under AgX still needs the probe in `bfs-photo-light`.
