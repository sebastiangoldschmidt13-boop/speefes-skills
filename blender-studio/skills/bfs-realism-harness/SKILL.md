---
name: bfs-realism-harness
description: "Check a Blender Studio animation against a realism tier: realistic or stylised. Reads a metrics JSON (walk_speed_mps, foot_slide_m, jaw_sync_ms, blink_interval_s, blink_duration_ms, breath_rate_hz, loop_closure_m and more) and reports pass, warn or fail per metric against the tiers file, with the basis of every threshold. Use when a shot or cycle must be checked for foot slide, lip-sync offset, blink and breath rates, loop pops or walk speed, when choosing a tier, or when the proof pack needs the realism report. Not for Roblox map layouts: use roblox-realism-check."
---

# Blender Studio: realism harness

A harness turns "does it look real" into numbers with a stated basis, and says plainly what it cannot see. It compares numbers somebody measured against a tier. It never looks at the animation: the owner's eye is the last gate.

## When to use

- After a shot or a cycle is animated and measured.
- Choosing the tier for a project (Rule R7).
- Writing the realism report that goes in the shot card and the handoff packet.

## Tiers

| Tier | For | Notes |
|---|---|---|
| `realistic` | human proportions, a film that reads as real; the default | aliases: human, grounded |
| `stylised` | Minecraft or Roblox proportion characters | aliases: blocky. Looser foot slide and lip sync |

A tier above the default needs the owner's yes (R7).

## Gates, in order

1. Scale and names: metres, standard bone names, file name passes `python -m bfs check-name`.
2. Loop closure: no pop where a cycle repeats (`loop_closure_m`).
3. Contact: no foot slide while planted (`foot_slide_m`), speed matches the steps (`step_cadence_error_pct`, `walk_speed_mps`).
4. Face: lip-sync offset (`jaw_sync_ms`), blink rate and length, breath rate.
5. The owner's eye and ear. No tool passes this gate.

## Steps

1. Measure. Write a metrics file: `{"metrics": {"foot_slide_m": 0.004, "jaw_sync_ms": 20, ...}}`. `bfs-voice-lines` can read `blink_interval_s` and `breath_rate_hz` out of an idle curve file with `check_curve.py --metrics`. Foot slide and speed come from a measuring script run through `python -m bfs blender run`.
2. Run `python skills\bfs-realism-harness\tools\realism_check.py --tier realistic metrics.json`. Exit 0 is pass or warn, 1 is fail, 2 is a usage error or nothing measured.
3. Fix every fail. Write a reason beside every warn. Put the report in `Templates/Realism-Check`.
4. `--list-tiers` prints every threshold with its basis. `--json` gives the same report as data.

## Thresholds

- They live in `references/tiers.json`. Each carries its basis: sourced, secondary (a summary was read, not the primary), or a house starting value, unverified. Values were set from the vault `Research/Realism-Facts` on 2026-11-29. Where it says unverified, the number is ours.
- A metric that is not measured is reported "not measured", never as a pass. A metric with no threshold is reported "not checked".
- Lip-sync sign: positive means the sound is early, negative means late (ITU-R BT.1359-1 convention). At 24 fps one frame is 41.7 ms.

## Files

- `tools/realism_check.py`, `references/tiers.json`, `tests/test_realism_check.py`.

## Limits

- It cannot measure. It cannot see foot slide or hear lip-sync: another script measures, this one judges the number.
- Not verified in Realism-Facts: hip bounce, arm swing amplitude, chest amplitude of a breath, a film-industry tolerance for foot slide. No gate exists for them.
- Foot-slide limits for stylised characters are not scaled by a measured leg length.
