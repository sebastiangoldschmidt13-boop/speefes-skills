"""Detect what a schematic file really is (by its content, not its extension) and read it.

The owner's folder has a `.schematic` file that is a Litematica file inside; the extension is not trusted.

    litematic        root has Regions and Version              -> litematic.parse_region
    sponge           root has Schematic{Blocks} (v3) or Palette + BlockData (v1/v2)
    legacy-mcedit    root has Blocks + Data + Materials        -> NOT read: numeric block ids with no names
    anything else    not recognised
"""

from . import nbt
from .litematic import Litematic, LitematicError, SUPPORTED_VERSIONS, parse_region
from .sponge import SpongeError, parse_sponge


class UnreadableSchematic(Exception):
    """The file cannot be read; the message is the reason that goes in the catalogue."""


def detect_format(root: dict) -> str:
    if "Regions" in root and "Version" in root:
        return "litematic"
    if (isinstance(root.get("Schematic"), dict) and "Blocks" in root["Schematic"]) or ("Palette" in root and "BlockData" in root):
        return "sponge"
    if "Blocks" in root and "Data" in root and "Materials" in root:
        return "legacy-mcedit"
    return "unknown"


def _litematic_from_root(root: dict, path: str) -> Litematic:
    version = int(root["Version"])
    if version not in SUPPORTED_VERSIONS:
        raise LitematicError(f"litematic Version {version} is not one this reader has been checked against {SUPPORTED_VERSIONS}")
    regions = [parse_region(str(n), t) for n, t in root["Regions"].items()]
    return Litematic(path=str(path), version=version, data_version=int(root.get("MinecraftDataVersion", 0)),
                     metadata=dict(root.get("Metadata", {})), regions=regions)


def read_any(path):
    """Return (Litematic-shaped result, format_name). Raises UnreadableSchematic with the reason."""
    try:
        _, root = nbt.load_file(path)
    except nbt.NBTError as exc:
        raise UnreadableSchematic(f"not readable as gzip NBT: {exc}") from exc
    except OSError as exc:
        raise UnreadableSchematic(f"file error: {exc}") from exc
    fmt = detect_format(root)
    try:
        if fmt == "litematic":
            return _litematic_from_root(root, str(path)), "litematic"
        if fmt == "sponge":
            result = parse_sponge(root, str(path))
            return result, f"sponge-v{result.version}"
    except (LitematicError, SpongeError) as exc:
        raise UnreadableSchematic(str(exc)) from exc
    if fmt == "legacy-mcedit":
        raise UnreadableSchematic("legacy MCEdit/Alpha .schematic: numeric block ids with no names; no id-to-name table is included, so it is not read")
    raise UnreadableSchematic(f"unrecognised NBT layout (root keys: {sorted(root)[:8]})")
