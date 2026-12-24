"""OpenSoundLibrary (opensoundlibrary.com): about 26,600 free sounds, many of them mirrored from Freesound,
the Internet Archive and Wikimedia. Read from its public pages; no account.

  search: GET https://opensoundlibrary.com/sounds?q=<words>&page=<n>  (24 rows a page)
          each row carries data-sound-id, data-audio-url, data-title, data-artist, data-sound-page and a licence badge
  get:    GET https://opensoundlibrary.com/sound/<slug>  -> the page's JSON-LD AudioObject gives the real licence URL,
          creator, duration and contentUrl (the file the page's own player streams)

Rules this module keeps (site terms, 2026-09-20, and robots.txt "Allow: /"):
  - Its own download button (/download.php) asks for a captcha. This module never calls it and never works around it.
  - A sound is fetched only when its contentUrl lives on the original source host (Freesound CDN, archive.org,
    Wikimedia), the same public file the original licensor serves. The ledger then credits the original page.
  - A sound stored on opensoundlibrary.com itself gets no download_url: the owner downloads it by hand from
    the page (site_download_page), solving the captcha himself.
  - The licence comes from the sound page's JSON-LD (search badges are only a first filter). NC, ND and unknown
    licences normalise to "unknown" and fetch refuses them.
  - Pages are cached one day and live requests are spaced POLITE_SECONDS apart.
  - The official API (/api/v1/...) needs an account key; set OSL_API_KEY to use api_get(). No key is ever stored.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import time
import urllib.parse

from .. import common

NAME = "opensoundlibrary"
SITE = "https://opensoundlibrary.com"
POLITE_SECONDS = 1.5
ORIGIN_HOSTS = ("cdn.freesound.org", "freesound.org", "archive.org", "upload.wikimedia.org", "commons.wikimedia.org")
_last_request = [0.0]


class _Live:
    """Space live page requests; tests swap common.http_get_bytes, so the wait only applies to real calls."""

    @staticmethod
    def get(url: str) -> bytes:
        fn = common.http_get_bytes
        if getattr(fn, "__module__", "") == common.__name__:      # the real network function
            wait = POLITE_SECONDS - (time.time() - _last_request[0])
            if wait > 0:
                time.sleep(wait)
            _last_request[0] = time.time()
        return fn(url, {"User-Agent": "Mozilla/5.0 (" + common.USER_AGENT + ")"})


def cached_page(url: str, ttl: int = common.CACHE_SECONDS) -> str:
    key = hashlib.sha256(url.encode("utf-8")).hexdigest()[:32]
    path = common.cache_dir() / f"osl_{key}.html"
    try:
        if path.exists() and time.time() - path.stat().st_mtime < ttl:
            return path.read_text(encoding="utf-8")
    except OSError:
        pass
    text = _Live.get(url).decode("utf-8", "replace")
    try:
        common.cache_dir().mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError:
        pass
    return text


# ---------------------------------------------------------------- parsing

def _attr(tag: str, name: str) -> str:
    m = re.search(rf'{name}="([^"]*)"', tag)
    return html.unescape(m.group(1)) if m else ""


def _seconds(text: str):
    """'00:13' or '01:02:03' -> seconds; sizes like '74.4 KB' and dashes -> None."""
    t = (text or "").strip()
    if not re.fullmatch(r"\d{1,2}(:\d{2}){1,2}", t):
        return None
    parts = [int(p) for p in t.split(":")]
    s = 0
    for p in parts:
        s = s * 60 + p
    return float(s)


def _iso_seconds(text: str):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:([\d.]+)S)?", (text or "").strip())
    if not m or not any(m.groups()):
        return None
    h, mi, s = m.groups()
    return int(h or 0) * 3600 + int(mi or 0) * 60 + float(s or 0)


def host_of(url: str) -> str:
    return urllib.parse.urlparse(url or "").netloc.lower()


def is_origin_host(url: str) -> bool:
    h = host_of(url)
    return any(h == o or h.endswith("." + o) for o in ORIGIN_HOSTS)


def origin_page(audio_url: str) -> str:
    """The original licensor's page for a mirrored file, when the URL shows it."""
    u = audio_url or ""
    m = re.search(r"cdn\.freesound\.org/previews/\d+/(\d+)_\d+", u)
    if m:
        return f"https://freesound.org/s/{m.group(1)}/"
    m = re.search(r"archive\.org/download/([^/]+)/", u)
    if m:
        return f"https://archive.org/details/{m.group(1)}"
    m = re.search(r"upload\.wikimedia\.org/wikipedia/commons/(?:transcoded/)?[0-9a-f]/[0-9a-f]{2}/([^/]+)", u)
    if m:
        return f"https://commons.wikimedia.org/wiki/File:{m.group(1)}"
    return ""


