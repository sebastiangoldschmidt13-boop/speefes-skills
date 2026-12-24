---
name: bfs-efx-effects
description: "Make and check the Blender Studio effects library: visual and particle effects (dust, sparks, smoke, flashes, muzzle flash) from data files, each paired with one of our own synth sounds. Use when a shot needs an effect, when an effect is added or checked, or when a sound must match an effect."
---

# Effects: VFX, EFX and their sounds

Each effect is a data file in `data\efx\`. A headless Blender build makes it, a still shows it, and a paired sound from our own synth studio goes with it. Nothing here is a physics simulation: a particle effect is a designed look, not a simulated one.

## When to use

- A shot needs dust, sparks, smoke, a flash or a muzzle flash.
- An effect is added to the library, or an existing one is changed.
- A sound must be matched to an effect.

## Steps

1. Pick an effect from `data\efx\`. Read its trigger, its size and its paired sound.
2. Build a still: `bfs\blender\efx.py` builds one effect at the origin headless. The proof tool is `bfs\efx_proof.py`; its stills go to `renders\proof\efx\`.
3. Check the still with `bfs\efx_proof.py` measurements: mean luma and non-background pixels against the reference. Then look at the still yourself and say what you see in words.
4. Render the paired sound: `python -m sfxlab synth <preset> --out <file>`, then `python -m sfxlab check <file>`. The paired preset must exist in `sfxlab\recipes.py`.
5. Run `python -m unittest discover -s bfs\tests -v`. The efx tests check that every effect has its keys and a paired preset that exists.

## Limits

- The dust effects are soft scattered particles. The first versions looked like solid lumps and were rebuilt.
- No effect has been listened to. A passing check proves only that no fault was found; the owner's ear decides.
- Motion over time is not judged by these stills.

Links: Effects library.
