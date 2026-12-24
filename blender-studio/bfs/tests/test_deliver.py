"""Delivery formats: presets, the ffmpeg command, loudness gain, the file check and a real encode."""

import json
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

import _env

from bfs import deliver

FFMPEG = Path(deliver.FFMPEG)


def info(w=1920, h=1080, codec="h264", pix="yuv420p", rate="48000", tags="bt709", frames="48", audio=True,
         profile="High", acodec="aac"):
    streams = [{"codec_type": "video", "codec_name": codec, "width": w, "height": h, "pix_fmt": pix,
                "profile": profile, "color_primaries": tags, "color_transfer": tags, "color_space": tags,
                "nb_frames": frames}]
    if audio:
        streams.append({"codec_type": "audio", "codec_name": acodec, "sample_rate": rate, "channels": 2})
    return {"streams": streams}


class Presets(unittest.TestCase):
    def test_every_preset_loads_and_masters_use_16_bit(self):
        files = sorted((_env.CODE_ROOT / "data" / "delivery").glob("*.json"))
        self.assertGreaterEqual(len(files), 7)
        for path in files:
            p = deliver.load_preset(path.stem)
            self.assertEqual(p["id"], path.stem)
            if p["video"]["codec"] == "prores_ks":
                self.assertEqual(p["render"]["bit_depth"], 16)
                self.assertIsNone(p["audio"]["loudness_lufs"])

    def test_bad_presets_are_refused(self):
        good = deliver.load_preset("youtube-1080p")
        for change in ({"render": {"resolution": [1921, 1080], "bit_depth": 8}},
                       {"audio": dict(good["audio"], rate=44100)}, {"schema": "x"}):
            with self.assertRaises(deliver.DeliveryError, msg=str(change)):
                deliver.validate(dict(good, **change))


class Command(unittest.TestCase):
    def test_youtube_command_follows_the_upload_rules(self):
        p = deliver.load_preset("youtube-1080p")
        cmd = deliver.encode_command(p, "f", 24, "o.mp4", audio="a.wav", gain_db=3.0, count=48)
        text = " ".join(cmd)
        for want in ("-c:v libx264", "-profile:v high", "-bf 2", "-g 12", "+cgop", "-b:v 12M", "+faststart",
                     "-colorspace bt709", "yuv420p", "-c:a aac", "-b:a 384k", "-ar 48000", "volume=3.00dB",
                     "-t 2.000000"):
            self.assertIn(want, text)
        self.assertIn("-n", cmd)                             # never overwrite

    def test_master_is_prores_10_bit_with_24_bit_sound(self):
        text = " ".join(deliver.encode_command(deliver.load_preset("master-prores-1080p"), "f", 24, "o.mov",
                                               audio="a.wav"))
        for want in ("prores_ks", "-profile:v 3", "yuv422p10le", "pcm_s24le"):
            self.assertIn(want, text)

    def test_gain_reaches_the_target_or_stops_at_the_peak(self):
        self.assertEqual(deliver.gain_for(-20.0, -10.0, -14.0, -1.0), (6.0, False))
        gain, limited = deliver.gain_for(-30.9, -8.4, -14.0, -1.3)
        self.assertTrue(limited)
        self.assertAlmostEqual(gain, 7.1, places=6)
        self.assertEqual(deliver.gain_for(None, -3.0, -14.0, -1.0), (0.0, False))
        self.assertEqual(deliver.gain_for(-20.0, -3.0, None, -1.0), (0.0, False))

    def test_loudness_text_is_parsed(self):
        text = "...\n  Summary:\n\n    I:         -30.9 LUFS\n ...\n  True peak:\n    Peak:       -8.4 dBFS\n"
        self.assertEqual(deliver.parse_ebur128(text), (-30.9, -8.4))

    def test_stage_shot_takes_the_render_settings(self):
        shot = deliver.stage_shot({"samples": 16, "id": "x"}, deliver.load_preset("master-prores-2160p"), "Standard")
        self.assertEqual((shot["resolution"], shot["bit_depth"], shot["quality"], shot["view_transform"]),
                         ([3840, 2160], 16, "final", "Standard"))
        self.assertNotIn("samples", shot)


