"""Approximate text to viseme timeline (bfs.anim-curve.v1 plus a `visemes` list).

THIS IS APPROXIMATE. It reads the letters of the text, not phonemes, and it does not
listen to the audio. Each letter group becomes a mouth shape, and the shapes are spread
over the audio duration in proportion to a fixed weight per shape. Use it when you have
the line's text and its length but no better aligner. For timing that follows the voice
use `mouth` (amplitude envelope), or a real forced aligner later.

Shapes (jaw_open, round, both 0..1):
  aa    open vowel (a)                      jaw 1.00  round 0.00
  ee    spread vowel (e, i, y)              jaw 0.35  round 0.00
  oh    round open vowel (o)                jaw 0.65  round 0.80
  oo    round closed vowel (u, w, oo, ou)   jaw 0.30  round 1.00
  mbp   lips closed (m, b, p)               jaw 0.00  round 0.00
  fv    lip to teeth (f, v)                 jaw 0.10  round 0.00
  cons  any other consonant, neutral        jaw 0.20  round 0.00
  sil   gap between words and punctuation   jaw 0.00  round 0.00

No randomness: the same text, duration and fps always give the same output.
"""

import json
import math
import os

from . import MOUTH_SCHEMA

SHAPES = {
    "aa": (1.00, 0.00),
    "ee": (0.35, 0.00),
    "oh": (0.65, 0.80),
    "oo": (0.30, 1.00),
    "mbp": (0.00, 0.00),
    "fv": (0.10, 0.00),
    "cons": (0.20, 0.00),
    "sil": (0.00, 0.00),
}
WEIGHTS = {"aa": 1.0, "ee": 0.9, "oh": 1.0, "oo": 0.9, "mbp": 0.5, "fv": 0.5, "cons": 0.5, "sil": 0.0}
WORD_GAP_WEIGHT = 0.4
PUNCT_WEIGHT = 1.2
PUNCTUATION = set(".,!?;:")
ATTACK = 0.75   # same smoothing constants as mouth.py: fast open, slower close
RELEASE = 0.45
METHOD = "letters, not phonemes; spread by fixed weights over the duration"

_DIGRAPH_VOWELS = {"oo": "oo", "ou": "oo", "ow": "oh", "oa": "oh", "ee": "ee", "ea": "ee", "ai": "aa", "ay": "aa"}
_LETTER = {"a": "aa", "e": "ee", "i": "ee", "y": "ee", "o": "oh", "u": "oo", "w": "oo",
           "m": "mbp", "b": "mbp", "p": "mbp", "f": "fv", "v": "fv"}
_SKIP = {"h"}  # a lone h does not move the mouth on its own


def _units(text):
    """Return a list of (shape, source characters) from the text, in order."""
    units = []
    s = text.lower()
    i = 0
    pending_gap = False
    while i < len(s):
        ch = s[i]
        if ch.isspace():
            pending_gap = True
            i += 1
            continue
        if ch in PUNCTUATION:
            units.append(("sil", ch))
            pending_gap = False
            i += 1
            continue
        if not ch.isalpha():
            i += 1
            continue
        if pending_gap and units and units[-1][0] != "sil":
            units.append(("sil", " "))
        pending_gap = False
        pair = s[i:i + 2]
        if pair in _DIGRAPH_VOWELS:
            units.append((_DIGRAPH_VOWELS[pair], pair))
            i += 2
            continue
        if pair in ("th", "sh", "ch", "ph", "wh"):
            units.append(("fv" if pair == "ph" else "cons", pair))
            i += 2
            continue
        if ch in _SKIP:
            i += 1
            continue
        units.append((_LETTER.get(ch, "cons"), ch))
        i += 1
    # merge neighbours with the same shape (double letters)
    merged = []
    for shape, chars in units:
        if merged and merged[-1][0] == shape and shape != "sil":
            merged[-1] = (shape, merged[-1][1] + chars)
        else:
            merged.append((shape, chars))
    return merged


def _weight(shape, chars):
    if shape == "sil":
        return WORD_GAP_WEIGHT if chars == " " else PUNCT_WEIGHT
    return WEIGHTS[shape]


def timeline(text, duration_s):
    """Return the list of visemes spread over duration_s. Contiguous: each start is the previous end."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text is empty")
    duration_s = float(duration_s)
    if not duration_s > 0:
        raise ValueError("duration must be greater than 0")
    units = _units(text)
    if not units:
        units = [("sil", " ")]
    weights = [_weight(sh, ch) for sh, ch in units]
    total = sum(weights)
    if total <= 0:
        units, weights, total = [("sil", " ")], [1.0], 1.0
    out = []
    acc = 0.0
    for idx, ((shape, chars), w) in enumerate(zip(units, weights)):
        start = duration_s * acc / total
        acc += w
        end = duration_s if idx == len(units) - 1 else duration_s * acc / total
        jaw, rnd = SHAPES[shape]
        out.append({"viseme": shape, "chars": chars.strip() or "gap",
                    "start_s": round(start, 4), "end_s": round(end, 4),
                    "jaw_open": jaw, "round": rnd})
    return out


def frames_for(duration_s, fps):
    """Same frame count rule as mouth.py: one frame per hop, rounded up, at least 1."""
    return max(1, int(math.ceil(float(duration_s) * fps - 1e-9)))


def viseme_curve(text, duration_s, fps=24, source="text", backend="text-visemes"):
    """Build the curve dict. Same shape as `mouth`, plus `visemes` and `approximate: true`."""
    fps = int(fps)
    if fps <= 0:
        raise ValueError("fps must be positive")
    vis = timeline(text, duration_s)
    n = frames_for(duration_s, fps)
    jaw, rnd = [], []
    prev_j = prev_r = 0.0
    k = 0
    for i in range(n):
        t = (i + 0.5) / fps
        while k < len(vis) - 1 and t >= vis[k]["end_s"]:
            k += 1
        tj, tr = vis[k]["jaw_open"], vis[k]["round"]
        prev_j += (ATTACK if tj > prev_j else RELEASE) * (tj - prev_j)
        prev_r += (ATTACK if tr > prev_r else RELEASE) * (tr - prev_r)
        jaw.append(round(min(1.0, max(0.0, prev_j)), 4))
        rnd.append(round(min(1.0, max(0.0, prev_r)), 4))
    return {
        "schema": MOUTH_SCHEMA,
        "fps": fps,
        "frames": n,
        "duration_s": round(float(duration_s), 4),
        "jaw_open": jaw,
        "round": rnd,
        "source": source,
        "backend": backend,
        "approximate": True,
        "method": METHOD,
        "text": text,
        "visemes": vis,
    }


def write_curve(curve, out_path):
    out_path = os.path.abspath(out_path)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "x", encoding="utf-8", newline="\n") as fh:
        json.dump(curve, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return out_path
