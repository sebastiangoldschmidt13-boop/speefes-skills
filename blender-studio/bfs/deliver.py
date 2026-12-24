"""Delivery formats: render settings, video and audio encoding, and a check that a file matches its format.

    python -m bfs.deliver list
    python -m bfs.deliver shot    --base <stage.json> --preset <id> --out <projects\\...\\shot.json> [--view-transform Standard]
                                  [--source-fps 24]
    python -m bfs.deliver encode  --preset <id> --frames <folder> --fps 24 [--audio <wav>] --out <renders\\...\\name.mp4|mov>
    python -m bfs.deliver reframe --preset <id> --in <video> --mode crop|pad|blur [--focus 0.5] --out <renders\\...\\name.mp4>
    python -m bfs.deliver guide   --preset <id> --in <png or video> [--at 1.0] --out <renders\\_checks\\...\\name.png>
    python -m bfs.deliver verify  --preset <id> <file> [--frames-count 48]

Presets live in data/delivery (schema bs.delivery.v1). Frames are rendered at the preset's size: encoding never
upscales unless --scale neighbor|lanczos is given. A preset with a frame rate (render.fps) makes `shot` render a slower
animation at that rate (real in-between frames). A preset's limits (length, size, shape, frame rate) are checked on the
finished file; each says what it rests on, and only published rules fail. `reframe` turns an existing video into another
shape (it never changes the frame rate). `guide` draws a platform's safe zone on a copy of a picture, for checking
only. Sound is raised or lowered by one gain toward the preset's loudness target, never past its true-peak ceiling and
never compressed; when the peak stops it short, the report says so. Outputs go under renders\\ or projects\\ and never
over a file. Nothing is uploaded.
"""

import argparse
import json
import math
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

SCHEMA = "bs.delivery.v1"
FFMPEG = os.environ.get("BFS_FFMPEG", r"C:\ai_engine\tools\ffmpeg.exe")
FFPROBE = os.environ.get("BFS_FFPROBE", r"C:\ai_engine\tools\ffprobe.exe")
TIMEOUT_S = 900
PASS, WARN, FAIL = "PASS", "WARN", "FAIL"
LOUDNESS_TOL_LU = 2.0
CODEC_NAMES = {"libx264": "h264", "prores_ks": "prores", "aac": "aac", "pcm_s24le": "pcm_s24le"}
DEFAULT_SOURCE_FPS = 24
# limit name -> what is measured on the finished file; "min_" and "max_" say which side is allowed
LIMITS = ("min_seconds", "max_seconds", "max_bytes", "min_fps", "max_fps", "min_width", "min_height", "max_width",
          "min_short_side", "min_bitrate", "max_bitrate", "aspect_range")
SAFE_SIDES = ("top", "bottom", "left", "right")
TAG_709 = "setparams=range=tv:colorspace=bt709:color_primaries=bt709:color_trc=bt709"


class DeliveryError(ValueError):
    pass


def repo_root() -> Path:
    from bfs import paths

    return paths.repo_root()


def preset_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "data" / "delivery"