class Check(unittest.TestCase):
    def test_a_matching_file_passes(self):
        rows = deliver.check_file(deliver.load_preset("youtube-1080p"), info(), faststart=True,
                                  loudness=(-14.2, -1.6), frames=48)
        self.assertEqual(deliver.worst(rows), "PASS", rows)

    def test_wrong_size_codec_and_rate_fail_and_quiet_sound_warns(self):
        p = deliver.load_preset("youtube-1080p")
        rows = {r["check"]: r["status"] for r in deliver.check_file(
            p, info(w=1280, h=720, rate="44100", codec="hevc"), faststart=False, loudness=(-30.0, -8.0), frames=47)}
        for name in ("resolution", "video codec", "sample rate", "frames"):
            self.assertEqual(rows[name], "FAIL", name)
        self.assertEqual(rows["loudness"], "WARN")
        self.assertEqual(rows["fast start"], "WARN")

    def test_moov_order(self):
        atom = lambda kind, size: struct.pack(">I4s", size, kind) + b"\0" * (size - 8)
        with tempfile.TemporaryDirectory() as d:
            a, b = Path(d) / "a.mp4", Path(d) / "b.mp4"
            a.write_bytes(atom(b"ftyp", 16) + atom(b"moov", 24) + atom(b"mdat", 32))
            b.write_bytes(atom(b"ftyp", 16) + atom(b"mdat", 32) + atom(b"moov", 24))
            self.assertTrue(deliver.moov_before_mdat(a))
            self.assertFalse(deliver.moov_before_mdat(b))


def timed(w, h, seconds, fps="30/1", size=1_000_000, rate=8_000_000):
    got = info(w=w, h=h)
    got["streams"][0]["avg_frame_rate"] = fps
    got["format"] = {"duration": str(seconds), "size": str(size), "bit_rate": str(rate)}
    return got


