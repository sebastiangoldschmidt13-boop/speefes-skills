"""Film scenes in the real Roblox Studio: one plan file in, one clip per camera out.

Commands:
  doctor                              what is installed, running and connected, and what to do about the rest
  open [WORLD.rbxlx]                  start Studio with the stud world (writes the file if it is missing) and wait until it answers
  check PLAN.json                     walls, blocked views, cut off text, dead shots, waits that never end. Studio may be closed
  sketch PLAN.json OUT [--each 4 | --film]   a picture sheet, or whole clips, drawn by Blender without Studio
  run PLAN.json OUT [--preview] [--camera NAME] [--height 1920]   film in Studio: OUT/<camera>.mp4, OUT/log.json, OUT/<camera>_sheet.jpg
  prove TEST.luau OUT.json [--seconds 5]   start the game, run the test on the server, keep what it printed and returned
  close                               close Studio when only the stud world is open in it
  clear                               take the stage out of the place again

Studio draws every frame by itself, one after the other, so a clip never drops a frame. The window is wide and low, so
every picture is taken in upright strips and put together (tiles.py). Only the tool's own place file is touched, never another game.
Exit code 0: fine. 1: a FAIL. 2: a file, a program or Studio is missing.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, io, json, math, os, shutil, subprocess, sys, tempfile, time
import numpy as np
import anims, stage as st, stud_maps as sm, tiles as tl
from mcp_studio import Studio, server

H = os.path.dirname(os.path.abspath(__file__)); FF = shutil.which('ffmpeg') or 'ffmpeg'; HOME = os.path.join(os.path.expanduser('~'), 'speefe-rblx'); WORLD = os.path.join(HOME, 'speefe_stud_world.rbxlx')
SHAPE = {'Bar': 'Block'}; SEAM = 9.   # mean difference of two strips where they overlap; a stale capture is far above it


def lua(v):
    """A Python value as a Luau table."""
    if v is None: return 'nil'
    if isinstance(v, bool): return 'true' if v else 'false'
    if isinstance(v, (int, np.integer)): return str(int(v))          # whole: a rounded user or animation number is somebody else's
    if isinstance(v, (float, np.floating)): return f'{float(v):.8g}'
    if isinstance(v, str): return '"' + ''.join(c if c.isprintable() and c not in '"\\' else ''.join(f'\\{b:03}' for b in c.encode()) for c in v) + '"'
    if isinstance(v, dict): return '{' + ','.join(f'[{lua(str(k))}]={lua(x)}' for k, x in v.items() if x is not None) + '}'
    return '{' + ','.join(lua(x) for x in v) + '}'


CODE = None
def code(data):
    global CODE
    CODE = CODE or open(os.path.join(H, 'studio_stage.luau'), encoding='utf-8').read(); return 'local DATA = ' + lua(data) + '\n' + CODE


def things(P, S):
    o = []
    for k, p in S.people.items(): L = p.d.get('look', {}); o.append(dict(id=k, user=p.d.get('user'), **(dict(tracks=anims.tracks({n for T in S.real for n, _, _ in T[k][2]})) if p.mix else {}), scale=p.d.get('scale', 1), face=L.get('face'), skin=st.col(L.get('skin', 'yellow')), shirt=st.col(L.get('shirt', 'blue')), pants=st.col(L.get('pants', 'lime'))))
    return o, [dict(id=d['id'], shape=SHAPE.get(d.get('shape', 'Block'), d.get('shape', 'Block')), size=d.get('size', [2, 2, 2]), col=st.col(d.get('color', 'white')), mat=d.get('material', 'SmoothPlastic'), alpha=d.get('alpha', 0), text=d.get('text'), font=d.get('font')) for d in S.props]


def pack(S, f, eye, look, hide=None):
    """Where everything is at a frame. The camera comes with every strip (see tiles.py)."""
    at = {}
    for n, v in S.frame(f, eye, hide).items(): at[n] = [] if v is None else [*v[0], *np.ravel(v[1]), *([] if '/' in n else [*v[2], v[3]])]
    real = {k: dict(root=[*(p if k != hide else p + [0, -3000, 0]), *np.ravel(R)], mix=M) for k, (p, R, M) in S.real[f].items()}
    for k in real: [at.pop(n) for n in [n for n in at if n.startswith(k + '/')]]
    return {'at': at, **({'real': real} if real else {})}


def cam(eye, look, strip): return {'cam': [*eye, *np.ravel(st.look_at(eye, look) @ tl.pitch(strip['pitch']))], 'fov': strip['fov']}


TITLES = os.path.join(HOME, 'titles.json')  # window titles under which the stud world was seen, for the program that keeps it out of sight
def unhide(sure=False, back=False):
    """A minimized Studio draws nothing. Restore the window without taking the keyboard from the owner.
    SPEEFE_HIDDEN=1: put it outside of the screen, there it goes on drawing. sure: the stud world has just answered. back: into sight again."""
    if os.name != 'nt': return
    import ctypes; from ctypes import wintypes; U = ctypes.windll.user32; found = []; away = os.environ.get('SPEEFE_HIDDEN') == '1'
    def each(h, _):
        n = ctypes.create_unicode_buffer(300); U.GetWindowTextW(h, n, 300)
        if n.value.endswith('Roblox Studio') and U.IsWindowVisible(h): p = wintypes.DWORD(); U.GetWindowThreadProcessId(h, ctypes.byref(p)); found.append((h, p.value, n.value))
        return True
    U.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0); known = read_titles()
    if sure and len({p for _, p, _ in found}) == 1 and found[0][2] not in known: known.append(found[0][2]); os.makedirs(os.path.dirname(TITLES), exist_ok=True); json.dump(known, open(TITLES, 'w', encoding='utf-8'), ensure_ascii=False)
    for h, _, t in found:
        r = wintypes.RECT(); U.GetWindowRect(h, ctypes.byref(r)); mine = t in known
        if back:
            if mine and r.left < -9000: U.SetWindowPos(h, 0, 60, 60, 1700, 960, 0x0004 | 0x0010)
        elif away and mine and (U.IsIconic(h) or U.IsZoomed(h) or r.left > -9000): U.ShowWindow(h, 4); U.SetWindowPos(h, 1, -12000, 100, 1900, 1060, 0x0010); time.sleep(2)
        elif U.IsIconic(h) and (mine or len(found) == 1): U.ShowWindow(h, 4); time.sleep(2)
def fit(Z):
    """Unseen window: narrow and tall. Two strips give a sharp picture then, one capture takes 0.4 s. Wide and low (1900 x 1060) it was three strips of up to 2.2 s (measured 2026-12-28)."""
    if os.name != 'nt' or os.environ.get('SPEEFE_HIDDEN') != '1': return
    import ctypes; from ctypes import wintypes; U = ctypes.windll.user32; known = read_titles(); H = []
    def each(h, _):
        n = ctypes.create_unicode_buffer(300); U.GetWindowTextW(h, n, 300); n.value in known and U.IsWindowVisible(h) and H.append(h); return True
    U.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(each), 0); r = wintypes.RECT()
    if len(H) != 1 or not U.GetWindowRect(H[0], ctypes.byref(r)) or r.left > -9000: return
    for w in (1160, 1500, 1900):          # wider only when panels stand beside the view
        U.SetWindowPos(H[0], 1, -12000, 100, w, 1400, 0x0010); time.sleep(2.5); Z.size = None; q = Z.capture(); Z.size = None
        if q.shape[1] >= 1200: return
def read_titles():
    try: return json.load(open(TITLES, encoding='utf-8'))
    except (OSError, ValueError): return []


class Camera:
    """Takes finished pictures of the stage: several captures a frame, checked against each other."""
    def __init__(s, X, width, height): s.X, s.W, s.H, s.n, s.size, s.again, s.late, s.strips = X, width, height, 0, None, 0, 0, 0

    def lua(s, data): return s.X.tool('execute_luau', 120, code=code(data), datamodel_type='Edit', studio_id=s.X.id)[0]

    def capture(s):
        from PIL import Image
        for turn in range(4):
            for late in range(20):          # a graphics card with other work draws late: ask again for up to some minutes, nothing on the stage moves meanwhile
                try: _, im = s.X.tool('screen_capture', 60, capture_id=f'S_{os.getpid()}_{s.n}', datamodel_type='Edit', studio_id=s.X.id); break
                except (RuntimeError, TimeoutError) as e:
                    if late == 19 or not running(): raise
                    s.late += 1; print(f'  Studio is late ({str(e)[:60]}), again', flush=True) if late in (0, 5, 10) else None; time.sleep(3); s.n += 1
            s.n += 1
            if not im: raise OSError('Studio sent no picture')
            q = np.asarray(Image.open(io.BytesIO(im[0])).convert('RGB'))
            if q[::8, ::8].std() > 8: break  # an empty view of Studio has about 2, the stud world 40 to 70
            unhide(); time.sleep(1 + turn)
        else: raise OSError('Studio draws nothing: its window is minimized or the screen is locked')
        if s.size and q.shape != s.size: raise OSError(f'the Studio window changed while filming: {s.size} became {q.shape}. Leave it alone and run again')
        s.size = q.shape; return q

    def picture(s, at, eye, look, fov):
        if not s.size: s.lua({'do': 'frame', **at, **cam(eye, look, {'pitch': 0, 'fov': 40})}); time.sleep(.5); s.capture()   # the first capture after a build can be an old one
        s.strips = s.strips or next((n for n in range(2, tl.N) if min(t['density'] for t in tl.layout(50., s.size[1], s.size[0], s.W, s.H, n=n, over=tl.OVER)) >= .95), tl.N)          # as few strips as a sharp picture needs
        L = tl.layout(float(fov), s.size[1], s.size[0], s.W, s.H, n=s.strips, over=tl.OVER)
        tries = []
        for turn in range(4):
            caps = []
            for i, t in enumerate(L): s.lua({'do': 'frame' if not i else 'camera', **(at if not i else {}), **cam(eye, look, t)}); caps.append(s.capture())
            q, worst = tl.stitch(caps, L, s.W, s.H)
            if worst < SEAM: return q, worst, min(t['density'] for t in L)
            tries.append(worst); s.again += 1; time.sleep(.4)
        if max(tries) - min(tries) < 1 and worst < 1.6 * SEAM: return q, worst, min(t['density'] for t in L)          # four times the same small difference is the scene itself (two faces in one plane), no stale capture: the film goes on
        raise OSError(f'the strips of a picture do not fit together (difference {worst:.1f}). Something moved in Studio: leave its window alone and run again')


def ours(S, x):
    """The stud world, by its file name or, when the owner saved it to Roblox under another name, by the marker inside. Only looks."""
    if 'speefe_stud_world' in json.dumps(x): return True
    try: return S.tool('execute_luau', 20, code='local m = workspace:FindFirstChild("SpeefeStudWorld") return tostring(m ~= nil and m:IsA("BoolValue"))', datamodel_type='Edit', studio_id=x['id'])[0].strip().strip('"') == 'true'
    except (OSError, ValueError, RuntimeError): return False


def connect(say=True):
    S = Studio(); L = []; mine = []
    for _ in range(8):                                          # Studio reports itself a few seconds after the first question, and is deaf while it loads
        try: L = json.loads(S.tool('list_roblox_studios')[0]).get('studios', [])
        except (OSError, ValueError, RuntimeError): L = []
        mine = [x for x in L if ours(S, x)]
        if mine or not running(): break
        time.sleep(2)
    if mine: S.id = mine[0]['id']; return S, L
    S.close(); return None, L


def running():
    if os.name != 'nt': return subprocess.run(['pgrep', 'RobloxStudio'], capture_output=True).returncode == 0
    return b'RobloxStudioBeta' in subprocess.run(['tasklist'], capture_output=True).stdout


HELP = 'Studio is open but does not answer. 1) Sign in to Roblox in its window (only you can do that). 2) In Studio: Assistant, the three dots, Manage MCP Servers, switch on "Enable Studio as MCP server". Then run this again'


def ready():
    S, L = connect()
    if S: return S
    if L: raise OSError('Studio has another place open: ' + ', '.join(str(x.get('name')) for x in L) + '. Run: rblx_scene.py open')
    raise OSError(HELP if running() else 'Studio is not running. Run: rblx_scene.py open')


def open_world(path):
    if not os.path.exists(path): os.makedirs(os.path.dirname(path), exist_ok=True); print('wrote', path, sm.write(path, sm.world()), 'parts')
    S, L = connect()
    if S: S.close(); print('the stud world is open'); return 0
    # started through the desktop, not as a child: Studio refuses the network when it inherits a shell's certificate settings
    cloud = os.path.join(HOME, 'cloud.json')                   # the owner's private copy on Roblox: {"place": id, "universe": id}
    if os.name == 'nt' and os.path.exists(cloud) and path == WORLD: c = json.load(open(cloud)); subprocess.Popen(['explorer.exe', f"roblox-studio:1+launchmode:edit+task:EditPlace+placeId:{int(c['place'])}+universeId:{int(c['universe'])}"])
    elif os.name == 'nt': subprocess.Popen(['explorer.exe', os.path.normpath(path)])
    else: subprocess.Popen(['open', path])
    for _ in range(40):
        time.sleep(3); S, L = connect()
        if S: S.close(); print('the stud world is open'); return 0
    raise OSError(HELP)


def close_world():
    """Close Studio, but only when the stud world is the one thing open in it. The world is a stage and is not changed by a film, so nothing is saved."""
    if not running(): print('Studio is not open'); return 0
    S, L = connect()
    if not S: print('left open: Studio shows another place'); return 1
    if len(L) != 1: S.close(); unhide(back=True); print('left open: another place is open too'); return 1
    try: S.tool('execute_luau', 60, code=code({'do': 'clear'}), datamodel_type='Edit', studio_id=S.id)
    finally: S.close()
    if os.name == 'nt':
        P = [q for q in subprocess.run(['tasklist', '/FI', 'IMAGENAME eq RobloxStudioBeta.exe', '/FO', 'CSV', '/NH'], capture_output=True, text=True, errors='replace').stdout.splitlines() if 'RobloxStudioBeta' in q]
        if len(P) != 1: unhide(back=True); print('left open: more than one Studio runs'); return 1
        subprocess.run(['taskkill', '/F', '/PID', P[0].split('","')[1]], capture_output=True)
    print('closed'); return 0


def doctor():
    bad = 0
    def line(ok, n, t): print(('OK   ' if ok else 'FAIL ') + n + ': ' + t); return 0 if ok else 1
    try: bad += line(True, 'Roblox Studio', server())
    except OSError as e: bad += line(False, 'Roblox Studio', str(e) + '. Get it from create.roblox.com')
    bad += line(bool(shutil.which(FF) or os.path.exists(FF)), 'ffmpeg', FF); bad += line(os.path.exists(WORLD), 'stud world', WORLD if os.path.exists(WORLD) else 'run: rblx_scene.py open')
    if not bad or os.path.exists(WORLD): S, L = connect(); bad += line(bool(S), 'connection', 'the stud world answers' if S else HELP if running() else 'Studio is not running. Run: rblx_scene.py open'); S and S.close()
    return int(bad > 0)


def sheet(files, out, w=270):
    from PIL import Image
    I = [Image.open(f).convert('RGB') if isinstance(f, str) else f for f in files]; n = min(8, len(I)); h = round(w * 16 / 9); O = Image.new('RGB', (w * n, h * -(-len(I) // n)))
    for i, im in enumerate(I): O.paste(im.resize((w, h)), (w * (i % n), h * (i // n)))
    O.save(out, quality=90)


def sweep(since, age=60, folder=None):
    """Studio keeps every captured picture on the disk until it closes: 3.3 GB after one hour, and C: was full (2026-12-28). Takes away the ones made since our start that are older than age seconds. Older files belong to somebody else and stay."""
    d = folder or os.path.join(os.environ.get('LOCALAPPDATA') or '', 'Roblox', 'tmp-capture-storage'); k = 0
    if not os.path.isdir(d): return 0
    for f in os.scandir(d):
        try:
            if f.name.startswith('wob-') and f.is_file() and since <= f.stat().st_mtime < time.time() - age: os.unlink(f.path); k += 1
        except OSError: pass
    return k
def run(P, out, a):
    from PIL import Image
    r, S = st.check(P); [print(*x, sep=' | ') for x in r]
    if any(x[0] == 'FAIL' for x in r): return 1
    os.makedirs(out, exist_ok=True); X = ready(); t0 = time.time(); people, props = things(P, S); n = 0; seam = []
    W, H = round(a.height * 9 / 16 / 2) * 2, a.height
    try:
        unhide(sure=True); Z = Camera(X, W, H); vp = Z.lua({'do': 'build', 'people': people, 'props': props, 'time': P.get('time', '14:00') + ':00', 'map': P['map'], 'mood': P.get('mood') if P.get('mood') != 'day' else None, 'own': 'time' in P, 'sun': P.get('sun'), 'floor': [int(v) for v in st.col(P['floor'])] if 'floor' in P else None}).replace('"', ' ').split()[-2:]; print(f'window {vp[0]} x {vp[1]} points, pictures {W} x {H}', flush=True)
        fit(Z)
        for c in P['cameras']:
            if a.camera and c['name'] not in a.camera.split(','): continue
            V, fr, _ = S.shots(c); idx = range(len(V)) if not a.preview else [round((len(V) - 1) * (j + .5) / a.each) for j in range(a.each)]; pics = []; enc = None; F = os.path.join(out, c['name'] + '.mp4'); dens = []
            for k, i in enumerate(idx):
                eye, look, fov, _roll = V[i]; q, worst, d = Z.picture(pack(S, fr[i], eye, look, S.hidden(c)), eye, look, fov); n += 1; seam.append(worst); dens.append(d); im = Image.fromarray(q)
                if a.preview or k % max(1, len(V) // 8) == 0: pics.append(im.resize((540, 960), Image.LANCZOS))
                if a.still: im.save(os.path.join(out, f"{c['name']}_{i:04}.png"))
                if not a.preview:
                    if enc is None: enc = subprocess.Popen([FF, '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{W}x{H}', '-r', str(S.fps), '-i', '-', '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv', '-c:v', 'libx264', '-crf', '13', '-preset', 'medium', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-movflags', '+faststart', F], stdin=subprocess.PIPE)
                    enc.stdin.write(q.tobytes())
                    if k % 30 == 29: print(f"  {c['name']} {k + 1}/{len(V)}, {(time.time() - t0) / n:.1f} s a frame", flush=True)
            if enc: enc.stdin.close(); assert enc.wait() == 0, 'ffmpeg could not write ' + F
            sheet(pics, os.path.join(out, c['name'] + '_sheet.jpg')); print(f"{c['name']}: {len(idx)} frames, at least {min(dens):.2f} captured pixels per film pixel", flush=True); sweep(t0)
    finally:
        try: X.tool('execute_luau', 60, code=code({'do': 'clear'}), datamodel_type='Edit', studio_id=X.id)
        except Exception as e: print('WARN | stage | was not taken down:', e)
        X.close()
    log(P, S, out); print(f'{n} pictures in {time.time() - t0:.0f} s, {Z.strips} strips, capture {Z.size[1]} x {Z.size[0]}, seam difference mean {np.mean(seam):.2f}, worst {max(seam):.2f}, {Z.again} taken again, {Z.late} times late'); return 0


def log(P, S, out):
    Q = st.screens(S, P['cameras'])
    json.dump({**({'screens': Q} if Q else {}), 'kind': 'roblox', 'fps': S.fps, 'length': P['length'], 'events': [{'name': k, 't': v} for k, v in sorted(S.events.items(), key=lambda x: (x[1] is None, x[1]))], 'cameras': {c['name']: c.get('from', 0) for c in P['cameras']}}, open(os.path.join(out, 'log.json'), 'w'), indent=1)


def sketch(P, out, each, w=360, film=False):
    """The same frames in Blender. Colours and shapes are right, light and faces are only close."""
    r, S = st.check(P); [print(*x, sep=' | ') for x in r]
    if not S: return 1
    out = os.path.abspath(out); os.makedirs(out, exist_ok=True); L = lambda a: [round(float(x), 4) for x in np.ravel(a)]; M = lambda R: [[round(float(x), 5) for x in q] for q in R]; people, props = things(P, S); T = {}; B = [b for b in ([shutil.which('blender')] + [os.path.join(p, d, 'blender.exe') for p in ('C:/Program Files/Blender Foundation',) if os.path.isdir(p) for d in sorted(os.listdir(p), reverse=True)] + ['/Applications/Blender.app/Contents/MacOS/Blender']) if b and os.path.exists(b)]
    if not B: raise OSError('Blender is not installed. It draws the sketch')
    for d in people:
        for n in st.BODY: T[f"{d['id']}/{n}"] = dict(shape='Head' if n == 'Head' else 'Block', col=d['shirt'] if n == 'Torso' else d['pants'] if 'Leg' in n else d['skin'], mat='SmoothPlastic', studs=False, alpha=0)
    for d in props: T[d['id']] = {**d, 'studs': False}
    fr = []; n = 0; many = []
    for c in P['cameras']:
        V, g, _ = S.shots(c); n += 1; I = range(len(V)) if film else [round((len(V) - 1) * (j + .5) / each) for j in range(each)]; many.append(len(I))
        for i in I: e, l, fov, ro = V[i]; fr.append(dict(eye=L(e), R=M(st.look_at(e, l, ro)), fov=fov, at={k: v and [L(v[0]), M(v[1]), L(v[2])] for k, v in S.frame(g[i], e, S.hidden(c)).items()}))
    with tempfile.TemporaryDirectory() as tmp:
        json.dump(dict(map=[dict(shape=p['shape'], col=list(p['col']), mat=p['mat'], studs=bool(p['studs']), alpha=p['alpha'], pos=L(p['pos']), R=M(p['R']), size=L(p['size']), text=p['text']) for p in S.map.parts], things=T, frames=fr), open(os.path.join(tmp, 'bake.json'), 'w')); stud_png(os.path.join(tmp, 'stud.png'))
        q = subprocess.run([B[0], '-b', '--factory-startup', '--python-exit-code', '1', '-P', os.path.join(H, 'sketch_blender.py'), '--', os.path.join(tmp, 'bake.json'), tmp, str(w), str(w * 16 // 9), os.path.join(tmp, 'stud.png')], capture_output=True, text=True, errors='replace')
        if q.returncode: raise OSError('Blender stopped: ' + (q.stderr or q.stdout)[-400:])
        if film:
            k = 0
            for c, m in zip(P['cameras'], many): subprocess.run([FF, '-v', 'error', '-y', '-framerate', str(S.fps), '-start_number', str(k), '-i', os.path.join(tmp, '%04d.png'), '-frames:v', str(m), '-vf', 'scale=1080:1920:flags=lanczos:out_color_matrix=bt709:out_range=tv,format=yuv420p,setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv', '-c:v', 'libx264', '-crf', '15', os.path.join(out, c['name'] + '.mp4')], check=True); k += m
            log(P, S, out); print(f'{len(fr)} pictures drawn by Blender, not by Roblox. Say so if you show them'); return int(any(x[0] == 'FAIL' for x in r))
        F = [os.path.join(tmp, f'{i:04}.png') for i in range(len(fr))]; from PIL import Image; O = Image.new('RGB', (w * each, w * 16 // 9 * n)); [O.paste(Image.open(f).convert('RGB'), (w * (i % each), w * 16 // 9 * (i // each))) for i, f in enumerate(F)]; O.save(os.path.join(out, 'sketch.jpg'), quality=90)
    log(P, S, out); print('wrote', os.path.join(out, 'sketch.jpg')); return int(any(x[0] == 'FAIL' for x in r))


def stud_png(f, n=128):
    """One stud, seen from above: a disc with a lit rim and a soft shadow."""
    from PIL import Image
    y, x = np.mgrid[0:n, 0:n] / (n - 1) * 2 - 1; r = np.hypot(x, y); s = lambda e, w=.03: np.clip((e - r) / w, 0, 1); drop = np.clip((.66 - np.hypot(x - .1, y - .12)) / .12, 0, 1); top = s(.62); rim = top - s(.55); lit = np.clip(-(x + y) * .9, 0, 1); g = np.where(rim > .1, 120 + 135 * lit, 255.); a = np.where(top > 0, np.maximum(rim * (.25 + .4 * lit), top * .12), drop * .45); g = np.where(top > 0, g, 0); Image.fromarray(np.dstack([g, g, g, a * 255]).astype(np.uint8), 'RGBA').save(f)


def prove(test, out, sec, side='Server'):
    X = ready()
    try:
        X.tool('start_stop_play', 90, is_start=True, studio_id=X.id); time.sleep(4); r, _ = X.tool('execute_luau', 60 + sec * 2, code=open(test, encoding='utf-8').read(), datamodel_type=side, studio_id=X.id); t0 = time.time()
        while r.strip() == 'WAIT' and time.time() - t0 < 240:   # a long test leaves its result on workspace
            time.sleep(5); q, _ = X.tool('execute_luau', 30, code='return workspace:GetAttribute("Proof") or "WAIT"', datamodel_type=side, studio_id=X.id); r = q
        time.sleep(sec); c, _ = X.tool('get_console_output', 30, studio_id=X.id)
    finally: X.tool('start_stop_play', 90, is_start=False, studio_id=X.id); X.close()
    json.dump({'test': os.path.basename(test), 'returned': r, 'console': c}, open(out, 'w', encoding='utf-8'), indent=1); print(r); print('wrote', out); return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='c', required=True); s.add_parser('doctor'); s.add_parser('close'); s.add_parser('clear'); q = s.add_parser('open'); q.add_argument('world', nargs='?', default=WORLD); q = s.add_parser('check'); q.add_argument('plan'); q = s.add_parser('sketch'); q.add_argument('plan'); q.add_argument('out'); q.add_argument('--each', type=int, default=4); q.add_argument('--film', action='store_true')
    q = s.add_parser('run'); q.add_argument('plan'); q.add_argument('out'); q.add_argument('--preview', action='store_true'); q.add_argument('--camera'); q.add_argument('--height', type=int, default=1920); q.add_argument('--each', type=int, default=8); q.add_argument('--still', action='store_true'); q = s.add_parser('prove'); q.add_argument('test'); q.add_argument('out'); q.add_argument('--seconds', type=float, default=5); q.add_argument('--side', default='Server', choices=['Server', 'Client']); a = p.parse_args(argv)
    try:
        if a.c == 'doctor': return doctor()
        if a.c == 'close': return close_world()
        if a.c == 'open': return open_world(os.path.abspath(a.world))
        if a.c == 'prove': return prove(a.test, a.out, a.seconds, a.side)
        if a.c == 'clear': X = ready(); print(X.tool('execute_luau', 60, code=code({'do': 'clear'}), datamodel_type='Edit', studio_id=X.id)[0]); X.close(); return 0
        P = st.load(a.plan)
        if a.c == 'check': r, _ = st.check(P); [print(*x, sep=' | ') for x in r]; bad = sum(x[0] == 'FAIL' for x in r); print(f'{bad} FAIL, {len(r) - bad} WARN'); return int(bad > 0)
        return sketch(P, a.out, a.each, 1080 if a.film else 360, a.film) if a.c == 'sketch' else run(P, a.out, a)
    except (OSError, ValueError, KeyError, RuntimeError, AssertionError) as e: print('ERROR', e); return 2


if __name__ == '__main__': sys.exit(main())
