# Examples

- The six clips in `../tools/arcade_motion.py` (written with `write`) pass the Blender Studio clip maths.
- `loop-does-not-close.json`: fails on purpose. A loop clip whose last frame differs from its first, so the check
  prints `FAIL ... loop closes with error ...` and exits 1.
