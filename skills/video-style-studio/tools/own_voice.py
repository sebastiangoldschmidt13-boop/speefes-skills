"""The owner's own voice for films. Runs on this PC only, nothing is uploaded.
python own_voice.py learn RECORDING      video or sound file, 30 s or more, one person, no music
python own_voice.py LINES.json OUT [4]   ["a sentence", {"say": "a loud one!", "feel": "hype"}, ...] -> OUT/01.wav ... and report.json,
                                         best of 4 takes each; feel: calm normal hype shock dry. Goes on where it stopped

Only a voice whose owner said yes, spoken by that person for this use. The recording and the model stay in the
folder OWN_VOICE (default ~/dev/voice): env/ (Python with chatterbox-tts), model/ (Chatterbox Multilingual V3), refAB.wav.
Never put them into a skill, a repository or a chat. Every line carries Chatterbox's inaudible mark for made speech."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, sys, warnings
warnings.filterwarnings('ignore'); HERE = os.environ.get('OWN_VOICE', os.path.join(os.path.expanduser('~'), 'dev', 'voice')).replace('\\', '/'); os.environ['HF_HUB_OFFLINE'] = '1'
import numpy as np
from pathlib import Path
try: import torch, soundfile as sf, chatterbox.mtl_tts as X; from chatterbox.models.tokenizers import tokenizer as _T; from chatterbox.models.t3 import t3 as _A          # only in the voice's own Python
except ImportError: torch = sf = X = _T = _A = None
if _T: _T.ChineseCangjieConverter._init_segmenter = lambda self: setattr(self, 'segmenter', None)          # only Chinese needs it, and it would download a file



class _NoBrake:          # the official code for V3 has no such brake; the old one cuts sentences short
    def __init__(self, *a, eos_idx=0, **k): self.eos_idx = eos_idx
    def step(self, logits, next_token=None): return logits


if _A: _A.AlignmentStreamAnalyzer = _NoBrake


def device():
    """The graphics card when this Python can use it and 4.5 GB are free on it (OWN_VOICE_DEVICE=cpu or cuda decides by hand)."""
    d = os.environ.get('OWN_VOICE_DEVICE')
    if d: return d
    return 'cuda' if torch.cuda.is_available() and torch.cuda.mem_get_info()[0] > 4.5e9 else 'cpu'


def load(folder=HERE + '/model'):
    """Chatterbox Multilingual V3. The released package only names V2, the network is the same."""
    old = X.load_safetensors; X.load_safetensors = lambda p, **k: old(Path(folder) / 't3_mtl23ls_v3.safetensors', **k)
    try: return X.ChatterboxMultilingualTTS.from_local(folder, device())
    finally: X.load_safetensors = old


def say(m, text, seed=1, exaggeration=.5, cfg=.5, temperature=.7):
    torch.manual_seed(seed); np.random.seed(seed); w = m.generate(text, language_id='en', exaggeration=exaggeration, cfg_weight=cfg, temperature=temperature, repetition_penalty=1.2).squeeze().cpu().numpy(); return w[:max(1, len(w) - m.sr // 25)]


def alike(m, wav, sr, ref):
    import librosa; e = lambda x, r: m.ve.embeds_from_wavs([librosa.resample(np.asarray(x, np.float32), orig_sr=r, target_sr=16000)], sample_rate=16000).mean(0)
    a, b = e(wav, sr), e(*ref); return float(a @ b / np.linalg.norm(a) / np.linalg.norm(b))


def words(t):
    """Words without signs; numbers as single digits, so 'forty eight', 'forty-eight' and '48' are the same."""
    import re; U = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen'.split(); Z = 'twenty thirty forty fifty sixty seventy eighty ninety'.split(); t = t.lower().replace("'", '').replace('%', ' percent'); t = re.sub(r'(?<=\d),(?=\d)', '', t); t = re.sub(r'(\d+)\.(\d+)', lambda m: m[1] + ' point ' + ' '.join(m[2]), t); o = []
    for w in re.findall(r'[a-z0-9]+', t):
        w = '0' if w == 'oh' and o and (o[-1] == 'point' or o[-1].isdigit()) else str(U.index(w)) if w in U else str(20 + 10 * Z.index(w)) if w in Z else w
        if w.isdigit() and len(w) == 1 and w != '0' and o and len(o[-1]) == 2 and o[-1].isdigit() and o[-1][1] == '0' and o[-1] != '10' and prev in Z: o[-1] = o[-1][0] + w
        else: o.append(w)
        prev = next((z for z in Z if o[-1] == str(20 + 10 * Z.index(z))), '')
    return o


def whisper():
    import glob, shutil; h = os.path.expanduser('~'); c = os.environ.get('WHISPER_CLI') or shutil.which('whisper-cli') or next(iter(glob.glob(h + '/dev/*/*/whisper/Release/whisper-cli.exe') + glob.glob(h + '/.claude/skills/*/engine/whisper/Release/whisper-cli.exe')), None); m = os.environ.get('WHISPER_MODEL') or next(iter(glob.glob(h + '/dev/*/*/models/ggml-*.bin') + glob.glob(h + '/.claude/skills/*/engine/models/ggml-*.bin')), None)
    if not c or not m: raise OSError('whisper.cpp is needed to check the words: set WHISPER_CLI and WHISPER_MODEL')
    return c, m


def learn(src):
    """Takes the sound of a recording, lifts what a phone in a room loses, and stores the two references."""
    import subprocess, tempfile, wave
    def read(af, f):
        r = subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', src, '-vn', '-ac', '1', '-af', af, '-ar', '24000', '-c:a', 'pcm_s16le', f], capture_output=True, text=True)
        if r.returncode: raise OSError(r.stderr[-300:])
        with wave.open(f) as w: return np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768.
    with tempfile.TemporaryDirectory() as d: g = tilt(read('highpass=f=65', d + '/a.wav')); x = read(f'highpass=f=65,afftdn=nr=10:nf=-52:tn=1,equalizer=f=140:t=q:w=0.8:g={g[0]:.1f},equalizer=f=2600:t=q:w=0.7:g={g[1]:.1f},treble=g={g[2]:.1f}:f=5000,loudnorm=I=-20:TP=-2:LRA=9', d + '/b.wav')
    k = np.where(np.abs(x) > .03)[0]; x = x[max(0, k[0] - 1200):k[-1] + 2400]; os.makedirs(HERE, exist_ok=True)
    with wave.open(HERE + '/refAB.wav', 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes((x * 32767).astype(np.int16).tobytes())
    y = lively_first(x)
    with wave.open(HERE + '/refL.wav', 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes((y * 32767).astype(np.int16).tobytes())
    print(f'{len(x) / 24000:.1f} s learned, tone {[round(float(v), 1) for v in g]} dB -> {HERE}/refAB.wav' + ('' if len(x) > 20 * 24000 else '   WARN: short, 30 s and more sound closer')); return x


def pauses(x, sr=24000):
    """Quiet 10 ms pieces, and the places to cut: the middle of every pause of 0.12 s or more."""
    n = sr // 100; e = np.sqrt((x[:len(x) // n * n].reshape(-1, n) ** 2).mean(1)); q = e < np.percentile(e, 95) * .08; R = []; i = 0
    while i < len(q):
        j = i
        while j < len(q) and q[j] == q[i]: j += 1
        if q[i] and j - i >= 12: R.append((i, j))
        i = j
    return q, R


def tight(x, sr=24000, most=.32):
    """Long pauses cut down, so the model does not learn to wait."""
    n = sr // 100; keep = np.ones(len(x), bool)
    for i, j in pauses(x, sr)[1]:
        k = int((j - i) / 2 - most * 50); m = (i + j) // 2
        if k > 0: keep[(m - k) * n:(m + k) * n] = False
    return x[keep]


def lively_first(x, sr=24000):
    """The model only hears the first 6 to 10 seconds of a reference, so the liveliest stretch goes there: much melody, few pauses (under 30 percent).
    This is a good first pick, not always the best: with one speaker on 2026-12-24 another stretch from a full sentence gave more likeness (0.81
    against 0.78) and more melody (2.5 against 1.9 semitones). So try two or three stretches on the same lines and seeds before you settle."""
    from feeling import melody, move
    q, R = pauses(x, sr); G = [0.] + [(i + j) / 200 for i, j in R] + [len(x) / sr]; C = []
    for a in G:
        for b in G:
            if 7 <= b - a <= 12: f, p = melody(x[int(a * sr):int((a + 6) * sr)], sr); C.append((q[int(a * 100):int(b * 100)].mean() < .3, move(f, p) if p else 0, a, b))
    if not C: return x
    a, b = max(C)[2:]; a, b = int(a * sr), int(b * sr); return np.concatenate([tight(y, sr) for y in (x[a:b], x[b:], x[:a]) if len(y) > sr])


def tilt(x, sr=24000):
    """Low, middle and high correction in dB for a dull or thin recording, 7 dB at most."""
    n = 720; F = x[:len(x) // n * n].reshape(-1, n); e = (F ** 2).mean(1); S = (np.abs(np.fft.rfft(F[e > np.percentile(e, 60)] * np.hanning(n), axis=1)) ** 2).mean(0); f = np.fft.rfftfreq(n, 1 / sr); b = lambda a, c: 10 * np.log10(S[(f >= a) & (f < c)].sum() + 1e-12); m = b(250, 1000)
    return float(np.clip(m + 2 - b(60, 250), -7, 0)), float(np.clip((m - 11 - b(1000, 3000)), 0, 7)), float(np.clip((m - 18 - b(3000, 6000)), 0, 7))


def heard(wav, sr):
    """What a stranger's ear (whisper) understands."""
    import subprocess, tempfile, librosa
    with tempfile.TemporaryDirectory() as d:
        f = d + '/x.wav'; sf.write(f, np.pad(librosa.resample(wav, orig_sr=sr, target_sr=16000), 4000), 16000); r = subprocess.run([whisper()[0], '-m', whisper()[1], '-f', f, '-nt', '-np'], capture_output=True, text=True, encoding='utf-8', errors='replace').stdout
    return ' '.join(r.split())


