"""Wikimedia Commons audio search through the MediaWiki API. Anonymous works.

GET https://commons.wikimedia.org/w/api.php?action=query&generator=search&gsrnamespace=6
    &gsrsearch=<query> filetype:audio&prop=imageinfo&iiprop=url|size|mime|extmetadata|mediatype
Licence comes from extmetadata (LicenseShortName, LicenseUrl). Public domain counts as cc0.
"""
from __future__ import annotations

import html
import re

from .. import common

NAME = "wikimedia"
API = "https://commons.wikimedia.org/w/api.php"
IIPROP = "url|size|mime|extmetadata|mediatype"


def _plain(v):
    return html.unescape(re.sub(r"<[^>]+>", "", v or "")).strip()


def _item(page: dict):
    ii = (page.get("imageinfo") or [None])[0]
    if not ii:
        return None
    em = ii.get("extmetadata", {})

    def val(k):
        return em.get(k, {}).get("value")

    lic_raw = val("LicenseUrl") or val("LicenseShortName") or val("License")
    if not val("LicenseUrl") and (val("License") or "").lower() == "pd":
        lic_raw = "public-domain"
    title = page.get("title", "")
    name = re.sub(r"^File:", "", title)
    url = (ii.get("url") or "").split("?")[0]
    return common.make_item(
        NAME, page.get("pageid"), val("ObjectName") or name, lic_raw, ii.get("duration"),
        _plain(val("Artist")), ii.get("descriptionurl"), url,
        file_name=name, mime=ii.get("mime", ""), licence_name=_plain(val("LicenseShortName")),
    )


def search(query, licence_filter=None, max_seconds=None, limit=20):
    params = {
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:audio", "gsrlimit": max(1, min(int(limit), 50)),
        "prop": "imageinfo", "iiprop": IIPROP,
    }
    data = common.cached_json(common.build_url(API, params))
    pages = sorted(data.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    out = []
    for p in pages:
        it = _item(p)
        if it and common.keep(it, licence_filter, max_seconds):
            out.append(it)
    return out[:limit]


def get(id_):
    params = {"action": "query", "format": "json", "pageids": id_, "prop": "imageinfo", "iiprop": IIPROP}
    data = common.cached_json(common.build_url(API, params))
    pages = list(data.get("query", {}).get("pages", {}).values())
    it = _item(pages[0]) if pages else None
    if not it:
        raise common.SfxError(f"wikimedia:{id_} not found")
    return it