class Platforms(unittest.TestCase):
    def rows(self, preset, facts):
        return {r["check"]: r["status"] for r in deliver.check_file(deliver.load_preset(preset), facts)}

    def test_shorts_fail_over_three_minutes_or_wider_than_tall(self):
        good = self.rows("shorts-vertical", timed(1080, 1920, 179.9))
        self.assertEqual((good["max seconds"], good["aspect range"]), ("PASS", "PASS"))
        self.assertEqual(self.rows("shorts-vertical", timed(1080, 1920, 181))["max seconds"], "FAIL")
        self.assertEqual(self.rows("shorts-vertical", timed(1920, 1080, 30))["aspect range"], "FAIL")

    def test_published_rules_fail_and_weak_ones_only_warn(self):
        reels = self.rows("instagram-reels", timed(1080, 1920, 1200, fps="24/1", size=400_000_000, rate=30_000_000))
        for name in ("min fps", "max seconds", "max bytes", "max bitrate"):
            self.assertEqual(reels[name], "WARN", name)
        self.assertEqual(self.rows("instagram-reels", timed(640, 1136, 10))["min short side"], "FAIL")
        ads = self.rows("tiktok-ads", timed(1080, 1920, 601, size=600_000_000, rate=400_000))
        self.assertEqual((ads["max seconds"], ads["max bytes"], ads["min bitrate"]), ("FAIL", "FAIL", "FAIL"))

    def test_a_value_that_cannot_be_measured_is_never_a_pass(self):
        rows = self.rows("shorts-vertical", info(w=1080, h=1920))
        self.assertEqual(rows["max seconds"], "WARN")

    def test_every_limit_says_what_it_rests_on_and_bad_limits_are_refused(self):
        good = deliver.load_preset("shorts-vertical")
        for limits in ({"max_minutes": {"value": 3, "level": "fail", "basis": "x"}},
                       {"max_seconds": {"value": 3, "level": "maybe", "basis": "x"}},
                       {"max_seconds": {"value": 3, "level": "fail", "basis": ""}},
                       {"aspect_range": {"value": [2, 1], "level": "fail", "basis": "x"}}):
            with self.assertRaises(deliver.DeliveryError, msg=str(limits)):
                deliver.validate(dict(good, limits=limits))
        for path in (_env.CODE_ROOT / "data" / "delivery").glob("*.json"):
            for name, limit in deliver.load_preset(path.stem).get("limits", {}).items():
                if limit["level"] == "fail":
                    self.assertTrue(limit["basis"].startswith("official"), f"{path.stem} {name} fails without a source")

    def test_a_30_fps_platform_retimes_a_24_fps_shot_to_the_same_length(self):
        shot = deliver.stage_shot({"frames": 48}, deliver.load_preset("instagram-reels"))
        self.assertEqual((shot["frames"], shot["fps"], round(shot["frame_step"], 6)), (60, 24.0, 0.8))
        self.assertAlmostEqual(shot["frames"] / (shot["fps"] / shot["frame_step"]), 48 / 24)
        kept = deliver.stage_shot({"frames": 120, "fps": 60}, deliver.load_preset("instagram-reels"))
        self.assertEqual(kept["frames"], 120)
        self.assertNotIn("frame_step", kept)
        self.assertNotIn("frame_step", deliver.stage_shot({"frames": 48}, deliver.load_preset("youtube-1080p")))
        with self.assertRaises(deliver.DeliveryError):
            deliver.stage_shot(shot, deliver.load_preset("instagram-reels"), source_fps=24)

    def test_the_rate_the_frames_were_rendered_for_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(deliver.rendered_rate(d))
            (Path(d) / "stage_report.json").write_text(json.dumps({"output_fps": 30.0}), encoding="utf-8")
            self.assertEqual(deliver.rendered_rate(d), 30.0)

    def test_reframing_never_forces_the_input_range(self):
        p = deliver.load_preset("shorts-vertical")
        for mode in ("crop", "pad", "blur"):
            text = " ".join(deliver.reframe_command(p, "in.mp4", "o.mp4", mode, 30, True))
            self.assertNotIn("in_range", text)
            self.assertIn("1080", text)
            self.assertIn("-n", text.split())
        with self.assertRaises(deliver.DeliveryError):
            deliver.reframe_filter(p, "stretch")
        with self.assertRaises(deliver.DeliveryError):
            deliver.reframe_filter(p, "crop", focus=2)

    def test_a_guide_needs_a_published_safe_zone(self):
        text = " ".join(deliver.guide_command(deliver.load_preset("meta-reels-ads"), "a.png", "g.png"))
        self.assertIn("drawbox=x=0:y=0:w=1440:h=358", text)             # 14% of 2560
        self.assertIn("drawbox=x=0:y=1664:w=1440:h=896", text)          # the bottom 35%
        with self.assertRaises(deliver.DeliveryError):
            deliver.guide_command(deliver.load_preset("tiktok-ads"), "a.png", "g.png")


@unittest.skipUnless(FFMPEG.is_file(), "ffmpeg is not installed")
class RealReframe(unittest.TestCase):
    def test_a_wide_video_becomes_vertical_in_all_three_ways_without_changing_its_greys(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            source = d / "wide.mp4"
            subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "color=c=0x404040:size=640x360:rate=30",
                            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "0.5", "-ac", "2",
                            "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac", str(source)],
                           check=True, timeout=120)
            p = deliver.load_preset("shorts-vertical")
            p = dict(p, render=dict(p["render"], resolution=[360, 640]))
            before = luma(source, 320, 180)
            for mode in ("crop", "pad", "blur"):
                out = d / f"{mode}.mp4"
                done = deliver.run(deliver.reframe_command(p, source, out, mode, 30, True))
                self.assertEqual(done.returncode, 0, f"{mode}: {done.stderr}")
                rows = {r["check"]: r["status"] for r in deliver.check_file(p, deliver.probe(out))}
                for name in ("resolution", "pixel format", "audio codec", "aspect range", "max seconds"):
                    self.assertEqual(rows[name], "PASS", f"{mode} {name}")
                self.assertLessEqual(abs(luma(out, 180, 320) - before), 2, f"{mode} changed the grey")
            self.assertLessEqual(abs(luma(d / "pad.mp4", 180, 20) - 16), 2)     # the added bars are video black

    def test_a_full_range_video_is_brought_to_video_range(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            source = d / "full.mp4"
            subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "color=c=0x404040:size=640x360:rate=30",
                            "-t", "0.2", "-vf",
                            "format=rgb24,scale=in_range=pc:out_range=pc:out_color_matrix=bt709,format=yuv420p",
                            "-c:v", "libx264", "-color_range", "pc", str(source)], check=True, timeout=120)
            stream = deliver.probe(source)["streams"][0]
            self.assertTrue(deliver.needs_colour_conversion(stream), stream)
            self.assertEqual(luma(source, 320, 180), 64)
            p = deliver.load_preset("shorts-vertical")
            p = dict(p, render=dict(p["render"], resolution=[360, 640]))
            for mode in ("pad", "blur"):
                out = d / f"{mode}.mp4"
                done = deliver.run(deliver.reframe_command(p, source, out, mode, 30, False, convert=True))
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertLessEqual(abs(luma(out, 180, 320) - 71), 2, mode)     # 64 full range is 71 video range
        self.assertFalse(deliver.needs_colour_conversion({"color_space": "bt709", "color_range": "tv"}))
        self.assertFalse(deliver.needs_colour_conversion({}))


