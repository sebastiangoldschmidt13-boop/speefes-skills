"""voicelab command line: python -m voicelab <command>."""

import argparse
import json
import os
import sys

from . import idle as idle_mod
from . import line as line_mod
from . import mouth as mouth_mod
from .backends import BACKENDS, get_backend


def _err(msg):
    sys.stderr.write("voicelab: %s\n" % msg)
    return 1


def cmd_voices(args):
    out = []
    for name in BACKENDS:
        mod = get_backend(name)
        entry = {"backend": name}
        if name == "elevenlabs":
            # status() never calls the network. The voice list is one HTTP call, only on --remote.
            entry.update(mod.status())
            entry["voices"] = []
            if entry["available"] and args.remote:
                try:
                    entry["voices"] = mod.list_voices()
                except Exception as exc:
                    entry.update({"available": False, "reason": str(exc)})
        elif name == "piper":
            entry.update(mod.status())
            entry["voices"] = mod.list_voices()
        else:
            try:
                entry["voices"] = mod.list_voices()
                entry["available"] = True
            except Exception as exc:  # report, do not crash the listing
                entry.update({"available": False, "voices": [], "reason": str(exc)})
        out.append(entry)
    if args.json:
        print(json.dumps(out, indent=1))
        return 0
    for e in out:
        if e["available"] and e["backend"] == "elevenlabs" and not args.remote:
            print("elevenlabs: key is set; add --remote to list voices (one call to the service)")
        elif e["available"]:
            print("%s: available, %d voice(s)" % (e["backend"], len(e["voices"])))
            for v in e["voices"]:
                print("  - %s" % v)
        else:
            print("%s: not available" % e["backend"])
            print("  %s" % e.get("reason", ""))
    return 0


def cmd_speak(args):
    info = get_backend(args.backend).speak(args.text, args.out, voice=args.voice, rate=args.rate)
    print(json.dumps(info, indent=1))
    return 0


def cmd_sfx(args):
    # Imported here so the other commands never load sfxlab.
    from sfxlab.providers import elevenlabs_sfx
    if args.backend != "elevenlabs":
        raise ValueError("unknown sfx backend %r" % args.backend)
    from sfxlab import common as sfx_common
    try:
        res = elevenlabs_sfx.generate(args.prompt, args.seconds, out_wav=args.out,
                                      prompt_influence=args.prompt_influence, loop=args.loop)
    except sfx_common.SfxError as exc:
        raise RuntimeError(str(exc)) from None
    print(json.dumps({"wav": res["path"], "sidecar": res["sidecar"], "duration_s": res["duration_s"],
                      "sha256": res["sha256"], "licence": res["licence"]}, indent=1))
    return 0


def cmd_visemes(args):
    from . import visemes as visemes_mod
    if (args.wav is None) == (args.duration is None):
        raise ValueError("give exactly one of --wav or --duration")
    if args.wav:
        duration = mouth_mod.read_wav_mono(args.wav)
        duration = len(duration[0]) / float(duration[1])
        source = os.path.basename(args.wav)
    else:
        duration, source = args.duration, "text"
    _refuse_overwrite(args.out)
    curve = visemes_mod.viseme_curve(args.text, duration, fps=args.fps, source=source)
    path = visemes_mod.write_curve(curve, args.out)
    print(json.dumps({"out": path, "frames": curve["frames"], "duration_s": curve["duration_s"],
                      "visemes": len(curve["visemes"]), "approximate": True}, indent=1))
    return 0


def cmd_line(args):
    res = line_mod.write_line(args.project, args.scene, args.shot, args.index, args.text,
                              voice=args.voice, rate=args.rate, backend=args.backend)
    print(json.dumps({"wav": res["wav"], "json": res["json"],
                      "duration_s": res["meta"]["duration_s"],
                      "sample_rate": res["meta"]["sample_rate"],
                      "sha256": res["meta"]["sha256"]}, indent=1))
    return 0


def _backend_for_wav(wav, explicit):
    if explicit:
        return explicit
    sidecar = os.path.splitext(wav)[0] + ".json"
    try:
        with open(sidecar, "r", encoding="utf-8") as fh:
            return json.load(fh).get("backend", "sapi")
    except (OSError, ValueError):
        return "sapi"


