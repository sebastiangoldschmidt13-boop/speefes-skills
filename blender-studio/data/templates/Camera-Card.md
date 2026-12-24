# Camera card

One card per shot camera. Values come from `data\presets\cameras.json`. Fill it before layout, update it when the camera changes.

## Shot

- Project, scene, shot (for example IKF SC01 SH010):
- Style id (from `data\styles\`):
- Subject and subject height in metres:

## Camera

- Lens in mm (one of 16, 24, 35, 50, 85, 135):
- Horizontal field of view in degrees (2 * atan(18 / lens)):
- Shot size code (EWS, WS, MS, MCU, CU, ECU) and its subject_fill:
- Camera distance in metres, from `d = subject_height_m / (subject_fill * 2 * tan(vfov / 2))`:
- Azimuth and elevation in degrees:
- Movement (static, dolly-in, dolly-out, push-in-slow) and frame count at 24 fps:
- Shutter: 180 degrees (1/48 s at 24 fps) unless stated:

## Composition checks

- Headroom as a fraction of frame height (8 to 12 percent for medium and closer):
- Thirds position of the subject:
- 180-degree side of the axis (left or right of the line):
- Screen direction of the main motion (left to right, right to left):
- Lead room (more space ahead than behind: yes or no):

## Evidence

- Stage report file and the distance it reports:
- Result of the shot grammar checks (paste the summary line or note "by reading"):

## Not verified

- (what was not checked, and why)

## Owner's decision

- (yes, or the list of changes)
