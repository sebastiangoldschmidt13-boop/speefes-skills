"""Write one voice line into projects\\{CODE}\\audio\\vo\\ with a .json sidecar."""

import hashlib
import json
import os
import re

from .backends import get_backend

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CODE_RE = re.compile(r"^[A-Z][A-Z0-9]{1,5}$")


def repo_root():
    return os.environ.get("BFS_REPO_ROOT") or DEFAULT_ROOT


def line_name(code, scene, shot, index):
    """IKF, 1, 10, 1 -> IKF_SC01_SH010_vo_001 (no extension)."""
    if not CODE_RE.match(code or ""):
        raise ValueError("project code %r must match ^[A-Z][A-Z0-9]{1,5}$" % (code,))
    for label, value, lo, hi in (("scene", scene, 1, 99), ("shot", shot, 10, 990), ("index", index, 1, 999)):
        if not isinstance(value, int) or not lo <= value <= hi:
            raise ValueError("%s must be an integer from %d to %d, got %r" % (label, lo, hi, value))
    if shot % 10 != 0:
        raise ValueError("shot must be in steps of 10 (SH010, SH020), got %d" % shot)
    return "%s_SC%02d_SH%03d_vo_%03d" % (code, scene, shot, index)


def vo_dir(code, root=None):
    return os.path.join(root or repo_root(), "projects", code, "audio", "vo")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_line(code, scene, shot, index, text, voice=None, rate=0, backend="sapi", root=None):
    """Speak `text` and write the WAV and sidecar. Never overwrites."""
    name = line_name(code, scene, shot, index)
    out_dir = vo_dir(code, root)
    wav = os.path.join(out_dir, name + ".wav")
    sidecar = os.path.join(out_dir, name + ".json")
    if os.path.exists(wav) or os.path.exists(sidecar):
        raise FileExistsError("%s already exists; use the next index, never overwrite" % wav)
    os.makedirs(out_dir, exist_ok=True)
    info = get_backend(backend).speak(text, wav, voice=voice, rate=rate)
    meta = {
        "name": name,
        "project": code,
        "scene": scene,
        "shot": shot,
        "index": index,
        "text": text,
        "backend": backend,
        "voice": info["voice"],
        "rate": int(rate),
        "sample_rate": info["sample_rate"],
        "duration_s": info["duration_s"],
        "sha256": sha256_file(wav),
        "wav": name + ".wav",
    }
    with open(sidecar, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(meta, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return {"wav": wav, "json": sidecar, "meta": meta}
