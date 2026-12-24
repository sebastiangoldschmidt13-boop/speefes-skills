# Physics card

One card per file in `data\physics\`, or per object where a shot overrides a preset.

## Identity

- Preset id (equals the file name without .json):
- What it is for (falling object, fabric, hair, prop):
- Object in the shot and its real mass in kg:

## Values

- Gravity in m/s2:
- Rigid body: mass_kg, friction, bounce, linear_damping, angular_damping, collision_margin_m, collision_shape:
- Cloth or hair: quality_steps, mass, stiffness values, damping values, air_damping:

## Basis

| Field | Basis (sourced, secondary, blender-default, unverified) | Reference |
|---|---|---|
| | | |

## Checks

- Fall time for a drop of h metres: t = sqrt(2 h / g); frames at 24 fps = 24 * t. Measured frames:
- Does the object rest without jitter (yes or no, frame range checked):
- Does cloth or hair clip into the body (yes or no):
- `python data\tools\check_data.py` summary line:

## Not verified

- (Blender preset values are defaults that simulate stably, not measurements of a real material)

## Owner's decision

- (yes, or the list of changes)