def _refuse_overwrite(path):
    if os.path.exists(path):
        raise FileExistsError("refusing to overwrite %s" % path)


def cmd_mouth(args):
    _refuse_overwrite(args.out)
    curve = mouth_mod.mouth_curve(args.wav, fps=args.fps, backend=_backend_for_wav(args.wav, args.backend))
    path = mouth_mod.write_curve(curve, args.out)
    print(json.dumps({"out": path, "frames": curve["frames"], "duration_s": curve["duration_s"],
                      "open_frames": mouth_mod.open_frame_count(curve)}, indent=1))
    return 0


def cmd_idle(args):
    _refuse_overwrite(args.out)
    curve = idle_mod.idle_curves(args.seconds, fps=args.fps, seed=args.seed)
    path = idle_mod.write_curve(curve, args.out)
    print(json.dumps({"out": path, "frames": curve["frames"], "blinks": len(curve["blinks"]),
                      "seed": curve["seed"]}, indent=1))
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="voicelab", description="Voice lines, mouth curves and idle motion.")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("voices", help="list backends and voices")
    s.add_argument("--json", action="store_true")
    s.add_argument("--remote", action="store_true",
                   help="also ask ElevenLabs for its voice list (one network call; needs ELEVENLABS_API_KEY)")
    s.set_defaults(func=cmd_voices)

    s = sub.add_parser("sfx", help="generate a sound effect with a hosted backend (needs a key)")
    s.add_argument("--backend", default="elevenlabs", choices=("elevenlabs",))
    s.add_argument("--prompt", required=True)
    s.add_argument("--seconds", type=float, required=True, help="0.5 to 30")
    s.add_argument("--prompt-influence", type=float, default=0.3, help="0 to 1, default 0.3")
    s.add_argument("--loop", action="store_true")
    s.add_argument("--out", default=None, help="default: sfx-library\\raw\\elevenlabs\\elevenlabs_{id}_{slug}.wav")
    s.set_defaults(func=cmd_sfx)

    s = sub.add_parser("visemes", help="APPROXIMATE text to viseme curve (letters, not phonemes)")
    s.add_argument("--text", required=True)
    s.add_argument("--wav", default=None, help="take the duration from this WAV")
    s.add_argument("--duration", type=float, default=None, help="seconds, when there is no WAV")
    s.add_argument("--fps", type=int, default=24)
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_visemes)

    s = sub.add_parser("speak", help="speak text to a WAV")
    s.add_argument("--voice", default=None, help="voice name; default is the system default")
    s.add_argument("--text", required=True)
    s.add_argument("--out", required=True)
    s.add_argument("--rate", type=int, default=0, help="-10..10 (SAPI), default 0")
    s.add_argument("--backend", default="sapi", choices=BACKENDS,
                   help="sapi (works now), piper (needs owner download) or elevenlabs (paid, needs ELEVENLABS_API_KEY; --voice is a voice id)")
    s.set_defaults(func=cmd_speak)

    s = sub.add_parser("line", help="write a numbered voice line into the project")
    s.add_argument("--project", required=True)
    s.add_argument("--scene", type=int, required=True)
    s.add_argument("--shot", type=int, required=True)
    s.add_argument("--index", type=int, required=True)
    s.add_argument("--text", required=True)
    s.add_argument("--voice", default=None)
    s.add_argument("--rate", type=int, default=0)
    s.add_argument("--backend", default="sapi", choices=BACKENDS)
    s.set_defaults(func=cmd_line)

    s = sub.add_parser("mouth", help="WAV to a mouth curve JSON")
    s.add_argument("wav")
    s.add_argument("--fps", type=int, default=24)
    s.add_argument("--out", required=True)
    s.add_argument("--backend", default=None, help="recorded in the JSON; default read from the sidecar")
    s.set_defaults(func=cmd_mouth)

    s = sub.add_parser("idle", help="seeded breath, head and blink curves")
    s.add_argument("--seconds", type=float, required=True)
    s.add_argument("--fps", type=int, default=24)
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--out", required=True)
    s.set_defaults(func=cmd_idle)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, FileExistsError, FileNotFoundError, RuntimeError, OSError) as exc:
        return _err("%s: %s" % (type(exc).__name__, exc))


if __name__ == "__main__":
    sys.exit(main())
