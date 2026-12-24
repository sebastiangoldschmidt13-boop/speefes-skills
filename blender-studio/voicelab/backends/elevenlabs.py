"""ElevenLabs client: text to speech, voice list and sound effects.

ElevenLabs is a hosted, paid service. It is not open source and nothing installs
locally. This module is only a client: it works once the owner puts a key in the
environment variable ELEVENLABS_API_KEY. Without a key every call raises
ElevenLabsNotConfigured before any file is touched and before any network call.

Endpoints and field names were read from the official docs on 2026-11-29
(URLs are listed in the vault note Voice\\Backends):

  POST {base}/v1/text-to-speech/{voice_id}?output_format=...
       body: text, model_id (default eleven_multilingual_v2),
             voice_settings {stability, similarity_boost, style, speed, use_speaker_boost}
  GET  {base}/v2/voices?page_size=..&next_page_token=..
       reply: {"voices": [{"voice_id", "name", ...}], "has_more", "next_page_token"}
  POST {base}/v1/sound-generation?output_format=...
       body: text, duration_seconds (0.5 to 30), prompt_influence (0 to 1, default 0.3),
             loop, model_id (eleven_text_to_sound_v2 or _v3)
  Auth header: xi-api-key

Environment:
  ELEVENLABS_API_KEY    required. Never printed, never written to a file.
  ELEVENLABS_BASE_URL   optional, default https://api.elevenlabs.io (tests point it at a local mock)
  ELEVENLABS_VOICE_ID   optional default voice id for the CLI
  VOICELAB_FFMPEG       optional, default C:\\ai_engine\\tools\\ffmpeg.exe

Audio is requested as mp3_44100_128 (the default format, no paid-tier gate in the docs)
and converted to PCM WAV with ffmpeg. Every HTTP call and every ffmpeg call has a timeout.
"""

import json
import os
import subprocess
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import wave

NAME = "elevenlabs"
ENV_KEY = "ELEVENLABS_API_KEY"
ENV_BASE = "ELEVENLABS_BASE_URL"
ENV_VOICE = "ELEVENLABS_VOICE_ID"
ENV_FFMPEG = "VOICELAB_FFMPEG"
DEFAULT_BASE = "https://api.elevenlabs.io"
DEFAULT_FFMPEG = r"C:\ai_engine\tools\ffmpeg.exe"
AUTH_HEADER = "xi-api-key"

DEFAULT_TTS_MODEL = "eleven_multilingual_v2"
DEFAULT_OUTPUT_FORMAT = "mp3_44100_128"
SFX_MIN_SECONDS = 0.5
SFX_MAX_SECONDS = 30.0
DEFAULT_PROMPT_INFLUENCE = 0.3

HTTP_TIMEOUT_S = 60
SFX_TIMEOUT_S = 120
FFMPEG_TIMEOUT_S = 60
MAX_VOICE_PAGES = 20
USER_AGENT = "bfs-voicelab/0.1 (local studio tool)"

NOT_CONFIGURED = (
    "ElevenLabs is not set up: the environment variable %s is empty or missing. "
    "ElevenLabs is a hosted, paid service (not open source, nothing installs locally); "
    "it needs the owner's own account key. Set %s in the environment, then retry. "
    "Nothing was sent and no file was written." % (ENV_KEY, ENV_KEY)
)


class ElevenLabsError(RuntimeError):
    """Any failure talking to ElevenLabs or converting its audio. Never carries the key."""


class ElevenLabsNotConfigured(ElevenLabsError):
    pass


# ---------------------------------------------------------------- config

def _key():
    key = os.environ.get(ENV_KEY, "").strip()
    if not key:
        raise ElevenLabsNotConfigured(NOT_CONFIGURED)
    return key


def base_url():
    return (os.environ.get(ENV_BASE, "").strip() or DEFAULT_BASE).rstrip("/")


def ffmpeg_path():
    return os.environ.get(ENV_FFMPEG, "").strip() or DEFAULT_FFMPEG


