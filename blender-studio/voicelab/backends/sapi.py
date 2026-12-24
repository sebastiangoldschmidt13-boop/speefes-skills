"""Windows SAPI backend (System.Speech through PowerShell).

The text never goes on a command line. It is written to a temporary UTF-8 file
and read back inside PowerShell, so quotes, backslashes and accents are safe.
Process arguments are passed as a list (no shell), and the voice name is also
passed through a file.
"""

import os
import subprocess
import tempfile
import wave

NAME = "sapi"
TIMEOUT_S = 90

_SPEAK_PS1 = r"""
param([string]$Params)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$p = Get-Content -LiteralPath $Params -Raw -Encoding UTF8 | ConvertFrom-Json
$text = [System.IO.File]::ReadAllText($p.text_file, [System.Text.Encoding]::UTF8)
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    if ($p.voice) { $s.SelectVoice($p.voice) }
    $s.Rate = [int]$p.rate
    $s.SetOutputToWaveFile($p.out_wav)
    $s.Speak($text)
} finally {
    $s.Dispose()
}
"""

_LIST_PS1 = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
foreach ($v in $s.GetInstalledVoices()) {
    if ($v.Enabled) { $v.VoiceInfo.Name + '|' + $v.VoiceInfo.Culture.Name }
}
$s.Dispose()
"""


class SapiError(RuntimeError):
    pass


def _powershell():
    return "powershell.exe"


def _run_ps(script_text, args, workdir):
    ps1 = os.path.join(workdir, "run.ps1")
    # UTF-8 with BOM so Windows PowerShell 5.1 reads it correctly.
    with open(ps1, "w", encoding="utf-8-sig", newline="\n") as fh:
        fh.write(script_text)
    cmd = [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
           "-File", ps1] + list(args)
    try:
        res = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT_S)
    except FileNotFoundError as exc:
        raise SapiError("powershell.exe not found: SAPI needs Windows") from exc
    except subprocess.TimeoutExpired as exc:
        raise SapiError("SAPI timed out after %d s" % TIMEOUT_S) from exc
    out = res.stdout.decode("utf-8", "replace")
    err = res.stderr.decode("utf-8", "replace").strip()
    if res.returncode != 0:
        raise SapiError("SAPI failed (exit %d): %s" % (res.returncode, err or out.strip()))
    return out


def list_voices():
    """Return the installed SAPI voice names (enabled voices only)."""
    return [name for name, _culture in list_voices_detailed()]


def list_voices_detailed():
    with tempfile.TemporaryDirectory(prefix="voicelab_") as tmp:
        out = _run_ps(_LIST_PS1, [], tmp)
    result = []
    for line in out.splitlines():
        line = line.strip()
        if "|" in line:
            name, culture = line.split("|", 1)
            result.append((name, culture))
    return result


def wav_info(path):
    with wave.open(path, "rb") as w:
        rate = w.getframerate()
        frames = w.getnframes()
        return {
            "sample_rate": rate,
            "channels": w.getnchannels(),
            "sample_width": w.getsampwidth(),
            "frames": frames,
            "duration_s": round(frames / float(rate), 4) if rate else 0.0,
        }


def speak(text, out_wav, voice=None, rate=0):
    """Speak `text` to `out_wav` (PCM WAV). Returns a dict with rate and duration.

    rate is the SAPI rate, an integer from -10 to 10 (0 is normal).
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is empty")
    rate = int(rate)
    if not -10 <= rate <= 10:
        raise ValueError("rate must be between -10 and 10")
    out_wav = os.path.abspath(out_wav)
    parent = os.path.dirname(out_wav)
    if parent:
        os.makedirs(parent, exist_ok=True)
    if os.path.exists(out_wav):
        raise FileExistsError("refusing to overwrite %s" % out_wav)
    import json
    with tempfile.TemporaryDirectory(prefix="voicelab_") as tmp:
        text_file = os.path.join(tmp, "text.txt")
        with open(text_file, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
        tmp_wav = os.path.join(tmp, "out.wav")
        params_file = os.path.join(tmp, "params.json")
        with open(params_file, "w", encoding="utf-8") as fh:
            json.dump({"text_file": text_file, "voice": voice or "",
                       "rate": rate, "out_wav": tmp_wav}, fh)
        _run_ps(_SPEAK_PS1, [params_file], tmp)
        if not os.path.exists(tmp_wav) or os.path.getsize(tmp_wav) < 100:
            raise SapiError("SAPI produced no audio")
        with open(tmp_wav, "rb") as src, open(out_wav, "xb") as dst:
            dst.write(src.read())
    info = wav_info(out_wav)
    info.update({"backend": NAME, "voice": voice or "(default)", "rate": rate, "path": out_wav})
    return info
