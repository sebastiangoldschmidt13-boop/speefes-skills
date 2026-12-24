"""Other people for a scene: the same character model with another skin.

    python -m bfs.avatar skins                                   every skin in library\\textures\\skins
    python -m bfs.avatar make --skin mint-sweater --name patient [--eyes closed] [--base main:minecraft --plain]
    python -m bfs.avatar list                                    the avatars made so far
    python -m bfs.avatar retexture --blend main:minecraft@film --skin own --detail 4 --out library\\characters\\<new>.blend

make writes library\\characters\\CHR-<next>_<name>_v001.blend (or the next version of that name) and records it in
data\\avatars.json. The base is the plain main model (no face parts: the new skin keeps its own painted face). Put an
avatar in a set with a layout piece of kind "avatar" (bfs.layout). Skin pixel maths here is pure Python and tested.
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

from . import blender_run, models, naming, paths, projects, saveguard

SCHEMA = "bs.avatars.v1"
SCRIPT = Path(__file__).resolve().parent / "blender" / "add_skin.py"
FACE = (8, 8)                  # the front of the head starts at column 8, row 8 (rows counted from the top)


class AvatarError(ValueError):
    pass


def skin_folder(root=None) -> Path:
    return Path(root or paths.repo_root()) / "library" / "textures" / "skins"


def skins(root=None) -> dict:
    """name -> file, own designs and owner skins first; superseded folders and the game's default skins left out."""
    found = {}
    folder = skin_folder(root)
    for file in sorted(folder.rglob("*.png")):
        if any(p.startswith("_") for p in file.relative_to(folder).parts) or "default" in file.stem:
            continue
        found[file.stem] = file
    return found


