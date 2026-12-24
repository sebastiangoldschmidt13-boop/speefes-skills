"""Freesound search. Needs an API token in the environment variable FREESOUND_TOKEN.

Anonymous requests are refused with HTTP 401, so without a token this provider reports
"disabled: no token" and the other providers keep working. The token is sent as an
Authorization header, never written to a file, a URL, the cache or a note.

GET https://freesound.org/apiv2/search/text/?query=...&filter=license:(...)&fields=...
The preview MP3 (previews.preview-hq-mp3) downloads without OAuth; the original file needs OAuth2.
"""
from __future__ import annotations

import os

from .. import common

NAME = "freesound"
BASE = "https://freesound.org/apiv2/"
FIELDS = "id,name,license,duration,username,url,previews"
LICENCE_NAMES = {"cc0": '"Creative Commons 0"', "by": '"Attribution"'}  # Freesound has no share-alike filter value


def token():
    return os.environ.get("FREESOUND_TOKEN", "").strip()


def _headers():
    return {"Authorization": f"Token {token()}"}


def _item(r: dict) -> dict:
    prev = r.get("previews") or {}
    return common.make_item(
        NAME, r.get("id"), r.get("name"), r.get("license"), r.get("duration"),
        r.get("username"), r.get("url"), prev.get("preview-hq-mp3") or prev.get("preview-lq-mp3"),
        note="preview MP3; the original needs OAuth2",
    )


def search(query, licence_filter=None, max_seconds=None, limit=20):
    if not token():
        raise common.ProviderDisabled("no token")
    wanted = [LICENCE_NAMES[x] for x in (licence_filter or common.KNOWN_LICENCES) if x in LICENCE_NAMES]
    if not wanted:
        return []
    flt = f"license:({' OR '.join(wanted)})"
    if max_seconds is not None:
        flt += f" duration:[0 TO {float(max_seconds)}]"
    params = {"query": query, "filter": flt, "fields": FIELDS, "page_size": max(1, min(int(limit), 150))}
    data = common.cached_json(common.build_url(BASE + "search/text/", params), headers=_headers())
    items = [_item(r) for r in data.get("results", [])]
    return [i for i in items if common.keep(i, licence_filter, max_seconds)][:limit]


def get(id_):
    if not token():
        raise common.ProviderDisabled("no token")
    data = common.cached_json(common.build_url(f"{BASE}sounds/{id_}/", {"fields": FIELDS}), headers=_headers())
    return _item(data)
