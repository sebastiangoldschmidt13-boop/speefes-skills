# Style card

One card per style file in `data\styles\`. A new style needs a card and a passing `check_data.py`.

## Identity

- Id (equals the file name without .json):
- Name:
- Tier (realistic or stylised only):
- When to use it:

## Look

- Lens in mm:
- Default shot size:
- Lighting rig id:
- Colour intent:
- Grade notes:

## Motion and physics

- Walk cycle frames (full two-step cycle at 24 fps) and steps per minute (2880 / frames):
- Blink interval range in seconds:
- Physics preset id:

## Audio

- Delivery target:
- Dialogue or mix loudness target in LUFS and its basis:
- Music loudness target in LUFS (house value unless sourced):

## Sources

| Field | Basis (sourced, secondary, blender-default, unverified) | Reference |
|---|---|---|
| | | |

## Checks

- `python data\tools\check_data.py` summary line:

## Not verified

- (every unverified value, listed)

## Owner's decision

- (yes, or the list of changes)
