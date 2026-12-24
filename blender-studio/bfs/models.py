"""The owner's main models: which character stands for "my Minecraft model", "my Roblox model" and so on.

data\\main-models.json (schema bs.main-models.v1) names, per target, an `acting` file (face parts on: moods, talking,
looking) and a `plain` file (the character as built, for a look that adds its own parts). Wherever a tool takes a
character .blend, `main:<target>` stands for that target's file.

A model may also have named versions (another way the same character is built, such as one that holds weapons or a
high-end one). `main:<target>@<version>` stands for a version's file; without `@` it is always the main one.

    python -m bfs.models list
    python -m bfs.models path minecraft [--plain|--face-map]            (or minecraft@grip)
    python -m bfs.models promote --blend projects\\...\\parts.blend --map projects\\...\\face.json --target minecraft
    python -m bfs.models add-version --target minecraft --name grip --title "..." --acting library\\... --plain library\\...
           --face-map library\\...
    python -m bfs.models use --take <take.json> --version minecraft@grip --out <new take.json>
"""

import argparse
import json
import re
import sys
from pathlib import Path

from . import blender_run, naming, paths, projects, saveguard

SCHEMA = "bs.main-models.v1"
PREFIX = "main:"
KINDS = ("acting", "plain", "face_map")
PROMOTE = Path(__file__).resolve().parent / "blender" / "promote_character.py"


class ModelError(ValueError):
    pass


def data_file(root=None) -> Path:
    return Path(root or Path(__file__).resolve().parents[1]) / "data" / "main-models.json"


def check_entry(entry, name):
    for key in ("title", "acting", "plain", "face_map"):
        value = entry.get(key)
        if not isinstance(value, str) or not value:
            raise ModelError(f"main model {name}: {key} is needed")
    for key in KINDS:
        path = Path(entry[key])
        if path.is_absolute() or ".." in path.parts or path.parts[0] != "library":
            raise ModelError(f"main model {name}: {key} must be a path under library\\ of the repo")


def validate(data) -> dict:
    if not isinstance(data, dict) or data.get("schema") != SCHEMA or not isinstance(data.get("models"), dict):
        raise ModelError(f"main models: schema must be {SCHEMA} with models")
    for target, entry in data["models"].items():
        check_entry(entry, target)
        for version, other in entry.get("versions", {}).items():
            if not re.fullmatch(r"[a-z][a-z0-9-]*", version):
                raise ModelError(f"main model {target}: a version name is small letters, digits and dashes, not {version!r}")
            check_entry(other, f"{target}@{version}")
    if data.get("default_target") not in data["models"]:
        raise ModelError("main models: default_target must name one of the models")
    return data


def load(root=None) -> dict:
    path = data_file(root)
    if not path.is_file():
        raise ModelError("no main models yet (data\\main-models.json)")
    return validate(json.loads(path.read_text(encoding="utf-8")))


def entry_of(data, name) -> dict:
    """The entry behind "<target>" or "<target>@<version>"."""
    target, _, version = name.partition("@")
    target = data["default_target"] if target == "default" else target
    if target not in data["models"]:
        raise ModelError(f"no main model for {target!r}; have {', '.join(sorted(data['models']))}")
    entry = data["models"][target]
    if not version:
        return entry
    versions = entry.get("versions", {})
    if version not in versions:
        raise ModelError(f"{target} has no version {version!r}; have {', '.join(sorted(versions)) or 'none'}")
    return versions[version]


def add_version(target, name, title, acting, plain, face_map) -> dict:
    """Name another build of a main model. The main model itself is not changed."""
    data = load()
    if target not in data["models"]:
        raise ModelError(f"no main model for {target!r}")
    entry = {"title": title, "updated": projects.today()}
    for key, value in (("acting", acting), ("plain", plain), ("face_map", face_map)):
        entry[key] = Path(value).as_posix()
        if not (paths.repo_root() / entry[key]).is_file():
            raise ModelError(f"no file {entry[key]}")
    versions = data["models"][target].setdefault("versions", {})
    if name in versions:
        raise ModelError(f"{target} already has a version {name!r}; use a new name")
    versions[name] = entry
    data_file().write_text(json.dumps(validate(data), indent=2) + "\n", encoding="utf-8")
    return {"target": target, "version": name, **entry}


def use(take_file, name, out) -> dict:
    """A new take whose actor is the named model or version; the old take is only read."""
    take_file, out = Path(take_file), Path(out)
    if out.exists():
        raise ModelError(f"{out} exists: a changed take is a new version")
    spec = json.loads(take_file.read_text(encoding="utf-8"))
    if "character" not in spec.get("assets", {}):
        raise ModelError(f"{take_file} has no assets.character")
    name = name[len(PREFIX):] if name.startswith(PREFIX) else name
    entry = entry_of(load(), name)
    spec["assets"] = dict(spec["assets"], character=entry["acting"], face_map=entry["face_map"])
    digits = out.stem.rsplit("_v", 1)
    if len(digits) == 2 and digits[1].isdigit():
        spec["version"] = int(digits[1])
    target = saveguard.prepare_write(out)
    target.write_text(json.dumps(spec, indent=1) + "\n", encoding="utf-8")
    return {"out": str(target), "actor": entry["acting"], "version": spec.get("version")}


