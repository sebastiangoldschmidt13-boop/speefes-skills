---
name: bfs-sound-sync
description: "Compare the audio of our film with the audio of the reference: hit times matched one to one with their offset in frames, hits missing or extra, how far the nearest hit is from chosen picture impact frames, and the octave-band balance. Use when the user says the sound is off, the hits are not on the frames, an impact has no sound, or the mix sounds thinner or heavier than the reference, and before sending a film with new sound."
---

# Blender Studio: sound sync: do our hits land when the reference's hits, and is the balance alike

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.soundsync --reference <reference video> --ours <our film.mp4 or wav> [--impacts 510,609,709] [--fps 30] [--tolerance 0.1]
```

Both soundtracks are read mono at 22.05 kHz (ffmpeg decodes; nothing is written but the result file in `projects\_logs\soundsync\`). A spectral-flux curve (how fast the sound gets louder, band by band, in log level) is peak-picked into hit times. Each strong reference hit is matched to the nearest hit of ours within the tolerance, one to one:

- **matched**: with its offset in frames (negative = ours is early); median, mean, 90% and how many are on the frame (within 1).
- **missing**: a strong reference hit with nothing of ours near it, strongest first, with the film frame.
- **extra**: hits of ours with no reference hit.
- **impacts**: for each picture frame you name, how many frames away the nearest hit is in the reference and in ours.
- **balance**: long-term octave bands (62 Hz to 8 kHz), ours minus the reference with the overall level taken out; a band 6 dB or more off is named.

Exit code 1 when a strong reference hit is missing or the median offset is over a frame; 2 when it could not run.

This measures timing and spectral shape, not how it sounds: a matching hit can sound wrong, a missing one can be a deliberate silence, and the loudness curve is `bfs.match`'s job. The reference audio is only measured, never copied. The hit finder counts music beats as hits too, so a busy reference gives many missing; read the strongest ones and the impact frames first. The thresholds (100 ms, 6 dB, strong = 25% of the strongest) are our starting values.

Checked on `REMS_remake_v008.mp4` against the reference: 56 reference hits, 13 matched within 100 ms; at two of three chosen impact frames ours had a hit within one frame, at the third ours had none within a second; the 500 Hz band was 10 dB heavier than the reference. Not listened to.