def validate(p) -> dict:
    if not isinstance(p, dict) or p.get("schema") != SCHEMA:
        raise DeliveryError(f"schema must be {SCHEMA}")
    for key in ("id", "title", "render", "video", "audio", "basis"):
        if key not in p:
            raise DeliveryError(f"{p.get('id', '?')}: missing {key}")
    res = p["render"].get("resolution")
    if not (isinstance(res, list) and len(res) == 2 and all(isinstance(v, int) and 16 <= v <= 8192 for v in res)):
        raise DeliveryError(f"{p['id']}: render.resolution must be [width, height]")
    if res[0] % 2 or res[1] % 2:
        raise DeliveryError(f"{p['id']}: width and height must be even for 4:2:0 and 4:2:2 video")
    if p["render"].get("bit_depth") not in (8, 16):
        raise DeliveryError(f"{p['id']}: render.bit_depth must be 8 or 16")
    v, a = p["video"], p["audio"]
    if v.get("codec") not in ("libx264", "prores_ks") or v.get("container") not in ("mp4", "mov"):
        raise DeliveryError(f"{p['id']}: video codec or container not supported")
    if a.get("codec") not in ("aac", "pcm_s24le") or a.get("rate") != 48000 or a.get("channels") != 2:
        raise DeliveryError(f"{p['id']}: audio must be aac or pcm_s24le, 48000 Hz, stereo")
    if v["codec"] == "libx264" and not (v.get("bitrate") or v.get("crf") is not None):
        raise DeliveryError(f"{p['id']}: x264 needs a bitrate or a crf")
    number = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and x >= 0
    rate = p["render"].get("fps")
    if rate is not None and not (number(rate) and 1 <= rate <= 120):
        raise DeliveryError(f"{p['id']}: render.fps must be 1 to 120")
    for name, limit in p.get("limits", {}).items():
        if name not in LIMITS:
            raise DeliveryError(f"{p['id']}: unknown limit {name}, have {', '.join(LIMITS)}")
        value = limit.get("value")
        ok = (isinstance(value, list) and len(value) == 2 and all(number(x) for x in value) and value[0] <= value[1]
              if name == "aspect_range" else number(value))
        if not ok or limit.get("level") not in ("fail", "warn") or not limit.get("basis"):
            raise DeliveryError(f"{p['id']}: limit {name} needs a value, a level (fail or warn) and a basis")
    zone = p.get("safe_zone")
    if zone is not None:
        if not zone.get("basis") or not all(number(zone.get(s)) and zone[s] < 0.5 for s in SAFE_SIDES):
            raise DeliveryError(f"{p['id']}: safe_zone needs top, bottom, left and right below 0.5, and a basis")
    return p


def load_preset(pid) -> dict:
    path = preset_dir() / f"{pid}.json"
    if not path.is_file():
        raise DeliveryError(f"no delivery preset {pid} in data\\delivery")
    return validate(json.loads(path.read_text(encoding="utf-8")))


def bits(text) -> float:
    """'12M' or '384k' as bits per second."""
    m = re.fullmatch(r"(\d+(?:\.\d+)?)([kM]?)", str(text))
    if not m:
        raise DeliveryError(f"bad bitrate {text!r}")
    return float(m.group(1)) * {"": 1, "k": 1e3, "M": 1e6}[m.group(2)]


def video_args(p, fps, scale=None) -> list:
    """Filter and codec arguments for RGB PNG frames."""
    w, h = p["render"]["resolution"]
    chain = []
    if scale:
        chain.append(f"scale={w}:{h}:flags={scale}")
    # RGB frames converted to BT.709 video-range YUV, and tagged so players read it that way
    chain.append("scale=in_range=pc:out_range=tv:out_color_matrix=bt709")
    chain.append(f"format={p['video']['pix_fmt']}")
    chain.append(TAG_709)        # Blender's PNGs say sRGB; video is tagged BT.709 (same primaries), values unchanged
    return ["-vf", ",".join(chain)] + codec_args(p, fps)


def codec_args(p, fps) -> list:
    v = p["video"]
    out = ["-c:v", v["codec"]]
    if v["codec"] == "libx264":
        out += ["-profile:v", v.get("profile", "high"), "-preset", v.get("speed", "slow")]
        if v.get("bitrate"):
            out += ["-b:v", v["bitrate"], "-maxrate", v["maxrate"], "-bufsize", v["bufsize"]]
        else:
            out += ["-crf", str(v["crf"])]
        out += ["-bf", str(v.get("bframes", 2)), "-g", str(max(1, round(fps * v.get("gop_seconds", 0.5)))),
                "-flags", "+cgop"]
    else:
        out += ["-profile:v", str(v.get("profile", "3")), "-vendor", "apl0"]
    out += ["-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", "-color_range", "tv"]
    if v.get("faststart"):
        out += ["-movflags", "+faststart"]
    return out


def audio_args(p, gain_db) -> list:
    a = p["audio"]
    chain = []
    if gain_db is not None and abs(gain_db) > 0.01:
        chain.append(f"volume={gain_db:.2f}dB")
    out = ["-af", ",".join(chain)] if chain else []
    out += ["-c:a", a["codec"], "-ar", str(a["rate"]), "-ac", str(a["channels"])]
    if a["codec"] == "aac":
        out += ["-b:a", a["bitrate"]]
    return out


def gain_for(measured_i, measured_tp, target_i, ceiling_tp):
    """(gain in dB, limited_by_peak). One linear gain: toward the target, never past the true-peak ceiling."""
    if target_i is None or measured_i is None or not math.isfinite(measured_i):
        return 0.0, False
    wanted = target_i - measured_i
    if measured_tp is None or not math.isfinite(measured_tp):
        return wanted, False
    room = ceiling_tp - measured_tp
    return (room, True) if wanted > room else (wanted, False)


