"""Download one library sound and record it in the ledger.

Only run when the owner has asked for a real fetch. Writes sfx-library/raw/{provider}/
{provider}_{source-id}_{slug}.{ext} and appends a row to sfx-library/ledger.csv.
"""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import re
import urllib.parse
import urllib.request
from pathlib import Path

from . import common

LEDGER_COLUMNS = ["provider", "id", "file", "sha256", "licence", "author", "source_url", "retrieved_utc"]
AUDIO_EXT = {".wav", ".mp3", ".ogg", ".oga", ".flac", ".opus", ".aif", ".aiff", ".m4a"}


def ledger_path() -> Path:
    return common.library_dir() / "ledger.csv"


def _ext_for(item: dict) -> str:
    for candidate in (item.get("file_name"), urllib.parse.urlparse(item.get("download_url", "")).path):
        if candidate:
            ext = Path(candidate).suffix.lower()
            if ext in AUDIO_EXT:
                return ext
    return ".bin"


def target_path(item: dict) -> Path:
    prov = item["provider"]
    sid = re.sub(r"[^A-Za-z0-9-]+", "-", str(item["id"])).strip("-") or "x"
    name = f"{prov}_{sid}_{common.slugify(item.get('title', ''))}{_ext_for(item)}"
    return common.library_dir() / "raw" / prov / name


def _download(url: str, dest: Path, max_bytes: int) -> tuple[str, int]:
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise common.SfxError(f"refusing non-http download url: {url!r}")
    req = urllib.request.Request(url, headers={"User-Agent": common.USER_AGENT})
    h = hashlib.sha256()
    total = 0
    part = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(req, timeout=common.HTTP_TIMEOUT) as resp, open(part, "wb") as f:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    raise common.SfxError(f"download passed the {max_bytes} byte limit, stopped")
                h.update(chunk)
                f.write(chunk)
        part.replace(dest)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return h.hexdigest(), total


def append_ledger(row: dict) -> None:
    p = ledger_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists() or p.stat().st_size == 0
    with open(p, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LEDGER_COLUMNS, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)


def fetch_item(item: dict, allow_unknown: bool = False, max_bytes: int = common.MAX_DOWNLOAD_BYTES) -> dict:
    """Download the file an item points at. Returns the ledger row (with an extra `path`)."""
    if item.get("licence", "unknown") == "unknown" and not allow_unknown:
        raise common.SfxError(
            f"licence is unknown ({item.get('raw_licence') or 'none given'}); refused. "
            "Use --allow-unknown only after reading the source page yourself."
        )
    if not item.get("download_url"):
        raise common.SfxError("item has no download_url")
    dest = target_path(item)
    if dest.exists():
        raise common.SfxError(f"{dest} already exists; nothing is overwritten")
    if common.free_bytes(common.library_dir()) < common.MIN_FREE_BYTES:
        raise common.SfxError("less than 3 GB free on this drive; fetch stopped")
    dest.parent.mkdir(parents=True, exist_ok=True)
    sha, size = _download(item["download_url"], dest, max_bytes)
    row = {
        "provider": item["provider"], "id": item["id"], "file": str(dest.relative_to(common.library_dir())).replace("\\", "/"),
        "sha256": sha, "licence": item["licence"], "author": item.get("author", ""),
        "source_url": item.get("source_url", ""),
        "retrieved_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    append_ledger(row)
    return {**row, "path": str(dest), "bytes": size}


def credit_line(item: dict) -> str:
    """Plain credit text for a by or by-sa sound."""
    if item.get("licence") == "cc0":
        return ""
    return f'"{item.get("title", "")}" by {item.get("author") or "unknown author"} ({item.get("source_url", "")}), licence {item.get("licence")}'
