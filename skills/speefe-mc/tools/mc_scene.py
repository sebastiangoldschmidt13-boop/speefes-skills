"""Film scenes in real Minecraft Java with mods. Drives the Scene Engine that is installed on this computer; none of its files are in here.

Commands:
  doctor                         game engine, Java, Flashback, shaders, ffmpeg, whisper: what is there and what to do about the rest
  setup [--shaders] [--whisper]  let the engine fetch what is missing (it downloads: ask the owner first)
  check PLAN.json                waits that never end, cameras without a subject, times outside the scene, names used twice
  run PLAN.json SCENES [--preview | --record | --export [--cut CUT.json]] [--keep-open]   film it, then put clips and log into SCENES/<plan name>/
  events SCENES/NAME             what happened and when, from the log the game wrote
  prove SCENES/NAME health@start health@end   values of the player at logged moments: the proof for a fact
  stop, status                   close the game; is it open?
The engine: github.com/tenaxtime/claude-mc-shorts (own terms: free for own videos, no selling, no passing on, changed or not, anywhere but GitHub). Its folder is
found by itself, or named as "engine" in ~/.speefe-mc.json (also: gradle, loom, java, launcher). Every plan field: engine/README.md of the engine, help: references/real-game.md.
Exit code 0: fine. 1: a FAIL. 2: a file, the engine or the game is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, glob, json, os, re, shutil, subprocess, sys
HOME = os.path.expanduser('~'); FFDIRS = ['/opt/homebrew/bin', '/usr/local/bin']


CONFIG = os.path.join(HOME, '.speefe-mc.json')  # optional: {"engine": folder, "gradle": gradle(.bat), "loom": "1.19.7", "java": "-D...", "launcher": script.py}


def config(): return json.load(open(CONFIG, encoding='utf-8')) if os.path.exists(CONFIG) else {}


def engine():
    for d in [os.environ.get('SPEEFE_MC_ENGINE'), config().get('engine'), *sorted(glob.glob(HOME + '/.claude/skills/*/engine')), *glob.glob(HOME + '/claude-mc-shorts/engine')]:
        if d and os.path.exists(os.path.join(d, 'tools', 'scene.py')): return os.path.abspath(d)
    raise OSError('the Scene Engine is not installed. With the owner\'s yes: git clone https://github.com/tenaxtime/claude-mc-shorts ~/.claude/skills/claude-mc-shorts, then: mc_scene.py setup --shaders --whisper')


START = """import sys, runpy
sys.path.insert(0, sys.argv[1]); import scene
if sys.argv[2]: scene.gradle_cmd = lambda: (['cmd', '/c'] if sys.platform == 'win32' else []) + [sys.argv[2]] + (['-Ploom_version=' + sys.argv[3]] if sys.argv[3] else [])
sys.argv = ['scene.py'] + sys.argv[4:]; sys.exit(scene.main())"""


def call(*args, quiet=False):
    """The engine's own command, with ffmpeg and Gradle where it looks for them. A launcher of the owner goes first: it may
    be there so that only one game is open at a time."""
    e, c = engine(), config(); env = {k: v for k, v in os.environ.items() if k.upper() not in ('NODEFAULTCURRENTDIRECTORYINEXEPATH', 'SSLKEYLOGFILE')}; env['PYTHONUTF8'] = '1'  # the first one hides gradlew.bat from Windows
    add = [d for d in FFDIRS if os.path.exists(os.path.join(d, 'ffmpeg' + ('.exe' if os.name == 'nt' else '')))]; env['PATH'] = os.pathsep.join(add + [env.get('PATH', '')])
    if c.get('java'): env['JAVA_TOOL_OPTIONS'] = c['java']
    if c.get('launcher'): cmd = [sys.executable, c['launcher'], *args]
    elif c.get('gradle'): cmd = [sys.executable, '-c', START, os.path.join(e, 'tools'), c['gradle'], c.get('loom', ''), *args]
    elif args[0] in ('run', 'start') and not os.path.exists(os.path.join(e, 'gradle', 'wrapper', 'gradle-wrapper.jar')): raise OSError(f'the engine has no gradle-wrapper.jar. Get the matching Gradle from gradle.org (version: {e}/gradle/wrapper/gradle-wrapper.properties), compare its checksum, and name it as "gradle" in {CONFIG}')
    else: cmd = [sys.executable, os.path.join(e, 'tools', 'scene.py'), *args]
    return subprocess.run(cmd, cwd=e, env=env, capture_output=quiet, text=True, encoding='utf-8', errors='replace')


ACT = ('walk', 'sprint', 'stop', 'look', 'jump', 'sneak', 'attack', 'use', 'gamemode', 'swing', 'slot', 'mine', 'dig'); MOVES = ('pull_up', 'over_reveal', 'dronie', 'fly_through', 'warp', 'orbit', 'spiral', 'fly_by', 'top_down', 'dolly_zoom', 'swoop', 'slide', 'push_in')


def check(P):
    o = []; add = lambda *a: o.append(a); L = P.get('length')
    if not re.fullmatch(r'[a-z0-9_-]+', str(P.get('name', ''))): add('FAIL', 'name', 'use small letters, digits, _ and - only')
    if not isinstance(L, (int, float)): return o + [('FAIL', 'length', 'is missing (ticks, 20 a second)')]
    ev, ac, pr, wa = P.get('events', []), P.get('actions', []), P.get('props', []), P.get('watch', []); ids = [x['id'] for x in ev + ac + pr + P.get('visuals', []) + P.get('people', []) if 'id' in x]
    for i in {i for i in ids if ids.count(i) > 1}: add('FAIL', i, 'is used twice as an id')
    known = {'start', 'end'} | {x['id'] for x in ev + ac if 'id' in x} | {a.get('do') for a in ac} | {(a.get('id') or a['do']) + '.' + s for a in ac for s in ('arrived', 'mined', 'miss') if 'do' in a} | {p['id'] + s for p in pr if 'id' in p for s in ('.in', '.landed', '.out', '.gone')}; dev = tuple(v['id'] for v in P.get('visuals', []) if 'id' in v)
    def waits(x, n):
        a = x.get('after')
        if a and a not in known and not a.startswith(dev or ('\0',)):
            t = re.split(r'[#.]', a)[0]
            if t not in wa: add('FAIL', n, f'waits for "{a}", which never happens' + ('' if t in ('', None) else f'. Put "{t}" into "watch" if it is a mob'))
        if a is None and isinstance(x.get('t'), (int, float)) and not 0 <= x['t'] <= L: add('FAIL', n, f'starts at tick {x["t"]}, the scene has {L}')
    for i, x in enumerate(ev):
        waits(x, f'event {i + 1}'); c = x.get('cmd')
        if not c: add('FAIL', f'event {i + 1}', 'has no command')
        for q in (c if isinstance(c, list) else [c or '']):
            if q.startswith('/'): add('FAIL', f'event {i + 1}', 'write commands without the slash')
    for i, x in enumerate(ac):
        waits(x, f'action {i + 1}')
        if x.get('do') not in ACT: add('FAIL', f'action {i + 1}', 'do must be one of ' + ', '.join(ACT))
        if x.get('do') in ('walk', 'sprint') and len(x.get('to', [])) != 3: add('FAIL', f'action {i + 1}', 'needs "to": [x, y, z]')
    for p in pr: waits(p.get('in', {}), f"prop {p.get('id')}"); ('item' in p or 'block' in p or 'text' in p) or add('FAIL', f"prop {p.get('id')}", 'needs item, block or text')
    for q in P.get('setup', []): q.startswith('/') and add('FAIL', 'setup', f'write "{q[:30]}" without the slash')
    cams = P.get('cameras', []); cams or add('FAIL', 'cameras', 'there are none'); names = [c.get('name') for c in cams]
    for n in {n for n in names if names.count(n) > 1}: add('FAIL', f'camera {n}', 'is there twice')
    for c in cams:
        n = f"camera {c.get('name')}"; a, b = c.get('from', 0), c.get('to', L)
        if not (0 <= a < b <= L + 20): add('FAIL', n, f'films from {a} to {b}, the scene has {L} ticks')
        elif b - a < 14: add('WARN', n, f'is only {(b - a) / 20:.1f} s long. Leave a few ticks before and after the action')
        kind = [k for k in ('frame', 'move', 'keys', 'pos', 'pov') if c.get(k)]
        if not kind: add('FAIL', n, 'needs frame, move, keys, pos or pov')
        if c.get('move') and c['move'] not in MOVES: add('FAIL', n, 'move must be one of ' + ', '.join(MOVES))
        for s in c.get('frame', {}).get('subjects', []):
            if isinstance(s, str) and s != 'player' and s.split('#')[0] not in wa: add('FAIL', n, f'films {s}, which is not in "watch"')
        if c.get('pov') and P.get('export', {}).get('shaders') is None and c.get('width', 1080) >= 1620 and not c.get('guiScale'): add('WARN', n, 'add "guiScale": 5, or the hearts stay small')
        inside = any(isinstance(x.get('t'), (int, float)) and a - 10 <= x['t'] <= b for x in ev + ac + [p.get('in', {}) for p in pr] + P.get('visuals', [])) or any('after' in x for x in ev + ac + [p.get('in', {}) for p in pr]) or 'move' in kind or 'keys' in kind
        if not inside: add('WARN', n, 'nothing starts while it films')
    big = [q for x in ev for q in (x['cmd'] if isinstance(x.get('cmd'), list) else [x.get('cmd') or '']) if q.startswith('fill')]
    if len(big) > 6 and not P.get('slow'): add('WARN', 'slow', 'many fills: give the busy ticks a "slow" window, or blocks appear in jumps')
    if L > 600: add('WARN', 'length', f'{L / 20:.0f} s in one scene. Two short scenes are easier to repeat')
    return o


def fetch(P, scenes, clips=True):
    name = P['name']
    src = os.path.join(engine(), 'out', name); dst = os.path.join(scenes, name)
    if not os.path.exists(os.path.join(src, 'log.json')): raise OSError(f'the game left no log for {name}')
    os.makedirs(dst, exist_ok=True); n = 0
    for f in [*(os.path.join(src, c['name'] + '.mp4') for c in P['cameras'] if clips), *(os.path.join(src, x) for x in ('log.json', 'plan.json', 'cameras_used.json', 'smooth.json'))]:
        if os.path.exists(f): shutil.copy2(f, dst); n += f.endswith('.mp4')
    for f in glob.glob(src + '/preview/*_sheet.jpg'): os.makedirs(dst + '/preview', exist_ok=True); shutil.copy2(f, dst + '/preview')
    return dst, n


def trim(P, cut, scenes, spare=12):
    """Only the cameras and moments CUT.json shows, with 'spare' ticks on both sides. Every second of a clip costs the game several seconds.
    A camera that moves over its whole length, or is cut by clip seconds instead of game moments, keeps its start."""
    d = next(q for q in (os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'video-style-studio', 'tools'), os.path.expanduser('~/.claude/skills/video-style-studio/tools')) if os.path.isdir(q)); sys.path.insert(0, d); import voice_cut as V
    C = V.load(cut); f = os.path.join(scenes, P['name']); G = log(f); use = {}; whole = set()
    json.dump(P['cameras'], open(os.path.join(f, 'cameras_used.json'), 'w', encoding='utf-8'))      # the times are counted from the full cameras
    V.scene_log = lambda _, src: (os.path.join(f, src.split('/')[1] + '.mp4'), G, f)
    O, _, sec = V.timing(C); A = V.shots(C, O, sec + C.get('tail', .35)); R = [(q[0], q[1]) for q in G['player']['rows']]; cams = {c['name']: c for c in P['cameras']}
    def see(src, at, long, speed=1.):
        if src == 'room' or src.split('/')[0] != P['name']: return
        n = src.split('/')[1]
        if n not in cams: raise ValueError(f'the cut shows {src}, the plan has no such camera')
        a = V.clip_time(C, src, at); first = next((r for t, r in R if t == cams[n]['from']), R[0][1] + cams[n]['from'] - R[0][0]); tick = lambda x: min(R, key=lambda q: abs(q[1] - (first + (x - .1) * 20)))[0]
        u = use.setdefault(n, [10 ** 9, 0]); u[0] = min(u[0], tick(a)); u[1] = max(u[1], tick(a + long * speed))
        if isinstance(at, (int, float)): whole.add(n)
    for s in A:
        for src, at in ((s['clip'], s.get('from', 0)), (s.get('band'), s.get('from', 0)), ((s.get('split') or {}).get('clip'), (s.get('split') or {}).get('from', 0))):
            if src: see(src, at, s['_e'] - s['_t'], s.get('speed', 1.))
    for g in C.get('graphics', []):
        if g.get('clip'): see(g['clip'], g.get('from', 0), g.get('dur', 2))
    o = []
    for c in P['cameras']:
        if c['name'] not in use: continue
        a, b = use[c['name']]; a = c['from'] if c['name'] in whole or set(c) - {'name', 'from', 'to', 'pos', 'look', 'rot', 'fov', 'width', 'height', 'keys', 'pov', 'guiScale', 'hud'} else max(c['from'], a - spare); o.append({**c, 'from': a, 'to': min(c['to'], b + spare)})
    L = lambda q: sum(c['to'] - c['from'] for c in q) / 20
    print(f'only what the cut shows: {len(o)} of {len(P["cameras"])} cameras, {L(o):.0f} of {L(P["cameras"]):.0f} s'); return {**P, 'cameras': o}


def doctor():
    r = call('doctor', quiet=True); t = (r.stdout + r.stderr).strip(); print(t); e = engine(); print('engine:', e); sh = glob.glob(e + '/run/shaderpacks/*') + glob.glob(e + '/**/shaderpacks/*.zip', recursive=True); print('shaders:', os.path.basename(sh[0]) if sh else 'none. mc_scene.py setup --shaders'); print('own skins:', ', '.join(sorted(os.path.basename(f) for f in glob.glob(e + '/skins/*.png') + glob.glob(e + '/run/skins/*.png'))) or 'none found: give a 64x64 PNG in "looks"'); return r.returncode


def log(folder):
    G = json.load(open(os.path.join(folder, 'log.json'), encoding='utf-8')); return G


def value(G, q):
    """health@land: a column of the player's log at a named event (+/- ticks: health@land+5)."""
    m = re.fullmatch(r'(\w+)@(.+?)([+-]\d+)?', q)
    if not m or m[1] not in G['player']['columns']: raise ValueError(f'write column@event. Columns: {", ".join(G["player"]["columns"])}')
    t = float(m[2]) if re.fullmatch(r'\d+', m[2]) else next((e['t'] for e in G['events'] if e['name'] == m[2]), None)
    if t is None: raise ValueError(f'nothing is called {m[2]}. Events: ' + ', '.join(dict.fromkeys(e['name'] for e in G['events'])))
    t += int(m[3] or 0); c = G['player']['columns'].index(m[1]); return t, min(G['player']['rows'], key=lambda r: abs(r[0] - t))[c]


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); s.add_parser('doctor'); s.add_parser('stop'); s.add_parser('status'); q = s.add_parser('setup'); q.add_argument('--shaders', action='store_true'); q.add_argument('--whisper', action='store_true'); q = s.add_parser('check'); q.add_argument('plan'); q = s.add_parser('run'); q.add_argument('plan'); q.add_argument('scenes'); g = q.add_mutually_exclusive_group(); [g.add_argument('--' + x, action='store_true') for x in ('preview', 'record', 'export')]; q.add_argument('--keep-open', action='store_true'); q.add_argument('--cut'); q = s.add_parser('events'); q.add_argument('folder'); q = s.add_parser('prove'); q.add_argument('folder'); q.add_argument('what', nargs='+'); a = p.parse_args(argv)
    try:
        if a.c == 'doctor': return doctor()
        if a.c in ('stop', 'status'): return call(a.c).returncode
        if a.c == 'setup': return call('setup', *[f'--{x}' for x in ('shaders', 'whisper') if getattr(a, x)]).returncode
        if a.c == 'events': [print(f"{e['t']:5} {e['t'] / 20:6.2f} s  {e['name']}") for e in log(a.folder)['events']]; return 0
        if a.c == 'prove': [print(f'{w}: {v} (tick {t:.0f})') for w in a.what for t, v in [value(log(a.folder), w)]]; return 0
        P = json.load(open(a.plan, encoding='utf-8')); r = check(P); [print(*x, sep=' | ') for x in r]; bad = sum(x[0] == 'FAIL' for x in r)
        if a.c == 'check' or bad: print(f'{bad} FAIL, {len(r) - bad} WARN'); return int(bad > 0)
        mark = os.path.join(engine(), 'out', P['name'], 'speefe_filmed.json'); core = {k: v for k, v in P.items() if k not in ('cameras', 'export')}; done = json.load(open(mark, encoding='utf-8')) if os.path.exists(mark) else None
        if (a.preview or a.export) and done != core:  # the engine would show the old recording without a word
            print('the scene has changed since it was filmed: filming it first')
            if call('run', os.path.abspath(a.plan), '--record').returncode: print('ERROR the game did not finish this scene, see above'); return 2
            json.dump(core, open(mark, 'w', encoding='utf-8'))
        plan = os.path.abspath(a.plan)
        eyes_last = sorted(P.get('cameras', []), key=lambda c: bool(c.get('pov')))      # after a camera in the player's head every later one stays in it (2026-12-29)
        if eyes_last != P.get('cameras', []): P['cameras'] = eyes_last; plan = os.path.splitext(plan)[0] + '.order.json'; json.dump(P, open(plan, 'w', encoding='utf-8'))
        if a.export and a.cut:
            fetch(P, a.scenes, False)          # the log of the recording that is there now: a scene filmed a moment ago has none in SCENES yet
            P = trim(P, a.cut, a.scenes); plan = os.path.splitext(plan)[0] + '.trim.json'; json.dump(P, open(plan, 'w', encoding='utf-8'))
            for c in glob.glob(os.path.join(a.scenes, P['name'], '*.mp4')): os.remove(c)          # clips of an older, longer export would be read with the new times
        r = call('run', plan, *[f'--{x}' for x in ('preview', 'record', 'export') if getattr(a, x)], *(['--keep-open'] if a.keep_open else []))
        if r.returncode: print('ERROR the game did not finish this scene, see above'); return 2
        if not (a.preview or a.export): json.dump(core, open(mark, 'w', encoding='utf-8'))
        d, n = fetch(P, a.scenes, not (a.preview or a.record)); print(f'{d}: {n} clips'); return 0
    except (OSError, ValueError, KeyError) as e: print('ERROR', e); return 2


if __name__ == '__main__': sys.exit(main())