def luma(path, x, y) -> int:
    """The stored brightness of one pixel of the first frame, with no range or colour conversion."""
    done = subprocess.run([str(FFMPEG), "-v", "error", "-i", str(path), "-frames:v", "1", "-vf",
                           f"extractplanes=y,crop=1:1:{x}:{y}", "-f", "rawvideo", "-"], capture_output=True, check=True,
                          timeout=120)
    return done.stdout[0]


@unittest.skipUnless(FFMPEG.is_file(), "ffmpeg is not installed")
class RealEncode(unittest.TestCase):
    def test_tiny_frames_become_a_file_that_passes_its_check(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            frames = d / "frames"
            frames.mkdir()
            subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=24",
                            "-frames:v", "12", str(frames / "frame_%04d.png")], check=True, timeout=120)
            wav = d / "a.wav"
            subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000",
                            "-t", "0.5", "-ac", "2", str(wav)], check=True, timeout=120)
            p = deliver.load_preset("preview-720p")
            out = d / "o.mp4"
            gain, _ = deliver.gain_for(*deliver.measure_loudness(wav), p["audio"]["loudness_lufs"], -1.3)
            done = deliver.run(deliver.encode_command(p, frames, 24, out, audio=wav, gain_db=gain, count=12))
            self.assertEqual(done.returncode, 0, done.stderr)
            rows = deliver.check_file(p, deliver.probe(out), faststart=deliver.moov_before_mdat(out),
                                      loudness=deliver.measure_loudness(out), frames=12)
            self.assertNotIn("FAIL", [r["status"] for r in rows], rows)
            self.assertEqual(deliver.png_size(frames / "frame_0001.png"), (1280, 720))

    def test_a_grey_frame_keeps_its_brightness_with_and_without_resizing(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            p = deliver.load_preset("preview-720p")
            for w, h, scale in ((1280, 720, None), (2560, 1440, "lanczos"), (640, 360, "neighbor")):
                frames = d / f"f{w}"
                frames.mkdir()
                # tagged sRGB, as Blender writes its PNG frames
                subprocess.run([str(FFMPEG), "-v", "error", "-f", "lavfi", "-i", f"color=c=0x404040:size={w}x{h}",
                                "-vf", "format=rgb24,setparams=color_primaries=bt709:color_trc=iec61966-2-1",
                                "-frames:v", "2", str(frames / "frame_%04d.png")], check=True, timeout=120)
                out = d / f"o{w}.mp4"
                done = deliver.run(deliver.encode_command(p, frames, 24, out, scale=scale, count=2))
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertLessEqual(abs(luma(out, 640, 360) - 71), 1, f"{w}x{h} {scale}")
                rows = {r["check"]: r["status"] for r in deliver.check_file(p, deliver.probe(out))}
                self.assertEqual(rows["colour tags"], "PASS", f"{w}x{h} {scale}")


if __name__ == "__main__":
    unittest.main()
