"""Build library\\props\\catalog.json from the owner's Blockbench props: `python -m bfs.props_catalog [--source <folder>]`.

For each glTF it runs bfs/blender/prop_probe.py in headless Blender (timeout 300 s each), which imports the file in place,
measures it and writes one preview PNG to library\\props\\previews\\<slug>.png. The two Minecraft block-model JSON files
cannot be read by Blender 5.2, so they are listed with what can be read from the JSON itself and no preview.

Nothing is copied or moved: `source_path` is the owner's original. Never overwrites: if catalog.json, a preview or a
probe report already exists the run stops and says which (the next catalogue takes the next number, catalog_v002.json).
"""

import json
import subprocess
import sys
from pathlib import Path

from . import paths, saveguard

DEFAULT_SOURCE = Path(__file__).resolve().parents[1] / "props-source"
PROBE = Path(__file__).resolve().parent / "blender" / "prop_probe.py"
TIMEOUT_S = 300
LICENCE = "owner-supplied; origin not recorded; confirm before shipping"

# (id, display name, slug, relative path, format, intended use, note)
PROPS = [
    ("PROP-0001", "Cyber ATM", "cyber-atm", "ATM Maschien/Cyber Atm.gltf", "gltf", ["set-dressing"],
     "Blockbench glTF with the texture embedded; 8 cuboids; one node animation (Use Atm animation). A bbmodel and a sidecar PNG sit beside it."),
    ("PROP-0002", "Cyber Gambling Machine", "cyber-gambling-machine", "Gambling MAaschien/cyber gambel Maschien.gltf", "gltf", ["set-dressing"],
     "Blockbench glTF with the texture embedded; skinned parts (one armature per part) and 3 animations. A bbmodel and a sidecar PNG sit beside it."),
    ("PROP-0003", "Skippy the Pistol", "skippy-pistol", "skippy Pistol/Skippy-the Pistol.gltf", "gltf", ["first-person-prop"],
     "Blockbench glTF with two textures embedded; skinned parts and 3 animations (shooting, skippy chilling, skippy flying around). Measured at the rest pose; "
     "the first animation frame sends the small yellow 'skippy' bullet part up and away. An fbx, a bbmodel and sidecar PNGs sit beside it. "
     "Authored at Minecraft block scale: about 0.99 m long, so it needs scaling before it goes in a hand."),
    ("PROP-0004", "Cyber Vending Machine", "cyber-vending-machine", "Vending Maschien/Vending Maschien.gltf", "gltf", ["set-dressing"],
     "Blockbench glTF with the texture embedded; 579 separate cuboid meshes (one per element) and 2 animations. A bbmodel and a sidecar PNG sit beside it."),
]
JSON_PROPS = [
    ("PROP-0005", "Cyber Katana", "cyber-katana", "Cyberkatana/cyber Katana.json", ["first-person-prop"], "texture Cyber Katana Red.png"),
    ("PROP-0006", "Mantis Blades", "mantis-blades", "Mantisblade/mantis_blades.json", ["first-person-prop"], "mantis blades.png"),
]


class CatalogError(Exception):
    pass


def run_probe(gltf: Path, slug: str, preview: Path, report: Path) -> dict:
    cmd = [str(paths.blender_exe()), "--factory-startup", "-b", "--python", str(PROBE), "--",
           "--gltf", str(gltf), "--slug", slug, "--preview", str(preview), "--report", str(report)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"timed out after {TIMEOUT_S} s"}
    if report.exists():
        data = json.loads(report.read_text(encoding="utf-8"))
        if proc.returncode != 0 and data.get("ok"):
            data["ok"] = False
            data["error"] = f"blender exit code {proc.returncode}"
        return data
    return {"ok": False, "error": f"no report written (exit {proc.returncode}): {proc.stdout[-400:]}"}


def read_block_json(path: Path) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    els = d.get("elements", [])
    lo = [min(e["from"][i] for e in els) for i in range(3)]
    hi = [max(e["to"][i] for e in els) for i in range(3)]
    rotated = sum(1 for e in els if e.get("rotation", {}).get("angle"))
    return {"elements": len(els), "rotated_elements": rotated, "texture_size": d.get("texture_size"),
            "unrotated_extent_px": [round(hi[i] - lo[i], 3) for i in range(3)],
            "unrotated_extent_m_at_16px_per_m": [round((hi[i] - lo[i]) / 16.0, 4) for i in range(3)],
            "textures": d.get("textures")}


