"""Plan and check a short-video script: hook, beats, words, transitions, colour, audio, ending.

Commands: beats --bpm N --seconds S [--pickup B]   bar times to cut on
          new out.json --title T --seconds S [--bpm N] [--style S]   a script skeleton on the beat grid
          check script.json                         the rules below
          table script.json                         the shot table as Markdown
Exit code 0: no FAIL. 1: a FAIL. 2: the input could not be read.
Each finding names its basis: study, platform or house. House values are our own starting points, not facts.
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, json, re, sys
KINDS = ('cut', 'match', 'zoom-through', 'whip', 'iris', 'wipe', 'scale-break', 'flash', 'morph', 'hold')
SAFE = (120, 288, 888, 1248)   # x0 y0 x1 y1 at 1080x1920: overlap of the YouTube, Meta and TikTok ad safe zones
MUSIC = ('platform_library', 'owner_licensed', 'original', 'ai_generated', 'none')

def bars(bpm, seconds, pickup=0, beats=4):
    b = 60/bpm; out = []; t = pickup*b
    while t < seconds-1e-6: out.append(round(t, 3)); t += beats*b
    return out
def words(s): return len(re.findall(r"[^\W_]+(?:['’][^\W_]+)*", s))

def check(d):
    out = []; add = lambda lv, w, m, basis: out.append((lv, w, m, basis))
    L = d.get('seconds', 0); sh = d.get('shots', [])
    if not L or not sh: add('FAIL', 'script', 'needs seconds and at least one shot', 'house'); return out
    idea = d.get('idea', {})
    for k, why in (('one_line', 'the story in one sentence'), ('feeling', 'what the viewer should feel'), ('twist', 'what they do not expect'), ('send_reason', 'why somebody would send it to a friend')):
        if not idea.get(k): add('FAIL' if k == 'one_line' else 'WARN', 'idea', f'missing {k}: {why}', 'house')
    t = 0
    for i, s in enumerate(sh):
        w = s.get('id', f'shot {i+1}')
        if abs(s['start']-t) > .06: add('FAIL', w, f"starts at {s['start']} but the shot before ends at {t:.2f}", 'house')
        t = s['end']
        if s['end'] <= s['start']: add('FAIL', w, 'ends before it starts', 'house')
        if not s.get('picture'): add('FAIL', w, 'no picture described', 'house')
        if i and s.get('transition', {}).get('kind') not in KINDS: add('FAIL', w, 'transition kind must be one of '+', '.join(KINDS), 'house')
        tr = s.get('transition', {})
        if i and tr.get('kind') not in (None, 'cut', 'hold') and not tr.get('why'): add('WARN', w, 'a designed transition needs a why: the motion, shape or colour that carries over', 'study: cuts on matching motion are missed more often (Smith and Henderson 2008)')
        if i and not tr.get('colour'): add('WARN', w, 'say which colour carries across the cut', 'study: colour helps the eye re-find its target after a cut (Valuch and Ansorge 2015)')
        for c in s.get('text', []):
            n = words(c['words']); have = c['end']-c['start']
            if have+.01 < n/3: add('FAIL', w, f"\"{c['words']}\" is up {have:.1f} s, needs {n/3:.1f} s ({n} words at 3 a second)", 'house, below the 238 words a minute silent reading average (Brysbaert 2019)')
            if n > 7: add('WARN', w, f'{n} words on one card, keep it to 7', 'house')
            b = c.get('box')
            if b and not (SAFE[0] <= b[0] and SAFE[1] <= b[1] and b[2] <= SAFE[2] and b[3] <= SAFE[3]): add('WARN', w, f'text box {b} leaves the safe area {list(SAFE)}', 'platform (ad safe zones, no organic spec found)')
    if abs(t-L) > .06: add('FAIL', 'script', f'shots end at {t:.2f}, the video is {L} s', 'house')
    first = [c for s in sh for c in s.get('text', []) if c['start'] <= .1]
    if not first and not d.get('speech_first'): add('WARN', 'hook', 'no words in the first frame', 'study: overlays on music Reels go with better 3 s retention (Emplifi 2026, correlational)')
    if len(sh) > 1 and sh[1]['start'] > 3: add('WARN', 'hook', f"nothing new until {sh[1]['start']} s. Change the picture before 3 s", 'platform: Instagram predicts whether a viewer leaves before 3 s')
    if not d.get('hook', {}).get('question'): add('FAIL', 'hook', 'write the open question the first 3 s put in the viewer\'s head', 'house')
    pay = [s for s in sh if s.get('payoff')]
    if not pay: add('FAIL', 'payoff', 'no shot has payoff: true', 'house')
    elif not .4*L <= pay[0]['start'] <= .9*L: add('WARN', 'payoff', f"lands at {pay[0]['start']} s, expected between 40% and 90%", 'house')
    a = d.get('audio', {}); m = a.get('music', {})
    if m.get('source') not in MUSIC: add('FAIL', 'audio', 'music source must be one of '+', '.join(MUSIC), 'platform licences')
    if m.get('source') == 'owner_licensed' and not m.get('licence'): add('FAIL', 'audio', 'an owner-licensed track needs its licence named', 'platform licences')
    if m.get('source') == 'platform_library' and a.get('commercial'): add('FAIL', 'audio', 'the normal music library is for personal, non-commercial use. Use Sound Collection or the Commercial Music Library', 'platform (Instagram Help, TikTok 2025)')
    if a.get('words_from') not in ('original', 'licensed', 'none'): add('FAIL', 'audio', 'words_from must be original, licensed or none. Song lyrics on screen need a licence', 'rights')
    if a.get('bpm'):
        g = bars(a['bpm'], L, a.get('pickup', 0)); half = sorted(g+[x+120/a['bpm'] for x in g]); cuts = [s['start'] for s in sh[1:]]
        on = sum(min(abs(c-x) for x in half) <= .05 for c in cuts)
        if cuts and on/len(cuts) < .7: add('WARN', 'audio', f'{on} of {len(cuts)} cuts sit on beat 1 or 3', 'study: cuts on accented beats rated more pleasant (Lin 2022, small effect)')
    hits = [h for s in sh for h in s.get('hits', [])]
    if not hits: add('WARN', 'audio', 'no sound effect is tied to a picture event', 'house')
    e = d.get('ending', {})
    if not e.get('ask'): add('WARN', 'ending', 'no ask: one easy question to answer, or a reason to send it', 'platform (ads): repeat the call to action and end on it')
    if not e.get('loop'): add('WARN', 'ending', 'say how the last frame meets the first. A bonus, not a promise, at 30 s', 'study: loop effect fades with length (Emplifi 2026)')
    if d.get('flashes_per_second', 0) > 3: add('FAIL', 'safety', 'more than 3 flashes in a second', 'standard: WCAG 2.3.1')
    if not d.get('colour', {}).get('arc'): add('WARN', 'colour', 'no colour arc from first scene to payoff. Run motion-colour check', 'practice: colour scripts')
    return out

def new(title, L, bpm=None, style='pixel-lyric-video', pickup=0):
    g = bars(bpm, L, pickup) if bpm else [round(L*x, 2) for x in (0, .08, .2, .35, .5, .65, .8, .9)]
    if g[0] > 0: g = [0]+g
    if bpm and len(g) > 12: g = g[:1]+g[1::2]
    e = g[1:]+[L]; n = len(g); pay = max(1, round(n*.6)); job = lambda i: 'HOOK' if i == 0 else 'PAYOFF' if i == pay else 'ENDING' if i == n-1 else 'BUILD' if i < pay else 'RISE'
    return {'title': title, 'seconds': L, 'style': style, 'idea': {'one_line': '', 'feeling': '', 'twist': '', 'send_reason': ''}, 'hook': {'question': ''},
            'colour': {'arc': '', 'palette': []}, 'audio': {'bpm': bpm, 'pickup': pickup, 'music': {'track': '', 'source': ''}, 'words_from': 'original', 'commercial': False},
            'shots': [{'id': f'S{i+1:02}', 'job': job(i), 'start': a, 'end': b, 'picture': '', 'motion': '', 'text': [], 'transition': {'kind': 'cut', 'why': '', 'colour': ''}, 'hits': [], **({'payoff': True} if i == pay else {})} for i, (a, b) in enumerate(zip(g, e))],
            'ending': {'ask': '', 'loop': ''}, 'flashes_per_second': 0}
def table(d):
    r = ['| Time | Picture | Words | Into this shot | Sound |', '|---|---|---|---|---|']
    for s in d['shots']:
        t = s.get('transition', {}); r.append(f"| {s['start']:.2f} to {s['end']:.2f} | {s['picture']} | {' / '.join(c['words'] for c in s.get('text', []))} | {t.get('kind', 'start')}{': '+t['why'] if t.get('why') else ''} | {', '.join(h['sound'] for h in s.get('hits', []))} |")
    return '\n'.join(r)

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); q = p.add_subparsers(dest='c', required=True)
    b = q.add_parser('beats'); b.add_argument('--bpm', type=float, required=True); b.add_argument('--seconds', type=float, default=30); b.add_argument('--pickup', type=float, default=0)
    n = q.add_parser('new'); n.add_argument('out'); n.add_argument('--title', required=True); n.add_argument('--seconds', type=float, default=30); n.add_argument('--bpm', type=float); n.add_argument('--pickup', type=float, default=0); n.add_argument('--style', default='pixel-lyric-video')
    for c in ('check', 'table'): q.add_parser(c).add_argument('file')
    a = p.parse_args(argv)
    try:
        if a.c == 'beats': print(' '.join(map(str, bars(a.bpm, a.seconds, a.pickup)))); return 0
        if a.c == 'new':
            with open(a.out, 'x', encoding='utf-8') as f: json.dump(new(a.title, a.seconds, a.bpm, a.style, a.pickup), f, indent=1, ensure_ascii=False)
            print('wrote', a.out); return 0
        d = json.load(open(a.file, encoding='utf-8'))
        if a.c == 'table': print(table(d)); return 0
        r = check(d); [print(f'{x[0]} | {x[1]} | {x[2]} | basis: {x[3]}') for x in r]; f = sum(x[0] == 'FAIL' for x in r); print(f'{f} FAIL, {len(r)-f} WARN'); return int(f > 0)
    except (OSError, ValueError, KeyError, TypeError) as e: print('cannot read or write:', repr(e), file=sys.stderr); return 2
if __name__ == '__main__': sys.exit(main())