def misses(want, got):
    """Words wrong, missing or too much."""
    a, b = words(want), words(got); D = np.arange(len(b) + 1)
    for i, x in enumerate(a, 1):
        n = np.r_[i, np.zeros(len(b), int)]
        for j, y in enumerate(b, 1): n[j] = min(D[j] + 1, n[j - 1] + 1, D[j - 1] + (x != y))
        D = n
    return int(D[-1])


def pitch(wav, sr):
    import librosa; f, v, _ = librosa.pyin(np.asarray(wav, np.float32), fmin=60, fmax=300, sr=sr); f = f[v]; return float(np.median(f)) if len(f) > 5 else 0.


FEEL = {  # emotion strength and guidance of the takes, and how far the melody moves (semitones)
    'calm': ([(.6, .5), (.9, .5), (.7, .4), (1.1, .5)], 1.8), 'normal': ([(1.2, .5), (1.8, .5), (.9, .4), (1.5, .4)], 2.4),
    'hype': ([(1.8, .5), (1.5, .4), (2., .5), (1.2, .35)], 3.), 'shock': ([(2., .5), (1.8, .4), (1.5, .5), (1.2, .35)], 3.2), 'dry': ([(.8, .5), (1.2, .5), (1., .4), (.6, .5)], 1.9)}


