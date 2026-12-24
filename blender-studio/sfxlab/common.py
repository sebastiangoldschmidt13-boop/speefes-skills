"""Shared helpers for sfxlab: paths, licence normalising, one-day cache, HTTP, WAV and ffmpeg."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import urllib.parse
import urllib.request
import wave
from pathlib import Path

import numpy as np

REPO_ROOT = Path(os.environ.get("SFXLAB_ROOT", Path(__file__).resolve().parent.parent))
FFMPEG = os.environ.get("SFXLAB_FFMPEG", r"C:\ai_engine\tools\ffmpeg.exe")
FFPROBE = os.environ.get("SFXLAB_FFPROBE", str(Path(FFMPEG).with_name("ffprobe.exe")))
USER_AGENT = "bfs-sfxlab/0.1 (local sound search tool)"
HTTP_TIMEOUT = 20
FFMPEG_TIMEOUT = 120
CACHE_SECONDS = 24 * 3600
OUT_RATE = 48000
MIN_FREE_BYTES = 3 * 1024 ** 3
MAX_DOWNLOAD_BYTES = 50 * 1024 ** 2  # per file; the contract cap is 200 MB, this tool stays far below it


def library_dir() -> Path:
    return REPO_ROOT / "sfx-library"


def cache_dir() -> Path:
    return library_dir() / "cache"


# ---------------------------------------------------------------- errors

class ProviderDisabled(Exception):
    """Provider cannot run (for example no token). Message is shown as 'disabled: <reason>'."""


class SfxError(Exception):
    """A user-facing failure."""


# ---------------------------------------------------------------- licences

KNOWN_LICENCES = ("cc0", "by", "by-sa")


def normalise_licence(raw) -> str:
    """Map a licence string or URL to cc0, by, by-sa or unknown.

    NC and ND licences, empty values and anything not recognised become unknown.
    Public domain marks (CC PDM, 'Public domain', PD) count as cc0 for use rules.
    """
    if raw is None:
        return "unknown"
    s = str(raw).strip().lower()
    if not s:
        return "unknown"
    s = s.replace("_", "-").replace(" ", "-")
    if re.search(r"(^|[-/])(nc|nd)([-/.]|$)", s) or "noncommercial" in s or "noderiv" in s or "no-deriv" in s:
        return "unknown"
    if "publicdomain/zero" in s or s in ("cc0", "cc0-1.0", "zero", "creative-commons-0", "cc-zero"):
        return "cc0"
    if "publicdomain/mark" in s or s in ("pd", "public-domain", "pdm", "cc-pdm"):
        return "cc0"
    if s.startswith("cc0") or "cc0" in s:
        return "cc0"
    if re.search(r"by-sa", s) or "sharealike" in s:
        return "by-sa"
    if re.search(r"licenses/by/", s) or re.match(r"^(cc-?)?by(-\d[\d.]*)?$", s) or s == "attribution":
        return "by"
    return "unknown"


def make_item(provider, id_, title, licence_raw, duration_s, author, source_url, download_url, **extra) -> dict:
    d = {
        "provider": provider,
        "id": str(id_),
        "title": title or "",
        "licence": normalise_licence(licence_raw),
        "duration_s": None if duration_s is None else round(float(duration_s), 3),
        "author": author or "",
        "source_url": source_url or "",
        "download_url": download_url or "",
        "raw_licence": "" if licence_raw is None else str(licence_raw),
    }
    d.update(extra)
    return d


def keep(item: dict, licence_filter, max_seconds) -> bool:
    allowed = set(licence_filter or KNOWN_LICENCES)
    if item["licence"] not in allowed:
        return False
    if max_seconds is not None and item["duration_s"] is not None and item["duration_s"] > max_seconds:
        return False
    return True


def slugify(text: str, maxlen: int = 40) -> str:
    s = re.sub(r"\.[A-Za-z0-9]{2,4}$", "", text or "")
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return (s[:maxlen].strip("-")) or "sound"


# ---------------------------------------------------------------- HTTP and cache

def http_get_bytes(url: str, headers: dict | None = None, timeout: float = HTTP_TIMEOUT) -> bytes:
    """GET with a timeout. Tests replace this function with a fixture reader."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def build_url(base: str, params: dict) -> str:
    return base + ("&" if "?" in base else "?") + urllib.parse.urlencode(params, doseq=True)


