"""Light from physics: where the sun is, what colour and strength it has, how haze hides distance, what exposure a scene needs.

    python -m bfs.lightcalc sun --lat 48 --lon 11 --when 2026-12-04T11:30 [--utc-offset 1]   azimuth, elevation, colour, irradiance
    python -m bfs.lightcalc latitude --elevation 18.5 --date 2026-12-04                       where on Earth the noon sun stands so low
    python -m bfs.lightcalc haze --visibility 400                                             extinction and contrast over distance
    python -m bfs.lightcalc haze --fit "20:0.62,60:0.38,150:0.14"                             extinction from contrast measured at distances

Pure Python (tests: bfs\\tests\\test_lightcalc.py). The sun position is the NOAA low-precision method (about 0.1 degree).
The sun colour and strength come from a plain Rayleigh plus aerosol transmittance over the air mass (Kasten and Young):
they give the trend (redder and weaker as the sun gets low), not a measured spectrum. Haze uses Koschmieder's law.
Azimuth is measured from north, clockwise (east is 90), as in a map. bfs.sunfit.scene_azimuth turns it into the azimuth the
scene uses (to the right of the camera's forward axis) once you know which compass direction the camera looks.
"""

import argparse
import datetime as dt
import math
import sys

SOLAR_CONSTANT = 1361.0          # W/m2 above the atmosphere
ABSORPTION = 0.88                # ozone and water vapour take about this much more out of the beam (a typical share)
RAYLEIGH_TAU = {"r": 0.0434, "g": 0.0962, "b": 0.2327}      # sea level optical depth at 650, 550, 450 nm (0.008735 * lambda^-4.08)
WAVELENGTH_UM = {"r": 0.65, "g": 0.55, "b": 0.45}


class LightError(ValueError):
    pass


# ---------------------------------------------------------------- the sun

def sun_position(lat, lon, when: dt.datetime, utc_offset_hours=0.0):
    """(azimuth from north clockwise, elevation) in degrees for a place and a local time (NOAA low-precision formulas)."""
    day = when.timetuple().tm_yday
    hour = when.hour + when.minute / 60.0 + when.second / 3600.0
    gamma = 2 * math.pi / 365.0 * (day - 1 + (hour - 12) / 24.0)
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(gamma) - 0.032077 * math.sin(gamma) - 0.014615 * math.cos(2 * gamma) - 0.040849 * math.sin(2 * gamma))
    decl = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma) - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
            - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    offset = eqtime + 4 * lon - 60 * utc_offset_hours
    solar_minutes = hour * 60 + offset
    ha = math.radians(solar_minutes / 4 - 180)
    phi = math.radians(lat)
    cos_zen = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(ha)
    zen = math.acos(max(-1.0, min(1.0, cos_zen)))
    elevation = 90.0 - math.degrees(zen)
    az = math.degrees(math.atan2(math.sin(ha), math.cos(ha) * math.sin(phi) - math.tan(decl) * math.cos(phi))) + 180.0
    return az % 360.0, elevation


def declination(date: dt.date) -> float:
    """Solar declination in degrees for a date."""
    day = date.timetuple().tm_yday
    gamma = 2 * math.pi / 365.0 * (day - 1)
    d = (0.006918 - 0.399912 * math.cos(gamma) + 0.070257 * math.sin(gamma) - 0.006758 * math.cos(2 * gamma) + 0.000907 * math.sin(2 * gamma)
         - 0.002697 * math.cos(3 * gamma) + 0.00148 * math.sin(3 * gamma))
    return math.degrees(d)


def latitude_for_noon_elevation(elevation, date: dt.date, northern=True):
    """The latitude where the noon sun on that date stands at that elevation (a clue to where a photo was taken)."""
    decl = declination(date)
    lat = 90.0 - elevation + decl
    return lat if northern else -(90.0 - elevation - decl)


def air_mass(elevation) -> float:
    """Relative optical air mass (Kasten and Young 1989); about 1 overhead, about 3.2 at 18 degrees."""
    if elevation <= -1.0:
        return float("inf")
    e = max(elevation, 0.0)
    return 1.0 / (math.sin(math.radians(e)) + 0.50572 * (e + 6.07995) ** -1.6364)


def transmittance(elevation, aerosol_tau=0.08):
    """Per-channel direct-sun transmittance through the atmosphere: {"r","g","b"} each between 0 and 1."""
    m = air_mass(elevation)
    out = {}
    for ch, tau in RAYLEIGH_TAU.items():
        aer = aerosol_tau * (WAVELENGTH_UM[ch] / 0.55) ** -1.3
        out[ch] = math.exp(-(tau + aer) * m)
    return out


def sun_irradiance(elevation, aerosol_tau=0.08) -> float:
    """Direct sun on a surface facing the sun, W/m2 (about 1000 near noon in clear summer air, much less when low)."""
    t = transmittance(elevation, aerosol_tau)
    return ABSORPTION * SOLAR_CONSTANT * (0.45 * t["r"] + 0.30 * t["g"] + 0.25 * t["b"]) if elevation > 0 else 0.0