def stretch(w, sr, want, text, wrong, was):
    """The melody of a take made larger. Tries several strengths and keeps the liveliest one in which every word stays clear: the strongest is not always it."""
    from feeling import lift, melody, move
    f, p = melody(w, sr); q = move(f, p) if p else want; best = (q, w, was)
    if q >= want: return w, was
    for goal, most in ((want, 2.6), (want, 2.2), ((want + q) / 2, 2.2), (q + (want - q) / 4, 2.2)):
        y, _ = lift(w, sr, goal, most); a, b = melody(y, sr); n = move(a, b) if b else 0.
        if n > best[0] + .1 and n < want * 1.35:
            g = heard(y.astype(np.float32), sr)
            if misses(text, g) <= wrong: best = (n, y, g)
        if best[0] >= want * .85: break
    return best[1], best[2]


def good(t, want):
    """No wrong word, at least as close to the owner as finished films are (0.82 to 0.88), lively enough for its feeling, and not rushed."""
    return t[0] == 0 and t[8] >= .84 and t[7] >= want * .9 and 11 <= t[6] <= 23


def make(lines, out, takes=4, m=None):
    """Several takes per line. A line is a text or {"say": text, "feel": calm normal hype shock dry}. Kept: no wrong word first, then the take that sounds like you
    AND moves like you. Its melody is then stretched to the movement of the feeling (feeling.py)."""
    from feeling import melody, move
    m = m or load(); ref = sf.read(HERE + '/refAB.wav', dtype='float32'); L = HERE + '/refL.wav'; m.prepare_conditionals(L if os.path.exists(L) else HERE + '/refAB.wav', exaggeration=1.); os.makedirs(out, exist_ok=True); R = []; own = pitch(*ref); done = json.load(open(out + '/report.json', encoding='utf-8')) if os.path.exists(out + '/report.json') else []
    keep = lambda R: json.dump(R, open(out + '/report.json', 'w', encoding='utf-8'), indent=1, ensure_ascii=False)  # also after a line that is reused: one new line in the middle cut the report off behind it
    for i, l in enumerate(lines, 1):
        text, feel = (l, 'normal') if isinstance(l, str) else (l['say'], l.get('feel', 'normal')); S, want = FEEL[feel]; T = []
        if i <= len(done) and done[i - 1]['line'] == text and os.path.exists(f'{out}/{i:02}.wav') and len(R) == i - 1: R.append(done[i - 1]); keep(R); continue      # goes on after a stop
        for k in range(takes + 4):
            if k >= takes and any(t[0] == 0 for t in T): break
            if k >= 2 and any(good(t, want) for t in T): break          # two takes heard, one of them needs nothing: no third and fourth
            ex, cfg = S[k % len(S)]; w = say(m, text, 100 * i + k + 7, ex, cfg, .8); a = np.where(np.abs(w) > .02)[0]
            if not len(a): continue
            w = w[max(0, a[0] - m.sr // 20):a[-1] + m.sr // 8]; g = heard(w, m.sr); n = len(text) / (len(w) / m.sr); f, p = melody(w, m.sr); q = move(f, p) if p else 0.; al = alike(m, w, m.sr, ref); T.append((misses(text, g), -al + .3 * abs(np.log2(max(p, 40) / own)) + .3 * max(0, np.log2(14 / n)) + (.1 if n > 23 else 0) + .07 * max(0, want - q), k, w, g, round(p), round(n, 1), round(q, 2), al))
        b = min(T, key=lambda t: t[:2]); y, g2 = stretch(b[3], m.sr, want, text, b[0], b[4]); f, p = melody(y, m.sr)
        sf.write(f'{out}/{i:02}.wav', y, m.sr); sf.write(f'{out}/{i:02}_plain.wav', b[3], m.sr); R.append(dict(line=text, feel=feel, heard=g2, wrong_words=misses(text, g2), like_you=round(alike(m, y.astype(np.float32), m.sr, ref), 3), pitch=b[5], moves=[b[7], round(move(f, p), 2) if p else 0], letters_per_second=b[6], take=b[2], takes=len(T), seconds=round(len(y) / m.sr, 2))); print(f'{i:02}', R[-1], flush=True); keep(R)
    print('your own pitch', round(own)); return R


if __name__ == '__main__':
    if len(sys.argv) < 3: sys.exit(__doc__)
    if sys.argv[1] == 'learn': learn(sys.argv[2]); sys.exit(0)
    if not X: sys.exit('run this with the Python in ' + HERE + '/env (see "Own voice" in references/cut-format.md)')
    J = json.load(open(sys.argv[1], encoding='utf-8')); M = load()
    if isinstance(J, list): make(J, sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 4, M)
    else:
        for o, L in J.items(): print('==', o, flush=True); make(L, o, int(sys.argv[2]) if len(sys.argv) > 2 else 4, M)
