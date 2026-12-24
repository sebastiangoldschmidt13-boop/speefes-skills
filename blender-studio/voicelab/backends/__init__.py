"""Speech backends. Each backend offers list_voices() and speak(text, out_wav, voice=, rate=)."""

BACKENDS = ("sapi", "piper", "elevenlabs")


def get_backend(name):
    if name == "sapi":
        from . import sapi
        return sapi
    if name == "piper":
        from . import piper
        return piper
    if name == "elevenlabs":
        from . import elevenlabs
        return elevenlabs.Adapter
    raise ValueError("unknown backend %r, expected one of %s" % (name, ", ".join(BACKENDS)))