def encode_command(p, frames_dir, fps, out, audio=None, gain_db=None, scale=None, count=None) -> list:
    cmd = [FFMPEG, "-y" if False else "-n", "-hide_banner", "-loglevel", "error", "-framerate", str(fps),
           "-start_number", "1", "-i", str(Path(frames_dir) / "frame_%04d.png")]
    if audio:
        cmd += ["-i", str(audio), "-map", "0:v:0", "-map", "1:a:0"]
    cmd += video_args(p, fps, scale)
    if audio:
        cmd += audio_args(p, gain_db)
    else:
        cmd += ["-an"]
    if count:
        cmd += ["-t", f"{count / fps:.6f}"]
    cmd.append(str(out))
    return cmd


def run(cmd, timeout=TIMEOUT_S):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def parse_ebur128(text):
    """(integrated LUFS, true peak dBTP) from ffmpeg's ebur128 summary; None for a value that is not there."""
    summary = text.split("Summary:")[-1]
    i = re.search(r"I:\s+(-?[\d.]+|-inf)\s+LUFS", summary)
    peak = re.search(r"True peak:\s+Peak:\s+(-?[\d.]+|-inf)\s+dBFS", summary)
    num = lambda m: None if m is None or m.group(1) == "-inf" else float(m.group(1))
    return num(i), num(peak)