def arms_of(alpha) -> str:
    """"slim" or "classic" from the alpha plane (rows from the top): a slim skin leaves columns 54 and 55 empty. Works
    for finer skins of the same layout (128, 256, 512 pixels)."""
    plane = np.asarray(alpha)
    k = max(1, plane.shape[0] // 64)
    return "slim" if float(plane[20 * k:32 * k, 54 * k:56 * k].max()) < 0.5 else "classic"


def shut_eyes(rgba):
    """The skin with the eyes of the face painted shut. rgba: rows from the top, values 0 to 1. Eye pixels are those
    in the two eye rows that differ clearly from the skin of the lower face; they become skin with a dark lash below.
    Returns (new array, pixels changed)."""
    out = np.array(rgba, dtype=np.float32, copy=True)
    x0, y0 = FACE
    lower = out[y0 + 5: y0 + 7, x0 + 1: x0 + 7, :3].reshape(-1, 3)
    skin = np.median(lower, axis=0)
    eyes = []
    for row in (y0 + 4,):                                           # the eye row of the standard face
        for col in range(x0 + 1, x0 + 7):
            if float(np.abs(out[row, col, :3] - skin).max()) > 0.16:
                eyes.append((row, col))
    for row, col in eyes:
        out[row, col, :3] = skin * 0.62                             # the lash line on the closed lid
        above = out[row - 1, col, :3]
        if float(np.abs(above - skin).max()) > 0.35 and float(above.mean()) > 0.75:
            out[row - 1, col, :3] = skin
    hat = out[y0: y0 + 8, 32 + 8: 32 + 16]                          # the same pixels on the outer layer, if painted
    for row, col in eyes:
        r, c = row - y0, col - x0
        if hat[r, c, 3] > 0.5 and float(np.abs(hat[r, c, :3] - skin).max()) > 0.16:
            hat[r, c, 3] = 0.0
    return out, len(eyes)


def load(root=None) -> dict:
    path = Path(root or paths.repo_root()) / "data" / "avatars.json"
    if not path.is_file():
        return {"schema": SCHEMA, "avatars": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise AvatarError(f"avatars: schema must be {SCHEMA}")
    return data


def path_of(name, root=None) -> Path:
    data = load(root)
    if name not in data["avatars"]:
        raise AvatarError(f"no avatar {name!r}; have {', '.join(sorted(data['avatars'])) or 'none'}")
    return Path(root or paths.repo_root()) / data["avatars"][name]["file"]


def retexture(blend, skin, out, name, eyes="open", detail=1, timeout=300) -> dict:
    """A copy of a character with another skin ("own" keeps its skin), optionally with finer texture."""
    base_file = Path(models.resolve(blend, "acting")) if str(blend).startswith(models.PREFIX) else Path(blend)
    if not base_file.is_file():
        raise AvatarError(f"no character {base_file}")
    if skin != "own":
        have = skins()
        found = Path(skin) if Path(skin).is_file() else have.get(skin)
        if found is None:
            raise AvatarError(f"no skin {skin!r}; have own, {', '.join(sorted(have))}")
        skin = Path(found).resolve()
    out = Path(out).resolve()
    saveguard.check_write_path(out)
    report = paths.logs_dir() / f"{out.stem}.report.json"
    result = blender_run.run(SCRIPT, ["--base", base_file, "--skin", skin, "--name", name, "--eyes", eyes,
                                      "--detail", detail, "--out", out, "--report", report], timeout=timeout)
    if not result.ok or not report.is_file():
        raise AvatarError(f"Blender could not save it; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    return json.loads(report.read_text(encoding="utf-8"))


def make(skin, name, base="main:minecraft", eyes="open", detail=1, timeout=300) -> dict:
    have = skins()
    skin_file = Path(skin) if Path(skin).is_file() else have.get(skin)
    if skin_file is None:
        raise AvatarError(f"no skin {skin!r}; have {', '.join(sorted(have))}")
    base_file = Path(models.resolve(base, "plain")) if base.startswith(models.PREFIX) else Path(base)
    if not base_file.is_file():
        raise AvatarError(f"no character {base_file}")
    data = load()
    number, version, file_name = naming.next_character(paths.characters_dir(), name)
    out = paths.characters_dir() / file_name
    report = paths.logs_dir() / f"{Path(file_name).stem}.report.json"
    result = blender_run.run(SCRIPT, ["--base", base_file, "--skin", Path(skin_file).resolve(), "--name", name,
                                      "--eyes", eyes, "--detail", detail, "--out", out, "--report", report], timeout=timeout)
    if not result.ok or not report.is_file():
        raise AvatarError(f"Blender could not save the avatar; log {result.log_path}\n{blender_run.log_tail(result.log_path)}")
    made = json.loads(report.read_text(encoding="utf-8"))
    data["avatars"][name] = {"file": out.relative_to(paths.repo_root()).as_posix(), "skin": Path(skin_file).name,
                             "eyes": eyes, "base": base, "detail": detail, "updated": projects.today()}
    (paths.repo_root() / "data" / "avatars.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return dict(made, **data["avatars"][name])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.avatar")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("skins")
    sub.add_parser("list")
    m = sub.add_parser("make")
    m.add_argument("--skin", required=True)
    m.add_argument("--name", required=True)
    m.add_argument("--base", default="main:minecraft")
    m.add_argument("--eyes", default="open", choices=("open", "closed"))
    m.add_argument("--detail", type=int, default=1, choices=(1, 2, 4, 8))
    r = sub.add_parser("retexture")
    for flag in ("--blend", "--skin", "--out"):
        r.add_argument(flag, required=True)
    r.add_argument("--name", default="retextured")
    r.add_argument("--eyes", default="open", choices=("open", "closed"))
    r.add_argument("--detail", type=int, default=1, choices=(1, 2, 4, 8))
    args = ap.parse_args(argv)
    try:
        if args.command == "skins":
            for name, file in skins().items():
                print(f"{name:<22} {file.relative_to(paths.repo_root())}")
        elif args.command == "list":
            for name, entry in load()["avatars"].items():
                print(f"{name:<14} skin {entry['skin']:<24} eyes {entry['eyes']:<7} {entry['file']}")
        elif args.command == "retexture":
            print(json.dumps(retexture(args.blend, args.skin, args.out, args.name, args.eyes, args.detail), indent=2))
        else:
            print(json.dumps(make(args.skin, args.name, args.base, args.eyes, args.detail), indent=2))
        return 0
    except (AvatarError, models.ModelError, saveguard.SaveGuardError, OSError, ValueError, blender_run.BlenderNotFound) as exc:
        print(f"avatar: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