def status():
    """Return a dict describing whether the client can be used. Never raises, never makes a call."""
    if not os.environ.get(ENV_KEY, "").strip():
        return {"available": False, "reason": NOT_CONFIGURED}
    return {"available": True, "base_url": base_url(),
            "note": "key is set; voices are listed from the service only with --remote"}


def _scrub(text, key):
    text = str(text)
    if key:
        text = text.replace(key, "[key]")
    return text


# ---------------------------------------------------------------- HTTP

def _request(method, path, query=None, body=None, timeout=HTTP_TIMEOUT_S):
    """Send one request and return (status, response bytes). Raises ElevenLabsError, never leaks the key."""
    key = _key()
    url = base_url() + path
    if query:
        url += "?" + urllib.parse.urlencode(query)
    headers = {AUTH_HEADER: key, "User-Agent": USER_AGENT, "Accept": "*/*"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        try:
            detail = exc.read().decode("utf-8", "replace")[:300]
        except Exception:
            detail = ""
        raise ElevenLabsError("ElevenLabs answered HTTP %d for %s %s. %s"
                              % (exc.code, method, path, _scrub(detail, key))) from None
    except urllib.error.URLError as exc:
        raise ElevenLabsError("could not reach %s (%s)" % (base_url(), _scrub(exc.reason, key))) from None
    except UnicodeEncodeError:
        raise ElevenLabsError("the value of %s holds characters an HTTP header cannot carry" % ENV_KEY) from None
    except (OSError, ValueError) as exc:  # timeouts and resets
        raise ElevenLabsError("request failed: %s: %s" % (type(exc).__name__, _scrub(exc, key))) from None


# ---------------------------------------------------------------- audio

def _to_wav(audio_bytes, out_wav):
    """Convert whatever ElevenLabs returned (mp3 by default) to a PCM s16le WAV. Exclusive create."""
    if not audio_bytes:
        raise ElevenLabsError("ElevenLabs returned an empty body")
    ffmpeg = ffmpeg_path()
    if not os.path.isfile(ffmpeg):
        raise ElevenLabsError("ffmpeg not found at %s (set %s)" % (ffmpeg, ENV_FFMPEG))
    with tempfile.TemporaryDirectory(prefix="voicelab_el_") as tmp:
        src = os.path.join(tmp, "in.bin")
        dst = os.path.join(tmp, "out.wav")
        with open(src, "wb") as fh:
            fh.write(audio_bytes)
        cmd = [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", src, "-vn", "-c:a", "pcm_s16le", dst]
        try:
            res = subprocess.run(cmd, capture_output=True, timeout=FFMPEG_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            raise ElevenLabsError("ffmpeg timed out after %d s" % FFMPEG_TIMEOUT_S) from None
        if res.returncode != 0 or not os.path.exists(dst) or os.path.getsize(dst) < 100:
            raise ElevenLabsError("ffmpeg could not decode the audio ElevenLabs returned (exit %d)" % res.returncode)
        with open(dst, "rb") as a, open(out_wav, "xb") as b:
            b.write(a.read())


def wav_info(path):
    with wave.open(path, "rb") as w:
        rate = w.getframerate()
        frames = w.getnframes()
        return {"sample_rate": rate, "channels": w.getnchannels(), "sample_width": w.getsampwidth(),
                "frames": frames, "duration_s": round(frames / float(rate), 4) if rate else 0.0}


def _prepare_out(out_wav):
    out_wav = os.path.abspath(out_wav)
    if os.path.exists(out_wav):
        raise FileExistsError("refusing to overwrite %s" % out_wav)
    parent = os.path.dirname(out_wav)
    if parent:
        os.makedirs(parent, exist_ok=True)
    return out_wav


def _unit(name, value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0.0 <= float(value) <= 1.0:
        raise ValueError("%s must be a number from 0 to 1, got %r" % (name, value))
    return float(value)


# ---------------------------------------------------------------- public functions

def list_voices(page_size=100):
    """Return the account's voices as a list of {voice_id, name, category}. One HTTP call per page."""
    _key()
    out = []
    token = None
    for _ in range(MAX_VOICE_PAGES):
        query = {"page_size": int(page_size)}
        if token:
            query["next_page_token"] = token
        _status, raw = _request("GET", "/v2/voices", query=query)
        try:
            doc = json.loads(raw.decode("utf-8"))
            voices = doc["voices"]
        except (ValueError, KeyError, TypeError):
            raise ElevenLabsError("ElevenLabs returned a voice list in an unexpected shape") from None
        for v in voices:
            out.append({"voice_id": v.get("voice_id"), "name": v.get("name"), "category": v.get("category")})
        token = doc.get("next_page_token")
        if not doc.get("has_more") or not token:
            break
    return out


def speak(text, voice_id, out_wav, model_id=DEFAULT_TTS_MODEL, stability=0.5, similarity_boost=0.75,
          output_format=DEFAULT_OUTPUT_FORMAT):
    """Text to speech into `out_wav` (PCM WAV). Returns a dict with rate and duration. Never overwrites."""
    _key()  # first: no key, no work, no files
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is empty")
    if not isinstance(voice_id, str) or not voice_id.strip():
        raise ValueError("voice_id is empty (list voices with: python -m voicelab voices --remote)")
    stability = _unit("stability", stability)
    similarity_boost = _unit("similarity_boost", similarity_boost)
    out_wav = _prepare_out(out_wav)
    body = {"text": text, "model_id": model_id,
            "voice_settings": {"stability": stability, "similarity_boost": similarity_boost}}
    _status, audio = _request("POST", "/v1/text-to-speech/" + urllib.parse.quote(voice_id.strip(), safe=""),
                              query={"output_format": output_format}, body=body)
    _to_wav(audio, out_wav)
    info = wav_info(out_wav)
    info.update({"backend": NAME, "voice": voice_id.strip(), "model_id": model_id, "rate": 0, "path": out_wav})
    return info


def sound_effect(prompt, seconds, out_wav, prompt_influence=DEFAULT_PROMPT_INFLUENCE, loop=False,
                 model_id=None, output_format=DEFAULT_OUTPUT_FORMAT):
    """Generate a sound effect into `out_wav` (PCM WAV). `seconds` must be 0.5 to 30 (docs, 2026-11-29)."""
    _key()
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt is empty")
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) \
            or not SFX_MIN_SECONDS <= float(seconds) <= SFX_MAX_SECONDS:
        raise ValueError("seconds must be from %.1f to %.1f, got %r" % (SFX_MIN_SECONDS, SFX_MAX_SECONDS, seconds))
    prompt_influence = _unit("prompt_influence", prompt_influence)
    out_wav = _prepare_out(out_wav)
    body = {"text": prompt, "duration_seconds": float(seconds), "prompt_influence": prompt_influence}
    if loop:
        body["loop"] = True
    if model_id:
        body["model_id"] = model_id
    _status, audio = _request("POST", "/v1/sound-generation", query={"output_format": output_format},
                              body=body, timeout=SFX_TIMEOUT_S)
    _to_wav(audio, out_wav)
    info = wav_info(out_wav)
    info.update({"backend": NAME, "prompt": prompt, "seconds_requested": float(seconds),
                 "prompt_influence": prompt_influence, "path": out_wav})
    return info


# ---------------------------------------------------------------- adapter for the common backend interface

class Adapter:
    """Gives ElevenLabs the same call shape as sapi and piper: speak(text, out_wav, voice=, rate=)."""

    NAME = NAME

    @staticmethod
    def status():
        return status()

    @staticmethod
    def list_voices():
        return ["%s (%s)" % (v["name"], v["voice_id"]) for v in list_voices()]

    @staticmethod
    def speak(text, out_wav, voice=None, rate=0):
        _key()
        if int(rate) != 0:
            raise ValueError("--rate is not supported by the elevenlabs backend (use the speed setting in a later version)")
        voice_id = (voice or os.environ.get(ENV_VOICE, "")).strip()
        if not voice_id:
            raise ValueError("elevenlabs needs a voice id: pass --voice <voice_id> or set %s. "
                             "List them with: python -m voicelab voices --remote" % ENV_VOICE)
        return speak(text, voice_id, out_wav)
