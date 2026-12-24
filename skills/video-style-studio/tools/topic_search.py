"""Has somebody told this already? Asks YouTube for an idea in several wordings and lists the Shorts that come back, biggest first.

  python topic_search.py "minecraft slime sneak" "minecraft fall on slime block" [--each 12] [--all]
  python topic_search.py --words URL [URL ...]       what a Short says, from its captions, to see if it tells your fact

Reads public pages through yt-dlp (`pip install yt-dlp`). No account, no key, no video is downloaded. Read other Shorts to avoid them, never to copy them."""
# Copyright (c) 2026 Speefe. All rights reserved. No changes, no sharing: see LICENSE.
import argparse, json, re, sys, urllib.request

short = lambda e: (e.get('duration') or 999) <= 180
def big(n): return '?' if n is None else f'{n / 1e6:.1f}M' if n >= 1e6 else f'{n / 1e3:.0f}K' if n >= 1e3 else str(n)
def rank(E, every=False):
    """One row a video, its wordings counted, the most watched first."""
    o = {}
    for q, e in E:
        if not e or not e.get('id') or not (every or short(e)): continue
        r = o.setdefault(e['id'], {'title': e.get('title') or '', 'views': e.get('view_count'), 'sec': e.get('duration'), 'by': e.get('channel') or e.get('uploader') or '?', 'found': set()}); r['found'].add(q)
    return sorted(o.items(), key=lambda x: -(x[1]['views'] or 0))
def plain(track):
    """Words of a json3 caption track."""
    return re.sub(r'\s+', ' ', ''.join(s.get('utf8', '') for e in track.get('events', []) for s in e.get('segs', []))).strip()

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); p.add_argument('what', nargs='+'); p.add_argument('--each', type=int, default=12); p.add_argument('--all', action='store_true', help='long videos too'); p.add_argument('--words', action='store_true'); a = p.parse_args(argv)
    try: import yt_dlp
    except ImportError: print('ERROR yt-dlp is missing: python -m pip install yt-dlp'); return 2
    opt = {'quiet': True, 'no_warnings': True, 'skip_download': True, 'extract_flat': 'in_playlist', 'compat_opts': {'no-certifi'}}; bad = 0   # the system's own certificates: virus scanners sign with those
    if a.words:
        for u in a.what:
            try:
                with yt_dlp.YoutubeDL({**opt, 'extract_flat': False}) as y: i = y.extract_info(u, download=False)
                T = {**(i.get('automatic_captions') or {}), **(i.get('subtitles') or {})}; k = next((k for k in (i.get('language'), 'en-orig', 'en', 'de') if k in T), next(iter(T), None)); t = next((x for x in T.get(k, []) if x.get('ext') == 'json3'), None)
                print(f"{big(i.get('view_count'))} views, {i.get('duration')} s: {i.get('title')}\n   " + (plain(json.loads(urllib.request.urlopen(t['url'], timeout=20).read())) if t else 'no captions'))
            except Exception as e: print('ERROR', u, str(e)[:160]); bad = 2
        return bad
    E = []
    for q in a.what:
        try:
            with yt_dlp.YoutubeDL(opt) as y: E += [(q, e) for e in y.extract_info(f'ytsearch{a.each}:{q} shorts', download=False).get('entries', [])]
        except Exception as e: print('ERROR', q, str(e)[:160]); bad = 2
    R = rank(E, a.all)
    for i, r in R: print(f"{big(r['views']):>6} | {r['sec'] or 0:4.0f} s | {len(r['found'])}x | {r['title'][:70]} | {r['by']} | https://youtu.be/{i}")
    print(f'{len(R)} found. Titles are not topics: read the words of the big ones with --words'); return bad

if __name__ == '__main__': sys.exit(main())
