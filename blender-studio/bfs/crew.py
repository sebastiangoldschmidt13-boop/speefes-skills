"""Running a crew: one lead (the strongest model the owner picks), builder agents that make models, sets and shots,
and verifier agents that judge them. This tool writes their briefs and guards the shared files.

    python -m bfs.crew brief --role builder --code REMA --task "shots 8 to 22" --out projects\\<...>.md
    python -m bfs.crew brief --role verifier --pack renders\\_checks\\<pack> --code VERA --out projects\\<...>.md
    python -m bfs.crew snapshot --out projects\\<...>.json                before sending workers out
    python -m bfs.crew guard --snapshot <that file>                        after: what changed in shared files

The guard compares file contents: a changed or removed shared file is a fault, a new one is listed. It cannot say who
changed it, so the lead's own edits show too; take the snapshot after your own edits, or read the list with that in mind.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from . import paths, saveguard

SHARED = ("bfs", "skills", "data", "stage", "sfxlab", "voicelab", "brain", "router", "library", "CONTRACT.md", "CLAUDE.md")
IGNORE = ("__pycache__", ".pyc")

COMMON = """Repo: `{root}`. Read its CLAUDE.md first.

## Hard rules

- Write only under `projects\\{code}\\`, `renders\\{code}_*` and `renders\\_checks\\{lower}_*`. New files only: never edit,
  overwrite or delete an existing file, including your own earlier versions (raise the version number instead).
- Headless Blender only, one Blender process at a time. Never `--preset final`: the lead renders finals.
- No downloads, network, installs, git commits, uploads or publishing. ElevenLabs stays off.
- The owner's characters are never changed. Our own designs only: nothing copied from a reference (no footage,
  characters, uniforms, symbols, numbers, written text or audio).
- Found a bug in shared code? Report it with the command and the output. Do not fix it.
- Report what failed and what you did not check as plainly as what worked.
"""

BUILDER = """# Builder brief: {task}

You build; someone else judges your work. {common}
## Done means

1. Everything seen is a real model made in Blender with thickness and texture (`bfs.realcheck`, both scores).
2. Nothing inside anything, nothing floating; the character passes `bfs.animguard check` on every frame.
3. `python -m bfs.standard check --take <take> --out projects\\{code}\\check\\<new>.json` shows no failed rule; add
   `--angles <job>` and `--hand L|R` where they apply. "not run" is not a pass: say which rules were not run.
4. You rendered preview pictures of the first, middle and last frame and LOOKED at them next to the reference.
5. Your segments file (bs.segments.v1) lists every shot with film_first, film_last, take, take_first, grade, an
   honest score and a note of what still differs.
"""

VERIFIER = """# Verifier brief

You judge; you do not build, fix or edit anything, and you never judge work you built. {common}
## Your pack: `{pack}`

For each thing named in `pack.json` open `<name>.png` (reference left, ours right; one row per time) and `whole.png`.
Answer every question in a new file `<pack>\\verdict_<name>.json`:

```json
{{"shape": {{"answer": "pass", "what": "same boxy monitor on a stand, same proportions"}},
 "light": {{"answer": "fail", "what": "ours: screen glow is white, reference's is green and lights the wall"}}}}
```

- Questions: {questions}.
- "answer" is "pass", "fail" or "not sure". Every answer, a pass too, says in "what" what you saw and where. A pass
  without it does not count.
- Look at the picture first, the numbers second: numbers have passed ugly pictures before.
- Strict: "close enough" is a fail with the difference named. If the crop is too small or dark to tell, "not sure".
- Your last message lists every fail and doubt, most serious first.
"""


class CrewError(ValueError):
    pass


def brief(role, code, task="", pack="", root=None) -> str:
    if not code or not code.isalnum():
        raise CrewError("--code is letters and digits, the worker's own project code")
    common = COMMON.format(root=root or paths.repo_root(), code=code, lower=code.lower())
    if role == "builder":
        if not task:
            raise CrewError("a builder brief needs --task")
        return BUILDER.format(task=task, common=common, code=code)
    if role == "verifier":
        if not pack:
            raise CrewError("a verifier brief needs --pack")
        from . import verify
        questions = "; ".join(f"`{k}` {v}" for k, v in verify.QUESTIONS.items())
        return VERIFIER.format(common=common, pack=pack, questions=questions)
    raise CrewError("--role is builder or verifier")


def digest(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def snapshot(root=None, shared=SHARED) -> dict:
    root = Path(root or paths.repo_root())
    files = {}
    for entry in shared:
        top = root / entry
        for path in ([top] if top.is_file() else sorted(top.rglob("*")) if top.is_dir() else []):
            rel = path.relative_to(root).as_posix()
            if path.is_file() and not any(part in rel for part in IGNORE):
                files[rel] = digest(path)
    return {"schema": "bs.crew-snapshot.v1", "files": files}


def compare(before, now) -> dict:
    a, b = before["files"], now["files"]
    return {"changed": sorted(k for k in a if k in b and a[k] != b[k]), "removed": sorted(k for k in a if k not in b),
            "added": sorted(k for k in b if k not in a)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m bfs.crew")
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("brief")
    b.add_argument("--role", required=True, choices=("builder", "verifier"))
    b.add_argument("--code", required=True)
    b.add_argument("--task", default="")
    b.add_argument("--pack", default="")
    b.add_argument("--out", required=True)
    s = sub.add_parser("snapshot")
    s.add_argument("--out", required=True)
    g = sub.add_parser("guard")
    g.add_argument("--snapshot", required=True)
    args = ap.parse_args(argv)
    try:
        if args.command == "guard":
            before = json.loads(Path(args.snapshot).read_text(encoding="utf-8"))
            if before.get("schema") != "bs.crew-snapshot.v1":
                raise CrewError("that is not a crew snapshot")
            found = compare(before, snapshot())
            print(json.dumps(found, indent=1))
            return 1 if found["changed"] or found["removed"] else 0
        out = Path(saveguard.check_write_path(args.out))
        if out.exists():
            raise CrewError(f"{out} exists: choose a new name")
        text = (brief(args.role, args.code, args.task, args.pack) if args.command == "brief"
                else json.dumps(snapshot(), indent=1))
        saveguard.prepare_write(out).write_text(text, encoding="utf-8")
        print(str(out))
        return 0
    except (CrewError, saveguard.SaveGuardError, OSError, ValueError, KeyError) as exc:
        print(f"crew: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
