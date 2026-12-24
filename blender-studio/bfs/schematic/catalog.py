"""Catalogue the owner's schematics into library/schematics/catalog.json (schema bs.schematics.v1).

The source folder is read in place; nothing is copied or moved. The catalogue is written through bfs.saveguard,
so it lands only under library/ and never over an existing file.
"""

import json
import os
from pathlib import Path

from .. import paths, saveguard
from .reader import UnreadableSchematic, read_any

SCHEMA = "bs.schematics.v1"
SOURCE_DIR = "schematics"
EXTENSIONS = (".litematic", ".schem", ".schematic")
PACKING_RULE = ("Litematica rule: bits per entry = max(2, ceil(log2(palette size))); entries packed back to back across the long array, "
                "so an entry may span two longs (not the 1.16+ chunk rule). Checked per region against the long-array length, "
                "and against the file's own Metadata.TotalBlocks (see count_check).")


def list_files(source) -> list:
    out = []
    for dp, dn, fn in os.walk(source):
        dn.sort()
        for f in sorted(fn):
            if f.lower().endswith(EXTENSIONS):
                out.append(Path(dp) / f)
    return sorted(out, key=lambda p: str(p.relative_to(source)).lower())


def catalog_entry(path: Path, source: Path) -> dict:
    ext = path.suffix.lower()
    entry = {
        "file": path.name,
        "relative_path": str(path.relative_to(source)),
        "source_path": str(path),
        "extension": ext,
        "bytes": path.stat().st_size,
    }
    try:
        result, fmt = read_any(path)
    except UnreadableSchematic as exc:
        entry.update({"format": None, "region_count": None, "total_non_air": None, "top_blocks": [], "status": f"skipped: {exc}"})
        return entry
    names = result.name_counts()
    total = sum(names.values())
    entry["format"] = fmt
    if (fmt == "litematic" and ext != ".litematic") or (fmt.startswith("sponge") and ext != ".schem"):
        entry["extension_note"] = f"extension {ext} does not match the content ({fmt}); read by content"
    entry["format_version"] = result.version
    entry["data_version"] = result.data_version
    entry["region_count"] = len(result.regions)
    entry["region_sizes"] = [list(r.size) for r in result.regions]
    entry["packing"] = sorted({r.packing for r in result.regions})
    entry["palette_sizes"] = [len(r.palette) for r in result.regions]
    entry["total_non_air"] = total
    entry["top_blocks"] = [{"name": n, "count": c} for n, c in names.most_common(10)]
    stored = result.metadata.get("TotalBlocks") if fmt == "litematic" else None
    if stored is not None:
        entry["metadata_total_blocks"] = int(stored)
        entry["count_check"] = "matches" if int(stored) == total else f"MISMATCH (stored {int(stored)}, counted {total})"
    else:
        entry["count_check"] = "no stored total in this format; checked only that the data decodes to exactly the size and every id is in the palette"
    entry["status"] = "read"
    return entry


def build_catalog(source=SOURCE_DIR) -> dict:
    source = Path(source)
    entries = [catalog_entry(p, source) for p in list_files(source)]
    read = [e for e in entries if e["status"] == "read"]
    return {
        "schema": SCHEMA,
        "updated": "2026-11-29",
        "source_folder": str(source),
        "source_note": "read in place; nothing copied or moved",
        "reader": "bfs/schematic (pure Python: gzip + NBT from the standard library; no package installed)",
        "packing_rule": PACKING_RULE,
        "licence": "owner-supplied; origin not recorded; confirm before shipping",
        "file_count": len(entries),
        "read_count": len(read),
        "skipped_count": len(entries) - len(read),
        "entries": entries,
    }


def pick_set_piece(catalog: dict, min_blocks: int = 200):
    """The smallest readable build (by non-air blocks) with at least `min_blocks`. Ties break on file name."""
    ok = [e for e in catalog["entries"] if e["status"] == "read" and e["total_non_air"] >= min_blocks]
    return min(ok, key=lambda e: (e["total_non_air"], e["file"].lower())) if ok else None


def write_catalog(catalog: dict, out=None) -> Path:
    out = Path(out) if out else paths.library_dir() / "schematics" / "catalog.json"
    target = saveguard.prepare_write(out)
    target.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return target
