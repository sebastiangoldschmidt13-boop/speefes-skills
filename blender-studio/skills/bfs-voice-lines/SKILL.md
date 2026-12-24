---
name: bfs-voice-lines
description: "Make voice lines, mouth curves and idle motion for Blender Studio shots with voicelab: list voices, speak a numbered line into the project with its json sidecar, turn a wav into a jaw and lip-round curve, make seeded breath, head and blink curves, and check the curve files against their schemas. Use when a film shot needs dialogue or narration, lip-sync, idle breathing and blinks, or a new voice. Voice downloads and voice weights are an owner ask. Voices are synthetic: no cloning of real people."
---

# Blender Studio: voice lines

`voicelab` turns text into a wav, a wav into a mouth curve, and a length of time into idle motion. The curves are plain JSON that `bfs-scene-animation` applies to the jaw, head and eyelids. The working backend today is Windows SAPI.

## When to use

- A shot needs a spoken line: dialogue or narration.
- A character must lip-sync to a line.
- A standing character needs to breathe, blink and drift a little.
- Somebody wants a better voice: write the ask, do not download.

## Steps

1. `python -m voicelab voices` lists the backends and voices.
2. `python -m voicelab line --project IKF --scene 1 --shot 10 --index 1 --text "..." [--voice "..."] [--rate -2..10]` writes `audio\vo\IKF_SC01_SH010_vo_001.wav` and its `.json` sidecar. Fill `Templates/Voice-Line-Card`: text, voice, backend, rate, who approved it.
3. `python -m voicelab mouth <wav> --fps 24 --out <json>` makes the mouth curve.
4. `python -m voicelab idle --seconds 6 --fps 24 --seed 1 --out <json>` makes the idle curves. The seed makes it repeatable.
5. Check each curve file: `python skills\bfs-voice-lines\tools\check_curve.py <json>`. Add `--metrics` on an idle file to read `blink_interval_s` and `breath_rate_hz` for the realism check.
6. Apply the curves in the shot (`bfs-scene-animation`), then measure `jaw_sync_ms` and run `bfs-realism-harness`.
7. The owner listens. Claude cannot hear: no verdict on how a voice sounds comes from here.

## Curve schemas

```
mouth: {"schema":"bfs.anim-curve.v1","fps":24,"frames":N,"duration_s":x,"jaw_open":[0..1 per frame],"round":[0..1 per frame],"source":"file.wav","backend":"sapi"}
idle:  {"schema":"bfs.idle.v1","fps":24,"frames":N,"breath":[...],"head_yaw_deg":[...],"head_pitch_deg":[...],"blinks":[frame numbers],"seed":1}
```

## Rules

- Voice downloads need the owner's yes: write the ask with filename, source, size and licence (Rule R9, Guardrails 2). Neural voice weights are listed in the vault `Voice/Owner-Asks`.
- Voices are synthetic. No real person's voice is copied or cloned without that person's written consent (Guardrails 9). For rights questions about generated audio, use `aim-voice-music`.
- Test audio is PCM written with the `wave` module, never AAC.
- Never overwrite a line: a new take takes the next index.

## Files

- `tools/check_curve.py`, `tests/test_check_curve.py`. Both schemas are checked for length, range and order.

## Limits

- The checker reads the file only. It cannot say whether the mouth matches the words or whether the voice sounds good.
- SAPI is a flat voice. A better one waits on the owner's answer to the voice asks.
