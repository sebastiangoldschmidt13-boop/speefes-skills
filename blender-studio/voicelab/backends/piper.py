"""Piper backend: a stub until the owner approves the download.

Nothing here fetches anything. It reads two environment variables:

  VOICELAB_PIPER_EXE    full path to piper.exe
  VOICELAB_PIPER_VOICE  full path to a voice model .onnx (its .onnx.json sits beside it)

If either is missing, every call raises PiperNotConfigured with the owner ask.
"""

import os
import subprocess
import wave

NAME = "piper"
ENV_EXE = "VOICELAB_PIPER_EXE"
ENV_VOICE = "VOICELAB_PIPER_VOICE"

OWNER_ASK = (
    "Piper is not set up. This needs two downloads that only the owner can approve: "
    "(1) the piper binary for Windows (piper_windows_amd64.zip, roughly 20 to 25 MB) from "
    "https://github.com/rhasspy/piper/releases, and "
    "(2) one voice from https://huggingface.co/rhasspy/piper-voices "
    "(proposed: en/en_US/ljspeech/medium/en_US-ljspeech-medium.onnx and its .onnx.json, "
    "roughly 61 MB; its dataset is public domain, while lessac, ryan and hfc_female are non-commercial). "
    "Unpack them under the repo folder voicelab\\models\\, then set %s and %s to the two paths. "
    "See the vault note Voice\\Owner-Asks for the one-line ask." % (ENV_EXE, ENV_VOICE)
)


class PiperNotConfigured(RuntimeError):
    pass


_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_EXE = os.path.join(_REPO, "voicelab", "tools", "piper", "piper.exe")
DEFAULT_VOICE = os.path.join(_REPO, "voicelab", "models", "en_US-ljspeech-medium.onnx")


def _config():
    # The owner approved these two downloads on 2026-11-29; the defaults point at them.
    # The environment variables still win when they are set.
    exe = os.environ.get(ENV_EXE, "").strip() or DEFAULT_EXE
    voice = os.environ.get(ENV_VOICE, "").strip() or DEFAULT_VOICE
    if not os.path.isfile(exe) or not os.path.isfile(voice):
        raise PiperNotConfigured(OWNER_ASK)
    if not os.path.isfile(exe):
        raise PiperNotConfigured("%s points to a missing file: %s. %s" % (ENV_EXE, exe, OWNER_ASK))
    if not os.path.isfile(voice):
        raise PiperNotConfigured("%s points to a missing file: %s. %s" % (ENV_VOICE, voice, OWNER_ASK))
    return exe, voice


def status():
    """Return a dict describing whether piper is usable. Never raises."""
    try:
        exe, voice = _config()
    except PiperNotConfigured as exc:
        return {"available": False, "reason": str(exc)}
    return {"available": True, "exe": exe, "voice": voice}


def list_voices():
    """The one configured voice, or an empty list when not set up."""
    st = status()
    if not st["available"]:
        return []
    return [os.path.splitext(os.path.basename(st["voice"]))[0]]


def speak(text, out_wav, voice=None, rate=0):
    """Speak through piper. Untested here: the binary and voice are an owner ask."""
    exe, model = _config()
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is empty")
    out_wav = os.path.abspath(out_wav)
    if os.path.exists(out_wav):
        raise FileExistsError("refusing to overwrite %s" % out_wav)
    os.makedirs(os.path.dirname(out_wav), exist_ok=True)
    # rate -10..10 maps to piper length_scale: faster speech is a smaller scale.
    length_scale = max(0.5, min(2.0, 1.0 - 0.05 * int(rate)))
    cmd = [exe, "--model", model, "--output_file", out_wav, "--length_scale", "%.3f" % length_scale]
    res = subprocess.run(cmd, input=text.encode("utf-8"), capture_output=True, timeout=120)
    if res.returncode != 0 or not os.path.exists(out_wav):
        raise RuntimeError("piper failed (exit %d): %s" % (res.returncode, res.stderr.decode("utf-8", "replace")))
    with wave.open(out_wav, "rb") as w:
        rate_hz, frames = w.getframerate(), w.getnframes()
    return {"backend": NAME, "voice": os.path.basename(model), "rate": int(rate),
            "sample_rate": rate_hz, "frames": frames,
            "duration_s": round(frames / float(rate_hz), 4), "path": out_wav}
