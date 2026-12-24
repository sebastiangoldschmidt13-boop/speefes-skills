"""Internet Archive audio search. Anonymous works.

Search:   GET https://archive.org/advancedsearch.php?q=...&fl[]=identifier&...&output=json
Metadata: GET https://archive.org/metadata/{identifier}  (lists files with length and size)

The search endpoint does not return durations, so search results carry duration_s = None.
Many items are long programmes; `get()` picks one small audio file from the item.
"""
from __future__ import annotations

import re
import urllib.parse

from .. import common

NAME = "internet-archive"
SEARCH = "https://archive.org/advancedsearch.php"
META = "https://archive.org/metadata/"
AUDIO_FORMATS = ("wave", "wav", "flac", "ogg vorbis", "vbr mp3", "mp3", "128kbps mp3", "64kbps mp3")


def search(query, licence_filter=None, max_seconds=None, limit=20):
    q = f"({query}) AND mediatype:audio AND licenseurl:(*creativecommons.org*)"
    params = {"q": q, "fl[]": ["identifier", "title", "licenseurl", "creator"], "rows": max(1, int(limit)), "output": "json"}
    data = common.cached_json(common.build_url(SEARCH, params))
    out = []
    for d in data.get("response", {}).get("docs", []):
        ident = d["identifier"]
        creator = d.get("creator")
        if isinstance(creator, list):
            creator = ", ".join(creator)
        item = common.make_item(
            NAME, ident, d.get("title"), d.get("licenseurl"), None, creator,
            f"https://archive.org/details/{ident}", f"https://archive.org/download/{ident}",
        )
        if common.keep(item, licence_filter, max_seconds):
            out.append(item)
    return out[:limit]


def _seconds(v):
    if v is None:
        return None
    s = str(v)
    if ":" in s:
        total = 0.0
        for part in s.split(":"):
            total = total * 60 + float(part)
        return total
    try:
        return float(s)
    except ValueError:
        return None


def get(id_):
    """Resolve one item to a concrete file: the smallest audio file listed."""
    data = common.cached_json(META + urllib.parse.quote(id_))
    return item_from_metadata(id_, data)


def item_from_metadata(id_, data):
    md = data.get("metadata", {})
    files = [f for f in data.get("files", []) if str(f.get("format", "")).lower() in AUDIO_FORMATS]
    if not files:
        raise common.SfxError(f"internet-archive:{id_} lists no audio file")
    files.sort(key=lambda f: int(f.get("size") or 0) or 10 ** 12)
    f = files[0]
    creator = md.get("creator")
    if isinstance(creator, list):
        creator = ", ".join(creator)
    url = f"https://archive.org/download/{id_}/{urllib.parse.quote(f['name'])}"
    return common.make_item(
        NAME, id_, md.get("title") or f["name"], md.get("licenseurl"), _seconds(f.get("length")), creator,
        f"https://archive.org/details/{id_}", url, file_name=f["name"], size_bytes=int(f.get("size") or 0),
    )
