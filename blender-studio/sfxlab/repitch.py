"""Pitch and tempo changes through ffmpeg. Output is PCM s16le WAV at 48 kHz.

Pitch by semitones keeping the length: asetrate (rate scaled by r = 2**(s/12)), resample back to 48 kHz,
then atempo 1/r to restore the duration. Tempo alone: atempo. atempo only takes 0.5 to 2 per stage,
so larger factors are chained. With --formant and the rubberband filter present, rubberband is used
with formant=preserved instead.
"""
from __future__ import annotations

from pathlib import Path

from . import common

PAD_S = 0.3


def atempo_chain(factor: float) -> list[str]:
    """atempo stages whose product is `factor` (each stage inside 0.5 to 2.0)."""
    if factor <= 0:
        raise common.SfxError("tempo factor must be above 0")
    stages = []
    f = factor
    while f > 2.0:
        stages.append("atempo=2.0")
        f /= 2.0
    while f < 0.5:
        stages.append("atempo=0.5")
        f /= 0.5
    if abs(f - 1.0) > 1e-9 or not stages:
        stages.append(f"atempo={f:.8f}")
    return stages


def pitch_tempo_filters(semitones: float, tempo: float = 1.0, formant: bool = False) -> tuple[list[str], bool]:
    """Filter list for pitch (length kept) plus a tempo factor. Returns (filters, formant_preserved)."""
    r = 2.0 ** (semitones / 12.0)
    pitched = abs(semitones) > 1e-9
    if formant and common.ffmpeg_has_filter("rubberband"):
        return [f"rubberband=pitch={r:.8f}:tempo={tempo:.8f}:formant=preserved"], True
    filters = []
    if pitched:
        filters += [f"asetrate={common.OUT_RATE * r:.4f}", f"aresample={common.OUT_RATE}"]
    net_tempo = tempo / r if pitched else tempo
    if abs(net_tempo - 1.0) > 1e-9:
        filters += atempo_chain(net_tempo)
    return filters, False


def process(src, out, semitones: float = 0.0, tempo: float = 1.0, formant: bool = False) -> dict:
    """Write `out` (48 kHz mono-or-stereo PCM WAV). Returns the parameters used."""
    src = Path(src)
    if not src.exists():
        raise common.SfxError(f"{src} not found")
    out = common.ensure_new(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    filters, preserved = pitch_tempo_filters(semitones, tempo, formant)
    # atempo drops the last stretch of a stream (tens of ms), which matters for short sounds. Pad with
    # silence first, then cut to the length the change should give.
    expected = common.media_duration(src) / tempo
    chain = ([f"aresample={common.OUT_RATE}", f"apad=pad_dur={PAD_S}"] + filters
             + [f"atrim=end={expected:.6f}", "asetpts=PTS-STARTPTS", f"aresample={common.OUT_RATE}"])
    r = common.run_ffmpeg(["-i", str(src), "-af", ",".join(chain), "-ar", str(common.OUT_RATE), "-c:a", "pcm_s16le", str(out)])
    if r.returncode != 0 or not out.exists():
        raise common.SfxError("ffmpeg failed: " + r.stderr.decode("utf-8", "replace")[-400:])
    return {
        "input": str(src), "output": str(out), "semitones": semitones, "tempo": tempo,
        "formant_requested": bool(formant), "formant_preserved": preserved,
        "method": "rubberband" if preserved else "asetrate+atempo", "filters": ",".join(chain),
        "sample_rate": common.OUT_RATE, "codec": "pcm_s16le",
        "note": "formant requested but the rubberband filter is not in this ffmpeg; plain method used" if formant and not preserved else "",
    }
