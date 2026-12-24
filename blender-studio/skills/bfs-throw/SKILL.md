---
name: bfs-throw
description: "Throw a held prop or weapon so it stays in the hand until the release frame, then flies under gravity, hits its target, sticks and rings; measure the hand to grip gap on every frame. Use when the user says an item must really be thrown, leave the hand, fly, hit, stick or wobble, or asks to check a throw or a hold."
---

# Blender Studio: thrown things that really leave the hand

Run from `<blender-studio>`. Blender headless only.

```
python -m bfs.throw fly   --take <take.json> --release 23 --velocity 1.5,1,-10 --out <new take.json>
python -m bfs.throw fly   --take <take.json> --release 12 --target x,y,z --arrive 16 --length 0.9 --out <new>
python -m bfs.throw stick --take <take.json> --impact 4 --length 0.9 --amp 9 --hz 11 --out <new>
python -m bfs.throw check --take <take.json> --hand R --release 23
```

1. Read the reference frame by frame and note the release frame and the hit frame.
2. Key the arm (wind-up, swing, release, follow through) with the sword keys in the hand up to the release.
3. `fly` rewrites the blade from the release on; across a cut, use a second take whose blade starts in flight.
4. `check`: held means at most 0.08 m before the release; after it the gap must grow. Then build, render and look.
5. A take rebuilt from its file loses any `bfs.animguard fix` done on an older scene: run the fix again.

Limits: flight is a point with a pointing direction under gravity, no air drag and no bounce.
