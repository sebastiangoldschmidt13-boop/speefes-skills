---
name: bfs-standards
description: "Check a Blender Studio shot or film against the studio's standards: every owner rule with the tool that proves it, style identification and style comparison, and verification packs where a second pair of eyes judges every object and character (shape, angle, place, surface, light, blur and fog, seams, steadiness, not AI-looking, our own design). Use when the user asks for a quality check, style check, standards, guidelines, to verify objects or screens or lighting, or before calling any shot or film finished."
---

# Blender Studio: standards, style and verification

Run from `<blender-studio>`. Tools: `bfs\standard.py`, `bfs\style.py`, `bfs\verify.py`. Rules: `data\standards\studio.json`.

## The gate (before "finished")

1. List the rules: `python -m bfs.standard list`.
2. Make verification packs (below) and get verdicts.
3. Run the check:

   `python -m bfs.standard check --take <built take> --layout <layout> --angles <job> [--hand L|R] --video <film> --frames <frames> --reference <ref> --cuts <first frames> --pack <pack> --accepted <accepted.json> --out projects\<CODE>\check\standard_vNNN.json`

4. Exit 0 meets it, 1 a rule failed, 3 incomplete, 2 the check itself failed. **"not run" is never a pass.** Say which rules were not run.

A set made from a layout needs `--layout`, or its wall decorations are reported as flat stand-ins.

## Accepted differences

A difference that is meant (a wide kneel) or that stays on purpose goes in a file, with a reason and who accepted it; the report shows it as accepted. Tell the owner every one.

```json
{"schema": "bs.accepted.v1", "items": [
  {"rule": "body-natural", "match": "knee_splayed", "reason": "the reference's wide kneel", "by": "lead"}]}
```

Never accept: something inside something, a backward joint, a missing sound, a copied symbol or text.

## Style

| Want | Command |
|---|---|
| What is this look? | `python -m bfs.style identify <picture, film or frames> [--from s --to s]` |
| Ours against the reference | `python -m bfs.style compare --ours <...> --reference <...> --ref-from s --ref-to s` |
| Shots that jump away from their neighbours | `python -m bfs.style shots --video <film> --cuts 1,85,... --reference <ref>` (a jump the reference makes too is not a fault) |

It measures brightness, contrast, colour strength, warmth, haze, sharp share, grain and glow. It cannot judge taste.

## Verification packs (eyes)

1. Things job: the angles job of the shot, or `{"things": {"monitor": {"box": [x0,y0,x1,y1]}}}` (picture shares).
2. `python -m bfs.verify pack --ours <film or picture> --reference <ref> --job <job> --times <start>,<middle>,<end> --our-offset <s> --out renders\_checks\<new>` (reference seconds; the offset is where our video starts in the reference's time).
3. First time with a verifier: add `--spoil` to make a known-bad pack, let it judge that, `gather`: use it only if `"trusted": true`.
4. The verifier answers each `verdict_<thing>.json` (brief: `python -m bfs.crew brief --role verifier`). Whoever built a thing never judges it.
5. `python -m bfs.verify gather --pack <folder>`: every fail, doubt, unanswered question; a pass without saying what was seen does not count.
6. Look at the fails yourself, fix in new versions, pack again.

## Limits

- The numbers describe a look; they have passed ugly pictures before. Look.
- A verdict covers only the pictured times and things named in the job. Anything not named is not verified.
- A cheap verifier model misses subtle faults even after calibration (the spoiled pack is an easy test). The lead still looks.
- Owner rules (their characters unchanged, nothing published) are reminders: no tool checks them.
