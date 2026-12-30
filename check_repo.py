"""Check that every skill in the repository is complete. Exit code 1 lists what is not.

    python check_repo.py
"""
import ast
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def problems():
    for manifest in sorted(ROOT.rglob("*.json")):
        if manifest.parent.name == ".claude-plugin":
            try:
                json.loads(manifest.read_text(encoding="utf-8"))
            except ValueError as e:
                yield f"{manifest}: not valid JSON ({e})"
    skills = sorted(ROOT.rglob("SKILL.md"))
    if not skills:
        yield "no SKILL.md found"
    for skill in skills:
        text = skill.read_text(encoding="utf-8")
        head = re.match(r"---\r?\n(.*?)\r?\n---", text, re.S)
        name = head and re.search(r"^name:\s*[\"']?([^\"'\r\n]+)", head[1], re.M)
        if not name or name[1].strip() != skill.parent.name:
            yield f"{skill}: the name in the header must be {skill.parent.name}"
        if not head or not re.search(r"^description:\s*\S", head[1], re.M):
            yield f"{skill}: no description"
        if not (skill.parent / "LICENSE").is_file():
            yield f"{skill.parent}: no LICENSE"
    for script in sorted(ROOT.rglob("*.py")):
        try:
            ast.parse(script.read_bytes(), filename=str(script))
        except SyntaxError as e:
            yield f"{script}:{e.lineno}: {e.msg}"


if __name__ == "__main__":
    found = list(problems())
    print("\n".join(found) or "all skills are complete")
    sys.exit(1 if found else 0)