def build(source: Path) -> dict:
    root = paths.library_dir() / "props"
    catalog_path = root / "catalog.json"
    if catalog_path.exists():
        raise CatalogError(f"{catalog_path} already exists; a new catalogue takes the next number")
    previews = root / "previews"
    reports = root / "reports"
    reports.mkdir(parents=True, exist_ok=True)
    entries = []
    for pid, name, slug, rel, fmt, use, note in PROPS:
        gltf = source / rel
        if not gltf.is_file():
            raise CatalogError(f"source not found: {gltf}")
        preview = previews / f"{slug}.png"
        report = reports / f"{slug}.probe.json"
        for target in (preview, report):
            saveguard.check_write_path(target)      # library only, never over an existing file
        data = run_probe(gltf, slug, preview, report)
        sidecars = sorted(p.name for p in gltf.parent.iterdir() if p.suffix.lower() in (".png", ".bbmodel", ".fbx", ".json"))
        ok = bool(data.get("ok"))
        entries.append({
            "id": pid, "name": name, "source_path": str(gltf), "format": fmt,
            "dimensions_m": data.get("dimensions_m") if ok else None,
            "triangles": data.get("triangles") if ok else None,
            "materials": [m["name"] for m in data.get("materials", [])] if ok else [],
            "textures_resolved": data.get("textures_resolved") if ok else None,
            "preview": str(preview) if ok and preview.exists() else None,
            "licence": LICENCE, "commercial_ok": None, "status": "candidate", "used_in": [],
            "intended_use": use, "import_status": "imported" if ok else f"failed: {data.get('error')}",
            "source_bytes": data.get("source_bytes"), "files_beside_source": sidecars,
            "dimensions_m_frame1_animated": data.get("dimensions_m_frame1_animated") if ok else None,
            "mesh_objects": data.get("mesh_objects") if ok else None, "actions": data.get("action_names") if ok else None,
            "textures": [i for m in data.get("materials", []) for i in m["images"]] if ok else [],
            "measured": "evaluated meshes in world space at the rest pose, Blender axes (X, Y depth, Z up), metres; helper shapes the importer adds are excluded" if ok else None,
            "probe_report": str(report) if report.exists() else None, "notes": note,
        })
    for pid, name, slug, rel, use, tex in JSON_PROPS:
        src = source / rel
        if not src.is_file():
            raise CatalogError(f"source not found: {src}")
        facts = read_block_json(src)
        entries.append({
            "id": pid, "name": name, "source_path": str(src), "format": "minecraft-java-block-model-json",
            "dimensions_m": None, "triangles": None, "materials": [], "textures_resolved": None, "preview": None,
            "licence": LICENCE, "commercial_ok": None, "status": "candidate", "used_in": [],
            "intended_use": use,
            "import_status": "not imported: Blender 5.2 has no importer for Minecraft Java block-model JSON, and no glTF of this model was supplied",
            "source_bytes": src.stat().st_size,
            "files_beside_source": sorted(p.name for p in src.parent.iterdir() if p.is_file()),
            "json_facts": facts, "sidecar_texture": tex,
            "notes": "Only the bbmodel and this JSON were supplied. Options: the owner exports a glTF from Blockbench (File, Export, glTF), "
                     "or we write a small converter for the block-model JSON (cuboids with from, to, rotation and per-face UV). The unrotated extent is a rough guide only.",
        })
    return {"schema": "bs.props.v1", "updated": "2026-11-29", "source_folder": str(source),
            "measured_with": "Blender 5.2 headless via bfs/blender/prop_probe.py", "entries": entries}


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    source = DEFAULT_SOURCE
    if "--source" in argv:
        source = Path(argv[argv.index("--source") + 1])
    try:
        catalog = build(source)
        target = saveguard.prepare_write(paths.library_dir() / "props" / "catalog.json")
    except (CatalogError, saveguard.SaveGuardError) as exc:
        print(f"props_catalog: {exc}", file=sys.stderr)
        return 1
    target.write_text(json.dumps(catalog, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {target}: {len(catalog['entries'])} entries")
    return 0


if __name__ == "__main__":
    sys.exit(main())
