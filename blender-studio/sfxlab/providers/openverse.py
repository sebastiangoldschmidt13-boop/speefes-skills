"""Openverse audio search. Anonymous works (100 requests a minute, 1000 a day).

Endpoint: GET https://api.openverse.org/v1/audio/?q=...&license=cc0,by,by-sa&page_size=N
Durations come back in milliseconds. Many hits are Freesound files; their `url` is a preview MP3.
"""
from __future__ import annotations

from .. import common

NAME = "openverse"
BASE = "https://api.openverse.org/v1/audio/"


def _item(r: dict) -> dict:
    lic = r.get("license") or ""
    if lic == "cc0" or lic == "pdm":
        raw = lic
    else:
        raw = f"{lic}-{r.get('license_version') or ''}".strip("-") if lic else ""
        if r.get("license_url"):
            raw = r["license_url"]
    dur = r.get("duration")
    return common.make_item(
        NAME, r.get("id"), r.get("title"), raw,
        None if dur in (None, 0) else dur / 1000.0,
        r.get("creator"), r.get("foreign_landing_url") or r.get("detail_url"), r.get("url"),
        source=r.get("source") or "", attribution=r.get("attribution") or "",
    )


def search(query, licence_filter=None, max_seconds=None, limit=20):
    lic = ",".join(x for x in (licence_filter or common.KNOWN_LICENCES) if x in common.KNOWN_LICENCES)
    params = {"q": query, "page_size": max(1, min(int(limit), 20))}
    if lic:
        params["license"] = lic
    data = common.cached_json(common.build_url(BASE, params))
    items = [_item(r) for r in data.get("results", [])]
    return [i for i in items if common.keep(i, licence_filter, max_seconds)][:limit]


def get(id_):
    data = common.cached_json(f"{BASE}{id_}/")
    return _item(data)
