"""Camera and sun from a photo: which way a picture point looks, where a ground point lands, and the sun's angles.

Pure Python, no Blender (tested in bfs\\tests\\test_sunfit.py). World axes: x right, y forward, z up, metres; the camera
looks along +y when yaw and pitch are 0; positive pitch looks up; positive yaw turns to the right (towards +x).
Pictures are in pixels, (0, 0) at the top left, x to the right, y down.

A single photo does not tell the lens: the vertical field of view is an input (a phone's main camera is about 65 to 70
degrees along the long side of a portrait picture). Everything here follows from it, so say which one you used.

    camera_rays(...)            unit direction in the world for pixels
    pixel_of(...)               the pixel where a world point lands
    ground_point(...)           the world point on a plane (default the ground z = 0) that a pixel looks at
    sun_angles(...)             sun azimuth (from +y, to the right) and elevation for a sun pixel
    scene_azimuth(...)          a compass azimuth (bfs.lightcalc) turned into that scene azimuth
    blender_sun_euler(...)      rotation for a Blender sun lamp that shines FROM that direction
    blender_camera(...)         lens, sensor, location and rotation to give a Blender camera the same view
"""

import math

import numpy as np


class CameraModel:
    """A pinhole camera: position, yaw and pitch in degrees, vertical field of view in degrees, picture size in pixels."""

    def __init__(self, position=(0.0, 0.0, 1.55), yaw=0.0, pitch=0.0, fov_v=67.0, size=(900, 1600)):
        self.position = np.array(position, dtype=float)
        self.yaw, self.pitch, self.fov_v, self.size = float(yaw), float(pitch), float(fov_v), tuple(size)
        self.focal_px = (size[1] / 2.0) / math.tan(math.radians(fov_v) / 2.0)

    def basis(self):
        """(right, forward, up) unit vectors of the camera in the world."""
        yaw, pitch = math.radians(self.yaw), math.radians(self.pitch)
        forward = np.array([math.sin(yaw) * math.cos(pitch), math.cos(yaw) * math.cos(pitch), math.sin(pitch)])
        right = np.array([math.cos(yaw), -math.sin(yaw), 0.0])
        up = np.cross(right, forward)
        return right, forward, up

    @property
    def fov_h(self):
        return math.degrees(2 * math.atan((self.size[0] / 2.0) / self.focal_px))


def camera_rays(cam, pixels) -> np.ndarray:
    """Unit world directions (N, 3) for pixels (N, 2) as (x, y)."""
    px = np.atleast_2d(np.asarray(pixels, dtype=float))
    right, forward, up = cam.basis()
    cx, cy = cam.size[0] / 2.0, cam.size[1] / 2.0
    a = (px[:, 0] - cx) / cam.focal_px
    b = -(px[:, 1] - cy) / cam.focal_px
    d = forward[None, :] + a[:, None] * right[None, :] + b[:, None] * up[None, :]
    return d / np.linalg.norm(d, axis=1, keepdims=True)


def pixel_of(cam, points):
    """Pixel (x, y) for world points (N, 3); NaN for points behind the camera."""
    pts = np.atleast_2d(np.asarray(points, dtype=float)) - cam.position[None, :]
    right, forward, up = cam.basis()
    depth = pts @ forward
    with np.errstate(divide="ignore", invalid="ignore"):
        x = cam.size[0] / 2.0 + cam.focal_px * (pts @ right) / depth
        y = cam.size[1] / 2.0 - cam.focal_px * (pts @ up) / depth
    bad = depth <= 1e-9
    x[bad] = np.nan
    y[bad] = np.nan
    return np.stack([x, y], axis=1)


def ground_point(cam, pixel, z=0.0):
    """The world point at height z that a pixel looks at, or None when it looks at or above the horizon."""
    d = camera_rays(cam, [pixel])[0]
    if d[2] >= -1e-9:
        return None
    t = (z - cam.position[2]) / d[2]
    return cam.position + t * d


def sun_angles(cam, sun_pixel):
    """(azimuth degrees from +y towards +x, elevation degrees) of the sun seen at a pixel."""
    d = camera_rays(cam, [sun_pixel])[0]
    return math.degrees(math.atan2(d[0], d[1])), math.degrees(math.asin(max(-1.0, min(1.0, d[2]))))


def scene_azimuth(compass_azimuth, camera_heading):
    """The sun azimuth the scene uses (degrees to the right of the camera's forward axis +y, as sun_angles gives) from a compass
    azimuth (from north, clockwise; bfs.lightcalc) and the compass direction the camera looks (its heading)."""
    return (compass_azimuth - camera_heading + 180.0) % 360.0 - 180.0


def sun_vector(azimuth, elevation):
    """Unit vector pointing TO the sun."""
    az, el = math.radians(azimuth), math.radians(elevation)
    return np.array([math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)])


def blender_sun_euler(azimuth, elevation):
    """XYZ Euler (radians) for a Blender sun lamp whose light comes from that direction (a sun lamp shines down its -Z)."""
    to_sun = sun_vector(azimuth, elevation)
    z = to_sun                                    # the lamp's +Z points at the sun
    x = np.cross([0.0, 0.0, 1.0], z)
    if np.linalg.norm(x) < 1e-9:
        x = np.array([1.0, 0.0, 0.0])
    x /= np.linalg.norm(x)
    y = np.cross(z, x)
    m = np.column_stack([x, y, z])
    sy = math.hypot(m[0, 0], m[1, 0])
    if sy > 1e-9:
        ex, ey, ez = math.atan2(m[2, 1], m[2, 2]), math.atan2(-m[2, 0], sy), math.atan2(m[1, 0], m[0, 0])
    else:
        ex, ey, ez = math.atan2(-m[1, 2], m[1, 1]), math.atan2(-m[2, 0], sy), 0.0
    return ex, ey, ez


def blender_camera(cam, sensor_height_mm=36.0):
    """Settings that give a Blender camera this view: sensor fit VERTICAL (the long side of a portrait picture), the lens in
    mm, the location, and the XYZ Euler rotation in radians (a Blender camera looks down its -Z with +Y up)."""
    lens = (sensor_height_mm / 2.0) / math.tan(math.radians(cam.fov_v) / 2.0)
    right, forward, up = cam.basis()
    m = np.column_stack([right, up, -forward])          # camera x = right, camera y = up, camera -z = forward
    sy = math.hypot(m[0, 0], m[1, 0])
    ex, ey, ez = math.atan2(m[2, 1], m[2, 2]), math.atan2(-m[2, 0], sy), math.atan2(m[1, 0], m[0, 0])
    return {"sensor_fit": "VERTICAL", "sensor_height_mm": sensor_height_mm, "lens_mm": lens, "location": tuple(cam.position),
            "rotation_euler": (ex, ey, ez), "fov_v": cam.fov_v, "fov_h": cam.fov_h}


def fit_pitch_to_horizon(fov_v, size, horizon_y):
    """Pitch (degrees, positive looks up) that puts the horizon at pixel row horizon_y."""
    f = (size[1] / 2.0) / math.tan(math.radians(fov_v) / 2.0)
    return math.degrees(math.atan((horizon_y - size[1] / 2.0) / f))
