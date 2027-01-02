"""Compare the game's log with the calculation, tick by tick.

  python read_log.py SCENES/<name>/log.json <name>.shots.json [--quiet]
Exit 0: every arrow was logged every tick and came to rest. Exit 1: not so (absent, skipped ticks, still flying).
A miss larger than 0 is a result, not an error.
miss = the larger of: the farthest any logged position is from the drawn line, and the distance between the two resting places.
"""
import json
import math
import sys

import physics


def rows_of(entity, origin):
    i = [entity['columns'].index(c) for c in ('t', 'x', 'y', 'z')]
    return [(int(r[i[0]]), tuple(r[i[k + 1]] - origin[k] for k in range(3))) for r in entity['rows']]


def compare(log, shots, say=lambda *_: None):
    arrows = {k: rows_of(v, log['origin']) for k, v in log.get('entities', {}).items() if v['type'].endswith('arrow')}
    out, problems, used = [], [], set()
    if not arrows:
        problems.append('no arrow in the log: the summon failed (no arrow#1.appear event) or "watch" did not log it')
    for s in shots['rounds']:
        found = [k for k, r in arrows.items() if k not in used and r and abs(r[0][0] - s['t_launch']) <= 3
                 and math.dist(r[0][1], s['launch']) < 4]
        if not found:
            problems.append(f"{s['name']}: no arrow appeared at tick {s['t_launch']}")
            continue
        name = found[0]
        used.add(name)
        rows, pred = arrows[name], s['points']
        ticks = [t for t, _ in rows]
        skipped = sum(b - a - 1 for a, b in zip(ticks, ticks[1:]))
        if skipped:
            problems.append(f"{s['name']}: {skipped} ticks missing between rows")
        real = [p for _, p in rows]
        rest = real[-1]
        landed = next(i for i in range(len(real)) if all(math.dist(q, rest) < 0.002 for q in real[i:]))
        if len(real) - landed < 10:
            problems.append(f"{s['name']}: the arrow was not at rest in the last 10 rows")

        def err(off):
            d = [math.dist(real[k], pred[k + off]) for k in range(landed + 1) if 0 <= k + off < len(pred)]
            return max(d) if d else float('inf')
        off = min((0, 1, -1), key=err)
        line = max(physics.distance_to_line(q, pred) for q in real)
        land = math.dist(rest, pred[-1])
        say(f"\n{s['name']} ({name}): row 0 at tick {ticks[0]}, row offset {off}, calculated {len(pred) - 1} ticks, logged {landed + off}")
        say('  tick    calculated x y            logged x y               apart')
        for k in range(landed + 1):
            if 0 <= k + off < len(pred):
                p, q = pred[k + off], real[k]
                say(f"  {k + off:4}  {p[0]:9.3f} {p[1]:8.3f}      {q[0]:9.3f} {q[1]:8.3f}      {math.dist(p, q):.3f}")
        say(f"  lands: calculated x={pred[-1][0]:.3f} y={pred[-1][1]:.3f} z={pred[-1][2]:.3f}; logged x={rest[0]:.3f} y={rest[1]:.3f} z={rest[2]:.3f}")
        say(f"  off the line {line:.3f}, landing apart {land:.3f}, miss {max(line, land):.3f} blocks")
        out.append({'name': s['name'], 'miss': max(line, land), 'line': line, 'land': land, 'rest': rest, 'offset': off,
                    'ticks': landed + off, 'tick_error': err(off)})
    return out, problems


def load(path):
    with open(path, encoding='utf-8') as f:
        return json.load(f)


if __name__ == '__main__':
    quiet = '--quiet' in sys.argv
    res, problems = compare(load(sys.argv[1]), load(sys.argv[2]), (lambda *_: None) if quiet else print)
    print()
    for r in res:
        print(f"{r['name']}: miss {r['miss']:.3f} blocks, {r['ticks']} ticks, row offset {r['offset']}")
    for p in problems:
        print('PROBLEM', p)
    sys.exit(1 if problems else 0)
