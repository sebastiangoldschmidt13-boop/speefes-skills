---
name: bfs-video-motion-check
description: Check a reference video and its BVH motion before it goes onto a character rig. Use when a request needs a person's movement taken from a video (Roblox capture, Uthana or another mocap source). Runs probe on the clip and bvh on the motion file; reports, never edits.
---

# bfs-video-motion-check

Tool: `tools/videomotion/videomotion.py` (tests: `test_videomotion.py`, 8 pass).

## Steps

1. Probe the clip: `python tools/videomotion/videomotion.py probe <clip.mp4>`.
   - FAIL: no video stream, or no duration. Stop and re-export.
   - WARN over 15 s: cut the clip for Roblox capture (limit from a 2022 devforum post; re-check the current docs before relying on it).
   - WARN under 24 fps.
2. After a motion file exists: `python tools/videomotion/videomotion.py bvh <motion.bvh>`.
   - FAIL frame-count: header and data differ. Re-export.
   - FAIL bad-rows: NaN or a wrong channel count. Re-export.
   - Root drift is printed in file units. Read it against the clip; do not judge it here.
3. Review by eye: foot slide and jitter are not measured by this tool.

## Rules

- Footage of a real person leaves the machine only with the owner's yes.
- Never send Mixamo raw files into a pack or template.
- Report the JSON, and say what was not checked (feet, jitter, look).
