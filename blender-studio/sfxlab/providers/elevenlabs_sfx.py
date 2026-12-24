"""Generated sound effects through ElevenLabs, with a ledger row and a JSON sidecar.

This is a generator, not a search provider, so it is NOT listed in providers.PROVIDERS
(that registry belongs to the sfxlab owner). Call it from code or through
`python -m voicelab sfx --backend elevenlabs`.

ElevenLabs is a hosted, paid service. Without ELEVENLABS_API_KEY this refuses before it
writes any file or ledger row. The licence column records the owner's account terms;
check them before a sound ships.

Ledger: sfx-library/ledger.csv keeps the eight columns fetch.py defines, so the prompt and
the seconds travel inside existing columns (author and source_url) and in full in the
sidecar JSON next to the WAV.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import tempfile
import urllib.parse
from pathlib import Path

from voicelab.backends import elevenlabs as el

from .. import common, fetch

NAME = "elevenlabs"
LICENCE = "ElevenLabs terms; owner account; check the terms before shipping"
ENDPOINT = "/v1/sound-generation"


def target_path(source_id: str, prompt: str) -> Path:
    """sfx-library/raw/elevenlabs/elevenlabs_{id}_{slug}.wav"""
    return common.library_dir() / "raw" / NAME / f"{NAME}_{source_id}_{common.slugify(prompt)}.wav"


def ledger_row(prompt: str, seconds: float, prompt_influence: float, path: Path, sha: str, source_id: str) -> dict:
    try:
        rel = str(path.resolve().relative_to(common.library_dir().resolve())).replace("\\", "/")
    except ValueError:
        rel = str(path)
    return {
        "provider": NAME,
        "id": source_id,
        "file": rel,
        "sha256": sha,
        "licence": LICENCE,
        "author": f"ElevenLabs sound-generation; prompt: {prompt}; seconds: {seconds:g}; prompt_influence: {prompt_influence:g}",
        "source_url": el.DEFAULT_BASE + ENDPOINT + "?" + urllib.parse.urlencode(
            {"prompt": prompt, "seconds": f"{seconds:g}", "prompt_influence": f"{prompt_influence:g}"}),
        "retrieved_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def generate(prompt: str, seconds: float, out_wav=None, prompt_influence: float = el.DEFAULT_PROMPT_INFLUENCE,
             loop: bool = False, model_id=None) -> dict:
    """Generate one sound, write WAV, sidecar and ledger row. Raises el.ElevenLabsNotConfigured without a key."""
    el._key()  # refuse first: no key, no files, no ledger row
    try:
        if common.free_bytes(common.library_dir()) < common.MIN_FREE_BYTES:
            raise common.SfxError("less than 3 GB free on this drive; generation stopped")
    except OSError:
        pass
    with tempfile.TemporaryDirectory(prefix="sfx_el_") as tmp:
        tmp_wav = str(Path(tmp) / "gen.wav")
        info = el.sound_effect(prompt, seconds, tmp_wav, prompt_influence=prompt_influence,
                               loop=loop, model_id=model_id)
        data = Path(tmp_wav).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    source_id = sha[:12]
    dest = Path(out_wav) if out_wav else target_path(source_id, prompt)
    dest = common.ensure_new(dest)
    side = common.ensure_new(dest.with_suffix(".json"))
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "xb") as fh:
        fh.write(data)
    sidecar = {
        "backend": NAME, "prompt": prompt, "seconds_requested": float(seconds),
        "duration_s": info["duration_s"], "sample_rate": info["sample_rate"],
        "prompt_influence": float(prompt_influence), "loop": bool(loop), "model_id": model_id,
        "sha256": sha, "licence": LICENCE,
        "generated_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "file": dest.name,
    }
    side.write_text(json.dumps(sidecar, indent=2, ensure_ascii=False), encoding="utf-8")
    row = ledger_row(prompt, float(seconds), float(prompt_influence), dest, sha, source_id)
    fetch.append_ledger(row)
    return {**row, "path": str(dest), "sidecar": str(side), "duration_s": info["duration_s"]}