def sun_colour(elevation, aerosol_tau=0.08):
    """Linear RGB of the direct sun, scaled so the brightest channel is 1: a warm sun when low, nearly white when high."""
    t = transmittance(elevation, aerosol_tau)
    # the sun's own spectrum is close to flat across the three bands
    top = max(t.values())
    return tuple(round(t[c] / top, 4) for c in "rgb")


def kelvin_to_rgb(kelvin):
    """Linear RGB (brightest channel 1) of a black body at a temperature, 1500 to 15000 K (Planck at three wavelengths)."""
    if not 1000 <= kelvin <= 40000:
        raise LightError("temperature between 1000 and 40000 K")
    c2 = 0.014388
    vals = []
    for lam in (0.65e-6, 0.55e-6, 0.45e-6):
        vals.append(1.0 / (lam ** 5 * (math.exp(c2 / (lam * kelvin)) - 1.0)))
    top = max(vals)
    return tuple(round(v / top, 4) for v in vals)


def ev100(luminance_cd_m2) -> float:
    """Exposure value (ISO 100) that places a scene of this average luminance at middle grey: EV = log2(L * 100 / 12.5)."""
    return math.log2(luminance_cd_m2 * 100.0 / 12.5)


# ---------------------------------------------------------------- haze

def extinction_from_visibility(visibility_m, contrast=0.02) -> float:
    """Koschmieder: extinction coefficient per metre for a visibility (the distance at which contrast falls to 2 percent)."""
    if visibility_m <= 0:
        raise LightError("visibility must be positive")
    return -math.log(contrast) / visibility_m


def visibility_from_extinction(beta, contrast=0.02) -> float:
    return -math.log(contrast) / beta


def contrast_at(distance_m, beta, contrast0=1.0) -> float:
    """Apparent contrast of something at a distance: contrast0 * exp(-beta d)."""
    return contrast0 * math.exp(-beta * distance_m)


def fit_extinction(samples) -> float:
    """Extinction from (distance, contrast) pairs measured in a picture (log-linear least squares through contrast = c0 exp(-b d))."""
    pts = [(d, c) for d, c in samples if c > 0]
    if len(pts) < 2:
        raise LightError("need at least two (distance, contrast) pairs")
    n = len(pts)
    sx = sum(d for d, _ in pts)
    sy = sum(math.log(c) for _, c in pts)
    sxx = sum(d * d for d, _ in pts)
    sxy = sum(d * math.log(c) for d, c in pts)
    slope = (n * sxy - sx * sy) / (n * sxx - sx * sx)
    return -slope


def blender_sky_settings(elevation, aerosol_tau=0.08):
    """Starting values for a Blender single-scattering sky: air and dust densities and the sun strength share, from the haze."""
    # (the Blender 5.2 single-scattering sky node has no dust setting: the aerosol only shows in the sun numbers here)
    return {"air_density": 1.0, "ozone_density": 1.0,
            "sun_irradiance_w_m2": round(sun_irradiance(elevation, aerosol_tau), 1), "sun_colour": sun_colour(elevation, aerosol_tau)}


# ---------------------------------------------------------------- command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.lightcalc")
    sub = ap.add_subparsers(dest="command", required=True)
    s = sub.add_parser("sun")
    s.add_argument("--lat", type=float, required=True)
    s.add_argument("--lon", type=float, required=True)
    s.add_argument("--when", required=True, help="local time, 2026-12-04T11:30")
    s.add_argument("--utc-offset", type=float, default=0.0)
    s.add_argument("--aerosol", type=float, default=0.08)
    l = sub.add_parser("latitude")
    l.add_argument("--elevation", type=float, required=True)
    l.add_argument("--date", required=True)
    h = sub.add_parser("haze")
    h.add_argument("--visibility", type=float)
    h.add_argument("--fit", help="distance:contrast pairs, e.g. 20:0.62,60:0.38,150:0.14")
    args = ap.parse_args(argv)
    try:
        if args.command == "sun":
            when = dt.datetime.fromisoformat(args.when)
            az, el = sun_position(args.lat, args.lon, when, args.utc_offset)
            print(f"azimuth {az:.1f} deg from north, elevation {el:.1f} deg, air mass {air_mass(el):.2f}")
            print(f"direct sun {sun_irradiance(el, args.aerosol):.0f} W/m2, colour (linear RGB) {sun_colour(el, args.aerosol)}")
            return 0
        if args.command == "latitude":
            lat = latitude_for_noon_elevation(args.elevation, dt.date.fromisoformat(args.date))
            print(f"a noon sun at {args.elevation} deg on {args.date} stands over latitude {lat:.1f} N (or the mirror latitude south in the other season)")
            return 0
        if args.fit:
            samples = [tuple(float(v) for v in item.split(":")) for item in args.fit.split(",")]
            beta = fit_extinction(samples)
        elif args.visibility:
            beta = extinction_from_visibility(args.visibility)
        else:
            raise LightError("give --visibility or --fit")
        print(f"extinction {beta:.5f} per metre, visibility {visibility_from_extinction(beta):.0f} m; "
              f"contrast kept at 10 / 50 / 200 / 1000 m: " + ", ".join(f"{contrast_at(d, beta):.2f}" for d in (10, 50, 200, 1000)))
        return 0
    except (LightError, ValueError) as error:
        print(f"lightcalc: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
