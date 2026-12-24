"""Every runnable tool of the studio is named by a route, so Claude can reach all of it. Standard library only.

Run:  python -m unittest discover -s skills\\bfs-master\\tests   (from the repo root)
It checks that a tool is named, not that it works.
A new tool with its own entry point fails here until a route in references\\routes.json names its file or module.
"""
import json
import re
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
REPO = SKILL_DIR.parent.parent
ROOTS = ("bfs", "stage", "voicelab", "sfxlab", "brain", "router", "data/tools", "skills", "exports")


def entry_points():
    for root in ROOTS:
        for path in (REPO / root).rglob("*.py"):
            rel = path.relative_to(REPO).as_posix()
            if "/tests/" in rel or "_archive" in rel or "__pycache__" in rel or path.name == "__init__.py":
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            blender = rel.startswith(("bfs/blender/", "stage/blender/")) and re.search(r"^main\(\)", text, re.M)
            if 'if __name__ == "__main__"' in text or "if __name__ == '__main__'" in text or blender:
                yield rel, path.name


class Coverage(unittest.TestCase):
    def test_every_tool_is_named_by_a_route(self):
        routes = json.loads((SKILL_DIR / "references" / "routes.json").read_text(encoding="utf-8"))["routes"]
        text = "\n".join(json.dumps(r, ensure_ascii=False) for r in routes).replace("\\\\", "/")
        missing = []
        for rel, name in entry_points():
            module = rel[:-3].replace("/", ".")
            names = [name if name not in ("cli.py", "__main__.py") else rel, f"-m {module}",
                     f"-m {module.replace('.__main__', '')}"]
            if name == "cli.py":
                names.append(f"-m {Path(rel).parent.as_posix().replace('/', '.')}")
            if not any(n in text for n in names):
                missing.append(rel)
        self.assertEqual(sorted(missing), [], "tools no route names: " + ", ".join(sorted(missing)))

    def test_the_general_route_exists(self):
        routes = json.loads((SKILL_DIR / "references" / "routes.json").read_text(encoding="utf-8"))["routes"]
        self.assertIn("custom-build", {r["id"] for r in routes})
        self.assertTrue((REPO / "bfs" / "blender" / "custom_template.py").is_file())


if __name__ == "__main__":
    unittest.main()
