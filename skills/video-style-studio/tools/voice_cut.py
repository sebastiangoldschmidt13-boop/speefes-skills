"""Cut recorded game scenes to a voice: every shot, caption, graphic and sound hangs on a word that is said.

Commands:
  text CUT.json                 the script alone: pace, openers, empty words, words nobody can hear, claims without a fact
  say CUT.json VOICE.onnx       speak the lines with a local Piper voice into the folder "voice"
  words CUT.json                when each word is said (whisper.cpp if it is there, else measured from the length of the words)
  check CUT.json                script, shots, clips, graphics and sounds. Needs the recordings
  make CUT.json OUT.mp4         the finished 1080x1920 film with a clear voice in front, -13 LUFS, plus OUT_cuts.jpg (one picture per cut)
  smooth FILM.mp4               frozen frames, frames that step back, black flashes
Every field of CUT.json is in references/cut-format.md. A clip is "<scene>/<camera>" below the folder "scenes".
Exit code 0: fine. 1: a FAIL. 2: a file, a program or a skill is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, difflib, functools, glob, json, math, os, re, shutil, subprocess, sys, tempfile, wave, zipfile
import numpy as np

H = os.path.dirname(os.path.abspath(__file__)); HOME = os.path.expanduser('~'); FF = shutil.which('ffmpeg') or 'ffmpeg'; W, T = 1080, 1920; H_ = T; GAP = .07; EARLY = .08; CAP = .12
COL = dict(w=(255, 255, 255), y=(255, 216, 61), r=(255, 76, 76), g=(104, 232, 104), a=(84, 226, 240), p=(206, 122, 255), o=(255, 158, 54))
GRAPHICS = ('text', 'card', 'key', 'timer', 'chat', 'toast', 'bar', 'stamp', 'mark', 'board', 'died', 'flash', 'iris'); SOUNDS = ('whoosh', 'cut', 'pop', 'click', 'tick', 'key', 'chime', 'boom', 'stamp', 'riser', 'swell', 'place', 'step', 'dig', 'pass', 'cards', 'shutter')
GRAPHICS = (*GRAPHICS, 'label', 'inset', 'no', 'item', 'tooltip', 'ruler', 'level', 'note', 'versus'); SOUNDS = (*SOUNDS, 'suck', 'drop', 'heart', 'ding', 'rumble', 'halt', 'sparkle')
sys.path.insert(0, H); import sfx_more; SOUNDS = (*SOUNDS, *sfx_more.MORE)
STORY = ('impact', 'freeze', 'slide', 'fringe', 'dim', 'puff', 'confetti', 'lines', 'spot', 'gray')      # what story.py does to a shot
NEW = ('image', 'panel', 'pill', 'point', 'ringmark', 'forbid', 'count', 'emoji', 'steps', 'chapters', 'big', 'stat', 'recap', 'sticker', 'picture', 'reaction', 'gif', 'letters_shake', 'tier'); WHOLE = ('punch', 'freeze_grey', 'speedlines', 'spotlight', 'alarm', 'crt', 'rewind', 'shockring', 'confetti'); NEW = (*NEW, *WHOLE); GRAPHICS = (*GRAPHICS, *NEW); SHOT_NEW = {'crop', 'crop_to', 'open', 'dissolve', 'glitch', 'blurfill'}      # what overlay.py does
MORE_FX = ('impact', 'lightning', 'smoke_poof', 'sparks', 'glow_outline', 'hologram', 'zoom_blur', 'magnify', 'slide_push', 'zoom_through', 'shape_wipe', 'glitch_cut', 'page_peel', 'pixel_melt'); HUD = tuple('hud_' + k for k in 'health xp toast quest timer versus counter combo alert selection damage target arrow cursor'.split()); WHOLE = (*WHOLE, *MORE_FX); NEW = (*NEW, *MORE_FX, *HUD); GRAPHICS = (*GRAPHICS, *MORE_FX, *HUD)      # vfx_more.py and hud.py
HUD2 = ('comment_card', 'comment_wall', 'hud_craft', 'hud_tier', 'hud_gauge', 'hud_place', 'ability_title', 'hud_ask'); NEW = (*NEW, *HUD2); GRAPHICS = (*GRAPHICS, *HUD2)      # hud2.py
norm = lambda s: re.sub(r'[^a-z0-9]', '', s.lower())
words_of = lambda s: [w for w in s.split() if norm(w)]


def load(p): P = json.load(open(p, encoding='utf-8')); P['_dir'], P['_file'] = os.path.split(os.path.abspath(p)); return P
def rel(P, f): return f if os.path.isabs(f) else os.path.join(P['_dir'], f)
def skill(name, module):
    """A tool of another skill of this pack."""
    for d in (H, os.path.join(H, '..', '..', name, 'tools'), os.path.join(HOME, '.claude', 'skills', name, 'tools')):
        if os.path.exists(os.path.join(d, module + '.py')):
            if d not in sys.path: sys.path.insert(0, d)
            return __import__(module)
    raise OSError(f'the skill {name} is not installed: {module}.py is missing')


def overlay():
    sys.path.insert(0, H); import overlay as m; return m


# ---------- the script
def story():
    """The story mode lies next to this file."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import story as m; return m


