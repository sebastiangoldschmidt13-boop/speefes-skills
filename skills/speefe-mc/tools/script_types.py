"""Which kind of script next, a skeleton for it, and a check of the finished script. Types: references/script-types.json.
  script_types.py list                         the types in one line each
  script_types.py show TYPE                    beats, sentence shapes, picture, devices, sound
  script_types.py pick [DAILY_FOLDER] [N]      the N best types for now: weight, own numbers, not one of the last three films
  script_types.py new TYPE CUT.json            a cut file with one empty line per beat and the job of each line beside it
  script_types.py check CUT.json               FAIL and WARN for the script as a story (facts and words: voice_cut.py text)
"""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import json, os, re, sys
H = os.path.dirname(os.path.abspath(__file__)); T = json.load(open(os.path.join(H, '..', 'references', 'script-types.json'), encoding='utf-8'))['types']
TURN = r"\b(but|however|until|instead|except|turns out|problem|still|then i|only)\b"
words = lambda s: re.findall(r"[A-Za-z0-9']+", s)


def history(folder):
    """Types of the films that are booked, oldest first, and the watched share of each when it was read."""
    def load(n):
        p = os.path.join(folder, n); return json.load(open(p, encoding='utf-8')) if os.path.exists(p) else []
    top = {t.get('film'): t for t in load('topics.json') if t.get('film')}; seen = {}
    for p in sorted(load('posts.json'), key=lambda p: (p['date'], p['time'])):
        f = p['film']; k = top.get(f, {}).get('type')
        if f not in seen: seen[f] = dict(film=f, type=k, watched=[], views=0)
        for q in p.get('numbers', [])[-1:]: seen[f]['views'] += q.get('views') or 0; q.get('watched') and seen[f]['watched'].append(q['watched'])
    return list(seen.values()), [t for t in load('topics.json') if t.get('state') == 'idea']


