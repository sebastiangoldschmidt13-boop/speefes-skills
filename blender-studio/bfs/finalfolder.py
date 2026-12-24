"""The owner's delivery folders (`<Project>_Final`): check the layout, add files safely, pack and verify the zip.

    python -m bfs.finalfolder check <folder> [<folder> ...]
    python -m bfs.finalfolder add   <folder> --file <src> --as <sub/name.ext> [--file ... --as ...] [--replace]
    python -m bfs.finalfolder pack  <folder> [--name <Project>.zip] [--prefix <Project>]

Layout, read from the owner's four folders (Almost-Home, Cinderjaw, SPRA, WVM-Fight; 2026-12-07): numbered parts
`01_Video`, `01_Roblox-Import`, `02_Images`, `03_Blender-Scene` (with scripts/, tools/), `04_Sound`, `05_Roblox-Studio`,
a `README.md` that names the files, and `<Project>.zip` holding the folder. Only the parts a project has are present.
`check` reports; it never changes a folder. A missing README or zip is a warning (two of the four have no zip).

The studio save guard refuses OneDrive and Desktop paths, and these folders live there, so this tool is the one
exception, and only inside a folder whose name ends in `_Final`. `add` copies, compares SHA-256 and refuses to replace
an existing file unless --replace is given, which the skill passes only when the owner asked for the file to be
substituted. `pack` writes the zip to a temporary name, runs testzip, compares every size, and only then replaces the
old zip. Backups (`*.blend1`) and the zip itself are left out.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import zipfile
from pathlib import Path

PART = re.compile(r"^\d\d_[A-Za-z][A-Za-z0-9-]*$")
KNOWN = {"01_Video", "01_Roblox-Import", "02_Images", "03_Blender-Scene", "04_Sound", "05_Roblox-Studio"}
SKIP_SUFFIX = {".blend1", ".tmp"}


def final_dir(folder):
    p = Path(folder).resolve()
    if not p.name.endswith("_Final"):
        raise SystemExit(f"refused: {p} is not a <Project>_Final folder")
    if not p.is_dir():
        raise SystemExit(f"refused: {p} does not exist")
    return p


def project_name(p):
    return p.name[: -len("_Final")]


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def payload(p, zip_name):
    """Files that belong in the zip: everything except the zip and backups."""
    return sorted(f for f in p.rglob("*") if f.is_file() and f.name != zip_name and f.suffix not in SKIP_SUFFIX)


def check(folder):
    p = final_dir(folder)
    rows = []
    parts = [d.name for d in p.iterdir() if d.is_dir()]
    for d in parts:
        if not PART.match(d):
            rows.append(("fail", f"part folder '{d}' is not NN_Name"))
        elif d not in KNOWN:
            rows.append(("warn", f"part folder '{d}' is new (known: {', '.join(sorted(KNOWN))})"))
    if not parts:
        rows.append(("fail", "no part folders"))
    readme = p / "README.md"
    zips = sorted(p.glob("*.zip"))
    if not readme.exists():
        rows.append(("warn", "no README.md"))
    else:
        text = readme.read_text(encoding="utf-8", errors="replace")
        for f in sorted(x for x in (p / "02_Images").glob("*") if x.is_file()) if (p / "02_Images").is_dir() else []:
            if f.stem not in text:          # "x.png (and a .jpg copy)" names both
                rows.append(("warn", f"README does not name 02_Images/{f.name}"))
    if not zips:
        rows.append(("warn", "no zip"))
    for z in zips:
        try:
            with zipfile.ZipFile(z) as zf:
                bad = zf.testzip()
                names = {i.filename.split("/", 1)[-1]: i.file_size for i in zf.infolist() if not i.is_dir()}
        except zipfile.BadZipFile:
            rows.append(("fail", f"{z.name} is not a readable zip"))
            continue
        if bad:
            rows.append(("fail", f"{z.name}: bad member {bad}"))
        want = {f.relative_to(p).as_posix(): f.stat().st_size for f in payload(p, z.name)}
        stale = sorted(k for k in want if names.get(k) != want[k])
        if stale:
            rows.append(("warn", f"{z.name} is out of date: {len(stale)} file(s) missing or changed, e.g. {stale[0]}"))
        extra = sorted(k for k in names if k not in want)
        if extra:
            rows.append(("warn", f"{z.name} holds {len(extra)} file(s) no longer in the folder: {', '.join(extra[:5])}"))
    for f in p.rglob("*.blend1"):
        rows.append(("warn", f"backup file {f.relative_to(p).as_posix()} (left out of the zip)"))
    status = "fail" if any(r[0] == "fail" for r in rows) else ("warn" if rows else "pass")
    return {"folder": str(p), "status": status, "parts": sorted(parts), "rows": rows}


def add(folder, pairs, replace=False):
    p = final_dir(folder)
    done = []
    for src, rel in pairs:
        src = Path(src)
        dest = (p / rel).resolve()
        if p not in dest.parents:
            raise SystemExit(f"refused: {rel} leaves the folder")
        if not src.is_file():
            raise SystemExit(f"refused: {src} is not a file")
        if dest.exists() and not replace:
            raise SystemExit(f"refused: {dest} exists (pass --replace only when the owner asked to substitute it)")
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".tmp")
        shutil.copy2(src, tmp)
        if sha(tmp) != sha(src):
            tmp.unlink()
            raise SystemExit(f"copy of {src} does not match; nothing replaced")
        os.replace(tmp, dest)
        done.append(dest.relative_to(p).as_posix())
    return done


def pack(folder, name=None, prefix=None):
    p = final_dir(folder)
    proj = project_name(p)
    name = name or f"{proj}.zip"
    prefix = prefix or proj
    files = payload(p, name)
    tmp = p / (name + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in files:
            z.write(f, f"{prefix}/{f.relative_to(p).as_posix()}")
    with zipfile.ZipFile(tmp) as z:
        bad = z.testzip()
        sizes = {i.filename: i.file_size for i in z.infolist()}
    mism = [f for f in files if sizes.get(f"{prefix}/{f.relative_to(p).as_posix()}") != f.stat().st_size]
    if bad or mism or len(sizes) != len(files):
        tmp.unlink()
        raise SystemExit(f"zip check failed (bad={bad}, size mismatches={len(mism)}); old zip kept")
    os.replace(tmp, p / name)
    return {"zip": str(p / name), "files": len(files), "mb": round((p / name).stat().st_size / 1e6, 1)}


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m bfs.finalfolder")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("folders", nargs="+")
    c.add_argument("--json", action="store_true")
    a_ = sub.add_parser("add")
    a_.add_argument("folder")
    a_.add_argument("--file", action="append", required=True)
    a_.add_argument("--as", dest="as_", action="append", required=True)
    a_.add_argument("--replace", action="store_true")
    k = sub.add_parser("pack")
    k.add_argument("folder")
    k.add_argument("--name")
    k.add_argument("--prefix")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        reps = [check(f) for f in a.folders]
        if a.json:
            print(json.dumps(reps, indent=1))
        else:
            for r in reps:
                print(f"{r['status'].upper():5} {r['folder']}  parts: {', '.join(r['parts'])}")
                for lvl, msg in r["rows"]:
                    print(f"  {lvl}: {msg}")
        return 1 if any(r["status"] == "fail" for r in reps) else 0
    if a.cmd == "add":
        if len(a.file) != len(a.as_):
            ap.error("give one --as for each --file")
        for rel in add(a.folder, list(zip(a.file, a.as_)), a.replace):
            print("copied, hash ok:", rel)
        return 0
    print(json.dumps(pack(a.folder, a.name, a.prefix)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