def text_check(P):
    o = []; add = lambda *a: o.append(a); L = [l for l in P.get('lines', []) if not l.get('ask')]; facts = P.get('facts', {}); allw = [w for l in L for w in words_of(l['say'])]
    if not L: return [('FAIL', 'lines', 'the script is empty')]
    for k, f in facts.items():
        if not f.get('claim') or not f.get('source'): add('FAIL', 'fact ' + k, 'needs claim and source')
        if f.get('proof') not in ('game', 'game files', 'docs'): add('WARN', 'fact ' + k, 'is not proved in the game yet')
    for i, l in enumerate(L):
        n = f'line {i + 1}'; s = l['say']; w = words_of(s); low = [norm(x) for x in w]; q = l.get('fact')
        if q and q not in facts: add('FAIL', n, f'fact {q} is not in the list')
        if re.search(r'\d|\b(two|three|four|five|six|seven|eight|nine|ten|twenty|thirty|fifty|hundred|thousand|million|half|double|every|never|always|only|exactly)\b', s.lower()) and not q and not l.get('opinion'): add('FAIL', n, 'has a number or an absolute word. Give it a fact, or mark it "opinion": true')
        if len(w) > 16: add('WARN', n, f'{len(w)} words. Split it')
        if i and low and [norm(x) for x in words_of(L[i - 1]['say'])][:1] == low[:1]: add('WARN', n, f'starts with "{w[0]}" like the line before')
        d = {x for x in low if len(x) > 4 and low.count(x) > 1}
        if d: add('WARN', n, 'says a word twice: ' + ', '.join(sorted(d)))
        for x in ('might', 'maybe', 'perhaps', 'probably', 'basically', 'literally'):
            if x in low: add('FAIL' if x in ('might', 'maybe', 'perhaps', 'probably') else 'WARN', n, f'"{x}" makes the claim weak. Prove it or cut it')
        if re.search(r'[;:()\[\]/]|\b[IVX]{2,}\b', s): add('WARN', n, 'has signs or roman numbers that a voice reads wrong')
    for x in ('but', 'so', 'now', 'actually', 'secretly'):
        k = [norm(w) for w in allw].count(x)
        if k > max(2, len(L) // 5): add('WARN', 'script', f'"{x}" comes {k} times')
    if len(words_of(L[0]['say'])) > 12: add('WARN', 'hook', 'is over 12 words. The first second decides')
    if re.match(r'(hey|hi|hello|welcome|in this video|today)\b', L[0]['say'].lower()): add('FAIL', 'hook', 'greets instead of starting')
    if re.search(r'subscribe|follow for|like and', L[-1]['say'].lower()): add('FAIL', 'ending', 'is an outro. End on the twist')
    n = len(allw); add('ok', 'length', f'{n} words, about {n / 3.9:.0f} s at 3.9 words a second')
    if n > 230: add('WARN', 'length', 'is over a minute')
    return o


def wav(p):
    with wave.open(p) as w:
        if w.getsampwidth() != 2: raise ValueError(p + ' must be a 16 bit WAV')
        return np.frombuffer(w.readframes(w.getnframes()), '<i2').reshape(-1, w.getnchannels()).mean(1) / 32768, w.getframerate()


def voice_files(P):
    v = rel(P, P.get('voice', 'voice')); F = sorted(glob.glob(os.path.join(v, '*.wav'))) if os.path.isdir(v) else [v] if os.path.exists(v) else []
    if not F: raise OSError(f'there is no voice at {v}. Run "say", or put 01.wav, 02.wav ... there')
    if len(F) not in (1, len(P['lines'])): raise ValueError(f"{len(F)} voice files for {len(P['lines'])} lines")
    return F


def whisper():
    cli = os.environ.get('WHISPER_CLI') or shutil.which('whisper-cli') or next(iter(glob.glob(HOME + '/.claude/skills/*/engine/whisper/Release/whisper-cli.exe')), None); m = os.environ.get('WHISPER_MODEL') or next(iter(glob.glob(HOME + '/.claude/skills/*/engine/models/ggml-*.bin')), None); return (cli, m) if cli and m else None


def heard(f, tool):
    """[(word, start, end)] that whisper.cpp hears in a WAV."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        a = os.path.join(d, 'a.wav'); subprocess.run([FF, '-v', 'error', '-y', '-i', f, '-ar', '16000', '-ac', '1', a], check=True); r = subprocess.run([tool[0], '-m', tool[1], '-f', a, '-ml', '1', '-sow', '-oj', '-of', os.path.join(d, 'o')], capture_output=True)
        if r.returncode or not os.path.exists(os.path.join(d, 'o.json')): return []
        return [(s['text'].strip(), s['offsets']['from'] / 1000, s['offsets']['to'] / 1000) for s in json.load(open(os.path.join(d, 'o.json'), encoding='utf-8', errors='replace'))['transcription'] if norm(s['text'])]


def spread(ws, a, b): k = np.array([1.4 + len(norm(w)) + 2 * bool(re.search(r'[,.!?]$', w)) for w in ws], float); e = a + np.r_[0, np.cumsum(k)] / k.sum() * (b - a); return [(w, float(e[i]), float(e[i + 1])) for i, w in enumerate(ws)]


def align(ws, a, b, hear, even=False):
    """Script words on the times that were heard. What was heard differently is spread between its neighbours."""
    base = spread(ws, a, b)
    if not hear: return base
    out = [None] * len(ws)
    for i, j, n in difflib.SequenceMatcher(None, [norm(w) for w in ws], [norm(h[0]) for h in hear], False).get_matching_blocks():
        for k in range(n): out[i + k] = (ws[i + k], a + hear[j + k][1], a + hear[j + k][2])
    if sum(o is not None for o in out) < len(ws) * .4: return base
    i = 0
    while i < len(out):
        if out[i] is None:
            j = i
            while j < len(out) and out[j] is None: j += 1
            x = out[i - 1][2] if i else a; y = out[j][1] if j < len(out) else b
            if j - i > 1 and y - x < .1 * (j - i): return base      # several words in no time: a whole sentence was not heard, and the times around it are wrong too (2026-12-29)
            y = max(y, x + .05 * (j - i)); out[i:j] = [(w, x + (y - x) * k / (j - i), x + (y - x) * (k + 1) / (j - i)) for k, w in enumerate(ws[i:j])] if even else spread(ws[i:j], x, y)
        i += 1
    return out


def timing(P, fresh=False):
    """(words [(word, start, end, line)], line spans, seconds of voice). Kept in words.json until a voice file changes."""
    F = voice_files(P); key = [[os.path.basename(f), os.path.getsize(f), int(os.path.getmtime(f))] for f in F] + [l['say'] for l in P['lines']]; c = os.path.join(P['_dir'], 'words.json')
    if os.path.exists(c) and not fresh:
        q = json.load(open(c, encoding='utf-8'))
        if q.get('key') == key: return [tuple(w) for w in q['words']], [tuple(s) for s in q['lines']], q['seconds']
    tool = whisper(); O, S, t = [], [], 0.
    if len(F) == 1:
        x, sr = wav(F[0]); ws = [w for l in P['lines'] for w in words_of(l['say'])]; R = align(ws, 0, len(x) / sr, heard(F[0], tool) if tool else [], is_mc(P)); i = 0
        for n, l in enumerate(P['lines']): k = len(words_of(l['say'])); O += [(*r, n) for r in R[i:i + k]]; S.append((R[i][1], R[i + k - 1][2])); i += k
        t = len(x) / sr
    else:
        for n, (f, l) in enumerate(zip(F, P['lines'])): x, sr = wav(f); d = len(x) / sr; O += [(w, a, b, n) for w, a, b in align(words_of(l['say']), t, t + d, heard(f, tool) if tool else [], is_mc(P))]; S.append((t, t + d)); t += d + GAP
        t -= GAP
    json.dump({'by': 'whisper.cpp' if tool else 'length of the words', 'key': key, 'seconds': t, 'lines': S, 'words': O}, open(c, 'w', encoding='utf-8')); return O, S, t


def moment(P, at, O):
    """Seconds of a phrase ("eight studs", "eight studs#2"), of a line ("line 3") or a plain number."""
    if isinstance(at, (int, float)): return float(at)
    m = re.match(r'line (\d+)([+-][\d.]+)?$', at)
    if m: return next(w[1] for w in O if w[3] == int(m[1]) - 1) + float(m[2] or 0)
    s, n = (at.rsplit('#', 1) + ['1'])[:2] if re.search(r'#\d+$', at) else (at, 1); q = [norm(x) for x in s.split() if norm(x)]; A = [norm(w[0]) for w in O]; hit = [i for i in range(len(A) - len(q) + 1) if A[i:i + len(q)] == q]
    if len(hit) < int(n): raise ValueError(f'"{at}" is not said')
    return O[hit[int(n) - 1]][1]


# ---------- the recordings
def scene_log(P, src):
    f = os.path.join(rel(P, P.get('scenes', 'scenes')), src.split('/')[0]); clip = os.path.join(f, *src.split('/')[1:]) + '.mp4'
    if not os.path.exists(clip): raise OSError(f'there is no clip {clip}')
    q = os.path.join(f, 'log.json'); return clip, json.load(open(q, encoding='utf-8')) if os.path.exists(q) else None, f


def clip_time(P, src, at):
    """Second inside the clip of a number or of a logged event ("go.arrive", "go.arrive-0.3")."""
    if isinstance(at, (int, float)): return float(at)
    _, G, f = scene_log(P, src); cam = src.split('/')[1]; m = re.match(r'(.*?)([+-]\d[\d.]*)?$', at); name, off = m[1], float(m[2] or 0)
    if not G: raise ValueError(f'{src} has no log, so "{at}" cannot be found')
    col, _, ev = name.partition('@'); k = re.match(r'tick (\d+)$', name); e = next((e for e in G['events'] if e['name'] == (ev or name) and (e.get('t') is not None)), None)
    if (k or ev and e) and G.get('player'):                     # "tick 80", or "health@land": the first tick after the event where that value changes
        N = G['player']['columns']; Q = G['player']['rows']
        if ev and col not in N: raise ValueError(f'{src}: the log has no "{col}". It has ' + ', '.join(N))
        Q = [q for q in Q if q[0] >= (int(k[1]) if k else e['t'])]; c = 0 if k else N.index(col); q = next((q for q in Q if k or q[c] != Q[0][c]), None)
        if q is None: raise ValueError(f'{src}: "{name}" never happens')
        e = {'t': q[0], 'rec': q[1]}
    if e is None: raise ValueError(f'{src}: nothing is called "{name}". Events: ' + ', '.join(dict.fromkeys(x['name'] for x in G['events'])))
    if G.get('kind') == 'roblox': return e['t'] - G['cameras'].get(cam, 0) + off
    used = next((os.path.join(f, n) for n in ('cameras_used.json', 'plan.json') if os.path.exists(os.path.join(f, n))), None); C = json.load(open(used, encoding='utf-8')) if used else []; C = C if isinstance(C, list) else C.get('cameras', []); c = next((c for c in C if c.get('name') == cam), {}); R = G['player']['rows']
    first = next((r[1] for r in R if r[0] == c['from']), R[0][1] + c['from'] - R[0][0]) if 'from' in c else max(0, G['lead'] - 10); return (e['rec'] - first) / 20 + .1 + off  # the game's clock: 20 ticks a second, the picture follows two ticks later


@functools.lru_cache(256)
def probe(f):
    r = subprocess.run([FF, '-hide_banner', '-i', f], capture_output=True, text=True, errors='replace').stderr; v = re.search(r'Video:.*? (\d{2,5})x(\d{2,5}).*?([\d.]+) fps', r, re.S); d = re.search(r'Duration: (\d+):(\d+):([\d.]+)', r)
    if not v or not d: raise OSError('cannot read ' + f)
    return int(v[1]), int(v[2]), float(v[3]), int(d[1]) * 3600 + int(d[2]) * 60 + float(d[3]), 'Audio:' in r


@functools.lru_cache(256)
def matrix(f):
    """Colour matrix of a clip. Game recorders write HD colour without saying so, and ffmpeg would guess the old TV one."""
    r = re.search(r'Video:.*?(?:bt709|smpte170m|bt470bg|bt2020)', subprocess.run([FF, '-hide_banner', '-i', f], capture_output=True, text=True, errors='replace').stderr); return 'bt709' if not r or 'bt709' in r[0] else 'bt2020' if 'bt2020' in r[0] else 'bt601'


def shots(P, O, end):
    A = []
    for s in P['shots']:
        t = moment(P, s['at'], O); pic = {'clip': 'room', 'push': .04} if isinstance(s.get('blurfill'), str) else {}      # a picture needs no clip and must not stand still
        A.append({**pic, **({'caption_y': .72} if s.get('blurfill') else {}), **s, '_t': max(0., t - EARLY) if t > 0 else 0.})
    for a, b in zip(A, A[1:] + [{'_t': end}]): a['_e'] = b['_t']
    return A


def check(P, film=True):
    o = text_check(P); add = lambda *a: o.append(a)
    if any(x[0] == 'FAIL' for x in o): return o
    try: O, S, sec = timing(P)
    except (OSError, ValueError) as e: return o + [('FAIL', 'voice', str(e))]
    end = sec + P.get('tail', .35); v = len(O) / max(sec, .1); add('ok' if 3.4 <= v <= 4.6 else 'WARN', 'pace', f'{v:.1f} words a second (aim for 3.8 to 4.0)')
    for a, b in zip(O, O[1:]):
        if b[1] - a[2] > .5: add('WARN', f'pause after "{a[0]}"', f'{b[1] - a[2]:.2f} s of silence')
    if not P.get('shots'): return o + [('FAIL', 'shots', 'there are none')]
    try: A = shots(P, O, end)
    except ValueError as e: return o + [('FAIL', 'shots', str(e))]
    if A[0]['_t'] > 0: add('FAIL', 'shot 1', 'must start at 0')
    if any(k in s for s in A for k in STORY) or P.get('host') or P.get('mode') == 'story' or any(g.get('kind') in story().KINDS for g in P.get('graphics', [])): o += story().check(sys.modules[__name__], P, O, A, end)
    whips = sum(bool(s.get('whip')) for s in A); flash = sum(bool(s.get('flash') or s.get('zoom') or s.get('burst')) for s in A)
    if whips > max(3, len(A) // 8): add('WARN', 'whips', f'{whips} are too many. Keep them for a new place')
    if whips + flash > max(4, len(A) * .3): add('WARN', 'transitions', f'{whips + flash} of {len(A)} cuts. Hard cuts carry a Short')
    for i, s in enumerate(A):
        n = f'shot {i + 1}'; d = s['_e'] - s['_t']
        if d <= .1: add('FAIL', n, f'"{s["at"]}" comes before the shot in front of it'); continue
        if d > 3.2: add('WARN', n, f'stays for {d:.1f} s. Cut every 1.5 to 2')
        if s['clip'] == 'room': continue
        try:
            for src, at in ((s['clip'], s.get('from', 0)), *(((s['band'], s.get('from', 0)),) if s.get('band') else ()), *(((s['split']['clip'], s['split'].get('from', 0)),) if s.get('split') else ())):
                f, _, _ = scene_log(P, src); w, h, fps, L, _ = probe(f); a = clip_time(P, src, at); need = a + d * s.get('speed', 1)
                if a < -.05: add('FAIL', n, f'starts {-a:.2f} s before {src} does')
                if need > L + .12: add('FAIL', n, f'needs {need:.2f} s of {src}, which has {L:.2f} s')
                if s.get('speed', 1) < 1 and fps * s['speed'] < P.get('fps', 30) * .95: add('WARN', n, f'slow motion from {fps:.0f} pictures a second will stutter')
        except (OSError, ValueError) as e: add('FAIL', n, str(e))
        if i and A[i - 1]['clip'] == s['clip'] and isinstance(s.get('from', 0), (int, float)) and s.get('from', 0) == A[i - 1].get('from', 0) and s.get('crop') == A[i - 1].get('crop'): add('WARN', n, 'shows the same moment as the shot before')
    for i, g in enumerate(P.get('graphics', [])):
        n = f'graphic {i + 1}'
        if g.get('kind') not in GRAPHICS: add('FAIL', n, 'kind must be one of ' + ', '.join(GRAPHICS)); continue
        try: a, b = span(P, g, O, end)
        except ValueError as e: add('FAIL', n, str(e)); continue
        if b <= a: add('FAIL', n, 'ends before it starts')
        said = ' '.join(norm(w[0]) for w in O if a - .6 <= w[1] <= b + .3); x = [norm(q) for q in str(g.get('text', '')).split() if norm(q)]
        if g['kind'] in ('text', 'card') and len(x) > 1 and ' '.join(x) in said: add('WARN', n, f'"{g["text"]}" repeats what the voice says')
    for i, s in enumerate(P.get('sounds', [])):
        try: moment(P, s['at'], O)
        except ValueError as e: add('FAIL', f'sound {i + 1}', str(e))
        if not 0 < s.get('gain', 1) <= 3: add('FAIL', f'sound {i + 1}', f'gain {s["gain"]} is a factor, not decibels: 0.5 is half as loud, 1 is normal')
        if s['sound'] not in SOUNDS and not (is_mc(P) and s['sound'] in MC_SOUNDS) and not s['sound'].startswith('game:') and not os.path.exists(rel(P, s['sound'])): add('FAIL', f'sound {i + 1}', f"{s['sound']} is no file and none of " + ', '.join(SOUNDS))
    if any(SHOT_NEW & s.keys() for s in A) or any(g.get('kind') in NEW for g in P.get('graphics', [])): o += overlay().check(sys.modules[__name__], P, O, S, A, end)
    keys = {norm(k) for q in P.get('captions', {}).get('keys', {}) for k in q.split()}; miss = [k for k in keys if k not in {norm(w[0]) for w in O}]
    if miss: add('WARN', 'captions', 'key words that nobody says: ' + ', '.join(sorted(miss)))
    return o


# ---------- the look and sound of a Minecraft film: the game's own letters and sounds, read from the owner's install
MC_COL = dict(w=(255, 255, 255), y=(255, 222, 40), r=(255, 72, 72), g=(90, 230, 90), a=(64, 230, 240), p=(200, 110, 255), o=(255, 160, 40))
MC_CAP = .15; MC_TOP = 1150; MC_TEXT_Y = 700; MC_BLUR = .067; MC_SOUNDS = {'click': 'random/click', 'levelup': 'random/levelup', 'orb': 'random/orb', 'hit': 'damage/hit1', 'explode': 'random/explode1'}; SR = 48000
is_mc = lambda P: P.get('game') == 'minecraft'


def mc_dirs(): return (os.environ.get('GRADLE_USER_HOME') or os.path.join(HOME, '.gradle'), os.path.join(os.environ.get('APPDATA') or HOME, '.minecraft') if os.name == 'nt' else os.path.join(HOME, 'Library', 'Application Support', 'minecraft'))


@functools.lru_cache(1)
def mc_sheet():
    """The game's font picture (16 x 16 letters of 8 x 8) from the newest installed client, or None."""
    g, m = mc_dirs(); jars = glob.glob(g + '/caches/fabric-loom/*/minecraft-client.jar') + glob.glob(m + '/versions/*/*.jar')
    for j in sorted(jars, key=os.path.getmtime, reverse=True):
        try:
            with zipfile.ZipFile(j) as z, z.open('assets/minecraft/textures/font/ascii.png') as f:
                from PIL import Image
                return np.array(Image.open(f).convert('RGBA'))
        except (KeyError, OSError, zipfile.BadZipFile): pass
    return None


@functools.lru_cache(2048)
def mc_words(words, px):
    """RGBA picture of ((word, colour), ...) in the game's letters: px screen pixels per font pixel, the game's drop shadow, a soft dark halo."""
    S = mc_sheet(); row = []; x = 0
    for i, (w, col) in enumerate(words):
        x += 4 if i else 0
        for ch in w:
            k = ord(ch) if ord(ch) < 256 else 63; on = S[k // 16 * 8:k // 16 * 8 + 8, k % 16 * 8:k % 16 * 8 + 8, 3] > 0; used = np.nonzero(on.any(0))[0]; wide = int(used[-1]) + 1 if len(used) else 3; row.append((x, on[:, :wide], col)); x += wide + 1
    o = np.zeros((9, x + 1, 4), np.uint8)
    for off, dim in ((1, 4), (0, 1)):                                # the shadow first, the letter over it
        for x0, on, col in row: o[off:off + 8, x0 + off:x0 + off + on.shape[1]][on] = (*(c // dim for c in col), 255)
    import cv2
    o = np.repeat(np.repeat(o, px, 0), px, 1); h, w = o.shape[:2]; q = np.zeros((h + 12, w + 12, 4), np.uint8)
    a = np.zeros(q.shape[:2], np.float32); a[6:6 + h, 6:6 + w] = (o[..., 3] > 0) * (180 / 255); a = cv2.GaussianBlur(a, (0, 0), 3)
    top = np.zeros_like(q); top[6:6 + h, 6:6 + w] = o; A = top[..., 3:] / 255.; al = A[..., 0] + a * (1 - A[..., 0])
    q[..., :3] = np.where(al[..., None] > 0, top[..., :3] * A / np.maximum(al[..., None], 1e-6), 0); q[..., 3] = np.round(al * 255); return q


def mc_captions(P, O, end):
    """Up to three words, cut at a comma or a full stop, capitals, on screen until the next ones come."""
    c = P.get('captions', {}); keys = {norm(w): v for k, v in c.get('keys', {}).items() for w in k.split()}; n = c.get('words', 3); G = [[]]
    for w in O:
        G[-1].append(w)
        if len(G[-1]) >= n or re.search(r'[.,:;?!]$', w[0]): G.append([])
    G = [g for g in G if g]; o = []
    for i, g in enumerate(G):
        a = max(0., g[0][1] - MC_CAP) if i else 0.; b = G[i + 1][0][1] - MC_CAP if i + 1 < len(G) else min(end, g[-1][2] + .6)
        ws = tuple((re.sub(r'^["\']+|[.,:;?!"]+$', '', w[0]).upper(), MC_COL.get(keys.get(norm(w[0]), 'w'), MC_COL['w'])) for w in g); px = c.get('size', 7); q = mc_words(ws, px)
        if q.shape[1] > 1000: q = mc_words(ws, max(1, px - 2))
        if not c.get('sing'): o.append((a, b, q, a) if c.get('pop') or c.get('box') else (a, b, q)); continue
        T_ = [a, *(max(a, w[1] - .05) for w in g[1:]), b]
        for n_ in range(len(g)):
            d = tuple((s, col if m == n_ else tuple(v * 3 // 5 for v in col)) for m, (s, col) in enumerate(ws))
            if T_[n_ + 1] > T_[n_]: o.append((T_[n_], T_[n_ + 1], mc_words(d, px if q.shape[1] <= 1000 else max(1, px - 2)), a))
    return o


def over(im, q, x, y):
    """RGBA picture q with its top left corner at x, y."""
    h, w = q.shape[:2]; a, b = max(0, -y), max(0, -x); r = im[max(0, y):min(T, y + h), max(0, x):min(W, x + w)]
    if r.size: s = q[a:a + r.shape[0], b:b + r.shape[1]]; A = s[..., 3:].astype(np.float32) / 255; r[:] = np.round(r * (1 - A) + s[..., :3] * A).astype(np.uint8)


def mc_text(P, im, g, u, sec):
    """Big words that spring in (0.22 s) and shrink away (0.15 s)."""
    q = mc_words(((str(g['text']), MC_COL.get(g.get('color', 'y'), MC_COL['y'])),), round(12 * g.get('size', 1.)))
    fps = P.get('fps', 30); u = int(u * fps + 1e-6) / fps   # whole frames since its first one, as the original editor counts them
    if u < .22: v = u / .22 - 1; k = 1 + v * v * (2.9 * v + 1.9)
    else: k = min(1., max(0., (sec - u) / .15))
    if k <= .02: return
    if k != 1:
        import cv2
        q = cv2.resize(q, (max(1, int(q.shape[1] * k)), max(1, int(q.shape[0] * k))), interpolation=cv2.INTER_NEAREST)
    over(im, q, int(g.get('x', .5) * W - q.shape[1] / 2), int(g.get('y', MC_TEXT_Y / T) * T - q.shape[0] / 2))


def pcm(f, at=0., sec=None):
    """A sound as stereo float at 48 kHz (a mono source comes out 3 dB down per side, as ffmpeg spreads it)."""
    q = subprocess.run([FF, '-v', 'error', '-ss', f'{max(0, at):.4f}', *(['-t', f'{sec:.4f}'] if sec else []), '-i', f, '-vn', '-ac', '2', '-ar', str(SR), '-f', 'f32le', '-'], capture_output=True).stdout; return np.frombuffer(q, '<f4').reshape(-1, 2).T.astype(float)


def mc_asset(name):
    """A sound file of the installed game by its asset name, or None."""
    g, m = mc_dirs()
    for base in (g + '/caches/fabric-loom/assets', m + '/assets'):
        for idx in sorted(glob.glob(base + '/indexes/*.json'), key=os.path.getmtime, reverse=True):
            o = json.load(open(idx)).get('objects', {}).get(f'minecraft/sounds/{name}.ogg')
            if o and os.path.exists(f := os.path.join(base, 'objects', o['hash'][:2], o['hash'])): return f
    return None


def mc_effect(name):
    """(stereo samples, seconds it starts before its moment) of a sound of a Minecraft cut."""
    if name in MC_SOUNDS: f = mc_asset(MC_SOUNDS[name]); return (pcm(f) if f else None), 0.
    mono = .7071
    if name == 'pop':                                                # a short 520 Hz blip
        t = np.arange(int(.09 * SR)) / SR; x = .05 * np.sin(2 * np.pi * 520 * t) * np.minimum(1, t / .004) * np.clip((.09 - t) / .07, 0, 1); return np.stack([x, x]) * mono, 0.
    n = int(.45 * SR); t = np.arange(n) / SR; f = np.fft.rfftfreq(n, 1 / SR)            # whoosh: pink noise between 300 Hz and 5 kHz, swelling then fading
    spec = np.fft.rfft(np.random.default_rng(7).standard_normal(n)) / np.sqrt(np.maximum(f, 20)); spec /= np.sqrt(1 + (300 / np.maximum(f, 1)) ** 4) * np.sqrt(1 + (f / 5000) ** 4)
    x = np.fft.irfft(spec, n); x *= .072 / np.sqrt((np.fft.irfft(np.fft.rfft(np.random.default_rng(7).standard_normal(n)) / np.sqrt(np.maximum(f, 20)), n) ** 2).mean())
    x *= np.where(t < .15, 10 ** (-5 * (1 - t / .15)), 1) * np.clip((.43 - t) / .25, 0, 1); return np.stack([x, x]) * mono, .22


def spoken(P, n):
    """The lines one after the other, n samples at 48 kHz, as they were recorded."""
    o = np.zeros(n); t = 0.
    for f in voice_files(P): x, sr = wav(f); y = pcm(f).mean(0); a = round(t * SR); y = y[:max(0, n - a)]; o[a:a + len(y)] += y; t += len(x) / sr + GAP
    return o


def finish(P, bed, n, path):
    """Voice in front, everything else under it (voice_mix.py). Prints the numbers that say how clear it is."""
    M = skill('video-style-studio', 'voice_mix'); y, r = M.mix(spoken(P, n), bed[:, :n], P.get('loudness', M.LOUD), over=P.get('voice_over', M.OVER)); M.write(path, y); P['_mix'] = r; print('sound | voice {over} LU over the rest (worst {worst}), clearness {clear} dB, lines even within {even} LU, {LUFS} LUFS, peak {peak} dBTP'.format(**r)); return path


RBX = {'jump': 'action_jump.mp3', 'land': 'action_jump_land.mp3', 'steps': 'action_footsteps_plastic.mp3', 'up': 'action_get_up.mp3', 'explode': 'impact_explosion_03.mp3', 'ouch': 'ouch.ogg', 'splash': 'impact_water.mp3', 'fall': 'action_falling.ogg'}


def rbx_file(name):
    """A sound of the installed Roblox player. It is read there and never copied into a project."""
    q = sorted(glob.glob(os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Roblox', 'Versions', '*', 'content', 'sounds', RBX.get(name, '-'))), key=os.path.getmtime); return q[-1] if q else None


def rbx_moves(P, A):
    """[(film second, sound, gain, length)] from the scene log: every jump, landing and walk that a shot shows."""
    o = []
    for s in A:
        if s['clip'] == 'room': continue
        _, G, _ = scene_log(P, s['clip']); cam = s['clip'].split('/')[-1]
        if not G or cam not in G.get('cameras', {}): continue
        v = s.get('speed', 1.); z = G['cameras'][cam] + clip_time(P, s['clip'], s.get('from', 0)); d = s['_e'] - s['_t']; see = lambda t: 0 <= (t - z) / v < d - .04; at = lambda t: s['_t'] + (t - z) / v; E = {e['name']: e['t'] for e in G['events'] if e.get('t') is not None}; J = sorted(t for k, t in E.items() if re.fullmatch(r'j\d+', k)); stop = [t for k, t in E.items() if k == 'hop_go.arrive']
        o += [(at(t), 'jump', .55, None) for t in J if see(t)] + [(at(t - .02), 'land', .8, None) for t in J[1:] + stop if see(t - .02)]
        for k, t in E.items():
            if k.startswith('run') and k.endswith('_go') and k + '.arrive' in E: a, b = max(t, z), min(E[k + '.arrive'], z + d * v); b - a > .15 and o.append((at(a), 'steps', .5, (b - a) / v))
    return o


def mc_sound(P, O, A, end, folder, R):
    """Voice as recorded, the clips' own game sound under it, the named sounds. The loudness is set when the film is put together."""
    n = round(end * SR); mix = np.zeros((2, n)); used = 0
    def put(x, t, g=1.):
        a = max(0, round(t * SR)); x = x[:, :max(0, n - a)]; mix[:, a:a + x.shape[1]] += x * g
    for s in A:
        if s['clip'] == 'room': continue
        f = scene_log(P, s['clip'])[0]
        if not probe(f)[4] or s.get('speed', 1) != 1: continue
        x = pcm(f, clip_time(P, s['clip'], s.get('from', 0)), s['_e'] - s['_t']); used += bool(x.size and np.abs(x).max() > .003); put(x, s['_t'], 10 ** (P.get('game_db', -14) / 20))
    E = [(s['_t'], 'whoosh', .9) for i, s in enumerate(A) if i and s.get('whip')] + [(s['_t'] - .02, 'pop', 1.2) for s in A if s.get('burst')]; other = []
    if P.get('auto_sounds'):
        E += [(s['_t'] + h, 'boom', .8) for s in A for h in s.get('shake', [])] + [(span(P, g, O, end)[0] + .03, 'pop', .8) for g in P.get('graphics', []) if g['kind'] in ('text', 'card') and not g.get('quiet')]
    if any(s.get('open') for s in A) or any(g.get('kind') in NEW for g in P.get('graphics', [])): E += overlay().sounds(sys.modules[__name__], P, O, A, end)
    if P.get('sound_design', False): E += story().design(sys.modules[__name__], P, O, A, end)
    E += [(moment(P, s['at'], O) + s.get('after', 0), s['sound'], s.get('gain', 1), s.get('len')) for s in P.get('sounds', [])]
    for t, d in story().hushes(sys.modules[__name__], P, O, A):            # a short hole in the game's own sound right before a hit makes the hit bigger
        a, b = max(0, round((t - d) * SR)), min(n, round(t * SR)); k = min(b - a, SR // 25)
        if b > a: q = np.full(b - a, .06); q[:k] = np.linspace(1, .06, k); mix[:, a:b] *= q
    for t, name, g, *ln in E:
        if name in MC_SOUNDS or name in ('pop', 'whoosh'):
            x, lead = mc_effect(name)
            if x is None: print('WARN |', name, '| not found in the installed game')
            else: put(x, t - lead, g)
        elif name in SOUNDS or name.startswith('game:'): other.append(dict(t=round(max(0, t), 3), sound='place' if name.startswith('game:') else name, gain=g, pan=0, len=ln[0] if ln else None, **({'game': name[5:]} if name.startswith('game:') else {})))
        else: put(pcm(rel(P, name)), t, g)
    mu = P.get('music', {}); v = mu.get('voice', 'block'); C = dict(style=v, voice=v, seconds=round(end, 3), bpm=mu.get('bpm') or R.VOICES[v]['bpm'], end_hit=round(max(0, end - 2.5), 3), loop=False, events=sorted(other, key=lambda e: e['t']), music_db=mu.get('db', -5), sfx_db=0)
    if other or (not mu.get('file') and mu.get('on', True)): R.load_dsp()
    if other: q = R.effects(C)[:, :n]; mix[:, :q.shape[1]] += q
    if mu.get('file'): put(pcm(rel(P, mu['file']), mu.get('start', 0), end), 0, 10 ** (mu.get('db', -18) / 20))
    elif mu.get('on', True): m = R.music(C)[:, :n]; mix[:, :m.shape[1]] += m * 10 ** (mu.get('db', -12) / 20)
    p = os.path.join(folder, 'mix.wav')
    return finish(P, mix, n, p), used


def measure(f):
    """(LUFS, true peak dBTP) of a finished film."""
    r = subprocess.run([FF, '-hide_banner', '-nostats', '-i', f, '-vn', '-af', 'ebur128=peak=true', '-f', 'null', '-'], capture_output=True, text=True, errors='replace').stderr
    i = re.findall(r'I:\s+(-?[\d.]+) LUFS', r); p = re.findall(r'Peak:\s+(-?[\d.]+) dBFS', r); return float(i[-1]) if i else -99., float(p[-1]) if p else -99.


# ---------- letters and graphics
def font_file(P):
    f = P.get('font', 'minecraft' if P.get('game') == 'minecraft' else 'roblox')
    if f == 'minecraft': return None
    if f != 'roblox': return rel(P, f)
    c = glob.glob(os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Roblox', 'Versions', '*', 'content', 'fonts', 'FredokaOne-Regular.ttf')) + glob.glob('/Applications/RobloxStudio.app/Contents/Resources/content/fonts/FredokaOne-Regular.ttf')
    if not c: raise OSError('the Roblox font is not on this computer. Install Studio or give "font": a .ttf file')
    return c[0]


@functools.lru_cache(4096)
def letters(txt, size, col, font):
    """RGBA picture of a text with a dark edge. size is the height of a capital letter in pixels."""
    if font is None:
        E = skill('speefe-mc', 'explainer'); px = max(2, round(size / 7)); m = E.lettering(txt, px); q = px * 2; h, w = m.shape; M = np.zeros((h + 2 * q, w + 2 * q), np.uint8); M[q:q + h, q:q + w] = m; import cv2; edge = np.maximum(cv2.dilate(M, np.ones((px + 1, px + 1), np.uint8)), np.roll(M, (px, px), (0, 1))); o = np.zeros((*M.shape, 4), np.uint8); o[..., :3] = np.where(M[..., None] > 0, col, (14, 14, 18)); o[..., 3] = edge; return o
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(font, round(size * 1.42)); e = max(2, round(size * .13)); a, _, c, _ = f.getbbox(txt, stroke_width=e); b, d = f.getbbox('Hgy', stroke_width=e)[1::2];  # one height for all words, so they share a line
    im = Image.new('RGBA', (c - a + 4, d - b + 4 + e), (0, 0, 0, 0)); D = ImageDraw.Draw(im); D.text((2 - a, 2 - b + e), txt, (10, 12, 20, 255), f, stroke_width=e, stroke_fill=(10, 12, 20, 255)); D.text((2 - a, 2 - b), txt, (*col, 255), f, stroke_width=e, stroke_fill=(16, 18, 28, 255)); D.text((2 - a, 2 - b), txt, (*col, 255), f); return np.array(im)


def lay(im, q, cx, cy, k=1., al=1.):
    """Put an RGBA picture on the frame, its middle at cx, cy."""
    if k != 1:
        import cv2
        q = cv2.resize(q, (max(1, round(q.shape[1] * k)), max(1, round(q.shape[0] * k))), interpolation=cv2.INTER_LINEAR if k < 3 else cv2.INTER_NEAREST)
    h, w = q.shape[:2]; x, y = round(cx - w / 2), round(cy - h / 2); a, b = max(0, -y), max(0, -x); r = im[max(0, y):min(T, y + h), max(0, x):min(W, x + w)]
    if r.size: s = q[a:a + r.shape[0], b:b + r.shape[1]]; A = s[..., 3:].astype(np.float32) / 255 * al; r[:] = (r * (1 - A) + s[..., :3] * A).astype(np.uint8)


def box(w, h, fill, line=None, r=0, lw=6, al=235):
    from PIL import Image, ImageDraw
    im = Image.new('RGBA', (int(w), int(h)), (0, 0, 0, 0)); ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), r, (*fill, al), (*line, 255) if line else None, lw); return np.array(im)


def stackpic(rows, pad, back, gap=14, left=False):
    w = max(r.shape[1] for r in rows) + 2 * pad; h = sum(r.shape[0] for r in rows) + gap * (len(rows) - 1) + 2 * pad; o = back(w, h); y = pad
    for r in rows: x = pad if left else (w - r.shape[1]) // 2; s = o[y:y + r.shape[0], x:x + r.shape[1]]; A = r[..., 3:] / 255.; s[..., :3] = s[..., :3] * (1 - A) + r[..., :3] * A; s[..., 3] = np.maximum(s[..., 3], r[..., 3]); y += r.shape[0] + gap
    return o


def span(P, g, O, end):
    if g.get('kind') in MORE_FX: import vfx_more; return vfx_more.span(sys.modules[__name__], P, g, O, end)
    if g.get('kind') in HUD2: import hud2; return hud2.span(sys.modules[__name__], P, g, O, end)
    mc = is_mc(P) and g.get('kind') == 'text'      # the game's big words: on the word itself, two seconds unless said otherwise
    a = max(0., moment(P, g['at'], O) - (0 if mc else .06)); b = moment(P, g['until'], O) - (GAP + .01 if mc else .05) if 'until' in g else a + g.get('dur', 2. if mc else 1.2)
    t = next((moment(P, f'line {i + 1}', O) for i, l in enumerate(P.get('lines', [])) if l.get('ask')), None) if not g.get('ask') else None   # what belongs to the film ends where the request starts
    return a, min(b, end, t if t and t > a + .3 else end)


def back(P, lit=False):
    mc = P.get('game') == 'minecraft'
    if mc: return lambda w, h: box(w, h, (18, 4, 24), (74, 24, 160), 0, 8, 235)
    return lambda w, h: box(w, h, (28, 32, 48), (255, 255, 255) if lit else (84, 96, 140), 26, 7, 240)


def graphic(P, g, u, sec, font):
    """RGBA picture of a graphic, u seconds after it came."""
    if g['kind'] in story().KINDS: return story().graphic(sys.modules[__name__], P, g, font, u)
    k = g['kind']; c = COL.get(g.get('color', 'y'), COL['y']); z = g.get('size', 1.); L = lambda s, h, q=COL['w']: letters(s, round(h * z), q, font)
    if k == 'text': return stackpic([L(s, 92, c) for s in str(g['text']).split('\n')], 0, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8))
    if k == 'card': return stackpic([L(s, 54, c if i == 0 else COL['w']) for i, s in enumerate(str(g['text']).split('\n'))], 34, back(P))
    if k == 'key': down = u % .5 < .18; q = L(str(g['text']), 58); return stackpic([q], 34, lambda w, h: box(max(w, h), h, (64, 70, 86) if not down else (60, 130, 70), (230, 232, 240), 18, 8, 250))
    if k == 'timer':
        a, b = g.get('start', 0), g.get('end', 10); v = a + (b - a) * min(1, u / max(.05, g.get('take', sec))); f = u / max(.05, g.get('take', sec)); hot = COL['g'] if f < .5 else COL['y'] if f < .75 else COL['r']; return stackpic([L(f"{v:.{g.get('digits', 1)}f}{g.get('unit', 's')}", 86, hot if g.get('hot', b < a) else c)], 26, back(P))
    if k == 'chat': return stackpic([L(s, 34, COL['w']) for s in str(g['text']).split('\n')], 20, lambda w, h: box(w, h, (10, 10, 14), None, 0 if P.get('game') == 'minecraft' else 16, 0, 150), left=True)
    if k == 'toast': return stackpic([L(g.get('title', 'Badge earned!'), 36, COL['y']), L(g['text'], 40)], 30, back(P, True), left=True)
    if k == 'bar':
        w, h = round(640 * z), round(60 * z); a, b = g.get('start', 1.), g.get('end', .2); e = min(1, max(0, (u - g.get('wait', .3)) / g.get('take', .4))); v = a + (b - a) * e * e * (3 - 2 * e); o = box(w, h, (30, 30, 36), (12, 12, 16), h // 2 if P.get('game') != 'minecraft' else 0, 8, 245); f = max(0, round((w - 24) * v)); o[12:h - 12, 12:12 + f, :3] = COL['g'] if v > .5 else COL['o'] if v > .25 else COL['r']; return stackpic([L(g['text'], 44), o], 6, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8)) if g.get('text') else o
    if k == 'stamp':
        from PIL import Image
        q = L(str(g['text']).upper(), 88, c); q = stackpic([q], 26, lambda w, h: box(w, h, c, c, 12, 12, 0)); return np.array(Image.fromarray(q).rotate(g.get('tilt', 8), expand=True, resample=Image.BICUBIC))
    if k == 'mark':
        import cv2
        n = round(260 * z); o = np.zeros((n, n, 4), np.uint8); ok = g.get('ok', True); col = COL['g'] if ok else COL['r']; Q = [((.18, .55), (.42, .78)), ((.42, .78), (.84, .26))] if ok else [((.22, .22), (.78, .78)), ((.78, .22), (.22, .78))]
        for wd, cc in ((.21, (14, 14, 20)), (.13, col)): [cv2.line(o, tuple(int(v * n) for v in p), tuple(int(v * n) for v in q), (*cc, 255), max(2, int(n * wd)), cv2.LINE_8 if P.get('game') == 'minecraft' else cv2.LINE_AA) for p, q in Q]
        return o
    if k == 'board':
        R = g['rows'][:max(1, min(len(g['rows']), 1 + int(u / g.get('every', .25))))]; full = [f'{a}   {b}' for a, b in g['rows']]; w = max(L(s, 44).shape[1] for s in full); rows = []
        for a, b in R: A, B = L(str(a), 44), L(str(b), 44, c); o = np.zeros((max(A.shape[0], B.shape[0]), w, 4), np.uint8); o[:A.shape[0], :A.shape[1]] = A; o[:B.shape[0], w - B.shape[1]:] = B; rows.append(o)
        rows += [np.zeros((L('A', 44).shape[0], w, 4), np.uint8)] * (len(g['rows']) - len(R)); return stackpic([L(g.get('title', 'Leaderboard'), 50, COL['w'])] + rows, 34, back(P))
    if k == 'died': mc = P.get('game') == 'minecraft'; return stackpic([L('You Died!' if mc else g.get('text', 'You died'), 100), *([L(g['text'], 38)] if mc and g.get('text') else []), stackpic([L('Respawn', 42)], 24, lambda w, h: box(w + 220, h, (110, 110, 110) if mc else (0, 120, 220), (20, 20, 20), 0 if mc else 18, 6, 255))], 20, lambda w, h: np.zeros((int(h), int(w), 4), np.uint8), gap=46)


def paint(P, im, t, G, C, font):
    for a, b, g, cache in G:                                 # what changes the whole picture comes first: words and graphics stay clean
        if g['kind'] in WHOLE and a <= t < b: overlay().draw(sys.modules[__name__], P, im, g, t - a, b - a, cache, font)
    mc = is_mc(P) and mc_sheet() is not None; y0 = P.get('captions', {}).get('y', .625) * T
    own = next((y for a, b, y in P.get('_capy', []) if a <= t < b), None)      # a shot with its own caption height
    if own is not None: y0 = own * T
    if mc:
        for a, b, q, *line in C:
            if a <= t < b:
                y = P.get('captions', {}).get('y') if own is None else own
                if line: overlay().mc_caption(sys.modules[__name__], P, im, t, line[0], q, y)
                else: over(im, q, (W - q.shape[1]) // 4 * 2, MC_TOP if y is None else round(y * T - q.shape[0] / 2))
                break
        C = []
    for a, b, g, cache in G:
        if not a <= t < b: continue
        u = t - a; k = g['kind']
        if k in WHOLE: continue
        if k in NEW: overlay().draw(sys.modules[__name__], P, im, g, u, b - a, cache, font); continue
        if k == 'flash': f = max(0, 1 - u / max(.05, b - a)) * g.get('strength', .85); im[:] = (im * (1 - f) + 255 * f).astype(np.uint8); continue
        if k == 'iris':
            yy, xx = np.ogrid[:T, :W]; e = min(1, u / .25, (b - t) / .25); r = 1400 + (g.get('radius', 260) - 1400) * e * e * (3 - 2 * e); im[(xx - g.get('x', .5) * W) ** 2 + (yy - g.get('y', .4) * T) ** 2 > r * r] = 0; continue
        if k == 'text' and mc and '\n' not in str(g['text']): mc_text(P, im, g, u, b - a); continue
        if k == 'died': im[:] = (im * .55 + np.array([110, 0, 0]) * .45).astype(np.uint8)
        live = k in ('timer', 'bar', 'key', 'board', 'note', 'ruler'); key = round(u * P.get('fps', 30)) if live else 0
        if key not in cache: cache[key] = graphic(P, g, u, b - a, font)
        s = 1 + .4 * max(0, 1 - u / .07) if k == 'stamp' else 1 if g.get('still') else min(1, .25 + u / .13 * .87) if u < .13 else 1 + .12 * max(0, 1 - (u - .13) / .1); al = min(1, (b - t) / .08) if b - a > .3 else 1
        q = cache[key]; fit = min(1., W * .92 / q.shape[1]); lay(im, q, g.get('x', .5) * W, g.get('y', {'chat': .8, 'toast': .12, 'died': .42}.get(k, .24)) * T, s * fit, al)
    for a, b, ws, *starts in C:
        if a <= t < b:
            if starts: overlay().caption(sys.modules[__name__], P, im, t, a, ws, starts[0], y0); break
            tot = sum(q.shape[1] for q in ws) + 26 * (len(ws) - 1); k = min(1, W * .9 / tot) * (1 + .1 * max(0, 1 - (t - a) / .09)); x = W / 2 - tot * k / 2
            for q in ws: lay(im, q, x + q.shape[1] * k / 2, y0, k); x += (q.shape[1] + 26) * k
            break
    return im


def captions(P, O, font):
    c = P.get('captions', {}); size = c.get('size', 74); keys = {norm(w): v for k, v in c.get('keys', {}).items() for w in k.split()}; o = []; i = 0; n = c.get('words', 3)
    while i < len(O):
        j = i + 1
        while j < len(O) and j - i < n and O[j][3] == O[i][3] and not re.search(r'[,.!?]$', O[j - 1][0]) and sum(len(w[0]) for w in O[i:j + 1]) + j - i <= 17 and O[j][1] - O[j - 1][2] < .35: j += 1
        o.append((O[i][1], O[j - 1][2], [letters(re.sub(r'[,.]+$', '', w[0]).upper() if c.get('caps') else re.sub(r'[,.]+$', '', w[0]), size, COL.get(keys.get(norm(w[0]), 'w'), COL['w']), font) for w in O[i:j]], [w[1] for w in O[i:j]])); i = j
    live = any(c.get(x) for x in ('pop', 'box', 'sing'))
    return [(max(0, a - CAP), (o[k + 1][0] - CAP) if k + 1 < len(o) and o[k + 1][0] - b < .4 else b + .15, ws, *([st] if live else [])) for k, (a, b, ws, st) in enumerate(o)]


# ---------- the picture
def frames(f, at, n, fps, speed=1., crop=None, w=W, h=T, look=None):
    """n frames of a clip from second `at` on, w x h. The last one is held if the clip ends."""
    v = (f'crop={crop},' if crop else '') + f'setpts=(PTS-STARTPTS)/{speed},' + f'fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase:flags=lanczos+accurate_rnd+full_chroma_int:in_color_matrix={matrix(f)},crop={w}:{h}' + (f',{look}' if look else ''); p = subprocess.Popen([FF, '-v', 'error', '-ss', f'{max(0, at):.4f}', '-i', f, '-frames:v', str(n), '-vf', v, '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'], stdout=subprocess.PIPE); last = None
    try:
        for _ in range(n):
            q = p.stdout.read(w * h * 3)
            if len(q) == w * h * 3: last = np.frombuffer(q, np.uint8).reshape(h, w, 3)
            if last is None: raise OSError(f'{f} has no picture at {at:.2f} s')
            yield last.copy()
    finally: p.stdout.close(); p.wait()


def zoomed(im, k, dx=0, dy=0, sharp=False):
    import cv2
    M = np.float32([[k, 0, W / 2 * (1 - k) + dx], [0, k, T / 2 * (1 - k) + dy]]); return cv2.warpAffine(im, M, (W, T), flags=cv2.INTER_CUBIC if sharp else cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)


def burst(im, u):
    """Square white pixels fly out from the middle and fade, 0.33 s."""
    if u >= .33: return im
    k = u / .33; q = 60; y, x = np.mgrid[0:T // q, 0:W // q]; r = np.hypot(x - W / q / 2 + .5, y - T / q / 2 + .5) / (T / q / 2); n = np.random.default_rng(5).random(r.shape); al = np.clip(1.15 - k * 1.3, 0, 1) * (np.abs(r - k * 1.5) < .22 + .5 * (1 - k)) * (n > .25 + .5 * k)
    al = np.repeat(np.repeat(al, q, 0), q, 1)[:T, :W, None]; return (im * (1 - al) + 255 * al).astype(np.uint8)


def grade(im, s, u, d, prev):
    """Transitions and hits inside a shot, u seconds after its start."""
    import cv2
    mc = d is not None and s.get('_mc')
    if mc:                                                   # a whip is a short sideways smear on both sides of the cut
        if (s.get('whip') and u < MC_BLUR) or (s.get('_whip_next') and u > d - .034): im = cv2.GaussianBlur(im, (0, 0), sigmaX=55, sigmaY=1.5)
    elif s.get('whip') and u < .2:
        e = u / .2; e = 1 - (1 - e) ** 3; off = round(W * (1 - e)) * (1 if s['whip'] != 'left' else -1); b = max(1, round(170 * (1 - e))); im = np.roll(im, off, 1) if prev is None else np.concatenate([prev, im] if off > 0 else [im, prev], 1)[:, W - abs(off):2 * W - abs(off)] if off > 0 else np.concatenate([im, prev], 1)[:, abs(off):W + abs(off)]; im = cv2.blur(im, (b * 2 + 1, 1))
    if s.get('zoom') and u < .16: k = 1 - u / .16; im = (zoomed(im, 1 + .5 * k).astype(np.float32) * .6 + zoomed(im, 1 + .9 * k) * .4).astype(np.uint8)
    if s.get('flash') and u < .14: k = (1 - u / .14) * .9; im = (im * (1 - k) + 255 * k).astype(np.uint8)
    if s.get('burst'): im = burst(im, u)
    if s.get('push') and d: im = zoomed(im, 1 + float(s['push']) * min(1, u / d), sharp=True)          # a slow push in keeps a still camera alive
    dx = dy = 0; k = 1.
    if mc and s.get('shake'):                                # a framed 5% closer for the whole shot, jolts that die away
        k = 1.05; room = (W / 2 * (1 - 1 / k), T / 2 * (1 - 1 / k))
        for h in s['shake']:
            if u >= h: f = 26 * math.exp(-7 * (u - h)); dx -= k * max(-room[0], min(room[0], f * math.sin(61 * u))); dy -= k * max(-room[1], min(room[1], f * math.cos(53 * u)))
    for h in s.get('shake', []) if not mc else []:
        if 0 <= u - h < .35: a = 26 * (1 - (u - h) / .35) ** 2; dx += a * math.sin((u - h) * 95); dy += a * math.sin((u - h) * 121 + 1); k = max(k, 1.05)
    for h in s.get('punch', []):
        if 0 <= u - h < .3: k = max(k, 1 + .14 * math.sin(min(1, (u - h) / .3) * math.pi))
    return zoomed(im, k, dx, dy, mc) if k > 1 else im


def picture(P, O, A, end, out, font):
    fps = P.get('fps', 30); late = int(P.get('cuts_late', 0)); N = round(end * fps) + late; mc = is_mc(P); C = (mc_captions(P, O, end) if mc and mc_sheet() is not None else captions(P, O, font)) if P.get('captions', {}).get('on', True) else []; G = [(*span(P, g, O, end), g, {}) for g in P.get('graphics', [])]
    enc = subprocess.Popen([FF, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{T}', '-r', str(fps), '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv:flags=accurate_rnd+full_chroma_int,format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv', '-c:v', 'libx264', '-preset', 'medium', '-crf', '15', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', out], stdin=subprocess.PIPE); prev = None; first = []; n0 = 0
    who = story().host(sys.modules[__name__], P, O) if P.get('host') else None
    P['_capy'] = [(s['_t'], s['_e'] if i < len(A) - 1 else end + 1, s['caption_y']) for i, s in enumerate(A) if s.get('caption_y') is not None]
    for i, s in enumerate(A):
        a, b = n0, N if i == len(A) - 1 else min(N - 1, round(s['_e'] * fps) + late); n0 = b; s = {**s, '_mc': mc, '_whip_next': i + 1 < len(A) and bool(A[i + 1].get('whip'))}; dark = s['clip'] == 'room'; f, at = (None, 0.) if dark else (scene_log(P, s['clip'])[0], clip_time(P, s['clip'], s.get('from', 0))); v = s.get('speed', 1.); half = s.get('split'); z = dict(w=W // 2, h=T, look=s.get('grade')) if half else dict(look=s.get('grade')); src = story().room(b - a, a / fps, fps, z.get('w', W), T, s.get('tint', (70, 230, 170))) if dark else frames(f, at, b - a, fps, v, **z); band = None
        if half: other = frames(scene_log(P, half['clip'])[0], clip_time(P, half['clip'], half.get('from', 0)), b - a, fps, v, **z)
        if s.get('blurfill'): src = overlay().blurfill(sys.modules[__name__], P, s, f, at, b - a, fps, v, z.get('w', W), T, z.get('look'))
        elif (s.get('crop') or s.get('crop_to')) and not dark: src = overlay().cropped(sys.modules[__name__], s, f, at, b - a, fps, v, z.get('w', W), T, z.get('look'))
        if s.get('band'): bf, _, _ = scene_log(P, s['band']); bh = round(T * .32); band = frames(bf, clip_time(P, s['band'], s.get('from', 0)), b - a, fps, v, 'iw/2:ih*0.16:iw/4:ih*0.84', W, bh)
        for j, im in enumerate(src):
            if half: im = np.concatenate([im, next(other)], 1); im[:, W // 2 - 2:W // 2 + 2] = 235
            t = (a + j) / fps; im = grade(im, s, j / fps, (b - a) / fps, prev if s.get('whip') else None)
            if any(k in s for k in STORY): im = story().shot(im, s, j / fps, prev)
            if band is not None: im[T - bh:] = next(band)
            if s.get('open') or s.get('dissolve') or s.get('glitch'): im = overlay().cut(sys.modules[__name__], im, s, j, fps, prev)
            if j == b - a - 1: keep = im.copy()
            if who: im = who.paint(im, t)
            im = paint(P, im, t, G, C, font); enc.stdin.write(im.tobytes())
            if j == min(3, b - a - 1): first.append(im[::4, ::4].copy())
        prev = keep
    enc.stdin.close()
    if enc.wait(): raise OSError('ffmpeg could not write ' + out)
    return first


def clip_sound(P, A, n, D):
    """The game's own sound of every shot, from clips that carry one."""
    o = np.zeros((2, n)); used = 0
    for s in A:
        if s['clip'] == 'room': continue
        f, _, _ = scene_log(P, s['clip']); w, h, fps, L, has = probe(f)
        if not has or s.get('speed', 1) != 1: continue
        at = clip_time(P, s['clip'], s.get('from', 0)); d = s['_e'] - s['_t']; q = subprocess.run([FF, '-v', 'error', '-ss', f'{max(0, at):.4f}', '-t', f'{d:.4f}', '-i', f, '-f', 's16le', '-ar', str(D.SR), '-ac', '2', '-'], capture_output=True).stdout; x = np.frombuffer(q, '<i2').reshape(-1, 2).T / 32768.
        if x.shape[1] < 100: continue
        k = round(s['_t'] * D.SR); x = D.fade(x, .01, .03)[:, :n - k]; o[:, k:k + x.shape[1]] += x; used += np.abs(x).max() > .003
    return o, used


def sound(P, O, S, A, end, folder):
    R = skill('video-style-studio', 'reel_sound'); D = R.load_dsp(); mu = P.get('music', {}); E = []; add = lambda t, n, g=1., **k: E.append(dict(t=round(max(0, t), 3), sound=n, gain=g, pan=0, **k))
    for i, s in enumerate(A):
        if i and s.get('whip'): add(s['_t'] + .06, 'whoosh', 1.)
        elif i and (s.get('flash') or s.get('zoom')): add(s['_t'], 'boom', .5)
        if s.get('burst'): add(s['_t'], 'pop', 1.)
        [add(s['_t'] + h, 'boom', .8) for h in s.get('shake', [])]
    for g in P.get('graphics', []): k = {'text': 'pop', 'card': 'pop', 'mark': 'chime' if g.get('ok', True) else 'stamp', 'stamp': 'stamp', 'toast': 'chime', 'key': 'key', 'chat': 'tick', 'board': 'cards', 'died': 'boom'}.get(g['kind']); k and not g.get('quiet') and add(span(P, g, O, end)[0] + .03, k, .8)
    if any(s.get('open') for s in A) or any(g.get('kind') in NEW for g in P.get('graphics', [])): [add(t, n_, g) for t, n_, g in overlay().sounds(sys.modules[__name__], P, O, A, end)]
    files = []
    for s in P.get('sounds', []):
        t = moment(P, s['at'], O) + s.get('after', 0)
        if P.get('game') == 'roblox' and s['sound'][5:] in RBX and s['sound'].startswith('game:'): rbx_file(s['sound'][5:]) and files.append((t, rbx_file(s['sound'][5:]), s.get('gain', 1) * 2.))
        elif s['sound'].startswith('game:'): add(t, 'place', s.get('gain', 1), game=s['sound'][5:])
        elif s['sound'] in SOUNDS: add(t, s['sound'], s.get('gain', 1), len=s.get('len'))
        else: files.append((t, rel(P, s['sound']), s.get('gain', 1)))
    if P.get('game') == 'roblox' and P.get('auto_sounds'):
        files += [(t, rbx_file(k), g, L) for t, k, g, L in rbx_moves(P, A) if rbx_file(k)]; [add(s['_t'] + h, 'boom', .9) for s in A for h in s.get('impact', [])]; [add(s['_t'] + q[0], 'pop', 1.) for s in A for q in s.get('confetti', [])]
    v = mu.get('voice', 'block' if P.get('game') == 'minecraft' else 'play'); C = dict(style=v, voice=v, seconds=round(end, 3), bpm=mu.get('bpm', R.VOICES[v]['bpm']), end_hit=round(max(0, end - 2.5), 3), loop=False, events=sorted(E, key=lambda e: e['t']), music_db=mu.get('db', -5), sfx_db=0); n = D.n_of(C['seconds'])
    if mu.get('file'):
        q = subprocess.run([FF, '-v', 'error', '-ss', str(mu.get('start', 0)), '-t', str(end), '-i', rel(P, mu['file']), '-f', 's16le', '-ar', str(D.SR), '-ac', '2', '-'], capture_output=True).stdout; m = np.zeros((2, n)); x = np.frombuffer(q, '<i2').reshape(-1, 2).T / 32768.; m[:, :min(n, x.shape[1])] = x[:, :n]; m = D.level(D.fade(m, .01, .4), -20)
    else: m = R.music(C) if mu.get('on', True) else np.zeros((2, n))
    fx = R.effects(C); g, used = clip_sound(P, A, n, D)
    if used: fx[:, :n] += g * 10 ** (P.get('game_db', -10) / 20)
    for t, f, k, *L in files:
        q = subprocess.run([FF, '-v', 'error', '-i', f, '-f', 's16le', '-ar', str(D.SR), '-ac', '2', '-'], capture_output=True).stdout; x = np.frombuffer(q, '<i2').reshape(-1, 2).T / 32768.; a = round(t * D.SR); x = D.fade(x[:, :round(L[0] * D.SR)], .02, .05) if L and L[0] else x; x = x[:, :max(0, n - a)]; fx[:, a:a + x.shape[1]] += x * .4 * k
    p = finish(P, m[:, :n] * D.db(C['music_db']) + fx[:, :n], n, os.path.join(folder, 'mix.wav')); return p, used, P['_mix']['LUFS'], P['_mix']['peak']


def make(P, out):
    r = check(P); [print(*x, sep=' | ') for x in r]
    if any(x[0] == 'FAIL' for x in r): return 1
    O, S, sec = timing(P); end = round((sec + P.get('tail', .35)) * P.get('fps', 30)) / P.get('fps', 30); A = shots(P, O, end); font = font_file(P)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        v = os.path.join(d, 'v.mp4'); first = picture(P, O, A, end, v, font); mc = is_mc(P)
        if mc: m, used = mc_sound(P, O, A, end, d, skill('video-style-studio', 'reel_sound')); af = ['-b:a', '256k']
        else: m, used, lu, tp = sound(P, O, S, A, end, d); af = ['-b:a', '256k']
        q = subprocess.run([FF, '-v', 'error', '-y', '-i', v, '-i', m, '-map', '0:v', '-map', '1:a', '-c:v', 'copy', '-c:a', 'aac', *af, '-ar', '48000', '-movflags', '+faststart', out], capture_output=True, text=True)
        if q.returncode: raise OSError(q.stderr[-300:])
    if mc: lu, tp = measure(out)
    fx = [[round(s['_t'] - .15, 3), round(s['_t'] + .15, 3), 'whip' if s.get('whip') else 'cut'] for s in A[1:]] + [[round(s['_t'] + h, 3), round(s['_t'] + h + .9, 3), 'shake'] for s in A for h in s.get('shake', [])] + [[round(s['_t'], 3), round(s['_t'] + .3, 3), 'open'] for s in A if s.get('open')]
    fx += [[round(a, 3), round(b, 3), g['kind']] for g in P.get('graphics', []) if g['kind'] in WHOLE for a, b in [span(P, g, O, end)]]
    json.dump({'skip': fx}, open(os.path.splitext(out)[0] + '_fx.json', 'w'))       # what check_smooth.py of the Scene Engine must not take for faults
    from PIL import Image
    n = 8; h, w = first[0].shape[:2]; I = np.zeros((h * -(-len(first) // n), w * n, 3), np.uint8)
    for i, f in enumerate(first): I[h * (i // n):h * (i // n) + h, w * (i % n):w * (i % n) + w] = f
    c = os.path.splitext(out)[0] + '_cuts.jpg'; Image.fromarray(I).save(c, quality=90); print(f'wrote {out}: {end:.2f} s, {len(A)} shots, {lu:.1f} LUFS, true peak {tp:.1f} dBTP, game sound in {used} shots'); print('wrote', c); bad = smooth(out, [round(s['_t'] * P.get('fps', 30)) for s in A]); [print(*x, sep=' | ') for x in bad]; return int(any(x[0] == 'FAIL' for x in bad))


def smooth(film, cuts=()):
    """Faults of motion that a viewer feels as lag."""
    w, h, fps, L, _ = probe(film); a = np.frombuffer(subprocess.run([FF, '-v', 'error', '-i', film, '-vf', 'crop=iw:ih*0.5:0:ih*0.1,scale=90:80,format=gray', '-f', 'rawvideo', '-'], capture_output=True).stdout, np.uint8).reshape(-1, 80, 90).astype(np.float32); o = []; d = np.abs(np.diff(a, axis=0)).mean((1, 2)); near = lambda i: any(abs(i - c) <= 2 for c in cuts)
    for i in range(2, len(d) - 3):
        if near(i): continue
        q = np.median(np.r_[d[max(0, i - 6):i], d[i + 1:i + 7]])
        if q > 1.6 and d[i] < q * .06 and min(d[i - 1], d[i + 1]) > q * .6:  # moving before and after: a stutter, not a jump's highest point
             o.append(('WARN', f'{(i + 1) / fps:.2f} s', 'a frame stands still while the picture moves'))
        if q > 1.2 and 1 < i < len(a) - 2 and np.abs(a[i + 1] - a[i - 1]).mean() < d[i] * .35 and d[i - 1] > q * .8 and d[i] > q * .8 and np.abs(a[i + 2] - a[i]).mean() > d[i]: o.append(('WARN', f'{(i + 1) / fps:.2f} s', 'the picture steps back for one frame'))
    m = a.mean((1, 2))
    for i in range(1, len(m) - 1):
        if m[i] < 6 and m[i - 1] > 25: o.append(('FAIL', f'{i / fps:.2f} s', 'black flash'))
    run = 0
    for i, x in enumerate(np.r_[d, 9]):
        if x < .02: run += 1
        else:
            if run > fps * .7: o.append(('WARN', f'{(i - run) / fps:.2f} s', f'nothing moves for {run / fps:.1f} s'))
            run = 0
    return o[:12] or [('ok', 'motion', 'no frozen, stepping or black frames')]


def own(P):
    """The user's own voice (tools/own_voice.py, set up once per PC). Slower lines are drawn together a little, never more than 'tempo' (1.18)."""
    home = os.environ.get('OWN_VOICE', HOME + '/dev/voice'); pys = [x for x in (home + '/env_gpu/Scripts/python.exe', home + '/env/Scripts/python.exe', home + '/env/bin/python') if os.path.exists(x)]; tool = next((x for x in (os.path.join(os.path.dirname(os.path.abspath(__file__)), 'own_voice.py'), home + '/my_voice.py') if os.path.exists(x)), None)
    if not pys or not tool: raise OSError('no own voice on this PC: see "Own voice" in references/cut-format.md')
    d = rel(P, P.get('voice', 'voice')); raw = d + '_own'; os.makedirs(d, exist_ok=True); os.makedirs(raw, exist_ok=True); j = os.path.join(raw, 'lines.json'); json.dump([dict(say=l.get('read', l['say']), feel=l.get('feel', 'normal')) for l in P['lines']], open(j, 'w', encoding='utf-8'))
    for py in pys:      # the graphics card first; it stops half way: the next one goes on with the line that is missing
        r = subprocess.run([py, tool, j, raw], env={**os.environ, 'OWN_VOICE': home, 'PYTHONIOENCODING': 'utf-8'}).returncode
        if not r: break
    return r or draw(P)


def tighten(f, out, keep=.16):
    """Pauses inside a line are cut to 'keep' seconds, words are not touched."""
    with wave.open(f) as w: sr = w.getframerate(); a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float)
    n = sr // 100; e = np.sqrt((a[:len(a) // n * n].reshape(-1, n) ** 2).mean(1)); q = e < max(120., np.percentile(e, 95) * .035); o = []; i = 0; m = int(keep * 100)
    while i < len(q):
        j = i
        while j < len(q) and q[j] == q[i]: j += 1
        x = a[i * n:j * n]
        if q[i] and j - i > m:
            h = m * n // 2; l, r = x[:h].copy(), x[-h:].copy(); c = min(n, h); r[:c] = r[:c] * np.linspace(0, 1, c) + x[h:h + c] * np.linspace(1, 0, c); x = np.r_[l, r]
        o.append(x); i = j
    b = np.concatenate(o)
    with wave.open(out, 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(np.clip(b, -32768, 32767).astype(np.int16).tobytes())
    return len(b) / sr


def draw(P):
    """Fits the spoken lines in voice_own to the pace of a Short and writes them to voice."""
    d = rel(P, P.get('voice', 'voice')); raw = d + '_own'; R = json.load(open(raw + '/report.json', encoding='utf-8')); tot = bad = 0
    for i, l in enumerate(P['lines']):
        n = len(l.get('read', l['say'])); t = f'{raw}/{i + 1:02}_t.wav'; q = tighten(f'{raw}/{i + 1:02}.wav', t, P.get('pause', .16)); k = float(np.clip(q * l.get('letters', P.get('letters', 18.5)) / n, 1., P.get('tempo', 1.18))); r = subprocess.run([FF, '-v', 'error', '-y', '-i', t, '-af', f'atempo={k:.4f}', '-c:a', 'pcm_s16le', f'{d}/{i + 1:02}.wav'], capture_output=True, text=True)
        if r.returncode: raise OSError(r.stderr[-300:])
        tot += q / k + GAP; bad += R[i]['wrong_words'] > 0; print(f'{i + 1:02} {q / k:5.2f} s  tempo {k:.2f}  like you {R[i]["like_you"]:.2f}  {"HEARD " + R[i]["heard"] if R[i]["wrong_words"] else "ok"}')
    print(f'{tot:.2f} s, {bad} lines to listen to'); return 0


def say(P, voice):
    if voice == 'own': return own(P)
    if voice == 'draw': return draw(P)
    try: from piper import PiperVoice; from piper.config import SynthesisConfig
    except ImportError:
        q = next((x for x in [os.environ.get('PIPER_PYTHON'), *glob.glob(HOME + '/dev/piper-venv/Scripts/python.exe'), *glob.glob(HOME + '/piper-venv/*/python*')] if x and os.path.exists(x) and os.path.normcase(x) != os.path.normcase(sys.executable)), None)
        if q: return subprocess.run([q, os.path.abspath(__file__), 'say', os.path.join(P['_dir'], P['_file']), voice]).returncode
        raise OSError('piper-tts is not installed (pip install piper-tts). Any other voice works too: put 01.wav, 02.wav ... into the folder "voice"')
    v = PiperVoice.load(voice); sr = v.config.sample_rate; d = rel(P, P.get('voice', 'voice')); os.makedirs(d, exist_ok=True); tot = 0
    for i, l in enumerate(P['lines']):
        a = np.concatenate([c.audio_int16_array for c in v.synthesize(l.get('read', l['say']), syn_config=SynthesisConfig(length_scale=l.get('pace', P.get('pace', .92)), noise_scale=.7, noise_w_scale=.8))]); k = np.where(np.abs(a.astype(int)) > 350)[0]; a = a[max(0, k[0] - int(.02 * sr)):k[-1] + int(.06 * sr)]
        with wave.open(os.path.join(d, f'{i + 1:02}.wav'), 'wb') as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr); w.writeframes(a.tobytes())
        tot += len(a) / sr + GAP; print(f'{i + 1:02} {len(a) / sr:5.2f} s  {l["say"]}')
    print(f'{tot:.2f} s. Check the licence of the voice before the film earns money'); return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); q = {c: s.add_parser(c) for c in ('text', 'say', 'words', 'check', 'make', 'smooth')}; [q[c].add_argument('cut') for c in q]; q['say'].add_argument('voice'); q['make'].add_argument('out'); a = p.parse_args(argv)
    try:
        if a.c == 'smooth': r = smooth(a.cut)
        else:
            P = load(a.cut)
            if a.c == 'say': return say(P, a.voice)
            if a.c == 'make': return make(P, os.path.abspath(a.out))
            if a.c == 'words': O, S, t = timing(P, True); [print(f'{x:6.2f} {y:6.2f}  {w}') for w, x, y, _ in O]; return 0
            r = text_check(P) if a.c == 'text' else check(P)
        [print(*x, sep=' | ') for x in r]; n = sum(x[0] == 'FAIL' for x in r); print(f"{n} FAIL, {sum(x[0] == 'WARN' for x in r)} WARN"); return int(n > 0)
    except (OSError, ValueError, KeyError) as e: print('ERROR', repr(e) if isinstance(e, KeyError) else e); return 2


if __name__ == '__main__': sys.exit(main())
