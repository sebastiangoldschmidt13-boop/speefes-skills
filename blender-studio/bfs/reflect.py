"""Reflections: Fresnel, mirror images, glints and puddles. The geometry behind "why does the wet ground shine there".

    python -m bfs.reflect fresnel --ior 1.333 --angles 0,30,60,80,88      reflectance of water against viewing angle
    python -m bfs.reflect puddle --cam fov,pitch,height --point x,y,z [--plane 0.0] [--size 900,1600]
                                                                 the pixel where a world point shows in a flat puddle
    python -m bfs.reflect glint --sun-az -9.3 --sun-el 18.5 --view-az 180 --view-el 5      the surface normal that glints
                                                 (view-az/el: the direction FROM the ground point BACK TO the camera: for a camera looking
                                                 +y that is azimuth 180 and a small positive elevation)

Pure Python and numpy (tests: bfs\\tests\\test_reflect.py). Angles in degrees; world axes as bfs.sunfit (x right, y forward,
z up). A calm puddle is a plane mirror: it shows the world upside down about the water plane, and the share of light it
reflects rises steeply as the viewing angle gets shallower (Fresnel), which is why low sun on wet ground glares.
"""

import argparse
import math
import sys

import numpy as np

from . import sunfit


class ReflectError(ValueError):
    pass


def fresnel_dielectric(angle_deg, ior):
    """Unpolarised reflectance of a smooth surface for light arriving at angle_deg from the SURFACE NORMAL (0 straight on, 90
    grazing); ior of the second medium against air."""
    ci = math.cos(math.radians(angle_deg))
    si2 = 1.0 - ci * ci
    st2 = si2 / (ior * ior)
    if st2 >= 1.0:
        return 1.0
    ct = math.sqrt(1.0 - st2)
    rs = ((ci - ior * ct) / (ci + ior * ct)) ** 2
    rp = ((ior * ci - ct) / (ior * ci + ct)) ** 2
    return 0.5 * (rs + rp)


def fresnel_schlick(angle_deg, f0):
    """Schlick's approximation: f0 + (1 - f0)(1 - cos)^5; close to the exact curve for dielectrics."""
    return f0 + (1.0 - f0) * (1.0 - math.cos(math.radians(angle_deg))) ** 5


def brewster_angle(ior) -> float:
    """The angle from the normal where one polarisation is not reflected at all (degrees)."""
    return math.degrees(math.atan(ior))


def reflect_vector(incident, normal):
    """Mirror direction of an incident direction about a unit normal."""
    i, n = np.asarray(incident, float), np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    return i - 2.0 * (i @ n) * n


def mirror_point(point, plane_point, plane_normal):
    """The image of a point in a plane mirror."""
    p, q, n = np.asarray(point, float), np.asarray(plane_point, float), np.asarray(plane_normal, float)
    n = n / np.linalg.norm(n)
    return p - 2.0 * ((p - q) @ n) * n


def puddle_pixel(cam, world_point, water_z=0.0):
    """The pixel where a point above the ground shows in a calm puddle at height water_z: where the mirror image of the point
    (below the water) is seen. None when that image is not in front of the camera."""
    img = mirror_point(world_point, (0.0, 0.0, water_z), (0.0, 0.0, 1.0))
    px = sunfit.pixel_of(cam, [img])[0]
    return None if not np.all(np.isfinite(px)) else (float(px[0]), float(px[1]))


def view_angle_from_normal(cam_height_above_water, distance) -> float:
    """The angle from the vertical normal at which the camera sees a flat water point at ground distance: grows toward 90 far away."""
    return math.degrees(math.atan2(distance, cam_height_above_water))


def glint_normal(sun_az, sun_el, view_az, view_el):
    """The surface normal a tiny facet needs to send the sun into the eye: the half vector of the direction to the sun and the
    direction back to the viewer. Azimuths are to the right of +y, elevations up, all in degrees (view_* is the direction FROM
    the surface TO the viewer)."""
    def vec(az, el):
        a, e = math.radians(az), math.radians(el)
        return np.array([math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)])
    h = vec(sun_az, sun_el) + vec(view_az, view_el)
    if np.linalg.norm(h) < 1e-9:
        raise ReflectError("the sun is straight behind the viewer's line: no half vector")
    return h / np.linalg.norm(h)


def tilt_of_normal(normal) -> float:
    """Degrees a normal leans from straight up: the tilt a wet or rippled surface needs for a glint."""
    n = np.asarray(normal, float)
    return math.degrees(math.acos(max(-1.0, min(1.0, n[2] / np.linalg.norm(n)))))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.reflect")
    sub = ap.add_subparsers(dest="command", required=True)
    f = sub.add_parser("fresnel")
    f.add_argument("--ior", type=float, default=1.333)
    f.add_argument("--angles", default="0,30,60,80,88")
    p = sub.add_parser("puddle")
    p.add_argument("--cam", required=True)
    p.add_argument("--point", required=True)
    p.add_argument("--plane", type=float, default=0.0)
    p.add_argument("--size", default="900,1600")
    g = sub.add_parser("glint")
    for k in ("sun-az", "sun-el", "view-az", "view-el"):
        g.add_argument("--" + k, type=float, required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "fresnel":
            for a in (float(v) for v in args.angles.split(",")):
                print(f"{a:5.1f} deg from the normal: exact {fresnel_dielectric(a, args.ior):.3f}, Schlick {fresnel_schlick(a, ((args.ior - 1) / (args.ior + 1)) ** 2):.3f}")
            return 0
        if args.command == "puddle":
            fov, pitch, height = (float(v) for v in args.cam.split(","))
            size = tuple(int(v) for v in args.size.split(","))
            cam = sunfit.CameraModel(position=(0.0, 0.0, height), pitch=pitch, fov_v=fov, size=size)
            px = puddle_pixel(cam, tuple(float(v) for v in args.point.split(",")), args.plane)
            print("not in view" if px is None else f"the reflection shows at pixel {px[0]:.0f}, {px[1]:.0f}")
            return 0
        n = glint_normal(args.sun_az, args.sun_el, args.view_az, args.view_el)
        print(f"normal {tuple(round(float(v), 3) for v in n)}, tilted {tilt_of_normal(n):.1f} deg from straight up")
        return 0
    except (ReflectError, ValueError) as error:
        print(f"reflect: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
