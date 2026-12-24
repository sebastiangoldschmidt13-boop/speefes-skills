"""Tests for mc_thumb.py, variants.py, mc_assets.py, finish_app.py and game_world.py. No Blender, no game. Run: python tools/test_mc_thumb.py"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import contextlib, io, json, os, sys, tempfile
sys.dont_write_bytecode = True
import numpy as np
from PIL import Image
H = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, H)
import mc_thumb as m, game_world as g

n = 0
def ok(c, what):
    global n; n += 1; print('ok  ' if c else 'FAIL', what)
    if not c: sys.exit(1)
def quiet(*a):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()): return m.main(list(a))
def has(R, level, text): return any(r[0] == level and text in r[2] for r in R)


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as T:
    # plans
    for t in m.TYPES:
        P = m.TYPES[t][1](None); R = m.check(P, T); ok(not R, f'ready type "{t}" is a clean plan'); json.dumps(P)
    good = m.TYPES['overlook'][1](None); ex = os.path.join(H, '..', 'examples')
    for f in sorted(os.listdir(ex)) if os.path.isdir(ex) else []:
        if f.endswith('.json') and f.startswith('plan.') and f != 'plan.bad.json':
            P = json.load(open(os.path.join(ex, f), encoding='utf-8')); P.get('back', {}).pop('picture', None); ok(not [r for r in m.check(P, ex) if r[0] == 'FAIL'], f'example {f} has no FAIL')
    bad = json.loads(json.dumps(good)); bad['camera'] = dict(at=[0, 0, 0], fov=150); bad['front']['figures'] = [dict(), dict(skin='nowhere.png')]; bad['back'] = dict(picture='missing.png'); bad['words'] = dict(text='this is far too many words', at=[.9, .9], height=.05)
    R = m.check(bad, T)
    for level, text in (('FAIL', '"look" is missing'), ('FAIL', 'fov between'), ('FAIL', 'needs a skin'), ('FAIL', 'nowhere.png'), ('FAIL', 'missing.png'), ('WARN', 'up to 4'), ('WARN', 'lost on a phone'), ('FAIL', 'lower right')): ok(has(R, level, text), f'bad plan is caught: {text}')
    half = json.loads(json.dumps(good)); half['back']['blocks'] = [dict(block='stone', at=[0, 0, 0], size=[1.5, 1, 1])]; ok(has(m.check(half, T), 'FAIL', 'whole numbers'), 'a block size that is not a whole number is caught before Blender')
    empty = json.loads(json.dumps(good)); empty['front']['figures'] = []; ok(has(m.check(empty, T), 'WARN', 'no figure'), 'a plan without a figure warns')
    pf = os.path.join(T, 'p.json'); ok(quiet('new', 'arena', pf, '--words', 'LAST ONE STANDS') == 0 and json.load(open(pf, encoding='utf-8'))['words']['text'].replace('|', ' ') == 'LAST ONE STANDS', '"new" writes a plan with own words')
    ok(quiet('check', pf) == 0, 'check of a good file is exit code 0'); json.dump(bad, open(pf, 'w', encoding='utf-8')); ok(quiet('check', pf) == 1, 'a FAIL is exit code 1'); ok(quiet('check', os.path.join(T, 'no.json')) == 2, 'a missing file is exit code 2')

    # own figure
    a = os.path.join(T, 'a.png'); ok(quiet('skin', a, '--main', '#ff0000') == 0, 'the skin maker runs'); S = np.asarray(Image.open(a)); ok(S.shape == (64, 64, 4), 'a skin is 64 x 64 with transparency'); ok((S[8:16, 8:16, 3] == 255).all() and (S[20:32, 20:28, 3] == 255).all(), 'face and chest are solid'); ok(S[20:32, 32:40, 0].mean() > S[20:32, 32:40, 2].mean(), 'the chosen colour is on the back')
    b = m.skin(os.path.join(T, 'b.png'), main='#ff0000'); ok(np.array_equal(S, np.asarray(Image.open(b))), 'the same settings give the same skin')

    # composition numbers
    W, Z = 640, 360; flat = np.full((Z, W, 3), .5, np.float32); N = m.rate(flat); ok(N['contrast'] == 0 and N['saturation'] == 0 and N['detail_168'] == 0 and N['burnt'] == 0 and N['black'] == 0, 'a flat grey picture measures as flat')
    two = flat.copy(); two[:, :W // 2] = (1, .55, 0); two[:, W // 2:] = (0, .1, .25); N = m.rate(two); ok(N['contrast'] > .16 and N['saturation'] > .8, 'orange beside blue reads strong'); ok(m.rate(np.ones_like(flat))['burnt'] == 1 and m.rate(np.zeros_like(flat))['black'] == 1, 'burnt and black areas are counted')

    # pictures and layers
    R_ = np.random.default_rng(1); back = np.dstack([R_.random((Z, W, 3)), np.ones((Z, W))]).astype(np.float32); fig = np.zeros((Z, W, 4), np.float32); fig[100:300, 200:300] = (0, 1, 1, 1); fig[100:110, 200:300, 3] = .5
    text = m.words(dict(text='MY CITY', at=[.5, .16], height=.19, shadow=.6), W, Z); ys, xs = np.nonzero(text[..., 3] > .9); ok(len(ys) and xs.min() > 0 and xs.max() < W - 1 and ys.max() < Z * .4, 'the words stay inside the picture, at the top')
    wide = m.words(dict(text='MMMMMMMMMMMMMMMMMMMMMM', at=[.5, .5], height=.3), W, Z); ys, xs = np.nonzero(wide[..., 3] > .9); ok(xs.min() > 0 and xs.max() < W - 1, 'too long words are made smaller')
    ok(np.allclose(m.rimmed(fig, dict(colour='#ffffff', width=.02, power=1), W)[..., 3], fig[..., 3]), 'edge light keeps the outline'); ok(m.wrap(fig, back, .6, W).shape == fig.shape, 'light wrap keeps the size')
    for name, layer in (('flare', m.flare(dict(at=[.5, .5]), W, Z)), ('haze', m.mist(dict(y=.5, colour='#ffffff'), W, Z, 1)), ('dust', m.dust(dict(count=200), W, Z))):
        ok(layer.shape == (Z, W, 4) and np.isfinite(layer).all() and layer[..., 3].max() > 0 and layer.min() >= 0 and layer.max() <= 1, f'{name} layer is a clean picture')
    ok(m.dust(dict(count=600, size=.01), W, Z)[int(Z * .9):, int(W * .88):, 3].max() < .05, 'dust leaves the lower right corner free')
    for row in (np.zeros(5000, np.uint8), R_.integers(0, 256, 5000).astype(np.uint8), np.repeat(R_.integers(0, 4, 700), R_.integers(1, 400, 700))[:5000].astype(np.uint8), np.array([7], np.uint8), np.array([1, 2], np.uint8)):
        code = m.packbits(row); out = bytearray(); i = 0
        while i < len(code):
            c = code[i]; i += 1
            if c < 128: out += code[i:i + c + 1]; i += c + 1
            else: out += code[i:i + 1] * (257 - c); i += 1
        ok(bytes(out) == row.tobytes(), f'run length coding of a row of {len(row)} comes back unchanged')

    L = [('Background', back), ('Empty', np.zeros((Z, W, 4), np.float32)), ('Figure', fig), ('Words', text)]; I = back.copy()
    for _, x in L[2:]: I = m.over(I, x)
    out = os.path.join(T, 'out'); m.finish(out, L, I.astype(np.float32), True); want = np.asarray(Image.open(os.path.join(out, 'thumbnail.png')).convert('RGB'), int)
    ok(want.shape == (Z, W, 3), 'the PNG has the render size'); j = Image.open(os.path.join(out, 'thumbnail.jpg')); ok(j.size == (1280, 720) and os.path.getsize(os.path.join(out, 'thumbnail.jpg')) < 2e6, 'the JPG is 1280 x 720 and under 2 MB')
    noise = Image.fromarray(R_.integers(0, 256, (1440, 2560, 3), dtype=np.uint8)); hard = os.path.join(out, 'noise.jpg'); m.jpeg(noise, hard); ok(os.path.getsize(hard) < 2e6, 'even pure noise is brought under 2 MB')
    ok(Image.open(os.path.join(out, 'small.jpg')).size == (720, 300), 'the list preview is written')
    p = Image.open(os.path.join(out, 'thumbnail.psd')); p.load(); ok(p.size == (W, Z) and np.abs(np.asarray(p.convert('RGB'), int) - want).max() <= 1, 'the PSD shows the same picture as the PNG')
    names = [x[0] for x in p.layers]; ok(names == ['Background', 'Figure', 'Words', 'Finished look'], f'PSD layers in order, empty ones left out: {names}')
    ok(tuple(p.layers[1][2]) == (200, 100, 300, 300), 'a PSD layer is cut to what is in it'); p.seek(2); p.load(); f = np.asarray(p.convert('RGBA'), int); ok(abs(f[200, 250] - (0, 255, 255, 255)).max() <= 1 and abs(f[105, 250, 3] - 128) <= 1 and f[50, 50, 3] == 0, 'the figure layer comes back with its colour and transparency')
    ok(os.path.getsize(os.path.join(out, 'thumbnail.psd')) < W * Z * 4 * 5, 'the PSD is packed')

    # every layer of a PSD must open, also when the coded rows add up to an odd number
    for k in range(6):
        w_, h_ = 37 + k, 23 + k; R2 = np.random.default_rng(k); Ls = [(f'L{i}', np.repeat(R2.random((h_, w_, 4)).astype(np.float32), 1, 0)) for i in range(3)]
        for _, x in Ls: x[: h_ // 2, :, :3] = .5; x[..., 3] = np.maximum(x[..., 3], .02)
        f = os.path.join(T, f'odd{k}.psd'); m.psd(f, Ls); bad = 0
        for i, (_, x) in enumerate(Ls):
            q = Image.open(f); q.seek(2); q.seek(i + 1); q.load();               # Pillow only goes to the first layer after it has been on another one
            bad += int(np.abs(np.asarray(q.convert('RGBA'), int) - (x * 255 + .5).astype(np.uint8)).max() > 0)
        ok(not bad, f'all layers of a {w_} x {h_} PSD come back exactly')

    # own horror layers
    bm = m.beam({'from': [0, 1], 'to': [.7, .4], 'dust': 120}, W, Z); ok(bm.shape == (Z, W, 4) and bm[int(Z * .7), int(W * .35), 3] > bm[20, 20, 3] and bm[20, 20, 3] < .02, 'the torch cone lights its own line, not the far corner')
    g1 = m.grain(flat.copy(), .04, W); ok(np.array_equal(g1, m.grain(flat.copy(), .04, W)) and g1.std() > .005 and abs(float(g1.mean()) - .5) < .01, 'film grain is seeded and keeps the brightness')
    hz = [t for t in m.TYPES if t.startswith('horror')]; ok(len(hz) == 3 and all(m.TYPES[t][1](None)['mode'] == 'horror' for t in hz), 'three horror versions')
    ok(all(not json.dumps(m.TYPES[t][1](None)).count('"skin"') and m.TYPES[t][1](None)['back']['creatures'] for t in hz), 'horror uses its own creature and no game skin')
    odd = m.TYPES['horror'][1](None); odd['back']['creatures'][0]['pose'] = 'dance'; ok(has(m.check(odd, T), 'FAIL', 'pose is'), 'an unknown creature pose is caught')

    # variants
    import variants as v
    for t in ('chase', 'horror', 'overlook', 'army'):
        P = m.TYPES[t][1](None); L = v.plan_variants(P, 6, 1, T); ok(len({json.dumps(q, sort_keys=True) for _, q in L}) == 6 and len({l.split(',')[0] for l, _ in L}) == 6, f'{t}: six different plans, six camera views'); ok(all(not [r for r in m.check(q, T) if r[0] == 'FAIL'] for _, q in L), f'{t}: every variant passes check'); ok(all(not (q['words']['at'][0] > .78 and q['words']['at'][1] > .82) for _, q in L if q.get('words')), f'{t}: no words in the lower right corner'); ok(L == v.plan_variants(P, 6, 1, T), f'{t}: the same seed gives the same variants'); ok(P == m.TYPES[t][1](None), f'{t}: the plan itself is not changed')
    for t in ('chase', 'horror', 'overlook', 'army'):
        heads = [v.on_screen(q, v.subject(q)[0]) for _, q in v.plan_variants(m.TYPES[t][1](None), 6, 1, T)]; ok(all(h and .1 <= h[0] <= .9 and .1 <= h[1] <= .66 for h in heads), f'{t}: the head of the subject stays in the picture in every variant')
    for t in m.TYPES:
        ok(quiet('new', t, pf, '--words', 'LAST ONE STANDS') == 0 and all(s <= .03 for _, s in m.cover(json.load(open(pf, encoding='utf-8')))), f'{t}: long own words are placed off the heads')
    for t in m.TYPES:
        ok(all(s <= .03 for _, s in m.cover(m.TYPES[t][1](None))), f'{t}: the words leave every head free')
    for t in ('chase', 'horror', 'horror-forest', 'horror-door', 'overlook'):
        ok(all(s <= .03 for _, q in v.plan_variants(m.TYPES[t][1](None), 6, 1, T) for _, s in m.cover(q)), f'{t}: no variant puts words over a head')
    bad = m.TYPES['horror'][1](None); head = m.heads(bad)[0][1]; mid = [sum(p[i] for p in head) / 8 for i in range(3)]; bad['words']['at'] = list(v.on_screen(bad, mid)); ok(max(s for _, s in m.cover(bad)) > .5 and any(r[0] == 'FAIL' and r[1] == 'words' for r in m.check(bad, T)), 'words on the monster head are refused')
    for t in m.TYPES: ok(not m.in_corner(m.TYPES[t][1](None)), f'{t}: the letters stay out of the lower right corner')
    bad = m.TYPES['horror'][1](None); bad['words']['at'] = [.8, .9]; ok(m.in_corner(bad) and any(r[1] == 'words' and 'corner' in r[2] for r in m.check(bad, T)), 'letters in the lower right corner are warned')
    rw = os.path.join(T, 'rw'); base_ = np.ones((180, 320, 4), np.float32); base_[..., :3] = .2; dot = np.zeros((180, 320, 4), np.float32); dot[100:120, 40:60] = (1, 0, 0, 1); old = m.words(dict(text='OLD', at=[.5, .2], height=.2), 320, 180)
    m.finish(rw, [('Background', base_), ('Figure', dot), ('Words', old)], m.over(m.over(base_, dot), old), True); q = dict(camera=dict(at=[0, -5, 2], look=[0, 0, 1]), words=dict(text='NEW', at=[.5, .75], height=.2)); json.dump(q, open(pf, 'w', encoding='utf-8'))
    ok(quiet('reword', pf, rw) == 0, '"reword" runs on a finished picture'); got = np.asarray(Image.open(os.path.join(rw, 'thumbnail.png')).convert('RGB'), np.float32) / 255
    ok(got[5:75].max() < .3 and got[100:165].max() > .9 and abs(got[110, 50, 0] - 1) < .02 and got[110, 50, 1] < .02, '"reword": old words gone, new words there, the figure layer kept'); ok([x[0] for x in Image.open(os.path.join(rw, 'thumbnail.psd')).layers] == ['Background', 'Figure', 'Words', 'Finished look'], '"reword" keeps the PSD layers')
    pic = dict(m.TYPES['overlook'][1](None), back=dict(picture='vista.png')); L = v.plan_variants(pic, 4, 1, T); ok(len({q['back']['zoom'] for _, q in L}) > 2 and all(os.path.isabs(q['back']['picture']) for _, q in L), 'a plan on a finished picture frames other parts of it')
    json.dump(m.TYPES['chase'][1](None), open(pf, 'w', encoding='utf-8')); vd = os.path.join(T, 'var'); ok(quiet('variants', pf, vd, '--n', '6', '--plans-only') == 0 and all(os.path.exists(os.path.join(vd, f'v{i}', 'plan.json')) for i in range(1, 7)), '"variants --plans-only" writes six plans')
    for i in range(1, 7): Image.new('RGB', (960, 540), (40 * i, 80, 120)).save(os.path.join(vd, f'v{i}', 'draft.jpg')); json.dump(dict(contrast=.2, warnings=['x'] if i == 2 else []), open(os.path.join(vd, f'v{i}', 'numbers.json'), 'w'))
    ok(quiet('variants', pf, vd, '--n', '6', '--sheet-only') == 0 and Image.open(os.path.join(vd, 'sheet.jpg')).size == (1076, 716), 'one contact sheet of all six'); ok(quiet('variants', pf, vd, '--n', '99') == 2, 'too many variants is refused')

    # game files: an own tiny game file with made-up models
    import zipfile, mc_assets as a_
    jf = os.path.join(T, 'tiny.jar')
    with zipfile.ZipFile(jf, 'w') as z:
        j = lambda p, d: z.writestr('assets/minecraft/' + p, json.dumps(d))
        faces = {k: dict(texture='#all', cullface=k) for k in a_.DIRS}
        j('models/block/cube_all.json', dict(elements=[{'from': [0, 0, 0], 'to': [16, 16, 16], 'faces': faces}])); j('models/block/rock.json', dict(parent='block/cube_all', textures=dict(all='minecraft:block/rock')))
        j('blockstates/rock.json', dict(variants={'': dict(model='minecraft:block/rock')}))
        j('models/block/half.json', dict(textures=dict(t=dict(sprite='block/rock')), elements=[{'from': [0, 0, 0], 'to': [16, 8, 8], 'faces': {'north': dict(texture='#t', rotation=90, tintindex=0), 'up': dict(texture='#t')}}]))
        j('blockstates/half.json', dict(variants={'facing=south': dict(model='block/half'), 'facing=west': dict(model='block/half', y=90), 'facing=north': dict(model='block/half', y=180)}))
        j('blockstates/post.json', dict(multipart=[dict(apply=dict(model='block/rock')), dict(when=dict(east='true'), apply=dict(model='block/half'))]))
        j('models/item/generated.json', dict(parent='builtin/generated')); j('models/item/stick.json', dict(parent='item/generated', textures=dict(layer0='item/stick'))); j('items/stick.json', dict(model=dict(type='minecraft:condition', on_false=dict(type='minecraft:model', model='item/stick'), on_true=dict(type='minecraft:model', model='item/stick'))))
        for t in ('block/rock', 'item/stick'): z.writestr(f'assets/minecraft/textures/{t}.png', b'x')
    G = a_.Game(jf); F = G.block('rock'); ok(len(F) == 6 and {f['texture'] for f in F} == {'block/rock'} and G.full('rock'), 'a cube model resolves through its parent: six faces, one texture, a whole cube')
    ok([p for p in F if p['cull'] == 'up'][0]['p'][0] == (0, 1, 0), 'the top face starts top left, in block units')
    h0 = G.block('half'); h1 = G.block('half', dict(facing='north')); ok(len(h0) == 2 and not G.full('half') and min(q[2] for f in h0 for q in f['p']) == 0 and max(q[2] for f in h1 for q in f['p']) == 1 and min(q[2] for f in h1 for q in f['p']) == .5, 'the block state turns the model')
    n0 = [f for f in h0 if abs(f['p'][0][2]) < 1e-6 and abs(f['p'][1][2]) < 1e-6][0]; ok(n0['t'][0] == (0, 1) and n0['tint'] is None, 'face rotation turns the texture places; no tint for a plain name')
    ok(len(G.block('post')) == 6 and len(G.block('post', dict(east='true'))) == 8, 'a many-part block adds parts for its state')
    ok(G.item('stick') == dict(layers=['item/stick']), 'an item with a condition resolves to its flat picture')
    ok(G.list('block') == ['half', 'post', 'rock'] and G.list('item') == ['stick'] and 'creeper' in G.list('mob'), 'lists come from the game file')
    for bad_ in (lambda: G.block('no_such'), lambda: G.item('no_such'), lambda: G.mob('dragon'), lambda: G.mob('zombie')):
        try: bad_(); ok(False, 'an unknown name is refused')
        except KeyError as e: ok('NOTFOUND' in e.args[0], 'an unknown name is refused: ' + e.args[0][:40])
    C = a_.structure(dict(parts=[dict(block='rock', at=[0, 0, 0], size=[3, 3, 3], hollow=True), dict(block='air', at=[1, 0, 1]), dict(block='half', at=[0, 0, 3], state=dict(facing='north'))])); ok(len(C) == 26 and C[(0, 0, 3)] == ('half', (('facing', 'north'),)) and (1, 0, 1) not in C, 'a structure plan: hollow box, a hole, a block with a state')
    try: a_.structure(dict(parts=[dict(block='rock', at=[0, 0, 0], size=[1.5, 1, 1])])); ok(False, 'whole numbers')
    except ValueError: ok(True, 'a structure size that is not a whole number is refused')
    ok(len(a_.check_models([dict(block='rock'), dict(item='stick'), dict(block='nope'), dict(thing=1)], G)) == 2, 'the models list of a plan is checked')
    PV = a_.preview(['rock', 'stick', 'creeper'], G); ok([sorted(x)[1 if 'block' in x else 0] for x in PV['front']['models']] and len(PV['front']['models']) == 3, 'a preview plan places one model per name')
    try: real = a_.Game(m.jar())
    except FileNotFoundError: real = None; print('skip checks on the real game file: none found')
    if real:
        for nm in ('grass_block', 'oak_stairs', 'lantern', 'glass_pane', 'water', 'quartz_block_side'): ok(len(real.block(nm)) >= 1, f'real game: {nm} has faces')
        ok(real.full('stone') and not real.full('oak_stairs') and not real.full('glass'), 'real game: what hides its neighbours'); ok(real.item('diamond_sword')['layers'], 'real game: diamond sword picture')
        for nm in a_.MOBS: ok(real.mob(nm), f'real game: texture for {nm}')

    # the finishing app: the parts that need no app
    import finish_app as fa
    s_ = fa.dodge_burn(320, 180, (.4, .5, .3, .4), .1, .15, os.path.join(T, 'db.png')); g_ = np.asarray(Image.open(s_).convert('L'), int); ok(g_[90, 128] > 128 > g_[2, 2], 'the dodge and burn layer is light at the subject, dark in the corner')
    first, more = fa.recipe('horror', os.path.join(T, 'a.psd'), s_); ok(first[0]['params']['importAs'] == 'compositionLayerSizes' and sum(c['command'] == 'layer.newAdjustment' for c in more) == 4 and not any('\\' in p for c in first for p in c['params']['paths']), 'the app is told to open the PSD with its layers and add four adjustment layers')
    ok(fa.find_app(os.path.join(T, 'a.png')) == os.path.join(T, 'a.png'), 'an app path given by hand is used')
    if fa.find_app():
        fd = os.path.join(T, 'fin'); m.finish(fd, L if False else [('Background', back), ('Figure', fig)], m.over(back, fig).astype(np.float32), True); R = fa.finish(fd, 'cold'); ok(R['psd_layers'] == ['Finished look', 'Figure', 'Background'] and os.path.exists(os.path.join(fd, 'thumbnail-app.psd')) and 0 < R['mean_change_0_255'] < 40, f'the app opened the PSD and changed it a little ({R["mean_change_0_255"]})')
    else: print('skip the run of the finishing app: not installed')

    # the game world
    P = g.plan(); ok(len({c['name'] for c in P['cameras']}) == len(P['cameras']) and P['export']['width'] == 2560 and P['export']['shaders'], 'the game plan asks for wide shader pictures')
    ok(all(not c.startswith('/') for c in P['setup']), 'game commands are written without the slash')
    big = 0
    for c in P['setup']:
        q = c.split()
        if q[0] == 'fill': v = [int(x.lstrip('~') or 0) for x in q[1:7]]; big = max(big, (abs(v[3] - v[0]) + 1) * (abs(v[4] - v[1]) + 1) * (abs(v[5] - v[2]) + 1))
    ok(0 < big <= 32768, f'every fill is within the game limit (largest {big})'); ok(g.plan() == P, 'the same world every time')
print(n, 'checks passed')