def pick(folder=None, n=3):
    L, ideas = history(folder) if folder else ([], []); last = [x['type'] for x in L if x['type']][-3:]; own = {}; o = []
    for x in L: x['type'] and x['watched'] and own.setdefault(x['type'], []).append(sum(x['watched']) / len(x['watched']))
    mid = sorted(v for q in own.values() for v in q); mid = mid[len(mid) // 2] if mid else 0
    for k, t in T.items():
        s = float(t['weight']); why = [f'weight {t["weight"]}']; mine = [i['topic'] for i in ideas if i.get('type') == k]
        if k in last: s -= 6 - 1.5 * (last[::-1].index(k)); why.append('was used ' + ('last' if last[-1] == k else 'just now'))
        if len(own.get(k, [])) >= 3: d = max(-2, min(2, (sum(own[k]) / len(own[k]) - mid) / 5)); s += d; why.append(f'own numbers {d:+.1f}')       # one or two films prove nothing
        if k not in [x['type'] for x in L]: s += 1; why.append('never tried by us')
        if any(i.get('wish') for i in ideas if i.get('type') == k): s += 2; why.append('a viewer asked for it')
        if k == 'viewer-asks' and not any(i.get('wish') for i in ideas): s -= 9; why.append('no real comment waits')
        if folder and not mine and k != 'viewer-asks': s -= 1; why.append('no idea on the list yet')
        o.append((s, k, why, mine))
    return sorted(o, key=lambda x: -x[0])[:n]


def skeleton(k):
    t = T[k]; mid = sum(t['words']) // 2; n = 0; L = []
    for i, (name, share, job) in enumerate(t['beats']): L.append({'say': '', 'feel': 'hype' if i == 0 else 'normal', '_beat': name, '_job': job, '_words': round(mid * share / 100)})
    return {'game': 'minecraft', 'type': k, 'sound_design': True, 'auto_sounds': False, 'scenes': 'scenes', 'voice': 'voice', 'music': {'on': False}, 'facts': {}, 'lines': L, 'shots': [], 'graphics': [], 'sounds': [], '_shapes': t['shape'], '_picture': t['picture'], '_devices': t['devices'], '_careful': t.get('careful', '')}


NUMS = dict(zip('one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety'.split(), [*range(1, 21), 30, 40, 50, 60, 70, 80, 90]))
def climb(S):
    """Longest row of lines whose first number grows (digits or words)."""
    v = []
    for s in S:
        w = re.findall(r'\d+|[a-z]+', s.lower()); n = 0
        for i, x in enumerate(w):
            if x.isdigit(): n = int(x); break
            if x in NUMS:
                n = NUMS[x]; q = w[i + 1:i + 3]
                if q and n >= 20 and NUMS.get(q[0], 0) in range(1, 10): n += NUMS[q[0]]; q = q[1:]
                if q and q[0] == 'hundred': n *= 100
                break
        if n: v.append(n)
    best = []
    for i, x in enumerate(v): best.append(1 + max([best[j] for j in range(i) if v[j] < x], default=0))
    return max(best, default=0)


def check(P):
    o = []; add = lambda *a: o.append(a); k = P.get('type')
    if k not in T: return [('FAIL', 'type', 'name one: ' + ', '.join(T))]
    t = T[k]; S = [l['say'].strip() for l in P.get('lines', []) if not l.get('ask')]; W = [words(s) for s in S]; n = sum(map(len, W))
    if not n or not all(S): return [('FAIL', 'lines', 'there is an empty line')]
    lo, hi = t['words']
    if n < lo * .8 or n > hi * 1.2: add('FAIL', 'length', f'{n} words, a {k} needs {lo} to {hi}')
    elif not lo <= n <= hi: add('WARN', 'length', f'{n} words, better {lo} to {hi}')
    if len(W[0]) > 14: add('FAIL', 'hook', f'{len(W[0])} words in the first line, 14 at most')
    if re.match(r"(did you know|have you ever|here is|here's|let me|in minecraft|minecraft has|this is how)\b", S[0].lower()): add('FAIL', 'hook', 'starts like a thousand others. Begin with what happened or what is at stake')
    if t['turn']:
        c = 0; at = None
        for i, s in enumerate(S):
            m = re.search(TURN, s.lower()) if i else None
            if m: at = (c + len(words(s[:m.start()]))) / n; break
            c += len(W[i])
        if at is None: add('FAIL', 'turn', 'nothing goes wrong. This type lives from a "but"')
        elif at > .5: add('WARN', 'turn', f'comes at {at:.0%} of the script. In the studied videos it came at 14 to 37 %')
    if t['steps']:
        lv = [g for g in P.get('graphics', []) if g.get('kind') == 'level']; steps = max(len(lv), sum(bool(re.search(r"\b(first|second|third|next|then|now|level|step|add|again|bigger|times)\b", s.lower())) for s in S))
        steps = max(steps, climb(S))  # one, eight, sixty four, two hundred is a ladder too
        if steps < t['steps']: add('FAIL', 'ladder', f'{steps} steps found, {t["steps"]} wanted: small, bigger, absurd')
    e = S[-1]; q = e.endswith('?') or (len(S) > 1 and S[-2].endswith('?'))
    if t['ending'] in ('question', 'choice') and not q: add('FAIL', 'ending', 'ends with a question that has a real answer. Such endings had about twice the comments per view in the study')
    if t['ending'] == 'choice' and q and not re.search(r'\b(or|which|versus)\b', (S[-2] + ' ' + e).lower() if len(S) > 1 else e.lower()): add('FAIL', 'ending', 'the last question must name two things with the word "or" between them, like: Twelve golems or twenty?')
    if t['ending'] == 'top' and e.endswith('?'): add('WARN', 'ending', 'ends on the biggest picture, not on a question')
    if re.search(r'what do you (guys )?think|let me know|comment (below|what)|subscribe|like and', ' '.join(S[-2:]).lower()): add('FAIL', 'ending', 'an empty call. Ask about the thing itself')
    long = [i + 1 for i, w in enumerate(W) if len(w) > 14]
    if long: add('WARN', 'lines', 'over 14 words: ' + ', '.join(map(str, long)))
    same = [i + 2 for i, (a, b) in enumerate(zip(W, W[1:])) if a[0].lower() == b[0].lower()]
    if len(same) > 1: add('WARN', 'lines', 'start like the line before: ' + ', '.join(map(str, same)))
    flat = sum(bool(re.search(r"\b(i|my|me|you|your|we)\b", s.lower())) for s in S)
    if flat < len(S) * .3: add('WARN', 'voice', 'almost nobody is in this script. Somebody has to want, lose or do something')
    if P.get('graphics') is not None and P.get('shots'):
        kinds = {g['kind'] for g in P['graphics']} - {'text', 'flash'}
        if not kinds and not any(set(s) & {'split', 'freeze', 'spot', 'gray', 'impact', 'dim'} for s in P['shots']): add('WARN', 'devices', 'nothing on screen explains. This type uses: ' + '; '.join(t['devices']))
    return o or [('ok', k, f'{n} words, {len(S)} lines')]


def main(a):
    c = a[0] if a else ''
    if c == 'list': [print(f'{k:<17}{t["in_a_line"]}') for k, t in T.items()]
    elif c == 'show':
        t = T[a[1]]; print(t['in_a_line'], f"\n{t['words'][0]} to {t['words'][1]} words, ending: {t['ending']}"); [print(f'  {n:<14}{s:>3} %  {j}') for n, s, j in t['beats']]; print('shapes:', ' / '.join(t['shape'])); [print(f'{x}: {t[x] if isinstance(t[x], str) else "; ".join(t[x])}') for x in ('picture', 'devices', 'sound', 'careful') if t.get(x)]
    elif c == 'pick':
        for s, k, why, mine in pick(a[1] if len(a) > 1 else None, int(a[2]) if len(a) > 2 else 3): print(f'{k:<17}{s:4.1f}  {", ".join(why)}'); [print('      idea:', i) for i in mine[:3]]
    elif c == 'new':
        if os.path.exists(a[2]): print('ERROR', a[2], 'is there already'); return 2
        json.dump(skeleton(a[1]), open(a[2], 'w', encoding='utf-8'), indent=1, ensure_ascii=False); print(a[2])
    elif c == 'check': r = check(json.load(open(a[1], encoding='utf-8'))); [print(*x, sep=' | ') for x in r]; return int(any(x[0] == 'FAIL' for x in r))
    else: print(__doc__); return 2
    return 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    try: sys.exit(main(sys.argv[1:]))
    except (KeyError, IndexError, OSError, ValueError) as e: print('ERROR', type(e).__name__, e); sys.exit(2)