def measure_loudness(path):
    done = run([FFMPEG, "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
    return parse_ebur128(done.stderr)


def moov_before_mdat(path) -> bool:
    """True when an MP4's moov atom comes before its media data (Fast Start)."""
    size = Path(path).stat().st_size
    with open(path, "rb") as fh:
        pos = 0
        while pos + 8 <= size:
            fh.seek(pos)
            head = fh.read(16)
            length, kind = struct.unpack(">I4s", head[:8])
            if length == 1:
                length = struct.unpack(">Q", head[8:16])[0]
            if kind == b"moov":
                return True
            if kind == b"mdat":
                return False
            if length < 8:
                break
            pos += length
    return False


def probe(path) -> dict:
    done = run([FFPROBE, "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)])
    if done.returncode != 0:
        raise DeliveryError(f"ffprobe failed: {done.stderr.strip()[:300]}")
    return json.loads(done.stdout)


def check_file(p, info, faststart=None, loudness=None, frames=None) -> list:
    """Compare ffprobe facts with the preset. Pure: info is ffprobe's JSON."""
    rows = []
    add = lambda name, ok, detail, bad=FAIL: rows.append({"check": name, "status": PASS if ok else bad, "detail": detail})
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    v, a = p["video"], p["audio"]
    if video is None:
        return [{"check": "video", "status": FAIL, "detail": "no video stream"}]
    want = tuple(p["render"]["resolution"])
    got = (video.get("width"), video.get("height"))
    add("resolution", got == want, f"{got[0]}x{got[1]} (preset {want[0]}x{want[1]})")
    add("video codec", video.get("codec_name") == CODEC_NAMES[v["codec"]], str(video.get("codec_name")))
    add("pixel format", video.get("pix_fmt") == v["pix_fmt"], str(video.get("pix_fmt")))
    if v["codec"] == "libx264":
        add("profile", str(video.get("profile", "")).lower() == v.get("profile", "high"), str(video.get("profile")))
    tags = (video.get("color_primaries"), video.get("color_transfer"), video.get("color_space"))
    add("colour tags", all(t == "bt709" for t in tags), " / ".join(str(t) for t in tags), WARN)
    if frames:
        n = int(video.get("nb_frames") or 0)
        add("frames", n == frames, f"{n} (expected {frames})")
    if v.get("faststart") and faststart is not None:
        add("fast start", faststart, "moov before the media data" if faststart else "moov after the media data", WARN)
    if audio is None:
        rows.append({"check": "audio", "status": WARN, "detail": "no audio stream"})
    else:
        add("audio codec", audio.get("codec_name") == CODEC_NAMES[a["codec"]], str(audio.get("codec_name")))
        add("sample rate", int(audio.get("sample_rate", 0)) == a["rate"], f"{audio.get('sample_rate')} Hz")
        add("channels", audio.get("channels") == a["channels"], str(audio.get("channels")))
        if loudness and a.get("loudness_lufs") is not None:
            integrated, peak = loudness
            if integrated is None:
                rows.append({"check": "loudness", "status": WARN, "detail": "not measurable (silent or too short)"})
            else:
                add("loudness", abs(integrated - a["loudness_lufs"]) <= LOUDNESS_TOL_LU,
                    f"{integrated} LUFS (target {a['loudness_lufs']} +/- {LOUDNESS_TOL_LU:g})", WARN)
            if peak is not None:
                add("true peak", peak <= a["true_peak_dbtp"] + 0.05, f"{peak} dBTP (ceiling {a['true_peak_dbtp']})", WARN)
    return rows + check_limits(p, info)


def rate_of(stream):
    """Frames per second from ffprobe's '30000/1001' text, or None."""
    for key in ("avg_frame_rate", "r_frame_rate"):
        m = re.fullmatch(r"(\d+)/(\d+)", str(stream.get(key, "")))
        if m and int(m.group(1)) and int(m.group(2)):
            return int(m.group(1)) / int(m.group(2))
    return None


def facts(info) -> dict:
    """The numbers the limits compare against; None where ffprobe gave nothing."""
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    fmt = info.get("format", {})

    def num(key):
        try:
            return float(fmt[key])
        except (KeyError, TypeError, ValueError):
            return None

    w, h = video.get("width"), video.get("height")
    return {"seconds": num("duration"), "bytes": num("size"), "bitrate": num("bit_rate"), "fps": rate_of(video),
            "width": w, "height": h, "short_side": min(w, h) if w and h else None,
            "aspect": w / h if w and h else None}


def check_limits(p, info) -> list:
    """The platform's limits against the file. A limit marked warn rests on an excerpt, a conflict or a house value."""
    rows = []
    if not p.get("limits"):
        return rows
    have = facts(info)
    for name, limit in p["limits"].items():
        value, level = limit["value"], FAIL if limit["level"] == "fail" else WARN
        basis = limit["basis"].split(":")[0]
        if name == "aspect_range":
            got = have["aspect"]
            ok = got is not None and value[0] - 0.002 <= got <= value[1] + 0.002
            text = f"width/height {got:.4f}" if got is not None else "not measured"
            want = f"{value[0]:g} to {value[1]:g}"
        else:
            side, what = name.split("_", 1)
            got = have[what]
            slack = 0.01 if what == "fps" else 0.0
            ok = got is not None and (got >= value - slack if side == "min" else got <= value + slack)
            text = f"{got:,.6g}" if got is not None else "not measured"
            want = f"{'at least' if side == 'min' else 'at most'} {value:,.12g}"
        rows.append({"check": name.replace("_", " "), "status": PASS if ok else (WARN if got is None else level),
                     "detail": f"{text} ({want}; {basis})"})
    return rows


def worst(rows):
    s = {r["status"] for r in rows}
    return FAIL if FAIL in s else WARN if WARN in s else PASS


def out_allowed(path) -> Path:
    out = Path(path).resolve()
    root = repo_root().resolve()
    if not any((root / name) in out.parents for name in ("renders", "projects")):
        raise DeliveryError(f"outputs go under {root}\\renders or \\projects, not {out}")
    if out.exists():
        raise DeliveryError(f"{out} already exists (a new version takes the next number)")
    out.parent.mkdir(parents=True, exist_ok=True)
    return out


def stage_shot(base, preset, view_transform=None, source_fps=None) -> dict:
    """The base shot at the preset's render settings. A preset with a frame rate above the animation's makes the shot
    render in-between times: more output frames covering the same seconds."""
    shot = dict(base)
    r = preset["render"]
    rate = float(source_fps or base.get("fps") or DEFAULT_SOURCE_FPS)
    want = r.get("fps")
    if want and rate < want - 0.01:
        if abs(float(base.get("frame_step", 1.0)) - 1.0) > 1e-9:
            raise DeliveryError("the base shot is already retimed: start from the shot at the animation's own frame rate")
        frames = int(base.get("frames", 1))
        shot["fps"] = rate
        shot["frame_step"] = rate / want
        shot["frames"] = max(1, int(round(frames * want / rate)))
    elif source_fps:
        shot["fps"] = rate
    shot["resolution"] = list(r["resolution"])
    shot["quality"] = r["quality"]
    shot.pop("samples", None)                       # the quality preset's sample count applies
    shot["bit_depth"] = r["bit_depth"]
    if view_transform or r.get("view_transform"):
        shot["view_transform"] = view_transform or r["view_transform"]
    return shot


def png_size(path):
    with open(path, "rb") as fh:
        head = fh.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n":
        raise DeliveryError(f"{path} is not a PNG")
    return struct.unpack(">II", head[16:24])


def rendered_rate(frames_dir):
    """The frame rate the frames were rendered for, from the renderer's report; None when it does not say."""
    path = Path(frames_dir) / "stage_report.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("output_fps")
    except (ValueError, OSError):
        return None


def report_result(out, p, rows, report) -> int:
    """Write the report next to the file, print the rows and the result."""
    report.update({"result": worst(rows), "checks": rows})
    out.with_suffix(out.suffix + ".json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    for r in rows:
        print(f"{r['status']:<4}  {r['check']:<14} {r['detail']}")
    if report.get("stopped_by_peak"):
        print("NOTE  the sound could not reach the loudness target without compression: its peaks stop the gain")
    print(f"RESULT {report['result']}  {out}  ({out.stat().st_size / 1e6:.2f} MB)")
    return 1 if report["result"] == FAIL else 0


def loudness_gain(p, audio):
    """(measured before, gain in dB, stopped by the peak) for one input with sound."""
    before = measure_loudness(audio)
    gain, limited = gain_for(before[0], before[1], p["audio"].get("loudness_lufs"),
                             p["audio"].get("true_peak_dbtp", -1.0) - 0.3)   # 0.3 dB for the encoder
    return before, gain, limited


def needs_colour_conversion(stream) -> bool:
    """True when a video says it is full range or uses another colour matrix than BT.709. Untagged video is left as is."""
    return (stream.get("color_range") == "pc"
            or stream.get("color_space") not in (None, "unknown", "bt709", "gbr"))


def reframe_filter(p, mode, focus=0.5, convert=False) -> list:
    """Filter arguments that give an existing video the preset's shape. Colour is converted only when the input needs it,
    and at the input's own size: converting while shrinking darkened greys, and forcing the range, as for PNG frames,
    would wash an ordinary video out."""
    w, h = p["render"]["resolution"]
    if not 0.0 <= focus <= 1.0:
        raise DeliveryError("--focus is 0 (left or top) to 1 (right or bottom)")
    first = "scale=out_color_matrix=bt709:out_range=tv," if convert else ""
    first += TAG_709 + ","                       # declare the frames BT.709 so nothing converts them again on the way out
    end = f"setsar=1,format={p['video']['pix_fmt']}"
    fill = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos"
    fit = f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags=lanczos"
    if mode == "crop":
        return ["-vf", f"{first}{fill},crop={w}:{h}:(iw-{w})*{focus:g}:(ih-{h})*{focus:g},{end}", "-map", "0:v:0"]
    if mode == "pad":
        return ["-vf", f"{first}{fit},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,{end}", "-map", "0:v:0"]
    if mode == "blur":
        graph = (f"[0:v:0]{first}split=2[b][f];[b]{fill},crop={w}:{h},gblur=sigma={max(w, h) / 64:g}[back];"
                 f"[f]{fit}[front];[back][front]overlay=(main_w-overlay_w)/2:(main_h-overlay_h)/2,{end}[v]")
        return ["-filter_complex", graph, "-map", "[v]"]
    raise DeliveryError("mode is crop, pad or blur")


def reframe_command(p, source, out, mode, fps, has_audio, gain_db=None, focus=0.5, convert=False) -> list:
    cmd = [FFMPEG, "-n", "-hide_banner", "-loglevel", "error", "-i", str(source)]
    cmd += reframe_filter(p, mode, focus, convert) + codec_args(p, fps)
    if has_audio:
        cmd += ["-map", "0:a:0"] + audio_args(p, gain_db)
    else:
        cmd += ["-an"]
    cmd.append(str(out))
    return cmd


def cmd_reframe(a) -> int:
    p = load_preset(a.preset)
    source = Path(a.source)
    if not source.is_file():
        raise DeliveryError(f"no video {source}")
    info = probe(source)
    video = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    if video is None:
        raise DeliveryError(f"{source} has no video")
    fps = rate_of(video)
    if fps is None:
        raise DeliveryError(f"cannot read the frame rate of {source}")
    out = out_allowed(a.out)
    if out.suffix.lower() != "." + p["video"]["container"]:
        raise DeliveryError(f"{p['id']} writes .{p['video']['container']} files")
    has_audio = any(s.get("codec_type") == "audio" for s in info["streams"])
    before, gain, limited = loudness_gain(p, source) if has_audio else (None, None, False)
    done = run(reframe_command(p, source, out, a.mode, fps, has_audio, gain_db=gain, focus=a.focus,
                               convert=needs_colour_conversion(video)))
    if done.returncode != 0:
        raise DeliveryError(f"ffmpeg failed: {done.stderr.strip()[:600]}")
    rows = check_file(p, probe(out), faststart=moov_before_mdat(out) if p["video"]["container"] == "mp4" else None,
                      loudness=measure_loudness(out) if has_audio else None)
    return report_result(out, p, rows, {
        "schema": "bs.delivery-report.v1", "preset": p["id"], "out": str(out), "reframed_from": str(source),
        "mode": a.mode, "focus": a.focus, "fps": fps, "bytes": out.stat().st_size, "loudness_before": before,
        "gain_db": gain, "stopped_by_peak": limited})


def guide_command(p, source, out, at=None) -> list:
    zone = p.get("safe_zone")
    if not zone:
        raise DeliveryError(f"{p['id']} has no safe zone: none is published for it here")
    w, h = p["render"]["resolution"]
    boxes = [(0, 0, w, round(h * zone["top"])), (0, h - round(h * zone["bottom"]), w, round(h * zone["bottom"])),
             (0, 0, round(w * zone["left"]), h), (w - round(w * zone["right"]), 0, round(w * zone["right"]), h)]
    chain = [f"scale={w}:{h}"] + [f"drawbox=x={x}:y={y}:w={bw}:h={bh}:color=red@0.35:t=fill"
                                  for x, y, bw, bh in boxes if bw > 0 and bh > 0]
    cmd = [FFMPEG, "-n", "-hide_banner", "-loglevel", "error"]
    if at is not None:
        cmd += ["-ss", f"{at:g}"]
    return cmd + ["-i", str(source), "-vf", ",".join(chain), "-frames:v", "1", str(out)]


def cmd_guide(a) -> int:
    p = load_preset(a.preset)
    source = Path(a.source)
    if not source.is_file():
        raise DeliveryError(f"no file {source}")
    info = probe(source)
    got = facts(info)["aspect"]
    want = p["render"]["resolution"][0] / p["render"]["resolution"][1]
    if got is None or abs(got - want) > 0.01:
        raise DeliveryError(f"{source.name} is not the shape of {p['id']}: reframe it first")
    out = Path(a.out).resolve()
    if (repo_root().resolve() / "renders" / "_checks") not in out.parents or out.suffix.lower() != ".png":
        raise DeliveryError("a guide is a check picture: write a .png under renders\\_checks")
    out = out_allowed(out)
    done = run(guide_command(p, source, out, at=a.at))
    if done.returncode != 0 or not out.is_file():
        raise DeliveryError(f"ffmpeg failed: {done.stderr.strip()[:600]}")
    print(f"{out}\nred areas: keep text and logos out of them ({p['safe_zone']['basis']})")
    return 0


def cmd_encode(a) -> int:
    p = load_preset(a.preset)
    frames = sorted(Path(a.frames).glob("frame_*.png"))
    if not frames:
        raise DeliveryError(f"no frame_*.png in {a.frames}")
    meant = rendered_rate(a.frames)
    if meant and abs(meant - a.fps) > 0.01:
        raise DeliveryError(f"these frames were rendered for {meant:g} fps; at --fps {a.fps:g} the motion would play "
                            "at the wrong speed")
    size = png_size(frames[0])
    if list(size) != p["render"]["resolution"] and not a.scale:
        raise DeliveryError(f"frames are {size[0]}x{size[1]} but {p['id']} is "
                            f"{p['render']['resolution'][0]}x{p['render']['resolution'][1]}: render at the target size, "
                            "or pass --scale neighbor (pixel art) or lanczos")
    names = [f.name for f in frames]
    if names != [f"frame_{i:04d}.png" for i in range(1, len(frames) + 1)]:
        raise DeliveryError("frames must be frame_0001.png onwards with no gaps")
    out = out_allowed(a.out)
    if out.suffix.lower() != "." + p["video"]["container"]:
        raise DeliveryError(f"{p['id']} writes .{p['video']['container']} files")
    before, gain, limited = loudness_gain(p, a.audio) if a.audio else (None, None, False)
    done = run(encode_command(p, a.frames, a.fps, out, audio=a.audio, gain_db=gain, scale=a.scale, count=len(frames)))
    if done.returncode != 0:
        raise DeliveryError(f"ffmpeg failed: {done.stderr.strip()[:600]}")
    rows = check_file(p, probe(out), faststart=moov_before_mdat(out) if p["video"]["container"] == "mp4" else None,
                      loudness=measure_loudness(out) if a.audio else None, frames=len(frames))
    return report_result(out, p, rows, {
        "schema": "bs.delivery-report.v1", "preset": p["id"], "out": str(out), "frames": len(frames), "fps": a.fps,
        "bytes": out.stat().st_size, "audio_in": a.audio, "loudness_before": before, "gain_db": gain,
        "stopped_by_peak": limited})


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bfs.deliver")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    s = sub.add_parser("shot")
    s.add_argument("--base", required=True)
    s.add_argument("--preset", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--view-transform")
    s.add_argument("--source-fps", type=float, help="the animation's frame rate (default: the shot's fps, else 24)")
    r = sub.add_parser("reframe")
    r.add_argument("--preset", required=True)
    r.add_argument("--in", dest="source", required=True)
    r.add_argument("--mode", choices=("crop", "pad", "blur"), required=True)
    r.add_argument("--focus", type=float, default=0.5)
    r.add_argument("--out", required=True)
    g = sub.add_parser("guide")
    g.add_argument("--preset", required=True)
    g.add_argument("--in", dest="source", required=True)
    g.add_argument("--at", type=float)
    g.add_argument("--out", required=True)
    e = sub.add_parser("encode")
    e.add_argument("--preset", required=True)
    e.add_argument("--frames", required=True)
    e.add_argument("--fps", type=float, required=True)
    e.add_argument("--audio")
    e.add_argument("--out", required=True)
    e.add_argument("--scale", choices=("neighbor", "lanczos"))
    v = sub.add_parser("verify")
    v.add_argument("--preset", required=True)
    v.add_argument("file")
    v.add_argument("--frames-count", type=int)
    a = p.parse_args(argv)
    try:
        if a.cmd == "list":
            for path in sorted(preset_dir().glob("*.json")):
                q = load_preset(path.stem)
                print(f"{q['id']:<22} {q['render']['resolution'][0]}x{q['render']['resolution'][1]:<6} "
                      f"{q['video']['codec']:<10} {q['title']}")
            return 0
        if a.cmd == "shot":
            base = json.loads(Path(a.base).read_text(encoding="utf-8"))
            out = out_allowed(a.out)
            shot = stage_shot(base, load_preset(a.preset), a.view_transform, a.source_fps)
            out.write_text(json.dumps(shot, indent=2) + "\n", encoding="utf-8")
            print(out)
            step = float(shot.get("frame_step", 1.0))
            rate = float(shot.get("fps") or DEFAULT_SOURCE_FPS) / step
            print(f"renders {shot.get('frames', 1)} frames; encode them with --fps {rate:g}"
                  + (" (taken as 24 fps animation: pass --source-fps if it is not)"
                     if not (a.source_fps or base.get("fps")) else ""))
            return 0
        if a.cmd == "encode":
            return cmd_encode(a)
        if a.cmd == "reframe":
            return cmd_reframe(a)
        if a.cmd == "guide":
            return cmd_guide(a)
        q = load_preset(a.preset)
        rows = check_file(q, probe(a.file),
                          faststart=moov_before_mdat(a.file) if q["video"]["container"] == "mp4" else None,
                          loudness=measure_loudness(a.file), frames=a.frames_count)
        for r in rows:
            print(f"{r['status']:<4}  {r['check']:<13} {r['detail']}")
        print("RESULT", worst(rows))
        return 1 if worst(rows) == FAIL else 0
    except (DeliveryError, subprocess.TimeoutExpired, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