def _download_fields(audio_url: str, slug: str) -> dict:
    if audio_url and is_origin_host(audio_url):
        return {"download_url": audio_url, "origin_url": origin_page(audio_url), "site_download_page": ""}
    return {"download_url": "", "origin_url": "", "site_download_page": f"{SITE}/sound/{slug}" if slug else ""}


def parse_search(page: str) -> list[dict]:
    rows = []
    chunks = page.split('<div class="osl-sound-row"')[1:]
    for ch in chunks:
        tag = ch[: ch.find(">") + 1]
        sid = _attr(tag, "data-sound-id")
        if not sid:
            continue
        audio = _attr(tag, "data-audio-url")
        slug = _attr(tag, "data-sound-page").rsplit("/", 1)[-1]
        badge = re.search(r'osl-license-badge">\s*([^<]+?)\s*<', ch)
        dur = re.search(r'osl-duration">\s*([^<]*?)\s*<', ch)
        sub = re.search(r'class="sub">\s*([^<]*?)\s*<', ch)
        category = html.unescape(sub.group(1)).split("·")[0].strip() if sub else ""
        lic = badge.group(1) if badge else ""
        size_or_time = dur.group(1) if dur else ""
        item = common.make_item(
            NAME, slug or sid, _attr(tag, "data-title"), lic, _seconds(size_or_time), _attr(tag, "data-artist"),
            f"{SITE}/sound/{slug}" if slug else "", "",
            osl_id=sid, category=category, listed_size=("" if _seconds(size_or_time) else size_or_time),
            audio_host=host_of(audio), page_url=f"{SITE}/sound/{slug}" if slug else "",
        )
        item.update(_download_fields(audio, slug))
        rows.append(item)
    return rows


def parse_sound_page(page: str, slug: str) -> dict:
    audio_obj = None
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for node in data.get("@graph", [data]) if isinstance(data, dict) else []:
            if isinstance(node, dict) and node.get("@type") == "AudioObject":
                audio_obj = node
    if audio_obj is None:
        raise common.SfxError(f"no AudioObject on {SITE}/sound/{slug}; the page layout may have changed")
    creator = audio_obj.get("creator") or {}
    author = creator.get("name", "") if isinstance(creator, dict) else str(creator)
    audio = audio_obj.get("contentUrl", "")
    tags = [html.unescape(t) for t in re.findall(r'href="/tag/[^"]+"[^>]*>\s*([^<]+?)\s*<', page)]
    item = common.make_item(
        NAME, slug, audio_obj.get("name", ""), audio_obj.get("license", ""), _iso_seconds(audio_obj.get("duration", "")),
        author, "", "",
        page_url=f"{SITE}/sound/{slug}", audio_host=host_of(audio), tags=sorted(set(tags)),
        format=audio_obj.get("encodingFormat", ""),
    )
    item.update(_download_fields(audio, slug))
    # credit the original licensor's page when the file is a mirror; otherwise the OSL page
    item["source_url"] = item["origin_url"] or item["page_url"]
    if audio and item["download_url"]:
        item["file_name"] = urllib.parse.urlparse(audio).path.rsplit("/", 1)[-1]
    return item


# ---------------------------------------------------------------- provider interface

def search(query, licence_filter=None, max_seconds=None, limit=20, page=1):
    url = common.build_url(f"{SITE}/sounds", {"q": query, "page": int(page)})
    items = parse_search(cached_page(url))
    return [i for i in items if common.keep(i, licence_filter, max_seconds)][:limit]


def get(id_):
    slug = str(id_).strip()
    if slug.startswith(f"{SITE}/sound/"):
        slug = slug[len(f"{SITE}/sound/"):].strip("/")
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,200}", slug):
        raise common.SfxError(f"opensoundlibrary ids are page slugs like footsteps-puddles-a-wav, not {id_!r}")
    return parse_sound_page(cached_page(f"{SITE}/sound/{slug}"), slug)


def categories() -> list[dict]:
    page = cached_page(f"{SITE}/")
    out, seen = [], set()
    for slug, name, count in re.findall(
            r'class="osl-home-category-card"\s+href="/category/([a-z0-9-]+)".*?osl-home-category-name">([^<]+)<.*?osl-home-category-count">\s*([\d,]+) sounds',
            page, re.S):
        if slug not in seen:
            seen.add(slug)
            out.append({"slug": slug, "name": html.unescape(name).strip(), "sounds": int(count.replace(",", ""))})
    return out


def api_key() -> str:
    return os.environ.get("OSL_API_KEY", "").strip()


def api_get(path: str, params: dict | None = None) -> dict:
    """Call the official API (needs OSL_API_KEY). Returns the JSON as sent; the schema is not mapped to items."""
    key = api_key()
    if not key:
        raise common.ProviderDisabled("no OSL_API_KEY: the OpenSoundLibrary API needs an account key made by the owner")
    url = common.build_url(f"{SITE}/api/v1/{path.lstrip('/')}", params or {})
    raw = common.http_get_bytes(url, {"X-API-Key": key})
    return json.loads(raw.decode("utf-8"))
