---
name: bfs-data-presets
description: "Use and extend the Blender Studio data: named styles, lighting rigs, lenses and shot sizes, physics presets, the licensed asset catalogue, frameworks and card templates, and the validator that checks them. Use when choosing a style for a shot, adding a preset, checking an asset's licence, or validating the data files."
---

# Data: presets, styles, catalogue

The data folder holds the named choices a shot draws on. Every number carries its source or the word `unverified`. A file that breaks a cross-reference fails the validator.

## When to use

- Choosing a style, rig, lens or physics preset for a shot.
- Adding or changing a preset, or a candidate asset.
- Checking an asset's licence before it goes near a shipped shot.
- Validating the data after an edit.

## Files

- `data\presets\cameras.json` (lenses, shot sizes, moves), `lighting.json` (kelvin names and rigs), `composition.json` (thirds, headroom, eyeline).
- `data\styles\<id>.json`: eleven styles, each naming a lens, a shot default, a rig and a physics preset. Tier is `realistic` or `stylised`.
- `data\physics\<id>.json`: falling body, cloth, hair, rigid prop, and two world presets.
- `data\assets\catalog.json`: candidate assets with `licence`, `commercial_ok` and `status`. Mixamo stays `unknown` until its terms are read.
- `data\frameworks\*.md`: the production pipeline, shot grammar, animation quality bar, lighting craft, sound mix and realism gates.
- `data\templates\*.md`: card templates for camera, lighting, style, physics and asset.
- `data\research\*.md`: the sourced research the numbers come from.

## Steps

1. Pick a style from `data\styles\`. Read its lens, rig and physics preset.
2. Validate: `python data\tools\check_data.py` (add `--vault "<vault Data folder>"` to check the vault copy too). It must print `PASS` with zero errors.
3. To add a style: copy the schema of an existing one, name a rig and a physics preset that exist, and give every number a source or mark it `unverified`. Then validate.
4. To add an asset: set its licence from the source's own terms page. `commercial_ok` is `null` until someone has read the terms.

## Rules

- No uncanny or AI-look style exists. The owner dropped that look on 2026-11-29.
- A number with no source is written `unverified` and is not used in a preset as if it were sourced.
- The walk cycle is frames per two-step cycle at 24 fps. Steps per minute = 2880 / frames, kept within the sourced 100 to 120 range.

## Limits

- Golden-hour colour temperature (3500 K) is unsourced. The research found 1850 K in one table, which is not the same quantity.
- The licence list has no GPL entry; Rigify is recorded as `unknown`.
- Blender 5.2 manual defaults were not readable (HTTP 403).

Links: Data, Frameworks.
