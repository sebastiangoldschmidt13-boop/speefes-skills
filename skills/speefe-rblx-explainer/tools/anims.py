"""What a real avatar can do: Roblox's own animations and emotes by name, and gestures of our own that live only in the open Studio (nothing is uploaded)."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import math

OWN = ('idle', 'walk', 'run', 'jump', 'fall', 'climb', 'sit')          # taken from the avatar's own animation pack, as in every game
EMOTES = dict(wave=507770239, point=507770453, laugh=507770818, cheer=507770677, dance=507771019, dance2=507776043, dance3=507777268, slash=522635514, lunge=522638767, hold=507768375,   # part of every avatar
    shrug=10714374484, salute=10714389988, tilt=10714338461, point2=10714395441, hello=10714359093, stadium=10714356920, applaud=10713966026, cower=4940563117, bored=10713992055, confused=4940561610, happy=10714352626, sad=10714392876,
    haha=10714350889, disagree=10714065135, agree=10713954623, godlike=10714347256, power=10714389396, hero=10714360164, highwave=10714362852, reveal=10714355069, celebrate=10714016223, sleep=10714360343)   # free emotes made by Roblox
ONCE = ('jump', 'fall', 'hero', 'reveal', 'power', 'slash', 'lunge')    # these end; everything else goes round

# Degrees at a joint: x+ lifts the arm forward, bends the elbow up, lowers nothing; y turns in (right arm +, left arm -); z opens (right +, left -). Neck x+ looks up, y+ turns to the avatar's left
def both(sh, el, **k): return dict(RightShoulder=sh, LeftShoulder=(sh[0], -sh[1], -sh[2]), RightElbow=el, LeftElbow=(el[0], -el[1], -el[2]), **k)
def G(*keys, loop=True): return dict(keys=keys, loop=loop)
GESTURES = dict(
    explain=G((0, both((24, -6, 14), (62, 0, 0), Neck=(2, 6, 0), Waist=(0, 4, 0))), (.42, dict(RightShoulder=(52, -14, 18), RightElbow=(72, 0, 0), LeftShoulder=(20, 8, -12), LeftElbow=(48, 0, 0), Neck=(-4, -4, 0), Waist=(-2, -5, 0))),
              (.86, dict(RightShoulder=(26, 4, 10), RightElbow=(80, 0, 0), LeftShoulder=(30, 10, -16), LeftElbow=(66, 0, 0), Neck=(3, 2, 0), Waist=(0, 2, 0))), (1.3, dict(RightShoulder=(18, -4, 12), RightElbow=(44, 0, 0), LeftShoulder=(56, 16, -20), LeftElbow=(70, 0, 0), Neck=(-3, 8, 0), Waist=(-2, 6, 0))),
              (1.75, both((34, -16, 24), (58, 0, 0), Neck=(-5, 0, 0), Waist=(-3, 0, 0))), (2.2, both((24, -6, 14), (62, 0, 0), Neck=(2, 6, 0), Waist=(0, 4, 0)))),
    talk=G((0, dict(RightShoulder=(20, 0, 8), RightElbow=(48, 0, 0), Neck=(1, 3, 0))), (.6, dict(RightShoulder=(38, -8, 12), RightElbow=(64, 0, 0), Neck=(-3, -4, 0))), (1.25, dict(RightShoulder=(24, 6, 6), RightElbow=(74, 0, 0), Neck=(2, 5, 0))), (1.9, dict(RightShoulder=(20, 0, 8), RightElbow=(48, 0, 0), Neck=(1, 3, 0)))),
    present=G((0, dict(LeftShoulder=(138, 0, -26), LeftElbow=(18, 0, 0), RightShoulder=(16, 0, 8), RightElbow=(40, 0, 0), Neck=(14, 16, 0))), (.7, dict(LeftShoulder=(146, 0, -20), LeftElbow=(26, 0, 0), RightShoulder=(24, 0, 10), RightElbow=(52, 0, 0), Neck=(16, 18, 0))), (1.5, dict(LeftShoulder=(138, 0, -26), LeftElbow=(18, 0, 0), RightShoulder=(16, 0, 8), RightElbow=(40, 0, 0), Neck=(14, 16, 0)))),
    lookup=G((0, dict(RightShoulder=(150, 0, 14), RightElbow=(14, 0, 0), Neck=(26, -10, 0), Waist=(6, 0, 0))), (.9, dict(RightShoulder=(156, 0, 10), RightElbow=(20, 0, 0), Neck=(30, -12, 0), Waist=(7, 0, 0))), (1.8, dict(RightShoulder=(150, 0, 14), RightElbow=(14, 0, 0), Neck=(26, -10, 0), Waist=(6, 0, 0)))),
    cross=G((0, both((50, 48, 0), (92, 0, 0), Neck=(0, 0, 0))), (1, both((52, 50, 0), (94, 0, 0), Neck=(-4, 6, 0))), (2, both((50, 48, 0), (92, 0, 0), Neck=(0, 0, 0)))),
    facepalm=G((0, dict(RightShoulder=(96, 34, 0), RightElbow=(112, 0, 0), Neck=(-18, 0, 0), Waist=(-8, 0, 0))), (.8, dict(RightShoulder=(98, 36, 0), RightElbow=(114, 0, 0), Neck=(-22, 12, 0), Waist=(-9, 0, 0))), (1.6, dict(RightShoulder=(96, 34, 0), RightElbow=(112, 0, 0), Neck=(-18, 0, 0), Waist=(-8, 0, 0)))),
    think=G((0, dict(RightShoulder=(56, 44, 0), RightElbow=(124, 0, 0), LeftShoulder=(36, -46, 0), LeftElbow=(82, 0, 0), Neck=(6, -10, 0))), (1.2, dict(RightShoulder=(58, 46, 0), RightElbow=(128, 0, 0), LeftShoulder=(36, -46, 0), LeftElbow=(82, 0, 0), Neck=(10, 12, 0))), (2.4, dict(RightShoulder=(56, 44, 0), RightElbow=(124, 0, 0), LeftShoulder=(36, -46, 0), LeftElbow=(82, 0, 0), Neck=(6, -10, 0)))),
    type=G(*((.11 * i, dict(RightShoulder=(34 + 5 * (i % 2), 14, 0), RightElbow=(58 - 7 * (i % 2), 0, 0), LeftShoulder=(39 - 5 * (i % 2), -14, 0), LeftElbow=(51 + 7 * (i % 2), 0, 0), Neck=(-14, 3 * (i % 3 - 1), 0))) for i in range(7))),
    shock=G((0, both((120, 0, 30), (40, 0, 0), Neck=(10, 0, 0), Waist=(8, 0, 0))), (.12, both((150, 0, 34), (30, 0, 0), Neck=(14, 0, 0), Waist=(12, 0, 0))), (.5, both((138, 0, 30), (50, 0, 0), Neck=(8, 0, 0), Waist=(8, 0, 0))), (1, both((142, 0, 30), (46, 0, 0), Neck=(9, 0, 0), Waist=(8, 0, 0)))),
    lookl=G((0, dict(Neck=(0, 70, 0))), (1, dict(Neck=(0, 70, 0)))), lookr=G((0, dict(Neck=(0, -70, 0))), (1, dict(Neck=(0, -70, 0)))),
    nope=G((0, dict(Neck=(0, -24, 0), RightShoulder=(70, 0, 0), RightElbow=(70, 0, 0))), (.22, dict(Neck=(0, 24, 0), RightShoulder=(70, -24, 0), RightElbow=(70, 0, 0))), (.44, dict(Neck=(0, -24, 0), RightShoulder=(70, 0, 0), RightElbow=(70, 0, 0)))))

# the words of a plan -> what a real avatar does
DO = dict(idle=None, sway=None, talk='talk', explain='explain', present='present', lookup='lookup', cross='cross', facepalm='facepalm', think='think', type='type', shock='shock', nope='nope', wave='hello', point='point2', cheer='cheer', dance='dance', sit='sit', hold='hold', punch='lunge', laugh='haha', clap='applaud', float='godlike', spin='idle', oof='cower')


def name(do): return DO.get(do, do if do in EMOTES or do in GESTURES else None)
def known(do): return do in DO or do in EMOTES or do in GESTURES
def tracks(names):
    """What Studio has to load: own animation, emote number or keyframes of a gesture."""
    o = []
    for n in sorted({'idle', 'walk', 'run', 'jump', 'fall'} | {n for n in names if n}):
        if n in GESTURES: g = GESTURES[n]; o.append(dict(name=n, keys=[dict(t=round(t, 3), at={j: [round(math.radians(v), 4) for v in a] for j, a in q.items()}) for t, q in g['keys']], loop=g['loop'], top=True))
        else: o.append(dict(name=n, own=n in OWN, id=str(EMOTES.get(n, 0)), loop=n not in ONCE, top=False))
    return o


class Mix:
    """Blends the animations of one avatar over time: idle below, walking by the real speed, the emote or gesture on top."""
    FADE = 11.
    def __init__(s): s.w, s.t, s.p = {'idle': 1.}, {}, None
    def step(s, dt, do, speed, vy):
        base = 'jump' if vy is not None and vy > 0 else 'fall' if vy is not None else 'run' if speed > 11 else 'walk' if speed > .5 else 'idle'; top = name(do) if base == 'idle' or name(do) in GESTURES else None
        if top in EMOTES or top in OWN: base = top if base == 'idle' else base; top = None
        on = {base, top} - {None}; k = 1 - math.exp(-dt * s.FADE)
        for n in on: s.w.get(n, 0) < .02 and s.t.update({n: 0.}); s.w.setdefault(n, 0.)
        for n in list(s.w):
            s.w[n] += ((n in on) - s.w[n]) * (k if n not in ('jump', 'fall') else min(1, k * 2.2)); s.t[n] = s.t.get(n, 0.) + dt * (speed / 16 if n == 'run' else speed / 8 if n == 'walk' else 1)
            if s.w[n] < .004 and n not in on: del s.w[n]
        z = sum(w for n, w in s.w.items() if n not in GESTURES)      # the whole body always belongs to something: in the middle of a change nobody falls back to the stiff rest pose
        return [[n, round(s.t[n], 4), round(w if n in GESTURES else w / z, 4)] for n, w in s.w.items()]
