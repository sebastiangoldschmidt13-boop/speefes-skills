"""Resolve a shot description into a plain plan: camera, lights, per-frame keys. Pure Python, no bpy.

Shot JSON (bs.shot.v1, defined by the stage worker; the addendum has no shot schema). All keys optional
unless marked:

    {
      "schema": "bs.shot.v1",
      "id": "proof-cinematic-mcu",            # used in folder names
      "style": "cinematic-realistic",         # data\\styles\\<id>.json supplies lens_mm, shot_default, lighting_rig
      "lens_mm": 85,                          # overrides the style
      "shot_size": "MCU",                     # key of cameras.json shot_sizes; overrides style.shot_default
      "rig": "cinematic-three-point",         # key of lighting.json rigs; overrides style.lighting_rig
      "movement": "static",                   # key of cameras.json movements
      "frames": 1,                            # rendered frames; a movement is spread across them
      "motion_style": "smooth",               # optional key of data\\presets\\motion-styles.json: locked, smooth, steady,
                                              # handheld-subtle. Default none (the movement preset alone). "fps" (24) and
                                              # "seed" (1) set the time base and the noise seed.
      "angle": "eye-level",                   # key of data\\presets\\angles.json: eye-level (default), low-angle, high-angle,
                                              # three-quarter, dutch-small. Sets azimuth, elevation and roll.
      "camera": {"azimuth_deg": 0, "elevation_deg": 0, "roll_deg": 0,   # optional; each one wins over the angle preset
                 "thirds": {"position_frac": 0.333, "axis": "x"}},   # optional truck onto a thirds line
      "subject": {"blend": null,              # path to a character .blend; null = 1.8 m capsule proxy
                  "height_m": 1.8,            # default 1.8; for a `blend` stage_apply uses the measured height when omitted
                  "framed_region": {"height_m": 0.7, "top_z_m": 1.8},   # optional; wins over framed_fraction
                  "front_depth_m": 0.0},      # how far the framed region reaches toward the camera; stage_apply measures it
      "headroom_frac": 0.10,                  # optional. Default: aim at the centre of the framed part, so the headroom
                                              # is (1 - fill) / 2 (0.10 for MCU). Given: aim so the head top sits there.
      "write_masks": false,                   # stage_apply also writes mask_NNNN.png (white subject on black) per frame
      "exposure_ev": "auto-key",              # default. "auto-key" = stops that put a white card in the key at 1.0
                                              # (see lights.auto_key_exposure_ev); or a number of stops (0 = raw Blender units)
      "exposure_offset_ev": 0.0,              # added on top, for the look
      "quality": "preview",                   # key of data\\presets\\render-quality.json: draft, preview (default), final.
                                              # Sets the sample count and the Eevee settings; "samples" below wins over its count.
      "resolution": [640, 360], "samples": 16,
      "world": {"colour": [0.01, 0.01, 0.01], "strength": 1.0},
      "ground": {"colour": [0.12, 0.12, 0.12]},
      "backdrop": {"distance_m": 4.0, "colour": [0.18, 0.18, 0.18]}   # optional wall behind the subject (+Y side); default none
    }

Framing rule (owner decision 2026-11-29: an MCU frames head and chest, not the whole body):

* framed height = subject height * `framed_fraction` of the shot size (cameras.json; measured from the top of the
  head down; house values, not sourced). An explicit `subject.framed_region` replaces it.
* `subject_fill` is the framed height divided by the frame height, in the plane of the subject's FRONT face.
  distance to that plane d = framed_height / (subject_fill * 2 * tan(vfov / 2)); the camera sits `front_depth_m`
  further back (a deep head is not flat, so applying the rule at the aim plane magnifies its front face).
* the camera aims at the centre of the framed part, unless `headroom_frac` is given.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from . import camera as cam
from . import cine
from . import lights as lit
from . import motion as mot
from . import presets as pre

DEFAULT_RESOLUTION = (640, 360)
DEFAULT_SAMPLES = 16
FOCUS_FRONT_M = 0.25           # how far in front of the aim point "focus depth 0" sits at most (about a face)
CAMERA_FLOOR_M = 0.45          # a cinematic move never takes the camera below this height over the subject's floor
WIDTH_FILL = 0.9                # in a narrow (vertical or square) frame the subject's width fills at most this share
KNOWN_MOVEMENT_FIELDS = {"start_scale", "end_scale", "frames", "ease"}



def check_haze(haze):
    """Thin mist that light can be seen in: {"density": 0..0.2, "colour": [r, g, b], "anisotropy": -0.9..0.9}, or None."""
    if haze is None:
        return None
    if not isinstance(haze, dict) or set(haze) - {"density", "colour", "anisotropy"}:
        raise ValueError("haze takes density, colour and anisotropy")
    density = haze.get("density", 0.02)
    colour = haze.get("colour", [0.8, 0.85, 1.0])
    anisotropy = haze.get("anisotropy", 0.3)
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    if not (number(density) and 0.0 < density <= 0.2):
        raise ValueError("haze density is above 0 and at most 0.2")
    if not (isinstance(colour, list) and len(colour) == 3 and all(number(c) and 0.0 <= c <= 1.0 for c in colour)):
        raise ValueError("haze colour is [r, g, b] from 0 to 1")
    if not (number(anisotropy) and -0.9 <= anisotropy <= 0.9):
        raise ValueError("haze anisotropy is -0.9 to 0.9")
    return {"density": float(density), "colour": [float(c) for c in colour], "anisotropy": float(anisotropy)}

def load_shot(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def select_frames(rows, text=None) -> list:
    """The rows to render: all of them, or only the frame numbers named in `text` such as "12,20". The camera move and
    every other key stay those of the whole shot, so a chosen frame looks the same as in a full render."""
    if text in (None, ""):
        return list(rows)
    try:
        wanted = {int(v) for v in str(text).split(",")}
    except ValueError:
        raise ValueError(f"frames are whole numbers with commas between them, got {text!r}")
    have = {r["frame"] for r in rows}
    if not wanted <= have:
        raise ValueError(f"the shot has no frame {', '.join(str(v) for v in sorted(wanted - have))} "
                         f"(it has {min(have)} to {max(have)})")
    return [r for r in rows if r["frame"] in wanted]


def resolve_shot(shot: dict, data_root=None) -> dict:
    """Turn a shot dict into a plan dict. Raises KeyError/ValueError with a clear message on bad input."""
    warnings, sources = [], {}

    cameras = pre.load_cameras(data_root)
    lighting = pre.load_lighting(data_root)
    composition = pre.load_composition(data_root)
    sources["cameras"], sources["lighting"], sources["composition"] = cameras["source"], lighting["source"], composition["source"]
    cam_data, light_data, comp_data = cameras["data"], lighting["data"], composition["data"]

    style = {}
    if shot.get("style"):
        loaded = pre.load_style(shot["style"], data_root)
        style, sources["style"] = loaded["data"], loaded["source"]

    lens = shot.get("lens_mm", style.get("lens_mm"))
    if isinstance(lens, (list, tuple)):
        warnings.append(f"style lens_mm is a list {list(lens)}, used the first")
        lens = lens[0]
    if lens is None:
        raise ValueError("no lens_mm in the shot or the style")
    lens = float(lens)
    if cam_data.get("lenses_mm") and lens not in cam_data["lenses_mm"]:
        warnings.append(f"lens {lens:g} mm is not in cameras.json lenses_mm {cam_data['lenses_mm']}")

    shot = cine.with_recipe(shot, data_root)             # a "cine" recipe fills in what the shot leaves open
    shot_size = shot.get("shot_size", style.get("shot_default"))
    if shot_size not in cam_data["shot_sizes"]:
        raise KeyError(f"unknown shot_size '{shot_size}', have {sorted(cam_data['shot_sizes'])}")
    fill = float(cam_data["shot_sizes"][shot_size]["subject_fill"])
    framed_fraction = float(cam_data["shot_sizes"][shot_size].get("framed_fraction", 1.0))
    sources["framed_fraction"] = "cameras.json" if "framed_fraction" in cam_data["shot_sizes"][shot_size] else "default 1.0 (key absent)"

    rig_id = shot.get("rig", style.get("lighting_rig"))
    if not rig_id:
        raise ValueError("no rig in the shot and no lighting_rig in the style")
    light_data, rig_note = pre.rig_with_fallback(light_data, rig_id)
    if rig_note:
        warnings.append(rig_note)
        sources["rig"] = pre.FALLBACK

    sensor_w = float(cam_data["sensor_width_mm"])
    aspect = tuple(cam_data.get("aspect", cam.DEFAULT_ASPECT))
    resolution = tuple(shot.get("resolution", DEFAULT_RESOLUTION))
    out_ratio, preset_ratio = resolution[0] / resolution[1], aspect[0] / aspect[1]
    other_shape = abs(out_ratio - preset_ratio) > 0.01
    if other_shape:
        # frame for the output's own shape (the camera uses a horizontal sensor fit, so the height follows the ratio)
        warnings.append(f"resolution {resolution} is not the preset aspect {list(aspect)}: framed for the output's own shape")
        aspect = (resolution[0], resolution[1])

    # ---- subject and framed region
    # The framed part is `framed_fraction` of the subject height, counted from the top of the head down, unless the
    # shot gives an explicit `framed_region` (that wins). The distance rule uses the framed height, not the whole body.
    subject = dict(shot.get("subject") or {})
    subject_height = float(subject.get("height_m", 1.8))
    if subject.get("framed_region"):
        region = dict(subject["framed_region"])
        region_h = float(region.get("height_m", subject_height))
        region_top = float(region.get("top_z_m", subject_height))
        region_source = "explicit framed_region"
    else:
        auto = cam.framed_region_for(subject_height, framed_fraction)
        region_h, region_top = auto["height_m"], auto["top_z_m"]
        region_source = f"framed_fraction {framed_fraction:g} of subject height"
    if region_h <= 0 or region_top - region_h < -1e-6:
        raise ValueError("framed_region must lie inside the subject (top_z_m - height_m >= 0)")
    subject_pos = tuple(subject.get("position", (0.0, 0.0, 0.0)))
    # how far the nearest part of the framed region sits in front of the aim point (stage_apply measures it from the mesh)
    front_depth = float(subject.get("front_depth_m", 0.0))

    # ---- camera
    cam_in = shot.get("camera") or {}
    # angle preset (data\presets\angles.json): default eye-level (0, 0, 0). Explicit camera fields win over the preset.
    angle_id = shot.get("angle", "eye-level")
    angles = pre.load_angles(data_root)
    sources["angles"] = angles["source"]
    angle = cam.angle_from_preset(angle_id, angles["data"])
    az = float(cam_in.get("azimuth_deg", angle["azimuth_deg"]))
    el = float(cam_in.get("elevation_deg", angle["elevation_deg"]))
    roll = float(cam_in.get("roll_deg", angle["roll_deg"]))
    plane_distance = cam.distance_for_shot(region_h, fill, lens, sensor_w, aspect)   # camera to the front plane of the region
    # a frame narrower than the preset shape (vertical, square): step back if the subject's width would not fit
    width_m = subject.get("width_m")
    if width_m and out_ratio < preset_ratio - 0.01 and shot.get("fit_width", True):
        need = float(width_m) * lens / (WIDTH_FILL * sensor_w)
        if need > plane_distance:
            warnings.append(f"moved back from {plane_distance:.2f} m to {need:.2f} m so the subject's width "
                            f"({float(width_m):.2f} m) fits the narrow frame (fit_width false keeps the closer framing)")
            plane_distance = need
    distance = cam.target_distance(plane_distance, front_depth, el)                    # camera to the aim point
    frame_h = cam.frame_size_at(plane_distance, lens, sensor_w, aspect)[1]
    h_range = comp_data.get("headroom_frac", [0.08, 0.12])
    if "headroom_frac" in shot:
        # explicit headroom: aim so the top of the region sits that far below the frame top
        headroom = float(shot["headroom_frac"])
        if not (h_range[0] - 1e-9 <= headroom <= h_range[1] + 1e-9):
            warnings.append(f"headroom_frac {headroom} is outside composition range {h_range}")
        aim_z = cam.aim_for_headroom(region_top, frame_h, headroom)
    else:
        # default: aim at the centre of the framed part; the headroom is then (1 - fill) / 2 (0.10 for MCU)
        aim_z = region_top - region_h / 2.0
        headroom = (frame_h / 2.0 - region_h / 2.0) / frame_h
    aim = (subject_pos[0], subject_pos[1], subject_pos[2] + aim_z)
    placement = cam.camera_placement(az, el, distance, aim, roll)

    thirds =cam_in.get("thirds")
    thirds_shift = 0.0
    if thirds:
        thirds_shift = cam.thirds_offset(distance, lens, sensor_w, aspect, float(thirds.get("position_frac", 1 / 3)), thirds.get("axis", "x"))
        m = placement["matrix"]
        axis_vec = (m[0][0], m[1][0], m[2][0]) if thirds.get("axis", "x") == "x" else (m[0][1], m[1][1], m[2][1])
        # a truck, not a pan: camera and aim point slide together, so the rotation does not change
        placement = {
            **placement,
            "location": tuple(placement["location"][i] + axis_vec[i] * thirds_shift for i in range(3)),
            "target": tuple(placement["target"][i] + axis_vec[i] * thirds_shift for i in range(3)),
        }

    # ---- movement and per-frame keys
    movement_id = shot.get("movement", "static")
    frames = int(shot.get("frames", 1))
    movements = cam_data.get("movements") or cam.DEFAULT_MOVEMENTS
    if movement_id not in movements and movement_id in cam.DEFAULT_MOVEMENTS:
        movements = {**movements, movement_id: cam.DEFAULT_MOVEMENTS[movement_id]}
        warnings.append(f"movement '{movement_id}' missing from cameras.json, used {pre.FALLBACK} copy")
    unsupported = sorted(set(movements[movement_id]) - KNOWN_MOVEMENT_FIELDS) if movement_id in movements else []
    # motion style (data\presets\motion-styles.json): none by default. "locked" ignores the movement preset,
    # "smooth" forces ease-in-out on it, "steady" adds a slow drift, "handheld-subtle" adds bounded noise.
    style_id = shot.get("motion_style")
    motion_spec, effective_id = None, movement_id
    fps = float(shot.get("fps", mot.DEFAULT_FPS))
    step_in = shot.get("frame_step", 1.0)
    if isinstance(step_in, (int, float)) and not isinstance(step_in, bool) and step_in > 0:
        fps = fps / step_in        # camera noise runs in real time: its time base is the output frame rate
    seed = int(shot.get("seed", 1))
    if style_id:
        loaded_ms = pre.load_motion_styles(data_root)
        sources["motion_styles"] = loaded_ms["source"]
        motion_spec = mot.style_from_preset(style_id, loaded_ms["data"])
        if not motion_spec.get("allow_movement", True):
            if movement_id != "static":
                warnings.append(f"motion_style '{style_id}' allows no movement, so movement '{movement_id}' was ignored")
            effective_id = "static"
            if "static" not in movements:
                movements = {**movements, "static": cam.DEFAULT_MOVEMENTS["static"]}
        elif motion_spec.get("ease") and effective_id in movements:
            movements = {**movements, effective_id: {**movements[effective_id], "ease": motion_spec["ease"]}}
    keys = cam.movement_keys(effective_id, frames, movements)
    loc0, aim_pt = placement["location"], placement["target"]
    frame_rows = []
    front_along_axis = front_depth * math.cos(math.radians(el))
    unit = tuple((loc0[i] - aim_pt[i]) / distance for i in range(3))   # from the aim point toward the camera
    for k in keys:
        s = k["scale"]
        # the movement scales the shot distance, which is the distance to the front plane (the one the fill is defined at)
        plane_d = plane_distance * s
        if plane_d <= 0:
            raise ValueError(f"frame {k['frame']}: movement scale {s:.3f} puts the camera at the subject's front plane")
        to_aim = plane_d + front_along_axis
        location = tuple(aim_pt[i] + unit[i] * to_aim for i in range(3))
        frame_rows.append({
            "frame": k["frame"], "t": k["t"], "scale": s, "location": location,
            "distance_m": to_aim, "plane_distance_m": plane_d,
            "expected_fill": cam.fill_at_distance(region_h, plane_d, lens, sensor_w, aspect),
            "matrix": placement["matrix"], "rotation_euler_deg": placement["rotation_euler_deg"],
        })
    if motion_spec:
        base_m = placement["matrix"]
        for row, off in zip(frame_rows, mot.offsets(motion_spec, frames, fps, seed, keys[0]["frame"])):
            world = cam.mat_vec(base_m, off["offset_m"])   # camera-axis offset to world axes
            row["location"] = tuple(row["location"][i] + world[i] for i in range(3))
            row["matrix"] = cam.mat_mul(base_m, mot.small_rotation_matrix(off["rot_deg"]))
            row["rotation_euler_deg"] = cam.matrix_to_euler_xyz_deg(row["matrix"])
            row["motion_offset_m"], row["motion_rot_deg"] = off["offset_m"], off["rot_deg"]

    # ---- cinematic camera move: replaces the preset movement's camera for every frame
    cine_move, move_spec = shot.get("cine_move"), None
    if cine_move:
        entry = {"id": cine_move} if isinstance(cine_move, str) else dict(cine_move)
        move_spec = cine.load_move(entry["id"], data_root)
        amount = float(entry.get("amount", 1.0))
        if not 0.0 <= amount <= 3.0:
            raise ValueError("cine_move.amount is 0 to 3")
        if movement_id != "static":
            warnings.append(f"cine_move '{entry['id']}' replaces movement '{movement_id}'")
        out_fps = float(shot.get("fps", mot.DEFAULT_FPS)) / float(shot.get("frame_step", 1.0) or 1.0)
        floored = False
        for index, row in enumerate(frame_rows):
            t = index / (len(frame_rows) - 1) if len(frame_rows) > 1 else 0.0
            m = cine.move_at(move_spec, t, amount)
            wobble = cine.shake_at(move_spec, index / out_fps, int(shot.get("seed", 1)))
            reach = distance * m["distance"]
            aim_now = (aim[0], aim[1], aim[2] + m["height"] * region_h)
            tilt = max(-85.0, min(85.0, el + m["elevation"] + wobble[1]))
            # a low move stops above the floor: the camera looks up less steeply instead of going underground
            lowest = math.degrees(math.asin(max(-0.99, min(0.99, (subject_pos[2] + CAMERA_FLOOR_M - aim_now[2]) / reach))))
            if tilt < lowest:
                tilt, floored = lowest, True
            place = cam.camera_placement(az + m["azimuth"] + wobble[0], tilt, reach, aim_now,
                                         roll + m["roll"] + wobble[2])
            row.update({"location": place["location"], "matrix": place["matrix"],
                        "rotation_euler_deg": place["rotation_euler_deg"], "lens_mm": lens * m["lens"],
                        "distance_m": reach, "scale": m["distance"]})
            row["expected_fill"] = cam.fill_at_distance(region_h, plane_distance * m["distance"], lens * m["lens"],
                                                        sensor_w, aspect)
        if floored:
            warnings.append(f"cine_move '{entry['id']}' was kept {CAMERA_FLOOR_M} m above the floor")

    # ---- lights (aimed at the middle of the framed region)
    light_target = (subject_pos[0], subject_pos[1], subject_pos[2] + region_top - region_h / 2.0)
    ref_w = float(light_data["reference_key_w"])
    ref_m = float(light_data["reference_distance_m"])
    rig = lit.rig_from_preset(rig_id, ref_w, ref_m, light_data, target=light_target)

    light_anim = {}
    if shot.get("light_fx"):
        entries = [{"id": e} if isinstance(e, str) else dict(e) for e in shot["light_fx"]]
        effects = [(cine.load_fx(e["id"], data_root), e) for e in entries]
        rate = float(shot.get("fps", mot.DEFAULT_FPS)) / float(shot.get("frame_step", 1.0) or 1.0)
        light_anim = cine.fx_series(effects, [light["name"] for light in rig], len(frame_rows), rate,
                                    int(shot.get("seed", 1)))
    focus = None
    if shot.get("focus"):
        # depth 0 is the face: just in front of the aim point, not an outstretched hand nearer the camera
        focus = cine.focus_track(shot["focus"], len(frame_rows),
                                 lambda f: frame_rows[f]["distance_m"] - min(front_along_axis, FOCUS_FRONT_M))
    blur = shot.get("motion_blur", False)
    if not isinstance(blur, bool):
        raise ValueError("motion_blur is true or false")

    exposure_in = shot.get("exposure_ev", "auto-key")
    offset = float(shot.get("exposure_offset_ev", 0.0))
    if exposure_in == "auto-key":
        exposure = {"mode": "auto-key", "ev": lit.auto_key_exposure_ev(ref_w, ref_m) + offset, "offset_ev": offset}
    elif isinstance(exposure_in, (int, float)):
        exposure = {"mode": "manual", "ev": float(exposure_in) + offset, "offset_ev": offset}
    else:
        raise ValueError("exposure_ev must be a number or 'auto-key'")
    exposure["key_white_card_linear_at_ev0"] = lit.key_white_card_linear(ref_w, ref_m)

    # render quality (data\presets\render-quality.json): default "preview" = 16 samples and Blender's own defaults
    quality_id = shot.get("quality", "preview")
    rq = pre.load_render_quality(data_root)
    sources["render_quality"] = rq["source"]
    if quality_id not in rq["data"]["presets"]:
        raise KeyError(f"unknown quality '{quality_id}', have {sorted(rq['data']['presets'])}")
    qspec = rq["data"]["presets"][quality_id]
    samples = int(shot["samples"]) if "samples" in shot else int(qspec.get("samples", DEFAULT_SAMPLES))
    quality = {"id": quality_id, "samples": samples, "eevee": dict(qspec.get("eevee", {})),
               "ray_tracing_options": dict(qspec.get("ray_tracing_options", {})), "light": dict(qspec.get("light", {}))}

    # ---- scenery: extra .blend files placed in the scene (set pieces, props). They are not framed or measured; they only
    # stand in the picture. Each one: blend (a path), position [x, y, z] in metres, optional scale and rotation_z_deg.
    scenery = []
    for i, item in enumerate(shot.get("scenery") or []):
        if not isinstance(item, dict) or not item.get("blend"):
            raise ValueError(f"scenery {i} needs a blend path")
        pos = item.get("position", [0.0, 0.0, 0.0])
        if not (isinstance(pos, (list, tuple)) and len(pos) == 3 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in pos)):
            raise ValueError(f"scenery {i} position must be three numbers [x, y, z] in metres")
        scale = float(item.get("scale", 1.0))
        if scale <= 0:
            raise ValueError(f"scenery {i} scale must be above 0")
        keep = item.get("keep_lights", False)
        if not isinstance(keep, bool):
            raise ValueError(f"scenery {i} keep_lights must be true or false")
        scenery.append({"blend": str(item["blend"]), "position": [float(v) for v in pos], "scale": scale,
                        "rotation_z_deg": float(item.get("rotation_z_deg", 0.0)), "keep_lights": keep})

    # frame_step: how many animation frames one output frame advances. 1 (default) is frame for frame; 24/30 = 0.8
    # renders 24 fps motion as real 30 fps output (in-between times, no duplicated frames)
    frame_step = shot.get("frame_step", 1.0)
    if not isinstance(frame_step, (int, float)) or isinstance(frame_step, bool) or not 0.05 <= frame_step <= 4.0:
        raise ValueError(f"frame_step must be a number from 0.05 to 4, got {frame_step!r}")

    # glow_halo: a soft halo round whatever emits light (glowing eyes, lava, a screen), made from the emission pass, so
    # bright sky or white clothes never bloom. true for the defaults, or {"strength": 1.0, "size": 0.5}
    halo = shot.get("glow_halo")
    if halo in (None, False):
        halo = None
    else:
        halo = {} if halo is True else halo
        if not isinstance(halo, dict) or set(halo) - {"strength", "size"}:
            raise ValueError('glow_halo is true or {"strength": ..., "size": ...}')
        halo = {"strength": halo.get("strength", 1.0), "size": halo.get("size", 0.5)}
        for key, high in (("strength", 5.0), ("size", 1.0)):
            v = halo[key]
            if not isinstance(v, (int, float)) or isinstance(v, bool) or not 0.0 < v <= high:
                raise ValueError(f"glow_halo.{key} must be above 0 and at most {high:g}, got {v!r}")

    # PNG bit depth: 8 (default, as before) or 16 for a master that will be graded or encoded again
    bit_depth = shot.get("bit_depth", 8)
    if bit_depth not in (8, 16):
        raise ValueError(f"bit_depth must be 8 or 16, got {bit_depth!r}")

    return {
        "schema": "bs.shot-plan.v1",
        "scenery": scenery,
        "bit_depth": bit_depth,
        "glow_halo": halo,
        "light_anim": light_anim, "focus": focus, "motion_blur": blur,
        "cine": {"recipe": shot.get("cine"), "move": move_spec["id"] if move_spec else None},
        "frame_step": float(frame_step),
        # the frame rate the output frames are meant to play at; only stated when the shot says anything about time
        "output_fps": round(fps, 4) if ("fps" in shot or abs(frame_step - 1.0) > 1e-9) else None,
        "shot_id": shot.get("id", f"{shot.get('style', 'shot')}_{shot_size}_{movement_id}"),
        "style": shot.get("style"),
        "resolution": list(resolution),
        "samples": samples,
        "quality": quality,
        "camera": {
            "lens_mm": lens, "sensor_width_mm": sensor_w, "sensor_fit": "HORIZONTAL", "aspect": list(aspect),
            "shot_size": shot_size, "requested_fill": fill, "framed_fraction": framed_fraction,
            "distance_m": distance, "plane_distance_m": plane_distance, "front_depth_m": front_depth,
            "vfov_deg": cam.vfov_from_lens(lens, cam.sensor_height_mm(sensor_w, aspect)),
            "hfov_deg": cam.hfov_from_lens(lens, sensor_w),
            "angle": angle_id, "azimuth_deg": az, "elevation_deg": el, "roll_deg": roll, "headroom_frac": headroom, "thirds_shift_m": thirds_shift,
            "location": placement["location"], "target": placement["target"], "matrix": placement["matrix"],
            "rotation_euler_deg": placement["rotation_euler_deg"],
        },
        "movement": {"id": movement_id, "effective_id": effective_id, "frames": frames, "unsupported_fields": unsupported},
        "motion": {"style": style_id, "fps": fps, "seed": seed} if style_id else None,
        "frames": frame_rows,
        "subject": {
            "blend": subject.get("blend"), "height_m": subject_height, "position": list(subject_pos),
            "framed_region": {"height_m": region_h, "top_z_m": region_top, "centre_z_m": region_top - region_h / 2.0,
                              "source": region_source},
            "front_depth_m": front_depth,
        },
        "write_masks": bool(shot.get("write_masks", False)),
        "lighting": {
            "rig": rig_id, "reference_key_w": ref_w, "reference_distance_m": ref_m,
            "ratio": lit.lighting_ratio(rig), "lights": rig,
        },
        "exposure": exposure,
        "view_transform": shot.get("view_transform"),   # optional, e.g. "Standard"; default keeps Blender's (AgX)
        "world": shot.get("world", {"colour": [0.01, 0.01, 0.01], "strength": 1.0}),
        "haze": check_haze(shot.get("haze")),
        "ground": shot.get("ground", {"colour": [0.12, 0.12, 0.12]}),
        "backdrop": shot.get("backdrop"),
        "sources": sources,
        "warnings": warnings,
    }
