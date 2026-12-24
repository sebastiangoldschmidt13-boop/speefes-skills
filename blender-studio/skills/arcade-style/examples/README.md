# Examples

- `../tokens.json`: passes. `python ../tools/arcade_style.py check ../tokens.json` prints `0 errors, 8 warnings`.
- `tokens-fail-contrast.json`: fails on purpose. The muted text colour is too light on white for body text, so the
  check prints `ERROR text-muted on surface-card ...` and exits 1.

Run: `python ../tools/arcade_style.py check tokens-fail-contrast.json`
