# Lighting card

One card per lit shot or scene. The rig comes from `data\presets\lighting.json`.

## Shot

- Project, scene, shot:
- Style id:
- Rig id:

## Lights

| Role | Azimuth deg | Elevation deg | Distance m | Size m | Kelvin name and value | Relative | Energy W |
|---|---|---|---|---|---|---|---|
| Key | | | | | | | |
| Fill | | | | | | | |
| Rim | | | | | | | |

Energy W = reference_key_w * relative * (distance_m / reference_distance_m) ** 2.

## Checks

- Key to fill ratio in stops, log2(key relative / fill relative):
- All lights in one kelvin family, or the declared contrast:
- Mean luma of a test frame (ffmpeg signalstats YAVG, 8-bit):
- Fraction of clipped pixels at 250 or above:
- Fraction of crushed pixels at 5 or below:

## Not verified

- (golden-hour and several kelvin values are unverified; say which this card uses)

## Owner's decision

- (yes, or the list of changes)
