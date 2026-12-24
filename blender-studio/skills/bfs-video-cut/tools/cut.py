"""Join video clips with cross fades in Blender's Video Sequencer and write one MP4.

blender -b --factory-startup --python-exit-code 1 -P cut.py -- --out cut.mp4 --fade 12 a.mp4 b.mp4 c.mp4
"""
import argparse
import json
import sys
from pathlib import Path

import bpy


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("clips", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--fade", type=int, default=12, help="cross fade length in frames, 0 for hard cuts")
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    ap.add_argument("--fps", type=int, default=30)
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:])
    out = Path(a.out).resolve()
    if out.exists():
        raise SystemExit(f"refusing to overwrite {out}")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.fps = a.fps
    scene.render.resolution_x, scene.render.resolution_y = a.width, a.height
    editor = scene.sequence_editor_create()
    start, previous, strips = 1, None, []
    for n, clip in enumerate(a.clips):
        path = Path(clip).resolve()
        if not path.is_file():
            raise SystemExit(f"no such clip: {path}")
        strip = editor.strips.new_movie(f"clip{n}", str(path), channel=1 + n % 2, frame_start=start, fit_method="FILL")
        length = strip.frame_final_duration
        if length <= a.fade * 2:
            raise SystemExit(f"{path.name} is shorter than two fades: lower --fade")
        if previous and a.fade:
            # the newer clip fades in over the end of the older one
            strip.blend_type = "ALPHA_OVER"
            top = strip if strip.channel > previous.channel else previous
            up, down = (0.0, 1.0) if top == strip else (1.0, 0.0)
            top.blend_type = "ALPHA_OVER"
            for frame, value in ((start, up), (start + a.fade, down)):
                top.blend_alpha = value
                top.keyframe_insert("blend_alpha", frame=frame)
        strips.append(strip)
        previous = strip
        start += length - (a.fade if n < len(a.clips) - 1 else 0)
    last = strips[-1]
    scene.frame_start = 1
    scene.frame_end = int(last.frame_final_start + last.frame_final_duration - 1)
    scene.render.use_sequencer = True
    scene.render.image_settings.media_type = "VIDEO"
    scene.render.image_settings.file_format = "FFMPEG"
    scene.render.ffmpeg.format = "MPEG4"
    scene.render.ffmpeg.codec = "H264"
    scene.render.ffmpeg.constant_rate_factor = "HIGH"
    scene.render.ffmpeg.audio_codec = "AAC"
    scene.render.use_file_extension = False
    scene.render.filepath = str(out)
    scene.view_settings.view_transform = "Standard"
    out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.render.render(animation=True)
    if not out.exists() or out.stat().st_size < 1000:
        raise SystemExit("no video was written")
    print("RESULT", json.dumps({"saved": str(out), "clips": len(strips), "frames": scene.frame_end,
                                "seconds": round(scene.frame_end / a.fps, 2)}))


main()