def cached_json(url: str, headers: dict | None = None, ttl: int = CACHE_SECONDS):
    """GET a JSON document, cached in sfx-library/cache for one day. Header values are never cached."""
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]
    path = cache_dir() / f"{key}.json"
    try:
        if path.exists() and time.time() - path.stat().st_mtime < ttl:
            return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    raw = http_get_bytes(url, headers)
    data = json.loads(raw.decode("utf-8"))
    try:
        cache_dir().mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    except OSError:
        pass
    return data


# ---------------------------------------------------------------- WAV and ffmpeg

def read_wav(path) -> tuple[np.ndarray, int]:
    """Read a PCM WAV with the wave module. Returns float64 array shaped (frames, channels) and the rate."""
    with wave.open(str(path), "rb") as w:
        n, ch, sw, sr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw == 2:
        a = np.frombuffer(raw, dtype="<i2").astype(np.float64) / 32768.0
    elif sw == 1:
        a = (np.frombuffer(raw, dtype=np.uint8).astype(np.float64) - 128.0) / 128.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        v = (b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
        v = np.where(v & 0x800000, v - 0x1000000, v)
        a = v.astype(np.float64) / 8388608.0
    elif sw == 4:
        a = np.frombuffer(raw, dtype="<i4").astype(np.float64) / 2147483648.0
    else:
        raise SfxError(f"unsupported WAV sample width {sw}")
    return a.reshape(-1, ch), sr


def write_wav(path, data: np.ndarray, sr: int = OUT_RATE) -> Path:
    """Write float audio in [-1, 1] as PCM s16le. Refuses to overwrite."""
    path = ensure_new(path)
    a = np.asarray(data, dtype=np.float64)
    if a.ndim == 1:
        a = a[:, None]
    a = np.clip(a, -1.0, 1.0)
    pcm = np.round(a * 32767.0).astype("<i2")
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(pcm.shape[1])
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(pcm.tobytes())
    return path


def ensure_new(path) -> Path:
    p = Path(path)
    if p.exists():
        raise SfxError(f"{p} already exists; nothing is ever overwritten, pick a new name")
    return p


def ffmpeg_available() -> bool:
    return Path(FFMPEG).exists()


def run_ffmpeg(args: list[str], timeout: float = FFMPEG_TIMEOUT) -> subprocess.CompletedProcess:
    if not ffmpeg_available():
        raise SfxError(f"ffmpeg not found at {FFMPEG}")
    try:
        return subprocess.run([FFMPEG, "-hide_banner", "-nostdin", "-y", *args], capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        raise SfxError(f"ffmpeg timed out after {timeout}s") from e


_FILTERS_CACHE: dict = {}


def ffmpeg_has_filter(name: str) -> bool:
    if "text" not in _FILTERS_CACHE:
        try:
            r = subprocess.run([FFMPEG, "-hide_banner", "-filters"], capture_output=True, timeout=30)
            _FILTERS_CACHE["text"] = r.stdout.decode("utf-8", "replace")
        except (OSError, subprocess.TimeoutExpired):
            _FILTERS_CACHE["text"] = ""
    return re.search(rf"\s{re.escape(name)}\s", _FILTERS_CACHE["text"]) is not None


def media_duration(path) -> float:
    """Duration in seconds: WAV through the wave module, anything else through ffprobe (with a timeout)."""
    p = Path(path)
    if p.suffix.lower() == ".wav":
        try:
            with wave.open(str(p), "rb") as w:
                return w.getnframes() / float(w.getframerate())
        except (wave.Error, EOFError):
            pass
    try:
        r = subprocess.run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(p)],
                           capture_output=True, timeout=30)
        return float(r.stdout.decode().strip())
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise SfxError(f"cannot read the duration of {p}") from e


def free_bytes(path) -> int:
    p = Path(path)
    while not p.exists() and p.parent != p:
        p = p.parent
    return shutil.disk_usage(p).free