def resolve(value, kind="acting", root=None) -> str:
    """`main:<target>` becomes that model's file (an absolute path); anything else is returned as it is.
    `main:default` is the default target."""
    if not isinstance(value, str) or not value.startswith(PREFIX):
        return value
    if kind not in KINDS:
        raise ModelError(f"a main model has {', '.join(KINDS)}, not {kind}")
    path = Path(root or Path(__file__).resolve().parents[1]) / entry_of(load(root), value[len(PREFIX):])[kind]
    if not path.is_file():
        raise ModelError(f"the main model file is missing: {path}")
    return str(path)


def promote(blend, face_map, target, title=None, plain=None, timeout=300) -> dict:
    """Copy a finished character from projects\\ into the library under the next free number and make it the target's
    main model. The plain file stays the one already named, or `plain` for a new target."""
    blend, face_map = Path(blend), Path(face_map)
    for p in (blend, face_map):
        if not p.is_file():
            raise ModelError(f"no file {p}")
    data = load() if data_file().is_file() else {"schema": SCHEMA, "default_target": target, "models": {}}
    old = data["models"].get(target, {})
    plain = plain or old.get("plain")
    if not plain or not (paths.repo_root() / plain).is_file():
        raise ModelError("a new target needs --plain library\\characters\\<file>.blend")
    slug = f"{target}-main"
    number, version, name = naming.next_character(paths.characters_dir(), slug)
    out = paths.characters_dir() / name
    map_out = paths.characters_dir() / "maps" / (Path(name).stem + "_face.json")
    report = paths.logs_dir() / f"{Path(name).stem}.report.json"
    result = blender_run.run(PROMOTE, ["--blend", blend.resolve(), "--out", out, "--map", face_map.resolve(),
                                       "--map-out", map_out, "--slug", slug, "--report", report], timeout=timeout)
    if not result.ok or not report.is_file():
        raise ModelError(f"Blender could not save the model; log {result.log_path}\n"
                         + blender_run.log_tail(result.log_path))
    rel = lambda p: Path(p).resolve().relative_to(paths.repo_root().resolve()).as_posix()
    data["models"][target] = {"title": title or old.get("title") or f"main {target} model", "acting": rel(out),
                              "plain": Path(plain).as_posix(), "face_map": rel(map_out),
                              "updated": projects.today(),
                              **({"versions": old["versions"]} if old.get("versions") else {})}
    data_file().write_text(json.dumps(validate(data), indent=2) + "\n", encoding="utf-8")
    return {"target": target, **data["models"][target], "report": json.loads(report.read_text(encoding="utf-8"))}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.models", description="the owner's main models")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="every main model")
    p = sub.add_parser("path", help="the file behind main:<target>")
    p.add_argument("target")
    which = p.add_mutually_exclusive_group()
    which.add_argument("--plain", action="store_true")
    which.add_argument("--face-map", action="store_true")
    m = sub.add_parser("promote", help="make a finished character the target's main model")
    m.add_argument("--blend", required=True)
    m.add_argument("--map", required=True)
    m.add_argument("--target", required=True)
    m.add_argument("--title")
    m.add_argument("--plain")
    v = sub.add_parser("add-version", help="name another build of a main model")
    for flag in ("--target", "--name", "--title", "--acting", "--plain", "--face-map"):
        v.add_argument(flag, required=True)
    u = sub.add_parser("use", help="a new take with another model or version as its actor")
    u.add_argument("--take", required=True)
    u.add_argument("--version", required=True)
    u.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        if a.command == "list":
            data = load()
            for target, entry in data["models"].items():
                star = " (default)" if target == data["default_target"] else ""
                print(f"{target}{star}: {entry['title']}\n  acting {entry['acting']}\n  plain  {entry['plain']}")
                for version, other in entry.get("versions", {}).items():
                    print(f"  version {target}@{version}: {other['title']}\n    acting {other['acting']}")
        elif a.command == "add-version":
            print(json.dumps(add_version(a.target, a.name, a.title, a.acting, a.plain, a.face_map), indent=2))
        elif a.command == "use":
            print(json.dumps(use(a.take, a.version, a.out), indent=2))
        elif a.command == "path":
            kind = "plain" if a.plain else "face_map" if a.face_map else "acting"
            print(resolve(PREFIX + a.target, kind))
        else:
            print(json.dumps(promote(a.blend, a.map, a.target, a.title, a.plain), indent=2))
    except (ModelError, OSError, ValueError, saveguard.SaveGuardError, blender_run.BlenderNotFound) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
