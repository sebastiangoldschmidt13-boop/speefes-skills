"""Pick the Blender Studio skill for a goal and print its route. Standard library only.

Usage:
  python plan.py list                       every route: id, status, skill and title
  python plan.py show <id>                  one route in full
  python plan.py match "lip sync the jaw"   the best routes for a goal, with the top one in full
  python plan.py table                      the routes as a Markdown table (this is what Routes.md holds)
  python plan.py routes-md <path>           write the Routes.md note to <path> (the note's frontmatter and the table)

Matching is by keyword, so the same goal always gives the same answer. A keyword counts when it appears in the goal at a
word start (case-insensitive); it scores its number of words, so "lip sync" beats "sync". Ties keep the file order.
The routes live in references/routes.json. A route never runs a tool, downloads, uploads or publishes: it names what to
run, and the owner says yes where the route says so.

Exit codes: 0 ok, 1 no route matched, 2 usage error or the routes file is missing.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROUTES = Path(__file__).resolve().parent.parent / "references" / "routes.json"


def load(path=ROUTES):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))["routes"]
    except (OSError, ValueError, KeyError) as exc:
        raise SystemExit(f"error: cannot read the routes: {exc}")


def keyword_hit(keyword, text):
    """True when keyword starts at a word boundary in text. The end may run on (variation matches variations)."""
    return re.search(r"(?<![a-z0-9])" + re.escape(keyword.lower()), text) is not None


def score(route, goal):
    text = goal.lower()
    return sum(len(k.split()) for k in route["keywords"] if keyword_hit(k, text))


def match(goal, routes=None):
    """Routes that scored at least one point, best first. Ties keep the file order."""
    routes = routes if routes is not None else load()
    scored = [(score(r, goal), -i, r) for i, r in enumerate(routes)]
    return [r for s, _i, r in sorted(scored, key=lambda t: (t[0], t[1]), reverse=True) if s > 0]


def render(route):
    lines = [f"{route['id']}: {route['title']}  [status: {route['status']}]",
             "skill: " + route["skill"],
             "also uses: " + (", ".join(route["uses"]) or "none"),
             "read: " + "; ".join(route["read"])]
    if route.get("pending_read"):
        lines.append("not on disk when this route was built: " + "; ".join(route["pending_read"]))
    if route["owner_yes"]:
        lines.append("needs the owner's yes: " + "; ".join(route["owner_yes"]))
    lines += [f"  {n}. {step}" for n, step in enumerate(route["steps"], 1)]
    return "\n".join(lines)


def cell(text):
    return text.replace("|", "/")


def table(routes):
    """The Routes.md table. One row per route; generated so the note and routes.json cannot disagree."""
    rows = ["| Id | If you want to | Skill | Also uses | Owner's yes | Status |", "|---|---|---|---|---|---|"]
    for r in routes:
        uses = ", ".join(f"`{u}`" for u in r["uses"]) or "none"
        yes = cell("; ".join(r["owner_yes"])) or "none"
        rows.append(f"| `{r['id']}` | {cell(r['title'])} | `{r['skill']}` | {uses} | {yes} | {r['status']} |")
    return "\n".join(rows)


FRONT = """---
tags:
  - blender-studio
  - routes
  - status/building
  - 2026-11-29
type: registry
department: blender-studio
status: building
owner: vault owner
updated: 2026-11-29
next_action: Run each route once on a real project and fix the ones that sent you to the wrong skill.
---

# Blender Studio routes

Say the goal, get the skill. `bfs-master` does the same by keyword: `python plan.py match "<the goal>"`. This table is generated from `references/routes.json` by `python plan.py routes-md <path>`, so the two cannot disagree. Skill map: [[06-Projects/Blender-Studio/Skill-Map|Skill-Map]].

"tool tested" means the skill's own checker has unit tests. "playbook" means the route names commands from the bfs, sfxlab and voicelab packages and has not been run end to end on a real project.

"""

TAIL = """

## Rules for every route

- Nothing is downloaded, uploaded, published or sent without the owner's yes. Sound, voice and character downloads are written asks first.
- Blender runs headless only, through `python -m bfs blender run`. A live scene is never opened or changed.
- Roblox routes stop before Roblox Studio and any upload.
- The owner's eye and ear decide quality. Checkers report numbers.

Part of [[Home]].
"""


def routes_md(routes):
    return FRONT + table(routes) + TAIL


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    s = sub.add_parser("show")
    s.add_argument("id")
    m = sub.add_parser("match")
    m.add_argument("goal")
    sub.add_parser("table")
    w = sub.add_parser("routes-md")
    w.add_argument("path")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    routes = load()
    if args.cmd == "list":
        for r in routes:
            print(f"{r['id']:<22} {r['status']:<11} {r['skill']:<24} {r['title']}")
        return 0
    if args.cmd == "table":
        print(table(routes))
        return 0
    if args.cmd == "routes-md":
        Path(args.path).write_text(routes_md(routes), encoding="utf-8", newline="\n")
        print(f"wrote {args.path} with {len(routes)} routes")
        return 0
    if args.cmd == "show":
        found = next((r for r in routes if r["id"] == args.id), None)
        if not found:
            print(f"error: no route '{args.id}'. Ids: " + ", ".join(r["id"] for r in routes), file=sys.stderr)
            return 2
        print(render(found))
        return 0
    hits = match(args.goal, routes)
    if not hits:
        print("no route matched. Run `plan.py list`, or read the Skill-Map and pick the specialist.")
        general = next((r for r in routes if r["id"] == "custom-build"), None)
        if general:
            print("Anything without a tool is made with the general route:\n")
            print(render(general))
        return 1
    print("matches: " + ", ".join(r["id"] for r in hits))
    print()
    print(render(hits[0]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
